"""Validate differential length across series resistors, tracking both half skew
and the full pair. Counts the entire bridge to the far FPC contact by design.
All dimensions in the output use mm. Does not assert impedance or propagation delay.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import shapely as sh
from board_data import need, number, MM
from bus_paths import tree_path
from route_receipt import records


def land(p):
    need(p["layer"] in (1,2) and p["shape"][0]=="RECT" and not p.get("specialPad")
         and not any(p["shape"][3:]) and abs(math.remainder(p["rotation"],90))<1e-6,
         "need orthogonal rectangular pads")
    x,y,w,h=[number(p[k])*MM for k in ("x","y","width","height")]
    need(w>0 and h>0,"invalid pad size")
    return p["layer"],sh.box(x-w/2,y-h/2,x+w/2,y+h/2).buffer(-min(w,h)*.12)


def section(rows, pads, refs, via_span):
    need(Counter(r for r,p in pads)==Counter(refs),"physical pin count or endpoint does not match")
    need(len({p["primitiveId"] for _,p in pads})==len(refs),"duplicate physical pin")
    ends=[]
    for ref,p in pads:
        face,g=land(p)
        ls=[sh.LineString([r[4:6],r[6:]]) for r in rows if r[0]=="l" and r[2]==face]
        need(ls and g.intersects(sh.union_all(ls)),ref+" contact missing")
        if any(g.contains(sh.Point(v)) for v in sh.line_merge(sh.union_all(ls,grid_size=.00001)).boundary.geoms):
            ends.append((ref,p["primitiveId"],face,g))
    # A via jump can produce several endpoints on a face. Only true pad contacts
    # may be used as endpoints. An intermediate contact cannot create a stub.
    need(len(ends)==2 and {r for r,*_ in ends}==set(refs),"ambiguous terminal or extra escape")
    path=tree_path(rows,ends[0][2:],ends[1][2:],via_span)
    need(path["excluded_xy_mm"]<.00001 and path["excluded_vias"]==0,"branched pair")
    return dict(pins=refs,terminal_ids={r:k for r,k,*_ in ends},**path)


def compare(groups, limit, spread):
    values=[]
    status={}
    issues=[]
    for name,pair in groups.items():
        need(set(pair)=={"P","N"},"specify both polarities")
        p,n=pair["P"],pair["N"]
        need(len(p)==len(n)==2,"requires two half paths")
        spans=[sum(number(i["estimated_mm"]) for i in lane) for lane in (p,n)]
        need(min(spans)>0,"nonpositive path length")
        values.extend(spans)
        parts=[abs(a["estimated_mm"]-b["estimated_mm"])for a,b in zip(p,n)]
        skew=abs(spans[0]-spans[1])
        for key,value in zip(("chip","connector","total"),[*parts,skew]):
            if value>limit:
                issues.append(name+"/"+key)
        counts=[sum(v["via_count"]for v in lane)for lane in (p,n)]
        if counts[0]!=counts[1]:
            issues.append(name+"/unequal_vias")
        status[name]=dict(lengths_P_N_mm=spans,skew_mm=skew,section_skew_mm=parts,mean_mm=sum(spans)/2,
                          via_counts_P_N=counts)
    means=[v["mean_mm"]for v in status.values()]
    full=max(values)-min(values)
    diff=max(means)-min(means)
    if diff>spread:
        issues.append("pair_mean_spread")
    if full>spread:
        issues.append("all_lane_spread")
    return dict(groups=status,pair_mean_spread_mm=diff,all_lane_spread_mm=full,issues=issues)


def analyze(board,spec):
    cap=board["capture"]
    c=board["copper"]
    need(cap["identityVerified"] is True and cap["projectUuid"]==spec["project"]
         and cap["documentUuid"]==spec["pcb"] and cap["documentType"]=="pcb"
         and board["copperLayers"]==4 and c["arcsAvailable"] is True and not c["arcs"]
         and board["componentsAvailability"]=="available" and c["availability"]["routing"]=="available"
         and c["availability"]["vias"]=="available","require complete same-board dump without arcs")
    span,limit,spread=[number(spec[k]) for k in ("via_span_mm","skew_mm","spread_mm")]
    need(min(span,limit,spread)>0 and spec["source"] and len(spec["pairs"])>=2,"missing basis")
    pads=defaultdict(list)
    for comp in board["components"]:
        for p in comp["pads"]:
            pads[p["net"]].append((comp["designator"]+"."+p["padNumber"],p))
    copper=defaultdict(list)
    for t in records(board):
        copper[t[1]].append(t)
    used=set()
    groups={}
    for name,lanes in spec["pairs"].items():
        groups[name]={}
        for sign,(chip,connector)in lanes.items():
            net,a,b=chip
            ext,d,e,*extra=connector
            need(b.rsplit(".",1)[0]==d.rsplit(".",1)[0] and b!=d and extra in ([],[e]),
                 "series pins or repeat contact invalid")
            group=[]
            for n,refs in ((net,[a,b]),(ext,[d,e,*extra])):
                need(n and n not in used and copper[n],"missing or repeated net "+str(n))
                used.add(n)
                group.append(dict(net=n,**section(copper[n],pads[n],refs,span)))
            groups[name][sign]=group
    return dict(spec=spec,lanes=groups,**compare(groups,limit,spread),
                scope="Centreline including bridge to far contact, via span estimated. Per-section and full skew reported separately. No pad or component delay, coupling, return-path or release verdict.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for label in ("dump","spec"):
        ap.add_argument(label,type=Path)
    inputs=[p.read_bytes()for p in vars(ap.parse_args()).values()]
    r=analyze(*(json.loads(q.decode("utf-8-sig"))for q in inputs))
    r["sha256"]=[sha256(q).hexdigest() for q in inputs]
    print(json.dumps(r,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(r["issues"])))
