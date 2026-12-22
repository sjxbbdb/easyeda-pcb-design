"""Screen outer-layer fanouts against explicitly supplied fixed features, offline."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path

from shapely.errors import ShapelyError
from shapely.geometry import Point, LineString, Polygon
from joint_fanout import EPS, name, number, parse, point, require, solve


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decode(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_keys)


def geometry(item, keys):
    if "polygon" in item:
        require(item["kind"] != "hole" and set(item) == keys | {"polygon"},
                "expected a simple copper polygon")
        pts = item["polygon"]
        require(type(pts) is list and 3 <= len(pts) <= 4096, "invalid polygon size")
        pts = [point(p) for p in pts]
        if pts[-1] == pts[0]:
            pts.pop()
        require(len(set(pts)) == len(pts) >= 3, "repeated polygon vertex")
        shape = Polygon(pts)
        require(shape.is_valid and 0 < shape.area < math.inf, "invalid polygon")
        return shape, 0.
    require(set(item) == keys | {"axis", "diameter_mm"}, "invalid axis fields")
    axis = item["axis"]
    require(type(axis) is list and len(axis) in (1, 2), "need one point or two endpoints")
    pts = [point(p) for p in axis]
    require(len(set(pts)) == len(pts), "zero length axis")
    shape = Point(pts[0]) if len(pts) == 1 else LineString(pts)
    return shape, number(item["diameter_mm"], True) / 2


def fixed_features(side, sha, rows):
    require(type(side) is dict and set(side) ==
            {"source", "candidates_sha256", "layers", "obstacles"}, "invalid fixed document")
    require(side["candidates_sha256"] == sha, "candidate SHA-256 mismatch")
    name(side["source"])
    layers = side["layers"]
    require(type(layers) is list and len(layers) >= 2 and layers[0] == "top"
            and layers[-1] == "bottom" and len(set(map(name, layers))) == len(layers),
            "invalid layer stack")
    items = side["obstacles"]
    require(type(items) is list and items, "need fixed features")
    requests = {ref: (net, cs) for ref, net, cs in rows}
    seen, owned, features = set(), set(), []
    for item in items:
        require(type(item) is dict and {"kind", "id"} <= set(item), "invalid feature")
        ident, kind = name(item["id"]), item["kind"]
        require(ident not in seen and kind in ("pad", "copper", "hole"),
                "duplicate feature or unknown type")
        seen.add(ident)
        keys = {"id", "kind"}
        layer = item.get("layer")
        if kind != "hole":
            keys.add("layer")
            require(layer in layers, "unknown copper layer")
        owner = None
        if kind == "pad":
            keys.update(("owner", "net"))
            owner = name(item.get("owner"))
            require(owner in requests and owner not in owned, "unknown or repeated pad owner")
            owned.add(owner)
            net, cs = requests[owner]
            require(net == item.get("net") and all(c["layer"] == layer for c in cs),
                    "source pad net or layer mismatch")
        shape, radius = geometry(item, keys)
        if owner is not None:
            start = Point(cs[0]["path"][0])
            inside = (shape.contains(start) and shape.equals(shape.convex_hull)
                      if radius == 0 else shape.distance(start) < radius)
            require(inside, "need convex source pad containing start in its interior")
        features.append((ident, kind, layer, owner, shape, radius))
    return features


def contacts(ref, c, features, gaps):
    copper, drill, hole_copper = gaps
    path, via = LineString(c["path"]), Point(c["xy"])
    for ident, kind, layer, owner, shape, radius in features:
        def check(obj, size, limit, reason):
            gap = obj.distance(shape) - size/2 - radius
            require(math.isfinite(gap), "undefined distance")
            if gap + EPS < limit:
                yield dict(feature=ident, reason=reason, gap_mm=gap, minimum_mm=limit)

        if kind == "hole":
            yield from check(path, c["width"], hole_copper, "track_hole")
            yield from check(via, c["outer"], hole_copper, "via_hole")
            yield from check(via, c["drill"], drill, "drill_hole")
        else:
            if layer == c["layer"] and owner != ref:
                yield from check(path, c["width"], copper, "track_copper")
            yield from check(via, c["outer"], copper, "via_copper")
            yield from check(via, c["drill"], hole_copper, "drill_copper")


def screen(request_bytes, fixed_bytes, max_nodes=100000):
    require(type(max_nodes) is int and 1 <= max_nodes <= 1000000, "invalid node limit")
    doc, side = decode(request_bytes), decode(fixed_bytes)
    gaps, rows = parse(doc)
    # Keep numeric tolerance far below the smallest admitted feature.
    require(all(1e-6 <= n <= 1e6 for n in gaps), "need positive, bounded clearances in mm")
    for _, _, cs in rows:
        for c in cs:
            require(all(abs(v) <= 1e6 for p in c["path"] for v in p) and
                    all(1e-6 <= c[k] <= 1e6 for k in ("drill","width","outer")),
                    "candidate dimensions out of range")
    sha = digest(request_bytes)
    features = fixed_features(side, sha, rows)
    for _, _, _, _, shape, r in features:
        require(all(abs(v) <= 1e6 for v in shape.bounds) and (r == 0 or 1e-6 <= 2*r <= 1e6),
                "feature dimensions out of range")
    reduced = copy.deepcopy(doc)
    empty, rejected = [], []
    for row, (ref, _, cs) in zip(reduced["requests"], rows):
        kept = []
        for raw, c in zip(row["candidates"], cs):
            hits = list(contacts(ref, c, features, gaps))
            if hits:
                rejected.append(dict(request=ref, candidate=c["id"], hits=hits))
            else:
                kept.append(raw)
        row["candidates"] = kept
        if not kept:
            empty.append(ref)
    if empty:
        result = dict(status="infeasible", optimal=False, nodes=0, total_length_mm=None,
                      selection=[], conflict_counts={})
    else:
        result = solve(reduced, max_nodes)
    result.update(source=side["source"], candidates_sha256=sha, fixed_sha256=digest(fixed_bytes),
                  fixed_count=len(features), rejected=rejected, empty_requests=empty,
                  scope="Supplied features and finite candidates only. Source track may touch its own pad. "
                        "Check coverage, rules, planes, return paths and native DRC separately.")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("candidates", type=Path)
    cli.add_argument("fixed", type=Path)
    cli.add_argument("--max-nodes", type=int, default=100000)
    args = cli.parse_args()
    try:
        result = screen(args.candidates.read_bytes(), args.fixed.read_bytes(), args.max_nodes)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError, TypeError, ShapelyError, RecursionError) as error:
        cli.exit(2, str(error)+"\n")
    raise SystemExit({"feasible": 0, "infeasible": 1, "unknown": 2}[result["status"]])
