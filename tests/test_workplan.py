"""Synthetic work plans through a local session, an untrusted attachment and MCP pipes."""
from copy import deepcopy
import io
import json
import unittest

import assistant
import handoff
import test_agent
import test_daily
import test_portability
from agent import engine, Session
from test_commitments import offset
from test_extraction import Terminal
from test_portability import call, rpc, INIT, READY


def step(ref, minutes=20, after=(), **settings):
    return {"ref": ref, "title": ref.title(), "text": "Work on " + ref + ".", "after": list(after),
            "minutes": minutes, **settings}


class Fixture(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit
    run_script = test_portability.PortabilityTests.run_script
    review = test_portability.PortabilityTests.review

    def packet(self, *steps):
        return {"format": "project-plan-v1", "context": "work", "project": "atlas",
                "revision": self.session.revision, "steps": list(steps)}

    def approve(self, *steps):
        packet = self.packet(*steps)
        result = self.review(packet, (Terminal("SAVE\n"), Terminal()))
        self.session.reload()
        return result["records"]


class WorkPlanTests(Fixture):
    def test_new_plan_forward_references_one_commit(self):
        initial = self.mem("head")
        self.session.turn("/step publish 10 tests | Publish | Prepare release.")
        self.session.turn("/step tests 20 code | Tests | Test locally.")
        self.session.turn("/step code 30 | Parser | Build parser.")
        p = self.session.review()
        self.assertEqual(p["changes"][0]["after"], [{"ref": "tests", "title": "Tests"}])
        self.assertEqual(self.session.review(), p)
        self.assertNotIn("digest", p)
        self.assertEqual(initial, self.mem("head"))
        self.assertEqual(self.session.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(self.session.unsaved, 3)
        self.session.review()
        result = self.session.confirm(lambda _: True)
        self.assertEqual(engine.git(self.root, "rev-parse", "HEAD^"), initial)
        publish, tests, code = result["records"]
        self.assertEqual(self.open().turn("/next")["items"][0]["id"], code)
        self.assertEqual(self.session.turn("/trace Publish")["prerequisites"], [tests])
        self.assertIn(publish, self.session.turn("/impact Parser")["answer"])
        self.assertIn("30 min", self.session.turn("/session")["answer"])
        self.assertIn("OK", self.mem("lint"))

    def test_cancel_undo_and_reload(self):
        s = self.session
        for command in ("/step", "/step a 0 | A | Test.", "/step x 20 | No detail", "/step a 3 a | A | Self."):
            with self.assertRaises(engine.Refusal):
                s.turn(command)
        s.turn("/step a 20 | A | Detail.")
        with self.assertRaises(engine.Refusal):
            s.turn("/step a 20 | Duplicate | Again.")
        self.assertEqual(s.turn("/notes")["steps"][0]["ref"], "a")
        s.turn("/undo-step")
        self.assertEqual(s.unsaved, 0)
        s.turn("/step a 20 | A | Detail.")
        s.note("Next, revise.")
        with self.assertRaises(engine.Refusal):
            s.review()
        s.turn("/steps none")
        self.assertEqual(s.unsaved, 1)
        s.discard()
        s.turn("/step a 20 | A | Detail.")
        self.assertIn("notice", s.reload())
        self.assertEqual(s.unsaved, 0)

    def test_recurring_task_preserves_minutes_after_completion(self):
        key, = self.approve(step("practice", 15, due=offset(0), repeat="weekly", followup=offset(0)))
        self.commit(f"/complete {key}")
        item = self.session.turn("/plan")["items"][0]
        self.assertNotEqual(item["id"], key)
        self.assertEqual(item["minutes"], 15)
        self.assertEqual(item["group"], "scheduled")
        self.assertEqual(self.session.turn("/schedule 60")["total"], 0)
        self.assertIn("15 min", self.session.turn("/handoff")["answer"])

    def test_existing_and_new_dependencies_share_a_graph(self):
        old = self.save("Task: Import — Prepare data.")["records"][0]
        self.commit(f"/estimate {old} 12")
        a, b = self.approve(step("load", after=[old]), step("check", after=[old, "load"]))
        self.assertEqual([i["id"] for i in self.session.turn("/schedule 52")["items"]], [old, a, b])
        self.commit(f"/complete {old}")
        self.assertEqual(self.session.turn("/schedule 40")["items"][0]["after"], [])
        with self.assertRaises(engine.Refusal):
            self.approve(step("stale", after=[old]))

    def test_bad_plans_never_persist_partial_tasks(self):
        baseline = self.mem("head")
        a = step("base")
        for steps in ([], [a, a], [a, {**step("other"), "title": "BASE"}], [a, step("new", after=["ghost"])],
                      [step("a", after=["b"]), step("b", after=["a"])], [a, step("bad", minutes=True)],
                      [step("x", after=[{}])], [step("x", after=["a", "a"]), a], [step("x", repeat="daily")],
                      [step("x", due="2025-02-29")], [step("x", priority="urgent")],
                      [step("x", repeat="weekly", due=offset(1)), step("y", after=["x"])],
                      [{**a, "text": "password=never-commit"}], [{**a, "text": "> Unverified quote"}],
                      [{**a, "state": "done"}], [{**a, "ref": "m_abc123"}], [a]*25):
            with self.subTest(steps=steps[:2]):
                with self.assertRaises(engine.Refusal):
                    self.review(self.packet(*steps))
        self.assertEqual(self.mem("head"), baseline)
        self.assertFalse((self.root / "projects/atlas.md").exists())
        self.assertEqual(engine.git(self.root, "status", "--porcelain"), "")

    def test_approval_binds_every_step(self):
        packet = self.packet(step("a"), step("b", after=["a"]))
        proposal = handoff.plan_proposal("atlas", "work", packet)
        review = assistant.checkpoint(*self.session._scope, proposal)
        for change in ({"priority": "high"}, {"minutes": 55}, {"after": []}, {"due": offset(2)}):
            copy = deepcopy(proposal)
            copy["steps"][1].update(change)
            with self.assertRaisesRegex(engine.Refusal, "Approval"):
                assistant.checkpoint(*self.session._scope, copy, approval=review["digest"])
        self.assertEqual(self.mem("head"), packet["revision"])

    def test_packet_target_approval_and_scope_guards(self):
        other = Session(self.root, "boreal", "work")
        other.note("Task: Boreal — Another project.")
        other.review()
        foreign = other.confirm(lambda _: True)["records"][0]
        self.session.reload()
        p = self.packet(step("one"))
        for bad in ({"approval": "SAVE"}, {"project": "boreal"}, {"context": "default"}, {"read": []},
                    {"steps": [step("one", after=[foreign])]}, {"steps": [step("one", id=foreign)]}):
            with self.assertRaises(engine.Refusal):
                self.review({**p, **bad})
        with self.assertRaises(engine.Refusal):
            self.review(p, (io.StringIO("SAVE\n"), Terminal()))
        self.assertEqual(self.review(p, (Terminal("no\n"), Terminal()))["status"], "cancelled")
        self.mem("capture", "Another writer.")
        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            self.review(p, (Terminal("SAVE\n"), Terminal()))

    def test_local_task_estimate_dialogue_and_clearing(self):
        key = self.save("Task: Index — Build the index.")["records"][0]
        self.assertEqual(self.session.ask("Estimate Index at 25 minutes")["status"], "clarify")
        self.commit("Estimate Index at 25 minutes")
        self.assertIn("25 min", self.session.turn("/tasks")["answer"])
        self.assertIn("25 min", self.session.turn("/changes")["answer"])
        self.commit("Clear the estimate for Index")
        self.assertIsNone(self.session.turn("/plan")["items"][0]["minutes"])
        for value in ("-1", "1.5", "0", "1441", "true"):
            with self.assertRaises(engine.Refusal):
                self.session.turn(f"/estimate {key} {value}")

    def test_raw_metadata_refuses_invalid_estimates(self):
        self.approve(step("index"))
        path = self.root / "projects/atlas.md"
        template = path.read_text()
        for value in ("-1", "0", "020", "1441", "1.5"):
            path.write_text(template.replace("minutes: 20", "minutes: " + value))
            with self.assertRaises(engine.Refusal):
                engine.Memory(self.root, "work")
        path.write_text(template)
        self.mem("lint")


class IntegrationTests(Fixture):
    def tools(self, *requests, drafts=False):
        args = ["--assistant-tools"] + (["--allow-drafts"] if drafts else [])
        data = "".join(json.dumps(r) + "\n" for r in (INIT, READY, *requests))
        result = self.run_script("mcp_server.py", *args, stdin=data)
        return [json.loads(s) for s in result.stdout.splitlines()][1:]

    def test_mcp_plan_attachment_review_and_fresh_session(self):
        self.mem("capture", "Private draft.")
        self.session.reload()
        p = self.packet(step("schema", 10), step("writer", 30, after=["schema"]))
        request = call("memory_propose_plan", revision=p["revision"], steps=p["steps"])
        self.assertIn("error", self.tools(request)[0])
        discovery, result = self.tools(rpc("tools/list"), request, drafts=True)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in discovery["result"]["tools"]))
        data = result["result"]["structuredContent"]
        self.assertEqual(data, {"status": "unsaved", "packet": p})
        self.assertNotIn("Private", str(result))
        self.assertNotIn("digest", str(result))
        self.assertEqual(self.mem("head"), p["revision"])
        preview = json.loads(self.run_script("handoff.py", "review", stdin=json.dumps(p)).stdout)
        self.assertEqual(preview["status"], "preview")
        self.assertNotIn("digest", str(preview))
        saved = self.review(p, (Terminal("SAVE\n"), Terminal()))
        self.assertEqual(self.open().turn("/schedule 40")["total"], 2)
        self.assertTrue(self.tools(request, drafts=True)[0]["result"]["isError"])
        self.assertEqual(self.mem("head"), saved["revision"])

    def test_local_mcp_scope_and_tool_results(self):
        self.mem("--context", "work", "add", "--kind", "preference", "--about", "self",
                 "--source", "user", "--text", "Hidden profile.")
        self.session.reload()
        a, b = self.approve(step("reader"), step("exports", after=["reader"]))
        rev = self.session.revision
        tools = [("memory_brief", {}, "Suggested next"), ("memory_schedule", {"minutes": 60}, "only after"),
                 ("memory_trace", {"id": b}, a), ("memory_impact", {"id": a}, b),
                 ("memory_record", {"id": a}, "Reader")]
        replies = self.tools(*(call(tool, revision=rev, **args) for tool, args, _ in tools))
        for reply, (_, _, expected) in zip(replies, tools, strict=True):
            self.assertNotIn("Hidden profile", str(reply))
            self.assertFalse(reply["result"]["isError"])
            self.assertIn(expected, reply["result"]["structuredContent"]["answer"])
        self.assertEqual(self.mem("head"), rev)

    def test_mcp_bad_input_returns_no_evidence(self):
        self.approve(step("writer"))
        rev = self.session.revision
        bad = [call("memory_brief", revision="0"*40), call("memory_schedule", minutes=True, revision=rev),
               call("memory_schedule", minutes=0, revision=rev), call("memory_record", id="m_zzzzzz", revision=rev),
               call("memory_trace", revision=rev, id="../path"), call("memory_brief", revision=rev, project="boreal"),
               call("memory_propose_plan", revision=rev, steps=[step("writer")])]
        for reply in self.tools(*bad, drafts=True):
            self.assertTrue(reply["result"]["isError"])
            self.assertNotIn("Writer", str(reply))

    def test_focus_packet_and_mcp_show_only_relevant_current_evidence(self):
        old = self.save("We chose CSV for exports because the reader supports it.")["records"][0]
        current, unrelated = self.save("We switched to TSV for exports because quoted fields contain commas.",
                                       "Fact: Colour — The interface uses blue.")["records"]
        engine_id, reader, other = self.approve(step("engine"), step("exports", after=["engine"]), step("other"))
        s = self.open(planner=lambda _: self.fail("Unexpected planner callback"))
        focused = s.turn("/prepare Exports")
        self.assertEqual(focused, s.ask("Prepare me for Exports."))
        self.assertEqual([item["id"] for item in focused["evidence"]], [reader, engine_id, current])
        self.assertIn("direct prerequisite", focused["answer"])
        self.assertIn("possible relevance by keyword", focused["answer"])
        self.assertIn("waiting", focused["answer"])
        doc = self.run_script("handoff.py", "bundle", "--task", reader, "--all-pages").stdout
        for absent in (old, unrelated, other, "CSV", "blue"):
            self.assertNotIn(absent, doc)
        self.assertIn(current, doc)
        result = self.tools(call("memory_prepare", revision=s.revision, id=reader))[0]["result"]
        self.assertEqual(result["structuredContent"], focused)

    def test_focus_refuses_missing_mixed_and_superseded_targets(self):
        key, = self.approve(step("tables"))
        self.commit(f"/complete {key}")
        for name in (key, "unknown", ""):
            with self.assertRaises(engine.Refusal):
                self.session.turn("/prepare " + name)
        for opts in ({"ids": [key]}, {"since": self.session.revision}, {"expected": "old"}):
            with self.assertRaises(engine.Refusal):
                handoff.bundle(*self.session._scope, task="tables", **opts)

    def test_load_memory_preserves_staged_plan_and_approval(self):
        self.save("Our goal is offline reading.")
        self.session.turn("/step tests 10 | Tests | Run checks.")
        self.session.review()
        opening = self.session.turn("Load memory")
        self.assertEqual(opening["staged"], 1)
        self.assertIn("offline reading", opening["brief"]["answer"])
        self.assertNotIn("Run checks", str(opening))
        self.session.confirm(lambda _: True)
        self.assertIn("Run checks", self.open().turn("load memory")["brief"]["answer"])

    def test_focused_pages_pin_an_unchanged_revision(self):
        entries = [step(f"part-{i}") for i in range(8)]
        ids = self.approve(*entries, step("release", after=[e["ref"] for e in entries]))
        first = self.session.turn("/prepare Release")
        self.assertEqual(first["pages"], 2)
        second = self.session.turn("/prepare Release --page 2")
        self.assertCountEqual([r["id"] for r in first["evidence"] + second["evidence"]], ids)
        self.mem("capture", "Another session.")
        with self.assertRaises(engine.Refusal):
            self.session.turn("/prepare Release --page 2")
