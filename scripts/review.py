"""Review four-layer placement from an offline .epro2 or EasyEDA pcb dump. No editor calls."""

import argparse
import collections
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys
import zipfile

from board_data import LAYERS, MM, index, need, number, read, trial
from clip_geometry import box, crossing, wire_hits_body


def distance(p, q):
    return math.hypot(p["x"] - q["x"], p["y"] - q["y"])


def verify_table(path, pins, cfg):
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(), delimiter="\t"))
    need(rows[0][1:4] == ["位号", "脚号", "脚名"], "需要位号、脚号、脚名等逐脚信息")
    table = {}
    for r in rows[1:]:
        key = r[1] + "." + r[2]
        need(key not in table and key in pins and len(pins[key]) == int(r[5]), "实物脚数不符 " + key)
        expected = "" if r[4] == "明确未接 NC" else r[4]
        need(bool(r[4]) and all(p["net"] == expected for p in pins[key]), "脚网不符 " + key)
        table[key] = r[3]
    need(set(table) == set(pins), "逐针表覆盖不足")
    for supply, ground in cfg["bypass"].values():
        for k in supply.split():
            need(
                table[k] in ("IN", "OUT", "BAT", "VIN", "VOUT", "3V3", "VDD", "VCC", "V_IO", "8"),
                "复查供电脚功能 " + k,
            )
        for k in ground.split():
            need(table[k] in ("GND", "VSS", "EP", "1"), "复查地端功能 " + k)
    return len(table)


def netclass(net, cfg):
    if net == "GND":
        return "地"
    if net in cfg["rails"]:
        return "供电"
    if net in cfg["local"]:
        return "局部回路"
    if net in cfg["fast"]:
        return "关键信号"
    if net in cfg.get("loads", []):
        return "负载输出"
    return "其他信号"


def audit_copper(records, cfg, netset):
    if records is None:
        return {
            "status": "未检查铜，离线试摆或 JSON 仅用于几何分析",
            "issues": [],
            "nets": {},
            "pending": ["需原生工程确认各层铜对象"],
        }
    stats = collections.defaultdict(lambda: collections.Counter())
    issues, mech, other, count = [], [], [], collections.Counter()
    for r in records:
        kind, net = r["kind"], r["netName"]
        count[kind] += 1
        if kind == "VIA" and not net:
            xy = [round(number(r[k]) * MM, 3) for k in ("centerX", "centerY")]
            targets=cfg.get("mounting", [])
            matched=any(math.dist(xy, (x,y)) < 0.01 and
                        abs(number(r["holeDiameter"]) * MM - d) < 0.01
                        for x,y,d in targets)
            (mech if matched and r.get("locked") else other).append(xy)
            continue
        if not net or net not in netset:
            issues.append([r["id"], net, "铜对象网络为空或不在焊盘表"])
            continue
        if kind == "VIA":
            stats[net]["vias"] += 1
            if net in cfg["local"] or net in cfg.get("rf_nets", []):
                issues.append([r["id"], net, "局部或射频换层，核对必要性"])
            continue
        layer = LAYERS[r["layerId"]]
        if layer == "L3" and net == "GND":
            issues.append([r["id"], net, "L3 局部地需核实参考与接地孔，并复查供电通道"])
        elif (layer == "L2" and net != "GND") or (layer == "L3" and net not in cfg["rails"]):
            issues.append([r["id"], net, layer + " 与专层用途不符"])
        if layer == "L4" and net in cfg["fast"]:
            issues.append([r["id"], net, "L4 快信号，叠看 L3 分割与回流"])
        if kind in ("LINE", "ARC"):
            span = (
                math.hypot(
                    number(r["endX"]) - number(r["startX"]), number(r["endY"]) - number(r["startY"])
                )
                * MM
            )
            if kind == "ARC":
                angle = abs(math.radians(number(r["angle"])))
                need(0 < angle < math.tau and span > 0, "圆弧角度或端点异常")
                span *= angle / (2 * math.sin(angle / 2))
            width = number(r["width"]) * MM
            need(width > 0, "铜线线宽异常")
            stats[net][layer + "_mm"] += span
            stats[net]["min_track_mm"] = min(stats[net].get("min_track_mm", width), width)
        else:
            stats[net][layer + "_" + kind] += 1
    if len(mech) != len(cfg.get("mounting", [])) or len({tuple(v) for v in mech}) != len(mech):
        issues.append(["board", "", "复核声明的锁定机械孔"])
    if other:
        issues.append(["board", "", "未归类的空网孔，不能算作地孔"])
    pending = []
    if not any(k.startswith("L2_") for k in stats.get("GND", {})):
        pending.append("未见 L2 地铜记录")
    missing = [n for n in cfg["rails"] if not any(k.startswith("L3_") for k in stats.get(n, {}))]
    if missing:
        pending.append("未见 L3 分配记录 · " + " / ".join(missing))
    if not count["LINE"] and not count["ARC"]:
        pending.append("未见铜线或圆弧，不能评定布线质量")
    return {
        "status": "仅统计原生对象，未验证连通、参考铜、实际铜颈或阻抗",
        "pending": pending,
        "counts": dict(count),
        "mounting_mm": mech,
        "other_empty_vias_mm": other,
        "issues": issues,
        "nets": {n: dict(v) for n, v in stats.items()},
    }


def line_check(a, b, pads, margin):
    """Centre chord v expanded non-net pad AABBs. Never infer an actual route."""
    seg = [a["x"], a["y"], b["x"], b["y"]]
    need(distance(a, b) > 1e-7, "重合端点 " + a["ref"] + " " + b["ref"])
    hits = {}
    for side in sorted({a["side"], b["side"]}):
        found = []
        for p in pads:
            if p["side"] != side or p["net"] == a["net"]:
                continue
            x, y, r, s = box(p["box"])
            if wire_hits_body(seg, [x - margin, y - margin, r + margin, s + margin]):
                found.append(p["ref"])
        hits[side] = sorted(found)
    return dict(
        net=a["net"],
        a=a["ref"],
        b=b["ref"],
        xy=seg,
        side=a["side"] + "→" + b["side"],
        mm=distance(a, b),
        hits=hits,
    )


def caps(pins, cfg):
    rows = {}
    for k, (supply, ground) in cfg["bypass"].items():
        ends = [pins[k + "." + i][0] for i in ("1", "2")]
        need(sum(p["net"] == "GND" for p in ends) == 1, "电容地端不唯一 " + k)
        pos, neg = sorted(ends, key=lambda p: p["net"] == "GND")
        row = {"rail": pos["net"], "pad": pos["ref"], "gnd": neg["ref"]}
        for name, lead, targets in [("power", pos, supply), ("ground", neg, ground)]:
            links = []
            for key in targets.split():
                need(
                    key in pins and all(p["net"] == lead["net"] for p in pins[key]),
                    "电容支路网络不符 " + key,
                )
                q = min(pins[key], key=lambda p: distance(lead, p))
                links.append(
                    dict(
                        pin=key,
                        physical=len(pins[key]),
                        mm=round(distance(lead, q), 3),
                        same_side=lead["side"] == q["side"],
                    )
                )
            row[name] = sorted(links, key=lambda p: p["mm"])
        rows[k] = row
    return rows


def fingerprints(doc):
    parts,pins,sha=index(doc)
    need(parts and pins and doc.get("boundary"),"Missing placement or outline")
    digest=lambda value: hashlib.sha256(json.dumps(value).encode()).hexdigest()
    return {
        "pin_sha256": sha,
        "device_hash": {doc["source"]:digest(sorted((k,c["device"]) for k,c in parts.items()))},
        "outline_hash": {doc["source"]:digest(doc["boundary"])},
    }


def analyze(doc, cfg, width=None, clearance=None, table=None):
    parts, pins, sha = index(doc)
    hashes = fingerprints(doc)
    need(sha == cfg["pin_sha256"], "位号、脚网或物理焊盘数量与规则版本不符，请先核对新版本")
    for k, v in cfg["models"].items():
        need(v in parts[k]["device"], "器件版本不符 " + k)
    device_hash = hashes["device_hash"][doc["source"]]
    need(device_hash == cfg["device_hash"][doc["source"]], "器件名清单变动，请核对料号与封装")
    ntable = verify_table(table, pins, cfg) if table else None
    need((width is None) == (clearance is None), "试算线宽及间距须同时指定")
    if width is not None:
        need(number(width) > 0 and number(clearance) >= 0, "无效线宽或间距")
    margin = 0 if width is None else width / 2 + clearance
    pads = [p for ps in pins.values() for p in ps]
    boundary = hashes["outline_hash"][doc["source"]]
    need(boundary == cfg["outline_hash"][doc["source"]], "板框或提取格式变动，需核对尺寸、原点和天线槽")
    w, h = cfg["board_mm"]
    keepout = cfg.get("antenna_mm")
    if keepout is not None:
        ax, ay, bx, by = box(keepout)
    for k, v in parts.items():
        need(0 <= v["x"] * MM <= w and 0 <= v["y"] * MM <= h, "封装原点越出板框矩形 " + k)
    for p in pads:
        x, y, r, t = box(p["box"])
        need(0 <= x < r <= w and 0 <= y < t <= h, "焊盘超出板框矩形 " + p["ref"])
        need(keepout is None or r <= ax or x >= bx or t <= ay or y >= by, "焊盘进入天线预留矩形 " + p["ref"])
    anchors = {
        k: [
            round(parts[k]["x"] * MM, 3),
            round(parts[k]["y"] * MM, 3),
            parts[k]["rotation"] % 360,
            LAYERS[parts[k]["layer"]],
        ]
        for k in cfg["anchors"]
    }
    groups = {}
    for group, paths in cfg["groups"].items():
        legs = []
        for net, seq in paths:
            nodes = []
            for key in seq.split():
                need(
                    len(pins[key]) == 1 and pins[key][0]["net"] == net,
                    "端点或网络不符 " + key + " " + net,
                )
                nodes.append(pins[key][0])
            need(len(nodes) > 1, "路径缺端点")
            for a, b in zip(nodes, nodes[1:]):
                legs.append(line_check(a, b, pads, margin))
        groups[group] = legs
    planar = [leg for legs in groups.values() for leg in legs if len(leg["hits"]) == 1]
    crosses = [
        [a["a"], a["b"], b["a"], b["b"]]
        for a, b in itertools.combinations(planar, 2)
        if a["net"] != b["net"] and a["side"] == b["side"] and crossing(a["xy"], b["xy"])
    ]
    nets = collections.defaultdict(list)
    for p in pads:
        if p["net"]:
            nets[p["net"]].append(p["ref"])
    copper = audit_copper(doc.get("native_copper"), cfg, nets)
    inventory = {n: dict(role=netclass(n, cfg), pins=sorted(ps)) for n, ps in sorted(nets.items())}
    return dict(
        source="placement TSV" if doc.get("trial") else doc["source"],
        variant=cfg["revision"],
        unit="mm",
        pin_sha256=sha,
        table_rows=ntable,
        outline_sha256=boundary,
        device_sha256=device_hash,
        antenna_mm=keepout,
        board_mm=[w,h],
        parts=len(parts),
        pads=len(pads),
        blank_pads=sum(not p["net"] for p in pads),
        layer_info=doc.get("layer_info"),
        anchors=anchors,
        signals=groups,
        caps=caps(pins, cfg),
        inventory=inventory,
        copper=copper,
        projected_crossings=crosses,
        width=width,
        clearance=clearance,
        limitations="仅核对指纹、外接矩形、指定净空和焊盘投影。未验证板边间距、实铜连通、回流、阻抗、热或装配。空网本身不能证明 NC。",
    )


def compare(a, b):
    need(a["pin_sha256"] == b["pin_sha256"], "脚网变动，停止比较")
    return {
        "moved_anchors": {
            k: [v, b["anchors"][k]] for k, v in a["anchors"].items() if v != b["anchors"][k]
        },
        "group_delta_mm": {
            g: round(sum(t["mm"] for t in b["signals"][g]) - sum(t["mm"] for t in legs), 3)
            for g, legs in a["signals"].items()
        },
        "cap_delta_mm": {
            k: [round(b["caps"][k][h][0]["mm"] - v[h][0]["mm"], 3) for h in ("power", "ground")]
            for k, v in a["caps"].items()
        },
    }


def build(paths, cfg, board, width=None, clearance=None, table=None):
    reports, docs = [], []
    for path in paths:
        d = trial(docs[0], path, cfg) if docs and path.suffix.lower() == ".tsv" else read(path, board)
        report = analyze(d, cfg, width, clearance, table)
        report.update(file=path.name, input_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        reports.append(report)
        docs.append(d)
    bundle = {"reports": reports}
    if len(reports) == 2:
        if all(d.get("uuid") for d in docs):
            need(docs[0]["uuid"] == docs[1]["uuid"], "文档标识不同，拒绝自动比较")
        bundle["comparison"] = compare(*reports)
    return bundle, docs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("board_file", type=Path)
    ap.add_argument("--candidate", type=Path)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--profile", type=Path)
    mode.add_argument("--fingerprints", action="store_true",
                      help="Print source fingerprints for independent verification before authoring a profile")
    ap.add_argument("--board", help="required for .epro2")
    ap.add_argument("--table", type=Path)
    ap.add_argument("--width-mm", type=float)
    ap.add_argument("--clearance-mm", type=float)
    ap.add_argument(
        "--html", action="store_true", help="write a standalone HTML review to stdout instead of JSON"
    )
    args = ap.parse_args()
    if args.fingerprints:
        need(not args.candidate and not args.html and not args.table and
             args.width_mm is None and args.clearance_mm is None,
             "Use fingerprints on one source without review options")
        print(json.dumps(fingerprints(read(args.board_file,args.board)),indent=2))
        return
    cfg = json.loads(args.profile.read_text(encoding="utf-8-sig"))
    paths = [args.board_file] + ([args.candidate] if args.candidate else [])
    result, docs = build(paths, cfg, args.board, args.width_mm, args.clearance_mm, args.table)
    if args.html:
        from report_view import render

        print(render(result, docs))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OverflowError,
        OSError,
        zipfile.BadZipFile,
    ) as e:
        sys.exit("无法完成复核，请检查输入、版本与数据完整性。" + str(e))
