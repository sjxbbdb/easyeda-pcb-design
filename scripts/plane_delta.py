"""Candidate screen on existing four-layer Gerber. Remove new anti-pads, never infer a new pour.
A result without a finding still needs full layout, native repour and CAM verification.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile
from shapely import Point, LineString, union_all
from board_data import need, number, MM
from copper_film import FILES, Film, parts
from footprint_cam import drills, nominal_copper
from route_cam import one
from route_receipt import verify, records


def read_rows(rows, min_width):
    need(type(rows) is list and rows and number(min_width)>0, "empty route or missing live minimum")
    vias={}
    for i,row in enumerate(rows):
        need(isinstance(row,(list,tuple)) and row and len(row)==(7 if row[0]=="v" else 8), "invalid plan row")
        k,n,l,w,*p=row
        need(isinstance(n,str) and n and type(l) is int and number(w)>0,"invalid net, layer or size")
        for v in p:
            number(v)
        if k=="v":
            key=tuple(round(a,5) for a in p[1:])
            need(l==12 and 0<p[0]<w and key not in vias,"invalid or duplicate via")
            vias[key]=(n,w,p[0])
        else:
            need(k=="l" and l in (1,2,15,16) and p[:2]!=p[2:],"invalid line")
            need(w+1e-9>=min_width,f"track below live minimum at row {i}")
    return vias



def fixed_paths(rows,net,layer,seed,points):
    """Supplementary evidence for dedicated inner traces. Ignore pours, pad flashes and other layers."""
    geometry=[]
    for k,n,l,w,*p in rows:
        if n!=net:
            continue
        if k=="l" and l==layer:
            geometry.append(LineString([p[:2],p[2:]]).buffer(w/2,quad_segs=32))
        if k=="v":
            geometry.append(Point(*p[1:]).buffer(w/2,quad_segs=32))
    group=[g for g in parts(union_all(geometry)) if g.contains(Point(seed))]
    need(len(group)==1,"reference pad missing from fixed contacts")
    return sorted(p for p in points if group[0].contains(Point(p)))


def assess(plane, net, layer, source, base, add, remove, clearance, via_extra,
           min_width, protected, split_cuts=False, neck_mm=0.0):
    need(net and layer in (15,16) and plane.geom_type=="Polygon" and plane.is_valid,
         "need one reference island")
    need(number(clearance)>0 and number(via_extra)>0 and len(source)==2, "invalid margins or source")
    seed=tuple(round(number(v),5) for v in source)
    original=read_rows(base,min_width)
    after=list(base)
    touched=any(k=="l" and n==net and l==layer for k,n,l,*_ in list(remove)+list(add))
    for row in remove:
        need(row in after, "removed row not in baseline")
        after.remove(row)
    remaining=read_rows(after+add,min_width)
    need(add and seed in original and seed in remaining and original[seed]==remaining[seed]
         and original[seed][0]==net and plane.contains(Point(seed)), "missing or changed reference via")
    old={p for p,v in original.items() if v[0]==net}
    feeds={p for p,v in remaining.items() if v[0]==net}
    linked={p for p in old if plane.contains(Point(p))}
    cuts=[]
    by_net={}
    for k,n,l,w,*p in add:
        if n==net:
            continue
        if k=="v":
            cuts.append(Point(p[1:]).buffer(w/2+via_extra,quad_segs=64))
        elif l==layer:
            cuts.append(LineString([p[:2],p[2:]]).buffer(w/2+clearance,quad_segs=64))
        else:
            continue
        by_net.setdefault(n,[]).append(cuts[-1])
    carved=plane.difference(union_all(cuts))
    parent=[g for g in parts(carved) if g.contains(Point(seed))]
    need(len(parent)==1,"candidate removes the reference via")
    kept=parent[0]
    lost=sorted(p for p in linked & feeds if not kept.contains(Point(p)))
    fresh=sorted(p for p in feeds-old if not kept.contains(Point(p)))
    planned_links=fixed_paths(after+add,net,layer,seed,lost+fresh) if lost or fresh else []
    checks={}
    projected={}
    lost_copper=plane.difference(kept)
    for name in sorted(set(protected)):
        strips=[LineString([p[:2],p[2:]]).buffer(w/2,quad_segs=32)
                for k,n,l,w,*p in after+add if k=="l" and n==name and l=={15:1,16:2}[layer]]
        need(strips and name and name!=net, "missing protected outer run "+str(name))
        g=union_all(strips)
        projected[name]=g
        checks[name]=dict(prior_void_mm2=g.difference(plane).area,
                          added_void_or_detached_mm2=g.intersection(lost_copper).area)
    detail={}
    # Erode pre-drill copper equally on both sides. Compare like-for-like via centres.
    need(number(neck_mm)>=0, "invalid neck threshold")
    neck_review=False
    if neck_mm:
        def accessible(island, contacts):
            core=[g for g in parts(island.buffer(-neck_mm/2,quad_segs=32))
                  if g.contains(Point(seed))]
            if len(core)!=1:
                return None, None
            return {p for p in contacts if core[0].contains(Point(p))}, core[0]
        stable=(linked & feeds)-set(lost)
        before,old_core=accessible(plane,stable)
        now,new_core=accessible(kept,stable)
        comparable=before is not None and now is not None
        existing=sorted(stable-before) if before is not None else None
        new=sorted(before-now) if comparable else None
        neck_review=not comparable or bool(existing or new)
        # A finger of plane with no supply via may still support a clock lane.
        # Compare like-for-like trace footprints on both source-connected cores.
        # Points near an edge can also flag. This is not predicted missing copper.
        footprint={}
        for name,g in projected.items():
            at_risk=None
            if comparable:
                at_risk=g.intersection(old_core).difference(new_core).intersection(kept)
                neck_review=neck_review or at_risk.area>1e-8
            footprint[name]=dict(
                lost_core_on_retained_copper_mm2=at_risk.area if comparable else None,
                bounds_mm=at_risk.bounds if comparable and at_risk.area>1e-8 else None)
        detail["protected_necks"]=dict(
            threshold_mm=neck_mm,comparable=comparable,nets=footprint,
            scope="Projected straight tracks losing source-connected eroded core on retained copper. "
                  "Includes edge effects. Null if the source lacks margin. Not actual void area or SI.")
        detail["neck_check"]=dict(threshold_mm=neck_mm,source_clear_before=before is not None,
            source_clear_after=now is not None,compared_count=len(stable) if comparable else 0,
            prior_below_mm=existing,new_below_mm=new,review=neck_review,
            scope="Via-centre reachability after erosion. Retained and still attached contacts only. "
                  "A null list is indeterminate. Excludes drills, current and temperature. Verify repoured films.")
    if split_cuts:
        # Keep the same source, geometry, planned feed inventory and protected traces.
        # Vary only the clearance cuts. This is not a valid subset of edits to apply.
        need(len(by_net)<=32, "split-cuts supports at most 32 foreign nets per batch")
        def detached(selection):
            if not selection:
                return set()
            subset=union_all([item for key in selection for item in by_net[key]])
            subset_parts=parts(plane.difference(subset))
            islands=[g for g in subset_parts if g.contains(Point(seed))]
            need(len(islands)==1, "source destroyed in split-cuts diagnostic")
            return {p for p in lost if not islands[0].contains(Point(p))}
        split={}
        all_lost=set(lost)
        independent=set()
        for n in sorted(by_net):
            only=detached([n]) if lost else set()
            without=detached(sorted(set(by_net)-{n})) if lost else set()
            independent.update(only)
            split[n]=dict(cut_count=len(by_net[n]),lost_with_only_mm=sorted(only),
                          restored_if_omitted_mm=sorted(all_lost-without))
        detail["cut_diagnosis"]=dict(by_net=split,joint_only_mm=sorted(all_lost-independent),
             scope="Vary new clearance cuts only. Tests previously attached, retained feeds. "
                   "No edit or minimal-cause inference. Never omit a route on this basis.")
    return dict(reference_net=net,source_via_mm=seed,reference_layer=layer,
                prior_plane_mm2=plane.area,retained_plane_mm2=kept.area,
                retained_feed_count=len((feeds & linked))-len(lost),
                disconnected_feeds_mm=lost,unconfirmed_new_feeds_mm=fresh,
                removed_feeds_mm=sorted(linked-feeds),preexisting_off_plane_mm=sorted(old-linked),
                connected_by_planned_tracks_only_mm=planned_links,
                changed_reference_tracks=touched,
                projections=checks,review=bool(neck_review or lost or fresh or (linked-feeds) or
                touched or
                (old-linked) or not checks or any(v["added_void_or_detached_mm2"]>1e-9 for v in checks.values())),
                scope="Predicted loss only. Removed copper not refilled. No new feeds inferred. "
                      "Verify old voids, removed feeds, track changes, pad moves, layer transitions, necks and native repour.",
                release=False,**detail)


def analyze(a):
    inputs=[a.board,a.gerber,a.review,a.plan,a.delta]
    hashes={f.name:sha256(f.read_bytes()).hexdigest() for f in inputs}
    need(len(hashes)==len(inputs),"distinct filenames required")
    load=lambda f:json.loads(f.read_text(encoding="utf-8-sig"))
    receipt=load(a.review)
    for f in (a.board,a.gerber):
        need(hashes[f.name]==receipt["sha256"][f.name],"stale board or CAM")
    b=load(a.board)
    need(b["capture"]["documentUuid"]==receipt["pcb"] and b["capture"]["identityVerified"] is True
         and b["copperLayers"]==4 and b["copper"]["arcsAvailable"] is True
         and not b["copper"]["arcs"],"need verified four-layer straight-track baseline")
    base=load(a.plan)
    verify(base,[r for r in records(b) if r[1]])
    delta=load(a.delta)
    need(isinstance(delta.get("add"),list) and isinstance(delta.get("remove"),list),"need add/remove delta")
    with ZipFile(a.gerber) as z:
        def read(name):
            need(z.namelist().count(name)==1,"missing or duplicate CAM entry")
            return z.read(name).decode("utf-8-sig")
        npth=drills(read("Drill_NPTH_Through.DRL"))
        islands=parts(nominal_copper(Film(read(FILES[a.layer])).copper,npth)[0])
    result=assess(islands[one(islands,Point(a.source))],a.net,{"L2":15,"L3":16}[a.layer],a.source,
                  base,delta["add"],delta["remove"],a.clearance,a.via_extra,
                  number(b["rules"]["trackWidthMinMil"])*MM,a.protect,getattr(a,"split_cuts",False),
                  getattr(a,"neck_mm",0.0))
    result.update(pcb=receipt["pcb"],sha256=hashes,moves_not_modeled=sorted(delta.get("moves",{})),
                  clearance_mm=a.clearance,via_extra_mm=a.via_extra)
    if result["moves_not_modeled"]:
        result["review"]=True
    return result


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for f in ("board","gerber","review","plan","delta"):
        cli.add_argument(f,type=Path)
    cli.add_argument("--net",required=True)
    cli.add_argument("--layer",choices=["L2","L3"],required=True)
    cli.add_argument("--source",type=float,nargs=2,required=True)
    cli.add_argument("--clearance",type=float,required=True)
    cli.add_argument("--via-extra",type=float,required=True)
    cli.add_argument("--protect",nargs="+",required=True)
    cli.add_argument("--split-cuts",action="store_true",help="contrast new clearance cuts individually and jointly")
    cli.add_argument("--neck-mm",type=float,default=0.0,help="optional minimum copper corridor diameter, in mm")
    report=analyze(cli.parse_args())
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(int(report["review"]))
