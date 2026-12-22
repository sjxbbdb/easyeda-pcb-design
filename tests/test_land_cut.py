from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from shapely import box
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from land_cut import inspect, match, rectangle


class TestLandCut(unittest.TestCase):
    def setUp(self):
        def make(x):
            return dict(primitiveId=str(x), layer=2, net="VIN", x=x, y=0,
                        width=20, height=20, shape=["RECT",20,20,0], rotation=-90.00000000000001)
        self.feed, self.land, self.load = map(make, (-75,0,75))
        self.r = rectangle(self.land)
        self.film = SimpleNamespace(flashes={"Pad":[((0,0), self.r)]},
                                    copper=box(-2,-.12,2,.12).union(self.r))
    def check_path(self):
        return inspect(self.film, self.feed, self.land, self.load)["bypass"]
    def test_centred(self):
        self.assertFalse(any(self.check_path().values()))
    def test_copper_around_pad(self):
        self.film.copper = box(-2,-.12,2,.30).union(self.r)
        self.assertTrue(all(self.check_path().values()))
    def test_submicron_coordinates(self):
        g = box(-.254,-.254,.254,.2545)
        self.film.flashes["Pad"] = [((0,0),g)]
        self.film.copper = box(-2,-.12,2,.2545).union(g)
        self.assertEqual(self.check_path(), dict(native=True, gerber=False, gerber_plus_15um=False))
    def test_missing_duplicate_or_offsize(self):
        for fs in ([], [((0,0), self.r)]*2, [((0,0), self.r.buffer(.01).envelope)]):
            with self.assertRaises(ValueError):
                match(self.r,fs)
    def test_cross_net_or_wrong_side(self):
        for change in (dict(net="OUT"),dict(layer=1),dict(primitiveId="0"),dict(rotation=45)):
            with self.assertRaises(ValueError):
                inspect(self.film,self.feed,self.land,dict(self.load,**change))
    def test_already_open(self):
        self.film.copper = self.film.copper.difference(box(.4,-1,.5,1))
        with self.assertRaises(ValueError):
            self.check_path()
    def test_via_start(self):
        self.feed = dict(primitiveId="via",net="VIN", x=-75,y=0,diameter=22,holeDiameter=12)
        self.assertFalse(any(self.check_path().values()))
        self.feed["holeDiameter"]=23
        with self.assertRaises(ValueError):
            self.check_path()
    def test_thin_path(self):
        self.film.copper = box(-2,-.12,2,.26).union(self.r)
        self.assertEqual(self.check_path(),dict(native=True,gerber=True,gerber_plus_15um=False))
