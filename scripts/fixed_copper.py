"""Check static solid EasyEDA fills against all plan line strips and plated holes.
Takes a complete board dump and optionally the full replacement route rows in mm.
No editor calls. Does not simulate repouring or replace native DRC.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from shapely import Polygon, LineString, Point
from board_data import MM, need, number
from route_receipt import records


def fixed_polygon(item):
    need(item["geometryAvailable"] is True and item["fillMode"]=="solid" and
         item["net"] and item["layer"] in (1,2,15,16), "unsupported static fill")
    pts=[]
    for token in item["source"]:
        if token=="L":
            need(len(pts)>=2 and len(pts)%2==0, "invalid vertex stream")
            continue
        pts.append(number(token)*MM)
    need(len(pts)>=6 and len(pts)%2==0, "invalid polygon")
    poly=Polygon(list(zip(pts[::2],pts[1::2])))
    need(poly.is_valid and poly.area>0 and number(item["lineWidth"])>=0, "invalid static fill")
    return poly.buffer(item["lineWidth"]*MM/2,quad_segs=64)


def inspect(fills, rows, copper_min, drill_min):
    need(number(copper_min)>0 and number(drill_min)>0 and rows,"need clearances and full plan")
    issues=[]
    closest=[]
    shapes=[fixed_polygon(v) for v in fills]
    for i,(f,poly) in enumerate(zip(fills,shapes)):
        findings=[]
        def measure(feature, target, gap, required, other):
            rec=dict(fill=f["primitiveId"],net=f["net"],layer=f["layer"],other_net=other,
                     feature=feature,target=target,gap_mm=gap,minimum_mm=required)
            findings.append(rec)
            if gap<required:
                issues.append(rec)
        for j,(kind,n,layer,*vals) in enumerate(rows):
            need(isinstance(n,str) and all(type(x) in (int,float) and math.isfinite(x) for x in vals),"bad route")
            if kind=="v":
                dia,drill,x,y=vals
                need(layer==12 and dia>drill>0,"unsupported via")
                if n!=f["net"]:
                    distance=Point(x,y).distance(poly)
                    measure("via",j,distance-dia/2,copper_min,n)
                    measure("drill",j,distance-drill/2,drill_min,n)
            else:
                w,x,y,u,v=vals
                need(kind=="l" and w>0 and layer in (1,2,15,16) and (x,y)!=(u,v),"unsupported line")
                if layer==f["layer"] and n!=f["net"]:
                    measure("line",j,LineString([(x,y),(u,v)]).distance(poly)-w/2,copper_min,n)
        for k in range(i):
            g=fills[k]
            if g["layer"]==f["layer"] and g["net"]!=f["net"]:
                measure("fill",g["primitiveId"],shapes[k].distance(poly),copper_min,g["net"])
        if findings:
            closest.append(min(findings,key=lambda r:r["gap_mm"]-r["minimum_mm"]))
    return dict(fills=len(fills),violations=issues,closest=closest,
                scope="Foreign-net solid fill vs straight lines, through vias and other solid fills. Negative values indicate incursion. Verify pads, mechanical features, teardrops, dynamic planes and net-specific rules separately.")


def via_holes(rows, gap):
    need(number(gap)>0,"need positive drill edge gap")
    holes=[]
    closest=None
    violations=[]
    for i,r in enumerate(rows):
        if r[0]!="v":
            continue
        _,n,l,w,d,x,y=r
        need(l==12 and number(w)>number(d)>0 and all(math.isfinite(number(t)) for t in [x,y]),"unsupported hole")
        for k,t,h,u,v in holes:
            actual=math.hypot(x-u,y-v)-(d+h)/2
            info=dict(net=n,other_net=t,rows=[i,k],gap_mm=actual,minimum_mm=gap)
            if closest is None or actual<closest["gap_mm"]:
                closest=info
            if actual<gap-1e-9:
                violations.append(info)
        holes.append((i,n,d,x,y))
    return dict(holes=len(holes),closest=closest,violations=violations,
                scope="Through via holes, including same-net. Check footprint holes, NPTH and slots separately.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dump",type=Path)
    cli.add_argument("--rows",type=Path,help="full candidate in route_receipt mm format")
    cli.add_argument("--copper",type=float,required=True)
    cli.add_argument("--drill",type=float,required=True)
    cli.add_argument("--hole-gap",type=float,help="minimum between drill edges, including same net")
    args=cli.parse_args()
    data=args.dump.read_bytes()
    d=json.loads(data.decode("utf-8-sig"))
    c=d["copper"]
    need(d["capture"]["documentType"]=="pcb" and d["capture"]["identityVerified"] is True and
         d["copperLayers"]==4 and c["availability"]["fills"]=="available" and
         c["arcsAvailable"] is True and not c["arcs"],"need verified four-layer straight-track dump")
    raw=args.rows.read_bytes() if args.rows else None
    plan=records(d) if raw is None else json.loads(raw.decode("utf-8-sig"))
    result=inspect(c["fills"],plan,args.copper,args.drill)
    if args.hole_gap is not None:
        result["hole_pairs"]=via_holes(plan,args.hole_gap)
    result.update(pcb=d["capture"]["documentUuid"],dump_sha256=hashlib.sha256(data).hexdigest(),
                  rows_sha256=hashlib.sha256(raw).hexdigest() if raw is not None else None)
    print(json.dumps(result,indent=2))
    raise SystemExit(int(bool(result["violations"] or result.get("hole_pairs",{}).get("violations"))))
