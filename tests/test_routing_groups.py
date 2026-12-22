import sys
import unittest
from pathlib import Path
import shapely as sh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import series_pairs as pairs
from cam_groups import group,anchor
from route_folds import screen


class SeriesTests(unittest.TestCase):
    def setUp(self):
        self.g={n:{k:[dict(estimated_mm=2.,via_count=0),dict(estimated_mm=3.,via_count=0)]
                   for k in ("P","N")} for n in ("CLK","D")}
        self.a=dict(layer=1,shape=["RECT",12,12],width=12,height=12,rotation=0,x=0,y=0,primitiveId="a")
        self.pads=[("R.2",self.a),("J.1",dict(self.a,x=100,primitiveId="b")),
                   ("J.1",dict(self.a,x=200,primitiveId="c"))]
        self.line=[["l","CLK",1,.12,0,0,5.08,0]]
        self.refs=["R.2","J.1","J.1"]

    def test_cancellation(self):
        p=self.g["D"]["P"]
        p[0]["estimated_mm"]+=.3
        p[1]["estimated_mm"]-=.3
        self.assertEqual(pairs.compare(self.g,.254,.762)["issues"],["D/chip","D/connector"])

    def test_spread(self):
        self.g["D"]["N"][0]["estimated_mm"]+=.8
        self.g["D"]["P"][0]["estimated_mm"]+=.6
        self.assertEqual(pairs.compare(self.g,.254,.762)["issues"],["all_lane_spread"])
        self.g["D"]["P"][0]["estimated_mm"]+=.2
        self.assertIn("pair_mean_spread",pairs.compare(self.g,.254,.762)["issues"])

    def test_vias(self):
        self.g["CLK"]["N"][1]["via_count"]=2
        self.assertEqual(pairs.compare(self.g,.254,.762)["issues"],["CLK/unequal_vias"])

    def test_double(self):
        self.assertAlmostEqual(pairs.section(self.line,self.pads,self.refs,1.6)["estimated_mm"],5.08)

    def test_contact_identity(self):
        for p in (self.pads[:2],self.pads[:2]+self.pads[1:2],[self.pads[0],("J.2",self.pads[1][1]),self.pads[2]]):
            with self.assertRaises(ValueError):
                pairs.section(self.line,p,self.refs,1.6)

    def test_stub(self):
        with self.assertRaises(ValueError):
            pairs.section(self.line+[["l","CLK",1,.12,1,0,1,.8]],self.pads,self.refs,1.6)

    def test_wrong_board(self):
        with self.assertRaises(ValueError):
            pairs.analyze(dict(capture=dict(identityVerified=True,projectUuid="wrong"),copper={}),dict(project="ok"))


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.a=sh.box(0,0,1,1)
        self.b=sh.box(2,0,3,1)
        self.layers={1:[self.a,self.b],2:[sh.box(0,0,3,1)]}
        self.pads=[("P","X",sh.Point(.1,.2),1),("P","Y",sh.Point(2.2,.2),1)]
        self.vias=[("P","@v/0",sh.Point(.6,.6),12),("P","@v/1",sh.Point(2.6,.6),12)]

    def test_wrong_face(self):
        r=group(self.layers,self.pads)
        self.assertEqual(len(r["disjoint"]["P"]),2)
        self.assertEqual(len(r["unclaimed"]),1)

    def test_cross_layer(self):
        r=group(self.layers,self.pads+self.vias)
        self.assertEqual(r["group_counts"],{"P":1})
        self.assertFalse(r["mixed"] or r["unclaimed"])

    def test_short(self):
        r=group(self.layers,self.pads+self.vias+[("Q","Z",sh.Point(2.3,.1),1)])
        self.assertEqual(r["mixed"][0]["nets"],["P","Q"])

    def test_missing_land(self):
        with self.assertRaises(ValueError):
            group(self.layers,self.pads+[("Q","Z",sh.Point(3.3,.1),1)])

    def test_reject_unknown_polygon(self):
        with self.assertRaises(ValueError):
            anchor(dict(shape=["POLYGON",[0,0,"ARC",1,1,10,10]]))


class FoldTests(unittest.TestCase):
    def setUp(self):
        self.rows=[["v","F",12,.508,.3048,0,0],["l","F",1,.145,0,0,.18,0],
                   ["l","F",1,.145,.18,0,1,0],["l","F",1,.145,1,0,1,.328],
                   ["l","F",1,.145,1,.328,0,.328]]

    def test_local_threshold(self):
        # Adjacent centres nominally 0.70000 mm apart, represented in binary floats.
        for extra, expected in ((0,False), (.00002,True)):
            rows=[["v","V",12,.5588,.3048,29.51,3.235],
                  ["l","V",1,.7,29.51,3.235,29.51,3.935+extra],
                  ["l","V",1,.7,29.51,3.935+extra,29.51,5.06]]
            self.assertEqual(bool(screen(rows,["V"],.105,.7)["folds"]),expected)

    def test_fold(self):
        r=screen(self.rows,["F"],.105,.7)
        self.assertEqual(len(r["folds"]),1)
        self.assertAlmostEqual(r["folds"][0]["gap_mm"],.0015)

    def test_clean(self):
        for s in self.rows:
            for i,v in enumerate(s):
                if v==.328:s[i]=.5
        self.assertFalse(screen(self.rows,["F"],.105,.7)["folds"])

    def test_duplicate(self):
        r=screen(self.rows+[["l","F",1,.2,.1,0,.2,0]],["F"],.105,.7)
        self.assertAlmostEqual(r["overlaps"][0]["extra_mm"],.1)

    def test_missing(self):
        with self.assertRaises(ValueError):
            screen(self.rows,["G"],.105,.7)


class OffsetTests(unittest.TestCase):
    def pair(self,first,second,layer=2,net='F',width=.15):
        rows=[['l','F',2,.15,*first],['l',net,layer,width,*second]]
        return screen(rows,['F'],.105,.7)['offset_overlaps']

    def test_resistor_real_case(self):
        q=self.pair([21.892,34.158,21.892,34.783],[21.90,34.60,21.90,34.16])
        self.assertEqual(q[0]['rows'],[0,1])
        self.assertAlmostEqual(q[0]['shared_mm'],.44)
        self.assertAlmostEqual(q[0]['offset_mm'],.008)

    def test_diagonal_and_subsegment(self):
        q=self.pair([1,1,2,2],[1.5,1.52,2.5,2.52])
        self.assertAlmostEqual(q[0]['offset_mm'],.02/2**.5)
        self.assertAlmostEqual(q[0]['shared_mm'],.49*2**.5)

    def test_collinear_kept_separate(self):
        self.assertFalse(self.pair([0,0,1,0],[.1,0,.9,0]))

    def test_unrelated_lines(self):
        for opts in [dict(layer=1),dict(net='G'),dict(width=.06)]:
            self.assertFalse(self.pair([1,1,2,1],[1,1.04,2,1.04],**opts))

    def test_bend_cross_end_and_gap(self):
        for b in ([.2,-.3,.2,.3],[0,.02,.5,.05],[1,.02,2,.02],[.1,.076,.6,.076]):
            self.assertFalse(self.pair([0,0,1,0],b))

    def test_narrower_radius_inclusive(self):
        self.assertEqual(len(self.pair([0,0,1,0],[.1,.04,.6,.04],width=.08)),1)
