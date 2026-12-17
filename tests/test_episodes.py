"""Cold, project-scoped session recall without transcripts or model calls."""
import json
import subprocess
import unittest
from unittest.mock import patch

import assistant
import handoff
import test_agent
import test_daily
import test_personal
from agent import Session, engine


class EpisodeTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit
    cli = test_personal.PersonalTests.cli

    def test_cold_recall_by_date_and_id_keeps_past_and_present_separate(self):
        first = self.save("We chose CSV for exports because the reader needs it.")
        last = self.save("We switched to TSV for exports because fields contain commas.")
        clone = self.root.parent / "cold"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", self.root, clone], check=True)
        s = Session(clone, "atlas", "work", planner=test_personal.forbidden, classifier=test_personal.forbidden)
        listing = s.turn("/sessions")
        self.assertEqual([e["id"] for e in listing["evidence"]], [last["session"], first["session"]])
        initial = s.turn("/session " + first["session"])
        self.assertIn("CSV", initial["answer"])
        self.assertIn("now superseded", initial["answer"])
        self.assertNotIn("TSV", initial["answer"])
        self.assertIn(first["records"][0], initial["answer"])
        self.assertEqual(s.ask("What did we do last session?"), s.turn("/session"))
        self.assertIn("TSV", s.turn("/session")["answer"])
        today = engine.dt.date.today()
        dated = s.ask(f"What did we decide on {today.isoformat()}?")
        self.assertIn("CSV", dated["answer"])
        self.assertIn("TSV", dated["answer"])
        self.assertEqual(dated, s.turn("/session today"))
        self.assertEqual(s.ask("What did we do yesterday?")["status"], "not_stored")
        self.assertEqual(engine.head(clone), last["revision"])

    def test_recalls_version_as_saved_after_in_place_edits(self):
        saved = self.save("Fact: Input — The input comes from libraries.")
        key = saved["records"][0]
        self.mem("update", key, "--text", "The input now comes from archives.")
        earlier = self.open().turn("/session")
        self.assertIn("libraries", earlier["answer"])
        self.assertIn("later edited", earlier["answer"])
        self.assertNotIn("archives", earlier["answer"])

    def test_unrelated_context_profiles_and_archived_records_are_absent(self):
        self.commit("Remember that I prefer compact answers.")
        saved = self.save("We chose TSV for tables.", "Next, test the reader.")
        hidden = saved["records"][0]
        self.mem("forget", hidden, "--reason", "Retired approach")
        self.session = Session(self.root, "boreal", "work")
        other = self.save("Our goal is private collection.")
        s = self.open(include_projects=("boreal",))
        self.assertEqual(s.turn("/session " + other["session"])["status"], "not_stored")
        visible = s.turn("/session today")
        self.assertIn("test the reader", visible["answer"])
        for value in (hidden, other["session"], "TSV", "Retired approach", "private collection",
                      "compact answers", "boreal"):
            self.assertNotIn(value, json.dumps(visible))
        self.assertNotIn(saved["session"], json.dumps(handoff.snapshot(*s._scope)))

    def test_task_state_and_settings_are_reconstructed(self):
        created = self.save("Task: Parser — Read a table.")
        key = created["records"][0]
        self.commit(f"/priority {key} high", f"/due {key} 2030-02-11")
        settings = self.session.turn("/session")
        self.assertIn("priority high", settings["answer"])
        self.assertIn("2030-02-11", settings["answer"])
        self.save("Parser is done.")
        self.assertIn("[done]", self.session.turn("/session")["answer"])
        original = self.session.turn("/session " + created["session"])
        self.assertIn("[open]", original["answer"])
        self.assertNotIn("2030-02-11", original["answer"])

    def test_shallow_clone_never_attributes_current_claim_to_unknown_history(self):
        self.save("We chose CSV for exports.")
        self.save("We switched to TSV for exports.")
        clone = self.root.parent / "cold"
        subprocess.run(["git", "clone", "-q", "--depth=1", self.root.as_uri(), clone], check=True)
        view = Session(clone, "atlas", "work").turn("/session")
        self.assertIn("unavailable", view["answer"])
        self.assertNotIn("CSV", str(view))
        self.assertNotIn("TSV", str(view))

    def test_paged_activity_has_complete_citations_and_stays_local(self):
        saved = self.save(*(f"Task: Page {i} — Try example number {i}." for i in range(19)))
        s = self.open(planner=test_personal.forbidden, classifier=test_personal.forbidden)
        s.note("Next, staged change.")
        first = s.turn("/session today")
        self.assertGreater(first["pages"], 1)
        records = []
        for page in range(1, first["pages"] + 1):
            chunk = s.turn(f"/session today --page {page}")
            self.assertEqual(chunk, self.cli("session", "today", "--page", str(page)))
            self.assertLessEqual(engine.size(chunk["answer"]), 1000)
            self.assertNotIn("staged change", str(chunk))
            self.assertIn(saved["session"], chunk["answer"])
            records.extend(e["id"] for e in chunk["evidence"] if e["kind"] == "record")
        self.assertCountEqual(records, saved["records"])
        self.assertEqual(s.unsaved, 1)
        s.turn("/local")
        self.assertEqual(s.review()["mark_read"], [])

    def test_ordinary_recall_does_not_open_a_session_log(self):
        self.save("Next, check the fixture.")
        original = engine.read
        def scoped(root, name, *args):
            self.assertFalse(name.startswith(("archive/", "sessions/")), name)
            return original(root, name, *args)
        with patch.object(engine, "read", scoped):
            self.assertIn("fixture", self.open().ask("Continue")["answer"])

    def test_invalid_queries_dirty_work_and_stale_sessions(self):
        for command in ("/session 2026-02-30", "/sessions ../atlas", "/session HEAD", "/session --page 0",
                        "/sessions --page -1", "/session --page", "/session last --page 2"):
            with self.assertRaises(engine.Refusal):
                self.session.turn(command)
        self.assertEqual(self.session.turn("/session")["status"], "not_stored")
        self.mem("capture", "Another change.")
        with self.assertRaisesRegex(engine.Refusal, "Reload"):
            self.session.turn("/sessions")
        self.session.reload()
        (self.root / "inbox.md").write_text("# Inbox\n\n")
        with self.assertRaisesRegex(engine.Refusal, "uncommitted"):
            self.session.turn("/session")
