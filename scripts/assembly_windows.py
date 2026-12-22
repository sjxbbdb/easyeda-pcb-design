"""Screen EasyEDA four-layer artwork against the matching board, ENET and route_cam hashes."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
from zipfile import ZipFile
import shapely as sh
from board_data import MM, number, need
from copper_film import parts, Film
from footprint_cam import aperture, drills, nominal_copper
from enet_lands import compare, unique
from through_drills import inventory


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def ratio(g, thickness):
    need(number(thickness)>0 and g.is_valid and g.area>0 and g.length>0,"invalid aperture or thickness")
    return g.area/(g.length*thickness)


def attr(p):
    if p["shape"][0]=="POLYGON":
        xy=[number(v)*MM for v in p["shape"][1] if v!="L"]
        need(len(xy)>=6 and len(xy)%2==0,"malformed polygon")
        poly=sh.Polygon(list(zip(xy[::2],xy[1::2])))
        need(poly.is_valid and poly.area>0,"invalid copper polygon")
        return poly.envelope.centroid
    need(p["shape"][0] in ("RECT","OVAL","ELLIPSE"),"unsupported pad shape")
    return sh.Point(number(p["x"])*MM,number(p["y"])*MM)


def link(pads, flashes, tolerance):
    """One physical pad per Pad flash, including through pads on both faces."""
    need(0<number(tolerance)<=.005 and len(pads)==len(flashes)>0,"pad count or tolerance")
    tree=sh.STRtree([sh.Point(xy)for xy,g in flashes])
    found=set()
    out=[]
    for ref,p in pads:
        pt=attr(p)
        matches=tree.query(pt,predicate="dwithin",distance=tolerance)
        need(len(matches)==1 and int(matches[0]) not in found,"missing or ambiguous pad flash "+ref)
        i=int(matches[0]);found.add(i)
        xy,g=flashes[i]
        need(g.is_valid and g.area>0,"empty flash")
        out.append((g,dict(ref=ref,pin=p["padNumber"],id=p["primitiveId"],net=p["net"],
                     layer=p["layer"],xy_mm=list(xy),bounds_mm=g.bounds,
                     type="smd" if p["layer"]!=12 else "pth" if p["metallization"] else "npth",
                     registration_mm=pt.distance(sh.Point(xy)))))
    return out


def neighbors(geoms, distance):
    """One row per unique pair. Touching regions in a merged film need a separate shared-window check."""
    tree=sh.STRtree(geoms)
    for i,g in enumerate(geoms):
        for j in sorted(int(v) for v in tree.query(g,predicate="dwithin",distance=distance) if i<v):
            yield (i,j,g.distance(geoms[j]))


def bore(row):
    x,y,w,length,dx,dy=row
    return sh.LineString([(x-dx/2,y-dy/2),(x+dx/2,y+dy/2)]).buffer(w/2,quad_segs=64)


def membership(windows,lands):
    ids=sh.STRtree(lands)
    return [sorted(int(j)for j in ids.query(g,predicate="intersects")
                   if lands[j].intersection(g).area>1e-9)for g in windows]


def sorted_parts(image):
    return sorted(parts(image),key=lambda v:(v.bounds,v.area))


def plate(top, board, z):
    name,layer=("Top",1) if top else ("Bottom",2)
    def text(s):
        need(z.namelist().count(s)==1,"ambiguous or missing film "+s)
        return z.read(s).decode("utf-8-sig")
    def film(mid,ext):
        return text("Gerber_"+name+mid+"Layer.G"+name[0]+ext)
    copper=Film(film("","L"))
    need(not copper.regions["Pad"],"region pads need a different adapter")
    pads=[(c["designator"],p)for c in board["components"] for p in c["pads"] if p["layer"]in(layer,12)]
    rows=link(pads,copper.flashes["Pad"],.003)
    plated=drills(text("Drill_PTH_Through.DRL"))
    nonplated=drills(text("Drill_NPTH_Through.DRL"))
    holes=sh.union_all([bore(r) for r in plated+nonplated])
    metal,_=nominal_copper(copper.copper,nonplated)
    return dict(face=name,rows=rows,metal=metal.difference(holes),holes=holes,
                mask=aperture(film("SolderMask","S")),paste=aperture(film("PasteMask","P")),
                ink=aperture(film("Silkscreen","O")))


def webs(regions, links, rows, threshold):
    """Compare opening gap with actual pad-flash gap. Never count an NPTH drill marker as a land."""
    out=[]
    for i,j,d in neighbors(regions,threshold):
        if d>=threshold-1e-6:continue
        pairs=[(rows[a][0].distance(rows[b][0]),a,b) for a in links[i] for b in links[j]
               if a!=b and "npth" not in (rows[a][1]["type"],rows[b][1]["type"])]
        nearest=min(pairs) if pairs else None
        out.append(dict(a=i,b=j,gap_mm=d,distinct_land_gap_mm=nearest[0] if nearest else None,
                   nearest_ids=[rows[m][1]["id"] for m in nearest[1:]] if nearest else [],
                   same_land=bool(set(links[i]) & set(links[j]))))
    return out


def measure(side,thickness,limit,web):
    need(thickness and list(thickness)==sorted(set(thickness))
         and all(number(x)>0 for x in thickness) and 0<number(limit)<2 and 0<number(web)<=1,
         "invalid screening settings")
    rows=side["rows"]
    lands=[g for g,r in rows]
    meta=[dict(r)for g,r in rows]
    need(len(meta)>0 and len({t["id"]for t in meta})==len(meta),"duplicate or empty physical inventory")
    out=dict(face=side["face"],pads=meta)
    windows_by_pad=defaultdict(list)
    for kind in ("mask","paste"):
        regions=sorted_parts(side[kind])
        need(regions,"empty "+kind+" layer")
        links=membership(regions,lands)
        summary=[]
        for i,(g,hits) in enumerate(zip(regions,links)):
            tags=[meta[n]for n in hits]
            nets=sorted(set(t['net'] for t in tags))
            row=dict(index=i,ids=[t["id"] for t in tags],nets=nets,
                     refs=[t["ref"]+"."+t["pin"] for t in tags],
                     area_mm2=g.area,perimeter_mm=g.length,bounds_mm=g.bounds)
            for t in tags:
                windows_by_pad[t["id"],kind].append(i)
            if kind=="paste":
                ratios=[ratio(g,h) for h in thickness]
                row.update(ratios=ratios,below=[h for h,r in zip(thickness,ratios) if r<limit],
                           max_thickness_mm=g.area/(g.length*limit),
                           over_bore_mm2=g.intersection(side["holes"]).area,
                           outside_opening_mm2=g.difference(side["mask"]).area,
                           outside_metal_mm2=g.difference(side["metal"]).area)
            summary.append(row)
        out[kind]=summary
        if kind=="mask":
            out["narrow_webs"]=webs(regions,links,rows,web)
    # Never credit an entire shared opening to each component pad.
    for land,t in zip(lands,meta):
        t["copper_flash_mm2"]=land.area
        t["mask_windows"]=windows_by_pad[t["id"],"mask"]
        t["paste_windows"]=windows_by_pad[t["id"],"paste"]
        t["paste_on_flash_mm2"]=land.intersection(side["paste"]).area
        t["mask_on_flash_mm2"]=land.intersection(side["mask"]).area
    out.update(silk_mask_overlap_mm2=side["ink"].intersection(side["mask"]).area,
               silk_paste_overlap_mm2=side["ink"].intersection(side["paste"]).area,
               solderable_paste_mm2=side["paste"].intersection(side["mask"]).intersection(side["metal"]).area)
    return out


def audit(enet,dump,cam,receipt,spec):
    cfg=read(spec)
    need(cfg["source"] and cfg["project"] and cfg["pcb"],"missing source")
    board=read(dump)
    doc=read(enet)
    manifest=read(receipt)
    need(manifest["pcb"]==cfg["pcb"] and board["copperLayers"]==4,"unsupported document")
    for f in (dump,cam):
        need(digest(f)==manifest["sha256"][f.name],"stale board or CAM")
    physical=compare(doc,board,cfg["project"],cfg["pcb"])
    need(board["capture"]["identityVerified"] is True,"document identity not verified")
    dims=cfg["thicknesses_mm"]
    drill=inventory(cam)
    with ZipFile(cam)as z:
        need(len([x for x in z.namelist() if x.startswith("Gerber_InnerLayer")])==2,
             "expected two inner layers")
        sides=[measure(plate(top,board,z),dims,cfg["area_ratio"],cfg["web_mm"]) for top in (True,False)]
    ids={p["id"]for s in sides for p in s["pads"]}
    need(ids=={r["id"]for r in physical},"incomplete footprint inventory")
    return dict(profile=cfg,hashes={f.name:digest(f) for f in (enet,dump,cam,receipt,spec)},
                drill=drill,physical=len(ids),sides=sides,review=True,
                scope="Nominal openings on exported films. Window IDs local to each face and film. "
                      "Shared, split, unassigned or absent windows need footprint review. "
                      "Area ratio assumes straight stencil walls. Web is opening gap, not copper pad gap. "
                      "No order, mask compensation, electrical or assembly acceptance inferred.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for n in ("enet","dump","cam","receipt","spec"):
        cli.add_argument(n,type=Path)
    report=audit(**vars(cli.parse_args()))
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
