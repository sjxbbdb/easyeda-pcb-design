"""Synthetic fixtures and regression tests for the offline route playbook generator."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from route_plan import build_playbook, read_json


def synthetic_board():
    def component(ref, pad_id, x, y, layer, net="DEMO_SIG"):
        return dict(designator=ref, availability={"pads": "available"}, pads=[
            dict(primitiveId=pad_id, padNumber="1", x=x, y=y, layer=layer, net=net,
                 shape=["RECT", 20, 12, 0], specialPad=[], specialPadPresent=False, metallization=True,
                 availability={"shape": "available", "specialPad": "available", "hole": "available"}),
        ])

    return dict(
        capturedAt="2026-01-01T00:00:00Z", capture={"identityVerified": True, "documentType": "pcb"},
        availability={key: "available" for key in ("components", "layers", "rules", "copper")},
        components=[component("J1", "demo-pad-top", 200, 300, 1),
                    component("J2", "demo-pad-bottom", 500, 400, 2),
                    component("J3", "demo-pad-top-end", 400, 400, 1),
                    component("J4", "demo-pad-other", 600, 300, 1, net="DEMO_OTHER")],
        copperLayers=4, rules={"source": "live", "trackWidthMinMil": 5},
        copper=dict(
            availability={"routing": "available", "vias": "available"},
            lines=[dict(primitiveId="demo-track-existing", net="DEMO_SIG", layer=2, lineWidth=6,
                        startX=500, startY=400, endX=550, endY=400)],
            vias=[dict(primitiveId="demo-hole-end", net="DEMO_SIG", diameter=24, holeDiameter=12, x=500, y=400)],
        ),
    )


def synthetic_board_bytes(board=None):
    return (json.dumps(synthetic_board() if board is None else board, sort_keys=True, indent=2) + "\n").encode()


class RoutePlanTests(unittest.TestCase):
    def setUp(self):
        self.board = synthetic_board()
        self.raw = synthetic_board_bytes()
        self.request = read_json((SKILL / "assets" / "route-example.json").read_bytes())

    def build_with_modified_board(self):
        self.raw = synthetic_board_bytes(self.board)
        self.request["dumpSha256"] = hashlib.sha256(self.raw).hexdigest()
        return build_playbook(self.raw, self.request)

    def test_example_builds_typed_candidates(self):
        plan = build_playbook(self.raw, self.request)
        self.assertEqual(plan["version"], 1)
        self.assertIn(hashlib.sha256(self.raw).hexdigest(), plan["meta"]["name"])
        self.assertNotIn("documentUuid", plan["meta"])
        steps = plan["steps"]
        self.assertEqual([step["action"] for step in steps], ["pcb.line.create", "pcb.line.create", "pcb.via.create", "pcb.line.create"])
        self.assertEqual([step["payload"].get("layer") for step in steps], [1, 1, None, 2])
        self.assertEqual([step["payload"]["net"] for step in steps], ["DEMO_SIG"] * 4)
        self.assertAlmostEqual(steps[0]["payload"]["lineWidth"], 6)
        self.assertEqual((steps[0]["payload"]["startX"], steps[0]["payload"]["startY"]), (200, 300))
        self.assertEqual((steps[2]["payload"]["x"], steps[2]["payload"]["y"]), (400, 400))
        self.assertAlmostEqual(steps[2]["payload"]["diameter"], 24)
        self.assertAlmostEqual(steps[2]["payload"]["holeDiameter"], 12)
        self.assertEqual((steps[-1]["payload"]["endX"], steps[-1]["payload"]["endY"]), (500, 400))

    def test_single_layer_and_threshold_width(self):
        self.request.update(to={"pad": "J3.1"}, legs=self.request["legs"][:1], vias=[], widthMm=0.127)
        plan = build_playbook(self.raw, self.request)
        self.assertEqual(len(plan["steps"]), 2)
        self.assertEqual(plan["steps"][1]["payload"]["lineWidth"], 5)

    def test_existing_via_can_be_start(self):
        self.request["to"], self.request["from"] = self.request["from"], self.request["to"]
        self.request["legs"].reverse()
        for leg in self.request["legs"]:
            leg["pointsMm"].reverse()
        plan = build_playbook(self.raw, self.request)
        self.assertEqual(plan["steps"][0]["payload"]["layer"], 2)
        self.assertEqual(plan["steps"][0]["payload"]["startX"], 500)

    def test_candidate_rejections(self):
        def first_leg(request, points):
            request["legs"][0]["pointsMm"] = points

        cases = [
            ("hash", lambda r: r.update(dumpSha256="0" * 64), "dumpSha256"),
            ("units", lambda r: r.update(units="mil"), "mm"),
            ("axis", lambda r: r.update(coordinateSystem="upper-left-y-down"), "y 向上"),
            ("origin", lambda r: r.update(originMil=[101, 200]), "端点未接"),
            ("net", lambda r: r.update(net="DEMO_OTHER"), "错网"),
            ("net template", lambda r: r.update(net="${NET}"), "模板"),
            ("width", lambda r: r.update(widthMm=0.126, minWidthMm=0.1), "板级最小值"),
            ("extra width", lambda r: r.update(minWidthMm=0.16), "附加最小值"),
            ("infinite width", lambda r: r.update(widthMm=float("inf")), "有限数值"),
            ("invalid coordinate", lambda r: r.update(originMil=[True, 200]), "有限数值"),
            ("non-finite coordinate", lambda r: first_leg(r, [[2.54, 2.54], [float("inf"), 2.54], [7.62, 5.08]]), "有限数值"),
            ("inner layer", lambda r: r["legs"][0].update(layer=15), "TOP 1"),
            ("wrong pad layer", lambda r: r["legs"][0].update(layer=2), "焊盘与走线层"),
            ("missing via", lambda r: r.update(vias=[]), "各声明一个"),
            ("open near via", lambda r: r["vias"][0].update(atMm=[7.62, 5.09]), "未接通"),
            ("large drill", lambda r: r["vias"][0].update(drillMm=0.63), "钻径须小于"),
            ("right angle", lambda r: first_leg(r, [[2.54, 2.54], [7.62, 2.54], [7.62, 5.08]]), "直角"),
            ("acute angle", lambda r: first_leg(r, [[2.54, 2.54], [10.16, 2.54], [7.62, 5.08]]), "锐角"),
            ("wrong bearing", lambda r: first_leg(r, [[2.54, 2.54], [7.62, 5.08]]), "45°"),
            ("duplicate point", lambda r: first_leg(r, [[2.54, 2.54], [2.54, 2.54], [5.08, 2.54], [7.62, 5.08]]), "零长度"),
            ("missing endpoint", lambda r: r.update(to={"viaId": "missing"}), "未找到"),
        ]
        for case, change, message in cases:
            with self.subTest(case=case):
                request = deepcopy(self.request)
                change(request)
                with self.assertRaisesRegex(ValueError, message):
                    build_playbook(self.raw, request)

    def test_board_rejections(self):
        cases = [
            ("availability", lambda b: b["copper"]["availability"].update(vias="unknown"), "读取不完整"),
            ("layers", lambda b: b.update(copperLayers=1), "至少两层"),
            ("rules", lambda b: b["rules"].update(source="fallback"), "实读板级规则"),
            ("duplicate pad", lambda b: b["components"].append(deepcopy(b["components"][0])), "不唯一"),
            ("hole in pad", lambda b: b["components"][0]["pads"][0].update(hole=["ROUND", 4]), "普通表贴"),
            ("via net", lambda b: b["copper"]["vias"][0].update(net="DEMO_OTHER"), "过孔错网"),
            ("via layer unproven", lambda b: b["copper"]["lines"][0].update(layer=1), "缺少位于孔中心"),
            ("via center unproven", lambda b: b["copper"]["lines"][0].update(startX=502), "缺少位于孔中心"),
            ("foreign via at transition", self.add_conflicting_via, "已有孔中心重合"),
        ]
        for case, change, message in cases:
            with self.subTest(case=case):
                self.board = synthetic_board()
                change(self.board)
                with self.assertRaisesRegex(ValueError, message):
                    self.build_with_modified_board()

    @staticmethod
    def add_conflicting_via(board):
        board["copper"]["vias"].append(dict(primitiveId="demo-hole-conflict", x=400, y=400, net="DEMO_OTHER"))

    def test_same_layer_via_rejected(self):
        self.board["copper"]["lines"][0]["layer"] = 1
        self.request["legs"][1]["layer"] = 1
        with self.assertRaisesRegex(ValueError, "同层连续线段"):
            self.build_with_modified_board()

    def test_duplicate_and_nonstandard_json_keys(self):
        for raw, message in [(b'{"x":1,"x":2}', "重复字段"), (b'{"x":Infinity}', "非有限值")]:
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ValueError, message):
                    read_json(raw)

    def test_cli_creates_only_new_output_and_rejects_wrong_hash(self):
        with tempfile.TemporaryDirectory() as workspace:
            directory = Path(workspace)
            board = directory / "board.json"
            output = directory / "plan.json"
            board.write_bytes(self.raw)
            command = [sys.executable, "-B", str(SKILL / "scripts" / "route_plan.py"),
                       "--board", str(board), "--from", str(SKILL / "assets" / "route-example.json"), "--out", str(output)]
            success = subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(success.stderr, b"")
            original = output.read_bytes()
            blocked = subprocess.run(command, check=False, capture_output=True)
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(output.read_bytes(), original)
            output.unlink()
            board.write_bytes(self.raw + b" ")
            blocked = subprocess.run(command, check=False, capture_output=True)
            self.assertEqual(blocked.returncode, 1)
            self.assertIn("dumpSha256", blocked.stderr.decode())
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
