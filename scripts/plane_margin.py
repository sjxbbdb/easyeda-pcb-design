"""Screen top-layer track projections against round holes/anti-pads.
Inputs are either a verified four-layer EasyEDA dump or candidate route rows (mm).
The result is not a substitute for measuring the re-poured reference plane.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import json
import math
from route_receipt import records


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inspect(rows, nets, clearance, minimum, ground="GND"):
    require(ground and nets and all(n and n!=ground for n in nets), "select L1 signal nets")
    require(all(math.isfinite(x) and x>=0 for x in (clearance,minimum)), "invalid margin")
    vias=[]
    tracks=[]
    for i,row in enumerate(rows):
        kind,n,layer,*dims=row
        require(all(type(x) in (float,int) and math.isfinite(x) for x in dims),"invalid row")
        require(isinstance(n,str),"invalid net")
        if kind=="v":
            outer,drill,x,y=dims
            require(layer==12 and 0<drill<outer,"invalid through via")
            radius=drill/2 if n==ground else outer/2+clearance
            vias.append((i,n,x,y,radius))
        else:
            require(kind=="l" and len(dims)==5 and dims[0]>0, "invalid line")
            if n in nets:
                require(layer==1,"non-L1 signal, check layer transition separately: "+n)
                tracks.append((i,n,*dims))
    require(vias and set(nets)=={t[1] for t in tracks}, "missing via inventory or selected signal")
    require(not any(v[1] in nets for v in vias),"selected signal includes transition via")
    results={}
    for i,n,w,x,y,u,v in tracks:
        a,b=u-x,v-y
        require(a*a+b*b>0,"zero length track")
        for j,via,c,d,radius in vias:
            k=max(0,min(1,((c-x)*a+(d-y)*b)/(a*a+b*b)))
            h=x+k*a
            g=y+k*b
            distance=math.hypot(h-c,g-d)-w/2-radius
            if n not in results or distance<results[n]["margin_mm"]:
                results[n]=dict(margin_mm=distance,line_row=i,via_row=j,
                                track_xy_mm=[h,g],via_xy_mm=[c,d],via_net=via,
                                exclusion_radius_mm=radius)
    return dict(closest=results,below_minimum=[k for k,r in results.items() if r["margin_mm"]<minimum],
                plane_net=ground,clearance_mm=clearance,minimum_mm=minimum,
                scope="Circular model for plated through vias only. Negative margin predicts overlap. Check real pours, non-plated holes, pad clearances, thermal reliefs, slots and borders separately.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("nets",nargs="+")
    cli.add_argument("--rows",action="store_true",help="read complete candidate row array instead of a dump")
    cli.add_argument("--ground",default="GND")
    cli.add_argument("--clearance",type=float,required=True,help="effective radial clearance beyond a non-ground via land, in mm")
    cli.add_argument("--minimum",type=float,required=True,help="chosen minimum signed margin in mm")
    args=cli.parse_args()
    data=args.source.read_bytes()
    src=json.loads(data.decode("utf-8-sig"))
    if args.rows:
        require(isinstance(src,list),"expected candidate row list")
        rows=src
    else:
        require(src["capture"]["identityVerified"] is True and src["capture"]["documentType"]=="pcb"
                and src["copperLayers"]==4 and src["copper"]["arcsAvailable"] is True and not src["copper"]["arcs"],
                "expected complete four-layer straight-track PCB capture")
        rows=records(src)
    result=inspect(rows,args.nets,args.clearance,args.minimum,args.ground)
    result["source_sha256"]=sha256(data).hexdigest()
    result["input"]="candidate" if args.rows else "dump"
    if not args.rows:
        result["pcb"]=src["capture"]["documentUuid"]
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(1 if result["below_minimum"] else 0)
