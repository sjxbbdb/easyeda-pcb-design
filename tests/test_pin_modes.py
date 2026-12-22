import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from pin_modes import screening


class ModeChecks(unittest.TestCase):
    def run_case(self, role="push_pull",net="GND",original="A",pin="1",after=None,duplicate=False):
        data={"props":{"Designator":"U1","Manufacturer Part":"A"},
              "pinInfoMap":{"1":{"name":"SET","net":net}}}
        spec=dict(ref="U1",original=original,candidate="B",source="fixture",mode="test",
                  rails={"GND":"low","VDD":"high"},
                  pins={pin:dict(function="STRAP/INT",phases=dict(start="input",running=role))})
        lands=[dict(part="U1",pad="1",net=net if after is None else after,id="X")]
        if duplicate:lands.append(lands[0]|dict(id="Y"))
        return screening(dict(components={"u":data}),spec,lands)

    def test_dual_function_on_rail(self):
        r=self.run_case()
        self.assertEqual(r["flagged_pins"],["1"])
        self.assertTrue(r["rows"][0]["flags"][0].startswith("running "))

    def test_signal_and_passive(self):
        self.assertFalse(self.run_case(net="STRAP")["flagged_pins"])
        self.assertFalse(self.run_case("input")["flagged_pins"])

    def test_drain_on_high_rail(self):
        self.assertTrue(self.run_case("open_drain",net="VDD")["flagged_pins"])

    def test_missing_mapping_or_inconsistent_part(self):
        for opts in (dict(original="C"),dict(pin="2"),dict(after="VDD"),dict(role="inpt")):
            with self.assertRaises(ValueError):self.run_case(**opts)

    def test_repeated_lands_kept(self):
        out=self.run_case(duplicate=True)
        self.assertEqual(out["rows"][0]["pad_ids"],["X","Y"])

    def test_supply_and_nc(self):
        self.assertTrue(self.run_case("supply")["flagged_pins"])
        self.assertFalse(self.run_case("ground")["flagged_pins"])
        self.assertTrue(self.run_case("nc")["flagged_pins"])
