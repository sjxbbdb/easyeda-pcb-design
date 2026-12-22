"""Offline through-via vs surface land screen in mil; reports also on the same net."""
import argparse
import json
import math
from pathlib import Path
import sys

from board_data import need, number


def margin(pad, x, y):
    """Signed distance to an axis-aligned rectangular or round SMD pad."""
    w, h = number(pad["width"]), number(pad["height"])
    dx, dy = abs(x - number(pad["x"])), abs(y - number(pad["y"]))
    geometry = pad["shape"]
    need(w > 0 and h > 0 and not pad.get("specialPad") and
         pad["availability"]["shape"] == "available", "unknown pad shape")
    if geometry[0] == "ELLIPSE":
        need(len(geometry) == 3 and abs(w-h) < 1e-6 and
             all(abs(number(a)-w) < 1e-6 for a in geometry[1:]), "not a round pad")
        return math.hypot(dx, dy) - w / 2
    angle = number(pad["rotation"])
    need(geometry[0] == "RECT" and len(geometry) in (3, 4) and
         (len(geometry) == 3 or geometry[3] == 0) and
         abs(angle - round(angle/90)*90) < 1e-6, "requires right-angle rectangles")
    dims = [number(v) for v in geometry[1:3]]
    if round(angle/90) % 2:
        dims.reverse()
    need(abs(w-dims[0]) < 1e-5 and abs(h-dims[1]) < 1e-5, "ambiguous rotated dimensions")
    u, v = dx - w/2, dy - h/2
    return math.hypot(max(u, 0), max(v, 0)) + min(max(u, v), 0)


def screen(board, *, min_bore_mil, proposed=None):
    need(board["capture"]["identityVerified"] is True and
         board["componentsAvailability"] == "available" and
         board["copper"]["availability"]["vias"] == "available" and
         not board.get("partial") and not board.get("staleRisk"), "incomplete board")
    need(number(min_bore_mil) >= 0, "invalid planning margin")
    vias = list(board["copper"]["vias"])
    if proposed is not None:
        need(proposed["semanticSha256"] == board["semanticSha256"] and
             isinstance(proposed["add"], list) and proposed["add"], "bad proposed baseline")
        vias.extend(proposed["add"])
    pads = []
    for comp in board["components"]:
        need(comp["availability"]["pads"] == "available", "missing pads")
        for pad in comp["pads"]:
            need(pad["layer"] in (1, 2, 12), "unknown pad layer")
            if pad["layer"] != 12:
                pads.append((comp["designator"] + "." + pad["padNumber"], pad))
    need(vias and pads, "no vias or no surface lands")
    results = []
    for v in vias:
        x, y, hole, dia = [number(v[k]) for k in ("x","y","holeDiameter","diameter")]
        need(v["net"] and dia > hole > 0, "invalid via")
        for ref, pad in pads:
            d = margin(pad, x, y)
            gap, rim = d-hole/2, d-dia/2
            if rim <= 0 or gap < min_bore_mil:
                results.append(dict(via_mil=[x,y], land=ref, layer=pad["layer"],
                                    net=v["net"], same_net=pad["net"] == v["net"],
                                    bore_gap_mil=round(gap,6), rim_gap_mil=round(rim,6)))
    return dict(via_count=len(vias), surface_lands=len(pads), review=results,
                scope="Nominal SMD pad and through-via geometry only. Check mask, paste and manufacturing separately.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--min-bore-mil", type=float, required=True)
    parser.add_argument("--proposed", type=Path)
    args = parser.parse_args()
    try:
        extra = json.loads(args.proposed.read_text()) if args.proposed else None
        data = screen(json.loads(args.board.read_text()), min_bore_mil=args.min_bore_mil, proposed=extra)
        print(json.dumps(data, indent=2, ensure_ascii=False))
        sys.exit(int(bool(data["review"])))
    except (ValueError, OSError, TypeError, AttributeError, IndexError, KeyError) as err:
        print("unsupported:", err, file=sys.stderr)
        sys.exit(2)
