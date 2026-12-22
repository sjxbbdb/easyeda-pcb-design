"""Review interrupted L2/L3 reference copper under L1/L4 straight runs.
Uses the hashes from the same-version route_cam report. Not an SI simulation.
"""
from zipfile import ZipFile
from pathlib import Path
from hashlib import sha256
from collections import defaultdict
import argparse
import json
from shapely import LineString, Point, union_all
from board_data import need, number
from copper_film import Film, FILES, parts
from footprint_cam import drills, nominal_copper
from route_cam import one
from route_receipt import records


def voids(plane, strip, own):
    diff=strip.difference(plane)
    remains=diff.difference(union_all(own))
    return dict(total_void_mm2=diff.area,beyond_transitions_mm2=remains.area,
                bounds_mm=None if remains.is_empty else remains.bounds)



def bridges(data,ignored,reference):
    """A signal or power layer transition is not by itself a plane feed."""
    need(len(set(ignored))==len(ignored),"duplicate bridge id")
    via=data["copper"]["vias"]
    seen=set()
    review=[]
    for k in ignored:
        matches=[v for v in via if v["primitiveId"]==k]
        need(len(matches)==1,"missing or ambiguous bridge")
        v=matches[0]
        n=v["net"]
        need(n==reference[2] and n!=reference[1] and n,"only explicitly selected L3 supply bridges")
        p=Point(number(v["x"])*.0254,number(v["y"])*.0254)
        d=number(v["diameter"])*.0254
        layers={l for typ,net,l,w,*xy in records(data) if typ=="l" and net==n and l in (1,2)
                and LineString([xy[:2],xy[2:]]).distance(p)<.00001}
        need(layers=={1,2} and 0<number(v["holeDiameter"])*.0254<d,"bridge needs both outer layers at via centre")
        seen.add(k)
        review.append(dict(primitive_id=k,net=n,xy_mm=list(p.coords[0]),diameter_mm=d))
    return review

def select_plane(polygons,contacts,bridged):
    # Do not take a majority vote. All plane feeds must share a single copper island.
    off={}
    normal=set()
    for pt,w in contacts:
        key=one(polygons,pt)
        if tuple(pt.coords[0]) in bridged:
            need(key not in off and abs(polygons[key].area-3.14159265359*w*w/4)<.002,
                 "bridge with additional inner copper")
            off[key]=pt
        else:
            normal.add(key)
    need(len(normal)==1 and not normal.intersection(off) and len(off)==len(bridged),
         "missing or split reference contacts")
    return polygons[normal.pop()]

def plane_key(layer, name, inner_l3):
    # 15 and 16 are EasyEDA Pro's Inner1 and Inner2 in this four-layer adapter.
    need(layer in (1, 2) or (layer == 16 and name in inner_l3),
         "signal on an internal layer without supported explicit reference")
    return 1 if layer == 16 else layer


def separate(plane, strip, own, obstacles, reach):
    """Separate each residual polygon. Adjacent geometry alone does not prove causation."""
    need(number(reach) >= 0, "invalid search radius")
    residual = strip.difference(plane).difference(union_all(own))
    pieces = []
    for region in sorted(parts(residual), key=lambda g: (-g.area, g.bounds)):
        near = []
        for net, kind, uid, geom in obstacles:
            gap = region.distance(geom)
            if gap <= reach:
                near.append(dict(net=net, kind=kind, id=uid, gap_mm=gap))
        near.sort(key=lambda q: (q["gap_mm"], q["net"], q["id"]))
        pieces.append(dict(area_mm2=region.area, bounds_mm=region.bounds, nearby=near))
    need(abs(sum(t["area_mm2"] for t in pieces) - residual.area) < 1e-8, "incomplete polygon decomposition")
    return pieces


def interrupted(paths, plane, own):
    """Unique unsupported centre-line lengths. Stop at branch nodes."""
    from shapely import line_merge, get_parts
    raw = union_all(paths).difference(plane)
    result = line_merge(raw.difference(union_all(own)))
    runs = [dict(length_mm=part.length, xy_mm=list(part.coords))
            for part in get_parts(result) if part.length > 0]
    runs.sort(key=lambda r: (-r["length_mm"], r["xy_mm"]))
    return dict(total_missing_mm=raw.length, outside_vias_mm=result.length,
                longest_simple_mm=runs[0]["length_mm"] if runs else 0, runs=runs)


def analyze(board,cam,review,nets,reference,extra,bridge_ids=(),*,inner_l3=(),nearby_mm=None,centreline=False):
    need(number(extra)>=0 and nets and not set(nets)&set(reference.values()),"invalid signal or margin")
    meta=json.loads(review.read_text(encoding="utf-8-sig"))
    for file in (board,cam):
        need(sha256(file.read_bytes()).hexdigest()==meta["sha256"][file.name],"different snapshot or CAM")
    data=json.loads(board.read_text(encoding="utf-8-sig"))
    need(data["capture"]["documentUuid"]==meta["pcb"] and data["capture"]["identityVerified"] is True
         and data["copperLayers"]==4 and data["copper"]["arcsAvailable"] is True and not data["copper"]["arcs"],
         "unsupported board")
    holes=[]
    with ZipFile(cam) as archive:
        def text(name):
            need(archive.namelist().count(name)==1,"missing or duplicate CAM entry")
            return archive.read(name).decode("utf-8-sig")
        npth=drills(text("Drill_NPTH_Through.DRL"))
        holes=npth+drills(text("Drill_PTH_Through.DRL"))
        islands={l:parts(nominal_copper(Film(text(FILES[inner])).copper,npth)[0])
                 for l,inner in ((1,"L2"),(2,"L3"))}
    drilled=union_all([LineString([(x-dx/2,y-dy/2),(x+dx/2,y+dy/2)]).buffer(w/2,quad_segs=64)
                       for x,y,w,_,dx,dy in holes])
    need(set(inner_l3) <= set(nets) and len(set(inner_l3)) == len(inner_l3), "unknown or duplicate L3 signal")
    if nearby_mm is not None:
        need(number(nearby_mm) >= 0, "invalid search radius")
    via=defaultdict(list)
    runs=defaultdict(list)
    paths=defaultdict(list)
    for k,n,l,w,*p in records(data):
        if k=="v":
            via[n].append((Point(p[1:]),w))
        elif n in nets:
            plane_key(l,n,inner_l3)
            line = LineString([p[:2],p[2:]])
            need(line.length > 0, "zero length signal")
            paths[n,l].append(line)
            runs[n,l].append(line.buffer(w/2,quad_segs=64))
    need(set(nets)=={n for n,_ in runs},"missing signal routes")
    need({n for n,l in runs if l == 16} == set(inner_l3), "missing L3 segment")
    exceptions=bridges(data,bridge_ids,reference)
    planes={}
    for outer,polygons in islands.items():
        marked={tuple(e["xy_mm"])for e in exceptions if e["net"]==reference[outer]}
        metal=select_plane(polygons,via[reference[outer]],marked).difference(drilled)
        need(len(parts(metal))==1,"drilling severs selected reference")
        planes[outer]=metal
    candidates = {1: [], 2: []}
    if nearby_mm is not None:
        ids = [x["primitiveId"] for key in ("lines", "vias") for x in data["copper"][key]]
        need(all(isinstance(i,str) and i for i in ids) and len(set(ids)) == len(ids), "invalid IDs")
        for uid, (kind, net, layer, width, *p) in zip(ids, records(data), strict=True):
            for key, inner in ((1,15),(2,16)):
                if net == reference[key]:
                    continue
                if kind == "v":
                    geom = Point(p[1:])
                elif layer == inner:
                    geom = LineString([p[:2], p[2:]])
                else:
                    continue
                candidates[key].append((net, kind, uid, geom.buffer(width/2,quad_segs=64)))
    result=[]
    for (n,l),gs in sorted(runs.items()):
        key = plane_key(l,n,inner_l3)
        own=[p.buffer(w/2+extra,quad_segs=64)for p,w in via[n]]
        strip=union_all(gs)
        item=dict(net=n,layer=l,reference=reference[key],own_vias=len(own),
                  **voids(planes[key],strip,own))
        if nearby_mm is not None:
            item["pieces"] = separate(planes[key], strip, own,
                 [c for c in candidates[key] if c[0]!=n], nearby_mm)
        if centreline:
            item["centreline"] = interrupted(paths[n,l], planes[key], own)
        result.append(item)
    out = dict(pcb=meta["pcb"],bridges_to_review=exceptions,input_hashes=meta["sha256"],via_clearance_mm=extra,rows=result,
                scope="Reports all missing reference area and residual after excluding only the specified net via disks. Includes stubs. Not a check of plane changes, transition return paths, signal integrity or pads.")
    if inner_l3:
        out["l3_signals_projected_to_l2"] = sorted(inner_l3)
        out["scope"] += " Internal L3 signals use only the named L2 reference. Confirm the actual stackup."
    if nearby_mm is not None:
        out["nearby_mm"] = nearby_mm
        out["scope"] += " Neighbors are other-net vias and straight runs on the reference layer. Check pours, fills and drills separately. Proximity is not a causal attribution."
    if centreline:
        out["scope"] += " Centre-line lengths are geometric unions. Simple runs stop at branch points. Area flags still apply."
    return out


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for field in ("dump","cam","review"):
        cli.add_argument(field,type=Path)
    cli.add_argument("nets",nargs="+")
    cli.add_argument("--l2",required=True)
    cli.add_argument("--l3",required=True)
    cli.add_argument("--extra",type=float,required=True)
    cli.add_argument("--supply-bridge",action="append",default=[],help="explicit L3 transition via primitive id, forces review status")
    cli.add_argument("--inner-l3", action="append", default=[], help="also project this signal's internal L3 segments onto L2")
    cli.add_argument("--nearby-mm", type=float, help="split residuals and list nearby vias and reference-layer tracks")
    cli.add_argument("--centreline", action="store_true", help="also measure interruptions along projected centre lines")
    a=cli.parse_args()
    r=analyze(a.dump,a.cam,a.review,a.nets,{1:a.l2,2:a.l3},a.extra,a.supply_bridge,inner_l3=a.inner_l3,nearby_mm=a.nearby_mm,centreline=a.centreline)
    print(json.dumps(r,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(r["bridges_to_review"]) or any(t["beyond_transitions_mm2"]>1e-8 for t in r["rows"])))
