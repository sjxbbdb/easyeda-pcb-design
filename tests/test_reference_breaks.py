import sys
import unittest
from pathlib import Path
import shapely as sh
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from transition_copper import plane_key, separate, voids


class ReferenceBreaks(unittest.TestCase):
    def test_unspecified_inner_rejected(self):
        with self.assertRaises(ValueError):
            plane_key(16, "M", ["D"])
        with self.assertRaises(ValueError):
            plane_key(15, "M", ["M"])

    def test_explicit_internal_and_both_surfaces(self):
        self.assertEqual([plane_key(k,"X",["X"]) for k in (1,2,16)], [1,2,1])

    def test_two_interruptions_preserve_area(self):
        clip = sh.box(0,0,8,1)
        plane = sh.box(2,0,5,1)
        via = [sh.box(0,0,1,1)]
        edges = [("N","l","k",sh.box(7,0,9,2)),("B","v","q",sh.Point(.8,.2))]
        parts = separate(plane,clip,via,edges,.25)
        self.assertEqual([p["area_mm2"] for p in parts],[3,1])
        self.assertEqual([p["nearby"][0]["id"] for p in parts],["k","q"])
        self.assertEqual(sum(p["area_mm2"]for p in parts),voids(plane,clip,via)["beyond_transitions_mm2"])

    def test_fully_covered(self):
        box = sh.box(-1,0,1,1)
        self.assertEqual(separate(box,box,[],[],0),[])

    def test_no_neighbor_never_means_no_gap(self):
        r = separate(sh.box(-2,0,-1,1),sh.box(0,0,2,1),[],[],.001)
        self.assertEqual(r[0]["nearby"],[])
        self.assertEqual(r[0]["area_mm2"],2.)

    def test_invalid_radius(self):
        for value in (-.1, float("nan"), True):
            with self.assertRaises(ValueError):
                separate(sh.box(0,0,1,1),sh.box(0,0,2,1),[],[],value)
