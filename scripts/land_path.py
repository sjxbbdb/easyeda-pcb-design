"""Single-face EasyEDA Gerber pad path diagnostic, centre coordinates in board-top mm.
Checks the drawn copper on one face. Does not follow plated holes or infer current.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

from shapely import Point
from board_data import need
from copper_film import Film, parts


def check(film, points, tolerance):
    need(len(points)==3 and all(len(p)==2 and all(map(math.isfinite,p)) for p in points),
         "three finite pad centres needed")
    need(math.isfinite(tolerance) and 0<tolerance<=0.05, "invalid centre lookup tolerance")
    chosen=[]
    for point in points:
        matches=[(xy,land) for xy,land in film.flashes.get("Pad",[]) if math.dist(point,xy)<=tolerance]
        need(len(matches)==1, "missing or ambiguous pad flash")
        chosen.append(matches[0])
    (a,first),(m,land),(b,last)=chosen
    need(len({a,m,b})==3 and not land.intersects(first) and not land.intersects(last)
         and not first.intersects(last), "repeated or touching pads")
    need(all(g.contains(Point(xy)) and film.copper.covers(g) for xy,g in chosen),
         "unsupported clipped pad")
    def locate(g):
        pieces=parts(g)
        def island(xy):
            found=[i for i,p in enumerate(pieces) if p.contains(Point(xy))]
            need(len(found)==1,"ambiguous island at pad")
            return found[0]
        return island(a),island(b)
    i,j=locate(film.copper)
    need(i==j and any(p.contains(Point(a)) and p.contains(Point(m)) for p in parts(film.copper)),
         "three pads not initially connected on this face")
    u,v=locate(film.copper.difference(land))
    return dict(flash_centres_mm=[a,m,b],removed_bounds_mm=land.bounds,
                same_face_bypass=u==v,
                scope="Nominal single face only. Check other layers, drills, return path and electrical performance separately.")


def examine(path,side,points,tol):
    name={"Top":"Gerber_TopLayer.GTL","Bottom":"Gerber_BottomLayer.GBL"}[side]
    with ZipFile(path) as z:
        need([n for n in z.namelist() if n.upper().endswith(name[-4:])]==[name],"missing or ambiguous layer")
        need(z.getinfo(name).file_size<=64*1024**2,"large layer")
        data=z.read(name)
    raw=data.decode("utf-8-sig").replace("\r\n","\n")
    need(raw.count("M02*")==1,"ambiguous end of film")
    return dict(side=side,layer_sha256=sha256(data).hexdigest(),**check(Film(raw),points,tol))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--side",required=True,choices=["Top","Bottom"])
    for arg in ["source","land","destination"]:
        p.add_argument("--"+arg,required=True,type=float,nargs=2,metavar=("X","Y"))
    p.add_argument("--tol-mm",required=True,type=float,help="Lookup only, never enlarges copper.")
    a=p.parse_args()
    try:
        result=examine(a.archive,a.side,[a.source,a.land,a.destination],a.tol_mm)
    except (ValueError,KeyError,IndexError,TypeError,OSError,BadZipFile) as exc:
        print("Input refused: "+str(exc),file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result,indent=2,allow_nan=False))
    sys.exit(int(result["same_face_bypass"]))
