"""No editor or real PCB needed."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import teardrop_delta as td


def item(key, **kw):
    t = dict(netName="N", layerId=1, locked=False, refs=["a","b"],
             path=[2, 4, "L", 4, 6, "ARC", 25, 1, 3])
    t.update(kw)
    return key, t


class DeltaTests(unittest.TestCase):
    def test_id_churn(self):
        self.assertFalse(td.compare([item("x")], [item("z")])["review_required"])

    def test_same_count_false_friend(self):
        for change in (dict(layerId=2), dict(netName="N2"), dict(refs=["b","a"]),
                       dict(path=[1, 1, "L", 4, 6, "ARC", 25, 1, 3])):
            r=td.compare([item("x")], [item("x", **change)])
            self.assertTrue(r["review_required"])
            self.assertEqual(r["matched"], 0)
            self.assertEqual([len(r[k]) for k in ("removed","added")],[1,1])

    def test_repeated_refs_distinct_geometry(self):
        vals=[item("x"),item("y",path=[1, 3, "L", 1, 2, "L", 2, 3])]
        self.assertFalse(td.compare(vals, vals[::-1])["review_required"])

    def test_multiplicity(self):
        r=td.compare([item("x")],[item("y"),item("x")])
        self.assertEqual(r["added"][0]["id"],"y")
        self.assertTrue(r["exact_duplicates"])
        self.assertFalse(r["locked_change"])

    def test_lock(self):
        self.assertTrue(td.compare([item("x", locked=True)],[])["locked_change"])

    def test_malformed(self):
        for bad in ([item("x"),item("x")],[item("x",refs=["b","b"])],
                    [item("",netName="")],[item("x",path=[0,1,2,3,4,float("nan")])],
                    [item("x",locked=0)], [item("x", layerId=True)]):
            with self.assertRaises(ValueError):
                td.compare(bad,[])

    def test_capture_guards(self):
        with TemporaryDirectory() as tmp:
            paths=[Path(tmp)/str(i) for i in range(8)]
            for p in paths:
                p.write_text("{}")
            upstream=dict(archive_only=1)
            bundle=(["P","D"],[],upstream)
            with patch.object(td,"read_set",return_value=bundle):
                self.assertTrue(td.audit(paths)["review_required"])
            with patch.object(td,"read_set",side_effect=[bundle,(["Q","D"],[],{})]):
                with self.assertRaises(ValueError):
                    td.audit(paths)
            def change(*args):
                paths[-1].write_text("edited")
                return bundle
            with patch.object(td,"read_set",side_effect=change):
                with self.assertRaises(ValueError):
                    td.audit(paths)

    def test_receipt(self):
        board=dict(project="P",capture=dict(documentUuid="D",projectUuid="P",
                                           documentType="pcb",identityVerified=True))
        saved=dict(pcb="D",reference_L2={"X":{}},unresolved_references=["bad"])
        for receipt in ({}, saved):
            with patch.object(td,"read",side_effect=[saved,board]),patch.object(
                     td,"check",return_value=receipt):
                with self.assertRaises(ValueError):
                    td.read_set(*map(Path,["j","p","z","r"]))
