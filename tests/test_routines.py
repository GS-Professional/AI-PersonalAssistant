"""Project briefings, conditional schedules, and offline calendar exports."""
import json
import unittest
from unittest.mock import patch

import calendar_export as cal
import test_personal
from agent import Session, engine
from test_commitments import offset
from test_workplan import Fixture, step


class ScheduleTests(Fixture):
    def test_deferred_work_and_conditional_chain(self):
        first, second, third, extra = self.approve(
            step("design", 25), step("code", 40, ["design"]),
            step("test", 15, ["code"], priority="high", due=offset(-1)), step("other", 10))
        full = self.session.turn("/schedule 90")
        self.assertEqual([r["id"] for r in full["items"]], [first, second, third, extra])
        self.assertEqual(full["used"], 90)
        self.assertEqual(full["items"][2]["after"], [second])
        self.assertIn("needed by " + offset(-1), full["answer"])
        small = self.session.turn("/schedule 50")
        self.assertEqual(small["remaining"], 15)
        self.assertEqual([r["id"] for r in small["items"]], [first, extra])
        self.assertEqual(small["deferred"]["too_long"], 1)
        self.assertEqual(small["deferred"]["waiting"], 1)
        self.assertEqual(self.session.turn("/plan")["counts"]["waiting"], 2)

    def test_no_guessed_estimates_or_implicit_release(self):
        key = self.save("Task: Unestimated — Find docs.", "Blocked: Review — Missing fixture.")["records"][0]
        self.approve(step("later", 10, [key]), step("repeat", due=offset(1), repeat="weekly"))
        plan = self.session.turn("/schedule 240")
        self.assertFalse(plan["items"])
        self.assertEqual(plan["deferred"], {"unestimated": 1, "blocked": 1, "waiting": 1, "scheduled": 1})
        self.assertIn("No estimated work fits", plan["answer"])

    def test_diamond_and_shared_dependencies(self):
        a, b, c, d = self.approve(step("a"), step("b", after=["a"]), step("c", after=["a"]),
                                  step("d", after=["c", "b"]))
        result = self.session.ask("Plan my next 80 minutes.")
        self.assertEqual([r["id"] for r in result["items"]], [a, b, c, d])
        self.assertCountEqual(result["items"][-1]["after"], [b, c])
        self.assertEqual(result["used"], 80)

    def test_local_only_cross_project_schedule(self):
        a, = self.approve(step("parser", 30))
        s = Session(self.root, "boreal", "work")
        s.turn("/step other 20 | Startup | Launch example.")
        s.review()
        b = s.confirm(lambda _: True)["records"][0]
        s.turn(f"/priority {b} high")
        s.review()
        s.confirm(lambda _: True)
        local = self.open(include_projects=["boreal"], planner=test_personal.forbidden,
                          classifier=test_personal.forbidden)
        result = local.turn("I have 50 minutes, what can I do?")
        self.assertEqual([r["id"] for r in result["items"]], [b, a])
        self.assertNotIn(b, str(local.turn("/brief")))
        self.assertNotIn(b, str(self.open().turn("/schedule 50")))
        self.assertEqual(local.ask("Why?")["status"], "clarify")
        self.assertEqual(local.unsaved, 0)
        self.assertEqual(self.mem("head"), result["revision"])
        cli = self.run_script("assistant.py", "schedule", "50", "--include-project", "boreal")
        self.assertEqual(json.loads(cli.stdout), result)

    def test_pages_reassemble_and_invalid_budgets_fail(self):
        ids = self.approve(*(step(f"task-{i}", 5) for i in range(24)))
        first = self.session.turn("/schedule 120")
        self.assertGreaterEqual(first["pages"], 3)
        items = []
        for p in range(1, first["pages"] + 1):
            data = self.session.turn(f"/schedule 120 --page {p}")
            self.assertLessEqual(engine.size(data["answer"]), 2000)
            self.assertEqual(data["used"], 120)
            items.extend(data["items"])
        self.assertCountEqual([i["id"] for i in items], ids)
        self.assertEqual([i["start"] for i in items], list(range(0, 120, 5)))
        for arg in ("", "-10", "12.5", "0", "1441", "60 --page 4", "60 --page 0"):
            with self.assertRaises(engine.Refusal):
                self.session.turn("/schedule " + arg)

    def test_stale_or_dirty_state_refused(self):
        self.approve(step("one"))
        self.mem("capture", "New revision.")
        for command in ("/brief", "/schedule 30"):
            with self.assertRaisesRegex(engine.Refusal, "Reload"):
                self.session.turn(command)
        self.session.reload()
        (self.root / "inbox.md").write_text("# Inbox\n\n")
        with self.assertRaisesRegex(engine.Refusal, "uncommitted"):
            self.session.turn("/brief")


class BriefTests(Fixture):
    def test_current_records_only_and_no_provider(self):
        first = self.save("Our goal is offline reading.", "We chose CSV for exports.",
                          "Parser tests are blocked on a fixture.", "Open question: Hidden question text?")
        self.save("We switched to TSV for exports.", "We finished the parser.")
        self.approve(step("docs", 20))
        s = self.open(planner=test_personal.forbidden, classifier=test_personal.forbidden)
        s.turn("/note Next, private draft.")
        result = s.turn("Brief me on Atlas.")
        self.assertEqual(result, s.turn("/brief"))
        self.assertEqual(json.loads(self.run_script("assistant.py", "brief").stdout), result)
        self.assertEqual(json.loads(self.run_script("assistant.py", "ask", "Prepare my standup").stdout), result)
        for item in ("Suggested next", "fixture", "TSV", "1 unresolved", "offline reading", "finished"):
            self.assertIn(item, result["answer"])
        for item in (first["records"][1], "CSV", "Hidden question", "private draft"):
            self.assertNotIn(item, str(result))
        self.assertEqual(s.unsaved, 1)
        self.assertEqual(self.mem("head"), result["revision"])

    def test_standup_limits_and_warnings(self):
        self.mem("add", "--group", "projects", "--about", "atlas", "--title", "Goal", "--kind", "fact",
                 "--text", "Unconfirmed purpose.", "--confidence", "low", "--source", "user")
        self.session.reload()
        ids = self.approve(*(step(f"fixture-{i}", 30, due=offset(0)) for i in range(18)))
        first = self.session.turn("/brief")
        self.assertIn("uncertain", first["answer"])
        self.assertGreater(first["pages"], 1)
        found = []
        for p in range(1, first["pages"] + 1):
            page = self.session.turn(f"/brief --page {p}")
            self.assertLessEqual(engine.size(page["answer"]), 2000)
            found.extend(e["id"] for e in page["evidence"] if e["id"] in ids)
        self.assertCountEqual(ids, found)

    def test_no_claims_in_empty_project(self):
        self.assertEqual(self.session.turn("/brief")["status"], "not_stored")
        self.assertEqual(self.session.turn("/schedule 10")["status"], "not_stored")
        self.assertEqual(self.session.turn("What is 12 times 5?")["status"], "skipped")


class ExportTests(Fixture):
    def setUp(self):
        super().setUp()
        self.scope = self.session._scope
        self.output = self.root.parent / "work.ics"

    def test_preview_approved_export_matches_exact_scope_and_commit(self):
        a, b = self.approve(step("write", due=offset(0), followup=offset(0)),
                            step("publish", due=offset(6), followup=offset(1)))
        report = cal.preview(*self.scope)
        self.assertEqual([event["id"] for event in report["events"]], [a, b, b])
        self.assertFalse(self.output.exists())
        self.assertEqual(report, json.loads(self.run_script("calendar_export.py", "deadlines").stdout))
        self.run_script("calendar_export.py", "--output", str(self.output), "--approval", report["digest"], "deadlines")
        data = self.output.read_bytes()
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(data.count(b"BEGIN:VEVENT"), 3)
        self.assertTrue(data.endswith(b"END:VCALENDAR\r\n"))
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        self.assertIn(b"Deadline and follow-up", data)
        self.assertIn(("DTEND;VALUE=DATE:" + offset(1).replace("-", "")).encode(), data)
        self.assertNotIn(b"Work on", data)
        self.assertEqual(self.mem("head"), report["revision"])
        self.assertEqual(engine.git(self.root, "status", "--porcelain"), "")

    def test_completed_hidden_and_out_of_range_excluded(self):
        a, b, c = self.approve(step("finished", due=offset(0)), step("before", due=offset(-1)),
                               step("later", due=offset(7)))
        self.commit(f"/complete {a}")
        self.assertFalse(cal.preview(*self.scope)["events"])
        events = cal.preview(*self.scope, days=8)["events"]
        self.assertEqual([e["id"] for e in events], [c])
        self.assertNotIn(b, str(events))

    def test_block_times_roll_over_and_match_assistant_schedule(self):
        self.approve(step("first", 20), step("last", 25, ["first"]))
        options = {"start": "23:45", "minutes": 50}
        report = cal.preview(*self.scope, **options)
        rows = report["events"]
        self.assertEqual(rows[0]["end"], offset(1).replace("-", "") + "T000500")
        self.assertEqual(rows[1]["end"], offset(1).replace("-", "") + "T003000")
        self.assertIn(rows[0]["id"], rows[1]["description"])
        schedule = self.session.turn("/schedule 50")
        self.assertEqual([r["id"] for r in rows], [i["id"] for i in schedule["items"]])
        cal.export(*self.scope, self.output, report["digest"], **options)
        data = self.output.read_bytes()
        self.assertIn(b"STATUS:TENTATIVE", data)
        self.assertNotIn(b"ATTENDEE", data)
        self.assertNotIn(b"VALARM", data)
        self.assertNotIn(b"RRULE", data)

    def test_no_overwrite_or_git_destination(self):
        self.approve(step("one", due=offset(0)))
        digest = cal.preview(*self.scope)["digest"]
        self.output.write_bytes(b"important")
        for path in (self.output, self.root / "data.ics", self.output.with_suffix(".md")):
            with self.assertRaises(engine.Refusal):
                cal.export(*self.scope, path, digest)
        self.assertEqual(self.output.read_bytes(), b"important")

    def test_scope_or_date_or_revision_change_invalidates_approval(self):
        self.approve(step("one", due=offset(0)))
        digest = cal.preview(*self.scope)["digest"]
        for options in ({"days": 3}, {"extra": ["other"]}, {"start": "10:00", "minutes": 60}):
            with self.assertRaises(engine.Refusal):
                cal.export(*self.scope, self.output, digest, **options)
        self.mem("capture", "Change.")
        with self.assertRaisesRegex(engine.Refusal, "Calendar changed"):
            cal.export(*self.scope, self.output, digest)
        self.assertFalse(self.output.exists())

    def test_refuse_change_between_validation_and_publish(self):
        self.approve(step("one", due=offset(0)))
        digest = cal.preview(*self.scope)["digest"]
        serialize = cal.serialize
        def intervene(events):
            self.mem("capture", "Another save.")
            return serialize(events)
        with patch.object(cal, "serialize", intervene):
            with self.assertRaises(engine.Refusal):
                cal.export(*self.scope, self.output, digest)
        self.assertFalse(self.output.exists())

    def test_escaping_and_multibyte_folding(self):
        title = "試験" * 20 + r",a;b\c"
        self.approve({**step("one", due=offset(1)), "title": title})
        data = cal.serialize(cal.preview(*self.scope)["events"])
        for line in data.split(b"\r\n"):
            self.assertLessEqual(len(line), 75)
            line.decode("utf-8")
        self.assertIn(cal.escape(title), data.replace(b"\r\n ", b"").decode())
        self.assertEqual(cal.escape("a\nBEGIN:VEVENT"), "a BEGIN:VEVENT")

    def test_invalid_time_and_empty_export(self):
        for kwargs in ({"start": "25:00", "minutes": 20}, {"start": "09:15"}, {"minutes": 20},
                       {"start": "9:00", "minutes": 60}, {"days": 0}, {"days": 367}):
            with self.assertRaises(engine.Refusal):
                cal.preview(*self.scope, **kwargs)
        with self.assertRaises(engine.Refusal):
            cal.export(*self.scope, self.output, cal.preview(*self.scope)["digest"])
        self.assertFalse(self.output.exists())


class ScheduleInvariantTests(unittest.TestCase):
    def test_generated_graphs_never_skip_prerequisites_or_exceed_budget(self):
        import random
        import routines

        rng = random.Random(447)
        today = offset(0)
        for trial in range(100):
            rows = {}
            for pos in range(30):
                key = f"m_{pos:06}"
                state = rng.choice(["open"] * 7 + ["blocked", "done"])
                row = {"id": key, "title": f"Task [{state}] Unit {pos}", "kind": "fact",
                       "status": "active", "confidence": rng.choice(["high"] * 9 + ["low"]),
                       "source": "user", "updated": today, "text": f"Test number {pos}.",
                       "priority": rng.choice(engine.PRIORITIES)}
                if rng.randrange(6):
                    row["minutes"] = str(rng.randint(1, 60))
                if pos:
                    row["depends_on"] = " ".join(rng.sample(list(rows), rng.randrange(min(4, pos + 1))))
                rows[key] = row
            budget = rng.randint(1, 300)
            blocks, _, stats = routines.allocate(engine, {"atlas": (list(rows.values()), 0)}, budget, today)
            done = {k for k, r in rows.items() if engine.task_state(r) == "done" and r["confidence"] == "high"}
            seen = set()
            clock = 0
            for block in blocks:
                row = rows[block["id"]]
                self.assertEqual(engine.task_state(row), "open")
                self.assertEqual(row["confidence"], "high")
                self.assertNotIn(block["id"], seen)
                self.assertTrue(set(engine.dependencies(row)) <= done | seen, trial)
                self.assertEqual(set(block["after"]), set(engine.dependencies(row)) - done)
                self.assertEqual(block["start"], clock)
                clock += int(row["minutes"])
                self.assertEqual(block["end"], clock)
                seen.add(block["id"])
            self.assertLessEqual(clock, budget)
            self.assertEqual(stats["remaining"], budget - clock)
            self.assertEqual(len(seen) + len(done) + sum(stats["deferred"].values()), len(rows))
