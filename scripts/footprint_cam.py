"""Compare nominated footprints to EasyEDA metric films, in board-top XY (mm).
Read-only. Skips no unknown drill records. Does not establish DRC/DFM acceptance.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile, BadZipFile

import shapely as sh
from shapely import Point, Polygon, box
from copper_film import Film, parts
from board_data import need

ROUND = "%AMRoundRect*1,1,$1,$2,$3*1,1,$1,$4,$5*1,1,$1,0-$2,0-$3*1,1,$1,0-$4,0-$5*20,1,$1,$2,$3,$4,$5,0*20,1,$1,$4,$5,0-$2,0-$3,0*20,1,$1,0-$2,0-$3,0-$4,0-$5,0*20,1,$1,0-$4,0-$5,$2,$3,0*4,1,4,$2,$3,$4,$5,0-$2,0-$3,0-$4,0-$5,$2,$3,0*%"

def aperture(raw):
    """Expand only the exact known RoundRect macro, before strict film decoding."""
    if "%AMRoundRect" in raw:
        need(raw.count(ROUND)==1 and "PolygonMacro9700" not in raw, "未知或重名的圆角开窗宏")
        def sub(m):
            name="PolygonMacro9700"+m[1]
            w,x,y,u,v=map(float,m[2].split("X"))
            need(all(math.isfinite(k) for k in [w,x,y,u,v]) and 0<w<100,"无效圆角尺寸")
            g=Polygon([(x,y),(u,v),(-x,-y),(-u,-v)])
            need(g.is_valid and g.area>0, "无效开窗")
            co=list(g.buffer(w/2,quad_segs=64).exterior.coords)
            return "%AM"+name+"*4,1,"+str(len(co)-1)+","+",".join("%.7f"%t for p in co for t in p)+",0*%\n%ADD"+m[1]+name+"*%"
        raw=re.sub(r"%ADD(\d+)RoundRect,([^*]+)\*%",sub,raw.replace(ROUND+"\n",""))
    return Film(raw).copper

def drills(raw):
    """Return centre X/Y, width and total length. Only round holes and G85 slots."""
    need("METRIC,LZ,0000.00000" in raw and "\nG90" in raw and raw.strip().endswith("M30"),"钻孔单位或格式未知")
    tools={}; tool=None; result=[]
    for s in raw.splitlines():
        if not s or s.startswith(";") or s in {"METRIC,LZ,0000.00000","M48","%","G05","G90","M30"}:
            continue
        match=re.fullmatch(r"T(\d+)C([\d.]+)",s)
        if match:
            d=float(match[2])
            need(0<d<100 and match[1] not in tools,"钻头编号或直径无效")
            tools[match[1]]=d
        elif re.fullmatch(r"T\d+",s):
            tool=tools[s[1:]]
        else:
            xy=r"X(-?\d+\.\d+)Y(-?\d+\.\d+)"
            m=re.fullmatch(xy+"(?:G85"+xy+")?",s)
            need(m and tool is not None,"未知钻孔指令 "+s[:60])
            a,b=map(float,m.groups()[:2])
            c,d=map(float,m.groups()[2:]) if m[3] is not None else (a,b)
            result.append([(a+c)/2,(b+d)/2,tool,tool+math.hypot(c-a,d-b),abs(c-a),abs(d-b)])
    return result

def within(vals,refs,tol):
    return len(vals)==len(refs) and all(math.isfinite(x) and abs(x-y)<=tol for x,y in zip(vals,refs))

def nominal_copper(copper,unplated):
    """Keep the raw geometry available. Only identify isolated round flashes at
    drill centres whose entire nominal copper is consumed by the matching drill.
    No offset, large, intersecting or slotted land is exempted from clearance.
    """
    remnants=[];identified=[]
    for part in parts(copper):
        x0,y0,x1,y1=part.bounds
        matches=[hole for hole in unplated if hole[2]==hole[3] and
                 within([(x0+x1)/2,(y0+y1)/2,x1-x0,y1-y0],hole[:4],.00002)]
        if len(matches)==1 and not part.interiors:
            x,y,d=matches[0][:3]
            disk=Point(x,y).buffer(d/2,quad_segs=64)
            if part.hausdorff_distance(disk)<.00002 and part.symmetric_difference(disk).area<.00002:
                identified.append([x,y,d])
                continue
        remnants.append(part)
    return sh.union_all(remnants),identified

def evaluate(region,films,drill):
    need(set(region)<=set("ref side box_mm tolerance_mm holes_mm paste_count copper_count silk_gap_mm npth_gap_mm".split()),"未知检查字段")
    ref=region["ref"];b=region["box_mm"];tol=region["tolerance_mm"]
    need(len(b)==4 and all(math.isfinite(q)for q in b) and b[0]<b[2] and b[1]<b[3] and 0<tol<1,"检查区域或公差非法")
    min_gap=region.get("npth_gap_mm")
    if min_gap is not None:
        holes=region.get("holes_mm",{}).get("NPTH")
        need(math.isfinite(min_gap) and min_gap>=0 and holes and all(len(h)==6 and h[2]==h[3] and h[2]>0 and h[4:]==[0,0] for h in holes),"净距检查只支持指定的 NPTH 圆孔")
    need(math.isfinite(region.get("silk_gap_mm",0)) and region.get("silk_gap_mm",0)>=0,"无效丝印间距")
    w=box(*b)
    exposed=films["mask"].intersection(w)
    silk=films["silk"].intersection(w)
    need(not exposed.is_empty,"检查框内无阻焊开窗 "+ref)
    collision=exposed.intersection(silk)
    gap=None if silk.is_empty else silk.distance(exposed)
    misses=[]
    if not collision.is_empty or gap is not None and gap<region.get("silk_gap_mm",0):
        misses.append("silk-vs-mask")
    out=dict(ref=ref,side=region["side"],silk_overlap_mm2=collision.area,silk_gap_mm=gap,issues=misses)
    films=dict(films)
    out["raw_copper_count"]=len(parts(films["copper"]&w))
    if region.get("holes_mm",{}).get("NPTH"):
        punched,disks=nominal_copper(films["copper"],drill["NPTH"])
        out["coincident_npth_flashes_mm"]=[p for p in disks if w.covers(Point(*p[:2]))]
        out["hole_model"]="nominal, no drill-offset allowance"
        films["copper"]=punched
    for name in ("paste","copper"):
        shapes=parts(films[name].intersection(w))
        out[name+"_count"]=len(shapes)
        out[name+"_boxes_mm"]=[list(z.bounds)for z in shapes]
        if name+"_count" in region and len(shapes)!=region[name+"_count"]:
            misses.append(name+"-count")
    out["drills"]=[]
    for kind,expected in region.get("holes_mm",{}).items():
        need(kind in ("NPTH","PTH"),"钻孔类型无效")
        got=[p for p in drill[kind] if w.covers(Point(*p[:2]))]
        seen=set()
        for spec in expected:
            need(len(spec)==6 and w.covers(Point(*spec[:2])),"孔中心或槽方向定义不完整")
            choices=[k for k,p in enumerate(got) if within(p,spec,tol)]
            if len(choices)!=1 or choices[0] in seen:
                misses.append(kind+"-hole-or-slot")
            else:
                seen.add(choices[0])
        if len(seen)!=len(got):
            misses.append(kind+"-extra")
        for p in got:
            record=dict(type=kind,mm=p)
            if kind=="NPTH" and p[2]==p[3]:
                need(not films["copper"].is_empty,"无剩余外层铜，无法测量孔边净距")
                record["outer_copper_gap_mm"]=Point(*p[:2]).distance(films["copper"])-p[2]/2
                if min_gap is not None and record["outer_copper_gap_mm"] < min_gap:
                    misses.append("NPTH-copper-gap")
            out["drills"].append(record)
    return out

def check(zpath,requests):
    need(isinstance(requests,list) and requests and len({r["ref"] for r in requests})==len(requests),"空检查表或位号重复")
    groups={}
    with ZipFile(zpath) as z:
        need(len(z.namelist())==len(set(z.namelist())),"压缩包文件重名")
        def read(name):
            need(z.getinfo(name).file_size<128*1024**2,"文件过大")
            return z.read(name).decode("utf-8-sig")
        dr={n:drills(read("Drill_"+n+"_Through.DRL"))for n in {h for r in requests for h in r.get("holes_mm",{})}}
        for side in {r["side"] for r in requests}:
            need(side in ("Top","Bottom"),"仅支持两外层")
            groups[side]={}
            for k,token,ending in [("mask","SolderMask","S"),("silk","Silkscreen","O"),("copper","","L"),("paste","PasteMask","P")]:
                groups[side][k]=aperture(read("Gerber_"+side+token+"Layer.G"+side[0]+ending))
    measurements=[evaluate(r,groups[r["side"]],dr) for r in requests]
    return dict(archive_sha256=hashlib.sha256(Path(zpath).read_bytes()).hexdigest(),measurements=measurements,
                scope="Only nominated outer layer windows and requested drill files. No board release.",passed=not any(v["issues"]for v in measurements))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("checks",type=Path)
    a=p.parse_args()
    try:
        report=check(a.archive,json.loads(a.checks.read_text(encoding="utf-8-sig")))
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,BadZipFile,OSError,sh.errors.GEOSException) as exc:
        p.exit(2,str(exc)+"\n")
    print(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
    raise SystemExit(0 if report["passed"] else 1)
