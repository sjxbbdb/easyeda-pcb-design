import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from notch_film import verify
from edge_notch import plan, MIL

# Synthetic contour for a 72 mm x 42 mm exercise with an 18 x 6 mm notch.
GKO = """%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.254*%
G75*
G54D10*
G01X0Y200000D02*
G01X0Y4000000D01*
G02X200000Y4200000I200000J0D01*
G01X2500000Y4200000D01*
G02X2700000Y4000000I0J-200000D01*
G01X2700000Y3700000D01*
G03X2800000Y3600000I100000J0D01*
G01X4400000Y3600000D01*
G03X4500000Y3700000I0J100000D01*
G01X4500000Y4000000D01*
G02X4700000Y4200000I200000J0D01*
G01X7000000Y4200000D01*
G02X7200000Y4000000I0J-200000D01*
G01X7200000Y200000D01*
G02X7000000Y0I-200000J0D01*
G01X200000Y0D01*
G02X0Y200000I0J200000D01*
M02*"""


class NotchFilmTest(unittest.TestCase):
    def setUp(self):
        s = json.loads((ROOT/"assets/top-notch-example.json").read_text())
        pad = dict(padNumber="50", shape=["RECT", 0.8/MIL, .4/MIL], y=4.9/MIL,
                   rotation=90, layer=1)
        mod = dict(designator=s["ref"], device=s["device"], layer=1, rotation=0, y=0, pads=[pad])
        self.plan = plan({"components":[mod]}, s)

    def test_profile(self):
        t = verify(GKO, self.plan)
        self.assertEqual(t["radii_mm"], [2,2,1,1,2,2,2,2])
        self.assertTrue(t["closed"] and t["tangent"])

    def test_reject_unsafe(self):
        for a,b in (("G03X280","G02X280"),("3600000","3590000"),("I100000J0","I90000J0"),
                    ("%MOMM","%MOIN"),("G75*","G74*"),("G01X0Y4000000D01","G01X0Y4000000D02"),
                    ("M02*","G01X3Y1D01*\\nM02*"),("G02X0Y200000","G02X0Y200001")):
            self.assertIn(a,GKO)
            with self.subTest(a=a),self.assertRaises(ValueError):
                verify(GKO.replace(a,b),self.plan)
