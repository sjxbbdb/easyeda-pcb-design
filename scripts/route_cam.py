"""In-progress four-layer review. No editing. Does not establish release readiness.
Compare a same-revision EasyEDA dump, native archive and metric CAM ZIP.
"""
from collections import defaultdict, Counter
import argparse
from hashlib import sha256
from pathlib import Path
import json
from zipfile import ZipFile
import shapely as sh
from shapely import Point, LineString, Polygon
from board_data import need, MM, documents, LAYERS
from copper_film import Film, FILES, parts
from footprint_cam import drills, nominal_copper
from through_drills import inventory
from route_receipt import records, verify


def teardrops(doc, refs):
    failures = []
    for key,t in doc["TEARDROP"]:
        bad = [r for r in t["refs"] if refs.get(r) not in
               [(t["layerId"],t["netName"]), (12,t["netName"])]]
        if bad or len(t["refs"])<2:
            failures.append(dict(id=key,layer=t["layerId"],net=t["netName"],bad_refs=bad))
    return failures


def one(polys, pt):
    hits = [i for i,g in enumerate(polys) if g.covers(pt)]
    need(len(hits)==1, "ambiguous or absent CAM contact "+str(pt))
    return hits[0]


def coverage(plane, traces):
    need(bool(traces), "no routed lines for named signal")
    g=sh.union_all(traces)
    return dict(uncovered_mm2=round(g.difference(plane).area,8),
                edge_mm=round(g.distance(plane.boundary),5),
                covered=plane.covers(g))


def check(board, source, artwork, signals):
    b=json.loads(board.read_text(encoding="utf-8-sig"))
    c=b["copper"]
    need(b["capture"]["identityVerified"] is True and b["copperLayers"]==4
         and b["componentsAvailability"]=="available" and not c["arcs"]
         and set(c["availability"].values())=={"available"}, "need complete four-layer straight-track readback")
    docs=[d for meta,d in documents(source) if meta["docType"]=="PCB" and meta["uuid"]==b["capture"]["documentUuid"]]
    need(len(docs)==1,"wrong PCB")
    d=docs[0]
    need(not d["ARC"],"unsupported native arc")
    native = [["l",t["netName"],t["layerId"],*[t[k]*MM for k in ("width","startX","startY","endX","endY")]] for _,t in d["LINE"] if t["layerId"] in LAYERS]
    native += [["v",t["netName"],12,*[t[k]*MM for k in ("viaDiameter","holeDiameter","centerX","centerY")]] for _,t in d["VIA"]]
    ids={t["primitiveId"] for key in ("lines","vias") for t in c[key]}
    keys=[k for k,t in d["LINE"] if t["layerId"] in LAYERS]+[k for k,t in d["VIA"]]
    need(len(ids)==len(records(b)) and ids<=set(keys),"duplicate or missing live IDs")
    extra=[dict(id=k,row=r) for k,r in zip(keys,native) if k not in ids]
    receipt=verify(records(b),[r for k,r in zip(keys,native) if k in ids])
    refs={}
    for kind in ("LINE","VIA","FILL"):
        for key,t in d[kind]:
            refs[key]=(12 if kind=="VIA" else t["layerId"],t["netName"])
    pads={p["primitiveId"]:p for x in b["components"] for p in x["pads"]}
    need(len(pads)==len(d["PAD_NET"]), "pad inventory")
    for key,t in d["PAD_NET"]:
        _,comp,_,local=json.loads(key)
        p=pads[comp+local]
        need((t["padNet"] or "")==p["net"],"pad net changed")
        refs[comp+local]=(p["layer"],p["net"])
    stale=teardrops(d,refs)
    inventory(artwork)
    with ZipFile(artwork) as z:
        def raw(name):
            need(z.namelist().count(name)==1,"missing or duplicate "+name)
            return z.read(name).decode("utf-8-sig")
        holes={k:drills(raw("Drill_"+k+"_Through.DRL")) for k in ("PTH","NPTH")}
        films={l:Film(raw(FILES[side])) for l,side in LAYERS.items()}
    copper={l:parts(nominal_copper(f.copper,holes["NPTH"])[0]) for l,f in films.items()}
    count=sum(len(f.regions["TearDrop"]) for f in films.values())
    need(count==len(d["TEARDROP"]),"teardrop count mismatch")
    anchors=defaultdict(list)
    for t in c["vias"]:
        if t["net"]:anchors[t["net"]].append(Point(t["x"]*MM,t["y"]*MM))
    planes={}
    strips=defaultdict(list)
    for r in native:
        if r[0]=="v":continue
        _,n,l,w,x,y,u,v=r
        seg=LineString([(x,y),(u,v)])
        g=copper[l][one(copper[l],seg.centroid)]
        need(seg.buffer(w/2-.0003).difference(g.buffer(.0004)).area<.00001,"missing CAM track "+str(r))
        if n in signals:
            need(l==1,"signal changed layers, inspect transition manually")
            strips[n].append(seg.buffer(w/2))
    for p in c["pours"]:
        l,n=p["layer"],p["net"]
        need(n in anchors and l in (15,16) and n not in planes,"need one inner pour per checked net, with vias")
        hits=Counter(one(copper[l],a) for a in anchors[n])
        planes[n]=dict(layer=l,connected_vias=max(hits.values()),via_count=len(anchors[n]),
                       islands=sorted([[round(copper[l][q].area,5),v] for q,v in hits.items()],reverse=True))
    need("GND" in planes and planes["GND"]["layer"]==15,"need L2 ground")
    gnd=max((copper[15][one(copper[15],a)] for a in anchors["GND"]),key=lambda g:g.area)
    drill=sh.union_all([LineString([(x-dx/2,y-dy/2),(x+dx/2,y+dy/2)]).buffer(w/2)
                         for group in holes.values() for x,y,w,_,dx,dy in group])
    planesolid=gnd.difference(drill)
    need(len(parts(planesolid))==1,"ground severed by drilling")
    under={n:coverage(planesolid,strips[n]) for n in signals}
    need(bool(under),"no L1 signals selected")
    return dict(sha256={p.name:sha256(p.read_bytes()).hexdigest() for p in (board,source,artwork)},
                pcb=b["capture"]["documentUuid"],receipt=receipt,archive_only=extra,plane_via_contacts=planes,reference_L2=under,
                native_teardrops=count,unresolved_references=stale,
                scope="Nominal copper and drill geometry. L1 track strips only, excluding pads and flares. No SI, DRC, current or production sign-off.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("board","source","artwork"):
        parser.add_argument(name,type=Path)
    parser.add_argument("signals",nargs="+")
    r=check(**vars(parser.parse_args()))
    print(json.dumps(r,ensure_ascii=False,indent=2))
    if r["archive_only"] or r["unresolved_references"] or not all(t["covered"] for t in r["reference_L2"].values()) or any(
            t["connected_vias"]!=t["via_count"] for t in r["plane_via_contacts"].values()):
        raise SystemExit(1)
