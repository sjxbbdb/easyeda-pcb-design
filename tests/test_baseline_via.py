import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from shapely import box
from baseline_via import screen


class ViaAgainstFilm(unittest.TestCase):
    def setUp(self):
        self.cu={1:box(0,0,1,1),2:box(3,0,4,1)}
        self.holes=[(2,2,.3,.3,0,0)]
        self.vias=[["v","EN",12,.5,.3,2,.5]]
    def run_check(self):
        return screen(self.cu,self.holes,self.vias,.1524,.175,.20)[0]
    def test_untouched(self):
        a=self.run_check()
        self.assertAlmostEqual(a["clearance"]["1"]["rim_mm"],.75)
        self.assertFalse(a["review_layers"] or a["review_drill"])
    def test_embedded_copper(self):
        self.vias[0][5]=1.266
        a=self.run_check()
        self.assertAlmostEqual(a["clearance"]["1"]["rim_mm"],.016)
        self.assertEqual(a["review_layers"],["1"])
    def test_second_face(self):
        self.vias[0][5]=2.85
        self.assertEqual(self.run_check()["review_layers"],["2"])
    def test_drill_to_drill(self):
        self.vias[0][6]=1.56
        self.assertTrue(self.run_check()["review_drill"])
    def test_invalid_input(self):
        for bad in ([],self.vias*2,[["l","N",2,.14,1,0,1,2]],[["v","N",12,.2,.3,0,0]]):
            with self.assertRaises(ValueError):
                screen(self.cu,self.holes,bad,.1,.2,.3)
    def test_two_layer_input(self):
        del self.cu[2]
        with self.assertRaises(ValueError):self.run_check()
