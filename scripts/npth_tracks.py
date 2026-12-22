"""Offline check of footprint round NPTH to straight copper traces on every layer."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from board_data import need, number, MM, LAYERS
from route_receipt import records

def holes(board):
    found=[]
    ids=set()
    need(board["componentsAvailability"]=="available" and board["components"],"component dump required")
    for comp in board["components"]:
        for p in comp["pads"]:
            if p["layer"]!=12:
                need(p["layer"] in (1,2) and (not p.get("hole") or p.get("metallization") is True), "unknown or non-through hole")
                continue
            need(type(p.get("metallization")) is bool,"unknown plating")
            if p["metallization"]:
                continue
            h=p.get("hole")
            need(p["availability"].get("hole")=="available" and type(h) is list and len(h)==2
                 and h[0]=="ROUND" and number(h[1])>0,"unsupported footprint NPTH, inspect drill separately")
            ident=p["primitiveId"]
            need(ident and ident not in ids and not p.get("net"),"duplicate or net-bearing NPTH")
            ids.add(ident)
            found.append((comp["designator"]+"."+str(p["padNumber"]),ident,
                          number(p["x"])*MM,number(p["y"])*MM,h[1]*MM))
    return found

def nearest(px,py,x,y,u,v):
    dx,dy=u-x,v-y
    norm=dx*dx+dy*dy
    need(norm>0,"degenerate trace")
    t=max(0,min(1,((px-x)*dx+(py-y)*dy)/norm))
    return x+dx*t,y+dy*t

def screen(drills,rows,minimum):
    need(number(minimum)>0,"positive hole-to-trace rule in mm required")
    lines=[]
    for i,r in enumerate(rows):
        need(r and r[0] in ("l","v"),"unsupported route row")
        if r[0]=="v":
            need(len(r)==7 and r[2]==12 and all(math.isfinite(number(x)) for x in r[3:])
                 and r[3]>r[4]>0,"invalid via row")
            continue
        k,n,l,w,x,y,u,v=r
        need(type(l) is int and l in LAYERS and number(w)>0 and type(n) is str,"invalid line")
        pts=[number(c) for c in (x,y,u,v)]
        need(pts[:2]!=pts[2:],"zero-length line")
        lines.append((i,n,l,w,pts))
    need(lines,"no traces")
    details=[];violations=[]
    for name,ident,a,b,d in drills:
        need(number(d)>0 and math.isfinite(number(a)) and math.isfinite(number(b)),"invalid drill")
        best=None
        for i,n,l,w,pts in lines:
            x,y=nearest(a,b,*pts)
            gap=math.hypot(x-a,y-b)-(w+d)/2
            hit=dict(pad=name,primitive=ident,drill_mm=d,centre_mm=[a,b],net=n,layer=l,
                     line_row=i,closest_centreline_mm=[x,y],width_mm=w,edge_gap_mm=gap)
            if gap<minimum-1e-10:violations.append(hit)
            if best is None or gap<best["edge_gap_mm"]:best=hit
        details.append(best)
    return dict(rule_mm=minimum,line_count=len(lines),hole_count=len(drills),closest=details,
                violations=violations,scope="Straight lines vs round NPTH in footprints. No copper pours, "
                "teardrops, via annuli, standalone holes or slots. Check native rules and drill/CAM separately.")

def audit(board,rows,minimum):
    cap=board["capture"];c=board["copper"]
    need(cap["identityVerified"] is True and cap["documentType"]=="pcb"
         and cap["projectUuid"] and cap["documentUuid"],"unverified PCB")
    need(board["copperLayers"]==4 and c["arcsAvailable"] is True and not c["arcs"]
         and all(c["availability"].get(n)=="available"for n in ("routing","vias")),"unsupported route capture")
    return dict(screen(holes(board),records(board) if rows is None else rows,minimum),
                project=cap["projectUuid"],pcb=cap["documentUuid"],
                surface_hole_metadata_check_drill=[comp["designator"]+"."+str(p["padNumber"])
                  for comp in board["components"]for p in comp["pads"]if p["layer"]!=12 and p.get("hole")],
                input="as_read" if rows is None else "supplied_plan_at_dump_hole_positions")

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("board",type=Path)
    ap.add_argument("--plan",type=Path,help="entire route list in mm, footprint holes fixed at dump positions")
    ap.add_argument("--min-mm",type=float,required=True)
    opt=ap.parse_args()
    b=opt.board.read_bytes();p=opt.plan.read_bytes() if opt.plan is not None else None
    routes=json.loads(p) if p is not None else None
    need(p is None or isinstance(routes,list),"plan must be an array")
    result=audit(json.loads(b),routes,opt.min_mm)
    result["board_sha256"]=hashlib.sha256(b).hexdigest()
    if p is not None:result["plan_sha256"]=hashlib.sha256(p).hexdigest()
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit(int(bool(result["violations"])))
