"""Compare explicit pin intent with EasyEDA 1.4 or a separate readback ledger."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def word(s):
    require(
        isinstance(s, str) and s.strip() and s == s.strip(),
        "Empty or padded identifier",
    )
    return s


def add(d, k, v):
    require(k not in d, f"Duplicate {k!r}")
    d[k] = v


def tsv(p, mode):
    result = {}
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f, delimiter="\t", strict=True)
        headers = {
            "intent": ["ref", "pin", "state", "net", "source"],
            "readback": ["ref", "pin", "state", "net"],
            "sheet": [
                "页码",
                "位号",
                "脚号",
                "脚名",
                "保存重载后的网络",
                "焊盘数量",
                "原理图与 PCB 实际焊盘对比",
            ],
            "pads": ["位号", "脚号", "网络", "实物焊盘数", "与既有逐针表相符"],
        }
        require(rows.fieldnames == headers[mode], f"{p}: expected {headers[mode]}")
        for row in rows:
            require(None not in row and None not in row.values(), "malformed row")
            if mode in ("intent", "readback"):
                key = (word(row["ref"]), word(row["pin"]))
                if mode == "intent":
                    word(row["source"])
                state = row["state"]
                net = row["net"]
                require(
                    (state == "net" and word(net))
                    or (state == "nc" and not net)
                    or (
                        mode == "readback" and state in ("unknown", "open") and not net
                    ),
                    f"{key} invalid state or net",
                )
                add(result, key, (state, net, None))
            else:
                key = (word(row["位号"]), word(row["脚号"]))
                count = int(row["实物焊盘数" if mode == "pads" else "焊盘数量"])
                require(count > 0, f"{key} pad count")
                net = row["网络" if mode == "pads" else "保存重载后的网络"]
                if mode == "sheet" and net == "明确未接 NC":
                    value = ("nc", "", count)
                elif mode == "pads" and not net:
                    value = ("unassigned", "", count)
                else:
                    value = ("net", word(net), count)
                add(result, key, value)
    require(result, f"{p} empty")
    return result


def inspect_ir(obj):
    require(isinstance(obj, dict), "Expected a JSON object")

    def reliable(x):
        require(
            isinstance(x, dict)
            and x.get("ok", True) is True
            and not any(
                x.get(k)
                for k in (
                    "partial",
                    "incomplete",
                    "netAmbiguous",
                    "netUnresolved",
                    "issues",
                    "error",
                    "staleRisk",
                )
            ),
            "Input reports issues or partial, ambiguous or stale data. Review source.",
        )

    reliable(obj)
    obj = obj.get("result", obj)
    reliable(obj)
    ir = obj.get("connectivity", obj)
    reliable(ir)
    require(ir.get("schemaVersion") == "1.4", "Only EasyEDA connectivity 1.4")
    for k in ("components", "nets", "connections"):
        require(isinstance(ir[k], list), k)
    parts = {}
    nets = {}
    pins = {}
    refs = set()
    for c in ir["components"]:
        reliable(c)
        ref = word(c["ref"])
        cid = word(c["id"])
        require(
            ref not in refs,
            f"Repeated ref or multi-unit part {ref} needs manual mapping",
        )
        refs.add(ref)
        add(parts, cid, ref)
        require(isinstance(c["pins"], list) and c["pins"], f"{ref} missing pins")
        for pin in c["pins"]:
            reliable(pin)
            key = (ref, word(pin["number"]))
            nc = pin.get("noConnected", False)
            state = pin.get("connectionState", "")
            require(
                type(nc) is bool
                and state in ("", "unconnected")
                and not (state and nc),
                f"{key} NC/open conflict",
            )
            add(pins, key, ("nc" if nc else "open" if state else "unknown", "", None))
    require(pins, "No pins")
    for n in ir["nets"]:
        reliable(n)
        add(nets, word(n["id"]), word(n["name"]))
    require(
        len(set(nets.values())) == len(nets),
        "Repeated net name under different IDs. Resolve hierarchical scope.",
    )
    for c in ir["connections"]:
        reliable(c)
        key = (parts[c["componentId"]], word(c["pinNumber"]))
        require(
            pins[key][0] == "unknown", f"{key} duplicate or contradictory connection"
        )
        pins[key] = ("net", nets[c["netId"]], None)
    return pins


def compare(want, seen):
    diffs = []
    evidence = []
    for key in sorted(want.keys() | seen.keys()):
        a, b = want.get(key), seen.get(key)
        if a and b and a[0] == "nc" and b[0] == "unassigned" and a[2] == b[2]:
            evidence.append(key)
        elif a != b:
            diffs.append(dict(ref=key[0], pin=key[1], expected=a, observed=b))
    return {
        "expected": len(want),
        "observed": len(seen),
        "explicit_nc_expected": sum(r[0] == "nc" for r in want.values()),
        "unassigned_pad_rows_matching_expected_nc_only": evidence,
        "differences": diffs,
    }


def attributes(obj):
    """Compare only explicitly exported data. Geometry is allowed to change."""
    raw = obj.get("result", obj)
    ir = raw.get("connectivity", raw)
    values = {}
    if "measurements" in raw:
        items = raw["measurements"]
    elif (
        "layout" in raw
        and isinstance(raw["layout"], dict)
        and "placements" in raw["layout"]
    ):
        items = raw["layout"]["placements"]
    elif "connectivity" in raw and "modules" in raw:
        items = [p for m in raw["modules"] for p in m["placements"]]
    else:
        items = []
    for row in items:
        add(
            values,
            word(row["designator"]),
            {
                k: row[k]
                for k in (
                    "value",
                    "footprint",
                    "attributes",
                    "properties",
                    "dnp",
                    "otherProperty",
                )
                if k in row
            },
        )
    result = {}
    for c in ir["components"]:
        ref = c["ref"]
        data = {
            k: c[k]
            for k in (
                "id",
                "uniqueId",
                "device",
                "footprint",
                "footprintRef",
                "properties",
                "attributes",
                "value",
                "dnp",
                "otherProperty",
            )
            if k in c
        }
        data["pin_names"] = {
            p["number"]: [p.get("name"), p.get("type")] for p in c["pins"]
        }
        data["display"] = values.get(ref, {})
        add(result, ref, data)
    require(
        not items or values.keys() == result.keys(),
        "Placement references differ from components",
    )
    return result


def attribute_diff(first, second):
    a, b = attributes(first), attributes(second)
    changed = []
    missing = {}
    for ref in sorted(a.keys() | b.keys()):
        x, y = a.get(ref, {}), b.get(ref, {})
        for field in sorted(x.keys() | y.keys()):
            if field not in x or field not in y or x[field] != y[field]:
                changed.append(
                    dict(ref=ref, field=field, before=x.get(field), after=y.get(field))
                )
        unverified = []
        for k in ("device", "footprint", "value", "uniqueId"):

            def present(d):
                if k == "device":
                    return isinstance(d.get(k), dict) and all(
                        d[k].get(i) for i in ("libraryUuid", "deviceUuid")
                    )
                if k == "footprint":
                    return (
                        d.get(k) or d.get("footprintRef") or d.get("display", {}).get(k)
                    )
                return d.get(k) or d.get("display", {}).get(k)

            if not present(x) or not present(y):
                unverified.append(k)
        if unverified:
            missing[ref] = unverified
    return {"attribute_changes": changed, "unverified_fields": missing}


def run(a, b, kind, baseline=None, *, planned_pins=None, planned_nc=None):
    require(not a.samefile(b), "Use separate sources")
    want = tsv(a, "sheet" if kind == "intent-pads" else "intent")
    if kind == "ir":
        observed = json.loads(b.read_text(encoding="utf-8-sig"))
        seen = inspect_ir(observed)
    else:
        seen = tsv(b, "pads" if kind == "intent-pads" else "readback")
    d = compare(want, seen)
    if planned_pins is not None or planned_nc is not None:
        require(planned_pins is None or planned_pins > 0, "expected pin count must be positive")
        require(planned_nc is None or planned_nc >= 0, "expected NC count cannot be negative")
        require(planned_pins is None or planned_nc is None or planned_nc <= planned_pins,
                "NC count exceeds total")
        d["plan_differences"] = [
            {"field": field, "planned": count, "intent": d[field]}
            for field, count in (("expected", planned_pins), ("explicit_nc_expected", planned_nc))
            if count is not None and d[field] != count
        ]
    if baseline is not None:
        require(
            kind == "ir" and not baseline.samefile(b),
            "Use --baseline with independent IR files only",
        )
        original = json.loads(baseline.read_text(encoding="utf-8-sig"))
        d["baseline_sha256"] = hashlib.sha256(baseline.read_bytes()).hexdigest()
        d["pin_changes"] = compare(inspect_ir(original), seen)["differences"]
        d.update(attribute_diff(original, observed))
    d.update(
        mode=kind, sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (a, b)]
    )
    return d


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("intent", type=Path)
    p.add_argument("observed", type=Path)
    p.add_argument("--mode", choices=["ir", "readback", "intent-pads"], default="ir")
    p.add_argument(
        "--baseline",
        type=Path,
        help="Compare geometry-only edits against earlier EasyEDA IR, layout input or composition plan",
    )
    p.add_argument("--planned-pins", type=int, help="Independent planned count of unique (ref, pin) pairs")
    p.add_argument("--planned-nc", type=int, help="Independent planned count of explicit NC pairs")
    a = p.parse_args()
    try:
        d = run(a.intent, a.observed, a.mode, a.baseline,
                planned_pins=a.planned_pins, planned_nc=a.planned_nc)
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return int(
            any(d.get(k) for k in ("differences", "attribute_changes", "pin_changes", "plan_differences"))
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, csv.Error) as exc:
        print(f"Unsupported or incomplete data: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
