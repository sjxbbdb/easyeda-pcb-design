"""Preflight isolated through vias against BOTH existing outer Gerber layers and holes.
All geometry uses mm. Existing copper of any net is an obstacle. Does not model new
traces, intentional pad contacts, internal planes, board edge, masks or repouring.
"""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from shapely import Point
from assembly_windows import digest, read, bore
from board_data import need, number
from copper_film import FILES, Film
from footprint_cam import nominal_copper, drills
from plane_delta import read_rows


def screen(copper, holes, vias, copper_gap, hole_gap, bore_gap):
    need(set(copper)=={1,2} and all(not g.is_empty and g.is_valid for g in copper.values()),
         "two valid copper layers required")
    need(all(number(z)>0 for z in [copper_gap,hole_gap,bore_gap]) and vias,
         "provide three positive rule gaps and proposed vias")
    read_rows(vias,.0001)
    need(all(r[0]=='v' for r in vias),"through vias only")
    obstacles=[]
    for h in holes:
        x,y,w,length,dx,dy=[number(v) for v in h]
        need(0<w<=length and not (dx and dy),"unsupported hole shape")
        obstacles.append(bore(h))
    need(obstacles,"missing drill obstacles")
    out=[]
    for i,(_,net,_,d,b,x,y) in enumerate(vias):
        pt=Point(x,y)
        gaps={str(l):pt.distance(g) for l,g in copper.items()}
        hole=min(pt.distance(z) for z in obstacles)-b/2
        margins={l:dict(rim_mm=r-d/2,bore_mm=r-b/2) for l,r in gaps.items()}
        risks=[l for l,a in margins.items() if a["rim_mm"]<copper_gap or a["bore_mm"]<hole_gap]
        out.append(dict(index=i,net=net,xy_mm=[x,y],clearance=margins,
                        drill_to_existing_hole_mm=hole,review_layers=risks,review_drill=hole<bore_gap))
    return out


def audit(board,cam,receipt,plan,copper_gap,hole_gap,bore_gap):
    files=(board,cam,receipt,plan)
    ids={p.name:digest(p) for p in files}
    meta=read(receipt)
    data=read(board)
    cap=data["capture"]
    need(len(ids)==4 and all(meta["sha256"][p.name]==ids[p.name] for p in (board,cam))
         and data["copperLayers"]==4 and cap["identityVerified"] is True
         and cap["projectUuid"]==data["project"] and cap["documentUuid"]==meta["pcb"]
         and not meta["unresolved_references"],"stale or incomplete baseline")
    with ZipFile(cam) as z:
        def text(name):
            need(z.namelist().count(name)==1,"missing or duplicate file "+name)
            return z.read(name).decode("utf-8-sig")
        ph,nh=[drills(text("Drill_"+t+"_Through.DRL")) for t in ("PTH","NPTH")]
        copper={l:nominal_copper(Film(text(FILES[k])).copper,nh)[0] for l,k in ((1,"L1"),(2,"L4"))}
    rows=screen(copper,ph+nh,read(plan),copper_gap,hole_gap,bore_gap)
    need(all(ids[p.name]==digest(p) for p in files),"inputs changed")
    return dict(sha256=ids,rows=rows,review=any(r["review_layers"] or r["review_drill"] for r in rows),
                limits_mm=dict(copper=copper_gap,drill_to_copper=hole_gap,drill_to_drill=bore_gap),
                scope="Unedited baseline only. No net exceptions, no candidate-to-candidate or internal copper tests. Native DRC and new CAM required.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for f in ("board","cam","receipt","plan"):
        parser.add_argument(f,type=Path)
    for arg in ("copper-gap","hole-gap","bore-gap"):
        parser.add_argument("--"+arg,type=float,required=True)
    report=audit(**vars(parser.parse_args()))
    print(json.dumps(report,indent=2,ensure_ascii=False))
    if report["review"]:
        raise SystemExit(2)
