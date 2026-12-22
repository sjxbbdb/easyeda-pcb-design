"""Resistive DC screening for common power trunks and separate returns, not ampacity."""

import argparse
import json
import math
from pathlib import Path
import sys

RHO = 0.0172  # ohm mm² / m near 20°C


def positive(x):
    if type(x) not in (int, float) or not math.isfinite(x) or x <= 0:
        raise ValueError("尺寸、电阻率及预算须为正的有限数")
    return x


def resistance(row, rho):
    """mΩ. Via ID is finished internal diameter, length is conducting span."""
    kind = row["kind"]
    if kind == "extra":
        return positive(row["mohm"])
    length = positive(row["mm"])
    if kind == "strip":
        area = positive(row["width_mm"]) * positive(row["copper_um"]) / 1000
    elif kind == "via":
        n = row["count"]
        if type(n) is not int or n < 1:
            raise ValueError("并联孔数必须是正整数")
        t = positive(row["wall_um"]) / 1000
        area = math.pi * t * (positive(row["finished_id_mm"]) + t) * n
    else:
        raise ValueError("未知导体 " + kind)
    return rho * length / area


def unique(rows):
    result = {}
    for item in rows:
        key = item["id"]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("id 为空或重复")
        result[key] = item
    if not result:
        raise ValueError("空模型")
    return result


def solve(model):
    rho = positive(model.get("rho_ohm_mm2_per_m", RHO))
    pieces = unique(model["segments"])
    resist = {k: resistance(v, rho) for k, v in pieces.items()}
    results = {}
    for case, c in unique(model["cases"]).items():
        current = dict.fromkeys(pieces, 0.0)
        roles = {}
        loads = unique(c["loads"])
        for z in loads.values():
            amps = positive(z["amps"])
            used = set()
            for direction in ["out", "return"]:
                path = z[direction]
                if not isinstance(path, list) or not path:
                    raise ValueError("负载须提供去程和回程")
                for segment in path:
                    if segment in used or roles.setdefault(segment, direction) != direction:
                        raise ValueError("同一段重复或方向冲突，请分工况计算")
                    used.add(segment)
                    current[segment] += amps
        drops = {k: current[k] * resist[k] for k in pieces}
        parts = {
            k: dict(amps=current[k], mohm=resist[k], mv=drops[k], mw=current[k] * drops[k])
            for k in pieces
            if current[k]
        }
        table = {}
        for k, z in loads.items():
            a, b = [sum(drops[i] for i in z[field]) for field in ("out", "return")]
            limit = positive(z["budget_mv"]) if "budget_mv" in z else None
            table[k] = dict(
                out_mv=a,
                return_mv=b,
                total_mv=a + b,
                margin_mv=None if limit is None else limit - a - b,
                largest_segment=max(z["out"] + z["return"], key=drops.get),
            )
        results[case] = dict(loads=table, segments=parts, loss_mw=sum(x["mw"] for x in parts.values()))
    return dict(
        scenario=model.get("scenario", "未标注工况"),
        rho_ohm_mm2_per_m=rho,
        cases=results,
        limits="仅直流压降估算，假定同向、均匀导体、并联孔均流。未检验温升、瞬态、实际铜面、充电策略或电源转换效率。",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    args = ap.parse_args()
    try:
        print(
            json.dumps(
                solve(json.loads(args.input.read_text(encoding="utf-8-sig"))),
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
        )
    except (OSError, TypeError, KeyError, ValueError, OverflowError, ZeroDivisionError) as exc:
        sys.exit("压降模型无效。" + str(exc))
