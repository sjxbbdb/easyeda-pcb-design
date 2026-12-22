from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts/course'))
from review_index import render
from choose_lesson import shortlist


class Index(unittest.TestCase):
    def setUp(self):
        self.data = dict(blocks=[dict(start=0,end=2033.6,flags=['retry'])])
        self.notes = dict(title='PCB <script>', author='a', scope='b', duration=2034,
                          url='https://www.bilibili.com/video/BV1Uo61BGEUv/?p=18',
                          sections=[dict(start=0,end=2033.6,checked=[0,101.3],title='标题',action='动作',judgement='核验')])

    def test_escaping(self):
        html=render(self.data,self.notes)
        self.assertIn('&lt;script&gt;',html)
        self.assertIn('p=18&amp;t=101',html)
        for u in ('javascript:x','https://www.bilibili.com/video/BV1Uo61BGEUv/?p=18&extra=12'):
            self.notes['url']=u
            with self.assertRaises(ValueError):render(self.data,self.notes)

    def test_review_points(self):
        for points in ([],[2033.6],[10,8],[-1],[True],[float('nan')],[10,10]):
            self.notes['sections'][0]['checked']=points
            with self.assertRaises(ValueError):render(self.data,self.notes)

    def test_incomplete(self):
        self.notes['duration']=2038
        with self.assertRaises(ValueError):render(self.data,self.notes)
        self.notes['duration']=2034
        self.notes['sections'][0]['judgement']=''
        with self.assertRaises(ValueError):render(self.data,self.notes)

    def test_episode_limits(self):
        a=dict(bvid='BV1Uo61BGEUv',owner='a',pages=[[i,i+1,s,'PCB布局'] for i,s in enumerate([1799,1800,3600,3601],1)])
        self.assertEqual([r['duration'] for r in shortlist({'1':a,'2':a})],[1800,3600])
        a['pages'].append([2,9,1890,'PCB布局'])
        with self.assertRaises(ValueError):shortlist({'a':a})
