"""Compare intended centre lines and round vias against fresh EasyEDA readback.
Supports additive typed pcb.line.create / pcb.via.create steps in mil only.
"""
from collections import defaultdict
from math import hypot, dist, isfinite
from pathlib import Path
import argparse
import json


def check(test, message):
    if not test:
        raise ValueError(message)


def via_size(outer, hole, rule):
    """Inputs are mil. Caller supplies the active per-net RADIUS rule context."""
    keys = ("minRadius","maxRadius","minInner","maxInner")
    check(all(type(x) in (float,int) and isfinite(x) and x > 0
              for x in (outer,hole,*(rule.get(k) for k in keys))), "missing radius rule or nonpositive diameter")
    check(hole < outer and 2*rule["minRadius"] <= outer <= 2*rule["maxRadius"]
          and 2*rule["minInner"] <= hole <= 2*rule["maxInner"], "via diameter violates native RADIUS limits")
    # Equal multiples of 0.2 mil avoid rounding the stored 0.1 mil radius.
    check(all(abs(v*5-round(v*5)) < 1e-6 for v in (hole,outer)), "choose an exactly representable via for the 0.1 mil radius host")


def verify(expected, actual, tolerance=.00001):
    """Rows use mm. Line = [l,net,layer,w,x1,y1,x2,y2], via = [v,net,12,d,h,x,y]."""
    check(0 < tolerance <= .0001, "invalid comparison tolerance")
    def split(rows):
        buckets = defaultdict(list)
        for k,n,l,*v in rows:
            check(isinstance(n,str) and type(l)==int and all(type(t) in (int,float) and isfinite(t) for t in v),"invalid record")
            if k=="l":
                check(len(v)==5 and v[0]>0 and dist(v[1:3],v[3:])>tolerance,"degenerate line")
            else:
                check(k=="v" and l==12 and len(v)==4 and v[0]>v[1]>0, "invalid via")
            buckets[k,n,l].append(v)
        return buckets
    a,b=split(expected),split(actual)
    check(a.keys()==b.keys(),"network or layer inventory mismatch")
    def gaps(row, others):
        w,x,y,u,v=row
        dx,dy=u-x,v-y
        length=hypot(dx,dy)
        spans=[]
        for z,i,j,k,h in others:
            if abs(w-z)>tolerance:
                continue
            def project(px,py):
                ex,ey=px-x,py-y
                return (dx*ex+dy*ey)/length, abs(dx*ey-dy*ex)/length
            p,ep=project(i,j)
            q,eq=project(k,h)
            # The far end of a longer, collinear line may amplify sub-micron rounding.
            # Compare the shared interval only. Both ends must lie on the other segment.
            a,b = max(0,min(p,q)), min(length,max(p,q))
            if b-a<=0:
                continue
            def offset(px,py):
                return (dx*(py-y)-dy*(px-x))/length
            s0,s1 = offset(i,j),offset(k,h)
            if max(abs(s0+(s1-s0)*(d-p)/(q-p)) for d in (a,b))<=tolerance:
                spans.append((a,b))
        end=0.
        for low,high in sorted(spans):
            if low > end+tolerance:
                break
            end=max(end,high)
        return length-end>tolerance
    for group,first in a.items():
        second=b[group]
        if group[0]=="v":
            rest=list(second)
            for u in first:
                opts=[r for r in rest if dist(r,u)<=tolerance]
                check(len(opts)==1, f"changed or ambiguous via {group} {u}")
                rest.remove(opts[0])
            check(not rest, f"extra via {group}")
        else:
            for one,two in ((first,second),(second,first)):
                for row in one:
                    check(not gaps(row,two),f"uncovered interval {group} {row}")
            total=lambda lines: sum(dist(v[1:3],v[3:]) for v in lines)
            check(abs(total(first)-total(second)) <= tolerance*max(1,len(first)+len(second)),f"length or duplication mismatch {group}")
    return dict(expected=len(expected),measured=len(actual),groups=len(a),tolerance_mm=tolerance,
                scope="Line coverage, widths and via inventory only. Verify pads, planes, DRC and CAM separately.")


def records(board):
    c=board["copper"]
    check(all(c["availability"][k]=="available" for k in ("routing","vias")),"incomplete copper")
    return [row(t,u) for t,key in (("l","lines"),("v","vias")) for u in c[key]]


def row(k,v):
    fields=("lineWidth","startX","startY","endX","endY") if k=="l" else ("diameter","holeDiameter","x","y")
    return [k,v["net"],v["layer"] if k=="l" else 12,*(v[q]*.0254 for q in fields)]


def compare(before, after, steps, rule):
    for b in (before,after):
        check(b["capture"]["identityVerified"] is True,"unverified capture")
    for key in ("documentUuid","projectUuid"):
        check(before["capture"][key] and before["capture"][key]==after["capture"][key],"board changed")
    for key in ("components","rules","outline","copperLayers"):
        check(before[key]==after[key],f"changed {key}")
    for key in ("arcs","fills","regions"):
        check(before["copper"][key]==after["copper"][key],f"changed {key}")
    planned=records(before)
    for s in steps:
        k={"pcb.line.create":"l","pcb.via.create":"v"}[s["action"]]
        obj=s["payload"]
        if k=="v":
            via_size(obj["diameter"],obj["holeDiameter"],rule)
        planned.append(row(k,obj))
    return verify(planned,records(after))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("before","after","playbook","radius"):
        p.add_argument(arg,type=Path)
    args=p.parse_args()
    a,b,c,d=[json.loads(x.read_text(encoding="utf-8-sig")) for x in vars(args).values()]
    print(json.dumps(compare(a,b,c["steps"],d),indent=2))
