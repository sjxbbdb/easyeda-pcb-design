import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from shunt_budget import budget


class Shunt(unittest.TestCase):
    def test_nominal_shortfall(self):
        q=budget(3.3,3.3,2.495,2.495,1000,1000,0,0,1,10)
        self.assertAlmostEqual(q["available_min_ma"],.805)
        self.assertFalse(q["current_window_ok"])

    def test_corners(self):
        v=(3.1,3.5,2.4,2.6,490,510,0)
        self.assertTrue(budget(*v,0,.9,3)["current_window_ok"])
        self.assertFalse(budget(*v,.2,.9,3)["current_window_ok"])
        self.assertFalse(budget(*v,0,.9,2)["current_window_ok"])

    def test_invalid(self):
        for r in (0,float("nan"),True,501):
            with self.assertRaises(ValueError):
                budget(3,3.5,2.4,2.6,r,500,0,.2,1,2)
