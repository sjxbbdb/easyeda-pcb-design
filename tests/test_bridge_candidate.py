"""Synthetic coupons. Distances in millimetres. No application access."""
from pathlib import Path
import sys
import unittest
from shapely import Point, box
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import bridge_candidate as bc


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.job = dict(source="qualified nominal MLCC candidate",
                        capacitors={"C1":dict(mpn="xyz",value="100nF")})
        self.enet = dict(components={"u":dict(props={"Designator":"C1","Manufacturer Part":"xyz",
                                  "Value":"100nF","Add into BOM":"yes"})})
        self.comp = dict(designator="C1",uniqueId="u",layer=1,pads=[
            dict(net=n,primitiveId=n,padNumber=str(i),layer=1)
            for i,n in enumerate(("G","V"),1)])
        self.board = dict(components=[self.comp])
        self.row=dict(signal="S",via="s",xy_mm=[0,0],review=["ac_review"],layers={})
        self.metal={1:box(-2,-1.5,2,-.5).union(box(-2,.5,2,1.5))}
        self.rings={}
        self.pads={}
        for inner,n,y in (("L2","G",-1),("L3","V",1)):
            self.row["layers"][inner]=dict(reference=n,candidates=[dict(via=n+"v",state="local")])
            self.rings[n+"v"]=(n,Point(1,y).buffer(.12).exterior)
            self.pads[n]=(1,box(-1.2,y-.2,-.8,y+.2),[-1,y])

    def run_site(self,r=3):
        target=bc.manifest(self.job,self.enet,self.board,{"G","V"})
        return bc.test_site(self.row,target,self.pads,self.metal,self.rings,r,.06)

    def test_both_ends(self):
        row=self.run_site()
        self.assertEqual(row["witnesses"][0]["contacts"]["L3"]["vias"],["Vv"])
        self.assertEqual(row["upstream"],["ac_review"])

    def test_not_nearest(self):
        self.metal[1]=self.metal[1].difference(box(-.1,.3,.1,1.6))
        self.assertFalse(self.run_site()["witnesses"])

    def test_clipping_and_margin(self):
        self.assertFalse(self.run_site(1.45)["witnesses"])
        self.metal[1]=self.metal[1].difference(box(-.1,.5,.1,1.48))
        self.assertFalse(self.run_site()["witnesses"])

    def test_plane_gap(self):
        self.row["layers"]["L3"]["candidates"][0]["state"]="no_local_corridor"
        self.assertFalse(self.run_site()["witnesses"])

    def test_wrong_plane(self):
        self.rings["Gv"]=("V",self.rings["Gv"][1])
        with self.assertRaises(ValueError):
            self.run_site()

    def test_wrong_part(self):
        for key,val in (("mpn","other"),("value","10nF")):
            saved=self.job["capacitors"]["C1"][key]
            self.job["capacitors"]["C1"][key]=val
            with self.assertRaises(ValueError):
                self.run_site()
            self.job["capacitors"]["C1"][key]=saved

    def test_unfitted(self):
        self.enet["components"]["u"]["props"]["Add into BOM"]="no"
        with self.assertRaises(ValueError):
            self.run_site()

    def test_wrong_pad(self):
        for change in (dict(net="G"),dict(layer=2),dict(primitiveId="G"),dict(padNumber="1")):
            saved=self.comp["pads"][1].copy()
            self.comp["pads"][1].update(change)
            with self.assertRaises(ValueError):
                self.run_site()
            self.comp["pads"][1]=saved
