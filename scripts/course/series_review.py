"""Validate a frozen ordered playlist against observations. No access to media or credentials."""
from pathlib import Path
import argparse
import math
import json
import sys


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def numeric(v):
    need(type(v) in (int, float) and math.isfinite(v) and v >= 0, "invalid time")
    return v


def phrase(v):
    need(isinstance(v,str) and v.strip() and v == v.strip(), "missing identifier or note")
    return v


def validate(plan, receipts):
    need(isinstance(plan,list) and plan and isinstance(receipts,list) and
         len(plan)==len(receipts),"missing or additional items")
    ids, codes, urls = set(), set(), set()
    count, seconds, anchors, gaps = 0, 0, 0, 0
    for expected, found in zip(plan, receipts):
        need(isinstance(expected,dict) and isinstance(found,dict),"invalid record")
        code=phrase(expected["code"])
        cid=phrase(expected["cid"])
        link=phrase(expected["url"])
        sec=numeric(expected["seconds"])
        need(cid not in ids and code not in codes and link not in urls and sec>0, code+" duplicate or empty")
        codes.add(code)
        ids.add(cid)
        urls.add(link)
        need((code,cid,link,sec)==(found["code"],found["cid"],found["url"],numeric(found["expected"])),
             code+" identity, order or duration changed")
        need(type(expected["revisit"]) is bool,code+" revisit flag")
        if not expected["revisit"]:
            count+=1
            seconds+=sec
        for key,limit in (("audio",.05),("video",1)):
            track=found[key]
            start=numeric(track["first"])
            end=numeric(track["end"])
            gap=numeric(track["largest_step"])
            need(type(track["frames"]) is int and track["frames"]>1 and 0<gap<=limit
                 and start<=1 and start<end and abs(end-sec)<=1.5,code+" check "+key+" coverage")
        notes=found["points"]
        need(isinstance(notes,list) and notes, code+" no review")
        prev=-1
        for point in notes:
            t=numeric(point["time"])
            need(prev<t<sec,code+" anchor out of order or out of range")
            phrase(point["action"])
            prev=t
            anchors+=1
        for key in ("lesson","verification"):
            phrase(found[key])
        intervals=found["ocr"]["gaps"]
        reviewed=found["gap_frames"]
        need(isinstance(intervals,list) and isinstance(reviewed,list) and
             len(intervals)==len(reviewed),code+" incomplete OCR gap check")
        prev=0
        for (a,b),times in zip(intervals,reviewed):
            need(prev<=numeric(a)<numeric(b)<=sec and isinstance(times,list) and times,
                 code+" bad gap")
            last=a
            for t in times:
                need(last<numeric(t)<b,code+" wrong frame")
                last=t
            prev=b
            gaps+=1
    return dict(items=len(plan),new=count,reviewed_again=len(plan)-count,
                new_seconds=seconds,anchors=anchors,gaps_with_frames=gaps)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("receipts",type=Path)
    a=p.parse_args()
    try:
        print(json.dumps(validate(*[json.loads(v.read_text(encoding="utf8"))
                                    for v in (a.plan,a.receipts)]),ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
        print("incomplete or inconsistent: "+str(exc),file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
