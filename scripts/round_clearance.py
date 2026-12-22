"""Recheck round pad vs through via on an outer face using metrics and the CAM film.
Use a route_cam report for the *same* board and ZIP. Does not waive PCB Check.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile
from shapely import Point
from board_data import MM, need, number
from copper_film import Film, FILES, parts
from footprint_cam import drills, nominal_copper
from route_cam import one


def measure(pad,via,features,minimum):
    need(number(minimum)>0 and pad["net"] and via["net"] and pad["net"]!=via["net"]
         and pad["layer"] in (1,2) and not pad.get("specialPad")
         and pad["shape"]==["ELLIPSE",pad["width"],pad["height"]]
         and number(pad["width"])==number(pad["height"])>0
         and number(via["diameter"])>number(via["holeDiameter"])>0,"require distinct nets, round land and through via")
    x,y,x1,y1=[number(v[k])*MM for v in (pad,via)for k in ("x","y")]
    p,q=Point(x,y),Point(x1,y1)
    a,b=one(features,p),one(features,q)
    need(a!=b,"same artwork island, inspect for a short")
    radius=pad["width"]*MM/2
    outer=via["diameter"]*MM/2
    for i,c,r in ((a,p,radius),(b,q,outer)):
        need(features[i].buffer(.005).covers(c.buffer(r,quad_segs=64)),"CAM land is too small or displaced")
    nominal=p.distance(q)-radius-outer
    boxgap=math.hypot(max(0,abs(x-x1)-radius),max(0,abs(y-y1)-radius))-outer
    metal=features[a].distance(features[b])
    return dict(pad_net=pad["net"],via_net=via["net"],layer=pad["layer"],required_mm=minimum,
                box_to_via_mm=boxgap,circle_to_via_mm=nominal,film_island_gap_mm=metal,
                below_minimum=min(nominal,metal)<minimum)


def check(board,cam,proof,ref,via,minimum):
    meta=json.loads(proof.read_text(encoding="utf-8-sig"))
    for f in (board,cam):
        need(hashlib.sha256(f.read_bytes()).hexdigest()==meta["sha256"][f.name],"different dump or artwork")
    data=json.loads(board.read_text(encoding="utf-8-sig"))
    need(data["capture"]["identityVerified"] is True and data["capture"]["documentUuid"]==meta["pcb"]
         and data["copperLayers"]==4,"wrong PCB")
    pad,=[p for c in data["components"] for p in c["pads"] if c["designator"]+"."+p["padNumber"]==ref]
    v,=[q for q in data["copper"]["vias"] if q["primitiveId"]==via]
    with ZipFile(cam) as z:
        def read(name):
            need(z.namelist().count(name)==1,"missing or repeated CAM file")
            return z.read(name).decode("utf-8-sig")
        plane={1:"L1",2:"L4"}[pad["layer"]]
        npth=drills(read("Drill_NPTH_Through.DRL"))
        copper=parts(nominal_copper(Film(read(FILES[plane])).copper,npth)[0])
    return dict(pcb=meta["pcb"],pad=ref,via=via,hashes=meta["sha256"],
                scope="One round pad and via only. Nominal exterior copper before PTH drill. Inspect mask, process tolerance and other clearances separately.",
                **measure(pad,v,copper,minimum))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("dump","cam","review"):
        cli.add_argument(name,type=Path)
    cli.add_argument("pad")
    cli.add_argument("via_id")
    cli.add_argument("--minimum",type=float,required=True)
    args=cli.parse_args()
    result=check(args.dump,args.cam,args.review,args.pad,args.via_id,args.minimum)
    print(json.dumps(result,indent=2))
    raise SystemExit(int(result["below_minimum"]))
