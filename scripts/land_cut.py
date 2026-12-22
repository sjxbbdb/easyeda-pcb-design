"""Read-only local supply path diagnostics for verified EasyEDA Pro exports."""
import argparse
import json
import math
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
from shapely import Point, box
from board_data import MM, LAYERS, need, number
from copper_film import Film, FILES, parts
from film_check import cut_test
from route_cam import one


def rectangle(p):
    need(p["shape"][0] == "RECT" and p["layer"] in (1, 2)
         and len(p["shape"]) == 4 and p["shape"][3] == 0
         and abs(math.remainder(number(p["rotation"]), 90)) < 1e-8 and not p.get("specialPad"),
         "need a simple axis-aligned outer rectangular pad")
    x, y, w, h = [number(p[k])*MM for k in ("x", "y", "width", "height")]
    need(min(w, h) > 0, "bad land size")
    return box(x-w/2, y-h/2, x+w/2, y+h/2)


def match(rect, flashes):
    found = [g for pt, g in flashes if rect.contains(Point(pt))]
    need(len(found) == 1, "missing or ambiguous Gerber pad")
    g = found[0]
    need(g.is_valid and g.area > 0 and g.equals(g.envelope) and
         g.hausdorff_distance(rect) <= .003, "incompatible Gerber pad")
    return g


def inspect(film, feed, pad, target):
    need(len({p["primitiveId"] for p in (feed, pad, target)}) == 3 and
         pad["net"] and feed["net"] == pad["net"] == target["net"],
         "three distinct same-net contacts required")
    layer = pad["layer"]
    need(target["layer"] == layer and feed.get("layer", layer) == layer, "different faces")
    if "layer" in feed:
        rectangle(feed)
    else:
        need(0 < number(feed["holeDiameter"]) < number(feed["diameter"]), "invalid feed via")
    land = rectangle(pad)
    dst = rectangle(target)
    start = Point(number(feed["x"])*MM, number(feed["y"])*MM)
    printed = match(land, film.flashes["Pad"])
    groups = parts(film.copper)
    group = groups[one(groups, start)]
    need(group.covers(printed) and group.covers(dst.centroid), "missing local connection")
    states = {key: cut_test(group, start, dst.centroid, shape, margin)
              for key, shape, margin in (("native",land,0), ("gerber",printed,0),
                                         ("gerber_plus_15um",printed,.015))}
    return dict(net=pad["net"], layer=LAYERS[layer], native_mm=land.bounds,
                gerber_mm=printed.bounds, bypass=states,
                max_edge_delta_mm=max(abs(x-y) for x,y in zip(land.bounds, printed.bounds)))


def run(board, cam, receipt, queries):
    meta = json.loads(receipt.read_bytes())
    for p in (board, cam):
        need(sha256(p.read_bytes()).hexdigest() == meta["sha256"][p.name], "CAM receipt mismatch")
    b = json.loads(board.read_bytes())
    need(b["capture"]["identityVerified"] is True and meta["pcb"] == b["capture"]["documentUuid"]
         and not meta["unresolved_references"], "wrong PCB or stale teardrops")
    contacts = [p for c in b["components"] for p in c["pads"]] + b["copper"]["vias"]
    by_id = {p["primitiveId"]: p for p in contacts}
    need(len(by_id) == len(contacts) and all(by_id) and queries, "invalid contacts or no queries")
    layers = {}
    results = []
    with ZipFile(cam) as z:
        for ids in queries:
            need(len(ids) == 3 and all(i in by_id for i in ids), "missing physical ID")
            a, p, t = [by_id[i] for i in ids]
            layer = p["layer"]
            need(layer in (1,2), "outer pads only")
            if layer not in layers:
                name = FILES[LAYERS[layer]]
                need(z.namelist().count(name) == 1, "missing or duplicate film")
                layers[layer] = Film(z.read(name).decode("utf-8-sig"))
            results.append(dict(ids=ids, **inspect(layers[layer], a, p, t)))
    return dict(inputs=meta["sha256"], rows=results,
                scope="Single face nominal artwork, feed to target centre. No interlayer, drill, PDN or manufacturing acceptance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("board", "cam", "receipt"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--path", dest="queries", action="append", nargs=3, required=True,
                        metavar=("FEED_ID", "LAND_ID", "LOAD_ID"))
    result = run(**vars(parser.parse_args()))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(any(r["bypass"].values()) for r in result["rows"])))
