"""Locate affected centre lines for same-layer spacing reviews on a verified four-layer dump."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import remainder
from pathlib import Path
import shapely as sh
from board_data import need, number, MM
from lane_spacing import selected, analyze as spacing


def mask_lands(board, names, moved):
    """Only straight rectangular SMD pads are supported. Use physical board extents."""
    need(board["componentsAvailability"] == "available", "missing components")
    lands = defaultdict(list)
    for comp in board["components"]:
        for p in comp["pads"]:
            if p["net"] not in names:
                continue
            need(comp["designator"] not in moved, "update affected signal pads before trial")
            need(p["shape"][0]=="RECT" and not any(p["shape"][3:]) and not p["specialPad"]
                 and p["layer"] in (1,2) and abs(remainder(number(p["rotation"]),90))<1e-6,
                 "unsupported signal pad")
            x,y,w,h = [number(p[k])*MM for k in ("x","y","width","height")]
            need(min(w,h)>0, "empty pad")
            lands[p["net"],p["layer"]].append(sh.box(x-w/2,y-h/2,x+w/2,y+h/2))
    need({n for n,l in lands}==names, "missing lane pads")
    return {k:sh.union_all(v) for k,v in lands.items()}


def measure(subject, neighbor, gap, pads, tolerance=.00001):
    """Directed length inside the other trace's clearance envelope. Merge before counting."""
    need(number(gap)>number(tolerance)>=0 and subject and neighbor,"positive gap and both tracks required")
    zones = {}
    fragments = []
    for curve,w in subject:
        if w not in zones:
            zones[w] = sh.union_all([g.buffer((w+v)/2+gap-tolerance,quad_segs=128)
                                     for g,v in neighbor])
        fragments.append(curve.intersection(zones[w]))
    total=sh.union_all(fragments)
    outside=sh.line_merge(total.difference(pads))
    runs=sorted([dict(length_mm=x.length,points_mm=list(x.coords))
                 for x in sh.get_parts(outside) if x.length>1e-9],
                key=lambda x:(-x["length_mm"],x["points_mm"]))
    return dict(affected_mm=total.length, outside_pad_mm=outside.length,
                under_pad_mm=max(0.,total.length-outside.length),
                longest_outside_mm=runs[0]["length_mm"] if runs else 0, runs=runs)


def analyze(board, spec, *, trial=None, moved=None):
    rows=selected(board,spec)
    if trial is not None:
        need(isinstance(moved,(dict,list,tuple,set)), "declare all trial component moves")
        rows=trial
    names={n for ns in spec["lanes"].values() for n in ns}
    screen=spacing(rows,spec)
    mask=mask_lands(board,names,moved or ())
    tracks=defaultdict(list)
    for k,n,l,w,*p in rows:
        if k=="l":
            tracks[n,l].append((sh.LineString([p[:2],p[2:]]),w))
    tests=[]
    for r in screen["minima"]:
        if not r["below_trace_limit"]:
            continue
        n,m=r["nets"]
        l=r["layer"]
        for a,b in ((n,m),(m,n)):
            if a not in names:
                continue
            hit=measure(tracks[a,l],tracks[b,l],r["trace_limit_mm"],
                        mask.get((a,l),sh.Polygon()))
            tests.append(dict(net=a,other=b,layer=l,gap_mm=r["gap_mm"],
                              limit_mm=r["trace_limit_mm"],**hit))
    return dict(spec=spec,trial=trial is not None,directed_results=tests,
                flagged_pairs=screen["review_count"],
                external_parallel_count=len(screen["external_parallel"]),
                scope="Directional geometry only. Threshold inset 0.00001 mm, round end caps approximated. "
                      "Same-net pad centres and outside spans are reported separately. "
                      "Do not sum across directions or neighbors. No pad waiver, via check, "
                      "parallel waiver, native check or field solution.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dump",type=Path)
    cli.add_argument("spec",type=Path)
    a=cli.parse_args()
    raw,rules=a.dump.read_bytes(),a.spec.read_bytes()
    result=analyze(json.loads(raw),json.loads(rules))
    result["sha256"]={"dump":sha256(raw).hexdigest(),"spec":sha256(rules).hexdigest()}
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit(int(bool(result["flagged_pairs"] or result["external_parallel_count"])))
