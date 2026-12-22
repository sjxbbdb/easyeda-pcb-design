"""Check round via margins independently of network spacing rules."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from via_land_screen import screen


class ViaLand(unittest.TestCase):
    def setUp(self):
        self.pad = dict(width=43.3, height=23.6, x=518.8, y=410, padNumber="2",
                        layer=1, net="GND", rotation=180, shape=["RECT",43.3,23.6,0],
                        availability=dict(shape="available"))
        self.via = dict(x=490, y=410, net="GND", diameter=25, holeDiameter=12)
        self.data = dict(semanticSha256="a", capture=dict(identityVerified=True),
                         componentsAvailability="available",
                         components=[dict(availability=dict(pads="available"), designator="U1",
                                          pads=[self.pad])],
                         copper=dict(vias=[self.via], availability=dict(vias="available")))

    def test_edge_contact_but_bore_outside(self):
        row = screen(self.data, min_bore_mil=6)["review"][0]
        self.assertEqual((row["bore_gap_mil"], row["rim_gap_mil"]), (1.15, -5.35))
        self.assertTrue(row["same_net"])
        self.via["x"] = 570
        self.assertFalse(screen(self.data, min_bore_mil=6)["review"])

    def test_candidate_cannot_use_a_different_board_state(self):
        self.data["copper"]["vias"] = []
        proposal = dict(semanticSha256="b", add=[self.via])
        with self.assertRaises(ValueError):
            screen(self.data, min_bore_mil=6, proposed=proposal)
        proposal["semanticSha256"] = "a"
        self.assertEqual(len(screen(self.data, min_bore_mil=6, proposed=proposal)["review"]), 1)

    def test_rotation_and_unsupported_geometry(self):
        self.pad.update(rotation=90, width=23.6, height=43.3)
        self.assertFalse(screen(self.data, min_bore_mil=6)["review"])
        self.pad["rotation"] = 45
        with self.assertRaises(ValueError):
            screen(self.data, min_bore_mil=6)

    def test_round_land_and_other_net(self):
        self.pad.update(shape=["ELLIPSE",50,50], width=50, height=50, net="VCC")
        row = screen(self.data, min_bore_mil=6)["review"][0]
        self.assertLess(row["bore_gap_mil"], 0)
        self.assertFalse(row["same_net"])
