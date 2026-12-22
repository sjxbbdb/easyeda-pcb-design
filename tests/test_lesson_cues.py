"""Synthetic timeline checks. Never open a player or a project."""
import json, math, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import lesson_cues as c

class LessonCoverage(unittest.TestCase):
    def setUp(self):
        self.summary=dict(done=True,frames=600,audio_frames=1000,first_video=.02,last_video=19.96,first_audio=0,
                          last_audio=20,audio_s=20,max_video_gap_s=.12,max_audio_gap_s=.002,gaps=[])
        self.parts=[dict(index=i,start=10*i,end=10*i+10,rows=1) for i in range(2)]
    def test_coverage(self):
        self.assertTrue(c.check(self.parts,self.summary,20))
    def test_truncated_end(self):
        with self.assertRaises(ValueError):c.check(self.parts[:-1],self.summary,20)
        with self.assertRaises(ValueError):c.check(self.parts,self.summary,21)
    def test_discontinuous(self):
        for t in (9.99,10.1,math.inf):
            with self.assertRaises(ValueError):c.check([self.parts[0],dict(self.parts[1],start=t)],self.summary,20)
    def test_bad_metadata(self):
        for edit in (dict(frames=0),dict(gaps=[['a',3,.4]]),dict(done=1),dict(last_video=math.nan),
                     dict(audio_s=True),dict(max_audio_gap_s=.1),dict(max_video_gap_s=1.2)):
            with self.subTest(edit=edit),self.assertRaises(ValueError):c.check(self.parts,dict(self.summary,**edit),20)
    def test_no_speech(self):
        with self.assertRaises(ValueError):c.check([dict(p,rows=0) for p in self.parts],self.summary,20)
    def sample(self,a=9.4,b=10.8):
        return dict(start=a,end=b,text='这里',logprob=-.4,words=[[a,b,'这里',.8]])
    def test_word_crosses_cut(self):
        p=dict(self.parts[1],rows=[self.sample()])
        self.assertIn('action',c.mark(p,[])['review'][0]['tags'])
        with self.assertRaises(ValueError):c.mark(dict(self.parts[0],rows=p['rows']),[])
    def test_bad_words(self):
        for r in (self.sample(3,1),self.sample(0,math.nan),dict(self.sample(),words=[])):
            with self.assertRaises(ValueError):c.mark(dict(self.parts[0],rows=[r]),[])
    def test_retry_used_and_stale_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            def dump(i,v): (d/i).write_text(json.dumps(v))
            dump('part000.json',dict(self.parts[0],rows=[]))
            r=dict(self.parts[0],reasons=['silence_or_missing'],original_rows=0,retry_flags=[],rows=[self.sample(1,7)])
            dump('retry000.json',r)
            (d/'changes.jsonl').write_text(''.join(json.dumps([i,.003,27,0,0])+'\n' for i in range(10)))
            test=c.load_parts(d)[0]
            self.assertEqual(test['selected'],'retry')
            self.assertEqual(test['primary_gaps'],[[0,10]])
            self.assertEqual(test['gaps'],[])
            self.assertTrue(test['needs_review'])
            dump('retry000.json',dict(r,end=11))
            with self.assertRaises(ValueError):c.load_parts(d)
            (d/'retry000.json').unlink()
            with self.assertRaises(ValueError):c.load_parts(d)
    def test_quiet_interval_and_local_event(self):
        r=c.mark(dict(self.parts[0],rows=[]),[[3,.0001,35,16,24]])
        self.assertEqual(r['gaps'],[[0,10]])
        self.assertEqual(r['review'][0]['tags'],['local'])
if __name__=='__main__':unittest.main()
