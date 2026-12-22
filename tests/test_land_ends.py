from pathlib import Path
import sys
import unittest

from shapely import box,Point
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from land_ends import describe, resolve


class TrackEndpointTest(unittest.TestCase):
    def test_depth_margin(self):
        z=describe(box(-.25,-.27,.25,.27), Point(0,.061),Point(0,-1.2),.35)
        self.assertEqual(z["kind"],"terminates")
        self.assertAlmostEqual(z["deepest_end_margin_mm"],.034)
    def test_distinguish_pass_from_contact(self):
        for start,end,expected in [
                ((-2,0),(2,0),"crosses"),((-.1,0),(.1,0),"contained"),((0,0),(2,0),"terminates"),
                ((1,0),(2,0),"edge"),((-2,1.02),(2,1.02),"grazes"),((-2,2),(2,2),"disjoint")]:
            with self.subTest(expected):
                for a,b in [(start,end),(end,start)]:
                    self.assertEqual(describe(box(-1,-1,1,1),Point(a),Point(b),.2)["kind"],expected)
    def test_end_inside_copper_wider_than_land(self):
        z=describe(box(-1,-1,1,1),Point(.96,0),Point(2,0),.2)
        self.assertLess(z["deepest_end_margin_mm"],0)
        self.assertEqual(z["kind"],"terminates")
    def test_invalid(self):
        for w in (0,True,-.1,float("inf")):
            with self.assertRaises(ValueError):
                describe(box(-1,-1,1,1),Point(0,0),Point(.1,.1),w)
        with self.assertRaises(ValueError):
            describe(box(-1,-1,1,1),Point(0,0),Point(0,0),.1)
    def test_stale(self):
        p=dict(net="V",layer=1,padNumber="1",x=10,y=12)
        t=dict(net="V",layer=1,primitiveId="track")
        f=dict(net="V",layer=1,designator="C",at=dict(x=10.004,y=12),primitives=["track"],
               message="track passes through same-net pad C.1 instead of terminating on it")
        for bad in (dict(layer=2),dict(at=dict(x=22,y=10)),dict(net="G"),dict(primitives=["other"])):
            with self.assertRaises(ValueError):
                resolve(t,{"C.1":[p]},dict(f,**bad))
        with self.assertRaises(ValueError):
            resolve(t,{"C.1":[p,p]},f)
        self.assertEqual(resolve(t,{"C.1":[p]},f)[0],"C.1")
