"""Distinguish on-land endpoints from centreline pass-throughs on flagged rectangular pads.
This is a read-only classifier. Retain the native report for electrical and assembly review.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

from shapely import Point, LineString
from board_data import MM, LAYERS, need, number
from copper_film import FILES, Film
from land_cut import match, rectangle


def describe(land, a, b, width):
    need(number(width)>0 and a.distance(b)>0 and land.is_valid and land.area>0 and land.equals(land.envelope),
         "a positive straight trace and rectangular land are required")
    line=LineString([a,b])
    signed=[p.distance(land.boundary) if land.covers(p) else -p.distance(land) for p in (a,b)]
    count=sum(x>0 for x in signed)
    if min(abs(x) for x in signed)<1.e-7:
        kind="edge"
    elif count==2:
        kind="contained"
    elif count==1:
        kind="terminates"
    elif line.intersects(land) and line.intersection(land).length>0:
        kind="crosses"
    else:
        kind="grazes" if line.distance(land)<=width/2 else "disjoint"
    return dict(kind=kind,width_mm=width,end_depths_mm=signed,deepest_end_margin_mm=max(signed)-width/2,
                centre_miss_mm=line.distance(land.centroid),nearest_end_to_centre_mm=min(p.distance(land.centroid)for p in (a,b)))


def resolve(t, pads, finding):
    hit=re.search(r"same-net pad (.+?) instead of terminating",finding["message"])
    need(hit and hit[1] in pads and len(pads[hit[1]])==1,"unknown or ambiguous pad address")
    key=hit[1]
    p=pads[key][0]
    layer=t["layer"]
    need(layer in (1,2) and p["layer"]==finding["layer"]==layer and
         p["net"] and p["net"]==t["net"]==finding["net"] and
         finding["designator"]+"."+p["padNumber"]==key,"mismatched layer, component or net")
    need(finding["primitives"]==[t["primitiveId"]] and
         math.dist([number(p[k]) for k in ("x","y")],[number(finding["at"][k]) for k in ("x","y")])<.008,
         "stale centre or track identifier")
    return key,p


def run(dump,cam,groups,check):
    src={k:sha256(f.read_bytes()).hexdigest() for k,f in
         (("dump",dump),("artwork",cam),("groups",groups),("check",check))}
    board,meta,report=[json.loads(p.read_text(encoding="utf-8-sig"))for p in (dump,groups,check)]
    need(src["dump"]==meta["sha256"][dump.name] and src["artwork"]==meta["sha256"][cam.name] and
         board["capture"]["identityVerified"] is True and board["capture"]["documentType"]=="pcb" and
         board["capture"]["documentUuid"]==meta["pcb"] and board["componentsAvailability"]=="available" and
         board["copperLayers"]==4 and board["copper"]["availability"]["routing"]=="available" and
         not (meta["mixed"] or meta["disjoint"] or meta["unclaimed"] or meta["unresolved_references"]),
         "wrong artwork or incomplete board")
    pads={}
    for c in board["components"]:
        for p in c["pads"]:
            pads.setdefault(c["designator"]+"."+p["padNumber"],[]).append(p)
    tracks={t["primitiveId"]:t for t in board["copper"]["lines"]}
    need(len(tracks)==len(board["copper"]["lines"]),"ambiguous track ID")
    rows=[]
    layers={}
    with ZipFile(cam)as z:
        for i,finding in enumerate(report["findings"],1):
            if finding["type"]!="track-over-pad":
                continue
            t=tracks[finding["primitives"][0]]
            key,p=resolve(t,pads,finding)
            layer=t["layer"]
            if layer not in layers:
                f=FILES[LAYERS[layer]]
                need(z.namelist().count(f)==1,"missing or ambiguous artwork")
                layers[layer]=Film(z.read(f).decode("utf-8-sig"))
            film=layers[layer]
            land=match(rectangle(p),film.flashes["Pad"])
            a,b=[Point(*[number(t[side+dim])*MM for dim in ("X","Y")]) for side in ("start","end")]
            width=number(t["lineWidth"])*MM
            need(film.copper.covers(LineString([a,b])) and film.copper.covers(land),"incomplete artwork coverage")
            rows.append(dict(index=i,pad=key,land_id=p["primitiveId"],track_id=t["primitiveId"],
                             net=p["net"],layer=LAYERS[layer],**describe(land,a,b,width)))
    need(len(rows)==report["summary"]["trackOverPad"],"missing track-over-pad rows")
    return dict(pcb=meta["pcb"],inputs=src,rows=rows,
                scope="Reported line centres against matched rectangular flashes only. Rounded coordinates in the native check are cross-checked. Inspect adjacent segments, width, fillet, PDN, paste and heat balance separately.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("dump","cam","groups","check"):
        parser.add_argument(k,type=Path)
    try:
        result=run(**vars(parser.parse_args()))
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    except (KeyError,TypeError,ValueError,OSError,IndexError) as exc:
        parser.error(str(exc))
    raise SystemExit(int(any(r["kind"] not in ("contained","terminates") for r in result["rows"])))
