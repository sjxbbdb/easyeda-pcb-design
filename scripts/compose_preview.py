"""Translate one compiled compose module into offline layout-render input only."""
import argparse
import json
from pathlib import Path
import sys

from sch_audit import inspect_ir, require, word


def convert(plan):
    pins = inspect_ir(plan)
    ir, layout = plan["connectivity"], plan["layout"]
    require(layout["schemaVersion"] == 1, "unsupported layout version")
    require(len(layout["frames"]) == len(ir["modules"]) == 1, "one frame and module required")
    frame = layout["frames"][0]
    refs = {c["ref"]: c["id"] for c in ir["components"]}
    require(len(refs) == len(ir["components"]) == len(set(refs.values())), "ambiguous component")
    states = {uid: {} for uid in refs.values()}
    seen = set()
    used_refs = set()
    for part in layout["placements"]:
        ref = word(part["designator"])
        require(ref in refs and ref not in used_refs, "unknown or repeated placement")
        used_refs.add(ref)
        for pin in part["pins"]:
            key = (ref, word(pin["number"]))
            require(key in pins and key not in seen, "missing or duplicate pin")
            seen.add(key)
            state, net, _ = pins[key]
            require(state in ("net", "nc") and pin.get("net", "") == net,
                    f"{key} unresolved or inconsistent pin")
            if state == "nc":
                states[refs[ref]][key[1]] = "nc"
    require(seen == set(pins) and used_refs == set(refs), "incomplete layout")
    out = {k: layout[k] for k in ("schemaVersion", "placements", "wires", "flags")}
    out.update(componentIds=refs, pinStates=states)
    return {"schemaVersion": 1, "zones": [
        {"id": word(frame["id"]), "title": frame.get("title", ""), "layout": out}
    ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        preview = convert(json.loads(args.plan.read_text(encoding="utf-8-sig")))
        body = json.dumps(preview, ensure_ascii=False, indent=2, allow_nan=False)
        with args.output.open("x", encoding="utf-8") as f:
            f.write(body + "\n")
        return 0
    except (ValueError, KeyError, AttributeError, TypeError, OSError) as exc:
        print(f"Incomplete preview: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
