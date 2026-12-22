import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import project_flow
from check_paths import check
from input_review import pins, power, source


class Inputs(unittest.TestCase):
    def setUp(self):
        a = TemporaryDirectory()
        self.addCleanup(a.cleanup)
        self.tmp = Path(a.name)
        self.r = self.tmp / "root"
        project_flow.init(self.r)
        for name, line in (
            ("blocks", "B1\tR1\tUSB\tS1\tU1"),
            ("needs", "R1\tmust\tconfirmed\tbrief\tUSB\tstart\tpass"),
            ("checks", "T1\tR1\tprototype\tprobe\tplug\tvalid\tplanned\t\t\t"),
        ):
            with open(self.r / (name + ".tsv"), "a") as t:
                t.write(line + "\n")
        (self.r / "verification.tsv").write_text(
            "block\trefs\tdue\tchecks\trationale\nB1\tU1\tprototype\tT1\tprobe\n"
        )
        self.header = "ref\tpin\tstate\tnet\tsource\n"

    def report(self, stage="architecture"):
        return project_flow.check(self.r, stage, "A", hardware=True)

    def test_empty(self):
        self.assertFalse(project_flow.check(self.r, "architecture", "A")["gaps"])
        self.assertTrue(self.report()["gaps"])

    def test_draft(self):
        p = self.header + "U1\t1\tnet\tA\tS1\n"
        (self.r / "pins.tsv").write_text(p)
        (self.r / "pins-work.tsv").write_text(
            p + "J1\t1\tlogical\tB\tpack\nU1\t2\tunknown\t\tpending\n"
        )
        self.assertFalse(self.report()["gaps"])
        self.assertEqual(len(self.report("schematic")["gaps"]), 2)

    def test_nc_with_name(self):
        (self.r / "pins.tsv").write_text(self.header + "U1\t1\tnc\tGND\tS1\n")
        with self.assertRaises(ValueError):
            self.report()

    def test_conflict(self):
        (self.r / "pins.tsv").write_text(self.header + "U1\t1\tnet\tA\tS1\n")
        (self.r / "pins-work.tsv").write_text(self.header + "U1\t1\tnet\tB\tS1\n")
        self.assertTrue(self.report()["gaps"])

    def test_missing_future(self):
        (self.r / "pins.tsv").write_text(self.header + "U1\t1\tnet\tA\tS1\n")
        p = self.r / "checks.tsv"
        p.write_text(p.read_text().replace("prototype", "schematic"))
        self.assertTrue(any("prototype" in g[1] for g in self.report()["gaps"]))

    def test_source(self):
        p = self.tmp / "foo.zip"
        p.write_bytes(b"<!doctype html>success")
        with self.assertRaises(ValueError):
            source(p)
        with ZipFile(p, "w") as z:
            z.writestr("board-1.6", b"B")
            z.writestr("sch-1.7", b"S")
        self.assertEqual(source(p)["members"], ["board-1.6", "sch-1.7"])
        p.write_bytes(p.read_bytes()[:30])
        with self.assertRaises(BadZipFile):
            source(p)

    def test_power(self):
        a = json.loads((ROOT / "assets/rail-example.json").read_text())
        a["cases"][0]["limit_A"] = None
        self.assertEqual(next(iter(power(a).values()))["status"], "unknown")
        a["cases"][0]["limit_A"] = 0.1
        self.assertEqual(next(iter(power(a).values()))["status"], "over")
        a["rails"].append(a["rails"][0])
        with self.assertRaises(ValueError):
            power(a)

    def test_bad_eff(self):
        a = json.loads((ROOT / "assets/rail-example.json").read_text())
        for eta in (0, -1, 1.001, True, float("nan")):
            a["rails"][0]["eta"] = eta
            with self.assertRaises(ValueError):
                power(a)


class Pages(unittest.TestCase):
    def setUp(self):
        p = ROOT / "assets/path-example"
        self.want = pins(p / "pins.tsv")
        self.spec = json.loads((p / "paths.json").read_text())
        self.pages = {q.name: json.loads(q.read_text()) for q in p.glob("page*.json")}

    def run_report(self):
        return check(self.want, self.pages, self.spec)

    def test_cross(self):
        r = self.run_report()
        self.assertEqual(r["pins"], 4)
        self.assertEqual(r["errors"], [])

    def test_bypass_even_with_wrong_intent(self):
        self.pages["page2.json"]["components"][0]["pins"][0]["net"] = "INPUT"
        self.want["U2", "1"] = ("net", "INPUT", "wrong")
        self.assertTrue(any("split" in v[1] for v in self.run_report()["errors"]))

    def test_value(self):
        self.pages["page1.json"]["components"][1]["supplierId"] = "changed"
        self.assertTrue(self.run_report()["errors"])

    def test_ambiguous(self):
        self.pages["page2.json"]["components"][0]["pins"][0]["netAmbiguous"] = True
        self.assertTrue(self.run_report()["errors"])

    def test_duplicated(self):
        self.pages["page3.json"] = self.pages["page2.json"]
        with self.assertRaises(ValueError):
            self.run_report()

    def test_pad_alias(self):
        from unittest.mock import patch

        from check_paths import footprints

        obj = self.pages["page2.json"]
        obj["components"][0]["footprint"] = {"uuid": "FP"}
        doc = (
            {"docType": "FOOTPRINT", "uuid": "FP"},
            {"PAD": [("a", {"num": "1"}), ("b", {"num": "1"})]},
        )
        with patch("board_data.documents", return_value=[doc]):
            self.assertTrue(footprints(None, {"p": obj}, {})["issues"])
            r = footprints(None, {"p": obj}, {"U2": {"1": 2}})
            self.assertFalse(r["issues"])
            self.assertEqual(r["physicalPads"], 2)
            doc[1]["PAD"].append(("c", {"num": "2"}))
            self.assertTrue(footprints(None, {"p": obj}, {"U2": {"1": 2}})["issues"])
