import unittest,sys
from pathlib import Path
from importlib.util import find_spec
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from assembly_windows import link,attr,ratio,neighbors,bore,membership,measure,webs
    from shapely import Point,box,union_all

def pad(x=0,i="one",layer=1,plated=False):
    return ("U",dict(x=x,y=0,padNumber="1",primitiveId=i,net="N",layer=layer,
                     metallization=plated,shape=["RECT",10,10]))
def row(g,i="A",kind="smd",net="N"):
    return (g,dict(id=i,ref="R",pin="1",net=net,type=kind))
def face(rows,mask,paste):
    return dict(face="Top",rows=rows,mask=mask,paste=paste,holes=Point(0,0).buffer(.2),
                ink=box(1.5,0,3,1),metal=union_all([g for g,t in rows]))

@unittest.skipUnless(find_spec("shapely"),"requires shapely")
class AssemblyWindows(unittest.TestCase):
    def test_area(self):
        g=box(0,0,.2,.4)
        self.assertAlmostEqual(ratio(g,.1),2/3)
        self.assertLess(ratio(g,.15),.66)
        self.assertAlmostEqual(ratio(Point(0,0).buffer(.128,quad_segs=64),.10),.64,places=4)
        for d in (0,-1,float("inf"),True):
            with self.assertRaises(ValueError):ratio(g,d)
    def test_membership_touch(self):
        self.assertEqual(membership([box(0,0,1,1),box(1,0,3,1),box(10,0,11,1)],
                         [box(1,0,2,1),box(2.5,0,3,1)]),[[],[0,1],[]])
    def test_slot(self):
        self.assertEqual(bore([1,2,.5,1.5,0,1]).bounds,(.75,1.25,1.25,2.75))
        self.assertEqual(bore([1,2,.5,1.5,1,0]).bounds,(.25,1.75,1.75,2.25))
    def test_link(self):
        rows=link([pad(0,"a",12,False),pad(100,"b",12,True)],
             [((2.54,0),box(2,-.2,3,.2)),((0,.002),box(-1,-1,1,1))],.003)
        self.assertEqual([t["type"]for g,t in rows],["npth","pth"])
        self.assertAlmostEqual(rows[0][1]["registration_mm"],.002)
    def test_refuse_ambiguity(self):
        flash=((0,0),box(0,0,1,1))
        for pads,flashes in [([pad()],[]),([pad(),pad(1)],[flash,flash]),([pad(1)],[flash]),
                        ([pad(),pad()],[flash,((1,1),box(1,1,2,2))])]:
            with self.assertRaises(ValueError):link(pads,flashes,.003)
    def test_polygon_center(self):
        p=pad()[1]
        p["shape"]=["POLYGON",[0,0,"L",2,0,"L",2,6]]
        self.assertTrue(attr(p).distance(Point(.0254,.0762))<1e-8)
        p["shape"]=["ARC"]
        with self.assertRaises(ValueError):attr(p)
    def test_web_copper_gap(self):
        m=[box(0,0,1,1),box(1.05,0,2,1)]
        lands=[row(box(.1,.1,.9,.9)),row(box(1.15,.1,1.9,.9),"B")]
        w,=webs(m,[[0],[1]],lands,.1)
        self.assertAlmostEqual(w["gap_mm"],.05)
        self.assertAlmostEqual(w["distinct_land_gap_mm"],.25)
        self.assertFalse(w["same_land"])
        self.assertEqual(len(list(neighbors(m,.2))),1)
        self.assertFalse(webs(m,[[0],[1]],lands,.05))
    def test_web_missing(self):
        m=[box(0,0,1,1),box(1.05,0,2,1)]
        rows=[row(m[0]),row(m[1],"b","npth")]
        for ids in ([[0],[0]],[[0],[1]],[[0],[]]):
            w,=webs(m,ids,rows,.1)
            self.assertIsNone(w["distinct_land_gap_mm"])
            self.assertEqual(w["same_land"],ids==[[0],[0]])
    def test_real_intersection(self):
        g=box(-1,-1,1,1)
        f=face([row(g)],g,box(-1,-1,2,1))
        report=measure(f,[.08,.1],.66,.10)
        w,=report["paste"]
        self.assertAlmostEqual(w["outside_opening_mm2"],2)
        self.assertAlmostEqual(w["outside_metal_mm2"],2)
        self.assertGreater(w["over_bore_mm2"],.12)
        self.assertAlmostEqual(report["silk_paste_overlap_mm2"],.5)
        self.assertEqual(report["silk_mask_overlap_mm2"],0)
    def test_shared_and_split(self):
        m=box(1,1,4,2)
        g=box(1,1,2,2)
        f=face([row(g),row(box(3,1,4,2),"B","smd","G")],m,
               union_all([box(1,1,1.3,2),box(1.4,1,1.7,2)]))
        report=measure(f,[.1],.66,.1)
        self.assertEqual(report["mask"][0]["nets"],["G","N"])
        self.assertEqual([p["paste_windows"]for p in report["pads"]],[[0,1],[]])
        self.assertAlmostEqual(report["pads"][0]["paste_on_flash_mm2"],.6)
    def test_reject_bad_profile_or_empty(self):
        m=box(1,1,4,2)
        f=face([row(m)],m,m)
        for v in ([.15,.08],[.1,.1],[],[-.1]):
            with self.assertRaises(ValueError):measure(f,v,.66,.1)
        for bad in (dict(rows=[row(m),row(m)]),dict(paste=Point().buffer(1))):
            with self.assertRaises(ValueError):measure(f|bad,[.1],.66,.1)
