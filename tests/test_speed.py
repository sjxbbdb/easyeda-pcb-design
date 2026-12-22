from pathlib import Path
import sys
import unittest
import copy
import shapely as sh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from fixed_copper import inspect, via_holes
from transition_copper import voids, analyze
from bus_paths import tree_path, review


class FixedCopperTests(unittest.TestCase):
    def setUp(self):
        self.f=dict(primitiveId="hp",net="HP",geometryAvailable=True,layer=16,fillMode="solid",lineWidth=.2,
                    source=[0,0,"L",100,0,100,100,0,100,0,0])
        self.v=["v","SYS",12,.508,.3048,1,1]

    def test_hidden_inner_fill(self):
        issues=inspect([self.f],[self.v],.1524,.17526)["violations"]
        self.assertEqual([r["feature"] for r in issues],["via","drill"])
        self.assertTrue(all(r["gap_mm"]<0 for r in issues))

    def test_layers(self):
        line=["l","SYS",1,.2,1,1,3,1]
        self.assertFalse(inspect([self.f],[line],.1,.2)["violations"])
        line[2]=16
        self.assertEqual(len(inspect([self.f],[line],.1,.2)["violations"]),1)

    def test_same_net_and_boundary(self):
        self.v[1]="HP"
        self.assertFalse(inspect([self.f],[self.v],.1524,.17526)["violations"])
        self.v[1]="SYS"
        self.v[-2]=2.54+.254+.153
        self.assertEqual(inspect([self.f],[self.v],.1524,.17526)["violations"][0]["feature"],"via")

    def test_unsupported(self):
        for changes in (dict(layer=12),dict(source=[0,0,"ARC",30,10,10,20,20]),dict(geometryAvailable=False)):
            with self.assertRaises(ValueError):
                inspect([dict(self.f,**changes)],[self.v],.1,.1)


class BusTests(unittest.TestCase):
    def setUp(self):
        self.a=(1,sh.box(-.1,-.1,.1,.1))
        self.b=(2,sh.box(3.9,-.1,4.1,.1))
        self.rows=[["l","CLK",1,.15,0,0,2,0],["v","CLK",12,.508,.3048,2,0],
                   ["l","CLK",2,.15,2,0,4,0],["l","CLK",2,.16,3,0,3,1]]

    def test_stub_is_not_main_line(self):
        r=tree_path(self.rows,self.a,self.b,1.6)
        self.assertAlmostEqual(r["estimated_mm"],5.6)
        self.assertEqual((r["via_count"],r["excluded_xy_mm"]),(1,1))

    def test_via_and_disjoint(self):
        for bad in (self.rows[:1]+self.rows[2:],self.rows+[["l","CLK",1,.15,5,0,6,0]],
                    self.rows+[self.rows[0]],self.rows+[["l","CLK",2,.15,3,1,4,.5],["l","CLK",2,.15,4,.5,3,0]]):
            with self.assertRaises(ValueError):
                tree_path(bad,self.a,self.b,1.6)

    def test_unsplit_branch_via(self):
        data=[["l","DAT",2,.145,0,0,4,0],["v","DAT",12,.508,.3048,2,0],
              ["l","DAT",1,.16,2,0,2,1]]
        r=tree_path(data,(2,self.a[1]),self.b,1.6)
        self.assertEqual((r["via_count"],r["excluded_vias"],r["estimated_mm"]),(0,1,4))
        self.assertAlmostEqual(r["excluded_xy_mm"],1)
        data[1][-1]=data[2][-3]=.0001
        with self.assertRaises(ValueError):
            tree_path(data,(2,self.a[1]),self.b,1.6)

    def test_clock_reference(self):
        board=dict(capture=dict(documentUuid="P",projectUuid="X",documentType="pcb",identityVerified=True),
                   componentsAvailability="available",components=[],copperLayers=4,copper=dict(lines=[],vias=[],
                   availability=dict(routing="available",vias="available"),arcsAvailable=True,arcs=[]))
        lanes={}
        for i,n in enumerate(("CLK","DATA")):
            parts=[]
            for j,net in enumerate((n+"_a",n+"_b")):
                refs=["U1.1","R.1"]if j==0 else ["R.2","U2.1"]
                refs=[n+r for r in refs]
                parts.append([net,*refs])
                y=100*i
                u=200*j
                v=u+100+20*i
                board["copper"]["lines"].append(dict(layer=1,net=net,lineWidth=5,startX=u,startY=y,endX=v,endY=y))
                for ref,x in zip(refs,(u,v)):
                    r,num=ref.split(".")
                    p=dict(net=net,x=x,y=y,width=20,height=20,rotation=0,padNumber=num,shape=["RECT",20,20,0],layer=1)
                    chip=next((c for c in board["components"]if c["designator"]==r),None)
                    if chip is None:
                        chip=dict(designator=r,pads=[])
                        board["components"].append(chip)
                    chip["pads"].append(p)
            lanes[n]=parts
        s=dict(pcb="P",project="X",source="fixture",span="U1-U2",clock="CLK",tolerance_mm=1.0,via_span_mm=1.6,lanes=lanes)
        q=review(board,s)
        self.assertEqual(q["outside_budget"],["DATA"])
        self.assertAlmostEqual(q["lanes"]["DATA"]["delta_to_clock_mm"],1.016)
        s["pcb"]="other"
        with self.assertRaises(ValueError):
            review(board,s)


class TransitionTests(unittest.TestCase):
    def test_same_net_drill_gap(self):
        r=[["v","GND",12,.508,.3048,x,0] for x in (0,.60239)]
        self.assertAlmostEqual(via_holes(r,.3)["violations"][0]["gap_mm"],.29759)
        r[1][-2]=.6895
        self.assertFalse(via_holes(r,.3)["violations"])

    def test_own_antipad_does_not_mask_adjacent_void(self):
        strip=sh.box(0,0,3,1)
        plane=sh.box(1,0,2,1)
        a=voids(plane,strip,[sh.box(0,0,1,1)])
        self.assertEqual(a["total_void_mm2"],2)
        self.assertEqual(a["beyond_transitions_mm2"],1)
        self.assertEqual(a["bounds_mm"],(2,0,3,1))
        b=voids(strip,strip,[])
        self.assertIsNone(b["bounds_mm"])

    def test_negative_margin_rejected_early(self):
        with self.assertRaises(ValueError):
            analyze(None,None,None,["CLK"],{1:"GND",2:"VDD"},-.1)

class RoundGapTests(unittest.TestCase):
    def setUp(self):
        self.pad=dict(net="A",width=40,height=40,x=0,y=0,layer=2,shape=["ELLIPSE",40,40])
        self.via=dict(net="B",diameter=20,holeDiameter=12,x=18.5,y=32)
        self.islands=[sh.Point(0,0).buffer(.508,quad_segs=64),sh.Point(18.5*.0254,32*.0254).buffer(.254,quad_segs=64)]

    def test_box_underestimates_gap(self):
        from round_clearance import measure
        r=measure(self.pad,self.via,self.islands,.1524)
        self.assertLess(r["box_to_via_mm"],.1524)
        self.assertFalse(r["below_minimum"])
        self.assertTrue(measure(self.pad,self.via,self.islands,.22)["below_minimum"])

    def test_short_and_bad_shape(self):
        from round_clearance import measure
        with self.assertRaises(ValueError):
            measure(self.pad,self.via,[sh.box(-1,-1,2,2)],.15)
        with self.assertRaises(ValueError):
            measure(dict(self.pad,height=30),self.via,self.islands,.15)
