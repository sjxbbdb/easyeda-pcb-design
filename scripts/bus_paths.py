"""Measure explicit source-to-receiver series routes in a four-layer board dump.
A split into several nets at a series part must be specified. Excludes stubs.
Only acyclic outer-face line graphs and top-to-bottom plated through vias.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import shapely as sh
from board_data import need, number, MM
from route_receipt import records


def tree_path(rows, start, stop, span):
    """Terminal tuples are (layer, rectangle). All coordinates in mm."""
    wires=defaultdict(list)
    holes=[]
    for k,n,l,*p in rows:
        if k=="l":
            w,x,y,u,v=p
            need(l in (1,2) and w>0 and (x,y)!=(u,v),"require outer straight lines")
            wires[l].append(sh.LineString([(x,y),(u,v)]))
        else:
            d,h,x,y=p
            need(k=="v" and l==12 and d>h>0,"through via required")
            holes.append((x,y))
    need(wires and number(span)>0,"no signal lines or missing stack height")
    edges=defaultdict(dict)
    def connect(a,b,w,z):
        need(a!=b and b not in edges[a],"duplicate edge or zero length")
        edges[a][b]=edges[b][a]=(w,z)
    def vertex(l,xy):
        return (l,round(xy[0],5),round(xy[1],5))
    for l,ls in wires.items():
        union=sh.union_all(ls,grid_size=.00001)
        need(abs(union.length-sum(s.length for s in ls))<.00002*len(ls),"duplicate or overlapping centerlines")
        for seg in sh.get_parts(union):
            pts=list(seg.coords)
            for p,q in zip(pts,pts[1:]):
                # A through via can land midway on an unsplit segment on one face.
                # Only split at a centre ON the quantized centreline, never at a near miss.
                line=sh.LineString([p,q])
                a,b=vertex(l,p),vertex(l,q)
                inside={vertex(l,h)for h in holes if vertex(l,h) not in (a,b)
                        and line.distance(sh.Point(vertex(l,h)[1:]))<=1e-9}
                ordered=[a]+sorted(inside,key=lambda v:math.dist(a,v))+[b]
                for u,v in zip(ordered,ordered[1:]):
                    connect(u,v,math.dist(u,v),0)
    for xy in holes:
        top,bottom=(vertex(l,xy) for l in (1,2))
        need(top in edges and bottom in edges,"unresolved via endpoint on one or both faces")
        connect(top,bottom,0,1)
    def contact(end):
        l,g=end
        hits=[p for p,d in edges.items()if p[0]==l and len(d)==1 and g.contains(sh.Point(p[1:]))]
        need(len(hits)==1,"missing or ambiguous physical terminal")
        return hits[0]
    root,last=contact(start),contact(stop)
    need(root!=last,"identical endpoints")
    parent={root:None}
    stack=[root]
    while stack:
        p=stack.pop()
        for q in edges[p]:
            if q==parent[p]:
                continue
            need(q not in parent,"loop detected")
            parent[q]=p
            stack.append(q)
    need(len(parent)==len(edges),"disconnected track group")
    p=last
    planar=0.
    count=0
    while p!=root:
        q=parent[p]
        w,z=edges[p][q]
        planar+=w
        count+=z
        p=q
    full=sum(e[0] for group in edges.values()for e in group.values())/2
    return dict(xy_mm=planar,via_count=count,estimated_mm=planar+count*span,
                excluded_xy_mm=max(0,full-planar),excluded_vias=len(holes)-count)


def review(d,spec):
    cap=d["capture"]
    need(cap["identityVerified"] is True and cap["documentType"]=="pcb"
         and cap["documentUuid"]==spec["pcb"] and cap["projectUuid"]==spec["project"]
         and d["copperLayers"]==4 and d["componentsAvailability"]=="available"
         and d["copper"]["arcsAvailable"] is True and not d["copper"]["arcs"],"incorrect target or incomplete readback")
    need(spec["span"] and spec["source"] and number(spec["tolerance_mm"])>0 and len(spec["lanes"])>=2,"define scope, rules and clock")
    pads=defaultdict(list)
    for c in d["components"]:
        for p in c["pads"]:
            pads[c["designator"]+"."+p["padNumber"]].append(p)
    def terminal(ref,n):
        need(len(pads[ref])==1, "need unique terminal "+ref)
        p=pads[ref][0]
        need(p["net"]==n and p["layer"] in (1,2) and p["shape"][0]=="RECT"
             and not any(p["shape"][3:]) and not p.get("specialPad")
             and abs(math.remainder(p["rotation"],90))<1e-5,"unsupported terminal "+ref)
        x,y,w,h=[number(p[key])*MM for key in ("x","y","width","height")]
        need(w>0 and h>0,"invalid pad")
        return p["layer"],sh.box(x-w/2,y-h/2,x+w/2,y+h/2)
    tracks=defaultdict(list)
    for r in records(d):
        tracks[r[1]].append(r)
    used=set()
    lanes={}
    for label,chain in spec["lanes"].items():
        need(chain,"empty chain")
        parts=[]
        last=None
        for n,a,b in chain:
            need(n and n not in used,"missing or repeated signal")
            if last:
                need(a.rsplit(".",1)[0]==last.rsplit(".",1)[0] and a!=last,"broken series chain")
            last=b
            used.add(n)
            path=tree_path(tracks[n],terminal(a,n),terminal(b,n),spec["via_span_mm"])
            parts.append(dict(net=n,pins=[a,b],**path))
        lanes[label]=dict(parts=parts,**{k:sum(g[k]for g in parts) for k in path})
    clk=lanes[spec["clock"]]
    bad=[]
    for name,lane in lanes.items():
        lane["delta_to_clock_mm"]=lane["estimated_mm"]-clk["estimated_mm"]
        if abs(lane["delta_to_clock_mm"])>spec["tolerance_mm"]:
            bad.append(name)
    return dict(span=spec["span"],source=spec["source"],via_span_mm=spec["via_span_mm"],lanes=lanes,
                outside_budget=bad,equal_via_count=len({v["via_count"] for v in lanes.values()})==1,
                scope="Trace endpoints only. Excludes resistor body, package delay, pad fields and branch loading. Check all stubs, connectivity, reference copper, SI and actual stack separately.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("dump","rules"):
        cli.add_argument(name,type=Path)
    data=[p.read_bytes() for p in vars(cli.parse_args()).values()]
    r=review(*(json.loads(b.decode("utf-8-sig"))for b in data))
    r["sha256"]=[hashlib.sha256(b).hexdigest()for b in data]
    print(json.dumps(r,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(r["outside_budget"])))
