import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts/course"))
from series_review import validate


class SeriesReview(unittest.TestCase):
    def setUp(self):
        self.plan=[dict(code=k,cid=k+"1",url="https://example.com/"+k,seconds=100,revisit=(k=="b")) for k in ("a","b")]
        self.rows=[]
        for r in self.plan:
            track=dict(first=0,end=99.9,largest_step=.04,frames=2500)
            self.rows.append(dict(code=r["code"],cid=r["cid"],url=r["url"],expected=100,
                audio=track.copy(),video=track.copy(),ocr=dict(gaps=[[15,30]]),gap_frames=[[24]],
                points=[dict(time=45,action="read back")],lesson="verify after fixing",
                verification="negative case below"))

    def test_revisit(self):
        out=validate(self.plan,self.rows)
        self.assertEqual([out[k] for k in ("items","new","reviewed_again","new_seconds")],[2,1,1,100])

    def test_omission_and_order(self):
        for r in (self.rows[1:],self.rows[::-1],self.rows[:1]*2):
            with self.assertRaises(ValueError):validate(self.plan,r)

    def test_identity(self):
        with self.assertRaises(ValueError):validate(self.plan*2,self.rows*2)
        for k,v in (("cid","x"),("url","z"),("expected",101),("verification","")):
            with self.assertRaises(ValueError):validate(self.plan,[dict(self.rows[0],**{k:v}),self.rows[1]])

    def test_pts(self):
        for k,v in (("end",88),("first",float("nan")),("largest_step",.051),("frames",False)):
            before=self.rows[1]["audio"].copy()
            self.rows[1]["audio"][k]=v
            with self.assertRaises(ValueError):validate(self.plan,self.rows)
            self.rows[1]["audio"]=before

    def test_gap(self):
        for times in ([],[[]],[[11]],[[30]],[[20,19]]):
            self.rows[0]["gap_frames"]=times
            with self.assertRaises(ValueError):validate(self.plan,self.rows)

    def test_points(self):
        for points in ([],[90,30],[40,40],[False],[100]):
            self.rows[0]["points"]=[dict(time=t,action="checked") for t in points]
            with self.assertRaises(ValueError):validate(self.plan,self.rows)
