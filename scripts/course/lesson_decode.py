"""Process local, permitted footage at presentation timestamps. No network and no EDA actions.
Outputs a transient PCM stream, monochrome change metrics, and coverage summary.
--live-status accepts a local growing WebM with a recorder .state.stopped receipt.
"""
from pathlib import Path
import argparse,json,time,sys
import av
import numpy as np

def dump(p,value):
    t=p.with_suffix(p.suffix+".tmp")
    t.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False))
    t.replace(p)

class Follow:
    def __init__(self,source,status):
        self.file=source.open("rb"); self.status=status
    def read(self,n):
        start=time.monotonic()
        while True:
            b=self.file.read(n)
            if b:return b
            info=json.loads(self.status.read_text())
            if info["state"]["stopped"] and self.file.tell()>=info["bytes"]:return b""
            if info["state"]["fail"] or time.monotonic()-start>150:raise RuntimeError("interrupted playback")
            time.sleep(.5)
    def readable(self):return True

def decode(source,out,status=None):
    out.mkdir(exist_ok=True,parents=True)
    src=Follow(source,status) if status else str(source)
    f=av.open(src,format="webm" if status else None)
    if not (len(f.streams.video)==1 and len(f.streams.audio)==1):raise ValueError("one video and one audio track required")
    a=f.streams.audio[0]; v=f.streams.video[0]
    rs=av.AudioResampler(format="fltp",layout="mono",rate=16000)
    last_v=None; first_v=None; prev=None; n=0; i=0; max_v=0; next_a=None; first_a=None; max_a=0
    checkpoint=0; n_samples=0; gaps=[]; last_tick=-1
    def summary(done):
        return dict(done=done,frames=n,audio_frames=i,audio_s=round(n_samples/16000,5),first_video=first_v,
                    last_video=last_v,first_audio=first_a,last_audio=next_a,max_video_gap_s=round(max_v,5),
                    max_audio_gap_s=round(max_a,5),gaps=gaps)
    with (out/"audio.f32").open('wb') as pcm,(out/"changes.jsonl").open("w") as metrics:
        for packet in f.demux(v,a):
            for fr in packet.decode():
                pt=fr.time
                if pt is None:raise ValueError("missing presentation time")
                if isinstance(fr,av.AudioFrame):
                    if next_a is None:first_a=pt
                    else:
                        jump=pt-next_a
                        max_a=max(max_a,abs(jump))
                        if abs(jump)>.05:gaps.append(["a",round(pt,4),round(jump,4)])
                    next_a=pt+fr.samples/fr.sample_rate
                    i+=1
                    for o in rs.resample(fr):
                        arr=o.to_ndarray().astype('<f4',copy=False)
                        pcm.write(arr.tobytes());n_samples+=arr.size
                else:
                    if last_v is None:first_v=pt
                    else:
                        max_v=max(max_v,pt-last_v)
                        if pt-last_v>1 or pt<last_v:gaps.append(["v",round(pt,4),round(pt-last_v,4)])
                    last_v=pt;n+=1
                    if pt-last_tick>=.23:
                        pic=fr.to_ndarray(format='gray')
                        if prev is not None:
                            mask=np.abs(np.subtract(pic,prev,dtype=np.int16))>28
                            h,w=mask.shape
                            tiles=np.pad(mask,((0,-h%8),(0,-w%8))).reshape((h+7)//8,8,(w+7)//8,8).sum(axis=(1,3))
                            y,x=np.unravel_index(int(tiles.argmax()),tiles.shape)
                            metrics.write(json.dumps([round(pt,3),round(float(mask.mean()),6),int(tiles[y,x]),8*int(x),8*int(y)])+"\n")
                        prev=pic;last_tick=pt
                if pt>=checkpoint:
                    metrics.flush();pcm.flush();dump(out/"decode.json",summary(False))
                    checkpoint=pt+5
        for o in rs.resample(None):
            arr=o.to_ndarray().astype('<f4',copy=False);pcm.write(arr.tobytes());n_samples+=arr.size
    f.close()
    if src is not None and status:src.file.close()
    if not n_samples or not n:raise ValueError("empty input")
    dump(out/"decode.json",summary(True))
    print(summary(True))
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path);p.add_argument('out',type=Path);p.add_argument('--live-status',type=Path)
    args=p.parse_args();decode(args.source,args.out,args.live_status)
