from pathlib import Path
import sys,unittest,math
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from npth_tracks import screen,holes,audit

class NPTH(unittest.TestCase):
    def setUp(self):
        pad=dict(primitiveId='h',layer=12,net='',padNumber='H1',hole=['ROUND',25.5906],
                 metallization=False,availability=dict(hole='available'),width=25.6,x=722.8,y=247.2)
        self.pad=pad
        self.board=dict(capture=dict(identityVerified=True,documentType='pcb',projectUuid='p',documentUuid='d'),
            componentsAvailability='available',copperLayers=4,
            components=[dict(designator='J1',pads=[pad])],
            copper=dict(arcs=[],arcsAvailable=True,availability=dict(routing='available',vias='available')))
        self.bad=['l','RX',2,.127,17.39,8.0435,21.19,4.2435]
        self.good=['l','RX',2,.127,17.39,8.2235,21.115,4.4985]
    def test_diagonal_real_failure(self):
        r=audit(self.board,[self.bad],.17526)
        self.assertEqual(len(r['violations']),1)
        self.assertAlmostEqual(r['closest'][0]['edge_gap_mm'],.174003,places=5)
        self.assertEqual(r['closest'][0]['pad'],'J1.H1')
    def test_fixed_path_stays_clear(self):
        r=audit(self.board,[self.good],.17526)
        self.assertFalse(r['violations'])
        self.assertGreater(r['closest'][0]['edge_gap_mm'],.29)
    def test_check_all_layers_and_segments(self):
        q=self.bad.copy();q[2]=15
        r=audit(self.board,[q,self.good,self.bad],.17526)
        self.assertEqual([d['line_row']for d in r['violations']],[0,2])
    def test_segment_not_infinite_line(self):
        r=screen([('T','h',0.,0.,1.)],[['l','A',1,.2,1,0,3,0]],.4)
        self.assertAlmostEqual(r['closest'][0]['edge_gap_mm'],.4)
        self.assertFalse(r['violations'])
    def test_slot_and_unavailable_rejected(self):
        self.pad['hole']=['SLOT',25,28]
        with self.assertRaises(ValueError):holes(self.board)
        self.pad['hole']=['ROUND',25];self.pad['availability']['hole']='missing'
        with self.assertRaises(ValueError):holes(self.board)
    def test_do_not_turn_plated_or_surface_into_npth(self):
        self.pad['metallization']=True
        self.assertFalse(holes(self.board))
        self.pad['layer']=2
        q=audit(self.board,[self.good],.18)
        self.assertEqual(q['surface_hole_metadata_check_drill'],['J1.H1'])
    def test_duplicate_and_missing_plating(self):
        self.board['components'][0]['pads'].append(self.pad)
        with self.assertRaises(ValueError):holes(self.board)
        self.pad.pop('metallization')
        with self.assertRaises(ValueError):holes(self.board)
    def test_invalid_geometry_and_threshold(self):
        for v in [math.nan,0,-.01,True]:
            with self.assertRaises(ValueError):audit(self.board,[self.bad],v)
        for row in [['a','n',1],['l','n',1,.13,0,0,0,0],['l','n',1,.1,0,0,math.inf,1]]:
            with self.assertRaises(ValueError):audit(self.board,[row],.18)
    def test_board_identity_and_arcs(self):
        self.board['capture']['identityVerified']=False
        with self.assertRaises(ValueError):audit(self.board,[self.bad],.18)
        self.board['capture']['identityVerified']=True;self.board['copper']['arcs']=[{}]
        with self.assertRaises(ValueError):audit(self.board,[self.good],.18)
if __name__=='__main__':unittest.main()
