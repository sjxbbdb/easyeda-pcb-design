from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from shapely import box, Point
    from layout_windows import evaluate, ports, proximity, ribbon, holes_mask


@unittest.skipUnless(find_spec("shapely"),"needs shapely")
class Windows(unittest.TestCase):
    def setUp(self):
        self.s=dict(id="port",source="test",face="L4",ref="GND",margin_mm=0,
                    strips=[dict(net=k,a=[1,y],b=[5,y],width_mm=.2) for k,y in (("P",1),("N",2))])
        self.top=box(0,0,6,3)
        self.bank={("L4","P"):box(0,.89,6,1.11),("L4","N"):box(0,1.89,6,2.11),
                   ("L3","GND"):self.top,("L2","GND"):self.top}
        self.empty=holes_mask([])

    def test_bottom_must_use_adjacent_plane(self):
        self.assertEqual(ribbon(self.s,self.bank,self.empty)["status"],"covered")
        self.bank["L3","GND"]=self.top.difference(box(3,1.2,4,1.6))
        self.bank["L3","VDD"]=box(3,1.2,4,1.6)
        r=ribbon(self.s,self.bank,self.empty)
        self.assertAlmostEqual(r["between_mm2"],.4)
        self.assertEqual(r["under_strips_mm2"],0)
        self.assertEqual(r["status"],"gap")

    def test_ignore_nothing_in_via_mask(self):
        self.bank["L3","GND"]=self.top.difference(box(2.9,.7,3.1,1.1))
        r=ribbon(self.s,self.bank,self.empty,{"P":[Point(3,.98).buffer(.1)]},.2)
        self.assertEqual(r["status"],"gap")
        self.assertEqual(r["outside_signal_vias_mm2"],0)
        self.assertAlmostEqual(r["near_signal_vias_mm2"],.04)

    def test_margin_versus_hole(self):
        self.s["margin_mm"]=.3
        for y,expected in [(2.25,"margin"),(1.5,"gap"),(2.7,"covered")]:
            r=ribbon(self.s,self.bank,holes_mask([(3,y,.15)]))
            self.assertEqual(r["status"],expected)

    def test_wrong_face_wrong_width_or_hole_refused(self):
        for s in [dict(self.s,face="L2"),dict(self.s,margin_mm=float("nan")),
                  dict(self.s,strips=[dict(self.s["strips"][0],width_mm=.5)]),
                  dict(self.s,strips=[self.s["strips"][0]]*2),
                  dict(self.s,ref="P"),dict(self.s,source="")]:
            with self.assertRaises(ValueError):
                ribbon(s,self.bank,self.empty)
        with self.assertRaises(ValueError):
            ribbon(self.s,self.bank,holes_mask([(3,1,.2)]))

    def test_single_and_rev_pair(self):
        a,b=self.s["strips"]
        self.assertEqual(ribbon(dict(self.s,strips=[a]),self.bank,self.empty)["status"],"covered")
        for r in [dict(b,a=b["b"],b=b["a"]),dict(b,a=[2,2],b=[6,2]),dict(b,b=[4,2])]:
            with self.assertRaises(ValueError):
                ribbon(dict(self.s,strips=[a,r]),self.bank,self.empty)

    def test_separate_measurements_for_two_ends(self):
        ids=["U1.1","C1.1","C1.2","U1.2"]
        pads={k:[(("L1",j),v,box(x,0,x+1,1))] for k,j,v,x in zip(ids,[0,0,1,2],"VVGG",[0,2,7,4])}
        s=dict(id="p",source="sheet",pins=ids,supply="V",ground="G")
        r=ports(s,pads)
        self.assertEqual((r["supply_edge_mm"],r["return_edge_mm"]),(1,2))
        self.assertTrue(r["supply_same_face_island"])
        self.assertFalse(r["return_same_face_island"])
        with self.assertRaises(ValueError):
            ports(dict(s,supply="G"),pads)
        pads[ids[0]]*=2
        with self.assertRaises(ValueError):
            ports(s,pads)

    def test_near_or_opposite(self):
        spec=dict(id="protect",source="fixture",a=["L4","P"],b=["L4","N"])
        self.assertAlmostEqual(proximity(spec,self.bank)["xy_gap_mm"],.78)
        self.bank["L1","FB"]=box(3,1,4,3)
        q=proximity(dict(spec,b=["L1","FB"]),self.bank)
        self.assertEqual(q["xy_gap_mm"],0)
        self.assertAlmostEqual(q["projected_overlap_mm2"],.11)

    def test_no_silent_empty_or_duplicate(self):
        for w in [[],[self.s,self.s]]:
            with self.assertRaises(ValueError):
                evaluate(dict(ribbons=w,ports=[],proximity=[]),self.bank,{},[])
