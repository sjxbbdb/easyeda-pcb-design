from pathlib import Path
import sys
import unittest
from shapely import box, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from branch_cut import grouping, inspect_face, inventory


class BranchCutTest(unittest.TestCase):
    def setUp(self):
        self.lands = {key:box(x-.25,y-.25,x+.25,y+.25)
                      for key,x,y in (("IN",0,-2),("C",0,0),("D",0,2),("Q",2,0))}
        self.cu = union_all([*self.lands.values(),box(-.1,-2,.1,2),box(0,-.1,2,.1)])
        self.cuts = {"C":[["IN"],["Q"],["D"]]}
        self.man = dict(net="V",layer=1,pcb="p",project="g",cuts=self.cuts)
        self.board = dict(capture=dict(identityVerified=True,documentType="pcb",documentUuid="p",projectUuid="g"),
                          componentsAvailability="available",copperLayers=4,
                          components=[dict(designator=t,pads=[dict(primitiveId=t,net="V",layer=1,padNumber="1")])
                                      for t in self.lands],
                          copper=dict(availability=dict(routing="available",vias="available"),
                                      lines=[dict(net="V",layer=1)],arcs=[],fills=[],pours=[],poured=[],vias=[]))
        self.meta = dict(pcb="p",group_counts={"V":1},mixed=[],disjoint=[],unclaimed=[],
                         unresolved_references=[],archive_only=[])
    def test_three_arms(self):
        row,=inspect_face(self.cu,self.lands,self.cuts)
        self.assertTrue(row["matched_all"])
        self.assertEqual([s["extra_mm"]for s in row["samples"]],[0,.015,.04])
    def test_two_arms_still_joined(self):
        changed=self.cu.union(box(.05,.05,.5,.5))
        row,=inspect_face(changed,self.lands,self.cuts)
        self.assertFalse(row["matched_all"])
        self.assertEqual(row["samples"][0]["groups"],[["D","Q"],["IN"]])
    def test_borderline(self):
        row,=inspect_face(self.cu.union(box(.05,.05,.258,.258)),self.lands,self.cuts)
        self.assertEqual([s["matched"] for s in row["samples"]],[False,True,True])
        self.assertFalse(row["matched_all"])
    def test_malformed_groups(self):
        for case in ([["D"],["Q"]],[["D"],["IN","Q"],["Q"]],[[],["D","Q","IN"]],[["D","Q","IN"]]):
            with self.assertRaises(ValueError):
                grouping(case,{"D","Q","IN"})
    def test_cannot_cut_uncertain_land(self):
        with self.assertRaises(ValueError):
            inspect_face(self.cu.difference(box(-.05,1.98,.05,2.03)),self.lands,self.cuts)
        with self.assertRaises(ValueError):
            inspect_face(self.cu.difference(box(-.11,.5,.11,.7)),self.lands,self.cuts)
    def test_other_land_in_margin(self):
        lands=dict(self.lands,N=box(.26,-.05,.28,.05))
        with self.assertRaises(ValueError):
            inspect_face(self.cu,lands,{"C":[["IN"],["D"],["Q","N"]]})
    def test_reject_unrelated_inputs(self):
        self.assertEqual(len(inventory(self.board,self.meta,self.man)),4)
        for patch in (dict(pcb="q"),dict(project="z"),dict(layer=2),dict(net="N")):
            with self.assertRaises(ValueError):
                inventory(self.board,self.meta,dict(self.man,**patch))
        for patch in (dict(mixed=["x"]),dict(unresolved_references=["x"]),dict(archive_only=[dict(row=["l","V"])])):
            with self.assertRaises(ValueError):
                inventory(self.board,dict(self.meta,**patch),self.man)
    def test_refuse_other_layers_and_pours(self):
        for category in ("vias","pours","arcs","fills","poured","lines"):
            copper=dict(self.board["copper"],**{category:[dict(net="V",layer=2)]})
            with self.assertRaises(ValueError):
                inventory(dict(self.board,copper=copper),self.meta,self.man)
    def test_ambiguous_number(self):
        self.board["components"].append(dict(designator="C",pads=[dict(primitiveId="second",net="V",layer=1,padNumber="1")]))
        with self.assertRaises(ValueError):
            inventory(self.board,self.meta,self.man)
