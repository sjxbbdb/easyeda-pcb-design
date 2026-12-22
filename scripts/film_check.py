"""Read-only audit of matching four-layer EasyEDA Pro native and metric CAM exports."""

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import sys
import zipfile

try:
    import shapely as sh
    from shapely import Point, LineString, Polygon, box
except ImportError as exc:
    if __name__ != "__main__":
        raise
    print(f"Requires Shapely 2 (scripts/requirements.txt). {exc}", file=sys.stderr)
    raise SystemExit(2) from exc

from board_data import MM, LAYERS, read, need, index, number
from copper_film import read_qa_zip, parts


def fingerprint(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def xy(a):
    x, y = a
    return (number(x), number(y))


def bind_one(flashes, pt, title):
    candidates = [i for i, (p, _) in enumerate(flashes) if math.dist(p, pt) < 0.006]
    need(len(candidates) == 1, f"{title} at {pt}: expected one matching flash")
    return flashes.pop(candidates[0])[1]


def cut_test(g, start, end, pad, margin):
    """Cut only the local face, not an entire net across all planes."""
    need(0 <= number(margin) <= 0.5, "Review cut extension")
    need(
        g.covers(start) and g.intersects(end) and g.intersects(pad),
        "Missing contact before cut",
    )
    cut = pad.buffer(margin) if margin else pad
    need(cut.disjoint(start) and cut.disjoint(end), "Cut includes a terminal")
    return any(x.covers(start) and x.intersects(end) for x in parts(g.difference(cut)))


def neck(g, a, b, allow):
    need(
        g.contains(a) and g.contains(b) and 0 <= number(allow) < a.distance(b) / 2,
        "Bad channel endpoints/allowance",
    )
    lo, hi = 0.0, min(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1])
    for _ in range(19):
        w = (lo + hi) / 2
        if any(
            s.distance(a) <= allow and s.distance(b) <= allow
            for s in parts(g.buffer(-w / 2, quad_segs=32))
        ):
            lo = w
        else:
            hi = w
    return round(lo, 4)


def audit(native, zip_path, board=None, conf=None):
    doc = read(native, board)
    need(doc["source"] == "epro2", "Native .epro2 required")
    _, pins, pin_sha = index(doc)
    outline = hashlib.sha256(json.dumps(doc["boundary"]).encode()).hexdigest()
    if conf is not None:
        need(
            conf["pin_sha256"] == pin_sha and conf["outline_sha256"] == outline,
            "Probe pin/outline fingerprint differs",
        )
    cfg = conf or {}
    known = {
        "pin_sha256",
        "outline_sha256",
        "layout_windows",
        "antenna_mm",
        "via_margin_mm",
        "references",
        "sections",
        "normal_sections",
        "channels",
        "cuts",
        "through_cuts",
        "ground",
    }
    need(not set(cfg) - known, "Unexpected probe keys " + str(set(cfg) - known))
    if cfg.get("references"):
        need(0 <= number(cfg["via_margin_mm"]) < 2, "Check via exclusion margin")
    films, holes, npth = read_qa_zip(zip_path)
    # One connected polygon per node on a layer. Join layers only at matched drilled vias.
    polygons = {l: parts(f.copper) for l, f in films.items()}
    parent = {(l, j): (l, j) for l in films for j in range(len(polygons[l]))}
    trees = {l: sh.STRtree(gs) for l, gs in polygons.items()}

    def root(q):
        while parent[q] != q:
            parent[q] = parent[parent[q]]
            q = parent[q]
        return q

    def lookup(l, p):
        indices = trees[l].query(p, predicate="covered_by")
        need(len(indices) == 1, f"{l} lacks unique copper at {p.bounds}")
        return (l, int(indices[0]))

    def geom(q):
        return polygons[q[0]][q[1]]

    seeds = defaultdict(set)
    labels = defaultdict(set)
    objects = {}
    padmap = defaultdict(list)
    padlist = {l: list(f.flashes["Pad"]) for l, f in films.items()}
    for key, seq in pins.items():
        for pin in seq:
            l, n = pin["side"], pin["net"]
            g = bind_one(padlist[l], (pin["x"], pin["y"]), key)
            need(
                max(abs(a - b) for a, b in zip(g.bounds, pin["box"])) < 0.008,
                "Pad extent mismatch " + key,
            )
            node = lookup(l, g.representative_point())
            name = n or "@blank:" + pin["id"]
            seeds[node].add(name)
            labels[name].add(node)
            objects[pin["id"]] = (l, n)
            padmap[key].append((node, n, g))
    need(not any(padlist.values()), "Unmatched CAM pads")
    via_flashes = {l: list(f.flashes["Via"]) for l, f in films.items()}
    holes_left = list(holes)
    vias = []
    unnetted = []
    trace_total = 0
    fill_total = 0
    for item in doc["native_copper"]:
        n, k, ident = item["netName"], item["kind"], item["id"]
        if k == "VIA":
            need(
                item.get("viaType") == "NORMAL" and not item.get("unusedInnerLayers"),
                "Unsupported via span",
            )
            pt = (number(item["centerX"]) * MM, number(item["centerY"]) * MM)
            d = number(item["holeDiameter"]) * MM
            match = [
                v
                for v in holes_left
                if math.dist(pt, v[:2]) < 0.002 and abs(d - v[2]) < 0.002
            ]
            need(len(match) == 1, "Drill mismatch " + ident)
            holes_left.remove(match[0])
            name = n or "@hole:" + ident
            faces = []
            for l in films:
                flash = bind_one(via_flashes[l], pt, ident)
                diam = number(item["viaDiameter"]) * MM
                need(
                    diam > d > 0 and abs(flash.area - math.pi * diam**2 / 4) < 0.002,
                    "Via size mismatch " + ident,
                )
                q = lookup(l, Point(pt))
                seeds[q].add(name)
                labels[name].add(q)
                if faces:
                    parent[root(q)] = root(faces[0][0])
                faces.append((q, flash))
            objects[ident] = (None, n)
            if not n:
                unnetted.append([*pt, d, item.get("locked")])
            else:
                vias.append((n, faces, ident, pt))
        elif k in ("LINE", "FILL"):
            l = LAYERS[item["layerId"]]
            need(n, "Netless trace or fill")
            objects[ident] = (l, n)
            if k == "LINE":
                trace_total += 1
                a, b = [
                    (number(item[t + "X"]) * MM, number(item[t + "Y"]) * MM)
                    for t in ["start", "end"]
                ]
                w = number(item["width"]) * MM
                need(w > 0.001 and math.dist(a, b) > 0.0001, "Invalid track")
                s = LineString([a, b]).buffer(w / 2 - 0.0002)
            else:
                fill_total += 1
                need(
                    item["fillStyle"] == "SOLID" and len(item["path"]) == 1,
                    "Unsupported fill",
                )
                pts = [number(a) * MM for a in item["path"][0] if a != "L"]
                need(len(pts) % 2 == 0 and len(pts) >= 6, "Incomplete fill")
                s = Polygon(list(zip(pts[::2], pts[1::2])))
                need(s.is_valid and s.area > 0, "Invalid fill polygon")
            q = lookup(l, s.representative_point())
            need(
                s.difference(geom(q).buffer(0.0003)).area < 1e-5,
                "Native geometry missing in CAM " + ident,
            )
            seeds[q].add(n)
            labels[n].add(q)
        elif k in ("ARC", "POLY"):
            raise ValueError("Inspect native arc or polygon separately")
    need(not holes_left and not any(via_flashes.values()), "Extra drill/via flashes")
    for _, td in doc["teardrops"]:
        layer = LAYERS[td["layerId"]]
        need(
            td["refs"]
            and all(
                objects.get(a) in [(layer, td["netName"]), (None, td["netName"])]
                for a in td["refs"]
            ),
            "Stale teardrop references",
        )
    need(
        len(doc["teardrops"])
        == sum(len(f.regions["TearDrop"]) for f in films.values()),
        "CAM teardrop count mismatch",
    )
    need(
        fill_total == sum(len(f.regions["PolygonModel"]) for f in films.values()),
        "CAM fill count mismatch",
    )
    byroot = defaultdict(set)
    for q, names in seeds.items():
        byroot[root(q)].update(names)
    issues = []
    for q, names in byroot.items():
        if len(names) > 1:
            issues.append(["mixed_copper", q, sorted(names)])
    for n, nodes in labels.items():
        if len({root(q) for q in nodes}) > 1:
            issues.append(["open", n])
    for q in parent:
        if q not in seeds:
            issues.append(["unassigned_island", q, geom(q).area])
    data = dict(
        project_sha256=fingerprint(native),
        gerber_sha256=fingerprint(zip_path),
        board=board,
        pin_sha256=pin_sha,
        outline_sha256=outline,
        pads=sum(map(len, pins.values())),
        named_nets=sum(not n.startswith("@") for n in labels),
        traces=trace_total,
        fills=fill_total,
        teardrops=len(doc["teardrops"]),
        electrical_vias=len(vias),
        netless_holes=unnetted,
        npth=npth,
        issues=issues,
        profile_loaded=conf is not None,
        scope="Local copper topology only. No manufacturing or signal-integrity verdict.",
    )
    via_connections = Counter()
    via_cloud = defaultdict(list)
    for n, faces, ident, pt in vias:
        active = [q[0] for q, g in faces if geom(q).area > g.area + 0.00001]
        if len(active) < 2:
            issues.append(["check_via", ident, n, pt, active])
        via_connections["+".join(active)] += 1
        via_cloud[n].append(faces[0][1])
    data["via_layers"] = dict(via_connections)
    data["stack"] = [
        dict(
            material=v.get("material"),
            z_index=v.get("zIndex"),
            thickness_mm=round(number(v["thickness"]) * MM, 7),
            dk=v.get("permittivity") or None,
        )
        for v in sorted(doc.get("physical_layers", []), key=lambda v: v["zIndex"])
    ]
    data["pad_inventory"] = {
        k: [
            dict(
                net=p["net"],
                layer=p["side"],
                center_mm=[round(p["x"], 6), round(p["y"], 6)],
            )
            for p in seq
        ]
        for k, seq in pins.items()
    }
    data["via_inventory"] = [
        dict(net=n, center_mm=list(pt), id=ident) for n, _, ident, pt in vias
    ]
    data["probe_counts"] = {
        k: len(cfg.get(k, []))
        for k in (
            "cuts",
            "through_cuts",
            "references",
            "sections",
            "normal_sections",
            "channels",
        )
    }
    if not conf:
        data["not_evaluated"] = [
            "bypass",
            "reference windows",
            "controlled sections",
            "channels",
            "antenna",
        ]

    if "layout_windows" in cfg:
        from layout_windows import evaluate
        need(not issues,"resolve copper connectivity or ambiguous islands before layout windows")
        need(0<=number(cfg.get("via_margin_mm",0))<2,"invalid via margin")
        bank={}
        for net,nodes in labels.items():
            for face in {q[0] for q in nodes}:
                bank[face,net]=sh.union_all([geom(q) for q in nodes if q[0]==face])
        data["layout_windows"]=evaluate(cfg["layout_windows"],bank,padmap,holes+npth,
                                         via_cloud,cfg.get("via_margin_mm",0),vias)
        for window in data["layout_windows"]["ribbons"]:
            if window["status"]!="covered":
                issues.append(["inspect_ribbon",window["id"],window["status"]])
    if "antenna_mm" in cfg:
        zone = box(*[number(x) for x in cfg["antenna_mm"]])
        need(zone.area > 0, "Empty antenna window")
        data["antenna_mm2"] = {
            l: f.copper.intersection(zone).area for l, f in films.items()
        }
        if any(v > 1e-6 for v in data["antenna_mm2"].values()):
            issues.append(["antenna_copper"])
    # Match terminals to the local connected group before checking each cut.
    data["cuts"] = []
    for n, l, src, keys, margins in cfg.get("cuts", []):
        need(len(keys) >= 2 and len(keys) == len(margins) + 1, "Bad cut spec")
        start = Point(xy(src))
        q = lookup(l, start)
        need(seeds[q] == {n}, "Wrong cut source network")
        pads = []
        for k in keys:
            matches = [g for node, nn, g in padmap[k] if nn == n and node == q]
            need(len(matches) == 1, "Unconnected, ambiguous or wrong pad " + k)
            pads.append(matches[0])
        bypass = []
        edge = []
        for key, pad, margin in zip(keys, pads[:-1], margins):
            if cut_test(geom(q), start, pads[-1], pad, margin):
                bypass.append(key)
            elif cut_test(geom(q), start, pads[-1], pad, 0):
                edge.append(key)
        if bypass:
            issues.append(["bypass", n, keys[-1], bypass])
        data["cuts"].append(
            dict(
                net=n,
                layer=l,
                source=src,
                path=keys,
                extension_mm=margins,
                bypass=bypass,
                edge_review=edge,
            )
        )
    data["through_cuts"] = []
    for net, src, key, end, margin in cfg.get("through_cuts", []):

        def unique_pad(k):
            need(
                len(padmap[k]) == 1 and padmap[k][0][1] == net,
                "Check physical pad " + k,
            )
            node, _, g = padmap[k][0]
            need(byroot[root(node)] == {net}, "Mixed network at " + k)
            return node, g

        a, ga = unique_pad(src)
        b, gb = unique_pad(end)
        q, pad = unique_pad(key)
        need(
            root(a) == root(b) == root(q) and len({src, end, key}) == 3,
            "Terminals not connected before cut",
        )
        need(0 <= number(margin) <= 0.5, "Review cut margin")
        cut = pad.buffer(margin) if margin else pad
        need(
            (a[0] != q[0] or cut.disjoint(ga)) and (b[0] != q[0] or cut.disjoint(gb)),
            "Cut includes terminal",
        )
        # Only one island changes. Rebuild its incident plated-hole connections.
        fragments = parts(geom(q).difference(cut))

        def after(node, point):
            if node != q:
                return node
            hits = [j for j, g in enumerate(fragments) if g.covers(point)]
            need(len(hits) == 1, "Cut removes a terminal or via")
            return ("fragment", hits[0])

        edges = defaultdict(set)
        for n, faces, ident, point in vias:
            if n != net:
                continue
            link = set()
            for node, ring in faces:
                need(
                    node != q or cut.disjoint(ring),
                    "Pad cut reaches via annulus " + ident,
                )
                link.add(after(node, Point(point)))
            for v in link:
                edges[v].update(link)
        start = after(a, ga.representative_point())
        target = after(b, gb.representative_point())
        reached = {start}
        todo = [start]
        while todo:
            fresh = edges[todo.pop()] - reached
            todo.extend(fresh)
            reached.update(fresh)
        bypass = target in reached
        data["through_cuts"].append(
            dict(
                net=net,
                source=src,
                cut=key,
                target=end,
                margin_mm=margin,
                bypass=bypass,
            )
        )
        if bypass:
            issues.append(["parallel_path", net, src, key, end])
    data["references"] = []
    for l, ref, n in cfg.get("references", []):
        signal = sh.union_all([geom(q) for q in labels[n] if q[0] == l])
        ground = sh.union_all([geom(q) for q in labels[cfg["ground"]] if q[0] == ref])
        need(
            signal.area > 0 and ground.area > 0 and l != ref, "Missing net or reference"
        )
        mask = sh.union_all(
            [g.buffer(number(cfg["via_margin_mm"])) for g in via_cloud[n]]
        )
        residual = signal.difference(mask).difference(ground)
        data["references"].append(
            dict(
                net=n,
                layer=l,
                reference=ref,
                uncovered_mm2=round(residual.area, 7),
                bounds_mm=[
                    [round(k, 5) for k in g.bounds]
                    for g in parts(residual)
                    if g.area > 1e-7
                ],
            )
        )
        if residual.area > 1e-6:
            issues.append(["inspect_reference", n, l, ref, residual.area])
    data["sections"] = []
    for l, x, first, second, half in cfg.get("sections", []):
        ranges = []
        for n, y in (first, second):
            need(number(half) > 0, "Bad section window")
            line = LineString([(number(x), number(y) - half), (x, y + half)])
            g = geom(lookup(l, Point(x, y)))
            need(seeds[lookup(l, Point(x, y))] == {n}, "Wrong net in width probe")
            span = line.intersection(g)
            need(
                span.geom_type == "LineString"
                and span.length > 0
                and span.disjoint(line.boundary),
                "Probe truncated or disjoint",
            )
            ranges.append([span.bounds[1], span.bounds[3]])
        lo, hi = sorted(ranges)
        need(hi[0] > lo[1], "Overlapping sections")
        data["sections"].append(
            dict(
                layer=l,
                x_mm=x,
                net_order=[first[0], second[0]],
                widths_mm=[round(b - a, 6) for a, b in ranges],
                gap_mm=round(hi[0] - lo[1], 6),
            )
        )
    data["normal_sections"] = []
    for l, a, b, names in cfg.get("normal_sections", []):
        cut = LineString([xy(a), xy(b)])
        need(
            cut.length > 0 and len(names) in (1, 2) and len(set(names)) == len(names),
            "Bad transverse section",
        )
        spans = []
        for name in names:
            g = sh.union_all([geom(q) for q in labels[name] if q[0] == l])
            h = g.intersection(cut)
            need(
                h.geom_type == "LineString"
                and h.length > 0
                and h.disjoint(cut.boundary),
                "Extend or relocate transverse cut",
            )
            spans.append(h)
        row = dict(
            layer=l,
            from_mm=a,
            to_mm=b,
            net_order=names,
            widths_mm=[round(h.length, 6) for h in spans],
        )
        if len(spans) == 2:
            need(spans[0].disjoint(spans[1]), "Section copper overlap")
            row["gap_mm"] = round(spans[0].distance(spans[1]), 6)
        data["normal_sections"].append(row)
    data["channels"] = []
    for l, n, sa, sb, allow in cfg.get("channels", []):
        a, b = Point(xy(sa)), Point(xy(sb))
        q = lookup(l, a)
        need(seeds[q] == {n} and lookup(l, b) == q, "Channel not on one copper island")
        data["channels"].append(
            dict(
                net=n,
                layer=l,
                from_mm=sa,
                to_mm=sb,
                allow_mm=allow,
                exact_end_mm=neck(geom(q), a, b, 0),
                relaxed_end_mm=neck(geom(q), a, b, allow),
            )
        )
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("native", type=Path)
    p.add_argument("gerber", type=Path)
    p.add_argument("--board", required=True)
    p.add_argument("--probes", type=Path)
    a = p.parse_args()
    try:
        conf = (
            json.loads(a.probes.read_text(encoding="utf-8-sig")) if a.probes else None
        )
        if a.probes:
            need(isinstance(conf, dict) and bool(conf), "Empty probes")
        data = audit(a.native, a.gerber, a.board, conf)
        print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
        return 1 if data["issues"] else 0
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OSError,
        zipfile.BadZipFile,
        sh.errors.GEOSException,
    ) as exc:
        print("incomplete", str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
