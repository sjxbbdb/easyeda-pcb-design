from unittest import TestCase,skipUnless
from importlib.util import find_spec
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
if find_spec("shapely"):
    from mount_process import classify,review,purchases

@skipUnless(find_spec("shapely"),"requires shapely")
class MountProcess(TestCase):
    def setUp(self):
        self.row=dict(位号="A",面="T",SMD="No",计入BOM="是",贴片机中心X="2.5",贴片机中心Y="0",封装原点X="2.54",封装原点Y="0",坐标角度="360",
            原生器件名="local-footprint",定位表器件名="local-footprint",采购编号="C2",候选封装="S",坐标封装="S")
        self.bom=dict(数量="1",位号="A",厂家料号="X",LCSC="C2",封装="S")
        self.land=dict(type="smd",pin="1",layer=1,net="VCC",id="x",ref="A",paste_windows=[1])
        self.hole=dict(type="npth",pin="H",layer=12,net="",id="y",ref="A",paste_windows=[])
        self.board=dict(components=[dict(layer=1,x=100,y=0,rotation=0,device="X",designator="A",uniqueId="1",pads=[dict(primitiveId="x"),dict(primitiveId="y")])])
        self.rep=dict(physical=2,sides=[dict(face="Top",pads=[self.land,self.hole]),dict(face="Bottom",pads=[self.hole])])
        self.doc=dict(components={"1":dict(props={"Manufacturer Part":"X","Supplier Part":"C2"})})
    def case(self):
        return review(self.board,self.rep,[self.bom],[self.row],self.doc)
    def test_no_smd_flag_keeps_paste(self):
        info=self.case()
        self.assertEqual(info["printed_SMD"],1)
        self.assertEqual(info["rows"][0]["review"],['retain_print_even_when_SMD_No','check_pick_point'])
        self.assertEqual(info["rows"][0]["counts"],dict(smd=1,npth=1))
    def test_bom_quantity(self):
        for wrong in ([self.bom,self.bom],[dict(self.bom,数量="2")],[dict(self.bom,位号="A,A",数量="2")]):
            with self.assertRaises(ValueError):purchases(wrong)
    def test_mixed(self):
        p=classify(self.row,[self.land,dict(self.hole,type='pth')])
        self.assertIn("separate_PTH_process",p["review"])
    def test_dnp(self):
        p=classify(dict(self.row,计入BOM="否"),[self.land])
        self.assertIn("DNP_print",p['review'])
    def test_wrong_side(self):
        self.land['layer']=2
        with self.assertRaises(ValueError):self.case()
    def test_identity(self):
        for k in ['厂家料号','封装','LCSC']:
            old=self.bom[k];self.bom[k]='bad'
            with self.assertRaises(ValueError):self.case()
            self.bom[k]=old
    def test_offset_and_flag(self):
        for k,v in [('面','B'),('坐标角度',90),('贴片机中心Y','nan'),('封装原点Y',2),('计入BOM','否'),('SMD','?')]:
            old=self.row[k];self.row[k]=v
            with self.assertRaises(ValueError):self.case()
            self.row[k]=old
    def test_no_paste(self):
        self.land['paste_windows']=[]
        self.assertIn('missing_or_intentionally_unprinted_SMD',self.case()['rows'][0]['review'])
