from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from land_path import Film, check, examine


@unittest.skipUnless(find_spec("shapely"),"needs Shapely 2")
class LandPath(unittest.TestCase):
    points=[(1,1),(2,1.001),(3,1)]

    def raw(self,extra="",cut=False):
        return ("%FSLAX45Y45*%\n%MOMM*%\n%ADD10R,0.5X0.5*%\n%ADD11C,0.1*%\nG75*\n"
                "G04 Pad Start*\nG54D10*\nG01X100000Y100000D03*\nG01X200000Y100000D03*\n"
                "G01X300000Y100000D03*\nG04 Pad End*\nG54D11*\nG01X100000Y100000D02*\n"
                +("G01X200000Y100000D01*\n" if cut else "G01X300000Y100000D01*\n")+extra+"M02*\n")

    def test_cut_actual_land(self):
        m=check(Film(self.raw()),self.points,.002)
        self.assertFalse(m["same_face_bypass"])
        self.assertEqual(m["removed_bounds_mm"],(1.75,.75,2.25,1.25))

    def test_near_bypass_survives_lookup_tolerance(self):
        s="G01X300000Y130100D01*\nG01X100000Y130100D01*\nG01X100000Y100000D01*\n"
        self.assertTrue(check(Film(self.raw(s)),self.points,.01)["same_face_bypass"])

    def test_disconnected_repeated_or_missing(self):
        for raw,pts,tol in [(self.raw(cut=True),self.points,.01),(self.raw(),self.points,.0001),
                             (self.raw(),self.points,float("nan")),(self.raw(),[(1,1)]*3,.01)]:
            with self.assertRaises(ValueError):
                check(Film(raw),pts,tol)

    def test_side_and_ambiguity(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"sample.zip"
            with ZipFile(path,"w") as z:
                z.writestr("Gerber_TopLayer.GTL",self.raw())
            self.assertFalse(examine(path,"Top",self.points,.002)["same_face_bypass"])
            with self.assertRaises(ValueError):
                examine(path,"Bottom",self.points,.002)
            with ZipFile(path,"a") as z:
                z.writestr("second.gtl",self.raw())
            with self.assertRaises(ValueError):
                examine(path,"Top",self.points,.002)
