from pathlib import Path
import sys, unittest
from importlib.util import find_spec
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec('shapely'):
    from footprint_cam import aperture, drills, evaluate, ROUND, nominal_copper
    from shapely import Point, box

@unittest.skipUnless(find_spec("shapely"),"needs shapely")
class FootprintCAM(unittest.TestCase):
    def test_slots(self):
        src="M48\nMETRIC,LZ,0000.00000\nT01C0.6\n%\nG90\nT01\nX1.0Y2.0G85X1.0Y3.0\nX4.0Y5.0\nM30"
        self.assertEqual(drills(src),[[1.,2.5,.6,1.6,0.,1.],[4.,5.,.6,.6,0.,0.]])
        for s in ["X4.0", "G85","0000.00000","M30"]:
            with self.assertRaises(ValueError):drills(src.replace(s,"?"))
    def test_angle_and_clearance(self):
        target=dict(ref="P1",side="Top",box_mm=[0,0,5,6],tolerance_mm=.005,
                    holes_mm=dict(PTH=[[2,2,.6,1.4,0,.8]]),paste_count=1,copper_count=1,silk_gap_mm=.1)
        f={k:box(1,1,3,3) for k in ("copper","paste","mask")}
        f["silk"]=box(3.2,1,3.4,2)
        slot=[2,2,.6,1.4,0,.8]
        self.assertFalse(evaluate(target,f,dict(PTH=[slot]))["issues"])
        self.assertTrue(evaluate(target,f,dict(PTH=[slot,slot]))["issues"])
        self.assertTrue(evaluate(target,f,dict(PTH=[[2,2,.6,1.4,.8,0]]))["issues"])
        f["silk"]=box(2.99,1,3.2,2)
        self.assertIn("silk-vs-mask",evaluate(target,f,dict(PTH=[slot]))["issues"])
    def test_npth_flash(self):
        disk=Point(2,2).buffer(.3,quad_segs=64)
        hole=[[2.,2.,.6,.6,0.,0.]]
        blank,found=nominal_copper(disk,hole)
        self.assertTrue(blank.is_empty and len(found)==1)
        for part in [disk.buffer(.005),disk.union(box(2.2,2,3,2.1)),Point(2.02,2).buffer(.3),disk-Point(2,2).buffer(.1)]:
            result,found=nominal_copper(part,hole)
            self.assertTrue(result.equals(part) and not found)

    def test_mask(self):
        x="%FSLAX45Y45*%\n%MOMM*%\n"+ROUND+"\n%ADD10RoundRect,0.1X-0.25X0.3X0.25X0.3*%\nG75*\nG54D10*\nG01X100000Y100000D03*\nM02*"
        self.assertAlmostEqual(aperture(x).area,.3+2.2*.05+3.14159265*.05**2,places=5)
        with self.assertRaises(ValueError):aperture(x.replace("1,1,$1","1,0,$1"))

    def test_min_drill_gap(self):
        hole=[[2.,2.,.6,.6,0,0]]
        t=dict(ref="Q1",side="Top",box_mm=[0,0,5,6],tolerance_mm=.005,holes_mm={"NPTH":hole},npth_gap_mm=.1524)
        f=dict(paste=box(1,1,1.4,2),mask=box(.9,.9,1.5,2.1),silk=box(3,2,4,4))
        for x,ok in [(1.54,True),(1.55,False)]:
            f["copper"]=box(1,1,x,2.2)|Point(2,2).buffer(.3,quad_segs=64)
            result=evaluate(t,f,dict(NPTH=hole))
            self.assertEqual(ok,not result["issues"])
            self.assertEqual(len(result["coincident_npth_flashes_mm"]),1)
        for bad in [dict(npth_gap_mm=-1),dict(holes_mm={}),dict(holes_mm={"NPTH":[[2.,2.,.6,1.,.4,0]]})]:
            with self.assertRaises(ValueError):evaluate(t|bad,f,dict(NPTH=hole))
