"""Session-level tests with disposable vaults and scripted planner callbacks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
from agent import Session, engine


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "test-vault"
        self.mem("init", str(self.root))
        self.session = self.open()

    def mem(self, *args):
        return subprocess.check_output([sys.executable, SOURCE / "mem", *(
            [] if args[0] == "init" else ["--root", self.root]), *args], text=True).strip()

    def open(self, **options):
        return Session(self.root, "atlas", "work", **options)

    def save(self, *notes):
        for note in notes:
            self.session.note(note)
        self.assertEqual(self.session.review()["status"], "preview")
        return self.session.confirm(lambda _: True)

    def test_handoff_multi_lookup_and_task_closure(self):
        saved = self.save("Our goal is offline reading.", "We chose CSV for exports because readers support it.",
                          "Parser tests are blocked on a fixture.", "Task: Documentation — Explain exports.")
        session = self.open()
        answer = session.turn("What is blocked and why did we choose CSV?")
        self.assertEqual(answer["lookups"], ["tasks", "search"])
        self.assertIn("fixture", answer["answer"])
        self.assertIn("because", answer["answer"])
        self.assertNotIn("Documentation", answer["answer"])
        self.assertEqual(session.turn("Show evidence"), answer)
        session.turn("/note Parser tests are done.")
        review = session.turn("save memory")
        self.assertEqual(review["changes"][0]["before"]["id"], saved["records"][2])
        self.assertEqual(review["mark_read"], [saved["records"][1]])
        self.assertNotIn("digest", review)
        self.assertEqual(self.mem("head"), saved["revision"])
        session.confirm(lambda _: True)
        fresh = self.open()
        self.assertNotIn("Parser tests", fresh.turn("/tasks")["answer"])
        self.assertIn("Documentation", fresh.turn("/tasks")["answer"])
        self.assertIn("fixture", fresh.turn("/history parser")["answer"])
        self.assertIn("done", fresh.turn("continue")["answer"])
        self.assertIn("OK", self.mem("lint"))

    def test_planner_sees_only_project_evidence_and_can_refine_empty_query(self):
        key = self.save("We chose CSV for exports.")["records"][0]
        self.mem("--context", "work", "add", "--kind", "preference", "--about", "self",
                 "--source", "user", "--text", "Private work profile.")
        self.mem("add", "--kind", "decision", "--about", "boreal", "--source", "user",
                 "--text", "Another project secret.")
        steps = []

        def planner(packet):
            self.assertNotIn("Private work", json.dumps(packet))
            self.assertNotIn("Another project", json.dumps(packet))
            self.assertNotIn(str(self.root), json.dumps(packet))
            self.assertNotIn("source_ref", json.dumps(packet))
            steps.append(packet["lookups_left"])
            seen = packet["observations"]
            if not seen:
                return {"action": "lookup", "mode": "search", "query": "spreadsheet"}
            if len(seen) == 1:
                self.assertEqual(seen[0]["status"], "not_stored")
                return {"action": "lookup", "mode": "search", "query": "exports"}
            item = seen[-1]["evidence"][0]
            item["excerpt"] = "Fabricated replacement"
            return {"action": "answer", "ids": [item["id"]]}

        session = self.open(planner=planner)
        self.assertIn("Private work", session.opening["core"])
        self.assertNotIn("boreal", json.dumps(session.opening))
        self.assertEqual(session.ask("What is 2 + 2?")["status"], "skipped")
        self.assertIn("Private work", session.turn("/preferences")["answer"])
        result = session.ask("What did we choose for spreadsheets?")
        self.assertEqual(steps, [3, 2, 1])
        self.assertIn("CSV", result["answer"])
        self.assertNotIn("Fabricated", result["answer"])
        self.assertEqual(result["evidence"][0]["id"], key)

    def test_invalid_plans_cannot_save_or_forge_citations(self):
        rev = self.mem("head")
        for command in ({"action": "save"}, {"action": "lookup", "mode": "preferences"},
                        {"action": "lookup", "mode": "history"},
                        {"action": "lookup", "mode": "resume", "project": "boreal"},
                        {"action": "answer", "ids": ["m_abc123"]},
                        {"action": "answer", "ids": [], "answer": "unverified"}):
            with self.subTest(command=command), self.assertRaises(engine.Refusal):
                self.open(planner=lambda _: command).ask("Continue")
        with self.assertRaisesRegex(engine.Refusal, "Repeated"):
            self.open(planner=lambda _: {"action": "lookup", "mode": "tasks"}).ask("Continue")
        with self.assertRaisesRegex(engine.Refusal, "limit"):
            self.open(planner=lambda packet: {"action": "lookup", "mode": "search",
                                               "query": str(packet["lookups_left"])}).ask("Continue")
        self.assertEqual(rev, self.mem("head"))

    def test_revision_changes_during_a_model_call_fail_closed(self):
        def writer(_):
            self.mem("--wait", "0", "capture", "Other writer.")
            return {"action": "lookup", "mode": "resume"}
        s = self.open(planner=writer)
        with self.assertRaisesRegex(engine.Refusal, "Reload"):
            s.ask("Continue")
        self.assertIn("Other writer", (self.root / "inbox.md").read_text())

    def test_stale_preview_requires_reload_and_fresh_review(self):
        s = self.session
        s.turn("/note Next, test the parser.")
        s.review()
        self.mem("capture", "Intervening note.")
        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            s.confirm(lambda _: self.fail("Must not ask about stale preview"))
        self.assertEqual(s.turn("/reload")["staged"], 1)
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        s.review()
        s.confirm(lambda _: True)
        self.assertIn("Intervening note", (self.root / "inbox.md").read_text())

    def test_approval_is_one_shot_and_does_not_hold_lock(self):
        s = self.session
        s.note("Next, collect the data.")
        s.review()
        self.assertEqual(s.confirm(lambda _: "yes")["status"], "cancelled")
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        s.review()
        s.note("Task: Tests — Check the input.")
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        s.turn("/undo")
        s.review()

        def race(_):
            self.mem("--wait", "0", "capture", "New note.")
            return True

        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            s.confirm(race)
        self.assertEqual(len(s.turn("/notes")["notes"]), 1)
        self.assertEqual(self.open().turn("/resume")["status"], "not_stored")

    def test_resolve_and_correct_in_one_commit(self):
        old = self.save("We chose CSV for exports.")["records"][0]
        self.save("We chose TSV for exports.")
        s = self.session
        number = next(iter(s.turn("/questions")["questions"]))
        s.turn(f"/resolve {number}")
        s.turn(f"/replace {old} We chose TSV for exports.")
        preview = s.review()
        self.assertEqual([op["action"] for op in preview["changes"]], ["resolve", "supersede"])
        self.assertIn("CSV", self.open().turn("/resume")["answer"])
        s.confirm(lambda _: True)
        self.assertEqual(s.turn("/questions")["questions"], {})
        self.assertIn("TSV", s.turn("/resume")["answer"])
        self.assertIn(old, s.turn("/history CSV")["answer"])

    def test_withdrawal_and_filtered_notes_never_commit(self):
        s = self.session
        rev = s.revision
        self.assertEqual(s.note("password=sample")["status"], "ignored")
        self.assertEqual(s.note("Only today, use short replies.")["status"], "ignored")
        self.assertEqual(s.turn("Remember that the reader supports CSV.")["status"], "staged")
        s.review()
        s.turn("Don't remember that.")
        self.assertEqual(s.review()["status"], "no_changes")
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        self.assertEqual(rev, self.mem("head"))

    def test_scripted_cli_cannot_approve_or_save_on_exit(self):
        before = self.mem("head")
        run = subprocess.run([sys.executable, SOURCE / "agent.py", "--root", self.root, "--project", "atlas"],
                             input="/note Next, write tests.\n/review\n/save\nSAVE\n/quit\n",
                             capture_output=True, text=True, check=True, timeout=10)
        results = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([r["status"] for r in results],
                         ["ready", "staged", "preview", "refused", "skipped", "closed"])
        self.assertEqual(results[-1]["unsaved"], 1)
        self.assertEqual(before, self.mem("head"))


    def test_midnight_invalidates_approval_and_dates_the_next_review(self):
        from datetime import date, timedelta
        from unittest.mock import patch

        tomorrow = date.today() + timedelta(days=1)

        class NewDay(date):
            @classmethod
            def today(cls):
                return tomorrow

        s = self.session
        s.note("Next, verify the parser.")
        s.review()
        with patch.object(engine.dt, "date", NewDay):
            with self.assertRaisesRegex(engine.Refusal, "expired"):
                s.confirm(lambda _: self.fail("Outdated review"))
            self.assertEqual(s.review()["date"], tomorrow.isoformat())
            s.confirm(lambda _: True)
            self.assertTrue((self.root / "sessions" / (tomorrow.isoformat() + ".md")).exists())

    def test_selected_notes_and_planner_are_isolated(self):
        def classify(packet):
            self.assertEqual(list(packet["excerpts"].values()), ["Reader encoding UTF-8."])
            ref = next(iter(packet["excerpts"]))
            return [{"ref": ref, "type": "fact", "title": "encoding"}]

        def plan(packet):
            self.assertNotIn("UTF-8", str(packet))
            return {"action": "answer", "ids": []}

        s = self.open(planner=plan, classifier=classify)
        s.turn("/note Reader encoding UTF-8.")
        s.turn("What did we decide?")
        self.assertEqual(s.review()["changes"][0]["after"]["title"], "encoding")
        s.confirm(lambda _: True)
        self.assertIn("UTF-8", self.open().turn("/search encoding")["answer"])

    def test_withdrawal_during_approval_cannot_save(self):
        s = self.session
        s.note("Progress: Wrote initial documentation.")
        rev = s.revision
        s.review()

        def withdraw(_):
            s.discard()
            return True

        with self.assertRaisesRegex(engine.Refusal, "Session changed"):
            s.confirm(withdraw)
        self.assertEqual(self.mem("head"), rev)
