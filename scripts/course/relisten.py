from faster_whisper import WhisperModel
import numpy as np,json,sys
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from lesson_cues import load_parts
from follow_lesson import detail
work=Path(sys.argv[1])
parts=load_parts(work)
samples=np.memmap(work/'audio.f32',dtype='<f4',mode='r')
model=WhisperModel(sys.argv[2],device="cpu",compute_type="int8",cpu_threads=3,local_files_only=True)
for q in detail(work,dict(blocks=parts)):
    for x in q['review']:
        if 'peak_100ms_dbfs' not in x or x['start']<float(sys.argv[3]):continue
        a,b=x['start'],x['end']
        left=max(0,a-2)
        segs,_=model.transcribe(np.array(samples[int(left*16000):int((b+2)*16000)]),language="zh",beam_size=5,temperature=0,
                    word_timestamps=True,vad_filter=False,condition_on_previous_text=False)
        print(q['index'],a,b,x['peak_100ms_dbfs'],x['caption_hits'],[(round(s.start+left,1),s.text) for s in segs],flush=True)
