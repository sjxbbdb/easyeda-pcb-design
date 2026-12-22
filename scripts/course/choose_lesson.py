"""Filter a local list of public episodes. No requests or player automation."""
import argparse,json,re
from pathlib import Path
def shortlist(data):
    hits={}
    for record in data.values():
        bv=record['bvid']
        if not re.fullmatch(r'BV[A-Za-z0-9]{10}',bv):raise ValueError('bad video id')
        for part,cid,duration,name in record['pages']:
            if not all(type(x) is int and x>0 for x in (part,cid,duration)):raise ValueError("bad episode metadata")
            if not 1800<=duration<=3600:continue
            if not re.search(r"PCB|布局|布线|实战",name,re.I):continue
            level=sum(weight for token,weight in [('PCB',2),('布局',3),('布线',3),('实战',2),('实操',2),('模块',1),('设计',1)] if token in name.upper())
            row=dict(bvid=bv,part=part,cid=cid,duration=duration,owner=record['owner'],title=name,
                     points=level,url=f"https://www.bilibili.com/video/{bv}/?p={part}")
            if (bv,part) in hits and hits[bv,part]!=row:raise ValueError('conflicting episode metadata')
            hits[bv,part]=row
    return sorted(hits.values(),key=lambda x:(-x['points'],x['duration'],x['cid']))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('metadata',type=Path)
    args=p.parse_args()
    print(json.dumps(shortlist(json.loads(args.metadata.read_text(encoding='utf-8'))),ensure_ascii=False,indent=2))
