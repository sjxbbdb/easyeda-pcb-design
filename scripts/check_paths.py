"""Offline check for named nets on actual saved sch list snapshots, separate from native DRC."""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from input_review import pins


def check(intent, pages, spec):
    if not intent or not pages:
        raise ValueError("empty intent or readback")
    wanted = {
        r + "." + p: (net if st == "net" else "-")
        for (r, p), (st, net, _) in intent.items()
        if st in ("net", "nc")
    }
    if len(wanted) != len(intent):
        raise ValueError("non-unique or undecided input, use hardware review first")
    out = {"errors": [], "parts": 0, "pages": len(pages)}
    errors = out["errors"]
    nets = defaultdict(list)
    observed = {}
    where = {}
    parts = {}
    for page, obj in pages.items():
        if not obj.get("ok", True) or obj.get("staleRisk") or obj.get("partial"):
            raise ValueError("unreliable read " + page)
        d = obj.get("result", obj)
        if (
            d.get("pinNetsAvailable") is False
            or d.get("partial")
            or d.get("staleRisk")
            or d.get("incomplete")
        ):
            raise ValueError("bad read " + page)
        part_count = 0
        for c in d["components"]:
            if c.get("componentType") != "part":
                continue
            r = c["designator"]
            if not r or r in parts or not c.get("pinsAvailable") or not c.get("pins"):
                raise ValueError("duplicate or incomplete " + r)
            parts[r] = c
            part_count += 1
            for p in c["pins"]:
                pin = r + "." + str(p["pinNumber"])
                if pin in observed:
                    raise ValueError("duplicate pin " + pin)
                n = p.get("net")
                nc = p.get("noConnected")
                if (
                    not isinstance(n, str)
                    or type(nc) != bool
                    or bool(n) == nc
                    or p.get("netUnresolved")
                    or p.get("netAmbiguous")
                ):
                    errors.append([pin, "unresolved/ambiguous or invalid NC"])
                    n = "?"
                elif nc:
                    n = "-"
                observed[pin] = n
                where[pin] = page
                if n not in ("-", "?"):
                    nets[n].append(pin)
        if not part_count:
            raise ValueError("no parts in " + page)
    for p in sorted(set(observed) | set(wanted)):
        if observed.get(p) != wanted.get(p):
            errors.append([p, "net", wanted.get(p), observed.get(p)])
    if not spec.get("groups"):
        raise ValueError("need one or more topology assertions")
    for label, groups in spec["groups"].items():
        # Each sublist shares copper. Adjacent sublists must be different named nets.
        if len(groups) < 2 or not label:
            raise ValueError("no separated sides in " + label)
        sides = []
        for g in groups:
            if not isinstance(g, list) or len(set(g)) != len(g) or len(g) < 2:
                raise ValueError("bad group " + label)
            found = {observed.get(k) for k in g}
            if len(found) != 1 or found.intersection({None, "?", "-"}):
                errors.append([label, "missing endpoint or split group", g])
            else:
                sides.extend(found)
        if len(set(sides)) != len(sides):
            errors.append([label, "bypassed series element or merged domains", sides])
    for ref, attrs in spec.get("parts", {}).items():
        if not attrs or set(attrs) - {
            "manufacturerId",
            "supplierId",
            "value",
            "footprint",
            "addIntoBom",
        }:
            raise ValueError("bad attribute spec")
        c = parts.get(ref, {})
        for k, v in attrs.items():
            live = (
                c.get("otherProperty", {}).get("Value")
                if k == "value"
                else c.get("footprint", {}).get("name")
                if k == "footprint"
                else c.get(k)
            )
            if v in ("", None) or live != v:
                errors.append([ref, k, v, live])
    out.update(
        parts=len(parts),
        pins=len(observed),
        nc=sum(v == "-" for v in observed.values()),
        namedNets=len(nets),
        paths=len(spec["groups"]),
        componentChecks=len(spec.get("parts", {})),
    )
    out["singlePinNets"] = {k: v for k, v in nets.items() if len(v) == 1}
    out["crossPage"] = {
        k: sorted({where[p] for p in v})
        for k, v in sorted(nets.items())
        if len({where[p] for p in v}) > 1
    }
    out["endpoints"] = dict(sorted(nets.items()))
    return out


def footprints(path, pages, expected):
    """Compare symbol pin numbering to PAD.num in a native project export. No PCB needed."""
    from zipfile import BadZipFile

    from board_data import documents

    seen = {}
    try:
        for meta, records in documents(path):
            if meta["docType"] != "FOOTPRINT":
                continue
            uid = meta["uuid"]
            if uid in seen:
                raise ValueError("duplicate footprint " + uid)
            seen[uid] = Counter(str(p["num"]) for _, p in records["PAD"])
    except BadZipFile as exc:
        raise ValueError("bad native archive") from exc
    if not seen:
        raise ValueError("no footprint documents")
    count = 0
    problems = []
    multi = {}
    for obj in pages.values():
        for c in obj.get("result", obj)["components"]:
            if c.get("componentType") != "part" or c.get("addIntoPcb") is False:
                continue
            r = c["designator"]
            uid = c["footprint"]["uuid"]
            actual = seen.get(uid, {})
            count += sum(actual.values())
            want = {str(p["pinNumber"]) for p in c["pins"]}
            if set(actual) != want:
                problems.append(
                    [
                        r,
                        "missing/extra pad numbers",
                        sorted(want - set(actual)),
                        sorted(set(actual) - want),
                    ]
                )
            rep = {n: m for n, m in actual.items() if m > 1}
            if rep:
                multi[r] = rep
    for r in sorted(multi.keys() | expected.keys()):
        if multi.get(r) != expected.get(r):
            problems.append(
                [r, "unreviewed pad multiplicity", multi.get(r), expected.get(r)]
            )
    return {"physicalPads": count, "repeatedPadNumbers": multi, "issues": problems}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("intent", type=Path)
    a.add_argument("constraints", type=Path)
    a.add_argument("pages", nargs="+", type=Path)
    a.add_argument("--archive", type=Path)
    args = a.parse_args()
    try:
        if len({p.name for p in args.pages}) != len(args.pages):
            raise ValueError("duplicate file names")
        docs = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in args.pages}
        spec = json.loads(args.constraints.read_text(encoding="utf-8"))
        report = check(pins(args.intent), docs, spec)
        if args.archive:
            info = footprints(args.archive, docs, spec.get("repeatedPadNumbers", {}))
            report["errors"].extend(info.pop("issues"))
            report.update(info)
        elif "repeatedPadNumbers" in spec:
            report["errors"].append(
                ["archive", "missing native export for pad count check"]
            )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(bool(report["errors"]))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, csv.Error) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
