from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from teardrop_repair import reconcile


def row(key,wire="a",**kw):
    t = dict(netName="N",layerId=1,refs=[wire,"via"],locked=False,
             path=[1,2,"L",3,4,"ARC",10,5,6])
    t.update(kw)
    return key,t


class Rebuild(unittest.TestCase):
    def setUp(self):
        self.old = [row("x","missing"),row("e"),row("q","b")]
        self.bad = [dict(id="x",net="N",layer=1,bad_refs=["missing"])]
        self.fresh = [row("f"),row("z","b",path=[1,2,"L",3.0001,4,"ARC",11,5,6])]

    def test_arc_units(self):
        report = reconcile(self.old,self.fresh,self.bad)
        self.assertEqual(report["exact"],1)
        self.assertEqual([d["unit"] for d in report["changed_paths"][0]["differences"]],["mil","degree"])
        self.assertTrue(report["review_required"])

    def test_old_stale(self):
        for b in ([],self.bad*2,[dict(self.bad[0],bad_refs=["other"])],
                  [dict(self.bad[0],layer=2)]):
            with self.assertRaises(ValueError):
                reconcile(self.old,self.fresh,b)

    def test_preserve(self):
        for after in (self.old,[row("f")],self.fresh+[row("another","c")],
                      [row("f"),row("q","b",layerId=2)],[row("f"),row("q","b",locked=True)]):
            with self.assertRaises(ValueError):
                reconcile(self.old,after,self.bad)

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            reconcile(self.old,self.fresh+[row("dup")],self.bad)

    def test_no_new_path_tokens(self):
        with self.assertRaises(ValueError):
            reconcile(self.old,[row("f"),row("z","b",path=[1,2,"L",3,4,"L",5,6])],self.bad)
