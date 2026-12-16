"""Conversational task management with disposable projects and no live models."""
import json
import subprocess
import sys
import unittest

import test_agent
import test_daily
from test_commitments import offset
from agent import Session, engine
import assistant
import dialogue


def forbidden(_):
    raise AssertionError("Local dialogue reached a provider")


class DialogueTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit

    def test_day_resolution_is_calendar_based(self):
        today = "2028-02-28"
        for value, expected in (("today", today), ("tomorrow", "2028-02-29"), ("monday", "2028-03-06"),
                                ("tuesday", "2028-02-29"), ("in 2 days", "2028-03-01"),
                                ("2029-02-29", None), ("20281231", None), ("in 0 days", None)):
            self.assertEqual(dialogue.resolve_date(value, today), expected)

    def test_create_with_deadline_without_provider_and_cancel(self):
        s = self.open(planner=forbidden, classifier=forbidden)
        self.assertEqual(s.ask("Create a task to test the reader")["status"], "clarify")
        self.assertEqual(s.unsaved, 0)
        before = s.revision
        result = s.turn("Please add task Fixtures: Collect sample data by tomorrow.")
        self.assertIn(offset(1), result["answer"])
        self.assertEqual(s.turn("Add task Fixtures: Other data")["status"], "clarify")
        self.assertEqual(s.turn("/notes")["new_tasks"][0]["title"], "Fixtures")
        self.assertEqual(s.review()["changes"][0]["after"]["due"], offset(1))
        self.assertEqual(s.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(self.mem("head"), before)
        s.turn("Create a task to draft an example")
        s.turn("/undo-task")
        self.assertEqual(s.unsaved, 1)
        s.review()
        key, = s.confirm(lambda _: True)["records"]
        item, = self.open().turn("/plan")["items"]
        self.assertEqual((item["id"], item["due"], item["title"]), (key, offset(1), "Fixtures"))
        self.assertIn("Collect sample data", item["line"])
        self.assertEqual(s.turn("Add task Fixtures: duplicate")["status"], "clarify")
        self.assertIn("OK", self.mem("lint"))

    def test_named_edits_follow_up_and_current_ids(self):
        key = self.save("Task: Weekly review — Summarize notes.")["records"][0]
        s = self.open(planner=forbidden, classifier=forbidden)
        for line in ("Set the deadline for weekly review to today", "Make it high priority",
                     "Follow up on it in 3 days", "Repeat it weekly"):
            self.assertEqual(s.turn(line)["status"], "staged")
        change, = s.review()["changes"]
        self.assertEqual(change["id"], key)
        for field, expected in (("priority", "high"), ("due", offset(0)), ("followup", offset(3)), ("repeat", "weekly")):
            self.assertEqual(change["after"][field], expected)
        s.confirm(lambda _: True)
        self.assertEqual(s.turn("Mark it done")["status"], "clarify")
        self.assertEqual(s.turn("When is Weekly review due?")["task_id"], key)
        self.assertEqual(s.turn("Mark it as complete")["status"], "staged")
        self.assertEqual(s.review()["changes"][0]["next_occurrence"]["due"], offset(7))
        new, = s.confirm(lambda _: True)["records"]
        self.assertNotEqual(new, key)
        self.assertEqual(s.turn(f"Complete {key}")["status"], "clarify")
        self.assertEqual(s.turn("Clear recurrence for Weekly review")["planning"][0]["id"], new)
        s.turn("Clear deadline for that task")
        self.assertEqual(s.review()["changes"][0]["after"]["due"], None)

    def test_trace_real_prerequisites_and_impact(self):
        a, b, c, extra = self.save("Task: Fixtures — Collect data.", "Task: Parser — Read data.",
                                   "Task: Release — Ship build.", "Task: Docs — Explain format.")["records"]
        self.commit("Make Parser depend on Fixtures", "Make Release depend on Parser",
                    "Make Release depend on Docs", "Make it high priority")
        s = self.open(planner=forbidden, classifier=forbidden)
        result = s.ask("What is blocking Release?")
        self.assertEqual(result["group"], "waiting")
        self.assertEqual(result["prerequisites"], [b, extra])
        self.assertEqual({i["id"] for i in result["evidence"]}, {a, b, c, extra})
        self.assertIn(f"Required by [{b}] · ready · Fixtures", result["answer"])
        self.assertEqual(s.ask("Show evidence"), result)
        result = s.turn("What would finishing Fixtures unblock?")
        self.assertIn(f"Ready after [{a}]", result["answer"])
        self.assertIn(f"Depends on [{b}]", result["answer"])
        self.assertNotIn(f"Ready after [{b}]", result["answer"])
        self.assertNotIn("Ready after", s.turn("What does Parser unblock?")["answer"])
        self.assertEqual(s.turn("/trace Parser")["task_id"], b)
        self.assertEqual(s.turn("What depends on it?")["task_id"], b)
        self.assertEqual(s.turn("/impact Parser")["answer"], s.ask("What depends on Parser?")["answer"])
        self.assertFalse(s.unsaved)
        self.assertEqual(s.revision, self.mem("head"))

    def test_add_prerequisite_by_reference_and_after_transition(self):
        a, b, c = self.save("Task: Fixtures — Collect data.", "Task: Reader — Process records.",
                            "Task: Report — Write summary.")["records"]
        self.commit(f"/depends {c} {a}")
        blocked = self.save("Fixtures are blocked on a sample.")["records"][0]
        self.session.turn("Show task Reader")
        staged = self.session.turn("Make Report depend on it")
        self.assertEqual(staged["planning"][0]["depends_on"], [blocked, b])
        self.session.review()
        self.session.confirm(lambda _: True)
        result = self.open().turn("What does Report need?")
        self.assertIn("blocked on a sample", result["answer"])
        self.assertNotIn(a, str(result))
        self.assertIn(blocked, result["answer"])

    def test_ambiguous_or_low_confidence_tasks_never_guess(self):
        key = self.save("Task: Reader — Check headers.")["records"][0]
        self.mem("add", "--group", "projects", "--kind", "fact", "--about", "atlas", "--source", "user",
                 "--title", "Task [done] Reader", "--text", "The reading pass is complete.")
        s = self.open()
        for line in ("Mark Reader done", "Mark it done", f"Complete {key}", "Mark Read done", "Add task Reader"):
            self.assertEqual(s.turn(line)["status"], "clarify")
        self.assertEqual(s.unsaved, 0)

    def test_why_next_explains_effective_priority_without_changing_focus(self):
        a, b, c = self.save("Task: Samples — Inspect data.", "Task: Report — Publish findings.",
                            "Task: Notes — Describe changes.")["records"]
        self.commit("Make Report depend on Samples", "Make Report high priority")
        self.assertEqual(self.session.turn("/next")["task_id"], a)
        why = self.session.turn("Why?")
        self.assertIn("higher effective priority", why["answer"])
        self.assertTrue({a, b, c} <= {e["id"] for e in why["evidence"]})
        self.assertEqual(self.session.turn("Mark it done")["planning"][0]["id"], a)

    def test_reference_is_lost_after_scope_changes_and_unknown_questions(self):
        key = self.save("Task: Fixtures — Check data.")["records"][0]
        for interruption in ("/today", "/focus", "/preferences", "/reload", "/notes", "/review", "/discard",
                             "What is 2 + 2?", "Show task Missing"):
            s = self.open()
            self.assertEqual(s.turn("/next")["task_id"], key)
            s.turn(interruption)
            self.assertEqual(s.turn("Mark it done")["status"], "clarify", interruption)
            self.assertFalse(s.unsaved)
        s = self.open()
        s.turn("/next")
        self.assertEqual(s.turn("Why?")["task_id"], key)
        self.assertEqual(s.turn("Set its deadline to tomorrow")["planning"][0]["due"], offset(1))

    def test_personalized_focus_is_local_and_explains_goal_tie(self):
        a = self.save("Task: Compile — Compile report.")["records"][0]
        self.session = Session(self.root, "boreal", "work")
        b = self.save("Task: Read — Check a citation.")["records"][0]
        goal = self.commit("/goal-here Study combinatorics.")[0]
        s = self.open(include_projects=["boreal"], planner=forbidden, classifier=forbidden)
        self.assertEqual(s.turn("/today")["items"][0]["id"], b)
        first = s.turn("Why?")
        self.assertEqual(first["mode"], "focus")
        self.assertIn("personal goal linked", first["answer"])
        self.assertIn("Study combinatorics", first["answer"])
        self.assertEqual({e["id"] for e in first["evidence"]}, {a, b, goal})
        self.assertEqual(s.ask("What should I focus on?"), first)
        self.assertEqual(s.turn("Mark it done")["status"], "clarify")
        self.assertEqual(s.turn("Mark Read done")["status"], "clarify")
        self.assertNotIn("combinatorics", str(s.turn("/handoff")))
        s.turn("Make Compile high priority")
        self.assertEqual(s.review()["mark_read"], [])
        s.confirm(lambda _: True)
        next_focus = s.turn("/focus")
        self.assertEqual(next_focus["items"][0]["id"], a)
        self.assertIn("higher effective priority", next_focus["answer"])
        personal = Session(self.root, "atlas", "personal", include_projects=["boreal"])
        self.assertNotIn("combinatorics", str(personal.turn("/focus")))

    def test_ambiguous_dates_and_qualified_sentences_never_stage(self):
        self.save("Task: Report — Publish findings.")
        s = self.open(planner=forbidden)
        for line in ("Mark Report done?", "Please mark Report done if ready", "Make Report due 2027-02-29",
                     "Set the deadline for Report to next week", "Follow up on Report when ready",
                     "Add a task to file forms by 02/04/2027", "Add task Draft: Maybe ship",
                     "Make Report high priority and then mark it done"):
            self.assertEqual(s.turn(line)["status"], "clarify", line)
        with self.assertRaises(engine.Refusal):
            s.turn("Add task Contact: Email a@example.org")
        self.assertEqual(s.unsaved, 0)

    def test_old_revision_and_changed_approval_cannot_save(self):
        self.save("Task: Write — Draft a chapter.")
        s = self.open()
        s.turn("Show task Write")
        self.mem("capture", "An unrelated change.")
        with self.assertRaisesRegex(engine.Refusal, "Reload"):
            s.turn("Mark it done")
        s.reload()
        s.turn("Create task Editing: Check prose")
        s.review()
        s.turn("/undo-task")
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        s.turn("Create task Editing: Check prose")
        s.review()
        with self.assertRaisesRegex(engine.Refusal, "changed during approval"):
            s.confirm(lambda _: (s.discard(), True)[1])

    def test_bounded_long_chain_and_cli(self):
        ids = self.save(*(f"Task: Test {i} — Review sample {i}." for i in range(11)))["records"]
        self.commit(*(f"/depends {b} {a}" for a, b in zip(ids, ids[1:])))
        result = self.session.turn("/trace Test 10")
        self.assertGreater(result["omitted"], 0)
        self.assertLessEqual(engine.size(result["answer"]), 2000)
        self.assertNotIn(ids[0], result["answer"])
        cli = subprocess.check_output([sys.executable, test_agent.SOURCE / "assistant.py", "--root", self.root,
                                       "--context", "work", "--project", "atlas", "trace", "Test 10"], text=True)
        self.assertEqual(json.loads(cli), result)

    def test_initial_due_is_bound_to_approval_and_restricted_to_new_tasks(self):
        event = {"type": "task", "title": "Example", "source": "user", "text": "Check examples.",
                 "state": "open", "due": offset(1)}
        data = {"revision": self.mem("head"), "context": "work", "project": "atlas",
                "events": [event], "summary": "Review tasks."}
        scope = (self.root, "atlas", "work")
        digest = assistant.checkpoint(*scope, data)["digest"]
        for patch in ({"due": offset(2)}, {"due": "2029-02-29"}, {"state": "done"}, {"type": "fact"}):
            with self.assertRaises(engine.Refusal):
                assistant.checkpoint(*scope, {**data, "events": [{**event, **patch}]}, approval=digest)
        self.assertEqual(self.mem("head"), data["revision"])
