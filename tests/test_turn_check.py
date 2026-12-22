from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from turn_check import scan


def line(x,y,net="N",lay=1):
    return ["l",net,lay,.127,1,1,x,y]


class TestTurn(unittest.TestCase):
    def test_line_order(self):
        horizontal=["l","N",1,.13,0,1,1,1]
        r=scan([line(1,2),horizontal])
        self.assertEqual(r["review"][0]["turn_degrees"],90)
        self.assertEqual(r["review"][0]["rows"],[0,1])
    def test_chamfer(self):
        self.assertFalse(scan([line(0,1),line(2,2)])["review"])
    def test_diagonal_right(self):
        self.assertEqual(scan([line(0,0),line(2,0)])["review"][0]["turn_degrees"],90)
    def test_hairpin(self):
        self.assertEqual(scan([line(0,1),line(0,2)])["review"][0]["turn_degrees"],135)
    def test_branches(self):
        r=scan([line(0,0),line(2,0),line(1,2)])
        self.assertEqual(r["nodes"]["branch_nodes"],1)
        self.assertFalse(r["review"])
    def test_layer_and_net(self):
        self.assertFalse(scan([line(2,1),line(1,2,lay=2),line(1,2,"P")])["review"])
    def test_via(self):
        v=["v","N",12,.508,.3048,1,1.0000001]
        self.assertEqual(scan([line(2,1),line(1,2),v])["nodes"]["via_nodes"],1)
    def test_input(self):
        for x in [[],[line(1,1)],[line(float("inf"),0)],[line(1,0,lay=12)],[line(2,1,net="")],[line(True,0)]]:
            with self.assertRaises(ValueError):
                scan(x)
        with self.assertRaises(ValueError):
            scan([line(0,1)],["missing"])


class TestJunctionPad(unittest.TestCase):
    def where(self, **args):
        from turn_check import locate_pads
        pad=dict(net="N",layer=1,padNumber="8",primitiveId="p1",x=1/.0254,y=1/.0254,
                 width=20,height=10,rotation=90,specialPadPresent=False,shape=["RECT",10,20,0])
        pad.update(args)
        dump=dict(capture=dict(identityVerified=True),components=[dict(designator="U1",pads=[pad])])
        return locate_pads(dump,scan([line(0,1),line(1,2)]))["review"][0]
    def test_inside(self):
        self.assertEqual(self.where()["junction_inside_rect"],["U1.8#p1"])
    def test_no_cross_net(self):
        self.assertFalse(self.where(net="P")["junction_inside_rect"])
        self.assertFalse(self.where(layer=2)["junction_inside_rect"])
    def test_boundary(self):
        self.assertTrue(self.where(x=1/.0254+10)["unresolved_same_net_pads"])
        self.assertFalse(self.where(x=1/.0254+11)["junction_inside_rect"])
    def test_unsupported_stays_open(self):
        for kw in (dict(rotation=22),dict(shape=["RECT",10,20,10]),dict(layer=12),dict(specialPadPresent=True)):
            self.assertTrue(self.where(**kw)["unresolved_same_net_pads"])
