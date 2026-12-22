"""Local burned-in captions for lectures. Set --top/--bottom from a checked frame.
Keep detected text as supporting evidence; labels behind captions can contaminate OCR.
"""
from pathlib import Path
import json,argparse,av,cv2
from rapidocr_onnxruntime import RapidOCR
from lesson_decode import Follow

def extract(source,work,status=None,top=.815,bottom=.925):
    if not 0<=top<bottom<=1:raise ValueError("invalid band")
    work.mkdir(exist_ok=True,parents=True)
    file=Follow(source,status) if status else str(source)
    engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
    last=-5
    with av.open(file,format="webm" if status else None) as c, (work/'captions.jsonl').open('w') as log:
        for fr in c.decode(video=0):
            if fr.time-last<.90: continue
            last=float(fr.time)
            h,w=fr.height,fr.width
            img=fr.to_ndarray(format='bgr24')[round(h*top):round(h*bottom)]
            img=cv2.resize(img,None,fx=2,fy=2)
            rows=engine(img,use_cls=False)[0] or []
            keep=[]
            for box,text,conf in rows:
                xs,ys=zip(*box)
                if (max(ys)-min(ys)>=.34*img.shape[0] and min(xs)<img.shape[1]*.69 and max(xs)>img.shape[1]*.31 and conf>.6):
                    keep.append([text,round(conf,3)])
            log.write(json.dumps([round(last,3),keep],ensure_ascii=False)+"\n")
            log.flush()
    print("last timestamp",last)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("work",type=Path)
    p.add_argument("--live-status",type=Path);p.add_argument("--top",type=float,default=.815);p.add_argument("--bottom",type=float,default=.925)
    opt=p.parse_args()
    extract(opt.source,opt.work,opt.live_status,opt.top,opt.bottom)
