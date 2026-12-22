"""Audit local same-face returns to one internal plane on paired EasyEDA four-layer CAM.
All dimensions in mm. A via count is not an inductance or independence measurement.
"""
import argparse
import json
import math
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from shapely import Point, LineString, box, union_all
from board_data import MM, LAYERS, need, number
from cam_groups import anchor
from copper_film import FILES, Film, parts
from footprint_cam import drills


def strict(obj, fields):
    need(isinstance(obj, dict) and set(obj) == set(fields.split()), "missing or unknown configuration key")


def circle_key(v, holes):
    pt = Point(number(v["x"])*MM, number(v["y"])*MM)
    outer, bore = (number(v[s])*MM for s in ("diameter", "holeDiameter"))
    hits = [r for r in holes if math.dist(r[:2], pt.coords[0]) < .0001]
    need(len(hits) == 1 and not any(hits[0][4:]) and 0 < bore < outer
         and abs(hits[0][2]-bore) < .0001, "missing, ambiguous or changed through drill")
    return pt, pt.buffer((bore+outer)/4, quad_segs=64).exterior


def drill_union(rows):
    need(rows, "empty drill inventory")
    need(not any(dx and dy for x,y,d,length,dx,dy in rows), "diagonal drill slot requires exact direction")
    return union_all([LineString(((x-dx/2, y-dy/2), (x+dx/2, y+dy/2))).buffer(d/2, quad_segs=64)
                      for x,y,d,_,dx,dy in rows])


def island(geometry, contact):
    found = [g for g in parts(geometry) if g.covers(contact)]
    need(len(found) == 1, "ambiguous or absent anchor after drilling and erosion")
    return found[0]


def local(group, reference, pt, rings, span, width, region=None):
    need(number(span)>0 and number(width)>0, "require positive radius and width")
    if region is not None:
        need(isinstance(region, list) and len(region)==4 and all(number(z)==z for z in region)
             and region[0]<region[2] and region[1]<region[3], "bad body bounds")
        rect = box(*region)
        need(rect.covers(pt), "pad anchor is outside the specified body")
    kept = group.intersection(pt.buffer(span, quad_segs=64)).buffer(-width/2, quad_segs=24)
    face = island(kept, pt)
    out = []
    for key, (centre, ring) in rings.items():
        if centre.distance(pt)>span or not face.covers(ring):
            continue
        out.append(dict(id=key, xy_mm=list(centre.coords[0]), centre_distance_mm=centre.distance(pt),
                        to_reference=reference.covers(ring),
                        centre_inside_body=None if region is None else rect.contains(centre)))
    return sorted(out, key=lambda r:(r["centre_distance_mm"],r["id"]))


def consistent(board, artwork, review, data):
    for file in (board, artwork):
        need(review["sha256"][file.name] == sha256(file.read_bytes()).hexdigest(), "CAM hash mismatch")
    need(data["capture"]["identityVerified"] is True and data["capture"]["documentUuid"] == review["pcb"]
         and data["copperLayers"] == 4 and not data["copper"]["arcs"]
         and data["componentsAvailability"] == "available" and data["copper"]["arcsAvailable"] is True
         and set(data["copper"]["availability"].values()) == {"available"}, "incomplete four-layer board")
    need(not any(review[k] for k in ("mixed","unclaimed","unresolved_references","disjoint")),
         "resolve mixed or isolated copper and stale teardrops first")


def audit(board, artwork, groups, config):
    b = json.loads(board.read_bytes())
    meta = json.loads(groups.read_bytes())
    consistent(board, artwork, meta, b)
    q = json.loads(config.read_bytes())
    strict(q, "net plane seed_via width_mm targets")
    net, plane, width = q["net"],q["plane"],number(q["width_mm"])
    need(isinstance(net,str) and net and meta["group_counts"].get(net)==1 and type(plane) is int
         and plane in (15,16) and width>0 and type(q["targets"]) is list and q["targets"], "invalid return query")
    pads = {}
    for c in b["components"]:
        for p in c["pads"]:
            key = p["primitiveId"]
            need(key and key not in pads, "duplicate physical land")
            pads[key] = (c["designator"]+"."+str(p["padNumber"]), p)
    faces = set()
    seen = set()
    for t in q["targets"]:
        strict(t, "pad_id label radius_mm minimum body_mm")
        key = t["pad_id"]
        need(key in pads and key not in seen and pads[key][0]==t["label"], "missing, repeated or stale target")
        seen.add(key)
        p = pads[key][1]
        need(p["layer"] in (1,2) and p["net"]==net and type(t["minimum"]) is int and t["minimum"]>0,
             "need a same-net outer SMD pad and a positive via count")
        faces.add(p["layer"])
    with ZipFile(artwork) as z:
        def raw(name):
            need(z.namelist().count(name)==1, "missing or repeated film")
            return z.read(name).decode("utf-8-sig")
        plated, other = (drills(raw("Drill_"+k+"_Through.DRL")) for k in ("PTH","NPTH"))
        removed = drill_union(plated+other)
        via = {}
        for v in b["copper"]["vias"]:
            if v["net"] != net:
                continue
            k = v["primitiveId"]
            need(k and k not in via, "duplicate via ID")
            via[k] = circle_key(v,plated)
        need(q["seed_via"] in via and len({v[0].coords[0] for v in via.values()})==len(via),
             "missing plane seed or duplicated return via")
        def film(layer):
            return Film(raw(FILES[LAYERS[layer]])).copper.difference(removed)
        ref = island(film(plane).buffer(-width/2, quad_segs=24), via[q["seed_via"]][1])
        surfaces = {f:film(f) for f in faces}
    rows=[]
    for t in q["targets"]:
        p = pads[t["pad_id"]][1]
        pt = anchor(p)
        face = p["layer"]
        result = local(surfaces[face],ref,pt,via,t["radius_mm"],width,t["body_mm"])
        valid = [x for x in result if x["to_reference"] and x["centre_inside_body"] is not False]
        rows.append(dict(**t, layer=LAYERS[face], via_candidates=result, matched=len(valid),
                         met=len(valid)>=t["minimum"]))
    return dict(pcb=meta["pcb"], inputs=meta["sha256"], groups_sha256=sha256(groups.read_bytes()).hexdigest(),
                config_sha256=sha256(config.read_bytes()).hexdigest(), plane=plane, net=net, width_mm=width,
                seed_via=q["seed_via"], rows=rows, archive_only=meta["archive_only"],
                scope="Nominal drilled copper. Clipped outer face and seeded plane eroded by half width. Complete mid-annulus rings only. Body uses centre strictly inside. Shared vias and common necks may remain. No electrical, thermal or manufacturing sign-off.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("board","artwork","groups","config"):
        ap.add_argument(name,type=Path)
    result=audit(**vars(ap.parse_args()))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(int(not all(t["met"] for t in result["rows"])))
