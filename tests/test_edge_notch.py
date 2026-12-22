import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from edge_notch import plan, MIL


class EdgeNotchTest(unittest.TestCase):
    def setUp(self):
        self.spec = dict(ref="M2", device="example", width=60, height=50, cx=30,
                         corner=2, opening=19, depth=5.4, lip=2, root=1,
                         body_width=13.2, antenna_depth=5.4, min_copper=.254,
                         centre_dx=.02, top_dy=10.975)
        self.pad = dict(padNumber="45", layer=1, y=11.9/MIL, rotation=-90.00000000000001,
                        shape=["RECT", .8/MIL, .4/MIL, 0])
        self.device = dict(designator="M2", device="example", layer=1, rotation=0,
                           y=7/MIL, pads=[self.pad], bbox={"maxY": 40000})
        self.board = dict(components=[self.device])

    def test_anchor_and_rotation(self):
        t = plan(self.board, self.spec)
        self.assertEqual(t["module_origin_mm"], [29.98,39.025])
        self.assertAlmostEqual(t["nominal_gap_mm"], .275)
        self.assertEqual(t["source_mil"][:2], t["source_mil"][-2:])
        self.assertEqual(t["source_mil"].count("ARC"), 8)
        self.assertEqual(t["source_mil"].count("L"), 8)
        self.pad["rotation"] = 0
        self.assertAlmostEqual(plan(self.board,self.spec)["nominal_gap_mm"], .475)

    def test_bad_geometry(self):
        for update in (dict(depth=6.3), dict(depth=5.2), dict(cx=8), dict(opening=14),
                       dict(root=0), dict(lip=4.4), dict(centre_dx=float("inf")), dict(width=-1)):
            with self.subTest(update=update), self.assertRaises(ValueError):
                plan(self.board, self.spec | update)

    def test_uncertain(self):
        for change in (dict(layer=2), dict(rotation=90), dict(pads=[]), dict(device="other"),
                       dict(pads=[self.pad | dict(rotation=45)]),
                       dict(pads=[self.pad | dict(shape=["POLYGON", []])])):
            with self.subTest(change=change),self.assertRaises(ValueError):
                plan(dict(components=[self.device | change]), self.spec)

    def test_stricter_smd_rule(self):
        # Summary can report 10 mil although native SMD-to-outline requires 0.30 mm.
        self.board["rules"] = {"copperToEdgeMil": 10}
        strict = self.spec | dict(min_copper=.30)
        with self.assertRaises(ValueError):
            plan(self.board, strict)
        with self.assertRaises(ValueError):
            plan(self.board, strict | dict(depth=5.30))
        s = strict | dict(depth=5.30, max_bare_substrate=.10)
        r = plan(self.board, s)
        self.assertEqual(r["bare_substrate_mm"], .1)
        self.assertAlmostEqual(r["nominal_gap_mm"], .375)
        self.assertAlmostEqual(r["antenna_start_y_mm"], 44.60)
        self.board["rules"]["copperToEdgeMil"] = 16
        with self.assertRaises(ValueError):
            plan(self.board, s)

    def test_invalid_angles_and_under_antenna(self):
        self.pad["rotation"] = float("nan")
        with self.assertRaises(ValueError):
            plan(self.board, self.spec)
        self.pad.update(rotation=90, y=12.2/MIL)
        with self.assertRaises(ValueError):
            plan(self.board, self.spec | dict(depth=5., max_bare_substrate=.4))
