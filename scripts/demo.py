"""Offline walkthrough with synthetic inputs. Run from any directory using Python 3.10+."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

from project_flow import init, check
from review import build
from report_view import render
from sch_audit import run
from power_budget import solve

ASSETS = Path(__file__).resolve().parents[1] / "assets"
DEMO = ASSETS / "demo"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def walkthrough():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "design"
        init(work, hardware=True)
        require(check(work, "brief", "A", hardware=True)["gaps"], "Empty project passed")
        shutil.copyfile(DEMO / "needs.tsv", work / "needs.tsv")
        brief = check(work, "brief", "A", hardware=True)
        require(not brief["gaps"], "Example requirement incomplete")

    good = run(DEMO / "intent.tsv", DEMO / "observed.tsv", "readback")
    bad = run(DEMO / "intent.tsv", DEMO / "fault.tsv", "readback")
    require(good["observed"] == 7 and not good["differences"], "Unexpected pin data")
    require(len(bad["differences"]) == 1, "Unexpected difference count")
    diff = bad["differences"][0]
    require((diff["ref"], diff["pin"], diff["expected"][1], diff["observed"][1])
            == ("C1", "2", "GND", "SIG"), "Missing reference fault")

    cfg = json.loads((DEMO / "profile.json").read_text(encoding="utf-8"))
    results, docs = build([DEMO / f"placement-{v}.json" for v in ("A", "B")], cfg, None)
    delta = results["comparison"]["cap_delta_mm"]["C1"]
    require(delta == [-5.588, -5.588], "Unexpected placement change")
    cases = solve(json.loads((ASSETS / "power-example.json").read_text(encoding="utf-8")))["cases"]
    a, b = cases.values()
    recovery = a["loads"]["负载一"]["total_mv"] - b["loads"]["负载一"]["total_mv"]
    require(round(recovery, 1) == 28.7, "Unexpected DC budget")
    return [
        "01 立项    空表被拦截，填入 1 条带验收条件的需求后通过",
        f"02 脚网    {good['observed']} 个端点一致，故障样例识别出 C1.2 从 GND 变为 SIG",
        f"03 摆位    C1 的供电端和地端到目标焊盘的直线距离各缩短 {-delta[0]:.3f} mm",
        f"04 压降    独立算例中，去掉共享窄颈使负载一少损失 {recovery:.1f} mV",
    ], render(results, docs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--html", type=Path, help="Save placement comparison to a new HTML file")
    args = ap.parse_args()
    try:
        lines, page = walkthrough()
        if args.html:
            with args.html.open("x", encoding="utf-8") as out:
                out.write(page)
        print(*lines, sep="\n")
        if args.html:
            print("布局报告", args.html)
        print("仅验证演示数据和脚本行为。未连接 EDA，也未判定实板可生产。")
        return 0
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print("演示未完成", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
