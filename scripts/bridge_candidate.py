"""Audit named capacitors between two reference nets at L1/L4 transitions.
A successful search is a geometric witness only. Every result needs SI review.
Read only. Requires the metric EasyEDA Pro four-layer stack and through drills.
"""
import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile
from shapely import Point

from assembly_windows import digest, plate, read
from board_data import need
from enet_lands import compare
from footprint_cam import drills
from return_corridor import audit as corridor, label, validate, window
from return_vias import circle_key, strict


def manifest(request, enet, board, references):
    strict(request, "source capacitors")
    selected = request["capacitors"]
    need(label(request["source"]) and type(selected) is dict and selected, "missing part evidence")
    need(len(references) == 2 and all(map(label, references)), "need two different references")
    index = {p["designator"]:p for p in board["components"]}
    expected = {}
    for ref, spec in selected.items():
        strict(spec, "mpn value")
        need(label(ref) and ref in index and all(map(label, spec.values())), "missing part")
        comp = index[ref]
        props = enet["components"][comp["uniqueId"]]["props"]
        need(props["Designator"] == ref and props["Manufacturer Part"] == spec["mpn"]
             and props["Value"] == spec["value"] and props["Add into BOM"] == "yes",
             "wrong identity, value or BOM exclusion: "+ref)
        lands = comp["pads"]
        need(len(lands) == 2 and {p["net"] for p in lands} == references
             and len({p["padNumber"] for p in lands}) == 2
             and len({p["primitiveId"] for p in lands}) == 2
             and comp["layer"] in (1,2) and all(p["layer"] == comp["layer"] for p in lands),
             "expected two single-face SMD terminals on the selected rails: "+ref)
        expected[ref] = {p["net"]:p["primitiveId"] for p in lands}
    return expected


def test_site(row, candidates, pads, metal, rings, radius, width):
    origin = Point(row["xy_mm"])
    disk = origin.buffer(radius,quad_segs=128)
    found = []
    reasons = []
    areas = {}
    for ref, mapping in sorted(candidates.items()):
        contacts = {}
        for inner in ("L2","L3"):
            side = row["layers"][inner]
            net = side["reference"]
            key = mapping[net]
            layer, pad, xy = pads[key]
            if not disk.covers(pad):
                break
            eligible = [t["via"] for t in side["candidates"] if t["state"]=="local"]
            if not eligible:
                reasons.append([ref,net,"no_local_plane_via"])
                break
            if layer not in areas:
                areas[layer] = metal[layer].intersection(disk)
            region, why = window(areas[layer], disk, Point(xy), width)
            if why:
                reasons.append([ref,net,"no_local_pad_margin"])
                break
            linked = []
            for via in eligible:
                name, ring = rings[via]
                need(name == net, "mismatched plane via")
                if region.covers(ring):
                    linked.append(via)
            if not linked:
                reasons.append([ref,net,"no_surface_path_to_local_plane_via"])
                break
            contacts[inner] = dict(net=net, land=key, vias=linked)
        if len(contacts)==2:
            found.append(dict(ref=ref,contacts=contacts))
    return dict(signal=row["signal"], via=row["via"], xy_mm=row["xy_mm"],
                witnesses=found, upstream=row["review"], partial_checks=reasons)


def audit(board, cam, receipt, config, enet, parts):
    inputs = dict(board=board,cam=cam,receipt=receipt,config=config,enet=enet,parts=parts)
    hashes = {k:digest(p) for k,p in inputs.items()}
    b, rules, netlist, request = map(read,(board,config,enet,parts))
    radius, _, width = validate(rules)
    compare(netlist,b,rules["project"],rules["pcb"])
    rails = {r["net"] for r in rules["references"].values()}
    targets = manifest(request,netlist,b,rails)
    desired = {pad for mapping in targets.values() for pad in mapping.values()}
    upstream = corridor(board,cam,receipt,config)
    pads, metal, rings = {}, {}, {}
    with ZipFile(cam) as z:
        holes = drills(z.read("Drill_PTH_Through.DRL").decode("utf-8-sig"))
        for v in b["copper"]["vias"]:
            if v["net"] in rails:
                rings[v["primitiveId"]] = (v["net"],circle_key(v,holes)[1])
        for layer in (1,2):
            face = plate(layer==1,b,z)
            metal[layer] = face["metal"]
            for pad, p in face["rows"]:
                if p["id"] in desired:
                    need(p["id"] not in pads and p["layer"]==layer
                         and pad.covers(Point(p["xy_mm"]))
                         and metal[layer].buffer(.00001).covers(pad),
                         "missing, repeated or drilled terminal")
                    pads[p["id"]] = (layer,pad,p["xy_mm"])
    need(set(pads) == desired,"incomplete physical terminals")
    rows = [test_site(r,targets,pads,metal,rings,radius,width) for r in upstream["rows"]]
    need(hashes == {k:digest(p) for k,p in inputs.items()}, "input changed")
    return dict(board=rules["pcb"],profile=rules,selection=request,sha256=hashes,
                rows=rows,with_witness=sum(bool(r["witnesses"]) for r in rows),
                archive_only=upstream["archive_only"],review_required=True,scope=__doc__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("board","cam","receipt","config","enet","parts"):
        parser.add_argument(field,type=Path)
    try:
        print(json.dumps(audit(**vars(parser.parse_args())),ensure_ascii=False,
                         indent=2, allow_nan=False))
    except (KeyError,TypeError,IndexError,ValueError,OSError,BadZipFile) as exc:
        print("Unsupported or invalid input: "+str(exc),file=sys.stderr)
        return 2
    return 1


if __name__=="__main__":
    raise SystemExit(main())
