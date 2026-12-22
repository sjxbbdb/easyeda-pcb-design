"""Offline same-face copper review when ordered net-path is ambiguous.
Manifests name the expected physical pad count, endpoints and intermediate pads.
Does not test through-board bypasses or infer electrical current direction.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile
from shapely import box
from board_data import MM, number, need, LAYERS
from copper_film import Film, FILES, parts
from footprint_cam import drills, nominal_copper


def order_test(copper, contacts, margin):
    need(0<=number(margin)<=.5 and len(contacts)>=3, "invalid extension or path")
    need(all(copper.buffer(.001).covers(p) for p in contacts), "contact not covered by face")
    result=[]
    for i in range(1,len(contacts)-1):
        cut=contacts[i].buffer(margin) if margin else contacts[i]
        need(all(i==j or cut.disjoint(p) for j,p in enumerate(contacts)), "cut touches another pad")
        pieces=parts(copper.difference(cut))
        def locate(p):
            found=[k for k,g in enumerate(pieces) if g.covers(p.centroid)]
            need(len(found)==1,"ambiguous terminal after cut")
            return found[0]
        left={locate(p) for p in contacts[:i]}
        right={locate(p) for p in contacts[i+1:]}
        result.append("bypass" if left&right else "separated" if len(left)==len(right)==1 else "ambiguous")
    return result


def check(board, films, jobs, flashes):
    need(board["capture"]["identityVerified"] is True and board["capture"]["documentType"]=="pcb"
         and board["componentsAvailability"]=="available" and board["copperLayers"]==4, "incomplete capture")
    padmap={}
    for part in board["components"]:
        for p in part["pads"]:
            padmap.setdefault(part["designator"]+"."+p["padNumber"],[]).append(p)
    def rect(p):
        need(p["shape"][0]=="RECT" and not any(p["shape"][3:]) and not p.get("specialPad")
             and abs(math.remainder(number(p["rotation"]),90))<1e-5,"unsupported pad shape")
        x,y,w,h=(number(p[f])*MM for f in ("x","y","width","height"))
        need(w>0 and h>0,"missing pad dimensions")
        expected=box(x-w/2,y-h/2,x+w/2,y+h/2)
        hits=[g for point,g in flashes[p["layer"]] if math.dist((x,y),point)<.006]
        need(len(hits)==1 and hits[0].hausdorff_distance(expected)<.006,
             "missing, ambiguous or inconsistent physical land")
        return hits[0]
    rows=[]
    need(jobs,"no path selected")
    for job in jobs:
        keys=job["pads"]
        need(len(set(keys))==len(keys) and len(keys)>=3,"need distinct addresses")
        pads=[padmap[k] for k in keys]
        need([len(p) for p in pads]==job["counts"] and all(len(p)==1 for p in pads[:-1]),
             "unexpected repeated pad or ambiguous start/waypoint")
        flat=sum(pads,[])
        need(len({p["primitiveId"] for p in flat})==len(flat),"duplicate physical contact ID")
        layer=job["layer"]
        need(layer in (1,2) and job["net"] and all(p["layer"]==layer and p["net"]==job["net"]
             for p in flat),"face or net mismatch")
        rects=list(map(rect,flat))
        hits=[g for g in films[layer] if g.covers(rects[0].centroid)]
        need(len(hits)==1,"missing or ambiguous starting copper")
        face=hits[0]
        for last in pads[-1]:
            chain=rects[:len(keys)-1]+[rect(last)]
            checkset=[dict(margin_mm=m,result=order_test(face,chain,m)) for m in (0,.015,.04)]
            rows.append(dict(path=job,end_id=last["primitiveId"],checks=checkset,
                             separated_at_all_cuts=all(set(r["result"])=={"separated"} for r in checkset)))
    return rows


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ("dump","cam","cam_review","jobs"):
        cli.add_argument(key,type=Path)
    a=cli.parse_args()
    board,prior,jobs=(json.loads(p.read_text(encoding="utf-8-sig")) for p in (a.dump,a.cam_review,a.jobs))
    need(prior["pcb"]==board["capture"]["documentUuid"] and
         all(prior["sha256"][p.name]==digest(p) for p in (a.dump,a.cam)), "different capture or artwork")
    with ZipFile(a.cam) as z:
        def text(name):
            need(z.namelist().count(name)==1,"missing or duplicate CAM file")
            return z.read(name).decode("utf-8-sig")
        holes=drills(text("Drill_NPTH_Through.DRL"))
        layers={layer:Film(text(FILES[LAYERS[layer]])) for layer in (1,2)}
        copper={layer:parts(nominal_copper(layers[layer].copper,holes)[0])
                for layer in (1,2)}
    rows=check(board,copper,jobs,{k:v.flashes["Pad"] for k,v in layers.items()})
    print(json.dumps(dict(rows=rows,pcb=prior["pcb"],inputs={k:digest(v) for k,v in vars(a).items()},
                          scope="Local positive artwork before PTH drilling. No electrical ordering, cross-layer or release verdict. Keep all route_cam findings."),indent=2))
    raise SystemExit(int(any(not r["separated_at_all_cuts"] for r in rows)))
