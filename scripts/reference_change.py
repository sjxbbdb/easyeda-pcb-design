"""Measure lost reference copper under unchanged routes in two saved four-layer Gerber exports.
Nominal pre-drill plane geometry. Never waives holes, impedance or return-path checks.
"""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import argparse
import json
from shapely import LineString, Point, union_all
from board_data import need, number, LAYERS
from route_receipt import records, verify
from route_cam import one
from copper_film import Film, FILES, parts
from footprint_cam import drills, nominal_copper


def read(source, inner, net, seed, nets):
    board, cam, receipt = map(Path, source)
    meta = json.loads(receipt.read_text(encoding="utf-8-sig"))
    for file in (board, cam):
        need(sha256(file.read_bytes()).hexdigest() == meta["sha256"][file.name],
             "different dump or CAM")
    d = json.loads(board.read_text(encoding="utf-8-sig"))
    c = d["capture"]
    need(c["identityVerified"] is True and c["projectUuid"] and c["documentUuid"]
         and c["documentUuid"] == meta["pcb"] and d["copperLayers"] == 4
         and d["copper"]["arcsAvailable"] is True and not d["copper"]["arcs"]
         and not meta["unresolved_references"], "incomplete or unsupported evidence")
    rows = records(d)
    outer = {15:1, 16:2}[inner]
    points = {(round(x,5),round(y,5)) for k,n,l,w,dr,x,y in (r for r in rows if r[0]=="v") if n==net}
    need(seed in points, "seed must match a retained via of the reference net")
    runs = [r for r in rows if r[1] in nets and r[0]=="l" and r[2]==outer]
    need({r[1] for r in runs} == set(nets), "missing outer track")
    with ZipFile(cam) as z:
        def entry(key):
            need(z.namelist().count(key)==1, "missing or duplicate CAM member")
            return z.read(key).decode("utf-8-sig")
        npth = drills(entry("Drill_NPTH_Through.DRL"))
        islands = parts(nominal_copper(Film(entry(FILES[LAYERS[inner]])).copper,npth)[0])
    plane = islands[one(islands,Point(seed))]
    return dict(identity=(c["projectUuid"],c["documentUuid"]), hashes=meta["sha256"],
                plane=plane, runs=runs, points=points)


def compare(a,b,seed,threshold):
    need(a["identity"] == b["identity"], "board changed")
    need(number(threshold)>0, "positive full width required")
    verify(a["runs"],b["runs"])
    def core(g):
        parts0=parts(g.buffer(-threshold/2,quad_segs=32))
        found=[v for v in parts0 if v.contains(Point(seed))]
        need(len(found)==1,"reference via excluded by erosion")
        return found[0]
    p,q=a["plane"],b["plane"]
    u,v=core(p),core(q)
    kept=a["points"] & b["points"]
    need(seed in kept, "different seed")
    contacts={}
    for key,g,h in (("plane",p,q),("core",u,v)):
        def inside(pts,poly):
            return {pt for pt in pts if poly.contains(Point(pt))}
        contacts[key]=dict(lost=sorted(inside(kept,g)-inside(kept,h)),
                           added_off=sorted((b["points"]-kept)-inside(b["points"],h)),
                           prior_off=sorted(a["points"]-inside(a["points"],g)),
                           now_off=sorted(b["points"]-inside(b["points"],h)))
    hits={}
    for name in sorted({r[1] for r in a["runs"]}):
        strip=union_all([LineString([xy[:2],xy[2:]]).buffer(w/2,quad_segs=32)
                         for _,n,_,w,*xy in a["runs"] if n==name])
        prev=strip.intersection(p)
        loss=prev.difference(q)
        narrow=strip.intersection(u).intersection(q).difference(v)
        hits[name]=dict(before_void_mm2=strip.difference(p).area,
                        after_void_mm2=strip.difference(q).area,
                        lost_plane_mm2=loss.area, lost_core_retained_mm2=narrow.area,
                        plane_bounds_mm=loss.bounds if loss.area>1e-8 else None,
                        core_bounds_mm=narrow.bounds if narrow.area>1e-8 else None)
    new=any(r["lost"] or r["added_off"] for r in contacts.values()) or any(
        max(r["lost_plane_mm2"],r["lost_core_retained_mm2"])>1e-8 for r in hits.values())
    return dict(identity=a["identity"], seed_mm=seed, width_mm=threshold, contacts=contacts,
                removed_vias_mm=sorted(a["points"]-kept), added_vias_mm=sorted(b["points"]-kept),
                nets=hits, new_loss=new, scope=__doc__)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    for side in ("before","after"):
        parser.add_argument("--"+side,nargs=3,metavar=("DUMP","CAM","ROUTE_CAM"),required=True)
    parser.add_argument("--layer",type=int,choices=[15,16],required=True)
    parser.add_argument("--net",required=True)
    parser.add_argument("--seed-mm",type=float,nargs=2,required=True)
    parser.add_argument("--width-mm",type=float,required=True)
    parser.add_argument("signals",nargs="+")
    args=parser.parse_args()
    need(args.net and args.net not in args.signals and len(set(args.signals))==len(args.signals),
         "specify distinct signals and reference")
    seed=tuple(round(number(x),5) for x in args.seed_mm)
    before,after=[read(s,args.layer,args.net,seed,args.signals) for s in (args.before,args.after)]
    out=compare(before,after,seed,args.width_mm)
    out.update(before=before["hashes"],after=after["hashes"],inner=args.layer,net=args.net)
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit(int(out["new_loss"]))


if __name__=="__main__":
    run()
