from pathlib import Path
import sys
import unittest
import shapely as sh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from transition_copper import bridges,select_plane


class SupplyBridgeTests(unittest.TestCase):
    def setUp(self):
        self.plane=sh.box(0,0,3,3)
        self.pad=sh.Point(5,1).buffer(.254,quad_segs=64)
        self.faces=[self.plane,self.pad]
        self.pp=[(sh.Point(1,1),.508),(sh.Point(5,1),.508)]
        self.links={(5,1)}
        self.refs={1:"GND",2:"SYS"}
        self.data=dict(copper=dict(availability=dict(routing="available",vias="available"),
                       vias=[dict(primitiveId="via",x=100,y=80,diameter=20,holeDiameter=12,net="SYS")],
                       lines=[dict(net="SYS",layer=l,startX=100,startY=80,endX=200,endY=80,lineWidth=6)for l in (1,2)]))

    def test_bridge_explicit(self):
        with self.assertRaises(ValueError):
            select_plane(self.faces,self.pp,set())
        self.assertEqual(select_plane(self.faces,self.pp,self.links),self.plane)

    def test_no_exempting_poured_island(self):
        with self.assertRaises(ValueError):
            select_plane([self.plane,sh.box(4,0,6,3)],self.pp,self.links)

    def test_no_implicit_plane(self):
        with self.assertRaises(ValueError):
            select_plane([self.pad],self.pp[1:],self.links)

    def test_explicit_id(self):
        self.assertEqual(len(bridges(self.data,["via"],self.refs)),1)
        for ids in (["not-this-board"],["via","via"]):
            with self.assertRaises(ValueError):
                bridges(self.data,ids,self.refs)

    def test_one_side(self):
        self.data["copper"]["lines"].pop()
        with self.assertRaises(ValueError):
            bridges(self.data,["via"],self.refs)

    def test_ground(self):
        self.data["copper"]["vias"][0]["net"]="GND"
        with self.assertRaises(ValueError):
            bridges(self.data,["via"],self.refs)
