"""Read-only adapter for four-layer EasyEDA Pro .epro2 and pcb dump JSON. Units in mil."""

import collections
import csv
from copy import deepcopy
import hashlib
import json
import math
import zipfile

MM = 0.0254
LAYERS = {1: "L1", 15: "L2", 16: "L3", 2: "L4"}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def number(x):
    need(type(x) in (float, int) and math.isfinite(x), "有限坐标或尺寸缺失")
    return x


def documents(path):
    """Read records without extracting the archive or evaluating its contents."""
    with zipfile.ZipFile(path) as z:
        hits = [f for f in z.infolist() if f.filename.lower().endswith(".epru")]
        need(
            len(hits) == 1 and hits[0].file_size <= 128 * 1024**2,
            "需要唯一、≤128 MiB 的 epru",
        )
        with z.open(hits[0]) as src:
            doc = None
            for raw in src:
                line = raw.decode("utf-8-sig").rstrip("\r\n")
                if not line:
                    continue
                header, sep, tail = line.partition("||")
                need(sep, "未知记录格式")
                header = json.loads(header)
                kind = header["type"]
                if kind == "BLOB":
                    continue
                need(tail.endswith("|"), "不完整的设计记录 " + kind)
                if kind == "DOCHEAD":
                    if doc is not None:
                        yield doc
                    meta = json.loads(tail[:-1])
                    doc = (
                        (meta, collections.defaultdict(list))
                        if meta["docType"] in ("PCB", "FOOTPRINT")
                        else None
                    )
                if doc is None or tail == "|":
                    continue
                if kind in {
                    "META",
                    "PAD",
                    "COMPONENT",
                    "ATTR",
                    "PAD_NET",
                    "LAYER",
                    "VIA",
                    "TEARDROP",
                    "LAYER_PHYS",
                    "LINE",
                    "ARC",
                    "POUR",
                    "FILL",
                    "LAYER_FILL",
                    "POLY",
                    "REGION",
                }:
                    doc[1][kind].append((header.get("id"), json.loads(tail[:-1])))
            if doc is not None:
                yield doc


def transform(x, y, c):
    # On the bottom EasyEDA mirrors local Y before rotation about the footprint origin.
    x, y = number(x), number(y)
    if c["layerId"] == 2:
        y = -y
    angle = number(c["angle"])
    need(angle % 90 == 0, "仅解析直角摆位")
    dx, dy = ((x, y), (-y, x), (-x, -y), (y, -x))[int(angle // 90) % 4]
    return number(c["x"]) + dx, number(c["y"]) + dy


def pad_geometry(p, c):
    shape = p["defaultPad"]
    typ = shape["padType"]
    need(
        p["layerId"] == 1
        and not p.get("specialPad")
        and not any((p.get("hole") or {}).get(k, 0) for k in ("width", "height")),
        "遇到异形层叠或通孔焊盘",
    )
    if typ == "POLYGON":
        xy = [number(v) for v in shape["path"] if v != "L"]
        need(len(xy) >= 6 and len(xy) % 2 == 0, "不支持的多边形")
        xx, yy = zip(*(transform(x, y, c) for x, y in zip(xy[::2], xy[1::2])))
        x, y = (max(xx) + min(xx)) / 2, (max(yy) + min(yy)) / 2
        w, h = max(xx) - min(xx), max(yy) - min(yy)
    else:
        need(
            typ in ("RECT", "OVAL", "ELLIPSE") and p["padAngle"] % 90 == 0,
            "不支持的焊盘类型或角度",
        )
        x, y = transform(p["centerX"], p["centerY"], c)
        w, h = number(shape["width"]), number(shape["height"])
        if (c["angle"] + p["padAngle"]) % 180:
            w, h = h, w
    need(w > 0 and h > 0, "焊盘尺寸异常")
    return dict(
        x=x,
        y=y,
        width=w,
        height=h,
        layer=c["layerId"],
        padNumber=str(p["num"]),
        shape=[typ],
    )


def from_archive(path, board):
    footprints, matches = {}, []
    for meta, rec in documents(path):
        if meta["docType"] == "FOOTPRINT":
            need(meta["uuid"] not in footprints, "重复封装文档")
            footprints[meta["uuid"]] = rec["PAD"]
        elif meta["uuid"] == board or any(x["title"] == board for _, x in rec["META"]):
            matches.append((meta, rec))
    need(len(matches) == 1, "未找到唯一的 " + board)
    meta, rec = matches[0]
    layers = {
        layer["layerId"]: (layer["layerType"], layer["layerName"])
        for _, layer in rec["LAYER"]
        if layer.get("use")
        and layer["layerType"] in ("TOP", "BOTTOM", "PLANE", "SIGNAL")
    }
    need(
        set(layers) == set(LAYERS)
        and layers[1][0] == "TOP"
        and layers[2][0] == "BOTTOM"
        and layers[15][1] == "GND"
        and layers[16][1] == "PWR",
        "非目标四层板或层名不符，核对层定义",
    )
    attrs = collections.defaultdict(dict)
    for _, a in rec["ATTR"]:
        attrs[a["parentId"]][a["key"]] = a["value"]
    netmap = {}
    for ident, row in rec["PAD_NET"]:
        _, cid, n, pid = json.loads(ident)
        key = cid, str(n), pid
        need(key not in netmap, "重复 PAD_NET " + ident)
        netmap[key] = row["padNet"]
    parts = []
    for cid, c in rec["COMPONENT"]:
        ref = attrs[cid]["Designator"]
        need(c["layerId"] in (1, 2) and not c.get("pinSwap"), "需另核换脚或层 " + ref)
        model = json.loads(c["attrs"]["DeviceName"])["name"]
        pads = []
        for pid, p in footprints[attrs[cid]["Footprint"]]:
            q = pad_geometry(p, c)
            q.update(primitiveId=cid + pid, net=netmap.pop((cid, q["padNumber"], pid)))
            pads.append(q)
        parts.append(
            dict(
                designator=ref,
                device=model,
                pads=pads,
                layer=c["layerId"],
                x=c["x"],
                y=c["y"],
                rotation=c["angle"],
                locked=c["locked"],
            )
        )
    need(not netmap, "封装与物理脚网未一一对应")
    copper = []
    for kind in ("LINE", "ARC", "POLY", "POUR", "FILL", "VIA", "LAYER_FILL"):
        for ident, row in rec[kind]:
            for obj in row["fill"] if kind == "LAYER_FILL" else [row]:
                layer = obj.get("layerId")
                if kind == "VIA" or layer in LAYERS:
                    copper.append(dict(obj, kind=kind, id=ident))
    return dict(
        components=parts,
        copperLayers=4,
        native_copper=copper,
        teardrops=rec["TEARDROP"],
        physical_layers=[v for _, v in rec["LAYER_PHYS"] if v.get("thickness", 0) > 0],
        layer_info=layers,
        boundary=[v["path"] for _, v in rec["POLY"] if v["layerId"] == 11],
        board=board,
        uuid=meta["uuid"],
        source="epro2",
        regions=[v for _, v in rec["REGION"]],
    )


def index(doc):
    need(doc["copperLayers"] == 4, "需要四层板")
    need(
        doc.get("unit", "mil") == "mil" and doc.get("units", "mil") == "mil",
        "输入坐标需为 mil",
    )
    parts, pins, nets, ids = {}, collections.defaultdict(list), [], set()
    for c in doc["components"]:
        k = c["designator"]
        need(
            k not in parts and c["layer"] in (1, 2) and c["pads"],
            "重复位号或不支持的安装面 " + k,
        )
        parts[k] = c
        for a in ("x", "y", "rotation"):
            number(c[a])
        for p in c["pads"]:
            no, net, pid = str(p["padNumber"]), p["net"], p["primitiveId"]
            need(
                pid
                and pid not in ids
                and p["layer"] == c["layer"]
                and isinstance(net, str),
                "物理焊盘缺失、重复或层不符 " + k,
            )
            ids.add(pid)
            x, y = number(p["x"]) * MM, number(p["y"]) * MM
            if p.get("shape", [None])[0] == "POLYGON" and len(p["shape"]) > 1:
                xy = [number(v) * MM for v in p["shape"][1] if v != "L"]
                need(len(xy) >= 6 and len(xy) % 2 == 0, "多边形数据缺失")
                box = [min(xy[::2]), min(xy[1::2]), max(xy[::2]), max(xy[1::2])]
                x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            else:
                w, h = number(p["width"]) * MM, number(p["height"]) * MM
                need(w > 0 and h > 0, "焊盘外框缺失 " + k)
                box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2]
            name = k + "." + no
            pins[name].append(
                dict(
                    ref=name,
                    id=pid,
                    net=net,
                    side=LAYERS[c["layer"]],
                    x=x,
                    y=y,
                    box=box,
                )
            )
            nets.append((k, no, net))
    sha = hashlib.sha256(json.dumps(sorted(nets)).encode()).hexdigest()
    return parts, pins, sha


def read(path, board=None):
    if path.suffix.lower() == ".epro2":
        need(isinstance(board,str) and board.strip(), "Specify a target board name or UUID")
        return from_archive(path, board)
    d = json.loads(path.read_text(encoding="utf-8-sig"))
    d = d.get("result", d)
    need(
        "components" in d and "copperLayers" in d,
        "需要原生工程或 EasyEDA pcb dump JSON",
    )
    d.pop("native_copper", None)
    d["source"] = "json"
    d["boundary"] = d.get("outline", {}).get("points")
    d["uuid"] = d.get("capture", {}).get("documentUuid")
    return d


def trial(base, path, cfg):
    """Rigid in-plane moves of the archived geometry using the project's placement table."""
    need(base["source"] == "epro2", "坐标试摆需要配套的原生基线")
    board = deepcopy(base)
    board.pop("native_copper")
    board["trial"] = True
    parts, _, _ = index(board)
    poses = sorted(
        (k, c["x"], c["y"], c["rotation"], c["layer"]) for k, c in parts.items()
    )
    need(
        hashlib.sha256(json.dumps(poses).encode()).hexdigest() == cfg["placement_hash"],
        "实际摆位已变，不能沿用旧试摆基准",
    )
    header, *rows = csv.reader(
        path.read_text(encoding="utf-8-sig").splitlines(), delimiter="\t"
    )
    need(
        header[:9]
        == [
            "位号",
            "分组",
            "安装面",
            "A中心X_mm",
            "A中心Y_mm",
            "A角度_deg",
            "B中心X_mm",
            "B中心Y_mm",
            "B拟用EDA角度_deg",
        ],
        "试摆表头或坐标单位不符",
    )
    keys = sorted(row[:1] + row[2:6] for row in rows)
    need(
        hashlib.sha256(json.dumps(keys).encode()).hexdigest() == cfg["trial_base_hash"],
        "试摆表 A 列、安装面或位号改变",
    )
    for row in rows:
        c = parts[row[0]]
        ax, ay, rot, bx, by, new_rot = [number(float(v)) for v in row[3:9]]
        need(
            c["rotation"] % 360 == rot % 360 and new_rot % 90 == 0,
            "试摆角度不符 " + row[0],
        )
        if c.get("locked"):
            need(
                (ax, ay, rot % 360) == (bx, by, new_rot % 360),
                "试摆移动了锁定件 " + row[0],
            )
        # Both faces are already projected to top view. Do not mirror the bottom again.
        shift = dict(x=bx / MM, y=by / MM, angle=new_rot - rot, layerId=1)
        for v in [c, *c["pads"]]:
            v["x"], v["y"] = transform(v["x"] - ax / MM, v["y"] - ay / MM, shift)
        if (new_rot - rot) % 180:
            for p in c["pads"]:
                p["width"], p["height"] = p["height"], p["width"]
        c["rotation"] = new_rot % 360
    return board
