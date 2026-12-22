from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from cam_groups import group
from shapely import box,Point

class FilmEdgePair(unittest.TestCase):
    def setUp(self):
        self.layers={1:[box(0,0,1,1),box(3,0,4,1)]}
        self.c=[('SW','L.1',Point(.5,.5),1),('SDA','R.2',Point(3.5,.5),1)]
        self.pair=[('SW','SDA')]

    def runpair(self):
        return group(self.layers,self.c,self.pair)['edge_pairs'][0]

    def test_nominal_outline_not_centres(self):
        r=self.runpair()
        self.assertEqual(r['minimum_mm'],2)
        self.assertEqual(r['layers'][0]['first_xy_mm'][0],1)
        self.assertEqual(r['layers'][0]['second_xy_mm'][0],3)

    def test_disconnected_branch_still_counts(self):
        self.layers[1].append(box(2.6,0,2.82,1))
        self.c.append(('SW','U.2',Point(2.7,.5),1))
        r=group(self.layers,self.c,self.pair)
        self.assertAlmostEqual(r['edge_pairs'][0]['minimum_mm'],.18)
        self.assertEqual(len(r['disjoint']['SW']),2)

    def test_inner_ring_tighter_than_outer_pad(self):
        self.layers[16]=[box(0,0,2.8,1),box(3,0,4,1)]
        self.c=[(*t[:3],12)for t in self.c]
        r=self.runpair()
        self.assertAlmostEqual(r['minimum_mm'],.2)
        self.assertEqual([row['face']for row in r['layers']],['L1','L3'])

    def test_no_shared_layer_is_not_clearance(self):
        self.layers[2]=[self.layers[1].pop()]
        self.c[-1]=(*self.c[-1][:3],2)
        r=self.runpair()
        self.assertIsNone(r['minimum_mm'])
        self.assertEqual(r['layers'],[])

    def test_contacts_cannot_alias(self):
        self.c.append(('SW','U.1',Point(3.5,.5),1))
        with self.assertRaisesRegex(ValueError,'mixed'):
            self.runpair()

    def test_unclaimed_island_blocks_minimum(self):
        self.layers[1].append(box(1.5,0,1.8,1))
        with self.assertRaisesRegex(ValueError,'unclaimed'):
            self.runpair()

    def test_bad_inputs_rejected(self):
        for p in [('SW','MISSING'), ('SW','SW'), ('SW',), ('SDA',''), ('SDA','SW','LDO')]:
            self.pair=[p]
            with self.assertRaises(ValueError):
                self.runpair()
        self.pair=[('SDA','SW'),('SW','SDA')]
        with self.assertRaisesRegex(ValueError,'repeated'):
            self.runpair()

    def test_default_schema(self):
        self.assertNotIn('edge_pairs',group(self.layers,self.c))
