"""Local fake homes only. These tests never create a real schedule."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import daily
import study


class Daily(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        patch_home = patch.object(Path, "home", return_value=self.folder)
        patch_home.start()
        self.addCleanup(patch_home.stop)
        self.today = date(2026, 1, 1)

    def test_first_use_readonly(self):
        proposed = daily.plan()
        self.assertFalse(proposed["scheduled_by_script"])
        self.assertEqual(proposed["action"], "check_host")
        self.assertIn(str(ROOT.name), proposed["prompt"])
        self.assertNotIn("{{", proposed["prompt"])
        with self.assertRaises(ValueError):
            daily.offer()
        self.assertEqual(daily.personal(), study.read())
        self.assertEqual(daily.next_run(self.today)["action"], "study")
        self.assertFalse(daily.home().exists())

    def test_two_windows_one_prompt(self):
        with ThreadPoolExecutor(6) as pool:
            actions = list(pool.map(lambda _: daily.offer(checked_empty=True)["action"], range(8)))
        self.assertEqual(actions.count("offer"), 1)
        self.assertEqual(actions.count("skip"), 7)
        self.assertEqual(daily.plan()["local_receipt"]["state"], "offered")

    def test_preferences_are_not_schedules(self):
        with self.assertRaises(ValueError):
            daily.note("active", None)
        for state in ("active","paused","declined","removed"):
            ident = "task-id" if state in ("active", "paused") else None
            daily.note(state, ident)
            self.assertEqual(daily.offer(checked_empty=True)["action"], "skip")
            self.assertEqual(daily.plan()["local_receipt"]["state"], state)
        self.assertEqual(daily.offer(checked_empty=True, requested=True)["action"], "offer")

    def draft(self, day=None):
        # A synthetic form submission, not a product recommendation.
        return dict(date=(day or self.today).isoformat(), status="learned", summary="DC case",
                    next="Check the load envelope",
                    links=["https://example.org/shunt"],
                    sources={"example01":dict(kind="example", url="https://example.org/shunt",
                                              locator="example section", rights="synthetic test")},
                    cards=[dict(id="local-dc", topic="shunt", question="Which DC corners are critical?",
                                stages=["schematic"], answer="Check opposing corners.",
                                counterexample="No-load alone.", limit="No transient check.",
                                sources=["example01","refguide"],
                                test="test_shunt_budget.py::test_corners")],
                    verification=dict(positive="light load", negative="excess load",
                                      control="low input", counter_test="test_shunt_budget.py::test_nominal_shortfall"))

    def test_verified_personal_store_and_withdrawal(self):
        entry = self.draft()
        out = daily.save(entry, self.today)
        path = Path(out["path"])
        original = path.read_bytes()
        self.assertEqual(len(json.loads(original)["passed"]), 2)
        self.assertEqual(daily.next_run(self.today)["action"], "done")
        with self.assertRaises(ValueError):
            daily.save(entry, self.today)
        self.assertEqual(path.read_bytes(), original)
        for personal in (True,False):
            env = dict(os.environ, HOME=str(self.folder), USERPROFILE=str(self.folder))
            args = [sys.executable,"-B",str(ROOT/"scripts/study.py"),"--topic","local-dc","--reveal"]
            if personal:
                args.append("--personal")
            r = subprocess.run(args, env=env, capture_output=True)
            self.assertEqual(r.returncode, 0 if personal else 1, r.stderr)
            self.assertEqual(len(json.loads(r.stdout)), int(personal))
        daily.withdraw(entry["date"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(daily.personal(),study.read())

    def test_duplicate_across_days(self):
        daily.save(self.draft(), self.today)
        tomorrow = self.today + timedelta(days=1)
        rec = self.draft(tomorrow)
        rec["cards"][0]["id"]="new-id"
        with self.assertRaises(ValueError):
            daily.save(rec, tomorrow)
        self.assertEqual(daily.next_run(tomorrow)["action"],"study")

    def test_cannot_publish_unverified(self):
        for field in ("verification","links","sources","cards"):
            rec=self.draft()
            del rec[field]
            with self.assertRaises(ValueError):
                daily.save(rec,self.today)
        for spec in ("test_shunt_budget.py::test_corners","test_fake.py::test_case",
                     "../test_x.py::test_x","test_daily.py::test_duplicate_across_days"):
            rec=self.draft()
            rec["verification"]["counter_test"]=spec
            with self.assertRaises(ValueError):
                daily.save(rec,self.today)
        self.assertFalse(daily.home().exists())

    def test_failed_or_unavailable_test_cannot_publish(self):
        for code in (1,2):
            with patch("daily.subprocess.run", return_value=subprocess.CompletedProcess([],code)):
                with self.assertRaises(ValueError):
                    daily.save(self.draft(), self.today)
        self.assertFalse(daily.home().exists())

    def test_no_change_is_a_record_not_a_card(self):
        for n,status in enumerate(["candidate","no_change","blocked"]):
            day = self.today+timedelta(days=n)
            row = dict(date=day.isoformat(), status=status, summary="observed", next="investigate",
                       links=[] if status=="blocked" else ["https://example.org/search"])
            self.assertEqual(daily.save(row,day)["accepted"],0)
            with self.assertRaises(ValueError):
                daily.withdraw(row["date"])
        self.assertEqual(daily.personal(),study.read())

    def test_reject_bad_links_dates_and_wrong_targets(self):
        for url in ("http://example.org","https://name:pass@example.org","https://example.org/?token=demo"):
            with self.assertRaises(ValueError):
                daily.save(dict(self.draft(), links=[url]), self.today)
        with self.assertRaises(ValueError):
            daily.save(self.draft(),self.today+timedelta(days=1))
        with self.assertRaises(ValueError):
            daily.withdraw("../../a")
        self.assertFalse(daily.home().exists())

    def test_rotation(self):
        items=[daily.next_run(self.today+timedelta(days=n)) for n in range(7)]
        self.assertEqual({r["stage"] for r in items},set(study.STAGES))
        self.assertEqual(sum(r["weekly_review"] for r in items),1)
        self.assertTrue(all("answer" not in r["quiz"] for r in items))
        self.assertNotEqual(items[0]["quiz"]["id"], items[1]["quiz"]["id"])

    def test_weekly_gaps_use_calendar_dates(self):
        day = self.today  # Thursday
        daily.save(dict(date=day.isoformat(),status="blocked",summary="offline",
                        next="retry connectivity",links=[]), day)
        sunday = daily.next_run(day+timedelta(days=3))
        self.assertEqual([d["status"] for d in sunday["week"]],
                         ["missing"]*3 + ["blocked"] + ["missing"]*2)
        self.assertEqual(set(sunday["coverage"]),set(study.STAGES))
        self.assertTrue(all(sunday["coverage"].values()))
        next_sunday = daily.next_run(day+timedelta(days=10))
        self.assertEqual([d["status"] for d in next_sunday["week"]], ["missing"]*6)

    def test_simultaneous_explicit_retry(self):
        for state in ("removed", "declined"):
            daily.note(state, None)
            with ThreadPoolExecutor(6) as pool:
                actions = list(pool.map(
                    lambda _: daily.offer(checked_empty=True, requested=True)["action"], range(12)))
            self.assertEqual(actions.count("offer"), 1)
            self.assertEqual(actions.count("skip"), 11)
            self.assertEqual(daily.offer(checked_empty=True, requested=True)["action"], "skip")
        for state in ("active", "paused"):
            daily.note(state, "existing")
            self.assertEqual(daily.offer(checked_empty=True, requested=True)["action"], "skip")
            self.assertEqual(daily.preferences(), {"state":state, "id":"existing"})

    def test_retry_after_outage(self):
        row = dict(date=self.today.isoformat(), status="blocked", summary="offline",
                   next="check connectivity", links=[])
        with self.assertRaises(ValueError):
            daily.save(self.draft(), self.today, retry_blocked=True)
        first = Path(daily.save(row,self.today)["path"])
        original = first.read_bytes()
        self.assertTrue(daily.next_run(self.today)["can_retry"])
        self.assertEqual(daily.next_run(self.today)["action"],"done")
        self.assertEqual(daily.next_run(self.today, retry_blocked=True)["action"],"study")
        with self.assertRaises(ValueError):
            daily.save(row,self.today,retry_blocked=True)
        with self.assertRaises(ValueError):
            daily.save(self.draft(), self.today)
        result = daily.save(self.draft(), self.today, retry_blocked=True)
        self.assertEqual(Path(result["path"]), first.with_suffix(".retry.json"))
        self.assertFalse(daily.next_run(self.today)["can_retry"])
        self.assertEqual(daily.personal()["cards"][-1]["id"], "local-dc")
        with self.assertRaises(ValueError):
            daily.next_run(self.today, retry_blocked=True)
        with self.assertRaises(ValueError):
            daily.save(self.draft(),self.today,retry_blocked=True)
        daily.withdraw(row["date"])
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(daily.personal(), study.read())

    def test_integrity_after_save(self):
        saved = Path(daily.save(self.draft(),self.today)["path"])
        data = daily.read_json(saved)
        data["cards"][0]["answer"] = "substitution"
        saved.write_text(json.dumps(data),encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "edited"):
            daily.personal()
        data["passed"][data["cards"][0]["test"]] = "0"*64
        del data["checksum"]
        data["checksum"] = daily.checksum(data)
        saved.write_text(json.dumps(data),encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "test changed"):
            daily.personal()
        tomorrow = daily.next_run(self.today + timedelta(days=1))
        self.assertIn("test changed", tomorrow["review_required"])
        self.assertEqual(tomorrow["action"], "study")
        self.assertNotEqual(tomorrow["quiz"]["id"], "local-dc")
        daily.withdraw(self.today.isoformat())
        self.assertEqual(daily.personal(), study.read())

    def test_source_diversity_and_links(self):
        for variant in ("missing", "same", "kind", "field"):
            rec = self.draft()
            source = rec["sources"]["example01"]
            if variant == "missing":
                rec["links"] = ["https://example.org/unrelated"]
            if variant == "same":
                source["url"] = study.read()["sources"]["refguide"]["url"].split("#")[0]
                rec["links"] = [source["url"]]
            if variant == "kind":
                source["kind"] = "vendor"
            if variant == "field":
                rec["cards"][0]["run"] = "unexpected"
            with self.assertRaises(ValueError):
                daily.save(rec, self.today)
        self.assertFalse(daily.home().exists())

    def test_cli_full_example_isolated(self):
        env = dict(os.environ, HOME=str(self.folder), USERPROFILE=str(self.folder))
        cmd = [sys.executable, "-B", str(ROOT / "scripts/daily.py")]
        def invoke(*args):
            r = subprocess.run([*cmd, *args], env=env, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout)
        template = daily.read_json(ROOT / "assets/demo/daily.json")
        template["date"] = invoke("next")["date"]
        self.assertEqual(invoke("offer","--checked-empty")["action"], "offer")
        self.assertEqual(invoke("note","active","--id","mock-id")["local_receipt"]["id"], "mock-id")
        self.assertEqual(invoke("offer","--checked-empty","--requested")["action"], "skip")
        path = self.folder / "exercise.json"
        path.write_text(json.dumps(template), encoding="utf-8")
        self.assertEqual(invoke("save", str(path))["accepted"], 1)
        self.assertEqual(invoke("next")["action"], "done")
        self.assertEqual(daily.personal()["cards"][-1]["id"], "shunt-load-window")
        invoke("withdraw", template["date"])
        self.assertEqual(daily.personal(), study.read())
