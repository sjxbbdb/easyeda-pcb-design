"""Check same/different electrical nets without depending on a net's spelling across revisions."""
import argparse
import csv
import json
from pathlib import Path
import sys

from sch_audit import require, tsv, word

FIELDS = ["ref_a", "pin_a", "relation", "ref_b", "pin_b", "source"]


def check(rules, data):
    if not data:
        raise ValueError("empty readback")
    issues, pairs = [], set()
    for row in rules:
        require(len(row) == 6, "expected six columns")
        ar, ap, relation, br, bp, source = map(word, row)
        a, b = (ar, ap), (br, bp)
        pair = tuple(sorted([a, b]))
        require(relation in ("same", "different"), "unknown relation")
        require(a != b and pair not in pairs, "self or duplicate pair")
        pairs.add(pair)
        xs = [data.get(k, ("missing", "", None))[:2] for k in (a, b)]
        if not all(state == "net" and net for state, net in xs):
            reason = "unresolved"
        elif (xs[0][1] == xs[1][1]) != (relation == "same"):
            reason = "mismatch"
        else:
            continue
        issues.append(dict(a=a, b=b, expected=relation, observed=xs, reason=reason, source=source))
    require(pairs, "empty rules")
    return {"checked": len(pairs), "issues": issues}


def audit(rules_path, readback):
    data = tsv(readback, "readback")
    with rules_path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.reader(file, delimiter="\t", strict=True)
        require(next(rows, None) == FIELDS, "invalid relations header")
        return check(rows, data)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rules", type=Path)
    ap.add_argument("readback", type=Path)
    args = ap.parse_args()
    try:
        report = audit(args.rules, args.readback)
    except (ValueError, OSError, csv.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
