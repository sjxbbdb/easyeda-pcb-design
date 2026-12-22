from pathlib import Path
import sys
import unittest
from importlib.util import find_spec
from tempfile import TemporaryDirectory
from zipfile import ZipFile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from through_drills import reconcile, inventory


@unittest.skipUnless(find_spec("shapely"), "needs shapely")
class ThroughTest(unittest.TestCase):
    def setUp(self):
        self.v = [2.29972,47.70028,3.00228,3.00228,0,0]
        self.h = [13.69985,1.95562,.6,.6,0,0]
        self.slot = [16.93,6.78,.6,1.7,0,1.1]

    def test_duplicate_drill(self):
        with TemporaryDirectory() as d:
            z = Path(d)/"test.zip"
            with ZipFile(z,"w") as f:
                for name,tool,x in [("PTH_Through",3.,2.),("NPTH_Through",.60,5.),("PTH_Through_Via",3.,2.)]:
                    f.writestr("Drill_"+name+".DRL",f"M48\nMETRIC,LZ,0000.00000\nT01C{tool}\n%\nG90\nT01\nX{x}Y1.0\nM30")
            self.assertEqual(inventory(z)["total_centres"],2)
            with ZipFile(z,"a") as f:
                f.writestr("unknown.drl","")
            with self.assertRaises(ValueError):
                inventory(z)

    def test_slots_and_missing_subset(self):
        a = reconcile([self.v,self.slot],[self.h])
        self.assertEqual(a["total_centres"],3)
        self.assertIsNone(a["matched_via_subset"])
        self.assertEqual(reconcile([self.v,self.slot],[self.h],[self.v])["matched_via_subset"],1)

    def test_reject_ambiguous_holes(self):
        for p,u,v in [([self.v],[self.v],[]),([self.v],[],[self.h]),([self.v,self.v],[],[]),
                      ([self.v],[],[self.v[:2]+[2.9,2.9,0,0]]),([self.slot],[],[self.slot]),
                      ([[0,0,1,6,3,4]],[],[])]:
            with self.subTest(v=v),self.assertRaises(ValueError):
                reconcile(p,u,v)

    def pth_only(self, filename, marker=";TYPE=PLATED"):
        with ZipFile(filename,"w") as f:
            for name in ["PTH_Through","PTH_Through_Via"]:
                f.writestr("Drill_"+name+".DRL", marker+"\nM48\nMETRIC,LZ,0000.00000\nT01C0.30505\n%\nG90\nT01\nX2.0Y1.0\nM30")

    def test_pth_only_needs_separate_plan(self):
        with TemporaryDirectory() as d:
            z = Path(d)/"test.zip"
            self.pth_only(z)
            with self.assertRaises(ValueError):
                inventory(z)
            plan = dict(source="Reviewed source A", npth=[], pth_mm={"V1":[2,1,.3048]})
            a = inventory(z,pth_only_plan=plan)
            self.assertEqual((a["total_centres"],a["matched_via_subset"],a["nonplated"]),(1,1,0))
            for edits in [dict(npth=[[1,2,.4]]),dict(pth_mm={}),dict(source=" "),
                          dict(pth_mm={"V1":[2,1.01,.3048]}),dict(pth_mm={"V1":[2,1,.31]})]:
                with self.subTest(edits=edits),self.assertRaises(ValueError):
                    inventory(z,pth_only_plan={**plan,**edits})

    def test_wrong_drill_layer_or_plating(self):
        with TemporaryDirectory() as d:
            z = Path(d)/"test.zip"
            plan = dict(source="reviewed", npth=[], pth_mm={"V1":[2,1,.3048]})
            self.pth_only(z, ";TYPE=NON_PLATED")
            with self.assertRaises(ValueError):
                inventory(z,pth_only_plan=plan)
            self.pth_only(z)
            with ZipFile(z,"a") as f:
                f.writestr("unexpected.xln","")
            with self.assertRaises(ValueError):
                inventory(z,pth_only_plan=plan)
