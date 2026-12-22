"""Local second pass for flagged blocks. Keep the originals and all retries separate."""
from pathlib import Path
from lesson_decode import dump
from faster_whisper import WhisperModel
from collections import Counter
import numpy as np,time,json,re,argparse,math
def flags(rows,start,end):
    issues=set()
    last=start
    for r in rows:
        text=re.sub(r"\W","",r["text"]).lower()
        if any(n>=4 for n in Counter(text[i:i+9] for i in range(len(text)-8)).values()):issues.add("repeat")
        if r['logprob']<-.65:issues.add("uncertain")
        if r['end']-r['start']>21:issues.add("long_sentence")
        if r['start']-last>10:issues.add("silence_or_missing")
        last=max(last,r['end'])
    if end-last>10:issues.add("silence_or_missing")
    return sorted(issues)

def process(work,model,live=False):
    engine=None;index=0;waited=time.monotonic()
    while True:
        file=work/('part%03d.json'%index)
        if not file.is_file():
            if not live:break
            if time.monotonic()-waited>540:raise TimeoutError('no more speech blocks')
            time.sleep(3);continue
        raw=json.loads(file.read_text())
        idx,start,end=raw['index'],raw['start'],raw['end']
        reasons=flags(raw['rows'],start,end)
        evidence=dict(index=idx,reasons=reasons,original_rows=len(raw['rows']),start=start,end=end)
        if reasons:
            if engine is None:
                engine=WhisperModel(str(model),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
            left,right=raw["window"]
            with (work/'audio.f32').open('rb') as f:
                f.seek(round(left*16000)*4)
                samples=np.fromfile(f,dtype='<f4',count=round((right-left)*16000))
            rows=[]
            segs,_=engine.transcribe(samples,language="zh",beam_size=3,temperature=0,
                         word_timestamps=True,vad_filter=False,condition_on_previous_text=False)
            for seg in segs:
                words=[[round(w.start+left,3),round(w.end+left,3),w.word,round(w.probability,3)]
                       for w in seg.words if start<=left+(w.start+w.end)/2<end]
                if words:rows.append(dict(start=words[0][0],end=words[-1][1],words=words,
                                          logprob=round(seg.avg_logprob,4),text="".join(w[2] for w in words)))
            evidence.update(rows=rows,retry_flags=flags(rows,start,end))
        dump(work/('retry%03d.json'%idx),evidence)
        print(idx,reasons,evidence.get("retry_flags"),flush=True)
        status=json.loads((work/"decode.json").read_text())
        if status['done'] and end>=status['audio_s']-.002:break
        index+=1;waited=time.monotonic()
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('work',type=Path);p.add_argument('model',type=Path)
    p.add_argument('--live',action='store_true');opt=p.parse_args()
    process(opt.work,opt.model,opt.live)
