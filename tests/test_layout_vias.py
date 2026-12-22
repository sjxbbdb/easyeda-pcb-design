from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from shapely import box,Point
    from layout_windows import ports


@unittest.skipUnless(find_spec("shapely"),"needs shapely")
class PortVias(unittest.TestCase):
    def test_plane_and_landing(self):
        ids=["IC.1","C.1","C.2","IC.2"]
        pads={k:[(("L4",node),v,box(x,0,x+1,1))] for k,node,v,x in zip(ids,[0,0,1,2],"VVGG",[0,2,7,4])}
        spec=dict(id="p",source="fixture",pins=ids,supply="V",ground="G")
        def via(x,side,plane,net="G"):
            g=Point(x,1).buffer(.1)
            return (net,[(("L4",side),g),(("L2",plane),g)],str(x),(x,1))
        left=via(8.5,1,2)
        for right in (via(5.2,2,4),via(5.2,7,2),via(5.2,2,2,"V")):
            self.assertIsNone(ports(spec,pads,[left,right])["return_vias"]["shared_L2_candidate"])
        pick=ports(spec,pads,[left,via(5.2,2,2)])["return_vias"]["shared_L2_candidate"]
        self.assertAlmostEqual(pick["via_pitch_mm"],3.3)
