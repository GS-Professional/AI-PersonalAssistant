"""Read-only project recaps against real, disposable Git history."""
import json
import subprocess
import unittest

import handoff
import test_agent
import test_daily
import test_personal
import test_portability
from agent import engine


class ChangeTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    open = test_agent.SessionTests.open
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit
    run_script = test_portability.PortabilityTests.run_script

    def test_latest_project_update_ignores_unrelated_history_and_proposals(self):
        first = self.save("We chose CSV for exports.", "Our goal is offline reading.")
        last = self.save("We switched to TSV for exports.", "Task: Fixtures — Collect two samples.")
        self.mem("add", "--kind", "decision", "--source", "ai-suggested", "--about", "atlas",
                 "--text", "Consider JSON.")
        self.mem("add", "--kind", "decision", "--source", "user", "--about", "boreal",
                 "--text", "Unrelated choice.")
        self.mem("capture", "Unfiled note.")
        s = self.open(planner=test_personal.forbidden, classifier=test_personal.forbidden, include_projects=("boreal",))
        s.note("Next, staged work.")
        result = s.ask("What changed since last time?")
        self.assertEqual(result, s.turn("/changes"))
        self.assertEqual(result["since"], first["revision"])
        self.assertEqual(result["changes"], {"added": 1, "edited": 0, "replaced": 1, "removed": 0})
        self.assertEqual({i["id"] for i in result["evidence"]}, set(last["records"]))
        for excluded in ("CSV", "offline reading", "JSON", "Unfiled", "Unrelated", "staged work"):
            self.assertNotIn(excluded, json.dumps(result))
        self.assertEqual(s.revision, self.mem("head"))
        self.assertEqual(s.unsaved, 1)

    def test_endpoint_comparison_redacts_retired_records_and_source_paths(self):
        first = self.save("We chose CSV for exports.", "Next, draft internal notes.")
        self.save("We switched to TSV for exports.")
        final = self.save("We switched to JSON for exports.")["records"][0]
        self.mem("forget", first["records"][1], "--reason", "Private reason")
        self.mem("add", "--kind", "decision", "--about", "atlas", "--source", "document",
                 "--text", "Reader handles tabs.", "--source-ref", "local-document.md", "--confidence", "low")
        s = self.open()
        result = s.turn("/changes " + first["revision"])
        self.assertEqual(result["changes"], {"added": 1, "edited": 0, "replaced": 1, "removed": 1})
        self.assertIn(final, result["answer"])
        self.assertIn("New version", result["answer"])
        self.assertIn("uncertain", result["answer"])
        export = s.turn("/handoff " + first["revision"])
        self.assertIn("new version", export["answer"])
        self.assertEqual(export["changes"], result["changes"])
        for excluded in ("CSV", "TSV", "internal", "Private reason", "local-document", *first["records"]):
            self.assertNotIn(excluded, json.dumps([result, export]))
        cli = self.run_script("handoff.py", "changes", "--since", first["revision"], "--json")
        self.assertEqual(json.loads(cli.stdout), result)

    def test_empty_inception_same_revision_and_removal_only(self):
        s = self.session
        self.assertEqual(s.turn("/changes")["status"], "no_changes")
        start = s.revision
        key = self.save("Our goal is offline reading.")["records"][0]
        self.assertEqual(s.turn("/changes")["since"], start)
        self.assertEqual(s.turn("/changes " + s.revision)["status"], "no_changes")
        self.mem("forget", key, "--reason", "Closed")
        removed = self.open().turn("/changes")
        self.assertEqual(removed["status"], "found")
        self.assertEqual(removed["evidence"], [])
        self.assertIn("1 removed", removed["answer"])
        self.assertNotIn("offline", json.dumps(removed))
        self.assertNotIn(key, json.dumps(removed))

    def test_date_only_commit_does_not_mask_task_settings(self):
        key = self.save("Task: Fixtures — Collect two samples.")["records"][0]
        # Seed an older creation date before the planning change.
        path = self.root / "projects/atlas.md"
        today = engine.dt.date.today().isoformat()
        old = (engine.dt.date.today() - engine.dt.timedelta(days=1)).isoformat()
        path.write_text(path.read_text().replace(today, old))
        self.mem("git", "Earlier dates")
        self.session.reload()
        first = self.session.revision
        self.commit(f"/priority {key} high", f"/due {key} 2031-06-01")
        start = self.session.revision
        # Planning updates the edit date. Only the read date moves here.
        path.write_text(path.read_text().replace("last_read: " + old, "last_read: " + today))
        self.mem("git", "Read date only")
        s = self.open()
        self.assertEqual(s.turn("/changes " + start)["status"], "no_changes")
        delta = s.turn("What changed on Atlas?")
        self.assertEqual(delta["since"], first)
        self.assertIn("priority high", delta["answer"])
        self.assertIn("2031-06-01", delta["answer"])
        self.assertEqual(delta["changes"]["edited"], 1)

    def test_pages_are_bounded_and_contain_each_current_change_once(self):
        saved = self.save(*(f"Task: Sample {i} — Gather fixture {i}." for i in range(12)))
        s = self.open()
        result = s.turn("/changes")
        self.assertGreater(result["pages"], 1)
        seen = []
        for i in range(1, result["pages"]+1):
            page = s.turn(f"/changes --page {i}")
            self.assertLessEqual(len(page["answer"].encode()), handoff.BUDGET)
            self.assertLessEqual(len(page["evidence"]), 8)
            seen.extend(item["id"] for item in page["evidence"])
        self.assertCountEqual(seen, saved["records"])

    def test_invalid_baselines_stale_sessions_and_dirty_trees_refused(self):
        s = self.session
        for arg in ("HEAD", "0"*40, "--page 0", "--page 2", "--page one", "abc def"):
            with self.assertRaises(engine.Refusal):
                s.turn("/changes " + arg)
        self.mem("capture", "Unrelated capture.")
        with self.assertRaisesRegex(engine.Refusal, "Reload"):
            s.turn("/changes")
        s.reload()
        (self.root / "inbox.md").write_text("# Inbox\n\n")
        with self.assertRaisesRegex(engine.Refusal, "uncommitted"):
            s.turn("/changes")

    def test_shallow_history_does_not_invent_an_empty_baseline(self):
        self.save("We chose CSV for exports.")
        self.save("We switched to TSV for exports.")
        clone = self.root.parent / "shallow"
        subprocess.run(["git", "clone", "--quiet", "--depth=1", self.root.as_uri(), str(clone)], check=True)
        with self.assertRaisesRegex(engine.Refusal, "Incomplete"):
            handoff.project_changes(clone, "atlas", "work")

    def test_flag_conflict_with_unchanged_record_and_withhold_sensitive_text(self):
        self.mem("add", "--group", "projects", "--kind", "fact", "--about", "atlas", "--source", "user",
                 "--title", "Default timeout", "--text", "The reader waits 15 seconds.")
        self.mem("add", "--group", "projects", "--kind", "fact", "--about", "atlas", "--source", "user",
                 "--title", "Reader limit", "--text", "The reader waits 30 seconds.")
        report = self.open().turn("/changes")
        self.assertIn("possible conflict", report["answer"])
        self.assertNotIn("15 seconds", report["answer"])
        self.mem("add", "--group", "projects", "--kind", "fact", "--about", "atlas", "--source", "user",
                 "--title", "Example address", "--text", "Contact example@example.test.")
        with self.assertRaisesRegex(engine.Refusal, "sensitive"):
            self.open().turn("/changes")
