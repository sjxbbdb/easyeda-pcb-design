from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from cam_groups import group
from shapely import Point,box

class PowerBranches(unittest.TestCase):
    def setUp(self):
        self.layers={1:[box(0,0,2,1),box(3,0,5,1)],2:[box(0,0,2,1)]}
        self.pins=[("VDD","U.1#A",Point(.5,.5),1),("VDD","R.2#B",Point(1.5,.5),2),
                   ("VDD","C.1#D",Point(4,.5),1)]
        self.via=("VDD","@v/0",Point(1,.5),12)
        self.pair=("VDD","U.1","R.2")
    def branch(self,*pairs):
        return group(self.layers,self.pins,branches=pairs or [self.pair])
    def test_same_xy_different_layers(self):
        self.assertFalse(self.branch()["branches"][0]["same_group"])
    def test_via_does_not_clear_unrelated_pins(self):
        self.pins.append(self.via)
        result=self.branch(self.pair,("VDD","U.1","C.1"))
        self.assertEqual([x["same_group"] for x in result["branches"]],[True,False])
        self.assertEqual(len(result["disjoint"]["VDD"]),2)
        self.assertEqual(result["branches"][0]["first_group_pad_count"],2)
    def test_identical_logical_name_rejected(self):
        self.pins.append(("VDD","U.1#B",Point(.75,.5),1))
        with self.assertRaises(ValueError):self.branch()
    def test_single_group_tag(self):
        self.pins.pop()
        self.pins.append(self.via)
        result=self.branch()
        self.assertEqual(result["disjoint"],{})
        self.assertEqual(result["branches"][0]["last"],"R.2#B")
    def test_mixed_rejected(self):
        self.pins.append(("B","D.1#G",Point(.75,.5),1))
        with self.assertRaises(ValueError):self.branch()
    def test_branch_name_errors(self):
        self.pins.append(("B","D.1#G",Point(7,.5),1))
        self.layers[1].append(box(6,0,8,1))
        for pin in ["U.1","G.4","D.1",False,""]:
            with self.subTest(pin=pin),self.assertRaises(ValueError):self.branch(("VDD","U.1",pin))
    def test_duplicate_pair_different_order(self):
        with self.assertRaises(ValueError):self.branch(self.pair,("VDD","R.2","U.1"))
    def test_old_shape_unchanged(self):
        self.assertNotIn("branches",group(self.layers,self.pins))
