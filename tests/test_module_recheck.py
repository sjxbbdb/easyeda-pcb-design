import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import module_recheck as mr
try:
    from shapely.geometry import box,mapping
except ImportError: box=None

def case(tab='GND'):
    rows=[dict(pin=k,net=v) for k,v in [('U1.TAB',tab),('U1.4','5V'),('D1.K','SW'),('J1.1','VIN')]]
    return dict(expected=[dict(r,source='specific device table',role='tab' if r['pin'].endswith('TAB') else 'pin') for r in rows],
                schematic=copy.deepcopy(rows),board=copy.deepcopy(rows),
                checked_sha256='a'*64,board_sha256='a'*64)
def observe(v):return [x['code'] for x in mr.check(v)['issues']]
class Modules(unittest.TestCase):
    def test_lm2596_vs_lm317_tab(self):
        for actual in ('GND','VOUT'):
            data=case(actual)
            self.assertEqual(observe(data),[])
            data['board'][0]['net']='VOUT' if actual=='GND' else 'GND'
            self.assertEqual(observe(data),['endpoint'])
    def test_missing_source(self):
        obj=case()
        del obj['expected'][0]['source']
        with self.assertRaises(ValueError):mr.check(obj)
    def test_legacy_name_and_version(self):
        obj=case()
        obj.update(legends=[dict(pin='J1.1',declared_net='5V')],checked_sha256='b'*64)
        self.assertEqual(observe(obj),['legend','stale_board_review'])
    def test_same_wrong_fb_in_both(self):
        obj=case()
        for key in ('board','schematic'):obj[key][1]['net']='SW'
        self.assertEqual(observe(obj),['endpoint','endpoint'])
    def test_broken_observations(self):
        obj=case()
        obj['board'].pop()
        self.assertEqual(observe(obj),['endpoint'])
        obj['board'].append(obj['board'][1])
        with self.assertRaises(ValueError):mr.check(obj)
    @unittest.skipIf(box is None,'Shapely required')
    def test_window_with_hole_and_contact(self):
        for gap,want in [(.25,'clear'),(.2,'clear'),(.1,'clearance'),(0,'contact'),(-.06,'contact')]:
            obj=case();zone=box(0,0,6,6);pad=box(2,2,3,3)
            obj['witnesses']=[dict(pin='J1.1',fill_net='GND',layer='B.Cu',board_sha256='a'*64,min_mm=.2,
                              outline=mapping(zone),pad=mapping(pad),fill=mapping(zone.difference(pad.buffer(gap,join_style=2))))]
            r=mr.check(obj)
            self.assertTrue(r['witnesses'][0]['outline_intersects'])
            self.assertEqual(r['witnesses'][0]['result'],want)
            self.assertEqual(bool(r['issues']),want!='clear')
    def test_mix_revisions(self):
        obj=case()
        obj['witnesses']=[dict(board_sha256='b'*64)]
        with self.assertRaises(ValueError):mr.check(obj)
if __name__=='__main__':unittest.main()
