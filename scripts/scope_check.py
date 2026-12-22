"""Compare two EasyEDA Pro archives by native document and record. Never writes."""

import json
import hashlib
import argparse
import zipfile
from collections import Counter
from pathlib import Path


def inventory(path):
    docs = {}
    names = {}
    doc = None
    with zipfile.ZipFile(path) as f:
        found = [i for i in f.infolist() if i.filename.lower().endswith(".epru")]
        if len(found) != 1 or found[0].file_size > 128 * 1024**2:
            raise ValueError("Need one epru up to 128 MiB")
        with f.open(found[0]) as stream:
            for raw in stream:
                if not raw.strip():
                    continue
                h, sep, v = raw.rstrip(b"\r\n").partition(b"||")
                head = json.loads(h)
                k = head["type"]
                if not sep or (k != "BLOB" and not v.endswith(b"|")):
                    raise ValueError("Unsupported record")
                if k == "DOCHEAD":
                    meta = json.loads(v[:-1])
                    doc = meta["uuid"]
                    if not doc or doc in docs:
                        raise ValueError("Nonunique native document")
                    docs[doc] = Counter()
                    if meta["docType"] == "PCB":
                        names[doc] = None
                if doc is None:
                    raise ValueError("Unbound record")
                if k == "META" and doc in names:
                    names[doc] = json.loads(v[:-1])["title"]
                # Compare body and stable identity. Tickets describe serialization order.
                record = (k, head.get("id"), hashlib.sha256(v).hexdigest())
                docs[doc][record] += 1
    return docs, names


def compare(before, after, board, allowed):
    a, t = inventory(before)
    b, u = inventory(after)

    def match(names):
        sel = [k for k, title in names.items() if board in (title, k)]
        if len(sel) != 1:
            raise ValueError("PCB title or UUID is missing or ambiguous")
        return sel[0]

    target = match(t)
    if match(u) != target:
        raise ValueError("Target PCB changed identity")
    extra = sorted(
        k for k in a.keys() | b.keys() if k != target and a.get(k) != b.get(k)
    )

    def delta(x, y):
        c = Counter()
        for (kind, _, _), count in (x[target] - y[target]).items():
            c[kind] += count
        return c

    plus = delta(b, a)
    minus = delta(a, b)
    return dict(
        board=t[target],
        before_docs=len(a),
        after_docs=len(b),
        other_changed=extra,
        removed_or_replaced=minus,
        added_or_replaced=plus,
        unexpected_kinds=sorted((set(plus) | set(minus)) - set(allowed)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("--board", required=True)
    p.add_argument("--allow", nargs="+", default=[])
    a = p.parse_args()
    try:
        result = compare(a.before, a.after, a.board, a.allow)
    except (ValueError, TypeError, OSError, KeyError, zipfile.BadZipFile) as e:
        p.error(str(e))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(result["other_changed"] or result["unexpected_kinds"])))
