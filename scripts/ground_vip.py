"""Read-only EasyEDA 4-layer ground via-in-pad screen. Never establishes fill/cap processing."""
from pathlib import Path
from zipfile import ZipFile
import argparse, json
import shapely as sh
from assembly_windows import digest, read, plate
from board_data import MM, need, number
from footprint_cam import drills, nominal_copper
from copper_film import Film, FILES, parts
from return_vias import circle_key, drill_union
from through_drills import inventory

def check_contact(v, key, pad, net, side, foil, reverse, ground):
    need(net and net == v["net"], "different or missing net")
    pt=sh.Point(number(v["x"])*MM,number(v["y"])*MM)
    dia,bore=(number(v[k])*MM for k in ("diameter","holeDiameter"))
    need(0<bore<dia and pad.is_valid and pad.area>0,"bad drill, via or pad")
    outer=pt.buffer(dia/2,quad_segs=64)
    hole=pt.buffer(bore/2,quad_segs=64)
    need(pad.covers(outer),"via rim exceeds pad "+key)
    ring=pt.buffer((dia+bore)/4,quad_segs=64).exterior
    need(ground.covers(ring),"via not on selected drilled ground island "+key)
    need(foil["metal"].covers(ring) and reverse["metal"].covers(ring),"incomplete annulus "+key)
    need(foil["mask"].covers(hole) and foil["paste"].covers(hole),"expected entire bore inside solder and paste openings "+key)
    need(not reverse["mask"].intersects(hole) and not reverse["paste"].intersects(hole),"backside exposed or double-sided pad "+key)
    return dict(pin=key,face=side,net=net,id=v["primitiveId"],xy_mm=list(pt.coords[0]),
                outer_mm=dia,drill_mm=bore,rim_margin_mm=outer.distance(pad.boundary),
                drill_to_pad_edge_mm=hole.distance(pad.boundary),
                nominal_paste_on_pad_mm2=foil["paste"].intersection(pad).area,
                nominal_mask_open_mm2=foil["mask"].intersection(pad).area)

def allowed(rows,expected):
    need(expected and len(set(expected))==len(expected) and all(isinstance(k,str) and k.strip() for k in expected),"bad pin allowlist")
    names=[r["pin"] for r in rows]
    need(len(names)==len(set(names)) and set(names)==set(expected),"unlisted, missing or multiple vias in a specified pad")
    return sorted(rows,key=lambda r:r["pin"])

def edge_contact(v, key, pad, net, side, foil, reverse, ground):
    """Report a rim touching a land while the bore is outside its copper. Keep open for DFM."""
    need(net and net == v["net"], "different or missing net on edge via")
    pt=sh.Point(number(v["x"])*MM, number(v["y"])*MM)
    dia,bore=(number(v[k])*MM for k in ("diameter","holeDiameter"))
    need(0<bore<dia and pad.is_valid and pad.area>0,"bad drill, via or pad")
    rim=pt.buffer((dia+bore)/4,quad_segs=64).exterior
    need(ground.covers(rim) and foil["metal"].covers(rim) and reverse["metal"].covers(rim),
         "edge via has incomplete annulus or ground return")
    gap=pad.distance(pt)
    need(bore/2 < gap <= dia/2,"not an edge contact with bore outside land "+key)
    def separation(geom):
        need(not geom.is_empty and geom.is_valid,"missing or invalid opening film")
        return geom.distance(pt)-bore/2
    return dict(pin=key,face=side,net=net,id=v["primitiveId"],xy_mm=list(pt.coords[0]),
                outer_mm=dia,drill_mm=bore,pad_to_annulus_signed_mm=gap-dia/2,
                pad_to_bore_signed_mm=gap-bore/2,mask_to_bore_signed_mm=separation(foil["mask"]),
                paste_to_bore_signed_mm=separation(foil["paste"]),
                opposite_mask_to_bore_signed_mm=separation(reverse["mask"]),
                opposite_paste_to_bore_signed_mm=separation(reverse["paste"]),
                unresolved=True)


def audit(board,cam,receipt,pins,net="GND",edge=()):
    need(not set(pins).intersection(edge),"a pad cannot be both nominated and edge-only")
    edge_rows=[]
    data=read(board)
    meta=read(receipt)
    ids={f.name:digest(f) for f in (board,cam,receipt)}
    need(len(ids)==3 and all(meta["sha256"][p.name]==ids[p.name] for p in (board,cam)),"stale receipt")
    cap=data["capture"]
    need(cap["identityVerified"] is True and cap["projectUuid"]==data["project"] and cap["documentUuid"]==meta["pcb"]
         and data["copperLayers"]==4 and data["componentsAvailability"]=="available"
         and set(data["copper"]["availability"].values())=={"available"} and not meta["unresolved_references"],"incomplete or stale board")
    plane=meta["plane_via_contacts"][net]
    need(plane["layer"]==15 and plane["via_count"]==plane["connected_vias"]>0,"unconfirmed main L2 ground")
    inv=inventory(cam)
    with ZipFile(cam)as z:
        a,b=plate(True,data,z),plate(False,data,z)
        def holes(k):
            return drills(z.read("Drill_"+k+"_Through.DRL").decode("utf-8-sig"))
        ph,nh=holes("PTH"),holes("NPTH")
        raw=z.read(FILES["L2"]).decode("utf-8-sig")
        g=nominal_copper(Film(raw).copper,nh)[0].difference(drill_union(ph+nh))
    ground=max(parts(g),key=lambda w:w.area)
    vias=[v for v in data["copper"]["vias"] if v["net"]==net]
    need(len(vias)==plane["via_count"],"unexpected ground via count")
    rows=[]
    info={(c["designator"],p["primitiveId"]):p for c in data["components"] for p in c["pads"]}
    faces=[]
    for f,opp in [(a,b),(b,a)]:
        faces.append((f,opp,sh.STRtree([pad for pad,_ in f["rows"]])))
    for v in vias:
        pt,ring=circle_key(v,ph)
        need(ground.covers(ring),"GND via annulus not on largest drilled L2 region")
        for f,opp,tree in faces:
            for i in tree.query(pt,predicate="dwithin",distance=v["diameter"]*MM/2):
                pad,q=f["rows"][i]
                if q["type"]!="smd":continue
                key=q["ref"]+"."+str(q["pin"])
                padnet=info[q["ref"],q["id"]]["net"]
                if key in edge:
                    edge_rows.append(edge_contact(v,key,pad,padnet,f["face"],f,opp,ground))
                    continue
                rows.append(check_contact(v,key,pad,padnet,f["face"],f,opp,ground))
    need(all(ids[f.name]==digest(f) for f in (board,cam,receipt)),"inputs changed")
    need(pins or edge,"specify at least one pad")
    return dict(rows=allowed(rows,pins) if pins or rows else [],
                unresolved_edges=allowed(edge_rows,edge) if edge else [],sha256=ids,pcb=meta["pcb"],ground_vias=len(vias),inventory=inv,
                fabrication_review_required=True,
                scope="Single via per nominated SMD pad, L2 ground, no opposite opening. Nominal CAM only. Confirm filled/capped process, flatness, solderability and current separately.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ["board","cam","receipt"]:p.add_argument(arg,type=Path)
    p.add_argument("pins",nargs="*")
    p.add_argument("--edge",action="append",default=[],help="report one pad-edge risk per argument, exit 2 if present")
    p.add_argument("--net",default="GND")
    report=audit(**vars(p.parse_args()))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report["unresolved_edges"]:
        raise SystemExit(2)
