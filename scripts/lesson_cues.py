"""Derive speech, scene and local-control review points. No media or text in output."""
from pathlib import Path

import json,math,argparse,re

patterns={
"intent":r"尽量|为什么|影响|必须|原因|最好|小心|注意|容易|不能|避免|原则|优先|关键|建议|干扰|环路|回路|发热|噪声|距离|靠近|大电流",
"action":r"这样|这里|这个位置|这边|点击|勾选|设置|选中|切换|新增|右键|画一个|快捷键|拉过来|放到|挪到|旋转|对齐|删除|撤销|隐藏",
"check":r"报错|检查|不行|错误|警告|有问题|规则|冲突|安全间距|DRC|没有连|重建|漏掉|短路|飞线",
"topic":r"电感|肖特基|二极管|反馈|电容|芯片|封装|焊盘|铺铜|地线|信号线|输入|输出|丝印|定位孔|过孔|走线|布线|板框|电源|网格|开关节点"
}
def finite(x):
    return type(x) in (int,float) and math.isfinite(x)
def mark(part,metrics):
    start,end=part['start'],part['end']
    if not finite(start) or not finite(end) or not 0<=start<end:raise ValueError('bad window')
    events=[]
    speech=part["rows"]
    previous=-1
    for r in speech:
        if not all(finite(r[k]) for k in ('start','end','logprob')) or not (max(previous,start-2.5)<=r["start"]<=r["end"]<=end+2.5):
            raise ValueError('nonmonotonic ASR')
        previous=r['end']
        if not r.get("text","").strip() or not r.get('words'):
            raise ValueError('empty transcription')
        for a,b,word,prob in r["words"]:
            if not (finite(a) and finite(b) and finite(prob) and a<=b and 0<=prob<=1 and start-.001<=(a+b)/2<end+.001):
                raise ValueError("word outside its block")
        if r['start']!=r['words'][0][0] or r['end']!=r['words'][-1][1]:
            raise ValueError('segment timestamp mismatch')
        middle=min(end,max(start,(r['start']+r['end'])/2))
        labels=[k for k,pattern in patterns.items() if re.search(pattern,r["text"],re.I)]
        if r["logprob"]<-.65:labels.append("uncertain")
        if labels:events.append([middle,labels])
    for t,d,peak,x,y in metrics:
        if not start<=t<end:continue
        if not (0<=d<=1 and 0<=peak<=64):raise ValueError("invalid pixel change")
        if d>=.09:events.append([t,["scene"]])
        if d<.008 and peak>=18:events.append([t,["local"]])
    ranked=[]
    for i in range(int((end-start-1e-7)//5)+1):
        a=start+i*5;b=min(end,a+5)
        near=[(t,k) for t,k in events if a<=t<b]
        if not near:continue
        kinds=set(q for _,keys in near for q in keys)
        priority={"intent":5,"action":3,"scene":4,"local":2,"check":6,"uncertain":2,"topic":2}
        points=sum(priority[k] for k in kinds)
        if "local" in kinds and "action" in kinds:points+=2
        t,keys=max(near,key=lambda e:sum(priority[q] for q in e[1]))
        ranked.append(dict(at=round(t,3),tags=sorted(kinds),score=points))
    proposed=[]
    for r in sorted(ranked,key=lambda q:-q['score']):
        if len(proposed)>=math.ceil((end-start)/30):break
        if all(abs(r['at']-p['at'])>=12 for p in proposed):proposed.append(r)
    if not proposed:proposed=[dict(at=round((start+end)/2,3),tags=["overview"],score=0)]
    gaps=[]
    last=start
    for r in speech:
        if r["start"]-last>6:gaps.append([round(last,3),round(r["start"],3)])
        last=max(last,r["end"])
    if end-last>6:gaps.append([round(last,3),round(end,3)])
    return dict(index=part['index'],start=start,end=end,rows=len(speech),review=sorted(proposed,key=lambda r:r["at"]),gaps=gaps,ranked=ranked)


def check(parts,summary,expected):
    """Verify PTS coverage and the ASR work windows. This never confirms speech accuracy."""
    if summary.get('done') is not True or not parts:
        raise ValueError('decode incomplete')
    numbers=[expected]+[summary[k] for k in ('first_audio','first_video','last_audio','last_video','audio_s','max_audio_gap_s','max_video_gap_s')]
    if not all(finite(x) for x in numbers) or expected<=0 or summary['audio_s']<=0:
        raise ValueError('bad timeline number')
    if not all(type(summary[k]) is int and summary[k]>0 for k in ('frames','audio_frames')):
        raise ValueError('empty stream')
    if (summary['gaps']!=[] or not 0<=summary['max_video_gap_s']<=1 or not 0<=summary['max_audio_gap_s']<=.05 or
        max(abs(summary["last_video"]-expected),abs(summary["audio_s"]-expected),
            abs(summary['last_audio']-summary['audio_s']),abs(summary['first_video']),abs(summary['first_audio']))>min(1.5,expected*.03)):
        raise ValueError('PTS anomaly: review thresholds and input before proceeding')
    high=0
    for i,part in enumerate(parts):
        if (type(part['index']) is not int or part["index"]!=i or
            not all(finite(part[k]) for k in ('start','end')) or
            abs(part["start"]-high)>.002 or part["end"]<=part["start"]):
            raise ValueError('block gap or overlap')
        high=part["end"]
    if abs(high-summary["audio_s"])>.002:raise ValueError("missing last block")
    if not any(p["rows"] for p in parts):raise ValueError("no speech detected: check input")
    return True

def load_parts(work):
    """Use retry to propose additional reviews while preserving both readings."""
    work=Path(work)
    files=sorted(work.glob("part*.json"))
    if sorted(p.name for p in work.glob('retry*.json'))!=[p.name.replace('part','retry',1) for p in files]:
        raise ValueError('unpaired passes')
    metrics=[json.loads(line) for line in (work/"changes.jsonl").read_text().splitlines() if line.strip()]
    prev=-1
    for t,d,peak,x,y in metrics:
        if (not all(finite(k) for k in (t,d,peak,x,y)) or not prev<t or not 0<=d<=1
            or not 0<=peak<=64 or min(x,y)<0):raise ValueError('bad frame metrics')
        prev=t
    parts=[]
    for i,f in enumerate(files):
        p=json.loads(f.read_text())
        r=json.loads((work/f'retry{i:03d}.json').read_text())
        if (f.name!=f'part{i:03d}.json' or r["original_rows"]!=len(p['rows'])
            or any(p[k]!=r[k] for k in ('index','start','end'))
            or bool(r.get('reasons'))!=('rows' in r)):
            raise ValueError("inconsistent retry")
        base=mark(p,metrics)
        retry=mark({**p,'rows':r['rows']},metrics) if 'rows' in r else None
        use=retry is not None and bool(retry['rows']) and not r['retry_flags']
        pick=retry if use else base
        pick.update(primary_gaps=base['gaps'],primary_rows=base['rows'],flags=r['reasons'],
                    second_gaps=retry['gaps'] if retry else None,second_flags=r.get('retry_flags'),
                    second_review=retry['review'] if retry else None,primary_review=base['review'],
                    selected='retry' if use else 'primary',needs_review=True)
        pts=[a[0] for a in metrics if p['start']<=a[0]<p['end']]
        interval=[p['start'],*pts,p['end']]
        if max(y-x for x,y in zip(interval,interval[1:]))>1.5:raise ValueError('scene data missing')
        parts.append(pick)
    return parts

def evaluate(work,expected):
    rows=load_parts(work)
    check(rows,json.loads((Path(work)/'decode.json').read_text()),expected)
    return dict(coverage='timeline_only',review_required=True,blocks=rows)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work",type=Path);cli.add_argument("--expected",type=float,required=True)
    args=cli.parse_args()
    print(json.dumps(evaluate(args.work,args.expected),indent=2,allow_nan=False))
