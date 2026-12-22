"""Read-only two-layer lab check. Compare native references with saved tracks, pads, vias and plotted teardrops."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile, BadZipFile

import shapely as sh
from board_data import documents, need, MM, number
from shapely import Polygon
from copper_film import Film
from lab_copper import identity
from route_cam import teardrops


def polygon_from_path(path):
    """Closed line and signed circular-arc paths. Units converted to millimetres."""
    need(isinstance(path,list) and 6<=len(path)<=512 and path[:2]==path[-2:], "open or unknown path")
    def vertex(i):
        return number(path[i]) * MM, number(path[i + 1]) * MM

    points = [vertex(0)]
    i = 2
    op = None
    while i < len(path):
        if isinstance(path[i], str):
            op = path[i]
            i += 1
        if op == "L":
            points.append(vertex(i))
            i += 2
        elif op == "ARC":
            theta = math.radians(number(path[i]))
            last = points[-1]
            end = vertex(i + 1)
            dx, dy = end[0] - last[0], end[1] - last[1]
            need(0 < abs(theta) < math.tau and math.hypot(dx, dy) > 0, "Unsupported native arc")
            offset = 0.5 / math.tan(theta / 2)
            cx = (end[0] + last[0]) / 2 - dy * offset
            cy = (end[1] + last[1]) / 2 + dx * offset
            phase = math.atan2(last[1] - cy, last[0] - cx)
            radius = math.hypot(last[0] - cx, last[1] - cy)
            count = max(2, math.ceil(abs(theta) / min(math.pi / 180, math.sqrt(0.0004 / radius))))
            need(count<=4096, 'large arc')
            for k in range(1, count):
                phi = phase + theta * k / count
                points.append((cx + radius * math.cos(phi), cy + radius * math.sin(phi)))
            points.append(end)
            i += 3
        else:
            raise ValueError("Unknown native teardrop path operation")
    g = Polygon(points)
    if not g.is_valid:
        fixed = g.buffer(0)
        need(abs(g.area - fixed.area) < 1e-6, "Ambiguous native teardrop shape")
        g = fixed
    need(g.area > 0 and g.is_valid, "Invalid native teardrop geometry")
    return g


def compare_regions(raw, rows, stale):
    plotted=Film(raw)
    shapes=plotted.regions["TearDrop"]
    need(len(rows)==len(shapes),"teardrop count changed")
    if not rows:
        return dict(count=0, stale=0, extra_mm2=0, boundaries_checked=0, max_sampled_boundary_mm=None)
    # Only compare exports that preserve per-face order, start location and one positive section.
    need(raw.count("G04 TearDrop Start*")==raw.count("G04 TearDrop End*")==1,"ambiguous section")
    start,rest=raw.split("G04 TearDrop Start*")
    section,end=rest.split("G04 TearDrop End*")
    need("%LP" not in section and section.count("G36*")==section.count("G37*")==len(rows),
         "unsupported teardrop section")
    base=Film(start+end).copper
    keep=[]
    deviations=[]
    for (uid,t),poly in zip(rows,shapes):
        pt=t["path"][:2]
        need(len(pt)==2 and math.dist(poly.exterior.coords[0],[v*MM for v in pt])<.00002,
             "teardrop origins or order changed")
        native=polygon_from_path(t["path"])
        deviation=native.boundary.hausdorff_distance(poly.boundary)
        need(math.isfinite(deviation) and deviation<=.00035 and
             native.symmetric_difference(poly).area<=.00035*max(native.length,poly.length),
             "native and plotted teardrop boundaries differ")
        deviations.append(deviation)
        if uid not in stale:
            keep.append(poly)
    need(plotted.copper.symmetric_difference(sh.union_all([base,*shapes])).area<1e-8,
         "cannot isolate positive teardrops")
    extra=plotted.copper.difference(sh.union_all([base,*keep]))
    return dict(count=len(rows),stale=len(rows)-len(keep),boundaries_checked=len(deviations),
                max_sampled_boundary_mm=max(deviations),extra_mm2=round(extra.area,8),
                extra_bounds_mm=list(extra.bounds) if extra.area>1e-8 else None)


def references(d,b):
    refs={}
    def add(uid,layer,net):
        need(uid and uid not in refs and layer in (1,2,12),"invalid primitive")
        refs[uid]=(layer,net)
    need(not d["ARC"] and not d["FILL"] and not b["copper"]["arcs"],"straight lab traces only")
    for kind,key,coords in [
            ("LINE","lines",dict(startX="startX",startY="startY",endX="endX",endY="endY",width="lineWidth")),
            ("VIA","vias",dict(centerX="x",centerY="y",viaDiameter="diameter",holeDiameter="holeDiameter"))]:
        items=b["copper"][key]
        live={i["primitiveId"]:i for i in items}
        need(len(items)==len(live)==len(d[kind]),"different inventory")
        for uid,t in d[kind]:
            item=live[uid]
            face=12 if kind=="VIA" else t["layerId"]
            need((kind=="VIA" or face==item["layer"]) and t["netName"]==item["net"] and
                 all(abs(t[k]-item[k2])<=.051 for k,k2 in coords.items()),"trace or via changed")
            add(uid,face,t["netName"])
    pads=[p for c in b["components"] for p in c["pads"]]
    actual={p["primitiveId"]:p for p in pads}
    need(len(pads)==len(actual)==len(d["PAD_NET"])>0,"ambiguous pad inventory")
    for key,t in d["PAD_NET"]:
        tag,comp,number,local=json.loads(key)
        uid=comp+local
        p=actual[uid]
        need(tag=="PAD_NET" and p["padNumber"]==number and (t["padNet"] or "")==p["net"],"pad net changed")
        add(uid,p["layer"],p["net"])
    return refs


def review(board,archive,receipt,gerber):
    b=json.loads(board.read_text(encoding="utf-8-sig"))
    need(gerber.stat().st_size<=20*1024**2,"large archive")
    digest=hashlib.sha256(gerber.read_bytes()).hexdigest()
    identity(b,json.loads(receipt.read_text(encoding="utf-8-sig")),digest)
    doc,=[doc for m,doc in documents(archive) if m["docType"]=="PCB" and m["uuid"]==b["capture"]["documentUuid"]]
    refs=references(doc,b)
    rows=doc["TEARDROP"]
    need(len({k for k,t in rows})==len(rows) and all(t["layerId"] in (1,2) and t["netName"] and
         isinstance(t["refs"],list) and len(set(t["refs"]))==len(t["refs"]) for k,t in rows),"invalid teardrop")
    bad=teardrops(doc,refs)
    stale={r["id"] for r in bad}
    layers={}
    with ZipFile(gerber) as z:
        need(len(z.namelist())==len(set(z.namelist())) and sum(i.file_size for i in z.infolist())<=100*1024**2,"bad archive")
        for layer,name in [(1,"Gerber_TopLayer.GTL"),(2,"Gerber_BottomLayer.GBL")]:
            raw=z.read(name).decode("utf-8-sig").replace("\r\n","\n")
            layers[layer]=compare_regions(raw,[(k,t) for k,t in rows if t["layerId"]==layer],stale)
    return dict(semantic=b["semanticSha256"],archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                gerber_sha256=digest,teardrops=len(rows),unresolved=bad,layers=layers,
                scope="Nominal diagnostic. Ordered positive regions, sampled path deviation threshold 0.00035 mm. Check receipts and other copper separately.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("board","archive","receipt","gerber"):
        parser.add_argument(name,type=Path)
    try:
        result=review(**vars(parser.parse_args()))
    except (OSError,KeyError,IndexError,ValueError,TypeError,BadZipFile) as exc:
        print("Input refused: "+str(exc),file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))
    sys.exit(int(bool(result["unresolved"])))
