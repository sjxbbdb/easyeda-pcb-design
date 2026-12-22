"""Offline only. Millimetre inputs, unrotated top module, y up, EasyEDA source in mil."""
from pathlib import Path
import math
from math import isfinite
import argparse
import json

MIL = 0.0254


def plan(board, spec):
    """Use a measured physical top datum and pad edges. Never infer either from a component bbox."""
    def number(key):
        v = spec[key]
        if type(v) not in (int, float) or not isfinite(v):
            raise ValueError(key)
        return v

    w, h, x, radius, width, depth, lip, root, body, antenna, edge = (
        number(k) for k in ("width", "height", "cx", "corner", "opening",
                            "depth", "lip", "root", "body_width", "antenna_depth", "min_copper"))
    left, right, floor = x - width/2, x + width/2, h - depth
    if not (min(radius, lip, root, edge, body, antenna) > 0 and
            min(left, w-right) > radius+lip and min(h/2, floor) > radius and
            width > 2*root and depth > root+lip):
        raise ValueError("Infeasible outline or degenerate arcs")
    # Some RF designs explicitly allow a small copper-free substrate lip.
    lip_max = number("max_bare_substrate") if "max_bare_substrate" in spec else 0.0
    if lip_max < 0 or lip_max >= antenna or depth + lip_max + 1e-9 < antenna or width-2*root < body:
        raise ValueError("Antenna projection not cleared by the straight floor")
    devices = [p for p in board["components"] if p["designator"] == spec["ref"]]
    if len(devices) != 1 or devices[0]["device"] != spec["device"]:
        raise ValueError("Unexpected device identity")
    module = devices[0]
    if module["layer"] != 1 or not isfinite(module["rotation"]) or abs(math.remainder(module["rotation"], 360)) > 1e-6 or not module["pads"]:
        raise ValueError("Need a measured, unrotated top footprint with pads")
    px, py = x-number("centre_dx"), h-number("top_dy")
    if not (0 < px < w and 0 < py < floor):
        raise ValueError("Check module datum and units")
    reported = board.get("rules", {}).get("copperToEdgeMil")
    if reported is not None:
        if not isfinite(reported) or reported < 0:
            raise ValueError("Invalid board clearance")
        edge = max(edge, reported*MIL)
    gaps = []
    for p in module["pads"]:
        if (p["shape"][0] not in ("RECT", "ELLIPSE", "OVAL") or p.get("specialPad")
                or not isfinite(p["rotation"]) or abs(math.remainder(p["rotation"], 90)) > 1e-6 or p["layer"] != 1):
            raise ValueError("Unsupported pad, inspect the actual manufacturing layers")
        # Use raw shape extents, not width/height which can already be rotated.
        dy = p["shape"][1 if round(p["rotation"]/90) % 2 else 2]
        if not (isfinite(dy) and dy > 0):
            raise ValueError("Invalid pad size")
        gap = floor - (py + (p["y"]-module["y"]+dy/2)*MIL)
        # Allow no pad copper beneath the antenna even if substrate is permitted.
        if not isfinite(gap) or gap < edge or gap-max(antenna-depth, 0) <= 0:
            raise ValueError(f"Insufficient floor clearance at pad {p['padNumber']} ({gap:.5f} mm)")
        gaps.append((gap, p["padNumber"]))

    def pt(a, b):
        return [round(a/MIL, 5), round(b/MIL, 5)]
    s = [*pt(0, radius), "L", *pt(0, h-radius), "ARC", -90, *pt(radius, h),
         "L", *pt(left-lip, h), "ARC", -90, *pt(left, h-lip),
         "L", *pt(left, floor+root), "ARC", 90, *pt(left+root, floor),
         "L", *pt(right-root, floor), "ARC", 90, *pt(right, floor+root),
         "L", *pt(right, h-lip), "ARC", -90, *pt(right+lip, h),
         "L", *pt(w-radius, h), "ARC", -90, *pt(w, h-radius),
         "L", *pt(w, radius), "ARC", -90, *pt(w-radius, 0),
         "L", *pt(radius, 0), "ARC", -90, *pt(0, radius)]
    return dict(source_mil=s, module_origin_mm=[px, py], wall_x_mm=[left, right],
                floor_y_mm=floor, antenna_start_y_mm=h-antenna, required_clearance_mm=edge,
                bare_substrate_mm=round(max(antenna-depth, 0), 8), nominal_gap_mm=min(gaps)[0], limiting_pad=min(gaps)[1],
                limits="Nominal module only. Check native outline, holes, actual copper, tolerance and RF separately.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("spec", type=Path)
    args = parser.parse_args()
    print(json.dumps(plan(*(json.loads(f.read_text(encoding="utf-8-sig"))
                             for f in (args.board, args.spec))), indent=2, allow_nan=False))
