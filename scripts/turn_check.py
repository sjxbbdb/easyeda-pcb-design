"""Measure direction changes at matching straight-track endpoints. No editor writes."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from board_data import LAYERS, need, number
from route_receipt import records


def scan(rows, nets=None):
    need(isinstance(rows, list) and rows, "missing route rows")
    need(nets is None or (type(nets) is list and nets and all(
        isinstance(x, str) and x.strip() for x in nets) and len(set(nets)) == len(nets)),
        "bad net list")
    joins = defaultdict(list)
    vias = set()
    counts = defaultdict(int)
    def coord(x, y):
        return (round(number(x), 5), round(number(y), 5))
    for i, r in enumerate(rows):
        need(isinstance(r, (list,tuple)) and len(r) in (7,8), "bad route row")
        kind, n, layer, width, *v = r
        need(isinstance(n, str) and type(layer) is int and number(width)>0, "invalid layer or width")
        if kind == "v":
            need(len(v)==3 and layer==12 and 0<number(v[0])<width, "bad via")
            if n:
                vias.add((n, coord(*v[1:])))
            continue
        need(kind=="l" and n.strip() and layer in LAYERS and len(v)==4, "bad track")
        a, b = coord(*v[:2]), coord(*v[2:])
        need(a!=b, "track collapsed at 0.00001 mm precision")
        if nets is not None and n not in nets:
            continue
        counts[n] += 1
        for p,q in ((a,b),(b,a)):
            joins[n,layer,p].append((i, math.atan2(q[1]-p[1],q[0]-p[0])))
    need(counts and (nets is None or set(nets)==set(counts)), "missing selected tracks")
    stats = defaultdict(int)
    findings = []
    for (n,layer,p),arms in sorted(joins.items()):
        if (n,p) in vias:
            stats["via_nodes"] += 1
        elif len(arms)!=2:
            stats["endpoints" if len(arms)==1 else "branch_nodes"] += 1
        else:
            angle = abs(math.degrees(math.remainder(arms[1][1]-arms[0][1],math.tau)))
            turn = 180 - angle
            stats["two_arms"] += 1
            if turn >= 89.95:
                findings.append(dict(net=n,layer=layer,xy_mm=p,turn_degrees=round(turn,4),
                                     rows=[i for i,_ in arms]))
    return dict(track_count=dict(counts),nodes=dict(stats),review=findings,
                scope="Straight centreline endpoints by net and face, rounded to 0.00001 mm. "
                      "Two arms turning at least 89.95 degrees. Excludes via centres and branches. "
                      "Check pad contacts, interior joins, arcs, teardrops, pours and CAM separately.")


def locate_pads(board, result):
    """Annotate the junction point only, never discard a result or waive a corner."""
    from board_data import MM
    need(board["capture"]["identityVerified"] is True, "unverified PCB dump")
    need(board["components"], "missing components")
    lookup = defaultdict(list)
    for comp in board["components"]:
        for pad in comp["pads"]:
            if pad["net"] and pad["layer"] in (1,2,12):
                lookup[pad["net"]].append((comp["designator"],pad))
    annotated = []
    for t in result["review"]:
        inside, unknown = [], []
        x, y = t["xy_mm"]
        for ref,p in lookup[t["net"]]:
            if p["layer"] not in (12,t["layer"]):
                continue
            ident = ref+"."+str(p["padNumber"])+"#"+p["primitiveId"]
            shape=p["shape"]
            if (p["layer"]==12 or p.get("specialPadPresent") is not False
                or len(shape)!=4 or shape[0]!="RECT" or shape[3]!=0
                or abs(math.remainder(number(p["rotation"]),90))>1e-7):
                unknown.append(ident)
                continue
            w, h = number(p["width"])*MM, number(p["height"])*MM
            need(w>0 and h>0, "invalid pad size")
            dx=abs(x-number(p["x"])*MM)
            dy=abs(y-number(p["y"])*MM)
            distance = min(w/2-dx,h/2-dy)
            if distance>1e-5:
                inside.append(ident)
            elif distance>=-1e-5:
                unknown.append(ident)
        annotated.append(dict(t,junction_inside_rect=inside,unresolved_same_net_pads=unknown))
    return dict(result,review=annotated,rect_point_hits=sum(bool(t["junction_inside_rect"]) for t in annotated),
                pad_scope="Junction point inside simple same-side rectangular pad only. Rounded, special, through, angled or boundary pads need separate checks. Does not classify the entire turn.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("--plan",action="store_true",help="millimetre plan rows instead of native mil dump")
    parser.add_argument("--nets",nargs="+")
    args=parser.parse_args()
    raw=args.source.read_bytes()
    board=json.loads(raw)
    if args.plan:
        rows=board
    else:
        need(board["capture"]["identityVerified"] is True,"unverified PCB dump")
        rows=records(board)
    result=scan(rows,args.nets)
    if not args.plan:
        result=locate_pads(board,result)
    result.update(sha256=hashlib.sha256(raw).hexdigest(),source="plan" if args.plan else "readback")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(1 if result["review"] else 0)
