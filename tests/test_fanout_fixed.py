"""Synthetic geometry. Measurements in mm, independent of any project."""
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fanout_fixed import screen
from joint_fanout import solve


def candidate(ident="E", xy=(4, 0), start=(0, 0), layer="top"):
    return dict(id=ident, layer=layer, width_mm=.2, path=[start,xy],
                via=dict(xy=xy, outer_mm=.6, drill_mm=.3))


def metal(x=2, layer="top"):
    return dict(id="F1", kind="copper", layer=layer, axis=[[x,-1],[x,1]], diameter_mm=.2)


def hole(axis, diameter=.3):
    return dict(id="H1", kind="hole", axis=axis, diameter_mm=diameter)


def pad():
    return dict(kind="pad", id="P", owner="A", net="net1", layer="top",
                polygon=[[-.3,-.3],[.3,-.3],[.3,.3],[-.3,.3]])


def encode(doc):
    return json.dumps(doc,allow_nan=True).encode()


class Fixed(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="A", net="net1", start=[0,0], candidates=[candidate()])
        self.doc = dict(copper_gap_mm=.2,drill_gap_mm=.2,hole_copper_gap_mm=.15,
                        requests=[self.row])
        self.side = dict(layers=["top","G","P","bottom"],source="synthetic")

    def args(self, *items):
        raw = encode(self.doc)
        return raw, encode(dict(self.side, obstacles=items,
                                candidates_sha256=hashlib.sha256(raw).hexdigest()))

    def check(self, *items, limit=10000):
        return screen(*self.args(*items), max_nodes=limit)

    def reasons(self, *items):
        return {h["reason"] for r in self.check(*items)["rejected"] for h in r["hits"]}

    def test_shortest_obstructed(self):
        self.row["candidates"].append(candidate("N",(0,5)))
        self.assertEqual(solve(json.loads(encode(self.doc)))["total_length_mm"],4)
        r=self.check(metal(),pad())
        self.assertEqual(r["selection"][0]["candidate"],"N")
        self.assertEqual(r["total_length_mm"],5)
        self.assertEqual(r["rejected"][0]["hits"][0]["feature"],"F1")
        self.assertTrue(r["optimal"])

    def test_layer_and_via(self):
        self.assertEqual(self.reasons(metal()),{"track_copper"})
        for layer in ["bottom","G","P"]:
            self.assertEqual(self.reasons(metal(2,layer)),set())
            self.assertEqual(self.reasons(metal(4,layer)),{"via_copper","drill_copper"})

    def test_filled_area(self):
        p = dict(kind="copper",id="plane",layer="top",polygon=[[-2,-2],[6,-2],[6,2],[-2,2]])
        self.assertEqual(self.reasons(p),{"track_copper","via_copper","drill_copper"})

    def test_swept_slot(self):
        self.assertFalse(self.reasons(hole([[2,-1]])) or self.reasons(hole([[2,1]])))
        self.assertEqual(self.reasons(hole([[2,-1],[2,1]])),{"track_hole"})
        for y,hit in [(.3999,True),(.4,False),(.4001,False)]:
            self.assertEqual(bool(self.reasons(hole([[2,y],[2,1]]))),hit)

    def test_drill_only(self):
        self.doc.update(drill_gap_mm=.4,hole_copper_gap_mm=.05)
        self.assertEqual(self.reasons(hole([[4,.80]],.60)),{"drill_hole"})

    def test_drill_to_existing_copper_only(self):
        self.doc.update(copper_gap_mm=.1,hole_copper_gap_mm=.35)
        self.assertEqual(self.reasons(dict(metal(layer="bottom"),axis=[[3.6,.55],[4.4,.55]])),
                         {"drill_copper"})

    def test_owner_does_not_exempt_via(self):
        self.assertFalse(self.reasons(pad()))
        self.row["candidates"]=[candidate("tiny",(.40,0))]
        self.assertEqual(self.reasons(pad()),{"via_copper","drill_copper"})

    def test_other_tracks_blocked_by_source_pad(self):
        # Track B at -0.45 clears A's centreline but not its actual land.
        self.doc["requests"].append(dict(id="B",net="net2",start=[-.45,-2],
            candidates=[candidate("B1",(-.45,2),(-.45,-2))]))
        self.assertEqual(solve(json.loads(encode(self.doc)))["status"],"feasible")
        result=self.check(pad())
        self.assertEqual(result["empty_requests"],["B"])
        self.assertEqual(result["nodes"],0)

    def test_unowned_pad_is_obstacle(self):
        self.assertEqual(self.reasons(dict(kind="copper",id="U",layer="top",
                         axis=[[0,0]],diameter_mm=.5)),{"track_copper"})

    def test_still_checks_pairs(self):
        self.doc["requests"].append(dict(id="B",net="net2",start=[2,-2],
            candidates=[candidate("B1",(2,2),(2,-2))]))
        r=self.check(pad())
        self.assertFalse(r["empty_requests"])
        self.assertEqual(r["status"],"infeasible")
        self.assertEqual(r["conflict_counts"]["track_track"],1)

    def test_stale_and_duplicate_key(self):
        raw,fixed=self.args(metal())
        with self.assertRaisesRegex(ValueError,"SHA-256"):
            screen(raw+b"\n",fixed)
        with self.assertRaisesRegex(ValueError,"duplicate"):
            screen(raw,b'{"source":"extra",'+fixed[1:])

    def test_bad_features(self):
        for item in [dict(metal(),layer="bad"),dict(metal(),kind="keepout"),
                     dict(metal(),axis=[[0,0],[0,0]]),dict(metal(),diameter_mm=-1),
                     dict(metal(),axis=[[float("nan"),1]]),dict(hole([[2,1]]),layer="top"),
                     dict(pad(),net="different"),dict(pad(),layer="bottom"),
                     dict(pad(),owner="B"),dict(pad(),polygon=[[1,1],[3,1],[2,2]]),
                     dict(pad(),polygon=[[0,0],[1,1],[0,1],[1,0]])]:
            with self.subTest(item=item),self.assertRaises(ValueError):
                self.check(item)
        for items in [(),(metal(),metal()),(pad(),dict(pad(),id="another"))]:
            with self.assertRaises(ValueError):
                self.check(*items)

    def test_limit(self):
        self.assertEqual(self.check(pad(),limit=1)["status"],"unknown")
        self.row["candidates"].append(candidate("N",(0,5)))
        r=self.check(pad(),limit=2)
        self.assertEqual(r["status"],"feasible")
        self.assertFalse(r["optimal"])
        with self.assertRaises(ValueError):
            self.check(metal(),limit=0)

    def test_bad_stack_and_rules(self):
        for layers in [["top","top","bottom"],["bottom","top"],["top"]]:
            self.side["layers"]=layers
            with self.assertRaises(ValueError):
                self.check(metal())
        self.side["layers"]=["top","bottom"]
        self.doc["copper_gap_mm"]=0
        with self.assertRaises(ValueError):
            self.check(metal())

    def test_analytic_reference(self):
        # Exact distances from horizontal trace and via to axis-aligned rectangles
        # or vertical slots. Independent of GEOS distance and polygon predicates.
        rng=random.Random(1222)
        for i in range(600):
            x,y=rng.uniform(-1,5),rng.uniform(-1.5,1.5)
            w,h=rng.uniform(.05,.7),rng.uniform(.05,1)
            expected=set()
            dy=max(0,abs(y)-h)
            if i%2:
                obj=hole([[x,y-h],[x,y+h]],2*w)
                seg=math.hypot(max(0,-x,x-4),dy)-w
                via=math.hypot(x-4,dy)-w
                if seg<.25: expected.add("track_hole")
                if via<.45: expected.add("via_hole")
                if via<.35: expected.add("drill_hole")
            else:
                layer=rng.choice(["top","bottom","G"])
                obj=dict(kind="copper",id="area",layer=layer,
                    polygon=[[x-w,y-h],[x+w,y-h],[x+w,y+h],[x-w,y+h]])
                seg=math.hypot(max(0,-x-w,x-w-4),dy)
                via=math.hypot(max(0,abs(x-4)-w),dy)
                if layer=="top" and seg<.30: expected.add("track_copper")
                if via<.50: expected.add("via_copper")
                if via<.30: expected.add("drill_copper")
            self.assertEqual(self.reasons(obj),expected,(i,obj))
