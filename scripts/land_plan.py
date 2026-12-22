"""Read-only preflight of via -> rectangular supply land -> load on one face.
Use a complete line/via plan in route_receipt units with unchanged footprints.
Positive metal only. Final flashed pads, pours and teardrops require CAM review.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from shapely import LineString, Point, union_all

from board_data import need, number, LAYERS
from film_check import cut_test
from land_cut import rectangle
from route_receipt import records, verify


def predict(board, prior, delta, probe):
    capture = board["capture"]
    need(capture["identityVerified"] is True and capture["documentType"] == "pcb"
         and board["componentsAvailability"] == "available" and board["copperLayers"] == 4
         and capture["documentUuid"] and capture["documentUuid"] == probe["pcb"]
         and capture["projectUuid"] and capture["projectUuid"] == probe["project"],
         "wrong board, project or incomplete capture")
    need(set(delta) == {"moves","add","remove"} and delta["moves"] == {},
         "only line/via edits with fixed components are supported")
    need(all(isinstance(x,list) for x in (prior,delta["add"],delta["remove"])), "expected row lists")
    native = records(board)
    unassigned = [r for r in board["copper"]["vias"] if not r["net"]]
    need(all(v["locked"] is True for v in unassigned), "unassigned and unlocked via")
    need(all(t[1] for t in prior+delta["add"]+delta["remove"]), "netless plan record")
    verify(prior, [r for r in native if not (r[0]=="v" and not r[1])])
    rows = prior.copy()
    for row in delta["remove"]:
        need(rows.count(row) == 1, "unknown or non-unique removal")
        rows.remove(row)
    rows.extend(delta["add"])
    net = probe["net"]
    layer = probe["layer"]
    need(isinstance(net,str) and net and type(layer) is int and layer in (1,2), "outer supply net required")
    feed = probe["via_mm"]
    need(len(feed)==2, "feed must be a via centre")
    point = Point(*[number(v) for v in feed])
    lands = {}
    for component in board["components"]:
        for p in component["pads"]:
            if p["net"] != net or p["layer"] in (3-layer,15,16):
                continue
            pid = p["primitiveId"]
            need(pid and pid not in lands and p["layer"]==layer, "duplicate or unsupported land")
            lands[pid] = rectangle(p)
    a,b = probe["pad_id"],probe["load_id"]
    need(a != b and a in lands and b in lands, "missing or repeated pad on selected face")
    metal = list(lands.values())
    matches = []
    for row in rows:
        kind,n,side,*v = row
        need(isinstance(n,str) and type(side) is int and
             ((kind=="v" and side==12 and len(v)==4) or
              (kind=="l" and side in LAYERS and len(v)==5)), "unsupported record")
        w,*r = map(number,v)
        need(w>0, "nonpositive width")
        if kind=="v":
            bore,x,y = r
            need(0<bore<w, "invalid hole")
            g = Point(x,y)
            if n==net and point.distance(g)<.00001:
                matches.append(g)
        else:
            g = LineString([r[:2],r[2:]])
            need(g.length>0, "zero-length segment")
        if n==net and side in (12,layer):
            metal.append(g.buffer(w/2, quad_segs=64))
    need(len(matches)==1, "expected one supply via")
    start = matches[0]
    end = lands[b].centroid
    combined = union_all(metal)
    pieces = [g for g in getattr(combined,"geoms",[combined]) if g.covers(start) and g.covers(end)]
    need(len(pieces)==1 and pieces[0].covers(lands[a]), "not connected on this face before cut")
    return dict(probe=probe, skipped_locked_netless_vias=len(unassigned), feed_mm=list(start.coords[0]),
                checks=[dict(extra_mm=m, bypass=cut_test(pieces[0],start,end,lands[a],m))
                        for m in (0,.015,.04)],
                scope="Nominal same-face line, via disc and rectangular lands only. "
                      "No other layers, drills, fills, teardrops, DRC, current or release verdict.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("dump","prior","delta","probe"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    try:
        inputs = {key:p.read_bytes() for key,p in vars(args).items()}
        report = predict(*(json.loads(v.decode("utf-8-sig")) for v in inputs.values()))
        report["inputs"] = {k:sha256(v).hexdigest() for k,v in inputs.items()}
    except (KeyError,IndexError,ValueError,TypeError,OSError,OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    raise SystemExit(int(any(x["bypass"] for x in report["checks"])))
