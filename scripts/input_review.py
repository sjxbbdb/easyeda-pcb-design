"""Verify offline source containers, work-in-progress pin tables and supply scenarios."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def source(path):
    with path.open("rb") as f:
        header = f.read(16)
        f.seek(0)
        digest = sha256()
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    result = {
        "file": path.name,
        "sha256": digest.hexdigest(),
        "bytes": path.stat().st_size,
    }
    suffix = path.suffix.lower()
    if suffix in (".zip", ".epro2"):
        if not header.startswith(b"PK\x03\x04"):
            raise ValueError(f"{path.name} 不是 ZIP，检查重定向、HTML 登录页及实际文件")
        with ZipFile(path) as z:
            items = z.infolist()
            if not any(not i.is_dir() and i.file_size for i in items) or len(
                set(z.namelist())
            ) != len(items):
                raise ValueError("empty or duplicate archive members")
            if sum(i.file_size for i in items) > 2**30:
                raise ValueError("archive larger than offline screening limit")
            bad = z.testzip()
            if bad:
                raise ValueError("invalid CRC " + bad)
            result["members"] = z.namelist()
    elif suffix == ".pdf":
        if not header.startswith(b"%PDF-"):
            raise ValueError(f"{path.name} invalid PDF signature")
        with path.open("rb") as f:
            f.seek(max(path.stat().st_size - 2048, 0))
            if b"%%EOF" not in f.read():
                raise ValueError("missing PDF EOF")
    elif suffix == ".png":
        if not header.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"{path.name} invalid PNG signature")
    else:
        raise ValueError("unsupported file type " + suffix)
    return result


def pins(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        if reader.fieldnames != ["ref", "pin", "state", "net", "source"]:
            raise ValueError("bad pin header")
        out = {}
        for line, row in enumerate(reader, 2):
            if None in row or None in row.values():
                raise ValueError(f"bad cells at {line}")
            r, p, state, n, s = (x.strip() for x in row.values())
            key = (r, p)
            if (
                key in out
                or not all([r, p, s])
                or state not in ("net", "nc", "unknown", "logical")
            ):
                raise ValueError(f"duplicate, incomplete or invalid pin at {line}")
            if (state in ("net", "logical")) != bool(n) or n.casefold() in (
                "-",
                "?",
                "tbd",
                "todo",
                "待定",
            ):
                raise ValueError(f"inconsistent net at {line}")
            out[key] = (state, n, s)
        return out


def review(root, stage, out, data):
    table = root / "pins-work.tsv"
    accepted = pins(root / "pins.tsv")
    work = pins(table) if table.exists() else accepted
    level = stage not in ("brief", "architecture")

    def flag(k, reason, hard=True):
        out["gaps" if hard else "open"].append([k, reason])

    if not work or not any(v[0] == "net" for v in work.values()):
        flag("pins", "no connected pins")
    count = {
        s: sum(1 for v in work.values() if v[0] == s)
        for s in ("net", "nc", "unknown", "logical")
    }
    out["pinStates"] = count
    for key, val in work.items():
        if val[0] in ("unknown", "logical"):
            flag(".".join(key), val[0] + ": " + val[2], level)
        elif key not in accepted:
            flag(".".join(key), "missing in pins.tsv", level)
    for key, v in accepted.items():
        if v[0] not in ("net", "nc") or work.get(key, ())[:2] != v[:2]:
            flag(".".join(key), "unapproved state or conflict with work table")
    relation = root / "verification.tsv"
    if not relation.is_file():
        flag("verification.tsv", "missing block to pin and acceptance mapping")
        return
    checks = {r["id"]: r for r in data["checks"]}
    blocks = {r["id"]: r for r in data["blocks"]}
    with relation.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        if reader.fieldnames != ["block", "refs", "due", "checks", "rationale"]:
            raise ValueError("bad verification header")
        seen = set()
        non_hw = set()

        def split(t):
            return {x.strip() for x in t.split(",") if x.strip()}

        for row in reader:
            if None in row or None in row.values():
                raise ValueError("invalid verification row")
            b, refs, due, ids, why = (v.strip() for v in row.values())
            if (
                b not in blocks
                or b in seen
                or due
                not in ("architecture", "schematic", "pcb", "prototype", "release")
                or not why
            ):
                raise ValueError("invalid block, due or rationale " + b)
            seen.add(b)
            if refs == "-":
                if due == "architecture":
                    non_hw.update(split(ids))
                else:
                    flag(b, "only record-only architecture blocks may omit components")
            elif not split(refs):
                flag(b, "no component references")
            else:
                for r in split(refs):
                    if not any(k[0] == r and v[0] == "net" for k, v in work.items()):
                        flag(b, "missing connected pins for " + r)
            if not split(ids):
                flag(b, "no acceptance check")
            for check in split(ids):
                c = checks.get(check)
                if (
                    not c
                    or c["due"] != due
                    or not (split(c["needs"]) & split(blocks[b]["needs"]))
                ):
                    flag(b, "unrelated or wrong-stage check " + check)
    for k in sorted(blocks.keys() - seen):
        flag(k, "unmapped block")
    for n in data["needs"]:
        if (
            n["priority"] == "must"
            and n["status"] != "deferred"
            and not any(
                n["id"] in split(c["needs"]) and c["due"] in ("prototype", "release")
                for c in checks.values()
            )
            and not any(
                n["id"] in split(c["needs"])
                and c["due"] == "architecture"
                and c["status"] == "pass"
                and c["id"] in non_hw
                for c in checks.values()
            )
        ):
            flag(n["id"], "no prototype/release check for hardware requirement")


def num(v, zero=False):
    if (
        type(v) not in (int, float)
        or not math.isfinite(v)
        or v < 0
        or (v == 0 and not zero)
    ):
        raise ValueError("invalid numeric input")
    return v


def eff(x):
    if num(x) > 1:
        raise ValueError("efficiency must be in (0,1]")
    return x


def power(d):
    """All rails are fed by one bus. List leaf loads once, including any child conversion losses."""
    result = {}
    if not d["cases"] or not d["rails"]:
        raise ValueError("empty rail or case data")
    loads = {}
    for rail in d["rails"]:
        if not rail["loads_A"]:
            raise ValueError("empty rail")
        for k, v in rail["loads_A"].items():
            if not k or k in loads:
                raise ValueError("duplicate load " + k)
            loads[k] = num(v) * num(rail["volts"]) / eff(rail["eta"])
    for case in d["cases"]:
        name = case["id"]
        if not name or name in result:
            raise ValueError("invalid case id")
        which = case["active"]
        if which == "all":
            which = list(loads)
        if (
            not isinstance(which, list)
            or not which
            or len(set(which)) != len(which)
            or set(which) - loads.keys()
        ):
            raise ValueError("bad active loads")
        w = sum(loads[k] for k in which)
        i = (
            (w + num(case["charge_W"], True))
            / eff(case["source_eta"])
            / num(case["input_V"])
        )
        limit = case["limit_A"]
        margin = None if limit is None else num(limit, True) - i
        result[name] = {
            "bus_W": w,
            "bus_A": w / num(case["bus_V"]),
            "source_A": i,
            "headroom_A": margin,
            "status": "unknown"
            if margin is None
            else ("over" if margin < 0 else "within_estimate"),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("files").add_argument("paths", type=Path, nargs="+")
    sub.add_parser("power").add_argument("case", type=Path)
    a = parser.parse_args()
    try:
        r = (
            power(json.loads(a.case.read_text(encoding="utf-8")))
            if a.action == "power"
            else [source(p) for p in a.paths]
        )
        print(json.dumps(r, ensure_ascii=False, indent=2, allow_nan=False))
        return int(
            a.action == "power"
            and any(v["status"] != "within_estimate" for v in r.values())
        )
    except (ValueError, OSError, BadZipFile, RuntimeError, KeyError, TypeError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
