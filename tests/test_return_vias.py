from pathlib import Path
import sys
import unittest
from hashlib import sha256
from tempfile import TemporaryDirectory
from shapely import Point, box
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from return_vias import circle_key, drill_union, local, island, consistent


class LocalReturns(unittest.TestCase):
    def setUp(self):
        self.pad = Point(0,0)
        self.rings = {"v":(Point(1,0), Point(1,0).buffer(.2032,quad_segs=64).exterior)}
        self.hole = drill_union([[1,0,.3048,.3048,0,0]])
        self.ref = box(-2,-2,2,2).difference(self.hole).buffer(-.04)
        self.cu = box(-.3,-.28,1.28,.28).difference(self.hole)
    def test_local_complete(self):
        self.assertTrue(local(self.cu,self.ref,self.pad,self.rings,1.5,.08)[0]["to_reference"])
    def test_remote_neck(self):
        g = self.cu.difference(box(.3,-1,.4,1.1)).union(box(0,.15,.22,2)).union(box(.7,.1,1,2)).union(box(.1,1.8,.8,2))
        self.assertFalse(local(g,self.ref,self.pad,self.rings,1.5,.08))
    def test_return_only_off_plane(self):
        other = self.ref.difference(box(.94,.2,1.18,.6))
        self.assertFalse(local(self.cu,other,self.pad,self.rings,1.5,.08)[0]["to_reference"])
    def test_exclude_partial_annulus(self):
        self.assertFalse(local(self.cu,self.ref,self.pad,self.rings,1.19,.08))
        bad = self.cu.difference(box(1.2,-.1,1.5,.1))
        self.assertFalse(local(bad,self.ref,self.pad,self.rings,1.5,.08))
    def test_minimum_width(self):
        g = self.cu.difference(box(.3,.03,.6,.5)).difference(box(.3,-.5,.6,-.03))
        self.assertFalse(local(g,self.ref,self.pad,self.rings,1.5,.08))
    def test_reject_missed_anchor(self):
        with self.assertRaises(ValueError):
            island(self.ref,Point(1,0))
        with self.assertRaises(ValueError):
            local(self.cu,self.ref,Point(1,0),self.rings,1.5,.08)
    def test_body_boundary(self):
        for xmax,expected in ((1.,False),(.99,False),(1.01,True)):
            self.assertEqual(local(self.cu,self.ref,self.pad,self.rings,1.5,.08,[-1,-1,xmax,1])[0]["centre_inside_body"],expected)
        for r in ([2,-1,3,1],[-1,1,1,-1],["0",0,1,1]):
            with self.assertRaises(ValueError):
                local(self.cu,self.ref,self.pad,self.rings,1.5,.08,r)
    def test_pth_matching(self):
        via=dict(x=10,y=5,diameter=20,holeDiameter=12)
        p=[.254,.127,.3048,.3048,0,0]
        self.assertAlmostEqual(circle_key(via,[p])[1].bounds[2],.254+.2032)
        for h in ([],[p,p],[p[:2]+[.31,.31,0,0]],[p[:4]+[.1,0]]):
            with self.assertRaises(ValueError):
                circle_key(via,h)
    def test_slot(self):
        self.assertTrue(drill_union([[0,0,.3,.9,0,.6]]).covers(Point(0,.4)))
        with self.assertRaises(ValueError):
            drill_union([[0,0,.3,.9,.3,.3]])
    def test_invalid_evidence(self):
        b=dict(capture=dict(identityVerified=True,documentUuid="d"), copperLayers=4,
               componentsAvailability="available", copper=dict(arcs=[],arcsAvailable=True,availability={"routing":"available"}))
        with TemporaryDirectory() as td:
            x,y=Path(td)/"x",Path(td)/"y"
            x.write_bytes(b"x")
            y.write_bytes(b"y")
            m=dict(sha256={f.name:sha256(f.read_bytes()).hexdigest() for f in (x,y)},pcb="d",mixed=[],unclaimed=[],disjoint={},unresolved_references=[])
            consistent(x,y,m,b)
            for k in ("disjoint","unclaimed","mixed","unresolved_references"):
                with self.assertRaises(ValueError):
                    consistent(x,y,dict(m,**{k:[1]}),b)
            y.write_bytes(b"other")
            with self.assertRaises(ValueError):
                consistent(x,y,m,b)
