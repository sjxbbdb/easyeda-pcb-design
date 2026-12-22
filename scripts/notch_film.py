"""Offline CAM check for edge_notch plans, EasyEDA metric absolute 4.5 GKO only."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

from edge_notch import MIL


def verify(raw, plan):
    """Require the one ordered contour with tangent quarter circles, to 0.02 um."""
    step = 2e-5
    def expect(b, why):
        if not b:
            raise ValueError(why)
    source = plan["source_mil"]
    records = []
    lines = [s.strip() for s in raw.splitlines() if s.strip() and not s.startswith("G04 ")]
    expect(lines[:2] == ["%FSLAX45Y45*%", "%MOMM*%"] and lines[-1] == "M02*", "unsupported GKO")
    i = 2
    while i < len(lines) and re.fullmatch(r"%ADD\d+C,[0-9.]+\*%", lines[i]):
        i += 1
    expect(2 < i and i+1 < len(lines) and lines[i] == "G75*" and re.fullmatch(r"G54D\d+\*", lines[i+1]), "unexpected GKO header")
    for s in lines[i+2:-1]:
        k = re.fullmatch(r"G0([123])X(-?\d+)Y(-?\d+)(?:I(-?\d+)J(-?\d+))?D0([12])\*", s)
        expect(k, "unrecognized or extra GKO geometry")
        mode, x, y, a, b, pen = k.groups()
        expect((mode == "1") == (a is None), "arc format")
        expect(pen == ("2" if not records else "1"), "multiple or missing contours")
        records.append((mode, (int(x)/1e5, int(y)/1e5), (int(a or 0)/1e5, int(b or 0)/1e5)))
    expect(len(records) == 17 and records[0][0] == "1", "segment count")
    def point(k):
        return source[k]*MIL, source[k+1]*MIL
    expect(math.dist(records[0][1], point(0)) < step and records[0][1] == records[-1][1], "profile start/closure")
    prev = records[0][1]
    k = 2
    radii, t = [], []
    for mode, xy, ij in records[1:]:
        dx, dy = (b-a for a, b in zip(prev, xy))
        if source[k] == "L":
            expect(mode == "1" and ((dx == 0) != (dy == 0)), "axis segment")
            v = (dx,dy)
            t.append((v,v))
            k += 1
        else:
            expect(source[k] == "ARC" and abs(source[k+1]) == 90, "plan arc")
            sign = 1 if source[k+1] > 0 else -1
            expect(mode == ("3" if sign == 1 else "2"), "arc direction")
            i, j = ij
            r = math.hypot(i,j)
            expect(r > step and math.dist((dx-i,dy-j),(sign*j,-sign*i)) < step, "arc centre/radius")
            t.append(((sign*j,-sign*i),(i,j)))
            radii.append(round(r,5))
            k += 2
        expect(math.dist(xy,point(k)) < step, "profile endpoint")
        k += 2
        prev = xy
    expect(len(radii) == 8 and k == len(source),"path length")
    for (_,u),(v,_) in zip(t, t[1:]+t[:1]):
        expect(abs(u[0]*v[1]-u[1]*v[0]) < step and u[0]*v[0]+u[1]*v[1] > 0, "non-tangent join")
    return dict(segments=8, arcs=8, radii_mm=radii, closed=True, tangent=True,
                sha256=hashlib.sha256(raw.encode()).hexdigest())


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("gerber_zip",type=Path)
    p.add_argument("plan",type=Path)
    args=p.parse_args()
    with ZipFile(args.gerber_zip) as z:
        name="Gerber_BoardOutlineLayer.GKO"
        if z.namelist().count(name)!=1:
            raise ValueError("missing or duplicate outline")
        print(json.dumps(verify(z.read(name).decode(),json.loads(args.plan.read_text())),indent=2))
