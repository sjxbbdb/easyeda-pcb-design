import sys
from pathlib import Path
import unittest
from shapely import box, union_all
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from land_access import collar,measure
from board_data import MM


class LocalCopperTest(unittest.TestCase):
    def setUp(self):
        self.land=box(-.3,-.2,.3,.2)
        self.line=box(-1,-.05,1,.05)
        self.through=dict(primitiveId="p",startX=-1/MM,endX=1/MM,startY=0,endY=0,lineWidth=.1/MM)
        self.copper=self.line|self.land

    def test_single_and_double(self):
        for n,cu in [(1,self.land|box(0,-.05,1,.05)),(2,self.copper)]:
            r=collar(self.land,cu,.1)
            self.assertAlmostEqual(r["attached_area_mm2"],.01*n)
            self.assertAlmostEqual(r["outer_contact_mm"],.1*n)

    def test_far_join(self):
        v=union_all([self.copper,box(-.15,.24,.91,.26),box(.89,0,.91,.26)])
        self.assertEqual(v.geom_type,"Polygon")
        c=collar(self.land,v,.1)
        self.assertAlmostEqual(c["attached_area_mm2"],.02)
        self.assertGreater(c["ignored_mm2"],.002)

    def test_wide_copper(self):
        ring=.2
        q=collar(self.land,box(-2,-2,2,2),ring)
        self.assertAlmostEqual(q["outer_contact_mm"],self.land.buffer(ring,quad_segs=64).length)

    def test_local_split_changes_segments_only(self):
        x=measure(self.land,self.copper,[self.through],[.1])
        y=measure(self.land,self.copper,[dict(self.through,endX=0),dict(self.through,startX=0,primitiveId="q")],[.1])
        self.assertEqual(x["collars"],y["collars"])
        self.assertEqual(x["segments"][0]["kind"],"crosses")
        self.assertEqual(y["nearest_end_mm"],0.)
        self.assertGreater(x["nearest_end_mm"],.9)

    def test_edge_only(self):
        self.assertEqual(collar(self.land,self.land,.1)["outer_contact_mm"],0.)
        self.assertIsNone(measure(self.land,self.land,[],[.1])["nearest_end_mm"])

    def test_bad_inputs(self):
        for d in ([],[.05,.05],[.1,.08],[False],[-1],[float("inf")],[1.1]):
            with self.assertRaises(ValueError):
                measure(self.land,self.copper,[],d)
        for cu,traces in [(self.line,[]),(self.land,[self.through]),(self.copper,[self.through]*2)]:
            with self.assertRaises(ValueError):
                measure(self.land,cu,traces,[.1])
