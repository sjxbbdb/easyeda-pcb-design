import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from shapely import box
from ground_vip import allowed,check_contact,edge_contact

class GroundVIP(unittest.TestCase):
    def setUp(self):
        self.v=dict(net="GND",x=0,y=0,diameter=20,holeDiameter=12,primitiveId="v")
        self.pad=box(-.3,-.6,.3,.6)
        self.free=box(2,2,3,3)
        self.top=dict(mask=self.pad,paste=self.pad,metal=self.pad)
        self.back=dict(mask=self.free,paste=self.free,metal=self.pad)
        self.ground=self.pad
    def probe(self,n="GND"):
        return check_contact(self.v,"C.2",self.pad,n,"Bottom",self.top,self.back,self.ground)
    def test_one_nominated(self):
        a=self.probe()
        self.assertAlmostEqual(a["rim_margin_mm"],.046)
        self.assertEqual(allowed([a],["C.2"]),[a])
    def test_overhang(self):
        self.v["x"]=2.5
        with self.assertRaises(ValueError):self.probe()
    def test_unrelated_copper(self):
        with self.assertRaises(ValueError):self.probe("VSYS")
    def test_isolated_ground(self):
        self.ground=self.free
        with self.assertRaises(ValueError):self.probe()
    def test_backside_opening(self):
        for field in ("mask","paste"):
            self.back[field]=self.pad
            with self.assertRaises(ValueError):self.probe()
            self.back[field]=self.free
    def test_hole_outside_opening(self):
        for field in ("mask","paste"):
            self.top[field]=box(-.1,-.15,.3,.6)
            with self.assertRaises(ValueError):self.probe()
            self.top[field]=self.pad
    def test_annulus(self):
        self.back["metal"]=self.free
        with self.assertRaises(ValueError):self.probe()
    def test_missing_or_extra(self):
        a=self.probe()
        for rows,pins in [([],["C.2"]),([a,a],["C.2"]),([a],["C.2","R.1"]),([a],["C.2","C.2"]),([a],[])]:
            with self.assertRaises(ValueError):allowed(rows,pins)

    def edge(self):
        return edge_contact(self.v,"J.6",self.pad,"GND","Bottom",self.top,self.back,self.ground)
    def at_edge(self):
        self.v["x"]=.5/.0254
        self.top["metal"]=self.back["metal"]=self.ground=box(-1,-1,1,1)
    def test_edge_nominal(self):
        self.at_edge()
        self.top["mask"]=box(-.4,-.8,.35,.8)
        result=self.edge()
        self.assertTrue(result["unresolved"])
        self.assertAlmostEqual(result["pad_to_bore_signed_mm"],.0476)
        self.assertAlmostEqual(result["pad_to_annulus_signed_mm"],-.054)
        self.assertAlmostEqual(result["mask_to_bore_signed_mm"],-.0024)
        with self.assertRaises(ValueError):self.probe()
    def test_exclude_inside(self):
        with self.assertRaises(ValueError):self.edge()
    def test_exclude_bore_on_land(self):
        self.at_edge()
        self.v["x"]=.44/.0254
        with self.assertRaises(ValueError):self.edge()
    def test_exclude_miss(self):
        self.at_edge()
        self.v["x"]=.57/.0254
        with self.assertRaises(ValueError):self.edge()
    def test_edge_unconnected(self):
        self.at_edge()
        self.ground=self.free
        with self.assertRaises(ValueError):self.edge()
    def test_invalid_opening(self):
        self.at_edge()
        self.top["paste"]=self.pad.difference(self.pad)
        with self.assertRaises(ValueError):self.edge()
