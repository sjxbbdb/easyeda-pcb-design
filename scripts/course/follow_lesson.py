"""Offline only. Read permitted local media. --out must be a new private directory.
Keep generated timestamps, text and frames local. No network playback or EDA changes.
"""
import argparse,hashlib,json,math,os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from lesson_cues import evaluate

def digest(file):
    h=hashlib.sha256()
    with file.open("rb") as stream:
        for b in iter(lambda:stream.read(1<<20),b""):h.update(b)
    return h.hexdigest()

def detail(work,report):
    """Produce one local review queue, retaining both interpretations."""
    import numpy as np
    audio=np.memmap(work/'audio.f32',dtype='<f4',mode='r')
    captions=work/'captions.jsonl'
    cap=[json.loads(line) for line in captions.read_text().splitlines()] if captions.exists() else []
    queue=[]
    for row in report['blocks']:
        i=row['index']
        first=json.loads((work/f'part{i:03d}.json').read_text())
        second=json.loads((work/f'retry{i:03d}.json').read_text())
        tasks=[]
        for a,b in row['gaps']:
            y=audio[round(16000*a):round(16000*b)]
            peak=max((float(np.sqrt(np.mean(y[k:k+1600]**2))) for k in range(0,len(y),1600)),default=0)
            tasks.append(dict(start=a,end=b,peak_100ms_dbfs=round(20*math.log10(max(1e-8,peak)),1),
                         caption_hits=sum(1 for t,text in cap if a<=t<=b and text),at=round((a+b)/2,3),tags=['speech_gap']))
        proposals=tasks+row['review']
        if row['second_review'] and row['second_flags']:
            proposals.extend(p for p in row['second_review'] if all(abs(p['at']-q['at'])>2 for q in proposals))
        cues=[]
        for p in sorted(proposals,key=lambda x:x['at']):
            t=p['at']
            def nearby(data):
                return ''.join(s['text'] for s in data.get('rows',[]) if s['start']<=t+3 and s['end']>=t-3)
            cues.append(dict(**p,primary=nearby(first),retry=nearby(second),caption=[items for sec,items in cap if items and abs(sec-t)<1.5],
                       inspect=[round(max(0,t-3),3),t,round(min(report['blocks'][-1]['end']-.05,t+3),3)]))
        queue.append(dict(index=i,flags=row['flags'],retry_flags=row['second_flags'],review=cues))
    return queue

def frames(source,work,queue):
    import av
    dest=work/'frames';dest.mkdir(exist_ok=False)
    targets=sorted(set(t for q in queue for r in q['review'] for t in r['inspect']))
    pairs=[]; i=0
    with av.open(str(source)) as movie:
        for frame in movie.decode(video=0):
            while i<len(targets) and frame.time>=targets[i]:
                name=f"{round(frame.time*1000):09d}.jpg"
                frame.to_image().save(dest/name,quality=93)
                pairs.append([targets[i],frame.time,name]);i+=1
            if i==len(targets):break
    return dict(found=pairs,missing=targets[i:])

def main():
    from lesson_decode import decode,dump
    from lesson_asr import asr
    from lesson_retry import process
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','model','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--expected',type=float,required=True)
    p.add_argument('--seconds',type=int,default=120)
    p.add_argument('--prompt',default='')
    p.add_argument('--ocr',nargs=2,type=float,metavar=('TOP','BOTTOM'))
    p.add_argument('--frames',action='store_true')
    o=p.parse_args()
    if not (o.source.is_file() and o.model.is_dir() and math.isfinite(o.expected) and o.expected>0 and 30<=o.seconds<=600):
        p.error('check local paths, duration and block length')
    work=o.out
    work.mkdir(parents=True,exist_ok=False,mode=0o700)
    run=dict(sha256=digest(o.source),duration=o.expected,chunk_s=o.seconds,ocr=o.ocr,
             prompt_sha256=hashlib.sha256(o.prompt.encode()).hexdigest(),
             model={p.name:digest(p) for p in o.model.iterdir() if p.is_file()})
    dump(work/'inputs.json',run)
    decode(o.source,work)
    asr(work,o.model,o.seconds,o.prompt)
    process(work,o.model)
    if o.ocr:
        from lesson_subtitles import extract
        extract(o.source,work,None,*o.ocr)
    report=evaluate(work,o.expected)
    queue=detail(work,report)
    dump(work/'review-private.json',queue)
    if o.frames:dump(work/'frames-private.json',frames(o.source,work,queue))
    if digest(o.source)!=run['sha256']:raise ValueError('source changed')
    dump(work/'timeline.json',report)
    print(f"{len(queue)} windows. Timeline checked. Review speech, actions, sources and outcomes separately.")
if __name__=='__main__':main()
