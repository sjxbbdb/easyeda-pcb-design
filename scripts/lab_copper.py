"""Strict two-layer EasyEDA lab cross-check. Flat metric Gerber 4.5, round plated drills only.
Reads an independently captured board and an official export receipt. No EDA or file writes.
"""
import argparse
import csv
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
from zipfile import ZipFile, BadZipFile

from shapely import Point
from board_data import need, number
from sch_audit import tsv, word
from footprint_cam import aperture, drills, parts

MM = .0254
TOL = .003  # matching allowance for editor/plotter quantization, mm; NOT a fab tolerance


def identity(board, receipt, filehash):
    info = receipt["result"]
    c = board["capture"]
    need(receipt["ok"] is True and c["identityVerified"] is True and
         board["copperLayers"] == 2 and c["documentType"] == "pcb", "expected a verified two-layer PCB")
    for key in ("projectUuid", "documentUuid"):
        need(c[key] and c[key] == info["exportContext"][key], "changed " + key)
    need(re.fullmatch("[0-9a-f]{64}", board["semanticSha256"]) and
         info["semanticSha256"] == board["semanticSha256"], "export revision mismatch")
    need(info["fileSha256"] == info["artifactSha256"] == filehash, "changed Gerber")
    need(board["componentsAvailability"] == "available" and
         board["copper"]["availability"]["vias"] == "available", "inventory unavailable")


NC_PREFIX = "@isolated-nc/"


def trace_pads(board, intent, schematic):
    """One schematic page; no automatic inference from blank net or pin name."""
    ctx = schematic["context"]
    data = schematic["result"]
    project = word(board["capture"]["projectUuid"])
    need(schematic["ok"] is True and ctx["projectUuid"] == project and
         ctx["documentType"] == "schematic" and word(ctx["documentUuid"]) and
         data["pinNetsAvailable"] is True, "wrong or unavailable schematic")
    defects = ("partial", "incomplete", "staleRisk", "netAmbiguous", "netUnresolved",
               "captureErrors", "issues", "error")
    def complete(item):
        need(not any(item.get(flag) for flag in defects), "incomplete or ambiguous input")
    for item in (board, schematic, data):
        complete(item)
    actual, pads = {}, {}
    for c in data["components"]:
        complete(c)
        if c["componentType"] in ("sheet", "netflag", "netlabel", "netport"):
            continue
        need(c["componentType"] == "part" and c["pinsAvailable"] is True and c["pins"],
             "unsupported or incomplete part")
        for pin in c["pins"]:
            complete(pin)
            key = word(c["designator"]), word(pin["pinNumber"])
            nc = pin["noConnected"]
            net = pin["net"]
            need(type(nc) is bool and key not in actual, "ambiguous pin")
            need((nc and net == "") or (not nc and word(net)), "unresolved pin")
            actual[key] = ("nc" if nc else "net", net, None)
    need(intent and actual == intent, "schematic differs from independent intent")
    for c in board["components"]:
        for pad in c["pads"]:
            complete(pad)
            key = word(c["designator"]), word(pad["padNumber"])
            need(key not in pads and key in actual and actual[key][1] == pad["net"],
                 "unknown, repeated or mismatched PCB pad " + str(key))
            pads[key] = actual[key]
    need(pads == actual, "schematic and board scopes differ")
    return {key for key, v in pads.items() if v[0] == "nc"}


def endpoints(board, *, intent=None, schematic=None):
    need((intent is None) == (schematic is None), "intent and schematic must be provided together")
    isolated = trace_pads(board, intent, schematic) if intent is not None else set()
    result = {}
    def add(label, p, layer, drill=None, nc=False):
        need(label not in result and type(layer) is int and layer in (1, 2, 12), "bad endpoint or layer")
        need(not str(p["net"]).startswith(NC_PREFIX), "reserved NC namespace")
        net = NC_PREFIX + label if nc else p["net"]
        need(isinstance(net, str) and net.strip() and net == net.strip(), "unnamed net")
        need((layer == 12) == (drill is not None), "through pad must have a known hole")
        if drill is not None:
            need(number(drill) > 0, "invalid drill")
        result[label] = (net, layer, number(p["x"])*MM, number(p["y"])*MM, None if drill is None else drill*MM)
    for c in board["components"]:
        need(c["pads"] and c["availability"]["pads"] == "available", "missing pads")
        for p in c["pads"]:
            hole = p.get("hole")
            if hole is not None:
                need(len(hole) == 2 and hole[0] == "ROUND" and p.get("metallization") is True, "unsupported hole")
            need(c["designator"] and p["padNumber"], "unlabelled pad")
            add(c["designator"]+"."+p["padNumber"], p, p["layer"], None if hole is None else hole[1],
                (c["designator"], p["padNumber"]) in isolated)
    for v in board["copper"]["vias"]:
        add("via/"+v["primitiveId"], v, 12, v["holeDiameter"])
    need(result, "empty study")
    return result


def analyze(points, layers, holes):
    """Union connected film islands only through matching nominal holes. No net inference by proximity."""
    need(points and set(layers) == {1, 2} and all(g.is_valid and g.area > 0 for g in layers.values()), "invalid film")
    pieces = {(k, i): p for k, g in layers.items() for i, p in enumerate(parts(g))}
    groups = {k: k for k in pieces}
    remaining = list(holes)
    members = {}
    for pin, (net, side, x, y, d) in points.items():
        pt = Point(x, y)
        if side == 12:
            matches = [h for h in remaining if math.dist(h[:2], (x, y)) <= TOL and
                       h[2] == h[3] and abs(h[2]-d) <= TOL]
            need(len(matches) == 1, "drill mismatch " + pin)
            h = matches[0]
            remaining.remove(h)
            pt = Point(*h[:2])
            witness = pt.buffer(h[2]/2, quad_segs=128)
        else:
            witness = pt.buffer(.005)
        ids = []
        for layer in ((1, 2) if side == 12 else (side,)):
            found = [k for k, p in pieces.items() if k[0] == layer and p.contains(witness)]
            need(len(found) == 1, "missing or ambiguous copper " + pin)
            ids.extend(found)
        if side == 12:
            a, b = (groups[k] for k in ids)
            groups = {k: a if r == b else r for k, r in groups.items()}
        members[pin] = ids[0]
    need(not remaining, "unaccounted plated drills")
    by_net, by_group = {}, {}
    for pin, k in members.items():
        net = points[pin][0]
        by_net.setdefault(net, set()).add(groups[k])
        by_group.setdefault(groups[k], set()).add(net)
    opens = sorted(n for n, ids in by_net.items() if len(ids) > 1)
    shorts = sorted(sorted(ns) for ns in by_group.values() if len(ns) > 1)
    unidentified = sorted(set(groups.values())-by_group.keys())
    # Measurements are between whole nominal film islands on one face, not local DRC thresholds.
    gaps = []
    for k, p in pieces.items():
        for j, q in pieces.items():
            if k >= j or k[0] != j[0] or groups[k] == groups[j]:
                continue
            a, b = by_group.get(groups[k], set()), by_group.get(groups[j], set())
            if a and b and a.isdisjoint(b):
                gaps.append(dict(layer=k[0], nets=sorted(a | b), gap_mm=round(p.distance(q), 6)))
    return dict(endpoints=len(points), plated_drills=len(holes), nets=sorted(by_net),
                islands_by_layer={s: len(parts(g)) for s, g in layers.items()},
                opens=opens, shorts=shorts, unidentified=unidentified, gaps=gaps,
                scope="Pad centres and nominal connected film, round through-plating assumed. No drill subtraction, DRC or fabrication approval.")


def run(board, receipt, path, *, intent=None, schematic=None):
    need(path.stat().st_size <= 20*1024**2, "large archive")
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    identity(board, receipt, digest)
    with ZipFile(BytesIO(content)) as z:
        names = z.namelist()
        need(len(set(names)) == len(names) and sum(f.file_size for f in z.infolist()) <= 100*1024**2, "ambiguous archive")
        need(not any(re.search(r"InnerLayer|\.G[1-9]\d*$", n, re.I) for n in names), "inner copper present")
        main, aux = "Drill_PTH_Through.DRL", "Drill_PTH_Through_Via.DRL"
        need({n for n in names if n.lower().endswith((".drl", ".xln"))} <= {main, aux}, "unexpected drill file")
        def read(n):
            return z.read(n).decode("utf-8-sig").replace("\r\n", "\n")
        def roundholes(n):
            data = read(n)
            need(";TYPE=PLATED" in data.splitlines(), "unknown plating")
            return drills(data)
        allholes = roundholes(main)
        pins = endpoints(board, intent=intent, schematic=schematic)
        if aux in names:
            subset = roundholes(aux)
            actual = [p for k,p in pins.items() if k.startswith("via/")]
            need(len(subset) == len(actual) and all(h in allholes for h in subset), "invalid via subset")
            for _, _, x, y, d in actual:
                need(sum(math.dist((x,y), h[:2]) <= TOL and abs(h[2]-d) <= TOL for h in subset)==1, "different via set")
        films = {1: aperture(read("Gerber_TopLayer.GTL")), 2: aperture(read("Gerber_BottomLayer.GBL"))}
    return dict(semanticSha256=board["semanticSha256"], zip_sha256=digest, **analyze(pins, films, allholes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("board", "receipt", "gerber"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--intent", type=Path, help="Independent one-page pins.tsv with explicit NC")
    parser.add_argument("--sch-dump", type=Path, help="Raw confirmed one-page components.list receipt")
    args = parser.parse_args()
    try:
        need(bool(args.intent) == bool(args.sch_dump), "supply --intent and --sch-dump together")
        options = {}
        if args.intent:
            options["intent"] = tsv(args.intent, "intent")
            options["schematic"] = json.loads(args.sch_dump.read_text(encoding="utf-8-sig"))
        report = run(json.loads(args.board.read_text()), json.loads(args.receipt.read_text()),
                     args.gerber, **options)
        if options:
            report["trace_sha256"] = {k: hashlib.sha256(p.read_bytes()).hexdigest()
                                      for k,p in (("intent", args.intent), ("schematic", args.sch_dump))}
            report["isolated_labels"] = [n for n in report["nets"] if n.startswith(NC_PREFIX)]
        print(json.dumps(report, indent=2, ensure_ascii=False))
        sys.exit(int(any(report[k] for k in ("opens","shorts","unidentified"))))
    except (BadZipFile, csv.Error, AttributeError, OSError, KeyError, ValueError, TypeError, IndexError) as exc:
        print("Input refused: " + str(exc), file=sys.stderr)
        sys.exit(2)
