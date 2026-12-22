from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from route_receipt import verify, via_size


class Receipt(unittest.TestCase):
    def setUp(self):
        self.l = ["l","X",1,.18,1,2,3,2]
        self.a = self.l[:6]+[2,2]
        self.b = self.l[:4]+[3,2,2,2]
        self.v = ["v","X",12,.508,.3048,3,2]

    def test_split(self):
        for f,r in (([self.l],[self.a,self.b]),([self.a,self.b],[self.l])):
            self.assertEqual(verify(f+[self.v],r+[self.v])["groups"],2)

    def test_mismatch(self):
        for bad in ([self.a], [self.a,self.b,self.b], [self.l[:6]+[3.01,2]],
                    [self.l[:2]+[2]+self.l[3:]], [self.l[:3]+[.175]+self.l[4:]],
                    [self.a,self.b[:-2]+[2.001,2]], [self.l, self.v]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify([self.l],bad)

    def test_via(self):
        for v in (self.v[:4]+[.3,3,2],self.v[:5]+[3,2.0002], ["v","Y"]+self.v[2:]):
            with self.assertRaises(ValueError):
                verify([self.v],[v])

    def test_radius_rule(self):
        rule=dict(minRadius=9.8425,maxRadius=196.85,minInner=5.9055,maxInner=124.)
        via_size(20.,12.,rule)
        for od,drill in [(18,12),(20,10),(21.9,12),(21,11.9),(20,20)]:
            with self.assertRaises(ValueError):
                via_size(od,drill,rule)

    def test_rounding_at_short_split(self):
        base = ["l","X",1,.54]
        full = [base+[37.648,14.704,38.467,13.885]]
        a=base+[37.64799938,14.70399904,37.78000064,14.57200032]
        b=base+[37.78000064,14.57200032,38.4670007,13.8849999]
        verify(full,[a,b])
        with self.assertRaises(ValueError):
            verify(full,[a,b[:-1]+[13.88506]])

    def test_different_width_duplicate(self):
        with self.assertRaises(ValueError):
            verify([self.l],[self.l,self.a[:3]+[.12]+self.a[4:]])
