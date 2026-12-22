"""Read-only pre-write guard for two full EasyEDA pcb dumps. No auto-rebase."""
import argparse
import hashlib
import json
from pathlib import Path

CATEGORIES = ("lines","vias","arcs","fills","regions","pours","poured")
AVAIL = {"routing","vias","fills","regions","pours","poured"}


def index(items):
    result = {}
    for item in items:
        key = item.get("primitiveId")
        if not key or key in result:
            raise ValueError("missing or duplicate primitiveId")
        result[key] = item
    return result


def guard(previous, fresh):
    for board in (previous, fresh):
        cap = board["capture"]
        copper = board["copper"]
        if not (cap["identityVerified"] is True and cap["documentType"] == "pcb"
                and board["componentsAvailability"] == "available" and copper["arcsAvailable"] is True
                and all(copper["availability"].get(key) == "available" for key in AVAIL)):
            raise ValueError("need a complete verified PCB dump including copper")
        if not all(board["availability"].get(k) == "available" for k in
                   ("components","copper","layers","outline","routedLines","rules","silk")):
            raise ValueError("incomplete board state")
        for key in ("lines","vias"):
            index(copper[key])
        for key in ("windowId","projectUuid","documentUuid"):
            if not cap[key] or cap[key] != previous["capture"][key]:
                raise ValueError("target changed: " + key)
    changed = {}
    for field in ("components","rules","copperLayers","outline","silk"):
        if previous[field] != fresh[field]:
            changed[field] = True
    for key in CATEGORIES:
        before, after = (b["copper"][key] for b in (previous,fresh))
        if before == after:
            continue
        if key not in ("lines","vias"):
            changed[key] = True
            continue
        a, b = index(before), index(after)
        diff = []
        for ref in sorted(a.keys() | b.keys()):
            if a.get(ref) != b.get(ref):
                diff.append({"id":ref,"before":a.get(ref),"after":b.get(ref)})
        if diff:
            changed[key] = diff
    return dict(unchanged=not changed, changes=changed, pcb=fresh["capture"]["documentUuid"],
                scope="Exact dump comparison. Coordinates are native mil. Check native-only objects separately.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("previous","fresh"):
        cli.add_argument(name,type=Path)
    data = [file.read_bytes() for file in vars(cli.parse_args()).values()]
    result = guard(*(json.loads(b.decode("utf-8-sig")) for b in data))
    result["sha256"] = [hashlib.sha256(b).hexdigest() for b in data]
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result["unchanged"] else 1)
