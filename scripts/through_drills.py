"""Read-only inventory of EasyEDA through drill files. Requires the footprint_cam dependencies."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from zipfile import ZipFile

from footprint_cam import drills


def reconcile(plated, unplated, via_subset=None):
    def index(rows):
        keys = {}
        for row in rows:
            x,y,w,length,dx,dy = row
            if (not all(map(math.isfinite, row)) or w <= 0 or length < w or
                    dx < 0 or dy < 0 or (dx and dy) or
                    abs(length-w-math.hypot(dx,dy)) > 1e-7):
                raise ValueError("invalid hole or unsupported oblique slot")
            key = x,y
            if key in keys:
                raise ValueError("duplicate centre in a single file")
            keys[key] = w,length,dx,dy
        return keys
    p = index(plated)
    u = index(unplated)
    if p.keys() & u.keys():
        raise ValueError("coincident plated and nonplated centres")
    v = index(via_subset or [])
    for xy, hole in v.items():
        if any(hole[2:]) or p.get(xy) != hole:
            raise ValueError("via not confirmed as an exact round plated subset")
    return dict(plated=len(p),nonplated=len(u),total_centres=len(p)+len(u),
                matched_via_subset=len(v) if via_subset is not None else None,
                via_diameters_mm=dict(Counter(str(t[0]) for t in v.values())),
                counted_once_xy_mm=sorted(v),
                scope="Through holes only. No size tolerance, hole-to-hole clearance or fabrication release.")


def match_pth_plan(plan, plated):
    """Match an independent source inventory to round PTHs. Never infer zero NPTH from file absence."""
    if (type(plan) is not dict or set(plan) != {"source","npth","pth_mm"} or
            not isinstance(plan["source"], str) or not plan["source"].strip() or
            plan["npth"] != [] or not isinstance(plan["pth_mm"], dict) or
            not plan["pth_mm"] or len(plan["pth_mm"]) != len(plated)):
        raise ValueError("need an independent nonempty PTH inventory and explicit empty NPTH list")
    remaining = list(plated)
    for label, row in plan["pth_mm"].items():
        if (not isinstance(label, str) or not label.strip() or not isinstance(row, list) or
                len(row) != 3 or not all(type(x) in (int, float) and math.isfinite(x) for x in row)
                or row[2] <= 0):
            raise ValueError("invalid source hole")
        found = [h for h in remaining if h[2] == h[3] and
                 math.dist(h[:2], row[:2]) <= .003 and abs(h[2]-row[2]) <= .003]
        if len(found) != 1:
            raise ValueError("expected one matching round PTH for " + label)
        remaining.remove(found[0])


def inventory(archive, *, pth_only_plan=None):
    with ZipFile(archive) as z:
        names = ["Drill_"+k+".DRL" for k in ("PTH_Through","NPTH_Through","PTH_Through_Via")]
        extras = [s for s in z.namelist() if s.lower().endswith((".drl", ".xln", ".exc")) and s not in names]
        if extras:
            raise ValueError("unhandled drill layers " + str(extras))
        for s in names:
            if z.namelist().count(s)>1:
                raise ValueError("duplicate file "+s)
        def read(s):
            if s not in z.namelist():
                return None
            raw = z.read(s).decode("utf-8-sig").replace("\r\n","\n")
            if pth_only_plan is not None and [line for line in raw.splitlines() if line.startswith(";TYPE=")] != [";TYPE=PLATED"]:
                raise ValueError("PTH-only inventory requires explicit plated drill data")
            return drills(raw)
        p,u,v = map(read,names)
        if pth_only_plan is not None:
            if p is None or u is not None:
                raise ValueError("PTH-only matching requires PTH present and NPTH file absent")
            report = reconcile(p, [], v)
            match_pth_plan(pth_only_plan, p)
            return dict(report, npth_basis="independent plan declares no NPTH",
                        source=pth_only_plan["source"], round_holes_matched=len(p))
        if p is None or u is None:
            raise ValueError("need both PTH and NPTH through files")
        return reconcile(p,u,v)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--pth-only-plan", type=Path, help="Independently verified round PTH source inventory with npth=[]")
    args = parser.parse_args()
    plan = None
    if args.pth_only_plan:
        def checked(pairs):
            if len(pairs) != len(dict(pairs)):
                raise ValueError("duplicate plan field")
            return dict(pairs)
        plan = json.loads(args.pth_only_plan.read_text(encoding="utf-8-sig"), object_pairs_hook=checked)
        if not isinstance(plan, dict):
            raise ValueError("invalid PTH plan")
    print(json.dumps(inventory(args.archive, pth_only_plan=plan),indent=2,allow_nan=False))
