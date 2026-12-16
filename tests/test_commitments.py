"""Calendar behavior in temporary folders. No scheduler, model or external account."""
from datetime import date, timedelta
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_agent
import test_daily
from agent import Session, engine
import assistant


def offset(days):
    return (date.today() + timedelta(days=days)).isoformat()


class CalendarTests(unittest.TestCase):
    def test_month_end_recovers_anchor_and_does_not_drift(self):
        task = {"title": "Task [open] Practice", "kind": "fact", "confidence": "high",
                "due": "2028-01-31", "repeat": "monthly", "repeat_anchor": "2028-01-31"}
        for completed, expected in (("2028-01-31", "2028-02-29"), ("2028-02-29", "2028-03-31"),
                                    ("2028-04-01", "2028-04-30"), ("2028-12-31", "2029-01-31"),
                                    ("2029-01-31", "2029-02-28"), ("2029-02-28", "2029-03-31")):
            self.assertEqual(engine.next_due(task, completed), expected)
            task["due"] = expected
        with self.assertRaises(engine.Refusal):
            engine.next_due(task, "9999-12-31")

    def test_late_weekly_completion_keeps_the_weekday(self):
        row = {"title": "Task [open] Review", "kind": "fact", "confidence": "high",
               "due": "2026-12-01", "repeat": "weekly"}
        self.assertEqual(engine.next_due(row, "2026-12-29"), "2027-01-05")
        self.assertEqual(engine.next_due(row, "2026-12-31"), "2027-01-05")
        self.assertEqual(engine.next_due({**row, "repeat": "daily"}, "2026-12-31"), "2027-01-01")


class CommitmentTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    open = test_agent.SessionTests.open
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit

    def task(self):
        return self.save("Task: Practice — Solve three examples.")["records"][0]

    def test_review_cancel_advance_and_fresh_session(self):
        key = self.task()
        self.commit(f"/priority {key} high", f"/due {key} {offset(-2)}", f"/repeat {key} weekly",
                    f"/followup {key} {offset(0)}")
        before = self.mem("head")
        self.session.turn(f"/complete {key}")
        review = self.session.review()
        self.assertEqual(review["changes"][0]["next_occurrence"]["due"], offset(5))
        self.assertEqual(self.session.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(before, self.mem("head"))
        self.assertIn(key, self.open().turn("/today")["answer"])
        self.session.review()
        new = self.session.confirm(lambda _: True)["records"][0]
        self.assertNotEqual(new, key)
        self.assertEqual(len(self.mem("changes", before).splitlines()), 1)
        fresh = self.open()
        plan = fresh.turn("/plan")
        self.assertEqual(plan["counts"]["scheduled"], 1)
        self.assertEqual(plan["counts"]["ready"], 0)
        item, = plan["items"]
        self.assertEqual((item["id"], item["due"], item["priority"]), (new, offset(5), "high"))
        self.assertIsNone(item["followup"])
        for mode in ("/next", "/today", "/followups", "/attention"):
            self.assertFalse(fresh.turn(mode)["items"])
        self.assertIn("repeats weekly", fresh.turn("/handoff")["answer"])
        self.assertIn("Task [done] Practice", fresh.turn("/history Practice")["answer"])
        self.assertIn("Solve three examples", fresh.turn("/tasks")["answer"])
        self.assertIn("OK", self.mem("lint"))
        for target in (key, new):
            fresh.turn(f"/complete {target}")
            with self.assertRaises(engine.Refusal):
                fresh.review()
            fresh.discard()

    def test_note_completion_keeps_one_occurrence_across_months_and_maintenance(self):
        class Clock(date):
            now = "2032-01-31"

            @classmethod
            def today(cls):
                return cls.fromisoformat(cls.now)

        with patch.object(engine.dt, "date", Clock):
            key = self.task()
            self.commit(f"/repeat {key} monthly", f"/due {key} {Clock.now}")
            for day, due in (("2032-01-31", "2032-02-29"), ("2032-02-29", "2032-03-31"),
                             ("2032-03-31", "2032-04-30")):
                Clock.now = day
                self.assertEqual(self.open().turn("/today")["ready_count"], 1)
                self.save("Practice is done.")
                item, = self.open().turn("/plan")["items"]
                self.assertEqual(item["due"], due)
                self.assertIn("Solve three examples", item["line"])
            # Run maintenance on the same simulated day as the most recent save.
            with engine.locked(self.root, True, 10), patch("builtins.print"):
                engine.dispatch(self.root, engine.parser().parse_args(["maintain", "--apply"]))
            self.assertIn(key, (self.root / "archive/projects/atlas.md").read_text())
        self.assertEqual(self.open().turn("/plan")["items"][0]["due"], "2032-04-30")
        self.assertIn("OK", self.mem("lint"))

    def test_age_only_maintenance_preserves_dated_commitments(self):
        a, b = self.save("Task: Inspect — Check samples.", "Task: Reflect — Review progress.")["records"]
        self.commit(f"/followup {a} {offset(240)}", f"/due {b} {offset(290)}")
        with patch.object(engine, "age", return_value=200):
            memory = engine.Memory(self.root, "work")
            actions = memory.maintenance()
            self.assertNotIn(a, actions)
            self.assertNotIn(b, actions)

    def test_stop_repeat_and_clear_deadline_or_check(self):
        key = self.task()
        self.commit(f"/repeat {key} daily", f"/due {key} {offset(1)}", f"/followup {key} {offset(0)}")
        self.session.turn(f"/due {key} none")
        with self.assertRaisesRegex(engine.Refusal, "due date"):
            self.session.review()
        self.session.turn(f"/repeat {key} none")
        self.session.turn(f"/followup {key} none")
        self.session.review()
        self.session.confirm(lambda _: True)
        task = self.open().turn("/today")["items"][0]
        for field in ("due", "repeat", "followup"):
            self.assertIsNone(task[field])
        self.commit(f"/complete {key}")
        self.assertEqual(self.open().turn("/plan")["counts"]["done"], 1)
        self.assertFalse(self.open().turn("/week")["items"])

    def test_recurring_prerequisite_rejected_in_both_orders(self):
        a, b = self.save("Task: Review — Run checks.", "Task: Publish — Release files.")["records"]
        self.commit(f"/depends {b} {a}")
        with self.assertRaisesRegex(engine.Refusal, "prerequisite"):
            self.commit(f"/due {a} {offset(0)}", f"/repeat {a} daily")
        self.session.discard()
        self.commit(f"/depends {b} none", f"/due {a} {offset(0)}", f"/repeat {a} daily")
        with self.assertRaisesRegex(engine.Refusal, "prerequisite"):
            self.commit(f"/depends {b} {a}")
        self.assertIn("OK", self.mem("lint"))

    def test_followup_does_not_change_deadline_or_release_blocked_work(self):
        key = self.task()
        self.commit(f"/due {key} {offset(12)}", f"/followup {key} {offset(-1)}")
        blocked = self.save("Practice is blocked on feedback.")["records"][0]
        fresh = self.open()
        self.assertFalse(fresh.turn("/today")["items"])
        self.assertIn(blocked, fresh.turn("/today")["answer"])
        self.assertIn(blocked, [e["id"] for e in fresh.turn("/today")["evidence"]])
        item, = fresh.ask("Show my follow-ups")["items"]
        self.assertEqual((item["group"], item["timing"], item["due"]), ("blocked", "overdue", offset(12)))
        self.assertIn("follow-up overdue", fresh.turn("/attention")["answer"])
        self.commit(f"/followup {blocked} {offset(2)}")
        self.assertFalse(self.open().turn("/followups")["items"])
        self.assertEqual(self.open().turn("/week")["items"][0]["date"], offset(2))
        self.commit(f"/complete {blocked}")
        self.assertFalse(self.open().turn("/week")["items"])

    def test_week_bounds_merging_order_and_pagination(self):
        keys = self.save(*(f"Task: Exercise {i} — Solve problem {i}." for i in range(10)))["records"]
        dates = [7, 6, 5, 4, 3, 2, 1, 0, -1, -2]
        self.commit(*(f"/due {k} {offset(n)}" for k, n in zip(keys, dates)),
                    f"/followup {keys[7]} {offset(0)}", f"/followup {keys[0]} {offset(1)}")
        first = self.session.ask("Plan my week")
        pages = [first] + [self.session.turn(f"/week {i}") for i in range(2, first["pages"] + 1)]
        items = [i for page in pages for i in page["items"]]
        self.assertEqual([i["date"] for i in items], [offset(n) for n in (-2, -1, 0, 1, 1, 2, 3, 4, 5, 6)])
        self.assertEqual(items[2]["event"], "deadline and follow-up")
        self.assertTrue(all(engine.size(p["answer"]) <= 2000 for p in pages))
        self.assertEqual(self.session.revision, self.mem("head"))

    def test_progress_is_private_scoped_and_never_auto_completes(self):
        self.task()
        goal = self.commit("/goal-here Study combinatorics.")[0]
        self.assertEqual(self.commit(f"/progress {goal} 2/3", f"/target {goal} {offset(0)}"), [goal])
        fresh = self.open(planner=lambda _: self.fail("Unexpected model lookup"))
        self.assertIn("2/3 (66%)", fresh.ask("How are my goals going?")["answer"])
        self.assertIn("goal review", fresh.turn("/attention")["answer"])
        self.assertIn("combinatorics", fresh.turn("/week")["answer"])
        self.assertNotIn("combinatorics", str(fresh.turn("/handoff")))
        for path in ("INDEX.md", "projects/atlas.md", f"sessions/{offset(0)}.md"):
            self.assertNotIn("combinatorics", (self.root / path).read_text())
        for project, context in (("atlas", "personal"), ("boreal", "work")):
            other = Session(self.root, project, context)
            self.assertNotIn("combinatorics", str(other.turn("/week")))
            other.turn(f"/progress {goal} 3/3")
            with self.assertRaises(engine.Refusal):
                other.review()
        self.commit(f"/progress {goal} 3/3", f"/target {goal} none")
        self.assertIn("confirm achievement", self.open().turn("/goals")["answer"])
        self.assertFalse(self.open().turn("/attention")["items"])
        self.commit(f"/achieve {goal}")
        self.assertFalse(self.open().turn("/goals")["items"])
        self.assertIn("progress: 3/3", (self.root / "archive/contexts/work/GOALS.md").read_text())

    def test_local_only_secondary_scope_and_host_cli(self):
        primary = self.task()
        self.session = Session(self.root, "boreal", "work")
        second = self.save("Task: Report — Inspect the charts.")["records"][0]
        self.commit(f"/followup {second} {offset(0)}")
        self.assertFalse(self.open().turn("/followups")["items"])
        s = self.open(include_projects=["boreal"], planner=lambda _: self.fail("Provider called"))
        self.assertIn(second, s.ask("What should I follow up on?")["answer"])
        self.assertNotIn(second, str(s.turn("/handoff")))
        s.turn(f"/complete {second}")
        with self.assertRaises(engine.Refusal):
            s.review()
        s.discard()
        s.turn(f"/followup {primary} {offset(0)}")
        self.assertEqual(s.review()["mark_read"], [])
        cli = subprocess.check_output([sys.executable, test_agent.SOURCE / "assistant.py",
                                       "--root", self.root, "--project", "atlas", "--context", "work",
                                       "week", "--include-project", "boreal"], text=True)
        self.assertEqual(json.loads(cli), s.turn("/week"))

    def test_invalid_actions_reload_and_review_race(self):
        key = self.task()
        for line in (f"/repeat {key} yearly", f"/followup {key} tomorrow", f"/complete {key} now",
                     f"/target {key} 2026-02-29", *(f"/progress {key} {x}" for x in
                     ("-1/4", "1/0", "5/4", "0.5/1", "01/2", "9999999999/9999999999"))):
            with self.assertRaises(engine.Refusal):
                self.session.turn(line)
        self.assertEqual(self.session.unsaved, 0)
        self.session.turn(f"/repeat {key} weekly")
        with self.assertRaises(engine.Refusal):
            self.session.review()
        with self.assertRaises(engine.Refusal):
            self.session.turn(f"/complete {key}")
        self.session.turn(f"/unplan {key}")
        self.session.turn(f"/followup {key} {offset(0)}")
        self.session.review()
        self.mem("capture", "An unrelated change.")
        with self.assertRaises(engine.Refusal):
            self.session.confirm(lambda _: self.fail("Stale preview accepted"))
        self.assertFalse(self.session.reload()["staged"])
        self.assertFalse(self.session.turn("/followups")["items"])

    def test_approval_covers_cadence_followup_and_goal_progress(self):
        key = self.task()
        goal = self.commit("/goal Learn to draw.")[0]
        scope = (self.root, "atlas", "work")
        plan = {"id": key, "repeat": "daily", "due": offset(0), "followup": offset(0)}
        change = {"revision": self.mem("head"), "project": "atlas", "context": "work", "events": [],
                  "summary": "Reviewed work.", "planning": [plan],
                  "goals": [{"op": "progress", "id": goal, "value": "1/4"}]}
        digest = assistant.checkpoint(*scope, change)["digest"]
        for patch_data in ({"planning": [{**plan, "repeat": "monthly"}]},
                           {"planning": [{**plan, "followup": offset(1)}]},
                           {"goals": [{"op": "progress", "id": goal, "value": "2/4"}]}):
            with self.assertRaises(engine.Refusal):
                assistant.checkpoint(*scope, {**change, **patch_data}, approval=digest)
        self.assertEqual(change["revision"], self.mem("head"))
