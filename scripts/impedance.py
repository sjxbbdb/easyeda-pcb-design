"""2D quasi-TEM FEM of symmetric coated microstrip or odd half pair. mm. y=0 at lower face of trace."""

import argparse
import json
import math
from pathlib import Path
import sys

try:
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve
except ImportError as exc:
    if __name__ != "__main__":
        raise
    print(
        f"Requires NumPy and SciPy (scripts/requirements.txt). {exc}", file=sys.stderr
    )
    raise SystemExit(2) from exc


def grid(ls, step, extent):
    a = np.unique(np.round(ls, 8))
    v = [
        np.linspace(x, y, max(2, int(np.ceil((y - x) / step)) + 1))[:-1]
        for x, y in zip(a, a[1:])
    ]
    return np.r_[
        np.concatenate(v),
        a[-1]
        + np.r_[
            0,
            np.cumsum(
                step
                * 1.14
                ** np.arange(
                    int(np.ceil(np.log(1 + extent * 0.14 / step) / np.log(1.14)))
                )
            ),
        ],
    ]


def field(
    w,
    cc=0,
    h=0.2104,
    t=0.04064,
    dk=4.4,
    Et=0.01778,
    eps=3.8,
    mb=0.03048,
    mt=0.01524,
    step=0.009,
    extent=5,
):
    odd = cc > 0
    lo = (cc - w) / 2 if odd else 0
    hi = lo + w if odd else w / 2
    if lo < 0:
        raise ValueError("Pitch is smaller than width")
    x = grid([0, max(0, lo - 0.03), lo, hi, hi + 0.03, hi + 0.14], step, extent)
    y = grid([-h, 0, mb, t, t + mt, t + mt + 0.06], step, extent)
    X, Y = np.meshgrid(x, y)
    b = np.clip(Y / t, 0, 1)
    X += (
        b
        * Et
        / 2
        * np.where(
            X <= hi,
            np.interp(X, [0, lo, hi], [0, 1, -1]) if odd else -X / hi,
            np.minimum(0, (X - hi) / 0.18 - 1),
        )
    )
    x = X.ravel()
    y = Y.ravel()
    nn = np.arange(len(x)).reshape(X.shape)
    a = nn[:-1, :-1].flatten()
    d = a + nn.shape[1]
    ix = np.vstack(
        (np.stack([a, a + 1, d + 1], axis=1), np.stack([a, d + 1, d], axis=1))
    )
    u = x[ix]
    v = y[ix]
    dx = u[:, [1, 2, 0]] - u[:, [2, 0, 1]]
    dy = v[:, [1, 2, 0]] - v[:, [2, 0, 1]]
    area2 = u[:, 0] * dy[:, 0] + u[:, 1] * dy[:, 1] + u[:, 2] * dy[:, 2]
    if min(area2) <= 0:
        raise ValueError("Invalid mesh")
    a = (dx[:, :, None] * dx[:, None, :] + dy[:, :, None] * dy[:, None, :]) / (
        2 * area2[:, None, None]
    )
    cx, cy = u.mean(axis=1), v.mean(axis=1)
    e = np.where(
        cy < 0,
        dk,
        np.where(
            (cy < mb) | ((cy < t + mt) & (cx > lo - 0.012) & (cx < hi + 0.012)),
            eps,
            1.0,
        ),
    )
    cond = (
        (y >= -1e-9)
        & (y <= t + 1e-9)
        & (x < hi - Et / 2 * np.clip(y / t, 0, 1) + 1e-7)
        & (x >= lo + (Et / 2 * np.clip(y / t, 0, 1) if odd else 0) - 1e-7)
    )
    free = ~(cond | (y <= -h + 1e-8) | ((x == 0) & odd))

    def solve(a):
        mat = coo_matrix(
            (
                a.ravel(),
                (np.repeat(ix, 3, axis=1).ravel(), np.tile(ix, (1, 3)).ravel()),
            ),
            shape=(len(x),) * 2,
        ).tocsr()
        pot = cond.astype(float)
        pot[free] = spsolve(mat[free][:, free], -(mat @ pot)[free])
        return pot @ (mat @ pot)

    c0 = solve(a)
    c = solve(a * e[:, None, None])
    return 376.730313668 / np.sqrt(c0 * c) * (2 if odd else 0.5), c / c0


def estimate(spec):
    common = ["height_mm", "dk", "etch_mm", "mask_dk", "mask_base_mm", "mask_trace_mm"]
    if set(spec) != set(common + ["sections", "copper_mm"]):
        raise ValueError("Expected explicit geometry and materials")

    def real(v, a, b):
        if type(v) not in [int, float] or not math.isfinite(v) or not a <= v <= b:
            raise ValueError("Outside solver range")
        return v

    h = real(spec["height_mm"], 0.03, 0.65)
    er = real(spec["dk"], 1, 15)
    et = real(spec["etch_mm"], 0, 0.09)
    mk = real(spec["mask_dk"], 1, 10)
    mb = real(spec["mask_base_mm"], 0.001, 0.09)
    mt = real(spec["mask_trace_mm"], 0.001, 0.09)
    ts = spec["copper_mm"]
    batch = spec["sections"]
    if (
        not isinstance(ts, list)
        or not 1 <= len(ts) <= 5
        or not isinstance(batch, list)
        or not 1 <= len(batch) <= 60
    ):
        raise ValueError("Empty or excessive batch")
    out = []
    for name, w, pitch in batch:
        real(w, 0.06, 1.0)
        real(pitch, 0, 2.5)
        if (
            not isinstance(name, str)
            or not name
            or w <= et
            or (pitch and pitch - w < 0.05 - 1e-9)
        ):
            raise ValueError("Check pitch, etch and name")
        for t in ts:
            real(t, 0.01, 0.12)
            if mb > t + mt:
                raise ValueError("Unsupported mask geometry")
            pair = [
                float(field(w, pitch, h, t, er, et, mk, mb, mt, step=step)[0])
                for step in (0.009, 0.005)
            ]
            if not all(math.isfinite(z) and z > 0 for z in pair):
                raise ValueError("Field solve failed")
            out.append(
                dict(
                    section=name,
                    mode="differential" if pitch else "single-ended",
                    width_mm=w,
                    pitch_mm=pitch,
                    copper_mm=t,
                    coarse_ohm=round(pair[0], 3),
                    fine_ohm=round(pair[1], 3),
                    mesh_delta_ohm=round(abs(pair[0] - pair[1]), 3),
                )
            )
    return out


def from_film(spec, report, selection):
    """Use only explicitly selected transverse cuts, never infer stack or target impedance."""
    if (
        not selection
        or not report.get("profile_loaded")
        or not report.get("gerber_sha256")
    ):
        raise ValueError(
            "Need a film_check report with probes and explicit --pick selections"
        )
    items = []
    for token in selection:
        key, ident = token.split(":")
        if (
            key not in ("sections", "normal_sections")
            or not ident.isdigit()
            or not (0 < int(ident) <= len(report[key]))
        ):
            raise ValueError(
                "Use sections:1 or normal_sections:1 (numbering starts at 1)"
            )
        v = report[key][int(ident) - 1]
        widths = v["widths_mm"]
        if len(widths) not in (1, 2) or abs(widths[0] - widths[-1]) > 0.0001:
            raise ValueError(
                "Use only equal-width symmetric pairs or a single conductor"
            )
        w = sum(widths) / len(widths)
        if len(widths) == 2 and not v["gap_mm"] > 0:
            raise ValueError("Invalid edge spacing")
        items.append(
            [
                token + " " + " / ".join(v["net_order"]),
                w,
                w + v["gap_mm"] if len(widths) == 2 else 0,
            ]
        )
    return dict(spec, sections=items)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    p.add_argument(
        "--film",
        type=Path,
        help="film_check output. Always supply explicit transverse sections",
    )
    p.add_argument(
        "--pick", action="append", help="sections:3 or normal_sections:1 (starts at 1)"
    )
    args = p.parse_args()
    try:
        spec = json.loads(args.model.read_text(encoding="utf-8-sig"))
        if args.film:
            film = json.loads(args.film.read_text(encoding="utf-8-sig"))
            spec = from_film(spec, film, args.pick)
            result = dict(
                gerber_sha256=film["gerber_sha256"],
                input_issues=film["issues"],
                model=spec,
                estimates=estimate(spec),
            )
        else:
            if args.pick:
                raise ValueError("--pick requires --film")
            result = estimate(spec)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as e:
        p.error(str(e))
