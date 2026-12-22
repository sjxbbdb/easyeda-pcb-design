import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from line_twins import audit, twins


class DuplicateTracks(unittest.TestCase):
    def line(self, uid, **extra):
        return dict(primitiveId=uid, layer=1, net="A", lineWidth=8, locked=False,
                    startX=0, startY=2, endX=1, endY=2) | extra

    def test_reversed_and_locked(self):
        x = twins([self.line("b", startX=1, endX=0, locked=True), self.line("a"), self.line("c")])
        self.assertEqual(len(x), 1)
        self.assertEqual([u["id"] for u in x[0]["objects"]], ["a","b","c"])
        self.assertTrue(x[0]["objects"][1]["reversed_from_sorted"])
        self.assertTrue(x[0]["objects"][1]["locked"])

    def test_different_geometry_or_scope(self):
        inputs = [dict(layer=2), dict(net="B"), dict(lineWidth=9), dict(endX=1.00001),
                  dict(startX=.5), dict(endX=.5), dict(startX=1, endX=2)]
        self.assertEqual(twins([self.line("a")]+[self.line(str(i),**q) for i,q in enumerate(inputs)]), [])

    def test_corrupt(self):
        for t in (dict(startX=True),dict(lineWidth=0),dict(endY=float("nan")),
                  dict(startX=1),dict(locked=None), dict(layer=False)):
            with self.assertRaises(ValueError):
                twins([self.line("b", **t)])
        with self.assertRaises(ValueError):
            twins([self.line("a")]*2)

    def test_unverified(self):
        with self.assertRaises(ValueError):
            audit({"capture":{"identityVerified":False},"copper":{}})
