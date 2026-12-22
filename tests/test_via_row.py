from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from via_row import solve


class ViaRow(unittest.TestCase):
    def setUp(self):
        self.x=dict(copper_gap=.155,drill_gap=.3,track_gap=.105,cross_gap=.155,
                    vias=[dict(id=str(k),min=0,max=1.7,outer=.508,hole=.3048) for k in range(3)],
                    crossings=[[],[.13]])
    def test_pitch(self):
        r=solve(self.x)
        self.assertTrue(r["feasible"])
        for a,b in zip(r["minimum_pitch_mm"],(.663,.948)):
            self.assertAlmostEqual(a,b)
    def test_constrained_order(self):
        self.x["vias"][1]["min"]=.82
        r=solve(self.x)
        self.assertFalse(r["feasible"])
        self.assertTrue(r["conflicting_ids"])
        self.assertIsNone(r["windows"][0]["trial_mm"])
    def test_drill_limit(self):
        self.x["drill_gap"]=.48
        self.assertAlmostEqual(solve(self.x)["minimum_pitch_mm"][0],.7848)
    def test_mixed_sizes_and_two_tracks(self):
        self.x["vias"][1]["outer"]=.5588
        self.x["crossings"][1]=[.13,.127]
        r=solve(self.x)
        self.assertFalse(r["feasible"])
        self.assertAlmostEqual(r["minimum_pitch_mm"][1],1.2054)
    def test_fixed_centres(self):
        for t,x in zip(self.x["vias"],[0,.663,1.611]):
            t["min"]=t["max"]=x
        self.assertTrue(solve(self.x)["feasible"])
    def test_bad(self):
        for k,v in [("track_gap",None),("cross_gap",True),("crossings",[[0],[]]),
                    ("crossings",[]),("copper_gap",float("nan")),("drill_gap",-1)]:
            with self.assertRaises(ValueError):
                solve(dict(self.x,**{k:v}))
        self.x["vias"][0]["id"]="1"
        with self.assertRaises(ValueError):
            solve(self.x)
