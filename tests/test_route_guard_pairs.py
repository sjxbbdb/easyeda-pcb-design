import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from route_guard import guard, AVAIL
from paired_paths import review, parallel
from shapely import LineString


class RouteChecks(unittest.TestCase):
    def setUp(self):
        lines, contacts = [], []
        for y,n in [(10,"P"),(20,"N")]:
            lines.append(dict(primitiveId=n,net=n,layer=1,lineWidth=4,startX=0,startY=y,endX=100,endY=y))
            for i,x in enumerate((0,30,100)):
                contacts.append(dict(primitiveId=n+str(i),padNumber=n if i<2 else n+"2",
                                     shape=["RECT",10,8,0],net=n,layer=1,rotation=0,x=x,y=y,width=10,height=8))
        self.board=dict(capture=dict(identityVerified=True,windowId="w",documentUuid="b",projectUuid="p",documentType="pcb"),
                        copper=dict(lines=lines,vias=[],arcs=[],arcsAvailable=True,regions=[],fills=[],pours=[],poured=[],
                                    availability={key:"available" for key in AVAIL}),copperLayers=4,
                        components=[dict(designator="J",pads=contacts)],componentsAvailability="available",rules={},outline={},silk={})
        self.board["availability"]={k:"available" for k in ("components","copper","layers","outline","routedLines","rules","silk")}
        self.spec=dict(project="p",pcb="b",span="fixture",source="synthetic",width_mm=.1016,pitch_mm=.254,
                       pitch_tolerance_mm=.005,skew_mm=.01,spread_mm=.03,interpair_gap_mm=.2,
                       pairs=[{n:["J."+n,"J."+n,"J."+n+"2"] for n in ("P","N")}])

    def test_diff(self):
        b=copy.deepcopy(self.board)
        b["copper"]["lines"].reverse()
        self.assertTrue(guard(self.board,b)["unchanged"])
        b["copper"]["lines"][0]["endX"]+=1
        result=guard(self.board,b)
        self.assertFalse(result["unchanged"])
        self.assertEqual(result["changes"]["lines"][0]["id"],"N")

    def test_drift(self):
        b=copy.deepcopy(self.board)
        b["copper"]["vias"]=[dict(primitiveId="v",x=10)]
        b["components"][0]["pads"][0]["net"]="X"
        b["rules"]["clearance"]=6
        self.assertEqual(set(guard(self.board,b)["changes"]),{"vias","components","rules"})

    def test_incomplete_or_duplicate(self):
        b=copy.deepcopy(self.board)
        b["availability"]["rules"]="missing"
        with self.assertRaises(ValueError):
            guard(self.board,b)
        self.board["copper"]["lines"]*=2
        with self.assertRaises(ValueError):
            guard(self.board,self.board)

    def test_guard_identity(self):
        for k,v in (("documentUuid","other"),("projectUuid","other"),("windowId","other"),("identityVerified",False)):
            b=copy.deepcopy(self.board)
            b["capture"][k]=v
            with self.assertRaises(ValueError):
                guard(self.board,b)
        self.board["copper"]["availability"]["vias"]="missing"
        with self.assertRaises(ValueError):
            guard(self.board,self.board)

    def test_two_contacts(self):
        q=review(self.board,self.spec)
        self.assertEqual([],q["violations"])
        first=q["pairs"][0]["lanes"][0]
        self.assertEqual(first["physical_pads"],3)
        self.assertAlmostEqual(first["length_mm"],2.54)
        self.assertAlmostEqual(first["parallel_fraction"],1)
        self.spec["pairs"][0]["P"].pop(0)
        with self.assertRaises(ValueError):
            review(self.board,self.spec)

    def test_unconnected_duplicate(self):
        self.board["components"][0]["pads"][1]["y"]+=6
        with self.assertRaises(ValueError):
            review(self.board,self.spec)

    def test_skew(self):
        self.board["copper"]["lines"][0]["endX"]=98
        self.assertEqual(len(review(self.board,self.spec)["violations"]),2)

    def test_branch_or_duplicate(self):
        lines=self.board["copper"]["lines"]
        for change in ({},{"startX":50,"endX":50,"endY":15},{"startX":110,"endX":115},{"layer":2}):
            lines.append(dict(lines[0],**change))
            with self.assertRaises(ValueError):
                review(self.board,self.spec)
            lines.pop()

    def test_via(self):
        self.board["copper"]["vias"]=[dict(net="P",x=5,y=10,diameter=20,holeDiameter=12)]
        with self.assertRaises(ValueError):
            review(self.board,self.spec)

    def test_normal_distance(self):
        a=LineString([(0,0),(4,4)])
        b=LineString([(-1,1),(1,3)])
        self.assertAlmostEqual(parallel([a],[b,b],2**.5,.01),2*2**.5)
        self.assertEqual(parallel([a],[b],2,.01),0)
