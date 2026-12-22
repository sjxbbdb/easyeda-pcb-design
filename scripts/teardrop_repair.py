"""Reconcile native teardrop removal against superseded refs. Read-only.
The old report may have bad refs. The new one must be clean. Never waives geometry changes.
"""
from pathlib import Path
from zipfile import BadZipFile
import argparse
import json

from assembly_windows import digest, read
from board_data import documents, need
from route_cam import check
from teardrop_delta import compare, read_set


def reconcile(before, after, stale):
    delta = compare(before, after)
    need(not delta["exact_duplicates"] and not delta["locked_change"], "duplicated or locked change")
    dead = {z["id"] for z in stale}
    need(bool(dead) and len(dead) == len(stale), "missing or ambiguous invalid reference list")
    deleted = {t["id"]: t["definition"] for t in delta["removed"]}
    need(dead <= deleted.keys(), "an invalid definition was retained")
    for z in stale:
        old = deleted[z["id"]]
        need(z["layer"] == old["layerId"] and z["net"] == old["netName"] and
             z["bad_refs"] and set(z["bad_refs"]) <= set(old["refs"]), "stale metadata mismatch")
    def match(t):
        return t["netName"], t["layerId"], tuple(t["refs"])
    def index(rows):
        d = {}
        for i, t in rows:
            key = match(t)
            need(key not in d, "ambiguous reference pair")
            d[key] = i, t
        return d
    orig = index((i, v) for i, v in deleted.items() if i not in dead)
    new = index((v["id"], v["definition"]) for v in delta["added"])
    need(set(orig) == set(new), "reference pair, layer or net changed beyond the old stale set")
    changes = []
    for k, (i, a) in orig.items():
        j, b = new[k]
        p, q = a["path"], b["path"]
        need({t:v for t,v in a.items() if t != "path"} == {t:v for t,v in b.items() if t != "path"}
             and len(p) == len(q), "metadata or path structure changed")
        diffs = []
        for n, (u,v) in enumerate(zip(p,q)):
            if u == v:
                continue
            need(not isinstance(u, str) and not isinstance(v, str), "path command changed")
            unit = "degree" if n and p[n-1] == "ARC" else "mil"
            diffs.append(dict(index=n, unit=unit, before=u, after=v, delta=abs(u-v)))
        changes.append(dict(old_id=i,new_id=j,net=k[0],layer=k[1],refs=list(k[2]),differences=diffs))
    return dict(before=len(before), after=len(after), exact=delta["matched"], stale_removed=sorted(dead),
                changed_paths=changes, review_required=True,
                scope="Changed definitions only. Review every changed outline, copper, DRC, protected geometry and unaffected documents independently.")


def audit(paths):
    need(len(paths)==8, "need before and after dump, archive, Gerber and route_cam receipt")
    hashes = list(map(digest,paths))
    board, native, film, receipt = paths[:4]
    a, after, warnings = read_set(*paths[4:])
    cap = read(board)["capture"]
    need(a == [cap["projectUuid"],cap["documentUuid"]] and read(board)["project"] == a[0]
         and cap["documentType"] == "pcb" and cap["identityVerified"] is True, "wrong project or PCB")
    saved = read(receipt)
    need(saved["pcb"] == a[1] and len({p.name for p in paths[:4]}) == 4, "ambiguous baseline")
    computed = check(board, native, film, list(saved["reference_L2"]))
    need(json.loads(json.dumps(computed,allow_nan=False)) == saved,"baseline receipt mismatch")
    docs = [d for m,d in documents(native) if m["docType"] == "PCB" and m["uuid"] == a[1]]
    need(len(docs)==1 and len(docs[0]["TEARDROP"])==saved["native_teardrops"],"wrong prior PCB")
    result = reconcile(docs[0]["TEARDROP"],after,saved["unresolved_references"])
    need(list(map(digest,paths)) == hashes,"evidence changed")
    return dict(result, identity=a, upstream=warnings, input_sha256=hashes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs=8, help="board source CAM route_cam receipt for before, then after")
    try:
        print(json.dumps(audit(parser.parse_args().paths),indent=2,allow_nan=False))
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OSError, BadZipFile) as exc:
        parser.error(str(exc))
    raise SystemExit(1)  # A repair always needs review.
