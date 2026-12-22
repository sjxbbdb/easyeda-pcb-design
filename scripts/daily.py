"""Local receipts and versioned personal study cards. Only the host schedules runs."""
import argparse
import ast
from contextlib import contextmanager
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import study

ROOT = study.ROOT
TITLE = "EasyEDA PCB Design · 每日硬件研习"
MARKER = "[easyeda-pcb-design.daily.v1]"
PREFERENCES = {"offered", "active", "paused", "declined", "removed"}
TOPICS = [
    ("brief", "场景、失败条件与验收"),
    ("architecture", "电源预算、器件与封装"),
    ("schematic", "推荐电路、引脚与保护"),
    ("pcb", "四层板布局、扇出和电源回路"),
    ("pcb", "高速信号、射频、差分与参考面"),
    ("prototype", "首板测量、工况与失效定位"),
    ("release", "制造、交接与每周复盘"),
]


def home():
    return Path.home() / ".easyeda-pcb-design"


def read_json(path):
    study.check(path.stat().st_size <= 256 * 1024, "record too large")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=study.unique)


def location():
    store = home()
    study.check(not store.is_symlink() and not (store / "days").is_symlink(),
                "unexpected study directory link")
    return store


def write_json(path, payload, *, replace=False):
    """Publish complete data only. The first claimant wins even on concurrent starts."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w",
                                     encoding="utf-8") as f:
        tmp = Path(f.name)
        try:
            json.dump(payload, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        study.check(tmp.stat().st_size <= 256 * 1024, "record too large")
        if replace:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def preferences():
    path = location() / "setup.json"
    if not path.exists():
        return {"state": "new"}
    study.check(not path.is_symlink(), "unexpected settings link")
    data = read_json(path)
    study.check(data["state"] in PREFERENCES, "invalid local receipt")
    return data


def plan():
    receipt = preferences()
    template = (ROOT / "assets/daily-task.md").read_text(encoding="utf-8").strip()
    study.check(template.startswith(MARKER), "wrong task template")
    return dict(action="check_host" if receipt["state"] == "new" else "skip",
                local_receipt=receipt, name=TITLE, cadence="09:00 local daily",
                marker=MARKER, root=str(ROOT), data_dir=str(location()),
                prompt=template.replace("{{ROOT}}", json.dumps(str(ROOT), ensure_ascii=False))
                               .replace("{{HOME}}", json.dumps(str(location()), ensure_ascii=False)),
                scheduled_by_script=False)


@contextmanager
def setup_lock():
    """Serialize local receipt transitions, including explicit re-enrollment."""
    store = location()
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = store / ".setup-lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        yield False
        return
    try:
        yield True
    finally:
        lock.rmdir()


def offer(*, checked_empty=False, requested=False):
    study.check(checked_empty, "verify an empty host lookup before proposing")
    with setup_lock() as acquired:
        result = plan()
        if not acquired:
            return dict(result, action="skip", reason="setup busy")
        state = result["local_receipt"]["state"]
        if state != "new" and not (requested and state in {"declined", "removed"}):
            return result
        receipt = {"state": "offered"}
        write_json(location() / "setup.json", receipt, replace=state != "new")
        return dict(result, action="offer", local_receipt=receipt)


def note(state, ident):
    study.check(state in PREFERENCES - {"offered"}, "invalid receipt state")
    receipt = {"state": state}
    if state in {"active", "paused"}:
        study.check(isinstance(ident, str) and re.fullmatch(r"[\w.-]{1,150}", ident),
                    "read the task ID from the host first")
        receipt["id"] = ident
    else:
        study.check(not ident, "unexpected task ID")
    with setup_lock() as acquired:
        study.check(acquired, "setup busy, recheck host before recording")
        write_json(location() / "setup.json", receipt, replace=True)
    return {"local_receipt": receipt, "scheduled_by_script": False}


def valid_date(day):
    study.check(date.fromisoformat(day).isoformat() == day, "expected YYYY-MM-DD")
    return day


def check_text(s):
    study.check(isinstance(s, str) and s.strip() and len(s) <= 4000 and
                not any(ord(c) < 32 for c in s), "expected a short, nonempty single line")


def check_url(s):
    url = study.url(s)
    study.check(not re.search(r"(?i)(?:^|&)(?:access_token|token|key|signature|auth|password)=",
                              url.query), "remove credentials from URLs")


def check_case(spec):
    """Resolve exactly one method under the installed tests tree, never a user path."""
    filename, name = spec.split("::")
    study.check(re.fullmatch(r"test_[a-z0-9_]+\.py", filename)
                and re.fullmatch(r"test_[A-Za-z0-9_]+", name)
                and filename != "test_daily.py", "unsupported test selector")
    folder = ROOT / "tests"
    source = folder / filename
    study.check(source.resolve() == source and source.is_file(), "expected a bundled regular test")
    tree = ast.parse(source.read_text(encoding="utf-8"))
    owners = [cls.name for cls in tree.body if isinstance(cls, ast.ClassDef)
              for method in cls.body if isinstance(method, ast.FunctionDef)
              and method.name == name]
    study.check(len(owners) == 1, "test missing or ambiguous")
    return source, f"{source.stem}.{owners[0]}.{name}"


# Input is a validated module/class/method identifier, passed separately from static code.
RUNNER = """
import sys, unittest
sys.path.insert(0,sys.argv[1])
suite=unittest.defaultTestLoader.loadTestsFromName(sys.argv[2])
result=unittest.TextTestRunner(verbosity=0).run(suite)
sys.exit(0 if result.testsRun==1 and result.wasSuccessful() and not result.skipped
         and not result.expectedFailures else 1)
"""


def verify_case(spec):
    source, selector = check_case(spec)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: os.environ[k] for k in ("PATH","LANG","SYSTEMROOT","WINDIR") if k in os.environ}
        env.update(HOME=tmp, USERPROFILE=tmp, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
        result = subprocess.run([sys.executable, "-I", "-B", "-c", RUNNER,
                                 str(source.parent), selector],
                                env=env, cwd=tmp, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=90)
    study.check(result.returncode == 0, f"test failed, skipped or unavailable: {spec}")
    study.check(digest == hashlib.sha256(source.read_bytes()).hexdigest(), "test changed")
    return digest


def append_card(bank, base, record, questions):
    """Build a private copy and validate the complete bank once before returning it."""
    sources, cards = record["sources"], record["cards"]
    study.check(isinstance(sources, dict) and sources and not (sources.keys() & bank["sources"].keys()),
                "add fresh sources with unique IDs")
    study.check(isinstance(cards, list) and len(cards) == 1, "one card per day")
    card = cards[0]
    fields = {"id", "topic", "question", "answer", "counterexample", "limit", "test"}
    study.check(set(card) == fields | {"stages", "sources"}, "unexpected or missing card fields")
    for field in fields:
        check_text(card[field])
    study.check(isinstance(card["sources"], list), "expected a list of source IDs")
    for key, source in sources.items():
        check_text(key)
        check_url(source["url"])
        study.check(source["url"] in record["links"], "add the new source URL to links")
        for lead in source.get("leads", []):
            check_url(lead["url"])
    used = set(card["sources"])
    study.check(sources.keys() <= used <= (base["sources"].keys() | sources.keys()),
                "use all new references and only bundled or same-day sources")
    refs = {**base["sources"], **sources}
    study.check(len({study.url(refs[key]["url"])._replace(fragment="") for key in used}) >= 2,
                "cite separate sources")
    question = card["question"].strip().casefold()
    study.check(question not in questions, "repeated question")
    questions.add(question)
    bank["sources"].update(sources)
    bank["cards"].append(card)


def effective(path):
    study.check(not path.is_symlink(), "unexpected daily link")
    record = read_json(path)
    retry = path.with_suffix(".retry.json")
    if retry.exists():
        study.check(not retry.is_symlink() and record["status"] == "blocked"
                    and record["date"] == path.stem, "invalid retry")
        record = read_json(retry)
        study.check(record["status"] in {"learned", "candidate", "no_change"}, "invalid retry status")
    study.check(valid_date(record["date"]) == path.stem, "wrong record date")
    return record


def history():
    for p in sorted((location() / "days").glob("????-??-??.json")):
        yield effective(p), p.with_suffix(".withdrawn").exists()


def checksum(record):
    data = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def personal():
    base = study.read()
    bank = {"cards": list(base["cards"]), "sources": dict(base["sources"])}
    questions = {c["question"].strip().casefold() for c in bank["cards"]}
    digests = {}
    for record, withdrawn in history():
        if withdrawn or record["status"] != "learned":
            continue
        day = record["date"]
        # Detect accidental edits or stale tests. This is not a signature.
        saved = record.pop("checksum", None)
        study.check(checksum(record) == saved, f"{day}: edited or unverified record")
        pair = {record["cards"][0]["test"], record["verification"]["counter_test"]}
        study.check(len(pair) == 2 and pair == set(record["passed"]), f"{day}: incomplete receipt")
        for spec in pair:
            if spec not in digests:
                source, _ = check_case(spec)
                digests[spec] = hashlib.sha256(source.read_bytes()).hexdigest()
            study.check(record["passed"][spec] == digests[spec], f"{day}: test changed, review card")
        append_card(bank, base, record, questions)
    return study.validate(bank)


def next_run(today, *, retry_blocked=False):
    records = list(history())
    recent = [dict(date=r["date"], status=r["status"], withdrawn=off, next=r["next"],
                   summary=r["summary"]) for r, off in records[-7:]]
    stage, topic = TOPICS[today.weekday()]
    status = next((r["status"] for r, _ in records if r["date"] == today.isoformat()), None)
    study.check(not retry_blocked or status == "blocked", "retry requires today's blocked record")
    done = status is not None and not retry_blocked
    out = dict(action="done" if done else "study", date=today.isoformat(), stage=stage,
               topic=topic, data_dir=str(location()), recent=recent,
               weekly_review=today.weekday() == 6, can_retry=status == "blocked")
    if not done:
        try:
            bank = personal()
        except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, SyntaxError) as exc:
            # A stale personal card must not stop research or contaminate a review.
            bank = study.read()
            out["review_required"] = str(exc)
        if out["weekly_review"]:
            week = {r["date"]:r["status"] for r, _ in records}
            days = [today - timedelta(days=n) for n in range(6, 0, -1)]
            out["week"] = [{"date": d.isoformat(), "stage": TOPICS[d.weekday()][0],
                            "status": week.get(d.isoformat(), "missing")} for d in days]
            out["coverage"] = {s: sum(s in card["stages"] for card in bank["cards"])
                               for s in study.STAGES}
        choices = [c for c in bank["cards"] if stage in c["stages"]]
        offset = sum(s == stage for s, _ in TOPICS[:today.weekday()])
        c = choices[(today.toordinal() // 7 + offset) % len(choices)]
        out["quiz"] = {k:c[k] for k in ("id","question")}
        out["recent_links"] = sorted({url for r, _ in records[-7:] for url in r["links"]})
    return out


def save(record, today, *, retry_blocked=False):
    required = {"date", "status", "summary", "next", "links"}
    status = record["status"]
    study.check(record["date"] == today.isoformat(), "record must match local date")
    study.check(status in {"learned","candidate","no_change","blocked"}, "unknown outcome")
    expected = required | ({"sources","cards","verification"} if status == "learned" else set())
    study.check(set(record) == expected, "unexpected or missing daily fields")
    for k in ("summary", "next"):
        check_text(record[k])
    links = record["links"]
    study.check(isinstance(links,list) and (links or status == "blocked"), "missing public links")
    for link in links:
        check_url(link)
    out = location() / "days" / (record["date"] + ".json")
    if retry_blocked:
        study.check(status != "blocked" and out.exists() and effective(out)["status"] == "blocked",
                    "retry requires today's blocked record and a new outcome")
        out = out.with_suffix(".retry.json")
    study.check(not out.exists(), "date already recorded")
    if status == "learned":
        v = record["verification"]
        study.check(set(v) == {"positive","negative","control","counter_test"}, "incomplete verification")
        for k in ("positive","negative","control"):
            check_text(v[k])
        study.check(len({v[k].strip() for k in ("positive","negative","control")}) == 3,
                    "record three different observations")
        bank = personal()
        append_card(bank, study.read(), record, {c["question"].strip().casefold() for c in bank["cards"]})
        study.validate(bank)
        pair = [record["cards"][0]["test"], v["counter_test"]]
        study.check(pair[0] != pair[1], "use two distinct tests")
        record = dict(record, passed={spec:verify_case(spec) for spec in pair})
        record["checksum"] = checksum(record)
    write_json(out, record)
    return dict(path=str(out), status=status, accepted=int(status=="learned"))


def withdraw(day):
    p = location() / "days" / (valid_date(day) + ".json")
    study.check(effective(p)["status"] == "learned", "no such learned card")
    write_json(p.with_suffix(".withdrawn"), {"date":day})
    return {"withdrawn":day}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("plan")
    offer_args = sub.add_parser("offer")
    offer_args.add_argument("--checked-empty", action="store_true", required=True)
    offer_args.add_argument("--requested", action="store_true")
    receipt = sub.add_parser("note")
    receipt.add_argument("state", choices=["active","paused","declined","removed"])
    receipt.add_argument("--id")
    sub.add_parser("next").add_argument("--retry-blocked", action="store_true")
    submit = sub.add_parser("save")
    submit.add_argument("file", type=Path)
    submit.add_argument("--retry-blocked", action="store_true")
    sub.add_parser("withdraw").add_argument("day")
    args = parser.parse_args()
    try:
        value = {"plan":plan, "offer":lambda:offer(checked_empty=args.checked_empty, requested=args.requested),
                 "note":lambda:note(args.state, args.id), "next":lambda:next_run(date.today(), retry_blocked=args.retry_blocked),
                 "save":lambda:save(read_json(args.file), date.today(), retry_blocked=args.retry_blocked),
                 "withdraw":lambda:withdraw(args.day)}[args.action]()
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError,
            SyntaxError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
