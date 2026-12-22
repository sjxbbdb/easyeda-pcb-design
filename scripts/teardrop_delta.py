"""Compare two matched EasyEDA Pro PCB/CAM sets after native teardrop rebuild.
Exit 0 = unchanged in this scope, 1 = review, 2 = invalid input. Read only.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

from assembly_windows import digest, read
from board_data import documents, need, number
from route_cam import check


def nonempty(s):
    return isinstance(s, str) and bool(s.strip())


def model(items):
    """Identity is the complete stored definition, excluding its record ID."""
    result = defaultdict(list)
    seen = set()
    for key, t in items:
        need(nonempty(key) and key not in seen, "duplicate or blank teardrop ID")
        seen.add(key)
        refs, path = t["refs"], t["path"]
        need(isinstance(refs, list) and len(refs) >= 2 and all(map(nonempty, refs))
             and len(set(refs)) == len(refs), "invalid or repeated reference")
        need(isinstance(path, list) and len(path) >= 6 and nonempty(t["netName"])
             and type(t["layerId"]) is int and t["layerId"] in (1, 2, 15, 16)
             and type(t["locked"]) is bool, "unsupported teardrop metadata")
        for token in path:
            if token not in ("L", "ARC"):
                number(token)
        number(path[0])
        number(path[1])
        signature = json.dumps(t, sort_keys=True, allow_nan=False, separators=(",", ":"))
        result[signature].append(key)
    return {s: sorted(keys) for s, keys in result.items()}


def compare(before, after):
    a, b = map(model, (before, after))
    removed, added, duplicates = [], [], []
    same = 0
    for s in sorted(a.keys() | b.keys()):
        left, right = a.get(s, []), b.get(s, [])
        common = set(left) & set(right)
        left_only = sorted(set(left)-common)
        right_only = sorted(set(right)-common)
        pairs = min(len(left_only), len(right_only))
        same += pairs + len(common)
        if max(len(left), len(right)) > 1:
            duplicates.append(dict(before=left, after=right, definition=json.loads(s)))
        for out, keys in ((removed, left_only), (added, right_only)):
            for key in keys[pairs:]:
                out.append(dict(id=key, definition=json.loads(s)))
    changes = removed + added
    return dict(before=len(before), after=len(after), matched=same,
                by_net=dict(Counter(r["definition"]["netName"] for r in changes)),
                removed=removed, added=added, exact_duplicates=duplicates,
                locked_change=any(r["definition"]["locked"] for r in changes),
                review_required=bool(changes or duplicates))


def read_set(board, source, cam, receipt):
    paths = board, source, cam, receipt
    need(len(set(p.name for p in paths)) == 4, "ambiguous input names")
    saved = read(receipt)
    raw = read(board)
    cap = raw["capture"]
    identity = [cap["projectUuid"], cap["documentUuid"]]
    need(all(map(nonempty, identity)) and raw["project"] == identity[0]
         and cap["documentType"] == "pcb" and cap["identityVerified"] is True
         and saved["pcb"] == identity[1], "wrong project or PCB")
    signals = list(saved["reference_L2"])
    need(signals and all(map(nonempty, signals)), "need route_cam checked signals")
    computed = check(board, source, cam, signals)
    need(json.loads(json.dumps(computed, allow_nan=False)) == saved, "CAM receipt mismatch")
    need(not saved["unresolved_references"], "unresolved native references")
    docs = [d for m, d in documents(source)
            if m["docType"] == "PCB" and m["uuid"] == identity[1]]
    need(len(docs) == 1, "missing or ambiguous target")
    rows = docs[0]["TEARDROP"]
    need(len(rows) == saved["native_teardrops"], "teardrop inventory changed")
    return identity, rows, dict(archive_only=len(saved["archive_only"]),
                                split_planes=[net for net, r in saved["plane_via_contacts"].items()
                                              if r["connected_vias"] != r["via_count"]],
                                uncovered=[net for net, r in saved["reference_L2"].items()
                                           if not r["covered"]])


def audit(paths):
    need(len(paths) == 8, "need two matched input sets")
    hashes = [digest(p) for p in paths]
    a, old, x = read_set(*paths[:4])
    b, new, y = read_set(*paths[4:])
    need(a == b, "project or PCB changed")
    result = compare(old, new)
    need([digest(p) for p in paths] == hashes, "input changed during comparison")
    result.update(project=a[0], pcb=a[1], input_sha256=hashes, upstream=[x, y],
                  scope="Exact native record payloads, ignoring only ID churn. "
                        "Does not clear upstream findings or prove copper shape/DRC.")
    result["review_required"] |= any(any(r.values()) for r in (x, y))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs=8,
                        help="dump source CAM route_cam-receipt for before, then after")
    args = parser.parse_args()
    try:
        result = audit(args.paths)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return int(result["review_required"])
    except (ValueError, KeyError, TypeError, IndexError, OSError, BadZipFile) as exc:
        print("Invalid or unsupported input: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
