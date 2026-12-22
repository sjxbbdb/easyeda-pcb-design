"""Local segmented ASR. Keeps word timing, overlaps and low-confidence sections for review."""
from pathlib import Path
import argparse,json,os,sys,time,math
import numpy as np
from faster_whisper import WhisperModel
from lesson_decode import dump

def asr(work,model,seconds,prompt):
    if not 30<=seconds<=600:raise ValueError("block size out of range")
    m=WhisperModel(str(model),device="cpu",compute_type="int8",cpu_threads=4,local_files_only=True)
    start=0.; idx=0; waited=time.monotonic()
    while True:
        s=json.loads((work/'decode.json').read_text())
        end=min(start+seconds,s['audio_s'])
        if not s['done'] and end+3>s['audio_s']:
            if time.monotonic()-waited>seconds+210:raise TimeoutError('decoder stopped')
            time.sleep(3)
            continue
        if end<=start:break
        left=max(start-2.5,0)
        right=min(end+2.5,s['audio_s'])
        result=work/('part%03d.json'%idx)
        with (work/'audio.f32').open('rb') as f:
            f.seek(round(16000*left)*4)
            samples=np.fromfile(f,dtype='<f4',count=round(16000*(right-left)))
        if abs(len(samples)/16000-(right-left))>.002:raise ValueError('incomplete audio')
        st=time.monotonic();rows=[]
        segs,inf=m.transcribe(samples,language='zh',beam_size=5,temperature=0,
                            initial_prompt=prompt or None,condition_on_previous_text=False,
                            word_timestamps=True,vad_filter=True,vad_parameters={"min_silence_duration_ms":600})
        for seg in segs:
            words=[]
            for w in seg.words:
                mid=left+(w.start+w.end)/2
                if start<=mid<end:
                    words.append([round(w.start+left,3),round(w.end+left,3),w.word,round(w.probability,3)])
            if not words:continue
            rows.append(dict(start=words[0][0],end=words[-1][1],text=''.join(w[2] for w in words),logprob=round(seg.avg_logprob,4),words=words))
        result_data=dict(index=idx,start=start,end=end,window=[left,right],elapsed=round(time.monotonic()-st,2),rows=rows)
        dump(result,result_data)
        print(idx,start,end,len(rows),sum(len(r["text"]) for r in rows),result_data["elapsed"],flush=True)
        idx+=1;start=end;waited=time.monotonic()
        if s['done'] and end>=s['audio_s']:break

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('work',type=Path);p.add_argument('model',type=Path)
    p.add_argument('--seconds',type=int,default=120);p.add_argument('--prompt',default="")
    args=p.parse_args()
    asr(args.work,args.model,args.seconds,args.prompt)
