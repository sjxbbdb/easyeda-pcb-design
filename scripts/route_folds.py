"""Screen folded traces returning to their own through via, using centreline distance along the same face.
Reports proximity, not DRC. Inspect the actual pad, teardrop, track and CAM after refilling.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import heapq
import json
import math
from pathlib import Path
import shapely as sh
from route_receipt import records
from board_data import need, number, LAYERS


def parallel_offsets(items,n,l):
    """Same-layer parallel runs with a shared centreline-width corridor, excluding coincident axes."""
    if len(items)<2:
        return []
    geoms=[g for _,g,_ in items]
    tree=sh.STRtree(geoms)
    found=[]
    for j,(row,g,radius) in enumerate(items):
        (x0,y0),(x1,y1)=g.coords
        length=g.length
        ux,uy=(x1-x0)/length,(y1-y0)/length
        for h in sorted(tree.query(g,predicate="dwithin",distance=radius+1e-9)):
            if h>=j:
                continue
            other,line,r=items[h]
            a,b=[(x-x0,y-y0) for x,y in line.coords]
            normals=[x*uy-y*ux for x,y in (a,b)]
            if abs(normals[1]-normals[0])>1e-8:
                continue
            offset=abs(normals[0])
            if not 1e-8<offset<=min(radius,r)+1e-9:
                continue
            low,high=sorted(x*ux+y*uy for x,y in (a,b))
            shared=min(length,high)-max(0.0,low)
            if shared>1e-5:
                found.append(dict(net=n,layer=l,rows=[other,row],offset_mm=offset,shared_mm=shared))
    return found


def screen(rows,nets,margin,local):
    need(number(margin)>=0 and number(local)>0 and nets and all(nets),"supply nets and thresholds")
    vias=defaultdict(list)
    wires=defaultdict(list)
    gaps=[]
    overlaps=[]
    offsets=[]
    for i,(kind,n,l,w,*xy) in enumerate(rows):
        if n not in nets:
            continue
        need(number(w)>0 and all(math.isfinite(number(x)) for x in xy),"bad data")
        if kind=="v":
            h,x,y=xy
            need(l==12 and w>h>0,"invalid via")
            vias[n].append((i,sh.Point(round(x,5),round(y,5)),w/2))
        else:
            need(kind=="l" and l in LAYERS and len(xy)==4,"unknown layer or feature")
            g=sh.set_precision(sh.LineString([xy[:2],xy[2:]]),.00001)
            need(g.length>0,"collapsed centreline")
            wires[n,l].append((i,g,w/2))
    need({n for n,l in wires}==set(nets),"selected net missing")
    for (n,l),items in wires.items():
        offsets.extend(parallel_offsets(items,n,l))
        merged=sh.union_all([g for _,g,_ in items],grid_size=.00001)
        excess=sum(g.length for _,g,_ in items)-merged.length
        if excess>.00003*len(items):
            overlaps.append(dict(net=n,layer=l,extra_mm=excess))
        edges=defaultdict(list)
        for g in sh.get_parts(merged):
            pts=list(g.coords)
            for a,b in zip(pts,pts[1:]):
                edges[a].append(b)
                edges[b].append(a)
        for vi,pt,radius in vias[n]:
            dist={}
            heap=[]
            for a,ends in edges.items():
                for b in ends:
                    if a>=b or sh.LineString([a,b]).distance(pt)>1e-8:
                        continue
                    for k in (a,b):
                        heapq.heappush(heap,(pt.distance(sh.Point(k)),k))
            while heap:
                d,a=heapq.heappop(heap)
                if a in dist or d>local+1e-9:
                    continue
                dist[a]=d
                for b in edges[a]:
                    heapq.heappush(heap,(d+math.dist(a,b),b))
            for i,g,w in items:
                gap=g.distance(pt)-radius-w
                if gap>=margin or g.distance(pt)<1e-8:
                    continue
                foot=g.interpolate(g.project(pt))
                # Project on the actual subedge, so an unrelated same-net crossing cannot skip a fold.
                near=any(d+foot.distance(sh.Point(a))<=local+1e-9 and
                         any(sh.LineString([a,b]).distance(foot)<1e-8 for b in edges[a]) for a,d in dist.items())
                if not near:
                    gaps.append(dict(net=n,layer=l,via_row=vi,line_row=i,gap_mm=gap,
                                     via_mm=list(pt.coords[0]),projection_mm=list(foot.coords[0])))
    return dict(margin_mm=margin,ignore_local_mm=local,overlaps=overlaps,folds=gaps,offset_overlaps=offsets,
                scope="Per-face straight runs only. No pad or plane traversal. Row numbers are zero based, lines before vias. Review every flagged intended junction.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dump",type=Path)
    ap.add_argument("nets",nargs="+")
    ap.add_argument("--margin",type=float,required=True)
    ap.add_argument("--local",type=float,required=True)
    args=ap.parse_args()
    raw=args.dump.read_bytes()
    b=json.loads(raw)
    need(b["capture"]["identityVerified"] is True and b["copperLayers"]==4
         and b["copper"]["arcsAvailable"] is True and not b["copper"]["arcs"],"incomplete or unsupported capture")
    result=screen(records(b),args.nets,args.margin,args.local)
    print(json.dumps(dict(result,sha256=sha256(raw).hexdigest(),pcb=b["capture"]["documentUuid"]),indent=2))
    raise SystemExit(int(bool(result["folds"] or result["overlaps"] or result["offset_overlaps"])))
