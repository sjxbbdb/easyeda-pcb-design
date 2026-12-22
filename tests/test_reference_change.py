import json
from pathlib import Path
import sys
import tempfile
import unittest
import shapely as sh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reference_change import compare, read


class ReferenceChange(unittest.TestCase):
    def setUp(self):
        self.seed=(1.,1.)
        self.a=dict(identity=("a","b"),runs=[["l","clk",2,.16,5.,1.,7.,1.]],
                    plane=sh.box(0,0,8,2),points={self.seed,(6.,1.)})
    def check(self,**overrides):
        return compare(self.a,dict(self.a,**overrides),self.seed,.25)
    def test_same(self):
        self.assertFalse(self.check()["new_loss"])
    def test_narrow_but_not_open(self):
        plane=sh.union_all([sh.box(0,0,3,2),sh.box(3,.9,4,1.1),sh.box(4,0,8,2)])
        r=self.check(plane=plane)
        self.assertTrue(r["new_loss"])
        self.assertEqual(r["contacts"]["core"]["lost"],[(6.,1.)])
        self.assertEqual(r["contacts"]["plane"]["lost"],[])
        self.assertGreater(r["nets"]["clk"]["lost_core_retained_mm2"],.3)
        self.assertEqual(r["nets"]["clk"]["lost_plane_mm2"],0)
    def test_open_separate_from_neck(self):
        r=self.check(plane=sh.box(0,0,4,2))
        self.assertGreater(r["nets"]["clk"]["lost_plane_mm2"],.3)
        self.assertEqual(r["nets"]["clk"]["lost_core_retained_mm2"],0)
    def test_equal_void_area_different_location(self):
        v=sh.box(5.2,.8,5.4,1.2)
        self.a["plane"]=self.a["plane"].difference(v)
        r=self.check(plane=sh.box(0,0,8,2).difference(sh.affinity.translate(v,1,0)))
        self.assertTrue(r["new_loss"])
    def test_added_via(self):
        self.assertTrue(self.check(points=self.a["points"]|{(9.,1.)})["new_loss"])
    def test_changed_route(self):
        with self.assertRaises(ValueError):
            self.check(runs=[["l","clk",2,.16,5.,1.,7.,1.2]])
    def test_identity(self):
        with self.assertRaises(ValueError):
            self.check(identity=("x","b"))
    def test_bad_seed(self):
        with self.assertRaises(ValueError):
            self.check(plane=sh.box(.96,0,8,2))
    def test_wrong_hash(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/"dump").write_text("{}")
            (p/"report").write_text(json.dumps(dict(sha256={"dump":"stale"})))
            with self.assertRaisesRegex(ValueError,"different dump"):
                read([p/"dump",p/"cam",p/"report"],16,"SYS",self.seed,["clk"])
