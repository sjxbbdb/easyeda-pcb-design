"""Four-layer EasyEDA trace gap and parallel-span screen. Round through vias only."""
import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from math import hypot
from pathlib import Path
from shapely import LineString, Point
from shapely.ops import nearest_points
from board_data import need, number
from route_receipt import records


def projected(a, b):
    """Common axial extent of one parallel primitive pair. Never add across pairs."""
    (x,y),(u,v) = a.coords
    (s,t),(p,q) = b.coords
    dx, dy = u-x, v-y
    length = hypot(dx,dy)
    if abs(dx*(q-t)-dy*(p-s)) > 1e-5*length*b.length:
        return 0.
    lo, hi = sorted((((i-x)*dx+(j-y)*dy)/length for i,j in b.coords))
    return max(0., min(hi,length)-max(0.,lo))


def selected(data, spec):
    meta, c = data["capture"], data["copper"]
    need(data["project"] == meta["projectUuid"] == spec["project"]
         and meta["documentUuid"] == spec["pcb"] and meta["documentType"] == "pcb"
         and meta["identityVerified"] is True, "wrong board or unverified identity")
    need(data["copperLayers"] == 4 and c["arcsAvailable"] is True and c["arcs"] == [],
         "requires four layers and known, straight copper")
    return records(data)


def analyze(rows, spec):
    for key in ("project", "pcb", "source"):
        need(isinstance(spec[key], str) and spec[key].strip(), "missing identity or reference")
    width = number(spec["width_mm"])
    mult = [number(spec[k]) for k in ("lane_factor", "other_factor")]
    need(min(width,*mult)>0, "invalid nominal spacing rule")
    lanes, extra = spec["lanes"], spec["others"]
    need(isinstance(lanes,dict) and lanes and isinstance(extra,list)
         and (extra or len(lanes)>1), "supply lane and comparison groups")
    group = {}
    for label, names in [*lanes.items(), (None,extra)]:
        need(isinstance(names,list) and (label is None or (label.strip() and names)),
             "empty group")
        for name in names:
            need(isinstance(name,str) and name.strip() and name not in group, "invalid or reused net")
            group[name] = label
    tracks, seen = defaultdict(list), set()
    for i, (kind,n,l,w,*p) in enumerate(rows):
        if n not in group:
            continue
        need(number(w)>0 and all(number(x)==x for x in p), "invalid coordinates")
        if kind == "l":
            need(l in (1,2,15,16) and len(p)==4, "invalid track")
            g = LineString([p[:2],p[2:]])
            need(g.length>0, "zero span")
            if group[n] is not None:
                need(abs(w-width)<=1e-5, "lane width differs from spec")
            seen.add(n)
            layers = [l]
        else:
            need(kind=="v" and l==12 and len(p)==3 and 0<p[0]<w, "invalid through via")
            g, layers = Point(p[1:]), [1,2,15,16]
        for layer in layers:
            tracks[n,layer].append((kind,g,w/2,i))
    need(seen==set(group), "missing tracks for "+str(sorted(set(group)-seen)))
    forbid = spec.get("avoid_external_parallel",False)
    need(type(forbid) is bool, "avoid_external_parallel must be boolean")
    best, parallel, external = {}, [], []
    for n,m in combinations(sorted(group),2):
        if group[n]==group[m]:
            continue
        factor = mult[int(None in (group[n],group[m]))]
        limit = width*factor
        for layer in (1,2,15,16):
            for k,g,r,i in tracks.get((n,layer),[]):
                for h,f,s,j in tracks.get((m,layer),[]):
                    kind = ("trace_trace" if k==h=="l" else "via_via" if k==h else "trace_via")
                    key = (n,m,layer,kind)
                    gap = g.distance(f)-r-s
                    span = projected(g,f) if kind=="trace_trace" else 0.
                    is_close = gap < limit-1e-5
                    review = is_close and span>1e-5
                    check_external = forbid and None in (group[n],group[m]) and span>1e-5
                    if not review and not check_external and key in best and gap>=best[key]["gap_mm"]:
                        continue
                    a,b = nearest_points(g,f)
                    rec = dict(nets=[n,m], groups=[group[n],group[m]], layer=layer,
                               kind=kind, rows=[i,j], gap_mm=gap,
                               axes_mm=[[v.x,v.y] for v in (a,b)],
                               trace_limit_mm=limit if kind=="trace_trace" else None,
                               below_trace_limit=is_close if kind=="trace_trace" else None,
                               parallel_mm=span)
                    if key not in best or gap<best[key]["gap_mm"]:
                        best[key]=rec
                    if review:
                        parallel.append(rec)
                    if check_external:
                        external.append(rec)
    results = [best[k] for k in sorted(best)]
    return dict(spec=spec, minima=results, close_parallel=parallel,
                external_parallel=external,
                review_count=sum(r["below_trace_limit"] is True for r in results),
                scope="Minima per net pair, layer and primitive type. Indices are zero-based. "
                      "Nominal round strokes only. Parallel spans can overlap. Through vias appear on "
                      "each layer. Guard copper, pads, reference continuity and SI need separate checks.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dump",type=Path)
    cli.add_argument("spec",type=Path)
    a=cli.parse_args()
    raw, rules=a.dump.read_bytes(), a.spec.read_bytes()
    spec=json.loads(rules)
    report=analyze(selected(json.loads(raw),spec),spec)
    report["sha256"]={a.dump.name:sha256(raw).hexdigest(),a.spec.name:sha256(rules).hexdigest()}
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit(int(report["review_count"]>0 or bool(report["external_parallel"])))
