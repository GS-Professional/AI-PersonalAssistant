"""Scoped day planning and personal goals, with fictional local data only."""
from datetime import date, timedelta
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_agent
from agent import Session, engine

TODAY = date.today().isoformat()
PAST = (date.today() - timedelta(days=2)).isoformat()
FUTURE = (date.today() + timedelta(days=10)).isoformat()


class DailyTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    open = test_agent.SessionTests.open

    def commit(self, *commands):
        for command in commands:
            self.assertEqual(self.session.turn(command)["status"], "staged")
        preview = self.session.review()
        self.assertEqual(preview["status"], "preview")
        return self.session.confirm(lambda review: review["changes"] == preview["changes"])["records"]

    def other(self, project="boreal", context="work"):
        self.session = Session(self.root, project, context)

    def test_daily_scope_goal_tie_break_and_isolation(self):
        a = self.save("Task: Compile — Build the program.")["records"][0]
        self.other()
        b = self.save("Task: Research — Review options.")["records"][0]
        goal = self.commit("/goal-here Learn about databases.")[0]
        self.other("hidden")
        self.save("Task: Unrelated — Private notes.")
        self.commit("/goal-here Hidden goal.")
        self.assertNotIn("boreal", str(self.open().turn("/today")))
        self.assertNotIn("databases", str(self.open().turn("/goals")))

        def fail(_):
            self.fail("Daily views must not call providers")

        s = self.open(include_projects=["boreal", "atlas"], planner=fail, classifier=fail)
        for query in ("Plan my day", "Show my goals", "Show my projects", "What needs attention?"):
            view = s.ask(query)
            self.assertEqual(view["projects"], ["atlas", "boreal"])
            self.assertNotIn("hidden", str(view))
            self.assertLessEqual(engine.size(view["answer"]), 2000)
        today = s.turn("/today")
        self.assertEqual([i["id"] for i in today["items"]], [b, a])
        self.assertIn(goal, today["answer"])
        self.assertEqual(s.ask("Show evidence")["status"], "clarify")
        s.turn(f"/priority {a} high")
        self.assertFalse(s.review()["mark_read"])
        s.discard()
        self.assertNotIn("Research", s.turn("/plan")["answer"])
        self.assertEqual(s.revision, self.mem("head"))
        for command in (f"/due {b} {TODAY}", f"/achieve {goal}"):
            s.turn(command)
            with self.assertRaises(engine.Refusal):
                s.review()
            s.discard()
        s.turn(f"/priority {a} high")
        self.assertEqual(s.review()["mark_read"], [a])

    def test_urgency_propagates_without_inventing_earlier_dates(self):
        a, b, c, d = self.save("Task: Samples — Collect rows.", "Task: Parser — Check input.",
                               "Task: Release — Publish build.", "Task: Docs — Describe fields.")["records"]
        self.commit(f"/depends {b} {a}", f"/depends {c} {b}", f"/due {c} {TODAY}", f"/priority {d} high")
        day = self.open().turn("/today")
        self.assertEqual(day["items"][0]["id"], a)
        self.assertIsNone(day["items"][0]["due"])
        self.assertEqual(day["items"][0]["effective_due"], TODAY)
        self.assertIn(c, day["items"][0]["refs"])
        self.assertIn("prerequisite for work due today", day["answer"])
        self.assertEqual(self.open().turn("/next")["items"][0]["id"], a)
        alerts = self.open().turn("/attention")
        self.assertEqual([i["id"] for i in alerts["items"]], [c])
        self.commit(f"/due {c} {FUTURE}")
        self.assertEqual(self.open().turn("/today")["items"][0]["id"], d)
        self.commit(f"/due {c} none")
        self.assertNotIn("due", self.open().turn("/plan")["answer"])

    def test_due_survives_state_changes_and_completed_work_leaves_alerts(self):
        task = self.save("Task: Tests — Run samples.")["records"][0]
        self.commit(f"/due {task} {PAST}")
        blocked = self.save("Tests are blocked on a fixture.")["records"][0]
        self.assertFalse(self.open().turn("/today")["items"])
        alerts = self.open().turn("/attention")
        self.assertEqual(alerts["items"][0]["id"], blocked)
        self.assertIn("overdue, blocked", alerts["answer"])
        self.save("Tests are done.")
        self.assertEqual(self.open().turn("/attention")["attention_count"], 0)
        self.save("Tests are open.")
        self.assertIn("overdue", self.open().turn("/today")["answer"])
        self.assertIn("OK", self.mem("lint"))

    def test_goals_require_approval_and_archive_by_context(self):
        self.session.turn("/goal Learn linear algebra.")
        self.assertFalse(self.open().turn("/goals")["items"])
        self.session.review()
        self.session.confirm(lambda _: False)
        self.assertFalse(self.open().turn("/goals")["items"])
        self.session.review()
        key = self.session.confirm(lambda _: True)["records"][0]
        self.assertIn(key, self.open().turn("/goals")["answer"])
        self.assertNotIn("algebra", self.open().opening["core"])
        self.assertNotIn("algebra", (self.root / "INDEX.md").read_text())
        self.assertNotIn("algebra", self.mem("--context", "work", "load"))
        self.other("atlas", "personal")
        self.assertFalse(self.session.turn("/goals")["items"])
        self.session.turn(f"/retire {key}")
        with self.assertRaises(engine.Refusal):
            self.session.review()
        self.session = self.open()
        self.commit(f"/achieve {key}")
        self.assertFalse(self.open().turn("/goals")["items"])
        self.assertIn("Goal achieved", self.mem("--context", "work", "show", key))
        for command in (("show", key), ("search", "algebra", "--history")):
            result = subprocess.run([sys.executable, self.root / "mem", "--context", "personal", *command],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("algebra", result.stdout)
        self.assertIn("OK", self.mem("lint"))

    def test_goal_addition_is_local_and_reviewed_alongside_notes(self):
        seen = []

        def classifier(packet):
            seen.append(list(packet["excerpts"].values()))
            return [{"type": "next", "ref": next(iter(packet["excerpts"]))}]

        s = self.open(classifier=classifier)
        s.turn("/goal Practice drawing.")
        s.turn("/note Next, run tests.")
        preview = s.review()
        self.assertEqual(seen, [["Next, run tests."]])
        self.assertEqual([c["action"] for c in preview["changes"]], ["add", "add_goal"])
        self.assertEqual(len(s.confirm(lambda _: True)["records"]), 2)
        s.turn("/goal Practice drawing.")
        self.assertEqual(s.review()["status"], "no_changes")
        s.turn("/undo-goal")
        self.assertEqual(s.unsaved, 0)
        s.turn("/goal-here Improve the parser.")
        s.review()
        s.turn("/undo-goal")
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)

    def test_default_goal_archive_and_reload_do_not_leak_to_another_context(self):
        self.other("atlas", "default")
        key = self.commit("/goal Practice watercolor.")[0]
        self.assertTrue((self.root / "GOALS.md").is_file())
        self.assertNotIn("watercolor", str(self.open().turn("/goals")))
        self.session.turn(f"/retire {key}")
        self.session.turn("/goal Study proportion.")
        self.assertEqual(self.session.reload()["staged"], 1)
        self.assertEqual(self.session.turn("/notes")["goals"], [{"op": "add", "text": "Study proportion."}])
        self.session.discard()
        self.commit(f"/retire {key}")
        self.assertIn("Goal retired", self.mem("show", key))
        self.assertIn("OK", self.mem("lint"))

    def test_review_binds_deadline_and_goal_to_approved_values(self):
        import assistant
        key = self.save("Task: Reader — Test import.")["records"][0]
        scope = (self.root, "atlas", "work")
        change = {"project": "atlas", "context": "work", "events": [], "summary": "Reviewed tasks.",
                  "planning": [{"id": key, "due": TODAY}], "revision": self.mem("head"),
                  "goals": [{"op": "add", "text": "Improve import support.", "project": "atlas"}]}
        digest = assistant.checkpoint(*scope, change)["digest"]
        for modified in ({"planning": [{"id": key, "due": FUTURE}]},
                         {"goals": [{"op": "add", "text": "Different target."}]},
                         {"goals": [{"op": "add", "text": "Wrong scope.", "project": "boreal"}]},
                         {"goals": [{"op": "add", "text": "Credential password=fictional"}]}):
            with self.assertRaises(engine.Refusal):
                assistant.checkpoint(*scope, {**change, **modified}, approval=digest)
        self.assertEqual(change["revision"], self.mem("head"))

    def test_foreign_scope_invalid_dates_and_unsafe_goal_rejected(self):
        task = self.save("Task: Examples — Create sample files.")["records"][0]
        for value in ("2026-02-29", "01-02-2026", "today", "20261230", "2026-04-31"):
            with self.assertRaises(engine.Refusal):
                self.session.turn(f"/due {task} {value}")
        for cmd in ("/goal password=fixture", "/goal Contact a@b.invalid", "/today boreal", "/attention 0"):
            with self.assertRaises(engine.Refusal):
                self.session.turn(cmd)
        with self.assertRaises(engine.Refusal):
            self.open(include_projects=["../other"])
        self.assertEqual(self.session.unsaved, 0)
        self.session.turn(f"/due {task} {TODAY}")
        self.session.review()
        self.mem("capture", "An unrelated change.")
        with self.assertRaises(engine.Refusal):
            self.session.confirm(lambda _: self.fail("Stale approval"))
        with self.assertRaisesRegex(engine.Refusal, "Reload"):
            self.session.turn("/today")
        self.session.reload()
        self.assertEqual(self.session.unsaved, 0)

    def test_later_pages_are_ranked_before_shortlisting(self):
        keys = self.save(*(f"Task: Item {i} — Do exercise {i}." for i in range(11)))["records"]
        self.commit(f"/due {keys[-1]} {PAST}")
        day = self.open().turn("/today")
        self.assertEqual(day["ready_count"], 11)
        self.assertEqual(len(day["items"]), 3)
        self.assertEqual(day["items"][0]["id"], keys[-1])
        with patch.object(engine, "age", return_value=31):
            pages = [self.open().turn("/attention"), self.open().turn("/attention 2")]
        self.assertEqual(sorted(i["id"] for p in pages for i in p["items"]), sorted(keys))
        self.assertTrue(all(engine.size(p["answer"]) <= 2000 for p in pages))
        self.assertIn("check progress", pages[0]["answer"])

    def test_briefing_and_command_line_agree(self):
        self.other()
        self.save("Task: Research — Review options.", "Tests are blocked on samples.",
                  "Open question: Which instrument?")
        self.assertIn("OK", self.mem("lint"))
        common = ["--root", self.root, "--project", "atlas", "--context", "work"]
        cli = subprocess.check_output([sys.executable, test_agent.SOURCE / "assistant.py", *common,
                                       "today", "--include-project", "boreal"], text=True)
        output = subprocess.run([sys.executable, test_agent.SOURCE / "agent.py", *common,
                                 "--include-project", "boreal", "--briefing"], input="/attention\n/quit\n",
                                capture_output=True, text=True, check=True)
        opening, today, alerts, closed = map(json.loads, output.stdout.splitlines())
        self.assertEqual(today, json.loads(cli))
        self.assertEqual(opening["provider"], "offline")
        self.assertIn("Review options", today["answer"])
        self.assertIn("unresolved", alerts["answer"])
        self.assertNotIn("Which instrument", str(alerts))
        self.assertEqual(closed["unsaved"], 0)
