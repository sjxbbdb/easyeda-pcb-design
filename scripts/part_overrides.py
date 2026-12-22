"""Review overrides in a normalized instance ledger. Missing and explicitly cleared fields differ."""
import argparse
import json
from pathlib import Path
import sys

FIELDS = ("Value", "Manufacturer Part", "Supplier Part")


def clean(s):
    return isinstance(s, str) and bool(s) and s == s.strip()


def unique(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"duplicate field {key}")
        obj[key] = value
    return obj


def ledger(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected nonempty list")
    seen, changes = set(), []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"ref", "source", "device", "instance"}:
            raise ValueError("expected ref, source, device, instance")
        ref, source = row["ref"], row["source"]
        if not clean(ref) or ref in seen or not clean(source):
            raise ValueError("duplicate or empty ref, or empty source")
        seen.add(ref)
        base, local = row["device"], row["instance"]
        for fields in (base, local):
            if not isinstance(fields, dict) or set(fields) - set(FIELDS):
                raise ValueError(f"unexpected fields at {ref}")
            if any(v != "" and not clean(v) for v in fields.values()):
                raise ValueError(f"ambiguous attribute at {ref}")
        if not any(base.values()) and not any(local.values()):
            raise ValueError(f"no usable value or part at {ref}")
        diff = [k for k in FIELDS if k in local and local[k] != base.get(k)]
        if not diff:
            continue
        merged = {**base, **local}
        inherited = []
        if "Value" in diff or "Manufacturer Part" in diff:
            inherited = [k for k in FIELDS[1:] if merged.get(k) and merged[k] == base.get(k)]
        changes.append({"ref":ref, "source":source, "changed":diff, "device":base,
                        "instance":local, "merged_for_review":merged,
                        "check_inherited_identifiers":inherited,
                        "cleared":[k for k in diff if local[k] == ""]})
    return {"reviewed":len(seen), "requires_review":changes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("json_file", type=Path)
    args = parser.parse_args()
    try:
        obj = json.loads(args.json_file.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        result = ledger(obj)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["requires_review"] else 0

if __name__ == "__main__":
    sys.exit(main())
