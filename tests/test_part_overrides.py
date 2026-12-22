import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from part_overrides import ledger, unique


class Attributes(unittest.TestCase):
    def setUp(self):
        self.row = dict(ref="C5", source="sheet 2", device={
            "Value":"4.7uF", "Manufacturer Part":"EXAMPLE-4U7", "Supplier Part":"X100"
        }, instance={"Value":"100uF","Supplier Part":""})

    def test_explicit_clear_is_not_a_default(self):
        item, = ledger([self.row])["requires_review"]
        self.assertEqual(item["merged_for_review"]["Supplier Part"],"")
        self.assertEqual(item["cleared"],["Supplier Part"])
        self.assertEqual(item["check_inherited_identifiers"],["Manufacturer Part"])

    def test_same(self):
        for local in ({},{"Value":"4.7uF"}):
            self.assertEqual(ledger([dict(self.row,instance=local)])["requires_review"],[])

    def test_changed_model(self):
        row=dict(self.row,instance={"Manufacturer Part":"OTHER"})
        self.assertEqual(ledger([row])["requires_review"][0]["check_inherited_identifiers"],["Supplier Part"])

    def test_text_zero_does_not_disappear(self):
        row=dict(self.row,instance={"Value":"0"})
        self.assertEqual(ledger([row])["requires_review"][0]["merged_for_review"]["Value"],"0")

    def test_invalid(self):
        for bad in ([], {}, [self.row,self.row], [dict(self.row,source="")],
                    [dict(self.row,instance={"Supplier Part":None})],
                    [dict(self.row,instance={"Value":0})], [dict(self.row,instance={"MPN":"?"})],
                    [dict(self.row,device={},instance={})]):
            with self.assertRaises(ValueError):
                ledger(bad)

    def test_duplicate_json_key(self):
        with self.assertRaises(ValueError):
            json.loads('{"ref":"U1","ref":"U2"}',object_pairs_hook=unique)
