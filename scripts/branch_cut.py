"""Validate expected contact groups after single-land cuts on one outer-layer net.

Accept straight runs and ordinary single rectangular SMT pads. Include actual
flashes, fillets and drills from the matching EasyEDA Pro CAM. No EDA writes.
"""
import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from zipfile import ZipFile

from board_data import LAYERS, need
from copper_film import FILES, Film, parts
from footprint_cam import drills
from land_cut import rectangle, match
from return_vias import drill_union, strict


def grouping(groups, contacts):
    need(type(groups) is list and len(groups) >= 2 and
         all(type(row) is list and row and all(type(t) is str and t for t in row) for row in groups),
         "expected at least two nonempty lists of contact addresses")
    flat = sum(groups, [])
    need(len(flat) == len(set(flat)) and set(flat) == contacts,
         "every remaining physical contact must occur exactly once")
    return sorted(sorted(row) for row in groups)


def groups_after_cut(face, lands, cut, extra):
    other = {k: p for k,p in lands.items() if k != cut}
    area = lands[cut].buffer(extra, quad_segs=64) if extra else lands[cut]
    need(all(area.disjoint(p) for p in other.values()), "cut would intersect another contact")
    pieces = parts(face.difference(area))
    found = {}
    for name, pad in other.items():
        hits = [i for i, piece in enumerate(pieces) if piece.covers(pad)]
        need(len(hits)==1, "missing or ambiguous contact after cut")
        found.setdefault(hits[0], []).append(name)
    return sorted(sorted(row) for row in found.values())


def inspect_face(film, lands, cuts):
    need(len(lands)>=3 and type(cuts) is dict and cuts and set(cuts)<=set(lands),
         "missing, empty or unknown cut")
    need(all(x.disjoint(y) for x,y in combinations(lands.values(),2)), "overlapping lands")
    faces = [g for g in parts(film) if all(g.covers(p) for p in lands.values())]
    need(len(faces)==1,"not one complete island before cut")
    rows=[]
    for pad, groups in cuts.items():
        expected = grouping(groups,set(lands)-{pad})
        samples=[]
        for extra in (0,.015,.04):
            measured = groups_after_cut(faces[0],lands,pad,extra)
            samples.append(dict(extra_mm=extra, groups=measured, matched=measured==expected))
        rows.append(dict(pad=pad, expected=expected, samples=samples,
                         matched_all=all(s["matched"] for s in samples)))
    return rows


def inventory(board, meta, plan):
    strict(plan,"project pcb layer net cuts")
    cap = board["capture"]
    name, layer = plan["net"],plan["layer"]
    need(isinstance(name,str) and name and type(layer) is int and layer in (1,2), "outer net required")
    need(cap["identityVerified"] is True and cap["documentType"]=="pcb" and
         board["componentsAvailability"]=="available" and board["copperLayers"]==4 and
         plan["project"] and plan["project"]==cap["projectUuid"] and
         plan["pcb"] and plan["pcb"]==cap["documentUuid"]==meta["pcb"], "wrong board or identity")
    need(meta["group_counts"].get(name)==1 and
         not (meta["unresolved_references"] or meta["mixed"] or meta["unclaimed"] or meta["disjoint"]),
         "unresolved CAM connectivity")
    need(not any(x["row"][1]==name for x in meta["archive_only"]), "archive-only copper on target net")
    c=board["copper"]
    need(all(v=="available" for v in c["availability"].values()) and c["availability"].get("routing")=="available",
         "incomplete copper inventory")
    need(not any(r.get("net")==name for k in ("arcs","pours","poured","fills","vias") for r in c[k]),
         "unsupported copper, via or pour on target net")
    signals = [r for r in c["lines"] if r["net"]==name]
    need(signals and all(r["layer"]==layer for r in signals),"missing or multiple signal faces")
    pads={}
    for u in board["components"]:
        for p in u["pads"]:
            if p["net"]!=name:
                continue
            key = u["designator"]+"."+p["padNumber"]
            need(key not in pads and p["layer"]==layer and p["primitiveId"],
                 "ambiguous land or unsupported layer")
            pads[key]=p
    need(len({p["primitiveId"] for p in pads.values()})==len(pads) and len(pads)>=3,
         "missing or repeated physical ID")
    return pads


def run(dump, cam, groups, config):
    sources = {k:sha256(p.read_bytes()).hexdigest() for k,p in
               (("dump",dump),("artwork",cam),("groups",groups),("config",config))}
    board, meta, plan = [json.loads(p.read_text(encoding="utf-8-sig")) for p in (dump,groups,config)]
    need(meta["sha256"][dump.name]==sources["dump"] and meta["sha256"][cam.name]==sources["artwork"],
         "capture or artwork hash mismatch")
    pads=inventory(board,meta,plan)
    with ZipFile(cam) as z:
        def read(name):
            need(z.namelist().count(name)==1, "missing or repeated artwork")
            return z.read(name).decode("utf-8-sig")
        art=Film(read(FILES[LAYERS[plan["layer"]]]))
        holes = drills(read("Drill_NPTH_Through.DRL"))+drills(read("Drill_PTH_Through.DRL"))
    lands={k:match(rectangle(v),art.flashes["Pad"]) for k,v in pads.items()}
    rows=inspect_face(art.copper.difference(drill_union(holes)),lands,plan["cuts"])
    return dict(project=plan["project"],pcb=plan["pcb"],net=plan["net"],layer=plan["layer"],
                inputs=sources,land_ids={k:v["primitiveId"] for k,v in pads.items()},rows=rows,
                scope="Nominal single-face connectivity after each independent cut. Margins are sensitivity samples, not process limits. No PDN or manufacturing sign-off.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("dump","cam","groups","config"):
        parser.add_argument(k,type=Path)
    try:
        report=run(**vars(parser.parse_args()))
        print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    except (KeyError,TypeError,ValueError,OSError,IndexError) as exc:
        parser.error(str(exc))
    raise SystemExit(int(any(not row["matched_all"] for row in report["rows"])))
