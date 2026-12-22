"""Audit annotated I2C addresses against supplied device and strap evidence, offline."""
import argparse
import itertools
import json
from pathlib import Path
import re
import sys


def number(value):
    if type(value) is int and 0 <= value <= 255:
        return value
    if isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,2}", value):
        return int(value, 16)
    raise ValueError("use a byte as a JSON integer or a 0x-prefixed hex string")


def address(value):
    x = number(value)
    if not 8 <= x <= 119:
        raise ValueError("only ordinary 7-bit unicast I2C targets are supported")
    return x


def fmt(x):
    return f"0x{x:02X}"


def field(row, name):
    item = row.get(name)
    if not isinstance(item, str) or not item.strip() or item.strip() != item:
        raise ValueError(f"missing or malformed {name}")
    return item


def check(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected a non-empty array for one operating state")
    evidence, devices, issues = [], {}, []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected an object per component")
        ref, bus, kind = (field(row, k) for k in ("ref", "bus", "form"))
        for key in ("mpn", "source", "observation"):
            field(row, key)
        if ref in devices:
            raise ValueError(f"duplicate ref {ref}")
        if kind not in ("addr7", "write8", "read8"):
            raise ValueError(f"{ref}: specify addr7, write8 or read8")
        choices = row.get("allowed7")
        if not isinstance(choices, list) or not choices or 'selected7' not in row:
            raise ValueError(f"{ref}: provide allowed7 and selected7 (null if unknown)")
        possible = {address(a) for a in choices}
        if len(possible) != len(choices):
            raise ValueError(f"{ref}: duplicate allowed address")
        if row["selected7"] is not None:
            actual = address(row["selected7"])
            field(row, "selection_source")
            if actual not in possible:
                raise ValueError(f"{ref}: selection contradicts allowed7")
            possible = {actual}
        if len(possible) > 1:
            issues.append(dict(ref=ref, code="selection_unresolved"))
        devices[ref] = bus, possible
        raw = number(row.get("value"))
        decoded = raw
        if kind == "addr7":
            if raw >= 128:
                decoded = None
                issues.append(dict(ref=ref, code="not_7bit", value=fmt(raw)))
            elif not 8 <= raw <= 119:
                issues.append(dict(ref=ref, code="reserved", value=fmt(raw)))
        else:
            if (raw & 1) != int(kind == "read8"):
                issues.append(dict(ref=ref, code="wrong_rw", form=kind, value=fmt(raw)))
            decoded = raw >> 1
        if decoded is not None and decoded not in possible:
            issues.append(dict(ref=ref, code="address_mismatch", decoded7=fmt(decoded)))
        evidence.append(dict(ref=ref, bus=bus, form=kind, value=fmt(raw),
                             decoded7=None if decoded is None else fmt(decoded),
                             possible7=[fmt(n) for n in sorted(possible)]))
    # Even a bad legend must not suppress a conflict between physical addresses.
    for (ra, (ba, a)), (rb, (bb, b)) in itertools.combinations(devices.items(), 2):
        if ba == bb and a & b:
            code = "collision" if len(a) == len(b) == 1 else "possible_collision"
            issues.append(dict(code=code, refs=[ra, rb], bus=ba,
                               overlap7=[fmt(n) for n in sorted(a & b)]))
    return dict(scope="supplied_annotations_one_state", records=evidence, issues=issues)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    args = cli.parse_args()
    try:
        report = check(json.loads(args.input.read_text(encoding="utf-8"), object_pairs_hook=unique))
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report["issues"]))


if __name__ == "__main__":
    sys.exit(main())
