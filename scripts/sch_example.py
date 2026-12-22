"""Offline EasyEDA schematic exercise. Compare generated and authored local drawings. No editor calls."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import argparse
import xml.etree.ElementTree as ET
from sch_audit import require, run, inspect_ir

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def move(src, x, y):
    p = deepcopy(src)
    for key, delta in (("x", x - p["x"]), ("y", y - p["y"])):
        p[key] += delta
        for pin in p["pins"]:
            pin[key] += delta
        for b in [p["bbox"]] + p.get("textBboxes", []):
            for k in ("min", "max"):
                b[k + key.upper()] += delta
    return p


def authored(base):
    """Local coordinates belong only to the included measured sample. No pose changes."""
    c = {
        k: deepcopy(base[k])
        for k in ("schemaVersion", "sheet", "keepouts", "connectivity")
    }
    pos = {"U1": (0, 0), "C2": (-170, -30), "C1": (90, -35), "C3": (160, -35)}
    ps = [move(m, *pos[m["designator"]]) for m in base["measurements"]]
    wires = []
    flags = []

    def path(net, *pts):
        wires.extend(dict(net=net, points=[a, b]) for a, b in zip(pts, pts[1:]))

    def marker(net, x, y, kind, way):
        anchor = dict(type="wire_tree", net=net, x=x, y=y)
        flags.append(
            dict(
                kind=kind,
                net=net,
                pinX=x,
                pinY=y,
                direction=way,
                offset=20,
                anchor=anchor,
            )
        )

    path("+5V", (-45, 10), (-65, 10), (-65, 65), (-170, 65), (-170, -10))
    marker("+5V", -170, 65, "power", "up")
    path("+3V3", (-45, 0), (-110, 0))
    marker("+3V3", -110, 0, "power", "up")
    path("GND", (-45, -10), (-65, -10), (-65, -80), (-170, -80), (-170, -50))
    marker("GND", -170, -80, "ground", "down")
    path("+3V3", (45, 0), (90, 0), (160, 0), (160, -15))
    path("+3V3", (90, 0), (90, -15))
    marker("+3V3", 160, 0, "power", "up")
    path("GND", (90, -55), (90, -80), (160, -80), (160, -55))
    marker("GND", 160, -80, "ground", "down")
    m = base["layoutModules"][0]
    c["modules"] = [
        dict(id=m["id"], title=m["title"], placements=ps, wires=wires, flags=flags)
    ]
    return c


def preview(obj):
    ir = obj["connectivity"]
    ids = {p["ref"]: p["id"] for p in ir["components"]}
    m = obj["modules"][0]
    layout = {k: m[k] for k in ("placements", "wires", "flags")}
    layout.update(
        schemaVersion=1, componentIds=ids, pinStates={v: None for v in ids.values()}
    )
    return dict(
        schemaVersion=1, zones=[dict(id=m["id"], title=m["title"], layout=layout)]
    )


def save(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def example(out):
    source = ASSETS / "ldo-layout.json"
    ledger = ASSETS / "ldo-pins.tsv"
    require(
        sha256(source.read_bytes()).hexdigest()
        == "293bdc6e9d27e4b58815afcd68267bc7e2c7da67d1b1f5fc421bf2562ccac791",
        "This exercise only supports the bundled fixture",
    )
    base = json.loads(source.read_text())
    out.mkdir(exist_ok=False)

    def cli(cmd, src, dst):
        require(cmd in {"lib-layout", "compose", "layout-render"}, "offline only")
        subprocess.run(
            ["easyeda", "sch", cmd, "--from", str(src), "--out", str(dst)],
            check=True,
            timeout=90,
        )

    cli("lib-layout", source, out / "auto.json")
    save(out / "manual.json", authored(base))
    results = {}
    for name in ("auto", "manual"):
        composition = out / (name + ".json")
        plan = out / (name + "-plan.json")
        cli("compose", composition, plan)
        obj = json.loads(composition.read_text())
        p = json.loads(plan.read_text())
        req = inspect_ir(base)
        require(req == inspect_ir(obj) == inspect_ir(p), "Changed connectivity")
        for variant in (composition, plan):
            audit = run(ledger, variant, "ir", source)
            require(
                not audit["differences"] and not audit["attribute_changes"],
                "Pin or device/value change",
            )
        save(out / (name + "-audit.json"), audit)
        expected = {r + "." + n: v[1] for (r, n), v in req.items()}
        require(p["layout"]["expectedPinNets"] == expected, "Compiled pin map differs")
        geo = out / (name + "-view.json")
        svg = out / (name + ".svg")
        save(geo, preview(obj))
        cli("layout-render", geo, svg)
        require(ET.parse(svg).getroot().tag.endswith("svg"), "Missing SVG")
        results[name] = dict(
            pins=len(req),
            unverified_fields=audit["unverified_fields"],
            wires=len(p["layout"]["wires"]),
            markers=len(p["layout"]["flags"]),
            boundary=p["placementBoundarySource"],
            scope="offline local preview only",
        )
    save(out / "results.json", results)
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_directory", type=Path)
    try:
        print(json.dumps(example(p.parse_args().new_directory), indent=2))
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
        ET.ParseError,
    ) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
