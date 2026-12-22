from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from legend_check import screen


@unittest.skipUnless(find_spec("shapely"),"needs shapely")
class Legend(unittest.TestCase):
    def make(self, x, *, damaged=False, extra=False, missing=False):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path=Path(d.name)/"plot.zip"
        header="%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,0.2*%\nG75*\nG54D10*\n"
        def flash(v):
            return header+("" if v is None else f"G01X{v}Y100000D03*\n")+("M02*\n" if not damaged else "")
        with ZipFile(path,"w") as z:
            z.writestr("Gerber_TopSolderMaskLayer.GTS",flash(100000))
            if not missing:
                z.writestr("Gerber_TopSilkscreenLayer.GTO",flash(x))
            if extra:
                z.writestr("other.gto",flash(x))
        return path

    def test_overlap_and_gap(self):
        hit=screen(self.make(110000),"Top",.15)
        self.assertGreater(hit["overlap_mm2"],0)
        self.assertEqual(hit["status"],"review")
        close=screen(self.make(130000),"Top",.15)
        self.assertEqual(close["overlap_mm2"],0)
        self.assertEqual(close["status"],"review")
        self.assertEqual(screen(self.make(145000),"Top",.15)["status"],"clear")

    def test_blank_requires_explicit_expectation(self):
        p=self.make(None)
        with self.assertRaises(ValueError):
            screen(p,"Top",.15)
        self.assertEqual(screen(p,"Top",.15,expect_blank=True)["status"],"expected blank")
        with self.assertRaises(ValueError):
            screen(self.make(150000),"Top",.15,expect_blank=True)

    def test_unknown_input_rejected(self):
        for k in ("missing","damaged","extra"):
            with self.subTest(k=k),self.assertRaises(ValueError):
                screen(self.make(None,**{k:True}),"Top",.15,expect_blank=True)
        with self.assertRaises(ValueError):
            screen(self.make(150000),"Top",float("nan"))

    def text_plot(self):
        return ("%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,0.2*%\nG75*\nG04 Text Start*\nG54D10*\n"
                "G01X100000Y100000D03*\nG01X200000Y100000D03*\nG04 Text End*\n"
                "G01X300000Y100000D03*\nM02*\n")

    def test_geometric_letter_limits(self):
        from legend_check import lettering
        plot=self.text_plot()
        self.assertTrue(lettering(plot,2,.19,.15)["meets_limits"])
        self.assertFalse(lettering(plot,2,.21,.15)["meets_limits"])
        for k,v in [("X300000","X225000"),("X100000","X175000")]:
            self.assertFalse(lettering(plot.replace(k,v),2,.19,.15)["meets_limits"])

    def test_refuse_uncertain_text(self):
        from legend_check import lettering
        plot=self.text_plot()
        for s,n in [(plot,3),("",1),(plot.replace("X100000","X190000"),2),(plot*2,2)]:
            with self.assertRaises(ValueError):
                lettering(s,n,.19,.15)
