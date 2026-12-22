from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from route_cam import one,coverage,teardrops
from shapely import Point,box

class InProgressCam(unittest.TestCase):
    def test_break_and_missing(self):
        plane=box(0,0,5,6)
        t=box(1,1,4,2)
        self.assertTrue(coverage(plane,[t])['covered'])
        bad=coverage(plane.difference(box(2,0,2.2,4)),[t])
        self.assertFalse(bad["covered"])
        self.assertAlmostEqual(.2,bad["uncovered_mm2"])
        with self.assertRaises(ValueError):
            coverage(plane,[])

    def test_contact(self):
        plane=box(0,0,5,6)
        self.assertEqual(one([plane],Point(2,3)),0)
        for shapes in ([],[plane,plane]):
            with self.assertRaises(ValueError):
                one(shapes,Point(2,3))

    def test_flare_refs(self):
        doc={"TEARDROP":[("t",dict(layerId=16,netName="X",refs=['via','line']))]}
        self.assertFalse(teardrops(doc,dict(via=(12,"X"),line=(16,"X"))))
        for bad in ((16,"Y"),(1,"X"),None):
            self.assertEqual(teardrops(doc,dict(via=(12,"X"),line=bad))[0]["bad_refs"],["line"])
