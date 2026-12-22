"""Portable placement and voltage-drop tests."""

from copy import deepcopy
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from board_data import MM, index, read, transform, trial
from channel import lanes, scan
from clip_geometry import box, crossing, wire_hits_body
from power_budget import resistance, solve
from review import analyze, audit_copper, compare, line_check, verify_table
from report_view import render

ASSETS=Path(__file__).resolve().parents[1] / "assets"
CFG = {"fast": ["USB_D_P"], "local": ["SW_L1"], "rails": ["SYS_PWR"]}
PWR = json.loads((ASSETS / "power-example.json").read_text(encoding="utf-8"))


class Geometry(unittest.TestCase):
    def test_strict_crossing(self):
        self.assertTrue(crossing([1, 1, 3, 3], [1, 3, 3, 1]))
        self.assertFalse(crossing([1, 1, 2, 2], [2, 2, 2, 1]))

    def test_body_and_tangent(self):
        self.assertTrue(wire_hits_body([1, 0, 1, 4], [0, 1, 2, 2]))
        self.assertFalse(wire_hits_body([0, 0, 0, 4], [0, 1, 2, 2]))
        self.assertFalse(wire_hits_body([3, 0, 3, 4], [0, 1, 2, 2]))
        with self.assertRaises(ValueError):
            box([0, 0, float("nan"), 1])

    def test_mirror_before_turn(self):
        self.assertEqual(transform(2, 3, dict(angle=90, layerId=2, x=1, y=5)), (4, 7))
        self.assertEqual(transform(2, 3, dict(angle=90, layerId=1, x=1, y=5)), (-2, 7))

    def test_near_pad_width_and_sides(self):
        a = dict(x=0, y=0, side="L1", ref="a", net="foo")
        b = dict(x=4, y=0, side="L4", ref="b", net="foo")
        ps = [
            dict(side="L1", ref="g", net="GND", box=[1, 0.1, 2, 0.4]),
            dict(side="L4", ref="k", net="foo", box=[1, -1, 2, 1]),
        ]
        self.assertEqual(line_check(a, b, ps, 0)["hits"], {"L1": [], "L4": []})
        self.assertEqual(line_check(a, b, ps, 0.2)["hits"], {"L1": ["g"], "L4": []})

    def test_equal_and_too_small_gap(self):
        self.assertEqual(lanes(0, 0.45, [], 0.15, 0.15)[0]["lanes"], 1)
        self.assertEqual(lanes(0, 0.449, [], 0.15, 0.15)[0]["lanes"], 0)
        self.assertEqual(lanes(0, 2, [(0, 1.4), (0.8, 3)], 0.15, 0.15), [])

    def test_hole_blocks_both_faces(self):
        for face in ("L1", "L4"):

            def count(holes):
                return scan(
                    [], holes, [0, 0, 3.43, 1], face, "y", 0.15, 0.15, [10, 12, 14, 16], [60, 50]
                )["lanes"]

            self.assertEqual(count([]), 10)
            self.assertEqual(count([("v", 1.715, 0.5, 0.6)]), 8)
        with self.assertRaises(ValueError):
            lanes(0, 1, [], -0.5, 0.2)

    def test_json_cannot_spoof_copper(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.json"
            p.write_text('{"components":[],"copperLayers":4,"native_copper":[]}')
            self.assertNotIn("native_copper", read(p))

    def test_ambiguous_record_files(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "s.epro2"
            with ZipFile(p, "w") as z:
                z.writestr("a.epru", "")
                z.writestr("b.epru", "")
            with self.assertRaises(ValueError):
                read(p)


class Layers(unittest.TestCase):
    def test_missing_not_passed(self):
        self.assertTrue(audit_copper(None, CFG, set())["pending"])
        self.assertEqual(len(audit_copper([], CFG, set())["pending"]), 3)

    def test_signal_inner_and_referenced_bottom(self):
        nets = {"GND", "USB_D_P", "SYS_PWR", "SW_L1"}
        records = [
            dict(
                kind="LINE",
                id=str(i),
                netName=n,
                layerId=k,
                startX=0,
                startY=0,
                endX=100,
                endY=0,
                width=10,
            )
            for i, (n, k) in enumerate(
                [
                    ("GND", 15),
                    ("SYS_PWR", 16),
                    ("USB_D_P", 15),
                    ("USB_D_P", 16),
                    ("USB_D_P", 2),
                    ("SW_L1", 16),
                ]
            )
        ]
        r = audit_copper(records, CFG, nets)
        self.assertEqual([t[0] for t in r["issues"] if t[0] != "board"], ["2", "3", "4", "5"])
        self.assertAlmostEqual(r["nets"]["USB_D_P"]["L4_mm"], 2.54)
        self.assertAlmostEqual(r["nets"]["USB_D_P"]["min_track_mm"], 0.254)

    def test_arc_via_and_unassigned(self):
        r = audit_copper(
            [
                dict(
                    kind="ARC",
                    netName="GND",
                    id="a",
                    layerId=1,
                    angle=-90,
                    startX=100,
                    startY=0,
                    endX=0,
                    endY=100,
                    width=10,
                ),
                dict(kind="VIA", netName="GND", id="via"),
                dict(kind="VIA", netName="", id="other", centerX=1, centerY=3),
            ],
            CFG,
            {"GND"},
        )
        self.assertEqual(r["nets"]["GND"]["vias"], 1)
        self.assertAlmostEqual(r["nets"]["GND"]["L1_mm"], 2.54 * math.pi / 2)
        self.assertEqual(len(r["other_empty_vias_mm"]), 1)


class Power(unittest.TestCase):
    def test_shared_current_loss_and_neck(self):
        a, b = solve(PWR)["cases"].values()
        self.assertAlmostEqual(a["segments"]["主干"]["amps"], 1.2)
        self.assertAlmostEqual(a["segments"]["共用回流"]["mv"], 6)
        self.assertAlmostEqual(
            a["loads"]["负载一"]["total_mv"] - b["loads"]["负载一"]["total_mv"], 28.6666667
        )
        self.assertLess(a["loads"]["负载一"]["margin_mv"], 0)
        self.assertGreater(b["loads"]["负载一"]["margin_mv"], 0)
        self.assertAlmostEqual(
            a["loss_mw"], sum(v["total_mv"] * i for v, i in zip(a["loads"].values(), [0.8, 0.4]))
        )

    def test_vias_in_parallel(self):
        via = dict(PWR["segments"][2])
        self.assertAlmostEqual(resistance(via, 0.0172) * 2, resistance(dict(via, count=1), 0.0172))
        with self.assertRaises(ValueError):
            resistance(dict(via, count=0), 0.0172)

    def test_invalid_paths(self):
        for replacement in [[], ["主干"], ["共用回流", "共用回流"]]:
            m = deepcopy(PWR)
            m["cases"][0]["loads"][0]["return"] = replacement
            with self.assertRaises(ValueError):
                solve(m)

    def test_incomplete_and_nonfinite(self):
        for x in (True, -1, 0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                resistance(dict(PWR["segments"][0], width_mm=x), 0.0172)


if __name__ == "__main__":
    unittest.main()
