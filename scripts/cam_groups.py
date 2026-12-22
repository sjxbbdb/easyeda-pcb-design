"""Identify true isolated branches from metric four-layer CAM and same-revision route_cam evidence.
This is a contact graph on nominal copper. Never waives a native error.
"""
from collections import defaultdict, Counter
from hashlib import sha256
import argparse
import json
import math
from pathlib import Path
from zipfile import ZipFile
from shapely import Point, Polygon
from shapely.ops import nearest_points
from itertools import product
from board_data import need, number, MM, LAYERS
from route_cam import one
from footprint_cam import drills, nominal_copper
from copper_film import parts, Film, FILES
from fixed_copper import fixed_polygon
from route_receipt import records


def anchor(pad):
    shape=pad["shape"]
    if shape[0]=="POLYGON":
        coords=[number(v)*MM for v in shape[1] if v!="L"]
        need(len(coords)%2==0, "bad polygon")
        g=Polygon(list(zip(coords[::2],coords[1::2])))
        need(g.is_valid and g.area>0,"unsupported polygon")
        return g.representative_point()
    need(shape[0] in ("ELLIPSE","OVAL","RECT"),"unknown pad shape")
    return Point(number(pad["x"])*MM,number(pad["y"])*MM)


def compare_edges(layers,owners,pairs):
    """Measure the nearest two named copper edges per shared layer, including separate branches."""
    results=[]
    available=set().union(*owners.values())
    seen=set()
    for item in pairs:
        need(type(item) in (tuple,list) and len(item)==2, "expected two distinct names")
        a,b=item
        need(all(type(s)==str and s.strip() and not s.startswith("@") for s in item)
             and a!=b and a in available and b in available, "unknown or invalid net pair")
        key=frozenset(item)
        need(key not in seen,"repeated pair")
        seen.add(key)
        rows=[]
        for l,polys in layers.items():
            def indices(name):
                return [i for i in range(len(polys)) if name in owners.get((l,i),set())]
            candidates=((polys[i].distance(polys[j]),i,j) for i,j in product(indices(a),indices(b)))
            best=min(candidates,default=None)
            if best is None:
                continue
            dist,i,j=best
            need(i!=j and dist>0,"selected nets touch or share copper")
            x,y=nearest_points(polys[i],polys[j])
            rows.append(dict(layer=l,face=LAYERS[l],gap_mm=dist,first_xy_mm=list(x.coords[0]),
                             second_xy_mm=list(y.coords[0]),first_island=i,second_island=j))
        results.append(dict(nets=[a,b],layers=rows,
            minimum_mm=min((r["gap_mm"] for r in rows),default=None)))
    return results



def branch_rows(paths, branches):
    """Resolve each physical pad exactly once, even on a still-split power net."""
    names=defaultdict(list)
    for net,groups in paths.items():
        for island in groups:
            for tag in island["pad_contacts"]:
                names[tag.split("#",1)[0]].append((net,island,tag))
    result=[]
    seen=set()
    for row in branches:
        need(type(row) in (tuple,list) and len(row)==3 and
             all(type(x)==str and x.strip() and x.strip()==x for x in row),"bad branch")
        net,first,last=row
        key=(net,frozenset((first,last)))
        need(net in paths and not net.startswith("@") and first!=last and key not in seen,
             "unknown net, repeated or self branch")
        seen.add(key)
        def resolve(pin):
            need(len(names[pin])==1,"unknown or ambiguous physical pin "+pin)
            n,island,tag=names[pin][0]
            need(n==net,"wrong net on "+pin)
            return island,tag
        a,one=resolve(first)
        b,two=resolve(last)
        result.append(dict(net=net,first=one,last=two,same_group=a is b,
                           first_group_pad_count=len(a["pad_contacts"]),
                           last_group_pad_count=len(b["pad_contacts"]),net_groups=len(paths[net])))
    return result

def group(layers, contacts, pairs=(), branches=()):
    """contacts are tuples of net, human label, point, through flag or one layer."""
    parent={}
    def root(k):
        while k in parent:
            k=parent[k]
        return k
    items=[]
    for net,label,pt,layer in contacts:
        need(net and label and layer in (12,*layers),"bad contact")
        nodes=[(l,one(layers[l],pt)) for l in (layers if layer==12 else [layer])]
        for v in nodes[1:]:
            if root(v)!=root(nodes[0]):
                parent[root(v)]=root(nodes[0])
        items.append((net,label,nodes[0]))
    by_net=defaultdict(lambda:defaultdict(list))
    by_island=defaultdict(set)
    touched=set()
    for net,label,node in items:
        k=root(node)
        by_net[net][k].append(label)
        by_island[k].add(net)
        touched.add(k)
    extra={}
    if pairs:
        need(not any(len(s)>1 for s in by_island.values()),"mixed island cannot be used for spacing")
        owners={(l,i):by_island.get(root((l,i)),set()) for l,gs in layers.items() for i in range(len(gs))}
        need(all(owners.values()),"unclaimed island can hide smaller spacing")
        extra=dict(edge_pairs=compare_edges(layers,owners,pairs),
                   edge_scope="Minimum same-layer distance between assigned nominal copper islands in mm. "
                              "Includes branches and inner via rings. Null when layers do not overlap. "
                              "Check disjoint nets and archive findings independently. No EMI, fab tolerance or DRC verdict.")
    paths={}
    for n,gs in by_net.items():
        def details(node,labels):
            return dict(example_island=node,pad_contacts=sorted(s for s in labels if not s.startswith("@")),
                        other_counts=dict(Counter(s.split("/")[0] for s in labels if s.startswith("@"))))
        paths[n]=[details(k,v) for k,v in gs.items()]
    if branches:
        need(not any(len(s)>1 for s in by_island.values()),"mixed copper cannot prove branch")
        extra.update(branches=branch_rows(paths,branches),
                     branch_scope="Pad membership only. No path order, return, DRC or release verdict.")
    dangling=[(l,i,round(g.area,6)) for l,p in layers.items() for i,g in enumerate(p) if root((l,i)) not in touched]
    return dict(**extra,disjoint={n:g for n,g in paths.items() if len(g)>1},
                mixed=[dict(island=k,nets=sorted(ns))for k,ns in by_island.items() if len(ns)>1],
                unclaimed=dangling,net_count=sum(not n.startswith("@") for n in paths),
                group_counts={n:len(g) for n,g in paths.items()})


def analyze(board,cam,receipt,pairs=(),branches=()):
    meta=json.loads(receipt.read_bytes())
    for f in (board,cam):
        need(meta["sha256"][f.name]==sha256(f.read_bytes()).hexdigest(),"CAM receipt mismatch")
    d=json.loads(board.read_bytes())
    need(d["capture"]["identityVerified"] is True and d["capture"]["documentUuid"]==meta["pcb"]
         and d["copperLayers"]==4 and not d["copper"]["arcs"] and d["copper"]["arcsAvailable"] is True
         and set(d["copper"]["availability"].values())=={"available"} and d["componentsAvailability"]=="available",
         "require complete four-layer dump and exact route_cam evidence")
    with ZipFile(cam) as z:
        def raw(k):
            need(z.namelist().count(k)==1,"absent or duplicate film")
            return z.read(k).decode("utf-8-sig")
        h,u=(drills(raw(f"Drill_{name}_Through.DRL")) for name in ("PTH","NPTH"))
        layers={l:parts(nominal_copper(Film(raw(FILES[s])).copper,u)[0]) for l,s in LAYERS.items()}
    def through(pt,dia=None):
        hits=[r for r in h if math.dist(r[:2],pt.coords[0])<(.0001 if dia is not None else .002)]
        need(len(hits)==1 and (dia is None or (abs(hits[0][2]-dia)<.0001 and not any(hits[0][4:]))),
             "missing plated drill or unexpected via geometry")
    contacts=[]
    ids=set()
    for comp in d["components"]:
        for pad in comp["pads"]:
            l=pad["layer"]
            tag=comp["designator"]+"."+str(pad["padNumber"])+"#"+pad["primitiveId"]
            need(tag not in ids,"repeated physical pad")
            ids.add(tag)
            if l==12 and not pad["metallization"]:
                need(not pad["net"],"NPTH net assignment")
                continue
            pt=anchor(pad)
            if l==12:
                through(pt)
            contacts.append((pad["net"] or "@NC/"+tag,tag,pt,l))
    for i,(k,n,l,*row) in enumerate(records(d)):
        if k=="v":
            pt=Point(row[2:])
            through(pt,row[1])
        else:
            w,x,y,a,b=row
            need(n and l in layers,"unidentified trace")
            pt=Point((x+a)/2,(y+b)/2)
        contacts.append((n or "@mount/"+str(i),"@"+k+"/"+str(i),pt,l))
    for f in d["copper"]["fills"]:
        contacts.append((f["net"],"@fill/"+f["primitiveId"],fixed_polygon(f).representative_point(),f["layer"]))
    result=group(layers,contacts,pairs,branches)
    return dict(**result,sha256=meta["sha256"],pcb=meta["pcb"],
                archive_only=meta["archive_only"],unresolved_references=meta["unresolved_references"],
                scope="Nominal copper contact groups before hole subtraction. Plated through transitions only. Component pads, trace and fixed fill samples. No pin function, impedance, drill breakout, plane identity or DRC waiver.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("board","cam","receipt"):
        ap.add_argument(key,type=Path)
    ap.add_argument("--edge-pair",nargs=2,action="append",dest="pairs",default=[],
                    metavar=("NET_A","NET_B"),help="min. nominal edge separation by shared layer, repeatable")
    ap.add_argument("--branch",nargs=3,action="append",dest="branches",default=[],
                    metavar=("NET","SOURCE.PIN","TARGET.PIN"),help="same physical copper group, repeatable")
    result=analyze(**vars(ap.parse_args()))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(int(any(result[k] for k in ("disjoint","mixed","unclaimed","archive_only","unresolved_references"))))
