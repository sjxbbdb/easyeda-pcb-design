from importlib.util import find_spec
from pathlib import Path
from collections import defaultdict
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
if find_spec("shapely"):
    from lab_teardrops import compare_regions, references, teardrops


@unittest.skipUnless(find_spec("shapely"),"needs shapely")
class NativeRefs(unittest.TestCase):
    def setUp(self):
        self.plot="""%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.2*%
G75*
G54D10*
G01X100000Y100000D03*
G04 TearDrop Start*
G36*
G01X100000Y100000D02*
G01X120000Y100000D01*
G01X100000Y120000D01*
G01X100000Y100000D01*
G37*
G04 TearDrop End*
M02*
"""
        self.rows=[("t",dict(path=[1/.0254,1/.0254,"L",1.2/.0254,1/.0254,1/.0254,1.2/.0254,1/.0254,1/.0254],netName="G",layerId=1,refs=["p","l"]))]

    def test_stale_area_and_covered_record(self):
        stale=compare_regions(self.plot,self.rows,{"t"})
        self.assertGreater(stale["extra_mm2"],.01)
        self.assertEqual(compare_regions(self.plot,self.rows,set())["extra_mm2"],0)
        covered=compare_regions(self.plot.replace("C,0.2","C,0.6"),self.rows,{"t"})
        self.assertEqual((covered["stale"],covered["extra_mm2"]),(1,0))

    def test_reject_other_order_or_count(self):
        with self.assertRaises(ValueError):
            compare_regions(self.plot,[],set())
        self.rows[0][1]["path"][0]=40
        with self.assertRaises(ValueError):
            compare_regions(self.plot,self.rows,set())

    def test_wrong_net_layer_and_missing_ref(self):
        doc={"TEARDROP":self.rows}
        for endpoint in (None,(2,"G"),(1,"V")):
            self.assertEqual(teardrops(doc,{"p":(12,"G"),"l":endpoint})[0]["bad_refs"],["l"])
        self.assertFalse(teardrops(doc,{"p":(12,"G"),"l":(1,"G")}))

    def test_pad_net_mismatch(self):
        d=defaultdict(list)
        d["PAD_NET"]=[('["PAD_NET","c","1","x"]',{"padNet":"VIN"})]
        p=dict(primitiveId="cx",padNumber="1",net="GND",layer=1)
        b=dict(copper=dict(lines=[],vias=[],arcs=[]),components=[dict(pads=[p])])
        with self.assertRaises(ValueError):
            references(d,b)
        p["net"]="VIN"
        self.assertEqual(references(d,b),{"cx":(1,"VIN")})

    def test_shift_with_same_start_rejected(self):
        with self.assertRaises(ValueError):
            compare_regions(self.plot.replace("X120000","X119000"),self.rows,set())
        self.rows[0][1]["path"][-1]=1
        with self.assertRaises(ValueError):
            compare_regions(self.plot,self.rows,set())

    def test_arc_side_and_unsupported_paths(self):
        from lab_teardrops import polygon_from_path
        p=[0,0,"ARC",90,10,0,"L",0,0]
        self.assertLess(polygon_from_path(p).centroid.y,0)
        p[3]=-90
        self.assertGreater(polygon_from_path(p).centroid.y,0)
        for angle in (0,360,float("nan")):
            p[3]=angle
            with self.assertRaises(ValueError):
                polygon_from_path(p)
