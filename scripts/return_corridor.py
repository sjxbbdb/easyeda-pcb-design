"""Screen through-via return candidates on authenticated four-layer EasyEDA Pro CAM.

Only L1-to-L4 signals with one straight entry per face. A match is geometric
evidence in a bounded disk, not a path length, impedance, SI or release verdict.
"""
import argparse
import json
import sys
from pathlib import Path
from zipfile import ZipFile, BadZipFile

from shapely import LineString, Point

from assembly_windows import digest, read
from board_data import MM, need, number
from cam_groups import analyze as group_copper
from copper_film import FILES, Film, parts
from footprint_cam import drills, nominal_copper
from return_vias import circle_key, consistent, drill_union, island, strict
from through_drills import inventory

LAYERS = ("L2", "L3")
TOL = 0.00001


def label(value):
    return isinstance(value, str) and value.strip() == value and bool(value)


def validate(spec):
    strict(spec, "project pcb source nets references radius_mm probe_mm min_width_mm")
    for k in ("project", "pcb", "source"):
        need(label(spec[k]), "missing identity or rule source")
    nets = spec["nets"]
    need(isinstance(nets, list) and nets and all(map(label, nets))
         and len(set(nets)) == len(nets), "missing or duplicate signals")
    strict(spec["references"], "L2 L3")
    for ref in spec["references"].values():
        strict(ref, "net seed_via")
        need(all(map(label, ref.values())) and ref["net"] not in nets, "bad plane anchor")
    r, p, w = (number(spec[k]) for k in ("radius_mm", "probe_mm", "min_width_mm"))
    need(0 < p < r and 0 < w and p + w / 2 < r, "invalid local window")
    return r, p, w


def entry(lines, origin, distance, diameter):
    """Do not invent a direction at a tee, mid-segment hit, or missing endpoint."""
    attached = []
    for name, line, width in lines:
        if line.distance(origin) > diameter / 2 + width / 2 + TOL:
            continue
        if min(origin.distance(Point(p)) for p in line.coords) > TOL:
            return None, "off_centre_or_additional_contact"
        attached.append((name, line, width))
    if len(attached) != 1:
        return None, "missing_or_branched_entry"
    uid, line, width = attached[0]
    if line.length + TOL < distance:
        return None, "first_segment_too_short"
    if origin.distance(Point(line.coords[0])) > TOL:
        line = LineString(list(line.coords)[::-1])
    return (uid, line, width), None


def window(plane, disk, probe, width):
    """Clip first, then erode. A connection outside the search disk is not local."""
    if not plane.covers(probe):
        return None, "probe_outside_reference"
    inset = plane.intersection(disk).buffer(-width / 2, quad_segs=32)
    matches = [g for g in parts(inset) if g.contains(probe)]
    if len(matches) != 1:
        return None, "probe_without_margin"
    return matches[0], None


def inspect(signal_id, via_map, signals, refs, planes, dimensions):
    radius, distance, width = dimensions
    origin, _, net, diameter = via_map[signal_id]
    disk = origin.buffer(radius, quad_segs=128)
    review = []
    result = dict(via=signal_id, signal=net, xy_mm=list(origin.coords[0]),
                  layers={}, common_vias=[], review=review)
    eligible = {}
    same_reference = refs["L2"]["net"] == refs["L3"]["net"]
    if not same_reference:
        review.append("reference_net_change_check_ac_return")
    for outer, inner in ((1, "L2"), (2, "L3")):
        wanted = refs[inner]["net"]
        row = result["layers"][inner] = dict(reference=wanted, candidates=[])
        eligible[inner] = set()
        if distance <= diameter / 2:
            review.append(inner + ":probe_on_signal_pad")
            continue
        probe, why = entry(signals.get((net, outer), []), origin, distance, diameter)
        if why:
            review.append(inner + ":" + why)
            continue
        uid, track, trace_width = probe
        point = track.interpolate(distance)
        far = track.interpolate(min(radius, track.length))
        strip = LineString([point, far]).buffer(trace_width/2, cap_style=2)
        uncovered = strip.difference(planes[inner]).area
        row["tested_length_mm"] = point.distance(far)
        row["uncovered_mm2"] = uncovered
        if point.distance(far) <= TOL:
            review.append(inner + ":empty_reference_sample")
        elif uncovered > 1e-8:
            review.append(inner + ":interrupted_entry_strip")
        row.update(entry_id=uid, probe_xy_mm=list(point.coords[0]))
        area, why = window(planes[inner], disk, point, width)
        if why:
            review.append(inner + ":" + why)
        for key, (pt, ring, name, _) in sorted(via_map.items()):
            separation = pt.distance(origin)
            if name != wanted or separation > radius:
                continue
            if not planes[inner].covers(ring):
                state = "off_seeded_plane"
            elif not disk.covers(ring):
                state = "ring_outside_window"
            elif area is None:
                state = "no_probe_margin"
            elif not area.covers(ring):
                state = "no_local_corridor"
            else:
                state = "local"
                eligible[inner].add(key)
            row["candidates"].append(dict(via=key, centre_mm=separation, state=state))
        if not eligible[inner]:
            review.append(inner + ":no_local_candidate")
    if same_reference:
        result["common_vias"] = sorted(eligible["L2"] & eligible["L3"])
        if not result["common_vias"]:
            review.append("no_common_return_via")
    if not same_reference:
        result["status"] = "ac_return_review"
    elif any("entry_id" not in row or row["tested_length_mm"] <= TOL
             for row in result["layers"].values()):
        result["status"] = "inconclusive"
    else:
        result["status"] = "geometry_review" if review else "local_geometry_found"
    return result


def audit(board, cam, receipt, config):
    inputs = dict(board=board, cam=cam, receipt=receipt, config=config)
    hashes = {name: digest(path) for name, path in inputs.items()}
    data, spec, meta = read(board), read(config), read(receipt)
    dimensions = validate(spec)
    cap = data["capture"]
    need(board.name != cam.name and cap["documentType"] == "pcb"
         and data["project"] == cap["projectUuid"] == spec["project"]
         and cap["documentUuid"] == spec["pcb"] == meta["pcb"], "wrong project or board")
    inventory(cam)
    groups = group_copper(board, cam, receipt)
    consistent(board, cam, groups, data)
    refs = spec["references"]
    nets = set(spec["nets"])
    names = nets | {v["net"] for v in refs.values()}
    need(all(groups["group_counts"].get(n) == 1 for n in names), "missing or split net")
    copper = data["copper"]
    ids = [r["primitiveId"] for k in ("lines", "vias") for r in copper[k]]
    need(all(map(label, ids)) and len(ids) == len(set(ids)), "duplicate or absent object ID")
    signals = {}
    for r in copper["lines"]:
        if r["net"] not in nets:
            continue
        layer = r["layer"]
        need(type(layer) is int and layer in (1, 2), "signal must be on L1 and L4 only")
        line = LineString([(number(r[p+"X"])*MM, number(r[p+"Y"])*MM)
                           for p in ("start", "end")])
        width = number(r["lineWidth"]) * MM
        need(line.length > TOL and width > 0, "bad line geometry")
        signals.setdefault((r["net"], layer), []).append((r["primitiveId"], line, width))
    with ZipFile(cam) as z:
        def text(fname):
            need(z.namelist().count(fname) == 1, "missing or duplicate CAM file")
            return z.read(fname).decode("utf-8-sig")
        pth, npth = [drills(text("Drill_" + k + "_Through.DRL")) for k in ("PTH", "NPTH")]
        holes = drill_union(pth + npth)
        vias = {}
        for v in copper["vias"]:
            if v["net"] in names:
                pt, ring = circle_key(v, pth)
                vias[v["primitiveId"]] = (pt, ring, v["net"], number(v["diameter"])*MM)
        need(len(vias) == len({v[0].coords[0] for v in vias.values()}), "duplicate via position")
        need(all(any(v[2] == n for v in vias.values()) for n in nets), "signal has no through via")
        for level, layer in ((1, "L1"), (2, "L4")):
            surface = Film(text(FILES[layer])).copper
            for _, ring, name, _ in vias.values():
                if name in nets:
                    need(surface.covers(ring), "signal annulus not present on " + layer)
            for net in nets:
                for _, track, _ in signals.get((net, level), []):
                    need(track.difference(surface).length <= TOL, "uncovered signal centreline on " + layer)
        planes = {}
        for layer in LAYERS:
            seed = refs[layer]["seed_via"]
            need(seed in vias and vias[seed][2] == refs[layer]["net"], "wrong seed via or net")
            raw = nominal_copper(Film(text(FILES[layer])).copper, npth)[0]
            planes[layer] = island(raw.difference(holes), vias[seed][1])
    rows = [inspect(key, vias, signals, refs, planes, dimensions)
            for key in sorted(vias) if vias[key][2] in nets]
    need(hashes == {name: digest(path) for name, path in inputs.items()}, "input changed during audit")
    return dict(profile=spec, sha256=hashes, rows=rows, archive_only=meta["archive_only"],
                review_required=bool(meta["archive_only"]) or any(r["review"] for r in rows),
                scope=__doc__)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("board", "cam", "receipt", "config"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args(argv)
    try:
        result = audit(**vars(args))
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, IndexError, TypeError, BadZipFile, OSError) as exc:
        print("Invalid or unsupported input: " + str(exc), file=sys.stderr)
        return 2
    return int(result["review_required"])


if __name__ == "__main__":
    raise SystemExit(main())
