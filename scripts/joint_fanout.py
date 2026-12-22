"""Choose compatible, preselected one-via fanout candidates on outer layers.
Checks candidate pairs only. Static board obstacles and electrical constraints require separate review.
"""
import argparse
import json
import math
from pathlib import Path

EPS = 1e-9


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def number(x, positive=False):
    require(type(x) in (int, float) and math.isfinite(x) and
            (x > 0 if positive else x >= 0), "invalid dimension")
    return float(x)


def point(p):
    require(type(p) is list and len(p) == 2 and
            all(type(v) in (int, float) and math.isfinite(v) for v in p), "invalid point")
    return tuple(float(v) for v in p)


def name(x):
    require(type(x) is str and bool(x.strip()), "empty identifier")
    return x


def point_segment(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = max(0., min(1., ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def segment_distance(a, b, c, d):
    if cross(a,b,c)*cross(a,b,d) < 0 and cross(c,d,a)*cross(c,d,b) < 0:
        return 0.
    return min(point_segment(a,c,d), point_segment(b,c,d),
               point_segment(c,a,b), point_segment(d,a,b))


def parse(doc):
    require(type(doc) is dict and set(doc)=={"copper_gap_mm","drill_gap_mm",
            "hole_copper_gap_mm","requests"}, "invalid document fields")
    gaps = [number(doc[k]) for k in ("copper_gap_mm","drill_gap_mm","hole_copper_gap_mm")]
    rows = doc["requests"]
    require(type(rows) is list and 1 <= len(rows) <= 20, "need 1 to 20 requests")
    refs, nets, out = set(), set(), []
    for row in rows:
        require(type(row) is dict and set(row)=={"id","net","start","candidates"}, "invalid request fields")
        ref, net, start = name(row["id"]), name(row["net"]), point(row["start"])
        require(ref not in refs and net not in nets, "duplicate request or net")
        refs.add(ref)
        nets.add(net)
        cs = row["candidates"]
        require(type(cs) is list and 1 <= len(cs) <= 16, "need 1 to 16 candidates")
        ids, parsed = set(), []
        for c in cs:
            require(type(c) is dict and set(c)=={"id","layer","width_mm","via","path"}, "invalid candidate fields")
            ident = name(c["id"])
            require(ident not in ids and c["layer"] in ("top","bottom"), "duplicate id or invalid layer")
            ids.add(ident)
            v = c["via"]
            require(type(v) is dict and set(v)=={"xy","outer_mm","drill_mm"}, "invalid via")
            xy, outer, drill = point(v["xy"]), number(v["outer_mm"],True), number(v["drill_mm"],True)
            require(drill < outer, "drill must be smaller than via")
            require(type(c["path"]) is list and 2 <= len(c["path"]) <= 16, "need 2 to 16 path points")
            path = [point(p) for p in c["path"]]
            require(path[0]==start and path[-1]==xy and all(a!=b for a,b in zip(path,path[1:])),
                    "path must start at request and end at via without zero segments")
            length = sum(math.dist(a,b) for a,b in zip(path,path[1:]))
            parsed.append(dict(id=ident,layer=c["layer"],width=number(c["width_mm"],True),
                               xy=xy,outer=outer,drill=drill,path=path,length=length))
        out.append((ref,net,parsed))
    return gaps, out


def conflicts(a, b, gaps):
    copper, drill, hole_copper = gaps
    ar, br = a["outer"]/2, b["outer"]/2
    ah, bh = a["drill"]/2, b["drill"]/2
    aw, bw = a["width"]/2, b["width"]/2
    reasons = []
    distance = math.dist(a["xy"], b["xy"])
    if distance + EPS < ar+br+copper:
        reasons.append("via_copper")
    if distance + EPS < ah+bh+drill:
        reasons.append("drill_drill")
    if distance + EPS < max(ah+br, bh+ar)+hole_copper:
        reasons.append("hole_copper")
    aseg, bseg = list(zip(a["path"],a["path"][1:])), list(zip(b["path"],b["path"][1:]))
    av = min(point_segment(a["xy"],p,q) for p,q in bseg)
    bv = min(point_segment(b["xy"],p,q) for p,q in aseg)
    if av + EPS < ar+bw+copper or bv + EPS < br+aw+copper:
        reasons.append("via_track")
    if av + EPS < ah+bw+hole_copper or bv + EPS < bh+aw+hole_copper:
        reasons.append("hole_track")
    if a["layer"]==b["layer"]:
        d=min(segment_distance(p,q,r,s) for p,q in aseg for r,s in bseg)
        if d + EPS < aw+bw+copper:
            reasons.append("track_track")
    return reasons


def solve(doc, max_nodes=100000):
    require(type(max_nodes) is int and 1 <= max_nodes <= 1000000, "invalid node limit")
    gaps, rows = parse(doc)
    blocked, counts = set(), {}
    for i, (_,_,aa) in enumerate(rows):
        for j in range(i):
            for x,a in enumerate(aa):
                for y,b in enumerate(rows[j][2]):
                    why = conflicts(a,b,gaps)
                    if why:
                        blocked.add((i,x,j,y))
                        for w in why:
                            counts[w]=counts.get(w,0)+1

    def compatible(i,x,j,y):
        return (i,x,j,y) not in blocked if i>j else (j,y,i,x) not in blocked

    best, cost, nodes, truncated = None, math.inf, 0, False

    def visit(chosen, subtotal):
        nonlocal best, cost, nodes, truncated
        if nodes >= max_nodes:
            truncated=True
            return
        nodes += 1
        if len(chosen)==len(rows):
            key=tuple(rows[i][2][chosen[i]]["id"] for i in range(len(rows)))
            if subtotal < cost-EPS or (abs(subtotal-cost)<=EPS and (best is None or key<best[0])):
                best=(key,dict(chosen))
                cost=subtotal
            return
        choices=[]
        for i,(_,_,cs) in enumerate(rows):
            if i in chosen:
                continue
            viable=[x for x in range(len(cs)) if all(compatible(i,x,j,y) for j,y in chosen.items())]
            if not viable:
                return
            viable.sort(key=lambda x:(cs[x]["length"],cs[x]["id"]))
            choices.append((i,viable))
        lower=subtotal+sum(rows[i][2][xs[0]]["length"] for i,xs in choices)
        if lower > cost+EPS:
            return
        i,xs=min(choices,key=lambda v:(len(v[1]),rows[v[0]][0]))
        for x in xs:
            visit({**chosen,i:x},subtotal+rows[i][2][x]["length"])
            if truncated:
                return

    visit({},0.)
    selection=[] if best is None else [
        dict(request=ref,net=net,candidate=rows[i][2][best[1][i]]["id"],
             length_mm=rows[i][2][best[1][i]]["length"])
        for i,(ref,net,_) in enumerate(rows)]
    return dict(status="feasible" if best else ("unknown" if truncated else "infeasible"),
                optimal=best is not None and not truncated,nodes=nodes,
                total_length_mm=None if best is None else cost,selection=selection,
                conflict_counts=counts,
                scope="Pairwise outer-layer paths and through vias only. Static obstacles, pads, planes, return paths and native DRC require separate checks.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("--max-nodes",type=int,default=100000)
    args=cli.parse_args()
    try:
        result=solve(json.loads(args.input.read_text(encoding="utf-8-sig")),args.max_nodes)
    except (ValueError,KeyError,TypeError) as exc:
        cli.exit(2,str(exc)+"\n")
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit({"feasible":0,"infeasible":1,"unknown":2}[result["status"]])
