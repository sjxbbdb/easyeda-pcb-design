import copy
import itertools
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from joint_fanout import solve, segment_distance, parse, conflicts


def candidate(ident, start, end, layer="top"):
    return dict(id=ident,layer=layer,width_mm=.2,path=[start,end],
                via=dict(xy=end,outer_mm=.6,drill_mm=.3))


def request(ident, start, choices):
    return dict(id=ident,net=ident,start=start,candidates=choices)


def doc(*rows):
    return dict(copper_gap_mm=.2,drill_gap_mm=.2,hole_copper_gap_mm=.15,requests=list(rows))


class JointFanout(unittest.TestCase):
    def test_crossing_same_face(self):
        a,b=[-2,0],[0,-2]
        d=doc(request("A",a,[candidate("a",a,[2,0])]),
              request("B",b,[candidate("b",b,[0,2])]))
        self.assertEqual(solve(d)["status"],"infeasible")
        self.assertEqual(segment_distance(a,[2,0],b,[0,2]),0)

    def test_crossing_opposite_faces(self):
        a,b=[-2,0],[0,-2]
        d=doc(request("A",a,[candidate("a",a,[2,0])]),
              request("B",b,[candidate("b",b,[0,2],"bottom")]))
        self.assertEqual(solve(d)["status"],"feasible")

    def test_greedy_trap(self):
        a,b=[0,0],[4,-2]
        d=doc(request("A",a,[candidate("short",a,[4,0]),candidate("long",a,[0,5])]),
              request("B",b,[candidate("only",b,[4,1])]))
        result=solve(d)
        self.assertTrue(result["optimal"])
        self.assertEqual([v["candidate"] for v in result["selection"]],["long","only"])

    def test_through_via_blocks_other_face(self):
        a,b=[0,0],[2,-2]
        d=doc(request("A",a,[candidate("a",a,[2,0])]),
              request("B",b,[candidate("b",b,[2,2],"bottom")]))
        self.assertIn("via_track",solve(d)["conflict_counts"])
        self.assertEqual(solve(d)["status"],"infeasible")

    def test_drill_clearance_independent(self):
        a,b=[0,0],[0,2]
        d=doc(request("A",a,[candidate("a",a,[2,0])]),
              request("B",b,[candidate("b",b,[2,2],"bottom")]))
        d["drill_gap_mm"]=2
        self.assertIn("drill_drill",solve(d)["conflict_counts"])

    def test_hole_copper_clearance(self):
        a,b=[0,0],[0,2]
        d=doc(request("A",a,[candidate("a",a,[2,0])]),
              request("B",b,[candidate("b",b,[2,2],"bottom")]))
        d["hole_copper_gap_mm"]=2
        self.assertIn("hole_copper",solve(d)["conflict_counts"])

    def test_limit_is_unknown(self):
        a=[0,0]
        d=doc(request("A",a,[candidate("a",a,[2,0])]))
        result=solve(d,1)
        self.assertEqual(result["status"],"unknown")
        self.assertFalse(result["optimal"])

    def test_limit_after_feasible_does_not_claim_optimal(self):
        a=[0,0]
        d=doc(request("A",a,[candidate("a",a,[2,0]),candidate("b",a,[0,3])]))
        result=solve(d,2)
        self.assertEqual(result["status"],"feasible")
        self.assertFalse(result["optimal"])
        self.assertEqual(result["nodes"],2)

    def test_shortest_and_stable_ties(self):
        a=[0,0]
        d=doc(request("A",a,[candidate("z",a,[0,3]),candidate("b",a,[2,0]),candidate("a",a,[0,2])]))
        self.assertEqual(solve(d)["selection"][0]["candidate"],"a")
        d["requests"][0]["candidates"].reverse()
        self.assertEqual(solve(d)["selection"][0]["candidate"],"a")

    def test_collinear_overlap(self):
        self.assertEqual(segment_distance((0,0),(3,0),(1,0),(4,0)),0)
        self.assertEqual(segment_distance((0,0),(1,0),(2,0),(3,0)),1)

    def test_invalid_inputs(self):
        a=[0,0]
        base=doc(request("A",a,[candidate("a",a,[2,0])]))
        for change in ("duplicate_net","zero","wrong_start","drill","nan","layer","empty"):
            d=copy.deepcopy(base)
            row=d["requests"][0]
            c=row["candidates"][0]
            if change=="duplicate_net": d["requests"].append(dict(row,id="B"))
            if change=="zero": c["path"][1]=[0,0]
            if change=="wrong_start": c["path"][0]=[1,0]
            if change=="drill": c["via"]["drill_mm"]=.7
            if change=="nan": c["width_mm"]=float("nan")
            if change=="layer": c["layer"]="inner"
            if change=="empty": row["candidates"]=[]
            with self.subTest(change=change),self.assertRaises(ValueError):
                solve(d)

    def test_boundary_clearance(self):
        a,b=[0,0],[0,1]
        d=doc(request("A",a,[candidate("a",a,[2,0])]),
              request("B",b,[candidate("b",b,[2,1])]))
        self.assertEqual(solve(d)["status"],"feasible")

    def test_search_against_exhaustive_enumeration(self):
        rng=random.Random(1220)
        for _ in range(100):
            rows=[]
            for i in range(4):
                start=[i*1.3,0]
                ends=[[i*1.3+rng.uniform(-2,2),rng.uniform(1,4)] for _ in range(3)]
                rows.append(request(str(i),start,[candidate(str(j),start,end,
                            rng.choice(("top","bottom"))) for j,end in enumerate(ends)]))
            d=doc(*rows)
            gaps,parsed=parse(d)
            options=[]
            for group in itertools.product(*(r[2] for r in parsed)):
                if all(not conflicts(a,b,gaps) for a,b in itertools.combinations(group,2)):
                    options.append((sum(c["length"] for c in group),tuple(c["id"] for c in group)))
            result=solve(d)
            if not options:
                self.assertEqual(result["status"],"infeasible")
            else:
                expected=min(options)
                self.assertEqual(result["status"],"feasible")
                self.assertTrue(result["optimal"])
                self.assertAlmostEqual(result["total_length_mm"],expected[0])
                self.assertEqual(tuple(c["candidate"] for c in result["selection"]),expected[1])
