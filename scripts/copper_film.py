"""Small, strict reader for the metric, absolute 4.5 Gerber subset exported by EasyEDA Pro.
Keeps pads and via flashes separate from the merged image. No CAD calls or file extraction.
"""

import math
import re
from collections import defaultdict
from zipfile import ZipFile
from pathlib import Path
import shapely as sh
from shapely import Point, LineString, Polygon, box
from shapely.affinity import translate
from board_data import need

FILES = {
    "L1": "Gerber_TopLayer.GTL",
    "L2": "Gerber_InnerLayer1.G1",
    "L3": "Gerber_InnerLayer2.G2",
    "L4": "Gerber_BottomLayer.GBL",
}


def parts(g):
    return [x for x in sh.get_parts(g) if x.area > 0]


def _flash(definition, macros, x, y):
    if definition in macros:
        return translate(macros[definition], x, y)
    kind, sizes = definition.split(",")
    dims = [float(w) for w in sizes.split("X")]
    need(all(math.isfinite(w) and w > 0 for w in dims), "Invalid aperture size")
    if kind == "C" and len(dims) == 1:
        return Point(x, y).buffer(dims[0] / 2, quad_segs=64)
    w, h = dims
    if kind == "R":
        return box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    need(kind == "O", "Unsupported aperture " + kind)
    r = min(w, h) / 2
    return LineString(
        [(x - w / 2 + r, y - h / 2 + r), (x + w / 2 - r, y + h / 2 - r)]
    ).buffer(r, quad_segs=64)


def _arc(prev, end, i, j, clockwise):
    cx, cy = prev[0] + i, prev[1] + j
    a = math.atan2(-j, -i)
    b = math.atan2(end[1] - cy, end[0] - cx)
    r = math.hypot(i, j)
    need(
        0 < r < 10000 and abs(math.dist((cx, cy), end) - r) < 0.001,
        "Inconsistent circular interpolation",
    )
    direction = -1 if clockwise else 1
    sweep = direction * ((direction * (b - a)) % math.tau or math.tau)
    count = max(2, math.ceil(abs(sweep) / min(math.pi / 144, math.sqrt(0.0008 / r))))
    return [
        (
            cx + r * math.cos(a + sweep * k / count),
            cy + r * math.sin(a + sweep * k / count),
        )
        for k in range(1, count)
    ]


class Film:
    def __init__(self, raw):
        need(
            raw.count("G75*") == 1 and raw.strip().endswith("M02*"),
            "Gerber mode or EOF missing",
        )
        head, commands = raw.split("G75*")
        need(
            "%FSLAX45Y45*%" in head and "%MOMM*%" in head,
            "Only metric absolute 4.5 Gerber is supported",
        )
        macros = {}
        aps = {}
        for s in head.splitlines():
            if not s or s.startswith("G04 ") or s in ("%FSLAX45Y45*%", "%MOMM*%"):
                continue
            m = re.fullmatch(r"%ADD(\d+)([^*]+)\*%", s)
            if m:
                need(m[1] not in aps, "Duplicate aperture")
                aps[m[1]] = m[2]
                continue
            m = re.fullmatch(r"%AM(PolygonMacro\d+)\*4,1,(\d+),([^*]+)\*%", s)
            need(m is not None, "Unsupported Gerber header " + s[:50])
            coords = list(map(float, m[3].split(",")))
            need(
                coords.pop() == 0 and len(coords) == 2 * (int(m[2]) + 1),
                "Unknown polygon macro",
            )
            poly = Polygon(list(zip(coords[::2], coords[1::2])))
            need(poly.is_valid and poly.area > 0, "Invalid macro")
            macros[m[1]] = poly
        self.flashes = defaultdict(list)
        self.regions = defaultdict(list)
        self.copper = Polygon()
        pending = []
        dark = True
        section = None
        ap = None
        prev = None
        ring = None

        def flush():
            if pending:
                g = sh.union_all(pending)
                self.copper = (
                    self.copper.union(g) if dark else self.copper.difference(g)
                )
                pending.clear()

        for s in commands.strip().splitlines():
            if not s or s == "M02*":
                continue
            if s.startswith("G04 "):
                if s.endswith(" Start*"):
                    section = s.split()[1]
                if s.endswith(" End*"):
                    section = None
                continue
            if s in ("%LPD*%", "%LPC*%"):
                need(ring is None, "Polarity inside region")
                flush()
                dark = s == "%LPD*%"
                continue
            if s.startswith("G54D") and s.endswith("*"):
                ap = aps[s[4:-1]]
                continue
            if s == "G36*":
                need(ring is None, "Nested region")
                ring = []
                continue
            if s == "G37*":
                need(
                    ring and len(ring) >= 4 and math.dist(ring[0], ring[-1]) < 0.0001,
                    "Open region",
                )
                poly = Polygon(ring)
                if not poly.is_valid:
                    fixed = poly.buffer(0)
                    need(
                        abs(poly.area - fixed.area) < 1e-6 and fixed.is_valid,
                        "Ambiguous self-intersection",
                    )
                    poly = fixed
                need(poly.area > 0, "Empty region")
                pending.append(poly)
                self.regions[section].append(poly)
                ring = None
                continue
            m = re.fullmatch(
                r"G0([123])X(-?\d+)Y(-?\d+)(?:I(-?\d+)J(-?\d+))?D0([123])\*", s
            )
            need(m is not None, "Unsupported Gerber operation " + s[:55])
            pt = (int(m[2]) / 1e5, int(m[3]) / 1e5)
            op = m[6]
            if op == "2":
                if ring is not None:
                    need(not ring, "Multi-contour region")
                    ring.append(pt)
            elif op == "3":
                need(ap and dark and ring is None and m[1] == "1", "Unsupported flash")
                g = _flash(ap, macros, *pt)
                self.flashes[section].append((pt, g))
                pending.append(g)
            else:
                need(prev is not None, "Missing start point")
                points = [prev]
                if m[1] != "1":
                    need(m[4] is not None, "Missing arc offset")
                    points.extend(
                        _arc(prev, pt, int(m[4]) / 1e5, int(m[5]) / 1e5, m[1] == "2")
                    )
                points.append(pt)
                if ring is not None:
                    need(len(ring) > 0, "Missing contour start")
                    ring.extend(points[1:])
                else:
                    need(
                        ap and ap.startswith("C,") and float(ap[2:]) > 0,
                        "Unsupported stroke",
                    )
                    pending.append(
                        LineString(points).buffer(float(ap[2:]) / 2, quad_segs=64)
                    )
            prev = pt
        need(ring is None and dark, "Unfinished region or polarity")
        flush()
        need(self.copper.is_valid and self.copper.area > 0, "No valid copper")


def _drills(text):
    tools = {}
    points = []
    current = None
    need(
        "METRIC,LZ,0000.00000" in text
        and "G90" in text
        and text.strip().endswith("M30"),
        "Unknown drill format",
    )
    for s in text.splitlines():
        if (
            not s
            or s.startswith(";")
            or s in ("M48", "METRIC,LZ,0000.00000", "G05", "G90", "%", "M30")
        ):
            continue
        tool = re.fullmatch(r"T(\d+)C([\d.]+)", s)
        if tool:
            need(
                tool[1] not in tools and float(tool[2]) > 0, "Duplicate or invalid tool"
            )
            tools[tool[1]] = float(tool[2])
            continue
        if re.fullmatch(r"T\d+", s):
            current = tools[s[1:]]
            continue
        pos = re.fullmatch(r"X(-?\d+\.\d+)Y(-?\d+\.\d+)", s)
        need(pos and current is not None, "Unknown drill operation " + s[:40])
        points.append((float(pos[1]), float(pos[2]), current))
    return sorted(points)


def read_qa_zip(path):
    with ZipFile(path) as archive:
        src = {}
        for f in archive.infolist():
            name = Path(f.filename).name
            if f.is_dir():
                continue
            need(
                name not in src and f.file_size <= 64 * 1024**2,
                "Duplicate or oversized CAM file",
            )
            src[name] = f

        def get(name):
            return archive.read(src[name]).decode("utf-8-sig")

        need(
            not any(
                re.search(r"\.G\d+$", name) and name not in FILES.values()
                for name in src
            ),
            "Unexpected inner copper",
        )
        films = {l: Film(get(name)) for l, name in FILES.items()}
        dname = "Drill_PTH_Through.DRL"
        holes = _drills(get(dname))
        if "Drill_PTH_Through_Via.DRL" in src:
            need(
                holes == _drills(get("Drill_PTH_Through_Via.DRL")),
                "PTH and via drill lists differ. Review separately",
            )
        unsupported = [
            s
            for s in src
            if s.lower().endswith((".drl", ".xln"))
            and s not in [dname, "Drill_PTH_Through_Via.DRL", "Drill_NPTH_Through.DRL"]
        ]
        need(not unsupported, "Other drill outputs " + str(unsupported))
        npth = (
            _drills(get("Drill_NPTH_Through.DRL"))
            if "Drill_NPTH_Through.DRL" in src
            else []
        )
        return films, holes, npth
