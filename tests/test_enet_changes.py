from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from enet_changes import verify, delta


def part(name, n, bom="yes"):
    return dict(props={"Designator": name, "Footprint": "same", "Supplier Part": "C1",
                       "Add into BOM": bom, "Convert to PCB": "yes"},
                pinInfoMap={"1": dict(number="1", name="IO", net=n)})


def source(n):
    return dict(version="2.0.0", projectId="X", components={"u": part("U1", n)},
                designRule=dict(netRule={n: dict(net=n, ruleMap={"TrackPhysics": ""})} if n else {}))


class ChangesTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b = source("GND"), source("ALT")
        self.b["components"]["r"] = part("R1", "ALT", "no")
        self.i = dict(pins={"U1": {"1": ["GND", "ALT"]}}, changes={},
                      added={"R1": dict(pins={"1": "ALT"},
                                        attrs={"Supplier Part": "C1", "Manufacturer Part": None,
                                               "Value": None, "FootprintName": None,
                                               "Add into BOM": "no", "Convert to PCB": "yes"})})

    def check(self, wrong_hash=False, corrupt=False):
        with tempfile.TemporaryDirectory() as d:
            a, b, p = [Path(d) / k for k in ("a", "b", "intent")]
            a.write_text(json.dumps(self.a))
            b.write_text(json.dumps(self.b) if not corrupt else '{"x":1,"x":1}')
            p.write_text(json.dumps(dict(project="X", baselineSha256="x" if wrong_hash else
                                         sha256(a.read_bytes()).hexdigest(), intent=self.i)))
            return verify(a, b, p)

    def test_match(self):
        self.assertEqual(self.check()["changedPins"], 1)

    def test_dnp_removed(self):
        self.b["components"]["r"]["props"]["Add into BOM"] = "yes"
        self.assertRaises(ValueError, self.check)

    def test_keep_land(self):
        self.b["components"]["r"]["props"]["Convert to PCB"] = "no"
        self.assertRaises(ValueError, self.check)

    def test_uid(self):
        self.b["components"]["other"] = self.b["components"].pop("u")
        self.assertRaises(ValueError, self.check)

    def test_bad_identity(self):
        self.b["projectId"] = "Y"
        self.assertRaises(ValueError, self.check)

    def test_unexpected_supply(self):
        self.b["components"]["r"]["pinInfoMap"]["1"]["net"] = ""
        self.assertRaises(ValueError, self.check)

    def test_number(self):
        self.b["components"]["u"]["pinInfoMap"]["1"]["number"] = "A2"
        self.assertRaises(ValueError, self.check)

    def test_duplicate(self):
        self.b["components"]["w"] = deepcopy(self.b["components"]["r"])
        self.assertRaises(ValueError, self.check)
        self.assertRaises(ValueError, self.check, False, True)

    def test_rules(self):
        self.b["designRule"]["netRule"]["ALT"]["ruleMap"]["TrackPhysics"] = "wide"
        self.assertRaises(ValueError, self.check)

    def test_common_rules(self):
        c = deepcopy(self.a)
        c["designRule"]["netRule"]["GND"]["ruleMap"]["TrackPhysics"] = "wide"
        self.assertRaises(ValueError, delta, self.a, c, "X")

    def test_footprint(self):
        self.b["components"]["u"]["props"]["Footprint"] = "other"
        self.assertRaises(ValueError, self.check)

    def test_empty_nc(self):
        self.assertEqual(delta(source(""), self.a, "X")["pins"], {"U1": {"1": ["", "GND"]}})

    def test_hash(self):
        self.assertRaises(ValueError, self.check, True)
