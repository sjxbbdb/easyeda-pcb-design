import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from demo import DEMO, walkthrough
from board_data import read
from review import fingerprints, analyze, audit_copper
from report_view import render


class PublicDemo(unittest.TestCase):
    def setUp(self):
        self.board = read(DEMO / "placement-A.json")
        self.profile = json.loads((DEMO / "profile.json").read_text(encoding="utf-8"))

    def test_demo_works_without_optional_modules(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "demo.html"
            args = [sys.executable, "-B", "-S", str(ROOT / "scripts/demo.py"), "--html", str(output)]
            first = subprocess.run(args, cwd=td, capture_output=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn(b"5.588", first.stdout)
            before = output.read_bytes()
            self.assertNotIn(b"__REVIEW_DATA__", before)
            self.assertEqual(subprocess.run(args, cwd=td, capture_output=True).returncode, 2)
            self.assertEqual(output.read_bytes(), before)

    def test_compare_and_escape(self):
        lines, page = walkthrough()
        self.assertEqual(len(lines), 4)
        self.assertIn("placement-B.json", page)
        result = analyze(self.board, self.profile)
        self.assertTrue(result["copper"]["pending"])
        result["file"] = "</script><img src=x>"
        self.assertNotIn("<img src=x>", render({"reports": [result]}, [self.board]))

    def test_no_default_target(self):
        with self.assertRaisesRegex(ValueError, "target board"):
            read(Path("unused.epro2"))

    def test_independent_profile(self):
        for k, v in fingerprints(self.board).items():
            self.assertEqual(v, self.profile[k])
        for key, value in [("pin_sha256", "different"), ("device_hash", {"json": "other"}),
                           ("outline_hash", {"json": "other"}), ("models", {"U1": "OTHER"}),
                           ("antenna_mm", [0,0,25,15])]:
            with self.subTest(k=key), self.assertRaises(ValueError):
                analyze(self.board, dict(self.profile, **{key: value}))

    def test_mounting_is_explicit(self):
        hole = dict(kind="VIA", netName="", locked=True, centerX=100, centerY=200, holeDiameter=50)
        self.assertTrue(audit_copper([hole], self.profile, set())["other_empty_vias_mm"])
        cfg = dict(self.profile, mounting=[[2.54, 5.08, 1.27]])
        self.assertEqual(audit_copper([hole], cfg, set())["mounting_mm"], [[2.54,5.08]])
        hole["locked"] = False
        self.assertTrue(audit_copper([hole], cfg, set())["issues"])
