"""Create a small hardware project record or check traceability. Never edits EDA."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

ASSETS = Path(__file__).resolve().parents[1] / "assets"
STAGES = ("brief", "architecture", "schematic", "pcb", "prototype", "release")
COLUMNS = {
    "needs": "id priority status origin scenario requirement criterion",
    "blocks": "id needs implementation source location",
    "checks": "id needs due method procedure expected status revision evidence sha256",
}


def init(root, hardware=False):
    root.mkdir(exist_ok=False)
    for name, fields in COLUMNS.items():
        (root / (name + ".tsv")).write_text(
            "\t".join(fields.split()) + "\n", encoding="utf-8"
        )
    for name in (
        "brief.md",
        "design-log.md",
        "schematic-review.md",
        "bringup.md",
        "pins.tsv",
    ):
        shutil.copyfile(ASSETS / name, root / name)
    if hardware:
        shutil.copyfile(ASSETS / "verification.tsv", root / "verification.tsv")
    (root / "evidence").mkdir()


def table(path, header):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f, delimiter="\t", strict=True)
        if rows.fieldnames != header.split():
            raise ValueError(f"{path.name} expected columns {header}")
        seen = set()
        for n, row in enumerate(rows, 2):
            if None in row or None in row.values():
                raise ValueError(f"{path.name}:{n} invalid number of cells")
            row = {k: v.strip() for k, v in row.items()}
            key = row["id"]
            if not key or key in seen or "," in key or any(i.isspace() for i in key):
                raise ValueError(f"{path.name}:{n} invalid or duplicate ID {key!r}")
            seen.add(key)
            yield row


def check(root, stage, revision, hardware=False):
    if not revision.strip():
        raise ValueError("Supply a revision")
    data = {k: list(table(root / (k + ".tsv"), v)) for k, v in COLUMNS.items()}
    needs = {r["id"]: r for r in data["needs"]}
    out = {
        "stage": stage,
        "revision": revision,
        "counts": {k: len(v) for k, v in data.items()},
        "gaps": [],
        "open": [],
        "coverage": {},
    }
    level = STAGES.index(stage)

    def issue(key, msg, stop=True):
        out["gaps" if stop else "open"].append([key, msg])

    def required(r, fields, stop=True):
        for name in fields.split():
            if r[name].casefold() in (
                "",
                "-",
                "?",
                "tbd",
                "todo",
                "待定",
                "待确认",
                "未知",
            ):
                issue(r["id"], "missing " + name, stop)

    if not needs:
        issue("needs", "empty")
    for key, r in needs.items():
        if r["priority"] not in ("must", "should", "could") or r["status"] not in (
            "confirmed",
            "derived",
            "assumed",
            "deferred",
        ):
            raise ValueError(f"{key} priority or status")
        out["coverage"][key] = {"blocks": [], "checks": []}
        required(r, "origin scenario requirement")
        if r["status"] in ("assumed", "deferred"):
            issue(key, r["status"], r["priority"] == "must")
        if r["status"] != "deferred":
            required(r, "criterion", r["priority"] == "must")
    if not any(r["status"] != "deferred" for r in needs.values()):
        issue("needs", "no active needs")
    for group in ("blocks", "checks"):
        for r in data[group]:
            key = r["id"]
            owners = [s.strip() for s in r["needs"].split(",")]
            if any(k not in needs for k in owners) or len(set(owners)) != len(owners):
                issue(key, "unknown or duplicate requirement reference")
                continue
            for k in owners:
                out["coverage"][k][group].append(key)
                if needs[k]["status"] == "deferred":
                    issue(key, f"linked to deferred {k}")
            if group == "blocks":
                required(r, "implementation source", level >= 1)
                required(r, "location", level >= 2)
                continue
            if r["due"] not in STAGES or r["status"] not in (
                "planned",
                "pass",
                "fail",
                "blocked",
            ):
                raise ValueError(f"{key} bad due stage or status")
            required(r, "method procedure expected", level >= 1)
            due = STAGES.index(r["due"]) <= level
            if r["status"] != "pass":
                issue(key, r["status"], due or r["status"] == "fail")
                if r["status"] != "fail":
                    continue
            required(r, "revision evidence sha256")
            if r["revision"] != revision:
                issue(key, "result belongs to another revision")
            p = (root / r["evidence"]).resolve()
            if (
                not p.is_relative_to(root.resolve())
                or not p.is_file()
                or not p.stat().st_size
            ):
                issue(key, "missing/empty evidence or outside project")
            else:
                h = sha256()
                with p.open("rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                if h.hexdigest() != r["sha256"].lower():
                    issue(key, "evidence SHA-256 mismatch")
    for k, v in out["coverage"].items():
        r = needs[k]
        if r["status"] != "deferred":
            for name, ids in v.items():
                if not ids:
                    issue(k, "missing " + name, level >= 1 and r["priority"] == "must")
    if hardware and level >= 1:
        from input_review import review

        review(root, stage, out, data)
    out["scope"] = "hardware records" if hardware else "traceability only"
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="act", required=True)
    for name in ("init", "check"):
        q = sub.add_parser(name)
        q.add_argument("path", type=Path)
        if name == "init":
            q.add_argument(
                "--hardware",
                action="store_true",
                help="Include the block-to-pin and acceptance mapping template",
            )
        else:
            q.add_argument("--stage", choices=STAGES, required=True)
            q.add_argument("--revision", required=True)
            q.add_argument(
                "--hardware",
                action="store_true",
                help="Check pin, block and test coverage for a full hardware design",
            )
    a = p.parse_args()
    try:
        if a.act == "init":
            init(a.path, hardware=a.hardware)
            return 0
        d = check(a.path, a.stage, a.revision, a.hardware)
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return int(bool(d["gaps"]))
    except (ValueError, OSError, csv.Error) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
