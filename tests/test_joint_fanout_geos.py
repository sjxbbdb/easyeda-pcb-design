import random
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from joint_fanout import conflicts, segment_distance


@unittest.skipUnless(find_spec("shapely"),"requires shapely")
class IndependentGeometry(unittest.TestCase):
    def test_segment_distance_against_geos(self):
        from shapely.geometry import LineString
        rng=random.Random(1218)
        for _ in range(1000):
            a,b,c,d=[tuple(rng.uniform(-5,5) for _ in range(2)) for _ in range(4)]
            expected=LineString([a,b]).distance(LineString([c,d]))
            self.assertAlmostEqual(segment_distance(a,b,c,d),expected,places=9)

    def test_all_clearance_categories_against_geos(self):
        from shapely.geometry import LineString, Point
        rng=random.Random(1219)
        for _ in range(500):
            def route():
                path=[tuple(rng.uniform(-2,2) for _ in range(2)) for _ in range(3)]
                return dict(path=path,xy=path[-1],outer=rng.uniform(.4,.8),drill=.2,
                            width=rng.uniform(.12,.3),layer=rng.choice(("top","bottom")))
            a,b=route(),route()
            g=(.2,.25,.15)
            x,y=Point(a["xy"]),Point(b["xy"])
            u,v=LineString(a["path"]),LineString(b["path"])
            ar,br=a["outer"]/2,b["outer"]/2
            ah,bh=a["drill"]/2,b["drill"]/2
            aw,bw=a["width"]/2,b["width"]/2
            expected=set()
            if x.distance(y)<ar+br+g[0]:expected.add("via_copper")
            if x.distance(y)<ah+bh+g[1]:expected.add("drill_drill")
            if x.distance(y)<max(ah+br,bh+ar)+g[2]:expected.add("hole_copper")
            if x.distance(v)<ar+bw+g[0] or y.distance(u)<br+aw+g[0]:expected.add("via_track")
            if x.distance(v)<ah+bw+g[2] or y.distance(u)<bh+aw+g[2]:expected.add("hole_track")
            if a["layer"]==b["layer"] and u.distance(v)<aw+bw+g[0]:expected.add("track_track")
            self.assertEqual(set(conflicts(a,b,g)),expected)
