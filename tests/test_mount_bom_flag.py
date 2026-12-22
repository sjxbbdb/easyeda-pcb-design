"""A selection in the procurement table is not an assembly instruction."""
from importlib.util import find_spec
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_mount_process as fixtures


@unittest.skipUnless(find_spec("shapely"),"requires shapely")
class Flag(unittest.TestCase):
    def setUp(self):
        m=fixtures.MountProcess()
        m.setUp()
        self.m=m
        self.props=m.doc["components"]["1"]["props"]

    def test_mismatch(self):
        self.props["Add into BOM"]="no"
        with self.assertRaisesRegex(ValueError,"enet BOM flag"):
            self.m.case()

    def test_match(self):
        self.props["Add into BOM"]="yes"
        r=self.m.case()
        self.assertEqual(r["rows"][0]["enet_bom"],"yes")
        self.assertEqual(r["unverified_bom_refs"],[])

    def test_absent_stays_unknown(self):
        r=self.m.case()
        self.assertEqual(r["unverified_bom_refs"],["A"])
        self.assertIsNone(r["rows"][0]["enet_bom"])

    def test_invalid(self):
        for v in ("Yes",1,None,True,"","unknown"):
            self.props["Add into BOM"]=v
            with self.subTest(v=v), self.assertRaisesRegex(ValueError,"enet BOM flag"):
                self.m.case()

    def test_excluded(self):
        m=self.m
        # Keep a purchased part so that the actual TSV still has a BOM row.
        m.board["components"].append(dict(m.board["components"][0],
            designator="B",uniqueId="2",pads=[dict(primitiveId="z")]))
        m.rep["sides"][0]["pads"].append(dict(m.land,ref="B",id="z"))
        m.rep["physical"]+=1
        rows=[m.row,dict(m.row,位号="B",计入BOM="否")]
        props={"Add into BOM":"yes"}
        m.doc["components"]["2"]=dict(props=props)
        def run():
            return fixtures.review(m.board,m.rep,[m.bom],rows,m.doc)
        with self.assertRaisesRegex(ValueError,"enet BOM flag"):
            run()
        props["Add into BOM"]="no"
        row=run()["rows"][1]
        self.assertFalse(row["in_bom"])
        self.assertTrue(row["smd_paste"])
        self.assertEqual(row["enet_bom"],"no")
        self.assertEqual(row["assembly_state"],"unknown")
