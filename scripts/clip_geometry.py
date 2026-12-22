"""MIT geometry kernels from jackwang988/jlceda-pcb-ai-workflow, scripts/geometry_audit.py.
Git blob f2f1a8f0c0fd56fc170df22efaf093d496581b47, functions box, crossing, wire_hits_body.
See ../references/jlceda-geometry-LICENSE.txt. No EDA dependency.
"""
import math


def box(value):
    if (not isinstance(value, list) or len(value) != 4 or
            any(isinstance(x, bool) or not isinstance(x, (float, int)) or
                not math.isfinite(x) for x in value)):
        raise ValueError("bbox 必须是四个有限数字")
    if value[0] >= value[2] or value[1] >= value[3]:
        raise ValueError("bbox 宽高必须为正")
    return value


def crossing(a, b):
    def cross(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])
    p, q, r, t = a[:2], a[2:], b[:2], b[2:]
    c1, c2, c3, c4 = cross(p, q, r), cross(p, q, t), cross(r, t, p), cross(r, t, q)
    return c1*c2 < 0 and c3*c4 < 0


def wire_hits_body(seg, rect):
    """Liang-Barsky segment clipping; tangent to edge does not count."""
    if (not isinstance(seg, list) or len(seg) != 4 or
            any(isinstance(x, bool) or not isinstance(x, (float, int)) or
                not math.isfinite(x) for x in seg)):
        raise ValueError("wire.segment 必须为四个有限坐标")
    x1, y1, x2, y2 = seg
    dx, dy = x2-x1, y2-y1
    lower, upper = 0.0, 1.0
    for p, q in zip((-dx, dx, -dy, dy),
                    (x1-rect[0], rect[2]-x1, y1-rect[1], rect[3]-y1)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q/p
            if p < 0:
                lower = max(lower, t)
            else:
                upper = min(upper, t)
            if lower > upper:
                return False
    if upper-lower < 1e-9:
        return False
    t = (lower + upper)/2
    return rect[0] < x1+dx*t < rect[2] and rect[1] < y1+dy*t < rect[3]
