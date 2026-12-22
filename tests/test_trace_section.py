import unittest,sys
from pathlib import Path
from importlib.util import find_spec
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
if find_spec("shapely"):
    from trace_section import measure,station,slit
    from shapely import Point,LineString,box,union_all
@unittest.skipUnless(find_spec("shapely"),"requires shapely")
class TraceSection(unittest.TestCase):
    def setUp(self):
        self.anchors=[("left",box(-1,-1,0,1)),("@via",box(2,-1,3,1))]
        self.face=union_all([box(-.5,-.12,2.5,.12)]+[v for n,v in self.anchors])
    def sample(self,face=None,labels=None):
        return measure(self.face if face is None else face,self.anchors if labels is None else labels,
                       [-.5,0],[2.5,0],.24,.025,3)
    def test_split(self):
        m=self.sample()
        self.assertEqual(m['cut']['groups'],[['@via'],['left']])
        self.assertAlmostEqual(m['minimum_mm'],.24)
        self.assertAlmostEqual(m['free_axis_mm'],2.)
    def test_bypass(self):
        a=self.sample(self.face.union(box(-.5,.55,2.5,.7)))
        self.assertEqual(a["cut"]["state"],"local_bypass")
    def test_touch(self):
        w=slit(self.face,LineString([(0,-1),(0,1)]),self.anchors)
        self.assertEqual(w["state"],"touches_contact")
    def test_in_pad(self):
        m=measure(self.face,self.anchors,[-.5,0],[-.25,0],.15,.01,3)
        self.assertIsNone(m["minimum_mm"])
        self.assertEqual(m["cut"]["state"],"axis_in_contacts")
    def test_window_clip(self):
        a=measure(box(-1,-1,4,4),[],[0,0],[1,0],.2,.08,.6)
        self.assertEqual(a["cut"]["state"],"truncated")
    def test_separate_strips(self):
        g=self.face.union(box(-.5,.55,2.5,.7))
        self.assertAlmostEqual(station(g,Point(1,0),(1,0),3)[0].length,.24)
    def test_hole(self):
        face=box(0,0,4,4)-Point(2,2).buffer(.5)
        with self.assertRaises(ValueError):station(face,Point(2,2),(1,0),3)
    def test_alt(self):
        labels=self.anchors+[('pad',box(.94,.08,1.06,.12))]
        c=self.sample(labels=labels)['cut']
        self.assertIn("alternate_section_mm",c)
        self.assertEqual(c["state"],"split")
    def test_invalid(self):
        with self.assertRaises(ValueError):self.sample(labels=self.anchors+self.anchors)
        with self.assertRaises(ValueError):measure(self.face,[],[0,0],[1,0],.2,0,2)
        with self.assertRaises(ValueError):slit(self.face,LineString([(0,-1),(0,1)]),[],1)
