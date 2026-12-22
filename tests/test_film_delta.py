from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from film_delta import compare, read_films


@unittest.skipUnless(find_spec("shapely"),"Shapely 2 required")
class DeltaTest(unittest.TestCase):
    def setUp(self):
        self.p="%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,0.2*%\n%ADD11C,0.5*%\nG75*\nG54D10*\nG01X100000Y100000D03*\nM02*\n"
        self.base={f:self.p for f in ("gts","gbs","gko","gtp")}

    def test_unused_aperture(self):
        other={k:v.replace("0.5","0.85") for k,v in self.base.items()}
        result=compare(self.base,other)
        self.assertTrue(result["unchanged"])
        self.assertFalse(result["layers"]["gko"]["normalized_source_equal"])

    def test_real_change(self):
        for repl in [("0.2","0.19"),("D10*","D11*"),("X100000","X100001")]:
            with self.subTest(repl=repl):
                result=compare(self.base,{**self.base,"gbs":self.p.replace(*repl)})
                self.assertFalse(result["unchanged"])
                self.assertGreater(result["layers"]["gbs"]["delta_mm2"],0)

    def test_contour_multiplicity(self):
        extra=self.p.replace("M02*","G01X100000Y100000D03*\nM02*")
        result=compare(self.base,{**self.base,"gko":extra})
        self.assertFalse(result["unchanged"])
        self.assertEqual(result["layers"]["gko"]["delta_mm2"],0)

    def test_missing_or_conflicting(self):
        with self.assertRaises(ValueError):
            compare(self.base,{k:v for k,v in self.base.items() if k!="gtp"})
        with TemporaryDirectory() as d:
            p=Path(d)/"cam.zip"
            with ZipFile(p,"w") as z:
                for k,v in self.base.items():
                    z.writestr("plot."+k,v)
            self.assertEqual(read_films(p),self.base)
            with ZipFile(p,"a") as z:
                z.writestr("other.GKO",self.p)
            with self.assertRaises(ValueError):
                read_films(p)
