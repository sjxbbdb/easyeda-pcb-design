"""Local outer copper at selected rectangular lands, including flares and branches.

Report the copper attached within the specified collar, not an electrical or thermal rating.
All lengths are millimetres. Run again after changing traces, fills, teardrops or placements.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from shapely import LineString, Point
from board_data import LAYERS, MM, need, number
from copper_film import Film, FILES, parts
from land_cut import match, rectangle
from land_ends import describe


def collar(land, copper, offset):
    """Clip before flood filling to omit near neighbours even if joined farther out."""
    need(0 < number(offset) <= 1 and land.is_valid and land.area > 0 and land.equals(land.envelope),
         "need rectangular land and collar in (0, 1] mm")
    ring = land.buffer(offset, quad_segs=64)
    clips = parts(copper.intersection(ring))
    roots = [c for c in clips if c.covers(land)]
    need(len(roots) == 1, "land is not fully covered by one local copper region")
    branch = roots[0]
    extra = branch.area - land.area
    return dict(offset_mm=offset, attached_area_mm2=max(0., extra),
                outer_contact_mm=branch.intersection(ring.boundary).length,
                ignored_mm2=sum(c.area for c in clips) - branch.area)


def measure(land, copper, tracks, offsets):
    need(offsets and list(offsets) == sorted(set(offsets)), "use unique increasing offsets")
    rows = []
    for t in tracks:
        a, b = [Point([number(t[s + axis])*MM for axis in ("X","Y")]) for s in ("start","end")]
        line = LineString([a,b])
        w = number(t["lineWidth"])*MM
        if line.distance(land) > w/2:
            continue
        need(copper.covers(line), "trace missing on selected artwork")
        rows.append(dict(id=t["primitiveId"], **describe(land, a, b, w)))
    need(len({r["id"] for r in rows}) == len(rows), "duplicate trace id")
    nearest = min(rows, key=lambda r:r["nearest_end_to_centre_mm"], default=None)
    return dict(segments=rows, nearest_end_mm=nearest["nearest_end_to_centre_mm"] if nearest else None,
                collars=[collar(land, copper, h) for h in offsets])


def run(dump, cam, groups, addresses, offsets):
    need(addresses and len(addresses)==len(set(addresses)), "unique pad addresses required")
    src = {k:sha256(p.read_bytes()).hexdigest() for k,p in
           (("dump",dump),("cam",cam),("groups",groups))}
    board, meta = [json.loads(p.read_text(encoding="utf-8-sig")) for p in (dump,groups)]
    need(src["dump"]==meta["sha256"][dump.name] and src["cam"]==meta["sha256"][cam.name] and
         board["capture"]["identityVerified"] is True and board["capture"]["documentType"]=="pcb" and
         board["capture"]["documentUuid"]==meta["pcb"] and board["componentsAvailability"]=="available" and
         board["copperLayers"]==4 and board["copper"]["availability"]["routing"]=="available" and
         not (meta["mixed"] or meta["disjoint"] or meta["unclaimed"] or meta["unresolved_references"]),
         "stale inputs, unresolved nets or incomplete capture")
    pads = {}
    for c in board["components"]:
        for p in c["pads"]:
            pads.setdefault(c["designator"]+"."+p["padNumber"], []).append(p)
    layers, rows = {}, []
    with ZipFile(cam) as z:
        for key in addresses:
            need(len(pads.get(key,[]))==1, "absent or ambiguous pad "+key)
            p = pads[key][0]
            rect = rectangle(p)
            l, net = p["layer"], p["net"]
            need(net and meta["group_counts"][net]==1, "unverified pad net")
            if l not in layers:
                file = FILES[LAYERS[l]]
                need(z.namelist().count(file)==1, "missing or duplicate film")
                layers[l] = Film(z.read(file).decode("utf-8-sig"))
            film = layers[l]
            land = match(rect, film.flashes["Pad"])
            traces = [t for t in board["copper"]["lines"] if t["layer"]==l and t["net"]==net]
            rows.append(dict(pad=key, net=net, layer=LAYERS[l], pad_id=p["primitiveId"],
                             **measure(land,film.copper,traces,offsets)))
    return dict(inputs=src, pcb=meta["pcb"], rows=rows,
                scope="Outer artwork only, before drilling. Other touching lands, pours or flares may contribute. "
                      "Contact around the collar is not trace width. No solder, thermal or power verdict.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("dump","cam","groups"):
        cli.add_argument(field,type=Path)
    cli.add_argument("addresses",nargs="+")
    cli.add_argument("--offsets",type=float,nargs="+",default=[.05,.1,.2])
    try:
        print(json.dumps(run(**vars(cli.parse_args())),ensure_ascii=False,indent=2,allow_nan=False))
    except (OSError,ValueError,KeyError,IndexError,TypeError) as error:
        cli.error(str(error))
