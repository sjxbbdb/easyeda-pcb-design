"""Check additive same-project EasyEDA Pro enet changes against an independent intent file."""
import argparse
import hashlib
import json
from pathlib import Path

from enet_lands import unique

FIELDS = ("Supplier Part", "Manufacturer Part", "Value", "FootprintName", "Add into BOM", "Convert to PCB")


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def clean(s):
    return isinstance(s, str) and bool(s) and s.strip() == s


def index(data, project):
    require(clean(project) and data["projectId"] == project and data["version"] == "2.0.0", "wrong project or enet version")
    parts, nets = {}, set()
    for uid, rec in data["components"].items():
        props = rec["props"]
        ref = props["Designator"]
        require(clean(uid) and clean(ref) and ref not in parts, "ambiguous part " + str(ref))
        for field in FIELDS[-2:]:
            require(props[field] in ("yes", "no"), "bad assembly flag " + ref)
        pins = rec["pinInfoMap"]
        require(pins, "empty pin map " + ref)
        mapping = {}
        for n, pin in pins.items():
            net = pin["net"]
            require(clean(n) and n == pin["number"] and (net == "" or clean(net)), "bad pin " + ref + "." + n)
            mapping[n] = net
            if net:
                nets.add(net)
        attrs = {k: props.get(k) for k in FIELDS}
        require(all(v is None or isinstance(v, str) for v in attrs.values()), "non-text part data " + ref)
        parts[ref] = (uid, mapping, attrs)
    require(parts, "empty enet")
    return parts, nets


def delta(before, after, project):
    a, na = index(before, project)
    b, nb = index(after, project)
    require(a.keys() <= b.keys(), "part removed or renamed")
    added, pins, changes = {}, {}, {}
    for ref, (uid, mapping, attrs) in sorted(b.items()):
        if ref not in a:
            added[ref] = dict(pins=mapping, attrs=attrs)
            continue
        old, oldmap, oldattrs = a[ref]
        require(uid == old and oldmap.keys() == mapping.keys(), "UID or pin set changed " + ref)
        c0, c1 = (src["components"][uid] for src in (before, after))
        require(c0["props"].get("Footprint") == c1["props"].get("Footprint"), "footprint ID changed " + ref)
        for n in mapping:
            p, q = c0["pinInfoMap"][n], c1["pinInfoMap"][n]
            require(p.get("name") == q.get("name"), "pin function label changed " + ref + "." + n)
            if mapping[n] != oldmap[n]:
                pins.setdefault(ref, {})[n] = [oldmap[n], mapping[n]]
        for k in FIELDS:
            if oldattrs[k] != attrs[k]:
                changes.setdefault(ref, {})[k] = [oldattrs[k], attrs[k]]
    for key in ("differentialPair", "netClass", "equalLengthNetGroup", "differentialPairGroups"):
        require(before.get(key) == after.get(key), "constraint change " + key)
    for src, nets in ((before, na), (after, nb)):
        r = src["designRule"]["netRule"]
        require(r.keys() == nets, "net rules do not cover exactly the named pins")
        for net in na ^ nb:
            if net in nets:
                require(r[net] == {"net": net, "ruleMap": {"TrackPhysics": ""}}, "non-default changed net " + net)
    def fixed(src):
        d = dict(src["designRule"])
        d["netRule"] = {n: d["netRule"][n] for n in na & nb}
        return d
    require(fixed(before) == fixed(after), "existing design rules changed")
    return dict(added=added, pins=pins, changes=changes)


def verify(baseline, candidate, plan):
    def read(p):
        raw = p.read_bytes()
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique), hashlib.sha256(raw).hexdigest()
    a, ha = read(baseline)
    b, hb = read(candidate)
    expect, hp = read(plan)
    require(set(expect) == {"project", "baselineSha256", "intent"} and expect["baselineSha256"] == ha, "wrong plan or baseline")
    observed = delta(a, b, expect["project"])
    require(observed == expect["intent"], "intent differs in " + ", ".join(
        k for k, v in observed.items() if v != expect["intent"].get(k)))
    return dict(matched=True, project=expect["project"], baselineSha256=ha, candidateSha256=hb, planSha256=hp,
                partCount=len(b["components"]), addedCount=len(observed["added"]),
                changedPins=sum(map(len, observed["pins"].values())), changedAttributes=len(observed["changes"]),
                scope="Listed pin nets and selected attributes only. Blank nets need separate NC review. Check physical footprints, native DRC, copper, BOM and assembly variants independently.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for argument in ("baseline", "candidate", "plan"):
        ap.add_argument(argument, type=Path)
    try:
        print(json.dumps(verify(**vars(ap.parse_args())), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        ap.error(str(exc))
