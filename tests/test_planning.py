"""Project planning through the agent, host API and disposable Markdown folders."""
import unittest
from unittest.mock import patch

import test_agent
import test_assistant
from agent import engine
import planning


class PlanningTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    open = test_agent.SessionTests.open

    def tasks(self):
        return self.save("Task: Fixtures — Collect samples.", "Task: Parser — Check quotes.",
                         "Task: Release — Build archive.", "Task: Docs — Explain settings.")["records"]

    def configure(self, *commands):
        for command in commands:
            self.assertEqual(self.session.turn(command)["status"], "staged")
        review = self.session.review()
        self.assertEqual(review["status"], "preview")
        return self.session.confirm(lambda current: current["changes"] == review["changes"])

    def test_transitive_priority_and_completion_after_restart(self):
        fixture, parser, release, docs = self.tasks()
        self.configure(f"/depends {parser} {fixture}", f"/depends {release} {parser}",
                       f"/priority {release} high", f"/priority {fixture} low")
        session = self.open()
        self.assertIn("4 unfinished", session.opening["index_entry"])
        plan = session.turn("/plan")
        self.assertEqual(plan["counts"]["ready"], 2)
        self.assertEqual(plan["counts"]["waiting"], 2)
        first = plan["items"][0]
        self.assertEqual((first["id"], first["priority"], first["effective_priority"], first["downstream"]),
                         (fixture, "low", "high", 2))
        self.assertIn(release, first["line"])
        self.assertIn("Collect samples.", first["line"])
        self.assertIn("needed for Release", first["line"])
        self.assertEqual(session.ask("What is next on Atlas?")["items"], [first])
        self.assertEqual(session.ask("What should I work on next?")["items"], [first])
        self.assertEqual(session.ask("Show evidence")["items"], [first])
        done = self.save("Fixtures are done.")["records"][0]
        with self.assertRaisesRegex(engine.Refusal, "Reload"):
            session.turn("/next")
        fresh = self.open().turn("/next")
        self.assertEqual(fresh["items"][0]["id"], parser)
        self.assertIn(f"done [{done}]", fresh["answer"])
        self.assertNotIn(fixture, fresh["answer"])
        self.assertEqual({b["id"] for b in fresh["evidence"]}, {parser, done, release})
        self.assertEqual(self.open().turn("/plan")["counts"]["done"], 1)
        self.assertIn("OK", self.mem("lint"))

    def test_reopened_dependency_and_long_history_survive_maintenance(self):
        fixture, parser, release, docs = self.tasks()
        self.configure(f"/depends {parser} {fixture}", f"/priority {parser} high")
        for state in ("done", "open", "blocked", "done", "open"):
            latest = self.save(f"Fixtures are {state}.")["records"][0]
        self.mem("maintain", "--apply")
        self.assertIn(fixture, (self.root / "archive/projects/atlas.md").read_text())
        plan = self.open().turn("/plan")
        self.assertEqual(plan["items"][0]["id"], latest)
        self.assertIn(f"needs [{latest}]", plan["answer"])
        self.assertEqual(plan["counts"]["waiting"], 1)
        self.assertIn("OK", self.mem("lint"))

    def test_forgotten_prerequisite_stays_unavailable_until_removed(self):
        fixture, parser, *_ = self.tasks()
        self.configure(f"/depends {parser} {fixture}", f"/priority {parser} high")
        self.mem("forget", fixture, "--reason", "Remove obsolete samples.")
        self.session = self.open()
        result = self.session.turn("/plan")
        self.assertIn("unavailable prerequisite", result["answer"])
        self.assertNotIn("Fixtures", str(result))
        self.assertNotIn(fixture, str(result))
        self.assertEqual(result["counts"]["review"], 1)
        self.configure(f"/depends {parser} none")
        self.assertEqual(self.open().turn("/next")["items"][0]["id"], parser)
        self.assertIn("OK", self.mem("lint"))

    def test_manual_block_and_low_confidence_do_not_unlock_work(self):
        first, second = self.save("Tests are blocked on a sample.", "Task: Release — Build archive.")["records"]
        self.configure(f"/depends {second} {first}")
        plan = self.open().turn("/plan")
        self.assertIn("No ready task", plan["answer"])
        self.assertIn("blocked on a sample", plan["answer"])
        self.assertEqual(plan["counts"]["waiting"], 1)
        done = self.save("Tests are done.")["records"][0]
        self.mem("update", done, "--confidence", "low")
        check = self.open().turn("/plan")
        self.assertEqual(check["counts"]["review"], 2)
        self.assertEqual(check["counts"]["ready"], 0)
        self.assertIn(f"verify [{done}]", check["answer"])
        self.assertNotIn("Suggested next", check["answer"])

    def test_edits_are_local_require_approval_and_invalidate_old_review(self):
        a, b, *_ = self.tasks()

        def forbidden(_):
            self.fail("Local planning must never call a model")

        session = self.open(planner=forbidden, classifier=forbidden)
        before = session.revision
        self.assertEqual(session.ask("Show my project plan")["mode"], "plan")
        session.turn(f"/priority {b} high")
        session.turn(f"/depends {b} {a}")
        preview = session.turn("/review")
        self.assertEqual(preview["changes"][0]["after"]["depends_on"][0]["id"], a)
        self.assertEqual(session.turn("/next")["counts"]["waiting"], 0)
        session.turn(f"/unplan {b}")
        with self.assertRaises(engine.Refusal):
            session.confirm(lambda _: True)
        session.turn(f"/priority {a} high")
        session.review()
        self.assertEqual(session.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(self.mem("head"), before)
        session.turn("/reload")
        self.assertEqual(session.turn("/notes")["planning"], [])
        self.assertEqual(session.review()["status"], "no_changes")
        session.turn(f"/priority {b} low")
        session.turn("/discard")
        self.assertEqual(session.turn("/notes")["planning"], [])

    def test_shared_prerequisite_counts_each_descendant_once(self):
        root, left, right, finish = self.tasks()
        saved = self.configure(f"/depends {left} {root}", f"/depends {right} {root}",
                               f"/depends {finish} {left} {right}", f"/priority {finish} high")
        self.assertEqual(set(saved["records"]), {left, right, finish})
        plan = self.open().turn("/plan")
        self.assertEqual(plan["items"][0]["downstream"], 3)
        self.save("Fixtures are done.", "Parser is done.")
        plan = self.open().turn("/plan")
        self.assertEqual(plan["items"][0]["id"], right)
        self.assertEqual(plan["items"][1]["group"], "waiting")
        self.assertIn(f"needs [{right}]", plan["items"][1]["line"])

    def test_conflicting_task_states_require_verification(self):
        a, b = self.save("Task: Samples — Collect examples.", "Task: Parse — Run parser.")["records"]
        self.configure(f"/depends {b} {a}")
        self.mem("add", "--group", "projects", "--kind", "fact", "--about", "atlas",
                 "--source", "user", "--title", "Task [done] Samples", "--text", "Collected all examples.")
        result = self.open().turn("/plan")
        self.assertEqual(result["counts"]["ready"], 0)
        self.assertEqual(result["counts"]["review"], 3)
        self.assertIn("conflicting task records", result["answer"])
        self.assertIn(f"verify [{a}]", result["answer"])

    def test_cycles_stale_ids_and_foreign_targets_cannot_commit(self):
        a, b, c, _ = self.tasks()
        rev = self.session.revision
        for command in (f"/depends {b} {a}", f"/depends {c} {b}", f"/depends {a} {c}"):
            self.session.turn(command)
        with self.assertRaisesRegex(engine.Refusal, "Circular"):
            self.session.review()
        self.assertEqual(self.mem("head"), rev)
        self.session.turn(f"/unplan {a}")
        self.session.review()
        self.session.confirm(lambda _: True)
        self.save("Fixtures are done.")
        other = test_agent.Session(self.root, "boreal", "work")
        other.note("Task: Secretariat — Check documents.")
        other.review()
        foreign = other.confirm(lambda _: True)["records"][0]
        for command in (f"/depends {b} {a}", f"/depends {b} {foreign}", f"/priority {foreign} high"):
            s = self.open()
            s.turn(command)
            with self.assertRaises(engine.Refusal):
                s.review()
            self.assertEqual(s.revision, self.mem("head"))
            self.assertNotIn("Secretariat", str(s.turn("/plan")))
        for command in (f"/priority {b} urgent", f"/depends {b} {b}", f"/depends {b} {c} {c}", "/plan 0"):
            with self.assertRaises(engine.Refusal):
                self.open().turn(command)

    def test_attention_and_explicit_next_action_without_tasks(self):
        self.assertEqual(self.session.turn("/next")["status"], "not_stored")
        self.save("Next, collect a sample.", "Open question: Which format?", "Blocker: No reader.")
        result = self.open().turn("What is next?")
        self.assertIn("collect a sample", result["answer"])
        self.assertIn("1 unresolved", result["answer"])
        self.assertNotIn("Which format", str(result))
        self.assertIn("No reader", self.open().turn("/plan")["answer"])

    def test_pagination_is_bounded_and_does_not_drop_tasks(self):
        records = self.save(*(f"Task: Item {i} — Write example {i}." for i in range(12)))["records"]
        session = self.open()
        with patch.object(engine, "age", return_value=31):
            pages = [session.turn("/plan"), session.turn("/plan 2")]
        self.assertEqual(pages[0]["pages"], 2)
        self.assertIn("last updated", pages[0]["answer"])
        self.assertEqual(sorted(i["id"] for p in pages for i in p["items"]), sorted(records))
        self.assertTrue(all(engine.size(p["answer"]) <= planning.BUDGET for p in pages))
        self.assertEqual(self.mem("head"), session.revision)

    def test_state_change_carries_settings_and_review_is_one_commit(self):
        a, b, *_ = self.tasks()
        self.session.turn(f"/priority {b} high")
        self.session.turn(f"/depends {b} {a}")
        self.session.note("Next, review the sample.")
        review = self.session.review()
        self.assertEqual([c["action"] for c in review["changes"]], ["add", "plan"])
        rev = self.mem("head")
        self.session.confirm(lambda _: True)
        self.assertEqual(len(self.mem("changes", rev).splitlines()), 1)
        new = self.save("Parser is blocked on a review.")["records"][0]
        row = next(i for i in self.open().turn("/plan")["items"] if i["id"] == new)
        self.assertEqual((row["priority"], row["group"]), ("high", "blocked"))
        self.assertIn(a, row["refs"])


class HostPlanningTests(unittest.TestCase):
    setUp = test_assistant.AssistantTests.setUp
    mem = test_assistant.AssistantTests.mem
    cli = test_assistant.AssistantTests.cli
    batch = test_assistant.AssistantTests.batch
    save = test_assistant.AssistantTests.save

    def test_cli_plan_and_digest_binding(self):
        event = test_assistant.event
        a, b = self.save(self.batch(event("task", "Write tests.", title="Tests", state="open"),
                                    event("task", "Build it.", title="Build", state="open")))["records"]
        proposal = self.batch(planning=[{"id": a, "priority": "high", "depends_on": [b]}])
        review = self.cli("review", payload=proposal)
        proposal["planning"][0]["depends_on"] = []
        self.cli("save", "--approval", review["digest"], payload=proposal, code=2)
        self.assertEqual(self.mem("head"), proposal["revision"])
        self.save(proposal)
        self.assertEqual(self.cli("next")["items"][0]["id"], a)
        self.assertEqual(self.cli("plan", "--page", "1"), self.cli("ask", "Which tasks are ready?"))
        for edit in ({"id": b, "priority": "urgent"}, {"id": b, "depends_on": a}, {"id": b, "state": "done"},
                     {"id": a, "depends_on": [b, b]}, {"id": a, "depends_on": [a]}, {"id": b}):
            self.cli("review", payload=self.batch(planning=[edit]), code=2)
        self.assertIn("OK", self.mem("lint"))
