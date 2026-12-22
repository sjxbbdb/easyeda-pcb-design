"""Test ordered via centre windows on one axis with optional straight crossings in the gaps.
Metric, single row, static obstacles already reflected in the input centre windows.
"""
from pathlib import Path
import argparse
import json
import math


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def num(x, positive=False):
    require(type(x) in (float,int) and math.isfinite(x) and (not positive or x>0), "invalid dimension")
    return x


def solve(doc):
    fields={"copper_gap","drill_gap","track_gap","cross_gap","vias","crossings"}
    require(type(doc) is dict and set(doc)==fields,"missing or unexpected field")
    c,h,t,k=[num(doc[q],True) for q in ("copper_gap","drill_gap","track_gap","cross_gap")]
    via,roads=doc["vias"],doc["crossings"]
    require(type(via) is list and len(via)>=2 and type(roads) is list
            and len(roads)==len(via)-1, "supply one width list for every gap")
    names=set()
    for v in via:
        require(type(v) is dict and set(v)=={"id","min","max","outer","hole"}, "bad via definition")
        ident=v["id"]
        require(type(ident) is str and ident.strip() and ident not in names,"duplicate or empty via id")
        names.add(ident)
        require(num(v["hole"],True)<num(v["outer"],True) and num(v["min"])<=num(v["max"]),
                "invalid via diameter or inverted limits")
    gaps=[]
    for left,right,ws in zip(via,via[1:],roads):
        require(type(ws) is list,"crossing widths must form a list")
        edge=c
        if ws:
            edge=max(c,2*k+sum(num(x,True) for x in ws)+(len(ws)-1)*t)
        cu=(left["outer"]+right["outer"])/2+edge
        hole=(left["hole"]+right["hole"])/2+h
        gaps.append(max(cu,hole))
    low=[v["min"] for v in via]
    high=[v["max"] for v in via]
    for i,g in enumerate(gaps):
        low[i+1]=max(low[i+1],low[i]+g)
    for i in range(len(gaps)-1,-1,-1):
        high[i]=min(high[i],high[i+1]-gaps[i])
    bad=[via[i]["id"] for i in range(len(via)) if low[i]>high[i]+1e-10]
    return dict(feasible=not bad,conflicting_ids=bad,minimum_pitch_mm=gaps,
                windows=[dict(id=v["id"],left_mm=a,right_mm=b,slack_mm=b-a,
                              trial_mm=(a+b)/2 if not bad else None)
                         for v,a,b in zip(via,low,high)],
                scope="Collinear metric discs and perpendicular straight tracks on one face. Check actual obstacles, routing, radii, copper, drill and native DRC separately.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    result=solve(json.loads(cli.parse_args().input.read_text(encoding="utf-8-sig")))
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit(int(not result["feasible"]))
