import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bq25628_ilim import check


class CurrentSetting(unittest.TestCase):
    def setUp(self):
        def part(ref, value, nets):
            props = {"Designator":ref, "Manufacturer Part":value, "Value":value,
                     "Add into BOM":"yes", "Convert to PCB":"yes"}
            return dict(props=props, pinInfoMap={
                n:dict(number=n, name={"4":"ILIM","15":"GND","16":"SW"}.get(n,n),net=v)
                for n,v in nets.items()})
        def passive(ref, value, a, b):
            return part(ref,value,{"1":a,"2":b})
        self.t = dict(u=part("U1","BQ25628RYKR",{"4":"I","15":"GND","16":"SW"}),
                      r=passive("R1","8.66kΩ","I","GND"), l=passive("L1","1uH","SW","SYS"),
                      c=passive("C1","0.33µF","N","GND"), b=passive("R2","1200Ω","I","N"))
        self.args = [dict(components=self.t,projectId="p",version="2.0.0"),"p","U1","R1","L1"]
        self.branch = ["R2","C1"]

    def test_valid(self):
        result = check(*self.args,self.branch)
        self.assertTrue(result["branch_required"])
        self.assertAlmostEqual(result["nominal_mA"],288.6836)

    def test_no_branch(self):
        self.t.pop("b")
        self.t.pop("c")
        with self.assertRaisesRegex(ValueError,"TI requires"):
            check(*self.args)
        self.t["r"]["props"]["Value"] = "6.25kΩ"
        self.assertFalse(check(*self.args)["branch_required"])

    def test_upper(self):
        self.t["l"]["props"]["Value"] = "2.2μH"
        for v, exp in (("1.25kΩ",False),("1kΩ",True)):
            self.t["r"]["props"]["Value"] = v
            self.assertEqual(check(*self.args,self.branch)["branch_required"],exp)
        self.t["l"]["props"]["Value"] = "1uH"
        self.assertFalse(check(*self.args,self.branch)["branch_required"])

    def test_scope(self):
        for r,k,v in (("u","Manufacturer Part","BQ25629RYKR"),("c","Value","330pF"),
                      ("r","Value","8660"),("b","Add into BOM","no"),("l","Value","0.47uH")):
            self.setUp()
            self.t[r]["props"][k] = v
            with self.assertRaises(ValueError):
                check(*self.args,self.branch)

    def test_wiring(self):
        for r,n,v in (("c","1","I"),("u","16","N"),("r","2","SYS"),("b","1","N"),
                      ("l","2","N"),("l","1","GND"),("l","2","I")):
            self.setUp()
            self.t[r]["pinInfoMap"][n]["net"] = v
            with self.assertRaises(ValueError):
                check(*self.args,self.branch)
