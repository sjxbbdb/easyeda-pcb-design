from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from plane_margin import inspect


class ReferenceMargins(unittest.TestCase):
    def setUp(self):
        self.line=["l","CLK",1,.145,32.412,19.37,34.9,19.37]
        self.via=["v","VDD",12,.508,.3048,32.675,19.875]

    def test_clock_crosses_antipad(self):
        r=inspect([self.line,self.via],["CLK"],.257,0)
        self.assertAlmostEqual(r["closest"]["CLK"]["margin_mm"],-.0785)
        self.assertEqual(r["below_minimum"],["CLK"])

    def test_ground_via_hole(self):
        self.via[1]="GND"
        r=inspect([self.line,self.via],["CLK"],.257,.30)
        self.assertAlmostEqual(r["closest"]["CLK"]["margin_mm"],.505-.0725-.1524)
        self.assertEqual(r["below_minimum"],["CLK"])

    def test_endpoint(self):
        line=["l","D",1,.2,0,0,1,1]
        via=["v","VDD",12,.6,.3,4,5]
        r=inspect([line,via],["D"],.1,.1)
        self.assertAlmostEqual(r["closest"]["D"]["margin_mm"],4.5)
        self.assertEqual(r["below_minimum"],[])

    def test_reject(self):
        for data in ([self.line],[self.via],[self.line,["v","CLK",12,.508,.30,1,1]],
                     [self.line[:2]+[2]+self.line[3:],self.via],
                     [self.line,["v","VDD",12,.2,.25,1,1]]):
            with self.assertRaises(ValueError):
                inspect(data,["CLK"],.257,0)
