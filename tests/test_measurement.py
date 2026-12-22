"""Offline behavior tests. Optional board paths are passed by environment."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile
from importlib.util import find_spec

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from scope_check import compare

HAS_GEO = find_spec("shapely") is not None
HAS_SOLVER = all(find_spec(s) is not None for s in ("numpy", "scipy"))
if HAS_GEO:
    from shapely import Point, box
    from copper_film import Film
    from film_check import audit, cut_test, neck
if HAS_SOLVER:
    from impedance import estimate, from_film


class Native(unittest.TestCase):
    def test_other_board_change(self):
        with tempfile.TemporaryDirectory() as td:
            fs = []
            for i in range(2):
                fs.append(Path(td) / f"{i}.epro2")
                lines = []
                for name in ["PCB1", "PCB2"]:
                    for k, v in [
                        ("DOCHEAD", dict(uuid=name + "u", docType="PCB")),
                        ("META", dict(title=name)),
                        ("LINE", dict(x=i)),
                    ]:
                        lines.append(
                            json.dumps(dict(type=k, id="a"))
                            + "||"
                            + json.dumps(v)
                            + "|\n"
                        )
                with ZipFile(fs[-1], "w") as z:
                    z.writestr("demo.epru", "".join(lines))
            self.assertEqual(compare(*fs, "PCB2", ["LINE"])["other_changed"], ["PCB1u"])
            self.assertEqual(compare(*fs, "PCB2", [])["unexpected_kinds"], ["LINE"])
            with self.assertRaises(ValueError):
                compare(*fs, "bad", [])


@unittest.skipUnless(HAS_GEO, "needs Shapely 2")
class Copper(unittest.TestCase):
    def test_parallel_and_series(self):
        a = Point(0.5, 0.5)
        end = box(8, 0, 9, 1)
        pad = box(3, 0, 4, 1)
        solid = box(0, 0, 9, 1)
        self.assertFalse(cut_test(solid, a, end, pad, 0))
        self.assertTrue(cut_test(solid.union(box(2, 0.5, 5, 2)), a, end, pad, 0.05))
        self.assertTrue(cut_test(box(0, 0, 9, 1.02), a, end, pad, 0))
        self.assertFalse(cut_test(box(0, 0, 9, 1.02), a, end, pad, 0.05))
        with self.assertRaises(ValueError):
            cut_test(solid, a, end, box(0, 0, 1, 1), 0)

    def test_geometry(self):
        g = box(0, 0, 3, 3).union(box(2, 1.3, 6, 1.7)).union(box(5, 0, 8, 3))
        self.assertAlmostEqual(neck(g, Point(1, 1), Point(7, 1), 0), 0.4, places=3)
        with self.assertRaises(ValueError):
            neck(g, Point(1, 1), Point(9, 1), 0)

    def test_negative_layer_and_unknown(self):
        raw = "%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,1*%\n%ADD11C,0.5*%\nG75*\nG54D10*\nG01X0Y0D03*\n%LPC*%\nG54D11*\nG01X0Y0D03*\n%LPD*%\nM02*"
        # Clear flashes are explicitly unsupported. Use a clear region for the positive case.
        with self.assertRaises(ValueError):
            Film(raw)
        raw = raw.replace(
            "G54D11*\nG01X0Y0D03*",
            "G36*\nG01X-1000Y-1000D02*\nG01X1000Y-1000D01*\nG01X1000Y1000D01*\nG01X-1000Y1000D01*\nG01X-1000Y-1000D01*\nG37*",
        )
        self.assertFalse(Film(raw).copper.contains(Point(0, 0)))
        for bad in [
            raw.replace("MOMM", "MOIN"),
            raw.replace("G36*", "G36*\nG12*"),
            raw.replace("M02*", ""),
        ]:
            with self.assertRaises(ValueError):
                Film(bad)

@unittest.skipUnless(HAS_SOLVER, "needs NumPy and SciPy")
class Impedance(unittest.TestCase):
    def test_from_film(self):
        row = {"widths_mm": [0.24, 0.24], "gap_mm": 0.24, "net_order": ["P", "N"]}
        f = {"profile_loaded": True, "gerber_sha256": "sample", "sections": [row]}
        got = from_film({}, f, ["sections:1"])["sections"][0]
        self.assertAlmostEqual(got[2], 0.48)
        for cases in ([], ["sections:0"], ["other:1"]):
            with self.assertRaises(ValueError):
                from_film({}, f, cases)
        row["widths_mm"] = [0.2, 0.24]
        with self.assertRaises(ValueError):
            from_film({}, f, ["sections:1"])

    def test_model(self):
        cfg = json.loads((ROOT / "assets/stack-example.json").read_text())
        for cases in [[["bad", 0.2, 0.19]], [["infinite", float("inf"), 0.5]], []]:
            with self.assertRaises(ValueError):
                estimate(dict(cfg, sections=cases))
        cases = [cfg["sections"][1], cfg["sections"][-1]]
        a, b = estimate(dict(cfg, sections=cases, copper_mm=[0.035]))
        self.assertAlmostEqual(a["fine_ohm"], 99.642, delta=0.015)
        self.assertAlmostEqual(b["fine_ohm"], 50.736, delta=0.015)
