"""Synthetic metric four-layer coupons. No design or editor access."""
import contextlib
import io
import json
from pathlib import Path
from importlib.util import find_spec
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
if find_spec("shapely"):
    from return_corridor import audit, main, validate, digest, read, MM, FILES


def fixture(directory, case="solid"):
    """Nominal drill diameter .30, annulus OD .60; 10 by 10 synthetic CAM."""
    paths = [directory / n for n in ("fixture.json", "art.zip", "receipt.json", "query.json")]
    board, cam, receipt, query = paths
    refs = {"L2": "GND", "L3": "PWR" if case == "change" else "GND"}
    via = {"s": ("CLOCK", 5, 5), "a": ("GND", 6, 5), "anchor": ("GND", 8, 8)}
    if case in ("opposite", "change", "two"):
        via["b"] = (refs["L3"], 4, 5)
    if case == "change":
        via["power"] = ("PWR", 2, 8)
    def line(key, layer, u, v):
        return dict(primitiveId=key, layer=layer, net="CLOCK", lineWidth=.16/MM,
                    startX=5/MM, startY=5/MM, endX=u/MM, endY=v/MM)
    lines = [line("high", 1, 5, 7), line("low", 2, 5, 3)]
    if case == "tee":
        lines.append(line("tee", 1, 5, 4))
    if case == "short":
        lines[0] = line("high", 1, 5, 5.6)
    if case == "one_side":
        lines = lines[:1]
    if case == "reverse":
        lines[0].update(startY=7/MM, endY=5/MM)
    data = dict(project="fixture", componentsAvailability="available", components=[], copperLayers=4,
        capture=dict(identityVerified=True, documentType="pcb", documentUuid="test", projectUuid="fixture"),
        copper=dict(availability=dict(routing="available", vias="available", fills="available"),
                    arcsAvailable=True, arcs=[], fills=[], lines=lines,
                    vias=[dict(primitiveId=k, x=x/MM, y=y/MM, net=n, diameter=.6/MM,
                               holeDiameter=.3/MM) for k,(n,x,y) in via.items()]))
    header = ["%FSLAX45Y45*%", "%MOMM*%", "%ADD10C,0.6*%", "%ADD11C,0.16*%",
              "%ADD12R,10X10*%", "%ADD13C,0.94*%", "%ADD14R,0.10X4.0*%",
              "%ADD15R,0.10X1.98*%", "G75*"]
    def xy(x,y,op):
        return f"G01X{round(x*1e5)}Y{round(y*1e5)}D0{op}*"
    def clear(x,y,w,h):
        corners=[(x-w/2,y-h/2),(x+w/2,y-h/2),(x+w/2,y+h/2),(x-w/2,y+h/2)]
        return ["G36*",xy(*corners[0],2)]+[xy(*pt,1)for pt in corners[1:]+corners[:1]]+["G37*"]
    def gerber(side):
        out = header.copy()
        if side in refs:
            out.extend(["G54D12*", xy(5,5,3), "%LPC*%", "G54D13*"])
            for key,(net,x,y) in via.items():
                detached = ((side, key) in [("L2","b"),("L3","a")] and case == "opposite")
                if net != refs[side] or detached or (case == "off" and side == "L3" and key == "a"):
                    out.extend(clear(x,y,.94,.94))
            if side == "L2" and case == "edge":
                out.extend(clear(5.09,6.2,.08,.25))
            if side == "L2" and case in ("slot", "neck"):
                if case == "slot":
                    out.extend(clear(5.55,5,.10,4.0))
                else:
                    out.extend(clear(5.55,3.99,.10,1.98) + clear(5.55,6.01,.10,1.98))
            out.append("%LPD*%")
        else:
            out.append("G54D11*")
            for t in lines:
                if t["layer"] == (1 if side=="L1" else 2):
                    out.extend([xy(t["startX"]*MM,t["startY"]*MM,2),
                                xy(t["endX"]*MM,t["endY"]*MM,1)])
        out.extend(["G54D10*"]+[xy(x,y,3)for n,x,y in via.values()]+["M02*"])
        return "\n".join(out)
    def drill(coords):
        return "\n".join(["M48","METRIC,LZ,0000.00000","T01C0.3","%","G90","T01"]+
                         [f"X{x:.5f}Y{y:.5f}"for n,x,y in coords]+["M30"])
    with ZipFile(cam,"w") as z:
        for layer, name in FILES.items():
            z.writestr(ZipInfo(name), gerber(layer))
        z.writestr(ZipInfo("Drill_PTH_Through.DRL"),drill(via.values()))
        z.writestr(ZipInfo("Drill_NPTH_Through.DRL"),drill([]))
    board.write_text(json.dumps(data))
    receipt.write_text(json.dumps(dict(pcb="test", sha256={p.name:digest(p)for p in (board,cam)},
                                       archive_only=[], unresolved_references=[])))
    query.write_text(json.dumps(dict(project="fixture", pcb="test", nets=["CLOCK"],
        source="synthetic sensitivity case, not a design limit", radius_mm=1.6, probe_mm=.75,
        min_width_mm=.06, references={s:dict(net=n,seed_via="anchor"if n=="GND"else"power")
                                     for s,n in refs.items()})))
    return paths


@unittest.skipUnless(find_spec("shapely"), "requires shapely")
class ReturnCorridor(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def sample(self, case, **changes):
        paths=fixture(self.folder,case)
        if changes:
            paths[-1].write_text(json.dumps(read(paths[-1]) | changes))
        return audit(*paths)["rows"][0]

    def test_solid(self):
        row=self.sample("solid")
        self.assertEqual(row["common_vias"],["a"])
        self.assertFalse(row["review"])

    def test_two_and_reverse(self):
        self.assertEqual(self.sample("two")["common_vias"],["a","b"])
        self.assertEqual(self.sample("reverse")["common_vias"],["a"])

    def test_foil_slot(self):
        row=self.sample("slot")
        self.assertFalse(row["common_vias"])
        self.assertEqual(row["layers"]["L2"]["candidates"][0]["state"],"no_local_corridor")
        self.assertEqual(row["layers"]["L3"]["candidates"][0]["state"],"local")
        self.assertEqual(self.sample("slot",radius_mm=2.8)["common_vias"],["a"])

    def test_neck(self):
        self.assertFalse(self.sample("neck")["common_vias"])
        self.assertEqual(self.sample("neck",min_width_mm=.02)["common_vias"],["a"])

    def test_two_different_ground_vias(self):
        q=self.sample("opposite")
        self.assertIn("no_common_return_via",q["review"])
        for r in q["layers"].values():
            self.assertEqual(sorted(c["state"] for c in r["candidates"]),["local","off_seeded_plane"])

    def test_net_change(self):
        q=self.sample("change")
        self.assertEqual(q["review"],["reference_net_change_check_ac_return"])
        self.assertFalse(q["common_vias"])

    def test_off(self):
        q=self.sample("off")
        self.assertEqual(q["layers"]["L3"]["candidates"][0]["state"],"off_seeded_plane")
        self.assertTrue(q["review"])

    def test_missing_and_short(self):
        self.assertIn("L3:missing_or_branched_entry",self.sample("one_side")["review"])
        self.assertIn("L2:first_segment_too_short",self.sample("short")["review"])
        self.assertIn("L2:missing_or_branched_entry",self.sample("tee")["review"])

    def test_edge_and_probe(self):
        q=self.sample("solid",radius_mm=1.1)
        self.assertEqual(q["layers"]["L2"]["candidates"][0]["state"],"ring_outside_window")
        self.assertIn("L2:probe_outside_reference",self.sample("solid",probe_mm=.4)["review"])
        self.assertIn("L3:probe_on_signal_pad",self.sample("solid",probe_mm=.1)["review"])

    def test_local_projection_edge_only(self):
        q=self.sample("edge")
        self.assertEqual(q["common_vias"],["a"])
        self.assertGreater(q["layers"]["L2"]["uncovered_mm2"],.007)
        self.assertIn("L2:interrupted_entry_strip",q["review"])

    def test_probe_ends_at_segment_boundary(self):
        q=self.sample("short",probe_mm=.60)
        self.assertIn("L2:empty_reference_sample",q["review"])

    def test_unverified_and_internal(self):
        for field in ("id","internal","false"):
            board,art,receipt,config=fixture(self.folder)
            b=read(board)
            if field=="id":b["copper"]["lines"][1]["primitiveId"]="a"
            if field=="internal":b["copper"]["lines"][1]["layer"]=16
            if field=="false":b["capture"]["identityVerified"]=False
            board.write_text(json.dumps(b))
            r=read(receipt);r["sha256"][board.name]=digest(board)
            receipt.write_text(json.dumps(r))
            with self.assertRaises(ValueError):audit(board,art,receipt,config)

    def test_status_is_scoped(self):
        for mode,expected in (("solid","local_geometry_found"),("short","inconclusive"),
                              ("tee","inconclusive"),("slot","geometry_review"),
                              ("edge","geometry_review"),("change","ac_return_review")):
            self.assertEqual(self.sample(mode)["status"],expected)

    def test_parameters(self):
        q=read(fixture(self.folder)[-1])
        for bad in (dict(radius_mm=0),dict(probe_mm=1.6),dict(min_width_mm=True),
                    dict(min_width_mm=float("nan")),dict(nets=["CLOCK","CLOCK"]),
                    dict(nets=["GND"]),dict(extra=True),dict(source=" ")):
            with self.assertRaises(ValueError):validate(q|bad)

    def test_identity_and_anchor(self):
        with self.assertRaises(ValueError):self.sample("solid",project="other")
        paths=fixture(self.folder)
        q=read(paths[3]);q["references"]["L2"]["seed_via"]="s"
        paths[3].write_text(json.dumps(q))
        with self.assertRaises(ValueError):audit(*paths)

    def test_receipt_stale(self):
        paths=fixture(self.folder)
        paths[0].write_text(paths[0].read_text()+" ")
        with self.assertRaises(ValueError):audit(*paths)

    def test_receipt_archive_only(self):
        paths=fixture(self.folder)
        paths[2].write_text(json.dumps(read(paths[2]) | dict(archive_only=["extra"])))
        self.assertTrue(audit(*paths)["review_required"])

    def test_command_status(self):
        for case,ret in (("solid",0),("slot",1),("change",1),("malformed",2)):
            paths=fixture(self.folder,case)
            if ret==2:paths[3].write_text('{"nets":[],"nets":[]}')
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(list(map(str,paths))),ret)
