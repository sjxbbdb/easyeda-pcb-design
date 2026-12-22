"""Review named L1 differential segments on an EasyEDA board dump, in mm.
Only simple unbranched centerlines and axis-aligned rectangular SMT contacts.
Use separate runs on the two sides of a series network.
"""
from collections import Counter
import argparse
import hashlib
import json
import math
from route_guard import index
from pathlib import Path
import shapely as sh
from board_data import MM, need, number
from route_receipt import records


def path_info(board, net, selectors, width):
    lines = []
    for row in records(board):
        if row[1] != net:
            continue
        kind, _, layer, w, *coords = row
        need(kind == "l" and layer == 1, net + " via or layer change")
        need(abs(w-width)<1e-5, net + " unexpected width")
        segment = sh.LineString([coords[:2],coords[2:]])
        need(segment.is_valid and segment.length>.00001, net+" degenerate segment")
        lines.append(segment)
    need(lines, net+" has no routed length")
    merged = sh.line_merge(sh.union_all(lines,grid_size=.00001))
    need(merged.geom_type=="LineString" and not merged.is_ring and merged.is_simple,
         net+" open, branched or cyclic centerline")
    need(abs(merged.length-sum(g.length for g in lines))<.00002*len(lines),net+" duplicate/overlap")
    endpoints = [sh.Point(merged.coords[i]) for i in (0,-1)]
    hits = [0,0]
    keys, ids = [], set()
    for part in board["components"]:
        for pad in part["pads"]:
            address = part["designator"]+"."+pad["padNumber"]
            if address in selectors:
                need(pad["net"]==net, address+" assigned to different nets")
            if pad["net"] != net:
                continue
            keys.append(address)
            need(pad["layer"]==1 and pad["shape"][0]=="RECT" and not any(pad["shape"][3:]) and not pad.get("specialPad")
                 and abs(math.remainder(number(pad["rotation"]),90))<1e-5, address+" unsupported pad")
            need(pad["primitiveId"] and pad["primitiveId"] not in ids, "invalid physical ID")
            ids.add(pad["primitiveId"])
            x,y,w,h = (number(pad[f])*MM for f in ("x","y","width","height"))
            need(min(w,h)>0,"invalid pad size")
            padbox = sh.box(x-w/2,y-h/2,x+w/2,y+h/2)
            # Require a real centerline crossing, not an edge graze.
            inside = padbox.buffer(-min(width/4,w/5,h/5))
            need(inside.intersects(merged),address+" uncontacted pad "+pad["primitiveId"])
            for j,p in enumerate(endpoints):
                hits[j] += int(inside.covers(p))
    need(hits==[1,1],net+" free or ambiguous endpoints")
    need(Counter(keys)==Counter(selectors),net+" physical pad inventory mismatch")
    return lines,dict(net=net,physical_pads=len(ids),pad_counts=dict(Counter(keys)),
                      length_mm=sum(g.length for g in lines))


def parallel(first,second,pitch,tolerance):
    """Sum union of collinear projections at the specified normal distance."""
    total = 0.
    for g in first:
        (x,y),(u,v) = g.coords
        dx,dy=(u-x)/g.length,(v-y)/g.length
        spans=[]
        for h in second:
            ((a,b),(c,d))=h.coords
            if abs(dx*(d-b)-dy*(c-a))>1e-5:
                continue
            if abs(abs(dx*(b-y)-dy*(a-x))-pitch)>tolerance:
                continue
            s,t = sorted((dx*(a-x)+dy*(b-y),dx*(c-x)+dy*(d-y)))
            spans.append((max(0,s),min(g.length,t)))
        stop=0.
        for s,t in sorted(spans):
            total+=max(0,t-max(stop,s))
            stop=max(stop,t)
    return total


def review(board, spec):
    cap=board["capture"]
    need(cap["identityVerified"] is True and cap["documentUuid"]==spec["pcb"] and spec["pcb"]
         and cap["projectUuid"]==spec["project"] and spec["project"] and cap["documentType"]=="pcb",
         "target mismatch")
    need(board["componentsAvailability"]=="available" and board["copper"]["arcsAvailable"] is True
         and not board["copper"]["arcs"],"require complete straight-track capture")
    index(board["copper"]["lines"])
    need(spec["span"] and spec["source"] and spec["pairs"],"define segment boundaries and source")
    w,p,tol,skew,spread,gap=(number(spec[k]) for k in (
        "width_mm","pitch_mm","pitch_tolerance_mm","skew_mm","spread_mm","interpair_gap_mm"))
    need(min(w,p,tol,skew,spread,gap)>0 and p-tol>w,"invalid rule values")
    seen=set()
    report=[]
    failures=[]
    previous=[]
    lengths=[]
    for pair in spec["pairs"]:
        need(len(pair)==2, "need two nets per pair")
        lanes=[]
        for net,contacts in pair.items():
            need(net and net not in seen and isinstance(contacts,list) and len(contacts)>=2, "invalid pair or selectors")
            seen.add(net)
            lanes.append(path_info(board,net,contacts,w))
        (left,L),(right,R)=lanes
        for a,b,info in ((left,right,L),(right,left,R)):
            info["parallel_fraction"]=parallel(a,b,p,tol)/info["length_mm"]
            lengths.append(info["length_mm"])
        distance=sh.union_all(left).distance(sh.union_all(right))-w
        err=abs(L["length_mm"]-R["length_mm"])
        if distance<=0 or err>skew+1e-5:
            failures.append("within-pair contact or skew: " + L["net"])
        geometry=sh.union_all(left+right)
        nearest=min((q.distance(geometry)-w for q in previous),default=None)
        if nearest is not None and nearest+1e-5<gap:
            failures.append("interpair gap: "+L["net"])
        previous.append(geometry)
        report.append(dict(lanes=[L,R],skew_mm=err,minimum_edge_gap_mm=distance,
                           edge_gap_to_earlier_pairs_mm=nearest))
    extent=max(lengths)-min(lengths)
    if extent>spread+1e-5:
        failures.append("length spread")
    return dict(span=spec["span"],source=spec["source"],pairs=report,spread_mm=extent,violations=failures,
                scope="Segment geometry only. Parallel fraction is diagnostic. Excludes pad copper, flares, planes, package delay and impedance. Check remaining segments separately.")


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dump",type=Path)
    cli.add_argument("rules",type=Path)
    data=[file.read_bytes() for file in vars(cli.parse_args()).values()]
    result=review(*(json.loads(b.decode("utf-8-sig")) for b in data))
    result["sha256"]=[hashlib.sha256(b).hexdigest() for b in data]
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(1 if result["violations"] else 0)
