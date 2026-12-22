"""Offline tests, optionally exercising the local CLI and historical board ledgers."""

from pathlib import Path
import hashlib
import json
import os
import re
import sys
import tempfile
import subprocess
import unittest
from contextlib import redirect_stderr
import io
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import project_flow as flow
import sch_audit as audit
from sch_example import authored, example


class WorkflowGuide(unittest.TestCase):
    def test_documented_stage_order_matches_cli(self):
        entry = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        guide = (ROOT / "references/trace.md").read_text(encoding="utf-8")
        headings = re.findall(r"^##\s+(\d{2})[^\n]*?`(\w+)`\s*$", entry, re.M)
        rows = re.findall(r"^\| (\d{2}) `(\w+)` \|", guide, re.M)
        expected = [(f"{i:02d}", stage) for i, stage in enumerate(flow.STAGES, 1)]
        self.assertEqual(headings, expected)
        self.assertEqual(rows, expected)


class Trace(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "records"
        flow.init(self.path)
        self.write(
            "needs", "R1\tmust\tconfirmed\tbrief\tUSB\tdownload\tboots correctly"
        )

    def write(self, k, v):
        with (self.path / (k + ".tsv")).open("a") as f:
            f.write(v + "\n")

    def report(self, stage="schematic", rev="A"):
        return flow.check(self.path, stage, rev)

    def block(self):
        self.write("blocks", "B1\tR1\tUSB chip\tGuide Fig 1\tP1 U1")

    def evidence(self):
        self.block()
        p = self.path / "evidence" / "test.txt"
        p.write_text("test result")
        self.write(
            "checks",
            "T1\tR1\tschematic\treview\tall pins\tno mismatch\tpass\tA\tevidence/test.txt\t"
            + hashlib.sha256(p.read_bytes()).hexdigest(),
        )
        return p

    def test_scaffold_no_overwrite(self):
        before = (self.path / "needs.tsv").read_bytes()
        with self.assertRaises(FileExistsError):
            flow.init(self.path)
        self.assertEqual((self.path / "needs.tsv").read_bytes(), before)
        self.assertEqual(len(list(self.path.iterdir())), 9)

    def test_hardware_init_and_stage_boundaries(self):
        project = self.path.parent / "new"
        subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/project_flow.py"),
             "init", str(project), "--hardware"],
            check=True,
        )
        self.assertFalse((project / "pins-work.tsv").exists())
        self.assertEqual(
            (project / "verification.tsv").read_bytes(),
            (ROOT / "assets/verification.tsv").read_bytes(),
        )
        self.path = project
        self.write("needs", "R1\tmust\tconfirmed\tbrief\tUSB\tdownload\tverified boot")
        self.block()
        self.write("pins", "U1\t1\tnet\tVBUS\tdemo diagram")
        self.write("checks", "T1\tR1\tprototype\tprobe\tplug\tverified boot\tplanned\t\t\t")

        def run(stage):
            return flow.check(project, stage, "A", hardware=True)

        self.assertTrue(run("architecture")["gaps"])
        self.write("verification", "B1\tU1\tprototype\tT1\tboot test")
        for stage in ("architecture", "schematic", "pcb"):
            result = run(stage)
            self.assertFalse(result["gaps"])
            self.assertIn(["T1", "planned"], result["open"])
        for stage in ("prototype", "release"):
            self.assertIn(["T1", "planned"], run(stage)["gaps"])

    def test_unassigned_reference_remains_an_architecture_gap(self):
        self.block()
        self.write("pins", "U1\t1\tnet\tVBUS\tdemo diagram")
        self.write("checks", "T1\tR1\tprototype\tprobe\tplug\tboot\tplanned\t\t\t")
        template = ROOT / "assets/verification.tsv"
        mapping = self.path / "verification.tsv"
        for refs, reason in (
            ("", "no component references"),
            ("U2", "missing connected pins for U2"),
        ):
            with self.subTest(refs=refs):
                mapping.write_bytes(template.read_bytes())
                self.write("verification", f"B1\t{refs}\tprototype\tT1\tboot test")
                result = flow.check(self.path, "architecture", "A", hardware=True)
                self.assertIn(["B1", reason], result["gaps"])
                self.assertIn(["T1", "planned"], result["open"])

    def test_hardware_init_cannot_overwrite_light_project(self):
        files = {p.name: p.read_bytes() for p in self.path.iterdir() if p.is_file()}
        with self.assertRaises(FileExistsError):
            flow.init(self.path, hardware=True)
        after = {p.name: p.read_bytes() for p in self.path.iterdir() if p.is_file()}
        self.assertEqual(files, after)

    def test_plan_checked_even_when_both_pin_tables_omit_a_part(self):
        self.write("pins", "U1\t1\tnet\tVIN\tguide\nU1\t2\tnc\t\tguide")
        intent = self.path / "pins.tsv"
        readback = self.path / "readback.tsv"
        readback.write_text("ref\tpin\tstate\tnet\nU1\t1\tnet\tVIN\nU1\t2\tnc\t\n")
        command = [sys.executable, "-B", str(ROOT / "scripts/sch_audit.py"),
                   str(intent), str(readback), "--mode", "readback"]
        for count, nc, code in ((2, 1, 0), (4, 1, 1), (2, 0, 1), (1, 2, 2)):
            with self.subTest(count=count, nc=nc):
                proc = subprocess.run(command + ["--planned-pins", str(count),
                                                 "--planned-nc", str(nc)],
                                      capture_output=True, text=True)
                self.assertEqual(proc.returncode, code)
                if code != 2:
                    result = json.loads(proc.stdout)
                    self.assertEqual(result["differences"], [])
                    self.assertEqual(bool(result["plan_differences"]), bool(code))

    def test_due_and_coverage(self):
        self.assertFalse(self.report("brief")["gaps"])
        self.assertEqual(len(self.report("architecture")["gaps"]), 2)
        self.block()
        self.write("checks", "T1\tR1\tprototype\ttest\tUSB\tboots\tplanned\t\t\t")
        self.assertFalse(self.report()["gaps"])
        self.assertTrue(self.report("prototype")["gaps"])

    def test_false_pass_without_record(self):
        self.block()
        self.write("checks", "T1\tR1\tpcb\ttest\tUSB\tboots\tpass\tA\t\t")
        self.assertTrue(self.report("release")["gaps"])

    def test_stale_and_tampered_evidence(self):
        p = self.evidence()
        self.assertFalse(self.report()["gaps"])
        self.assertTrue(self.report(rev="B")["gaps"])
        p.write_text("other board")
        self.assertTrue(self.report()["gaps"])
        p.unlink()
        self.assertTrue(self.report()["gaps"])

    def test_outside_project(self):
        p = self.evidence()
        target = self.path.parent / "old"
        p.rename(target)
        p.symlink_to(target)
        self.assertTrue(self.report()["gaps"])

    def test_requirement_not_settled(self):
        self.evidence()
        self.write("needs", "R2\tmust\tassumed\tproposal\tpower\tcurrent\tTBD")
        self.assertTrue(self.report("brief")["gaps"])

    def test_unknown_and_duplicate_references(self):
        self.write("blocks", "B1\tR2\tUSB chip\tGuide\tP1")
        self.assertTrue(self.report("brief")["gaps"])
        self.write("blocks", "B1\tR1\tUSB chip\tGuide\tP1")
        with self.assertRaises(ValueError):
            self.report()


class Schematic(unittest.TestCase):
    def setUp(self):
        self.base = json.loads((ROOT / "assets/ldo-layout.json").read_text())
        self.ir = self.base["connectivity"]
        self.ledger = ROOT / "assets/ldo-pins.tsv"

    def test_translation_and_net_invariants(self):
        manual = authored(self.base)
        orig = {m["designator"]: m for m in self.base["measurements"]}
        for p in manual["modules"][0]["placements"]:
            m = orig[p["designator"]]
            for old, new in zip(m["pins"], p["pins"]):
                for k in ("x", "y"):
                    self.assertEqual(old[k] - m[k], new[k] - p[k])
        result = audit.compare(
            audit.tsv(self.ledger, "intent"), audit.inspect_ir(manual)
        )
        self.assertEqual((result["expected"], result["differences"]), (10, []))

    def test_changes_without_net_difference(self):
        candidate = authored(self.base)
        row = next(
            v for v in candidate["modules"][0]["placements"] if v["designator"] == "C2"
        )
        row["value"] = "100pF"
        self.assertEqual(audit.inspect_ir(self.base), audit.inspect_ir(candidate))
        changed = audit.attribute_diff(self.base, candidate)
        self.assertEqual(changed["attribute_changes"][0]["ref"], "C2")
        self.assertIn("footprint", changed["unverified_fields"]["C2"])
        self.assertEqual(len(changed["attribute_changes"]), 1)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "value.json"
            p.write_text(json.dumps(candidate))
            report = audit.run(self.ledger, p, "ir", ROOT / "assets/ldo-layout.json")
            self.assertTrue(report["attribute_changes"])
            self.assertFalse(report["pin_changes"])

    def test_package_and_identity_changes(self):
        d = authored(self.base)
        first = d["connectivity"]["components"][0]
        first["footprint"] = "another"
        first["device"]["deviceUuid"] = "changed"
        changes = audit.attribute_diff(self.base, d)["attribute_changes"]
        self.assertEqual({c["field"] for c in changes}, {"footprint", "device"})

    def test_swapped_equal_size_nets(self):
        a, b = self.ir["connections"][:2]
        a["netId"], b["netId"] = b["netId"], a["netId"]
        diff = audit.compare(
            audit.tsv(self.ledger, "intent"), audit.inspect_ir(self.ir)
        )
        self.assertEqual({r["pin"] for r in diff["differences"]}, {"1", "2"})

    def test_disconnected_pin_states(self):
        self.ir["connections"].pop(0)
        pin = self.ir["components"][0]["pins"][0]
        for delta, state in (
            ({}, "unknown"),
            ({"connectionState": "unconnected"}, "open"),
            ({"noConnected": True}, "nc"),
        ):
            pin.pop("connectionState", None)
            pin.update(delta)
            self.assertEqual(audit.inspect_ir(self.ir)[("C1", "1")][0], state)

    def test_nc_on_connected_pin(self):
        self.ir["components"][0]["pins"][0]["noConnected"] = True
        with self.assertRaises(ValueError):
            audit.inspect_ir(self.ir)

    def test_unknown_data_rejected(self):
        for bad in ("partial", "staleRisk", "netAmbiguous", "incomplete", "issues"):
            with self.assertRaises(ValueError):
                audit.inspect_ir({bad: True, "result": self.ir})

    def test_name_collision(self):
        self.ir["nets"][1]["name"] = self.ir["nets"][0]["name"]
        with self.assertRaises(ValueError):
            audit.inspect_ir(self.ir)

    def test_ledger_nc_is_not_literal_net(self):
        with tempfile.TemporaryDirectory() as td:
            p, q = Path(td) / "goal", Path(td) / "observation"
            p.write_text("ref\tpin\tstate\tnet\tsource\nU1\t01\tnc\t\tDS p2\n")
            q.write_text("ref\tpin\tstate\tnet\nU1\t01\tnet\tNC\n")
            self.assertTrue(audit.run(p, q, "readback")["differences"])
            q.write_text("ref\tpin\tstate\tnet\nU1\t01\tnc\t\n")
            self.assertFalse(audit.run(p, q, "readback")["differences"])
            with (
                patch("sys.argv", ["sch_audit", str(p), str(p)]),
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(audit.main(), 2)

    def test_extra_and_missing_pins(self):
        a = audit.inspect_ir(self.ir)
        b = dict(a)
        b["C4", "2"] = b.pop(("C1", "2"))
        self.assertEqual(len(audit.compare(a, b)["differences"]), 2)

    def test_intent_pads(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            first=root/"intent.tsv"
            second=root/"physical.tsv"
            first.write_text("页码\t位号\t脚号\t脚名\t保存重载后的网络\t焊盘数量\t原理图与 PCB 实际焊盘对比\n"
                             +"1\tU1\t1\tVDD\tVCC\t1\tOK\n1\tU1\t2\tNC\t明确未接 NC\t2\tOK\n",encoding="utf-8")
            observed="位号\t脚号\t网络\t实物焊盘数\t与既有逐针表相符\nU1\t1\tVCC\t1\tOK\nU1\t2\t\t2\tOK\n"
            second.write_text(observed,encoding="utf-8")
            result=audit.run(first,second,"intent-pads")
            self.assertEqual((result["observed"],result["differences"]),(2,[]))
            self.assertEqual(len(result["unassigned_pad_rows_matching_expected_nc_only"]),1)
            second.write_text(observed.replace("VCC","GND"),encoding="utf-8")
            self.assertTrue(audit.run(first,second,"intent-pads")["differences"])

    @unittest.skipUnless(
        os.getenv("HW_OFFLINE_CLI") == "1", "requires compatible easyeda CLI, opt-in"
    )
    def test_missing_wire_prevents_composition(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = authored(self.base)
            m = source["modules"][0]
            cap = next(p for p in m["placements"] if p["designator"] == "C2")
            pin = next(p for p in cap["pins"] if p["number"] == "1")
            pos = (pin["x"], pin["y"])
            m["wires"] = [w for w in m["wires"] if pos not in w["points"]]
            self.assertEqual(audit.inspect_ir(source), audit.inspect_ir(self.base))
            inp = root / "missing.json"
            inp.write_text(json.dumps(source))
            trial = subprocess.run(
                [
                    "easyeda",
                    "sch",
                    "compose",
                    "--from",
                    str(inp),
                    "--out",
                    str(root / "cannot-compile.json"),
                ],
                capture_output=True,
                text=True,
                timeout=45,
            )
            self.assertNotEqual(trial.returncode, 0)
            self.assertIn("C2.1", trial.stderr + trial.stdout)

    @unittest.skipUnless(
        os.getenv("HW_OFFLINE_CLI") == "1", "requires compatible easyeda CLI, opt-in"
    )
    def test_demo(self):
        with tempfile.TemporaryDirectory() as td:
            results = example(Path(td) / "demo")
            for name in ("auto", "manual"):
                self.assertEqual(results[name]["pins"], 10)
                self.assertTrue((Path(td) / "demo" / (name + ".svg")).is_file())


if __name__ == "__main__":
    unittest.main()
