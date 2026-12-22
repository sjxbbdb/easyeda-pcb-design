"""Offline presentation of a review. Only serializes the display fields and net evidence."""

import json
from pathlib import Path
from board_data import index


def render(result, docs):
    reports = []
    for r, d in zip(result["reports"], docs):
        _, pins, _ = index(d)
        shapes = [
            [p["ref"], p["side"], *[round(a, 4) for a in p["box"]]] for ps in pins.values() for p in ps
        ]
        reports.append(dict(r, shapes=shapes))
    payload = json.dumps(
        dict(result, reports=reports), ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = Path(__file__).resolve().parents[1] / "assets" / "report.html"
    return template.read_text(encoding="utf-8").replace("__REVIEW_DATA__", payload)
