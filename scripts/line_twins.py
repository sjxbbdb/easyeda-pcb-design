"""Read-only exact duplicate straight-track audit of one verified EasyEDA PCB dump."""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from route_guard import guard


def twins(lines):
    buckets = defaultdict(list)
    seen = set()
    for line in lines:
        uid = line["primitiveId"]
        if not isinstance(uid, str) or not uid.strip() or uid in seen:
            raise ValueError("invalid or repeated primitive ID")
        seen.add(uid)
        net, layer, width = line["net"], line["layer"], line["lineWidth"]
        a, b = [(line[end+"X"], line[end+"Y"]) for end in ("start", "end")]
        if not isinstance(net, str) or type(layer) is not int or layer < 1:
            raise ValueError("invalid net or layer")
        if not all(type(x) in (int, float) and math.isfinite(x) for x in (*a, *b, width)):
            raise ValueError("invalid endpoint or width")
        if width <= 0 or a == b or type(line["locked"]) is not bool:
            raise ValueError("degenerate track or unknown lock state")
        buckets[(net, layer, width, min(a, b), max(a, b))].append(
            dict(id=uid, reversed_from_sorted=a>b, locked=line["locked"]))
    return [dict(net=n, layer=l, width_mil=w, endpoints_mil=[a, b],
                 objects=sorted(ids, key=lambda p: p["id"]))
            for (n, l, w, a, b), ids in sorted(buckets.items()) if len(ids)>1]


def audit(board):
    board_id = guard(board, board)["pcb"]
    lines = board["copper"]["lines"]
    rows = twins(lines)
    return dict(pcb=board_id, tracks=len(lines), groups=rows, passed=not rows,
                scope="Exact same-net, same-layer and same-width segments only. Inspect native IDs, history, splits, partial overlaps and CAM separately. No deletion inferred.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    args = parser.parse_args()
    try:
        blob = args.dump.read_bytes()
        data = audit(json.loads(blob.decode("utf-8-sig")))
    except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError) as e:
        parser.error(str(e))
    data["sha256"] = hashlib.sha256(blob).hexdigest()
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    raise SystemExit(0 if data["passed"] else 1)
