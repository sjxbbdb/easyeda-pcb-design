"""Optimistic free lanes through a rectangular, axis-aligned window. No copper editing."""

import argparse
import json
import math
from pathlib import Path
import sys
import zipfile

from board_data import MM, index, need, number, read
from clip_geometry import box
from review import analyze


def lanes(lo, hi, blocked, width, gap):
    """All boundaries are treated as obstacles. Inward gap on both sides."""
    need(number(lo) < number(hi) and number(width) > 0 and number(gap) > 0, "无效窗口、线宽或间距")
    start = lo
    result = []
    for a, b in sorted(blocked) + [(hi, hi)]:
        if b < lo or a > hi:
            continue
        end = min(hi, a)
        if end - start > 1e-8:
            n = max(0, math.floor((end - start - gap + 1e-9) / (width + gap)))
            result.append(
                dict(
                    interval_mm=[round(start, 5), round(end, 5)], width_mm=round(end - start, 5), lanes=n
                )
            )
        start = max(start, b)
    return result


def scan(pads, holes, window, side, axis, width, gap, antenna, board):
    x, y, r, t = box(window)
    need(x >= 0 and y >= 0 and r <= board[0] and t <= board[1], "取样框超出板框矩形")
    need(side in ("L1", "L4") and axis in ("x", "y"), "只检查外层，指定走线方向 x 或 y")
    blocks = []
    for p in pads:
        if p["side"] == side:
            blocks.append((p["ref"], p["box"]))
    if antenna is not None:
        blocks.append(("天线区", box(antenna)))
    for name, hx, hy, d in holes:
        need(number(d) > 0, "孔占位应使用正的外径")
        radius = d / 2
        blocks.append((name, [number(hx) - radius, number(hy) - radius, hx + radius, hy + radius]))
    hits = []
    for k, (a, b, c, d) in blocks:
        if c >= x and a <= r and d >= y and b <= t:
            hits.append((k, (b, d) if axis == "x" else (a, c)))
    lo, hi = (y, t) if axis == "x" else (x, r)
    windows = lanes(lo, hi, [v for k, v in hits], width, gap)
    return dict(
        side=side,
        direction=axis,
        window_mm=window,
        width_mm=width,
        gap_mm=gap,
        obstacles=[k for k, v in hits],
        intervals=windows,
        lanes=sum(i["lanes"] for i in windows),
        scope="矩形内全程平行直通。焊盘与孔按外包框，边界留同样间距。未计走线、阻抗、铜区、声孔、圆角、外壳、反焊盘及两端转弯。",
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("board", type=Path, help="EasyEDA Pro .epro2")
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--board-name", required=True)
    ap.add_argument("--side", required=True, choices=["L1", "L4"])
    ap.add_argument("--direction", required=True, choices=["x", "y"])
    ap.add_argument("--window", nargs=4, type=float, required=True, metavar=("X0", "Y0", "X1", "Y1"))
    ap.add_argument("--width", type=float, required=True)
    ap.add_argument("--gap", type=float, required=True)
    ap.add_argument(
        "--reserve", nargs=3, type=float, action="append", default=[], metavar=("CX", "CY", "OD")
    )
    args = ap.parse_args()
    cfg = json.loads(args.profile.read_text(encoding="utf-8"))
    d = read(args.board, args.board_name)
    need("native_copper" in d, "需使用原生工程确定已有过孔")
    analyze(d, cfg)
    _, pins, _ = index(d)
    pads = [p for ps in pins.values() for p in ps]
    vias = [
        ("孔" + str(i), v["centerX"] * MM, v["centerY"] * MM, v["viaDiameter"] * MM)
        for i, v in enumerate(d["native_copper"])
        if v["kind"] == "VIA"
    ]
    reserve = [("预留" + str(i + 1), *v) for i, v in enumerate(args.reserve)]
    result = scan(
        pads,
        vias + reserve,
        args.window,
        args.side,
        args.direction,
        args.width,
        args.gap,
        cfg.get("antenna_mm"),
        cfg["board_mm"],
    )
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OverflowError,
        OSError,
        zipfile.BadZipFile,
    ) as e:
        sys.exit("窗口检查无法完成。" + str(e))
