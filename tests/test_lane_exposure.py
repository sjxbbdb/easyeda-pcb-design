import sys
import unittest
from pathlib import Path
import shapely as sh

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lane_exposure import measure, mask_lands, analyze
from board_data import MM


def line(x,y,a,b,w=.15):
    return (sh.LineString([(x,y),(a,b)]),w)


class ExposureChecks(unittest.TestCase):
    def setUp(self):
        self.src=[line(0,0,5,0)]
        self.near=[line(0,.3,5,.3)]
        self.mask=sh.box(-.3,-.3,1,.3)
        self.pad=dict(net="P",layer=1,x=1/MM,y=0,width=1/MM,height=.3/MM,rotation=-90,
                      shape=["RECT",.3/MM,1/MM,0],specialPad=[])
        self.b=dict(componentsAvailability="available",
                    components=[dict(designator="U",pads=[self.pad])])

    def test_merged_directional_length(self):
        r=measure(self.src+[line(1,0,2,0)],self.near*2,.29,self.mask)
        self.assertAlmostEqual(r["affected_mm"],5)
        self.assertAlmostEqual(r["outside_pad_mm"],4)
        self.assertAlmostEqual(r["under_pad_mm"],1)

    def test_tangent_and_clear(self):
        for sep in (.44,.55):
            self.assertEqual(measure(self.src,[line(0,sep,5,sep)],.29,self.mask)["runs"],[])

    def test_cut_middle_and_track_ends(self):
        r=measure(self.src,self.near,.29,sh.box(1,-1,3,1))
        self.assertEqual(len(r["runs"]),2)
        self.assertAlmostEqual(r["longest_outside_mm"],2)
        self.assertAlmostEqual(r["outside_pad_mm"],3)

    def test_under_pad_still_reported(self):
        r=measure(self.src,self.near,.29,sh.box(-1,-1,6,1))
        self.assertEqual(r["outside_pad_mm"],0)
        self.assertAlmostEqual(r["affected_mm"],5)

    def test_corner_nonparallel(self):
        other=[line(3,.3,3,2)]
        r=measure(self.src,other,.29,self.mask)
        self.assertAlmostEqual(r["outside_pad_mm"],2*((.44-.00001)**2-.3**2)**.5,places=4)

    def test_pad_must_be_current(self):
        with self.assertRaises(ValueError):
            mask_lands(self.b,{"P"},{"U"})
        with self.assertRaises(ValueError):
            mask_lands(self.b,{"P","N"},set())
        x=mask_lands(self.b,{"P"},{"R"})["P",1]
        self.assertAlmostEqual(x.bounds[2],1.5)

    def test_unsupported_land(self):
        for bad in (dict(rotation=45),dict(width=0),dict(shape=["OVAL",1,1]),
                    dict(specialPad=[1]),dict(layer=12)):
            b=dict(self.b,components=[dict(designator="U",pads=[self.pad|bad])])
            with self.assertRaises(ValueError):
                mask_lands(b,{"P"},[])

    def test_different_layers_never_paired(self):
        spec=dict(project='a',pcb='b',source='regression',width_mm=.15,
                  lane_factor=2,other_factor=3,lanes={'Data':['P']},others=['CK'])
        b=dict(self.b,project='a',copperLayers=4,capture=dict(documentType='pcb',
               projectUuid='a',documentUuid='b',identityVerified=True),copper=dict(
               availability=dict(routing='available',vias='available'),
               arcsAvailable=True,arcs=[],lines=[],vias=[]))
        trial=[["l","P",1,.15,0,0,5,0],["l","CK",2,.15,0,0,5,0]]
        with self.assertRaises(ValueError):
            analyze(b,spec,trial=trial)
        self.assertEqual(analyze(b,spec,trial=trial,moved=[])["flagged_pairs"],0)
        trial[1][2]=1
        self.assertEqual(analyze(b,spec,trial=trial,moved=[])["flagged_pairs"],1)

    def test_disconnected_portions_not_combined(self):
        r=measure([line(0,0,1,0),line(2,0,4,0)],self.near,.29,sh.Polygon())
        self.assertAlmostEqual(r["outside_pad_mm"],3)
        self.assertAlmostEqual(r["longest_outside_mm"],2)
