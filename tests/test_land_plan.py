from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from land_plan import predict
from route_receipt import records


class TestPlanLand(unittest.TestCase):
    def setUp(self):
        def pad(pid,x):
            return dict(primitiveId=pid,layer=1,net="P",shape=["RECT",20,20,0],x=x,y=0,
                        width=20,height=20,rotation=0)
        self.dump=dict(componentsAvailability="available",copperLayers=4,
                       capture=dict(identityVerified=True,documentType="pcb",projectUuid="u",documentUuid="p"),
                       components=[dict(pads=[pad("tap",0),pad("chip",50)])],
                       copper=dict(availability=dict(routing="available",vias="available"),
                                   lines=[dict(layer=1,net="P",startX=-50,startY=0,endX=50,endY=0,lineWidth=6)],
                                   vias=[dict(net="P",x=-50,y=0,diameter=18,holeDiameter=10)]))
        self.plan=records(self.dump)
        self.edits=dict(moves={},add=[],remove=[])
        self.query=dict(layer=1,net="P",pcb="p",project="u",pad_id="tap",load_id="chip",via_mm=[-1.27,0])
    def run_case(self):
        return [r["bypass"] for r in predict(self.dump,self.plan,self.edits,self.query)["checks"]]
    def test_direct(self):
        self.assertEqual([False]*3,self.run_case())
    def test_bypass(self):
        self.edits["add"]=[["l","P",1,.16,-1.27,0,0,.62],["l","P",1,.16,0,.62,1.27,0]]
        self.assertEqual([True]*3,self.run_case())
        for r in self.edits["add"]:
            r[2]=2
        self.assertEqual([False]*3,self.run_case())
    def test_stale_source(self):
        self.plan[0][3]+=.04
        with self.assertRaises(ValueError):
            self.run_case()
    def test_missing_or_unconnected(self):
        self.edits["remove"]=[self.plan[0]]
        with self.assertRaises(ValueError):
            self.run_case()
        self.edits["remove"]=[self.plan[1]]
        with self.assertRaises(ValueError):
            self.run_case()
    def test_via_move(self):
        self.edits["remove"]=[self.plan[1]]
        self.edits["add"]=[["v","P",12,.48,.25,-1.16,0]]
        with self.assertRaises(ValueError):
            self.run_case()
        self.query["via_mm"]=[-1.16,0]
        self.assertFalse(any(self.run_case()))
    def test_mechanical_hole(self):
        self.dump["copper"]["vias"].append(dict(net="",locked=True,x=50,y=-100,diameter=100,holeDiameter=90))
        self.assertFalse(any(self.run_case()))
        self.dump["copper"]["vias"][-1]["locked"]=False
        with self.assertRaises(ValueError):
            self.run_case()
    def test_unsupported_or_cross_project(self):
        for key,other in (("project","wrong"),("pcb","wrong"),("layer",16),("via_mm",[True,0]),("load_id","tap")):
            with self.subTest(key=key),self.assertRaises(ValueError):
                predict(self.dump,self.plan,self.edits,dict(self.query,**{key:other}))
        self.edits["moves"]={"C1":[.1,2,0]}
        with self.assertRaises(ValueError):
            self.run_case()
