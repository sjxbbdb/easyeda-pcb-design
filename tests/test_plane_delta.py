from pathlib import Path
import sys
import unittest
from shapely import box
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from plane_delta import assess, read_rows


def via(x,y,n="V"):
    return ["v",n,12,.508,.3048,x,y]


class PlaneDeltaTest(unittest.TestCase):
    def setUp(self):
        self.base=[via(1,4),via(8,3),["l","CLK",2,.15,1,2,9,2]]
        self.cut=["l","SDA",16,.127,4,0,4,10]
        self.small=["l","SDA",16,.13,4,7,4,8]

    def run_screen(self,extra=None,remove=(),source=(1,4),nets=("CLK",)):
        return assess(box(0,0,10,10),"V",16,source,self.base,
                      [self.cut] if extra is None else extra,remove,.158,.258,.127,nets)

    def test_seed_not_largest(self):
        result=self.run_screen()
        self.assertEqual(result["disconnected_feeds_mm"],[(8,3)])
        self.assertTrue(result["review"])
        self.assertGreater(result["projections"]["CLK"]["added_void_or_detached_mm2"],.5)
        self.assertLess(result["retained_plane_mm2"],40)

    def test_five_stranded_contacts(self):
        self.base.extend(via(8,y) for y in (1,5,7,9))
        r=self.run_screen()
        self.assertEqual(len(r["disconnected_feeds_mm"]),5)
        self.assertEqual(r["retained_feed_count"],1)

    def test_short_cut_not_split(self):
        r=self.run_screen([self.small])
        self.assertEqual(r["disconnected_feeds_mm"],[])
        self.assertFalse(r["review"])
        self.assertFalse(r["release"])

    def test_moves_reported(self):
        r=self.run_screen([via(11,7)],remove=[via(8,3)])
        self.assertEqual(r["removed_feeds_mm"],[(8,3)])
        self.assertEqual(r["unconfirmed_new_feeds_mm"],[(11,7)])
        self.assertTrue(r["review"])

    def test_omitted_transition_is_visible(self):
        self.base.append(via(12,1))
        r=self.run_screen([self.small])
        self.assertEqual(r["preexisting_off_plane_mm"],[(12,1)])
        self.assertTrue(r["review"])

    def test_antipad_loss(self):
        r=self.run_screen([via(4,2,"IO")])
        self.assertGreater(r["projections"]["CLK"]["added_void_or_detached_mm2"],.13)

    def test_rule_before_geometry(self):
        q=self.cut.copy()
        q[3]=.12
        with self.assertRaisesRegex(ValueError,"minimum"):
            self.run_screen([q])

    def test_seed_cannot_be_deleted_or_unknown(self):
        for args in (dict(remove=[via(1,4)]),dict(source=(5,5)),dict(remove=[via(11,10)])):
            with self.assertRaises(ValueError):
                self.run_screen(**args)

    def test_invalid_contacts_and_rows(self):
        for t in (self.cut[:-1],via(8,3,"IO"),via(float("nan"),4),["v","V",12,.2,.25,1,5]):
            with self.assertRaises(ValueError):
                read_rows(self.base+[t],.127)
        with self.assertRaises(ValueError):
            self.run_screen(nets=["ABSENT"])

    def test_replaced_feed_track_not_counted_as_plane(self):
        before=["l","V",16,.30,1,4,8,3]
        self.base.append(before)
        new=[["l","V",16,.30,1,4,2,11],["l","V",16,.30,2,11,6,11],["l","V",16,.30,6,11,8,3]]
        r=self.run_screen([self.cut]+new,[before])
        self.assertEqual(r["disconnected_feeds_mm"],[(8,3)])
        self.assertEqual(r["connected_by_planned_tracks_only_mm"],[(8,3)])
        self.assertTrue(r["review"] and r["changed_reference_tracks"])

    def test_other_layers_cannot_close_reference(self):
        for t in (["l","V",2,.3,1,4,8,3],["l","X",16,.3,1.5,4,7.5,3],
                  ["l","V",16,.3,1,4,7,3]):
            r=self.run_screen([self.cut,t])
            self.assertEqual(r["connected_by_planned_tracks_only_mm"],[])

    def test_removed_track_without_new_cut_forces_review(self):
        line=["l","V",16,.3,1,4,8,3]
        self.base.append(line)
        self.assertTrue(self.run_screen([self.small],[line])["review"])

    def test_existing_island_does_not_restore_missing_track(self):
        path=["l","V",16,.3,1,4,8,3]
        self.base.append(path)
        r=self.run_screen([self.cut],[path])
        self.assertEqual(r["connected_by_planned_tracks_only_mm"],[])
        self.assertEqual(r["disconnected_feeds_mm"],[(8,3)])


    def split(self,add):
        return assess(box(0,0,10,10),"V",16,(1,4),self.base,
                      add,[],.158,.258,.127,["CLK"],True)

    def test_interval_closed_only_by_both(self):
        q=[["l","A",16,.127,4,0,4,4.85],["l","B",16,.127,4,5.15,4,10]]
        r=self.split(q)
        info=r["cut_diagnosis"]
        self.assertEqual(info,self.split(q[::-1])["cut_diagnosis"])
        self.assertEqual(info["joint_only_mm"],[(8,3)])
        for d in info["by_net"].values():
            self.assertEqual(d["lost_with_only_mm"],[])
            self.assertEqual(d["restored_if_omitted_mm"],[(8,3)])
        self.assertTrue(r["review"])
        self.assertFalse(r["release"])

    def test_two_independent_cuts(self):
        q=[self.cut,["l","B",16,.127,6,0,6,10]]
        info=self.split(q)["cut_diagnosis"]
        self.assertEqual(info["joint_only_mm"],[])
        for d in info["by_net"].values():
            self.assertEqual(d["lost_with_only_mm"],[(8,3)])
            self.assertEqual(d["restored_if_omitted_mm"],[])

    def test_split_includes_vias_excludes_other_layers(self):
        r=self.split([via(4,8,"IO"),self.cut,["l","OUT",1,.15,1,6,5,6]])
        d=r["cut_diagnosis"]["by_net"]
        self.assertEqual(set(d),{"IO","SDA"})
        self.assertEqual(d["IO"]["restored_if_omitted_mm"],[])
        self.assertEqual(d["SDA"]["restored_if_omitted_mm"],[(8,3)])
        self.assertNotIn("cut_diagnosis",self.run_screen())

    def test_split_does_not_hide_projection_loss(self):
        a=[via(4,2,"IO")]
        r=self.split(a)
        self.assertEqual(r["cut_diagnosis"]["joint_only_mm"],[])
        self.assertEqual(r["projections"],self.run_screen(a)["projections"])
        self.assertTrue(r["review"])

    def test_large_diagnostic_requires_smaller_batch(self):
        with self.assertRaisesRegex(ValueError,"32 foreign"):
            self.split([["l",str(i),16,.13,2+i*.2,6,2+i*.2,8] for i in range(33)])

    def neck(self,stop,width=.3,foil=None):
        cut=["l","IO",16,.13,4,0,4,stop]
        return assess(box(0,0,10,10) if foil is None else foil,"V",16,(1,4),self.base,
                      [cut],[],.158,.258,.127,["CLK"],True,width)

    def test_connected_with_new_neck(self):
        a=self.neck(9.6)
        self.assertEqual(a["disconnected_feeds_mm"],[])
        self.assertEqual(a["neck_check"]["new_below_mm"],[(8,3)])
        self.assertTrue(a["neck_check"]["review"])
        self.assertTrue(a["review"])
        self.assertEqual(self.neck(9.6,.12)["neck_check"]["new_below_mm"],[])

    def test_preexisting_neck_separate(self):
        foil=box(0,0,10,10).difference(box(6,-1,7,9.83))
        r=self.neck(4,foil=foil)["neck_check"]
        self.assertEqual(r["prior_below_mm"],[(8,3)])
        self.assertEqual(r["new_below_mm"],[])
        self.assertTrue(r["review"])

    def test_source_too_narrow_before(self):
        r=self.neck(4,foil=box(.93,0,10,10))
        self.assertIsNone(r["neck_check"]["new_below_mm"])
        self.assertFalse(r["neck_check"]["source_clear_before"])
        self.assertTrue(r["review"])

    def test_source_too_narrow_after(self):
        r=assess(box(0,0,10,10),"V",16,(1,4),self.base,[via(1,4.6,"D")],[],
                 .158,.258,.127,["CLK"],False,.3)["neck_check"]
        self.assertTrue(r["source_clear_before"])
        self.assertFalse(r["source_clear_after"])
        self.assertIsNone(r["new_below_mm"])
        self.assertTrue(r["review"])

    def test_disconnected_is_not_a_neck(self):
        a=self.neck(10)
        self.assertEqual(a["disconnected_feeds_mm"],[(8,3)])
        self.assertEqual(a["neck_check"]["new_below_mm"],[])
        self.assertTrue(a["review"])

    def test_zero_skips_neck_and_bad_threshold_rejected(self):
        self.assertNotIn("neck_check",self.neck(9.6,0))
        for v in (-.5,float("nan"),True):
            with self.assertRaises(ValueError):
                self.neck(4,v)

    def neck_under_clock(self,stop=9.6,threshold=.3,x=7,source=(1,4)):
        base=[via(1,4),via(2,5),["l","CLK",2,.15,x,2,x,8]]
        cut=["l","IO",16,.13,4,0,4,stop]
        return assess(box(0,0,10,10),"V",16,source,base,[cut],[],
                      .158,.258,.127,["CLK"],False,threshold)

    def test_remote_neck_beyond_last_feed(self):
        r=self.neck_under_clock()
        self.assertEqual(r['neck_check']['new_below_mm'],[])
        self.assertEqual(r['disconnected_feeds_mm'],[])
        self.assertEqual(r['projections']['CLK']['added_void_or_detached_mm2'],0)
        band=r['protected_necks']['nets']['CLK']
        self.assertGreater(band['lost_core_on_retained_copper_mm2'],.89)
        self.assertLess(band['bounds_mm'][0],7)
        self.assertTrue(r['review'])

    def test_source_side_projection_is_unchanged(self):
        r=self.neck_under_clock(x=2.5)
        self.assertEqual(r['protected_necks']['nets']['CLK']['lost_core_on_retained_copper_mm2'],0)
        self.assertFalse(r['review'])

    def test_direct_loss_is_not_a_retained_neck(self):
        r=self.neck_under_clock(stop=10)
        self.assertGreater(r['projections']['CLK']['added_void_or_detached_mm2'],.89)
        self.assertEqual(r['protected_necks']['nets']['CLK']['lost_core_on_retained_copper_mm2'],0)

    def test_wider_corridor_stays_connected(self):
        r=self.neck_under_clock(stop=9.2)
        self.assertIsNone(r['protected_necks']['nets']['CLK']['bounds_mm'])
        self.assertFalse(r['review'])

    def test_no_eroded_source_is_unknown(self):
        r=self.neck_under_clock(threshold=3)
        self.assertFalse(r['protected_necks']['comparable'])
        self.assertIsNone(r['protected_necks']['nets']['CLK']['lost_core_on_retained_copper_mm2'])
        self.assertTrue(r['review'])

    def test_disabled_projection_screen(self):
        self.assertNotIn('protected_necks',self.neck_under_clock(threshold=0))
