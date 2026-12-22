"""Offline checks for the one-module composition to preview handoff."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compose_preview import convert


def example():
    return {
        "layout": {"schemaVersion": 1, "frames": [{"id": "supply"}],
                   "placements": [{"designator": "U1", "pins": [
                       {"number": "1", "net": "VIN"}, {"number": "2", "net": ""}]}],
                   "wires": [{"net": "VIN", "points": [[0, 0], [0, 20]]}], "flags": []},
        "connectivity": {
            "schemaVersion": "1.4", "modules": [{"id": "supply"}],
            "components": [{"ref": "U1", "id": "cmp1", "pins": [
                {"number": "1"}, {"number": "2", "noConnected": True}]}],
            "nets": [{"id": "n1", "name": "VIN"}],
            "connections": [{"componentId": "cmp1", "pinNumber": "1", "netId": "n1"}],
        },
    }


class Preview(unittest.TestCase):
    def test_keeps_original_geometry_and_identity(self):
        source = example()
        original = deepcopy(source)
        out = convert(source)["zones"][0]["layout"]
        self.assertEqual(source, original)
        for k in ("wires", "flags", "placements"):
            self.assertEqual(out[k], original["layout"][k])
        self.assertEqual(out["componentIds"], {"U1": "cmp1"})
        self.assertEqual(out["pinStates"], {"cmp1": {"2": "nc"}})

    def test_rejects_unresolved_nc_wrong_net_missing_pin_or_extra_frame(self):
        for issue in ("nc", "net", "missing", "extra"):
            with self.subTest(issue=issue):
                source = example()
                pins = source["layout"]["placements"][0]["pins"]
                if issue == "nc":
                    del source["connectivity"]["components"][0]["pins"][1]["noConnected"]
                if issue == "net":
                    pins[0]["net"] = "GND"
                if issue == "missing":
                    pins.pop()
                if issue == "extra":
                    source["layout"]["frames"].append({"id": "other"})
                with self.assertRaises(ValueError):
                    convert(source)
