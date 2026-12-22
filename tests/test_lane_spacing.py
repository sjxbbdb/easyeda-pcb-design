import unittest
import sys
from pathlib import Path
import shapely as sh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lane_spacing import analyze, selected
from transition_copper import interrupted


def wire(net, y, x0=1, x1=4, layer=1):
    return ["l",net,layer,.15,x0,y,x1,y]


class LaneChecks(unittest.TestCase):
    spec = dict(project="AA", pcb="B", source="case", width_mm=.15, lane_factor=2,
                other_factor=3, lanes={"clk":["A","B"],"data":["C"]}, others=["D"])
    def setUp(self):
        self.rows=[wire("A",0),wire("B",-.33),wire("C",.42,2,10),wire("D",1.,5,3)]

    def test_opposite_and_adjacent(self):
        r=analyze(self.rows,self.spec)
        self.assertEqual(r["review_count"],2)
        self.assertEqual(len(r["close_parallel"]),2)
        self.assertEqual([v["parallel_mm"]for v in r["close_parallel"]],[2.,2.])
        self.assertAlmostEqual(r["minima"][0]["gap_mm"],.27)
        self.assertNotIn(["A","B"],[v["nets"]for v in r["minima"]])

    def test_other_layer_and_end_gap(self):
        self.rows[-1]=wire("D",0,4.001,5,16)
        self.rows[-2]=wire("C",0,4.32,7)
        r=analyze(self.rows,self.spec)
        self.assertEqual(len(r["minima"]),2)
        self.assertEqual(r["review_count"],1)
        self.assertEqual(r["close_parallel"],[])

    def test_skew_and_parallel_found_independently(self):
        self.rows.append(["l","C",1,.15,1,.1,1,.42])
        r=analyze(self.rows,self.spec)
        self.assertAlmostEqual(r["minima"][0]["gap_mm"],-.05)
        self.assertEqual(r["minima"][0]["parallel_mm"],0)
        self.assertEqual(len(r["close_parallel"]),2)

    def test_via_does_not_inherit_trace_limit(self):
        self.rows.extend([["v","C",12,.5,.3,1,.36],["v","D",12,.5,.3,1,.9]])
        mins=analyze(self.rows,self.spec)["minima"]
        self.assertEqual(len([r for r in mins if r["kind"]=="via_via"]),4)
        v=next(r for r in mins if r["nets"]==["A","C"] and r["kind"]=="trace_via")
        self.assertIsNone(v["below_trace_limit"])
        self.assertAlmostEqual(v["gap_mm"],.035)

    def test_invalid_inputs(self):
        for spec in (dict(others=["A"]),dict(width_mm=.16),dict(width_mm=True),
                     dict(lane_factor=-1),dict(source=""),dict(others=["Z"])):
            with self.assertRaises(ValueError):
                analyze(self.rows,self.spec|spec)
        for item in (wire("A",0,1,1),["v","C",12,.5,.7,0,1],wire("D",0,layer=8)):
            with self.assertRaises(ValueError):
                analyze(self.rows+[item],self.spec)

    def test_board_identity_and_availability(self):
        b=dict(capture=dict(projectUuid="AA",documentUuid="B",identityVerified=True,documentType="pcb"),
               project="AA",copperLayers=4,copper=dict(arcs=[],arcsAvailable=True,
               lines=[],vias=[],availability=dict(routing="available",vias="available")))
        self.assertEqual(selected(b,self.spec),[])
        for invalid in (dict(project="X"),dict(copperLayers=6),dict(copper=b["copper"]|dict(arcs=[{}])),
                        dict(capture=b["capture"]|dict(identityVerified=False))):
            with self.assertRaises(ValueError):
                selected(b|invalid,self.spec)

    def test_centreline_unique_and_exclusion(self):
        paths=[sh.LineString([(0,0),(4,0)]),sh.LineString([(1,0),(6,0)])]
        r=interrupted(paths,sh.box(2,-1,3,1),[sh.box(0,-1,1,1)])
        self.assertEqual(r["total_missing_mm"],5)
        self.assertEqual(r["outside_vias_mm"],4)
        self.assertEqual([p["length_mm"]for p in r["runs"]],[3,1])

    def test_centreline_turn_and_branch(self):
        paths=[sh.LineString([(0,0),(3,0),(3,1)])]
        self.assertEqual(interrupted(paths,sh.box(8,8,9,9),[])["longest_simple_mm"],4)
        paths.append(sh.LineString([(1,0),(1,1)]))
        self.assertEqual(interrupted(paths,sh.box(8,8,9,9),[])["longest_simple_mm"],3)

    def test_clear_centre_can_have_edge_loss(self):
        p=sh.LineString([(0,0),(1,0)])
        plane=sh.box(-1,-.03,2,.03)
        self.assertEqual(interrupted([p],plane,[])["longest_simple_mm"],0)
        self.assertGreater(p.buffer(.1).difference(plane).area,0)

    def test_external_parallel_even_at_large_gap(self):
        self.rows[-1]=wire("D",2,4,2)
        rep=analyze(self.rows,self.spec|dict(avoid_external_parallel=True))
        self.assertEqual(rep["review_count"],1)
        self.assertEqual(len(rep["external_parallel"]),3)
        self.assertTrue(all(not r["below_trace_limit"] for r in rep["external_parallel"]))

    def test_same_lane_does_not_trigger_external(self):
        rep=analyze(self.rows[:3],self.spec|dict(others=[],avoid_external_parallel=True))
        self.assertEqual(rep["external_parallel"],[])
        with self.assertRaises(ValueError):
            analyze(self.rows,self.spec|dict(avoid_external_parallel="false"))
