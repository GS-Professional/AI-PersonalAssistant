"""Exercise capture selection in isolated Git repositories, without providers."""
import unittest

import test_agent
import test_daily
import test_personal
import test_quality
from agent import Session, engine
import assistant


class ConsolidationTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    open = test_agent.SessionTests.open
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit
    seed = test_quality.QualityTests.seed
    cli = test_personal.PersonalTests.cli

    def captures(self, *notes):
        for note in notes:
            self.mem("capture", note)
        self.session = self.open(planner=test_personal.forbidden, classifier=test_personal.forbidden)
        return self.session

    def test_mixed_selection_one_local_commit_and_cold_recall(self):
        s = self.captures("We chose CSV for exports.", "I prefer short answers.",
                          "Maya prefers morning meetings.", "Task: Parser — Read the header.",
                          "Unselected thought.")
        start = s.revision
        self.assertEqual(s.turn("/inbox 2")["items"][0]["line"], 5)
        preview = s.turn("/consolidate 4 2 3 1")
        self.assertEqual([r["file"] for r in preview["changes"]],
                         ["projects/atlas.md", "contexts/work/SOUL.md", "people/maya.md", "projects/atlas.md"])
        self.assertNotIn("Unselected", str(preview))
        self.assertNotIn("digest", preview)
        self.assertEqual(s.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(self.mem("head"), start)
        self.assertEqual(s.review(), preview)
        saved = s.confirm(lambda _: True)
        self.assertEqual(saved["inbox_remaining"], 1)
        self.assertEqual(len(saved["records"]), 4)
        self.assertEqual(len(self.mem("changes", start).splitlines()), 1)
        cold = self.open()
        self.assertIn("short answers", cold.opening["core"])
        self.assertNotIn("short answers", Session(self.root, "atlas", "personal").opening["core"])
        self.assertIn("morning", cold.turn("/recall maya")["answer"])
        self.assertIn("Parser", cold.turn("/tasks")["answer"])
        handoff = str(cold.turn("/handoff"))
        self.assertIn("CSV", handoff)
        for private in ("Maya", "short answers", "Unselected"):
            self.assertNotIn(private, handoff)
        self.assertIn("OK", self.mem("lint"))

    def test_selection_conflicts_and_existing_claims_stay_in_inbox(self):
        self.save("We chose CSV for exports.")
        s = self.captures("We chose TSV for exports.", "Our goal is online reading.",
                          "Our goal is offline reading.", "Next: Run fixtures.", "Maybe use caching.")
        result = s.turn("/consolidate 5 4 3 2 1")
        self.assertEqual([r.get("reason", r["action"]) for r in result["changes"]],
                         ["check_existing", "selection_conflict", "selection_conflict", "add", "unresolved"])
        self.assertEqual(s.confirm(lambda _: True)["inbox_remaining"], 4)
        self.assertIn("TSV", s.turn("/inbox")["answer"])
        self.assertNotIn("TSV", self.open().turn("continue")["answer"])

    def test_duplicates_cite_original_and_consume_only_with_approval(self):
        key = self.save("We chose CSV for exports.")["records"][0]
        s = self.captures("We chose CSV for exports.", "I prefer small examples.", "I prefer small examples.")
        first, second, third = s.turn("/consolidate 3 2 1")["changes"]
        self.assertEqual(first["id"], key)
        self.assertEqual(second["action"], "add")
        self.assertEqual(third["same_as_line"], 2)
        self.assertEqual(len(s.confirm(lambda _: True)["records"]), 1)
        s = self.captures("We chose CSV for exports.")
        self.assertEqual(s.turn("/consolidate 1")["changes"][0]["action"], "consume_duplicate")
        self.assertEqual(s.confirm(lambda _: True)["records"], [])
        self.assertEqual(s.turn("/inbox")["status"], "empty")

    def test_no_eligible_notes_no_commit_no_private_body_in_review(self):
        s = self.captures("? comet / Unrelated question", "I prefer example@example.test.",
                          "Do not save my calendar.", "Loose thought", "Remember this unrelated item.",
                          "Task: Parser — Try this only today.")
        preview = s.turn("/consolidate 1 2 3 4 5 6")
        self.assertEqual(preview["status"], "no_changes")
        self.assertEqual(s.unsaved, 0)
        for text in ("Unrelated", "example@", "calendar"):
            self.assertNotIn(text, str(preview) + str(s.turn("/inbox")))
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        self.assertEqual(s.revision, self.mem("head"))

    def test_revision_race_and_reload_clear_selection(self):
        s = self.captures("Next: Run fixtures.")
        s.turn("/consolidate 1")
        def concurrent(_):
            self.mem("capture", "New capture.")
            return True
        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            s.confirm(concurrent)
        s.reload()
        self.assertFalse(s.unsaved)
        self.assertEqual(len(s.turn("/inbox")["items"]), 2)
        self.assertFalse((self.root / "projects/atlas.md").exists())

    def test_invalid_mixed_or_modified_selection_is_refused(self):
        s = self.captures("Next: Run fixtures.", "I prefer concise answers.")
        for command in ("/inbox 0", "/inbox 2", "/consolidate", "/consolidate 1 1", "/consolidate 0",
                        "/consolidate 3", "/consolidate 1 -1"):
            with self.assertRaises(engine.Refusal):
                s.turn(command)
        data = {"revision": s.revision, "project": "atlas", "context": "work", "inbox": [1]}
        preview = assistant.checkpoint(*s._scope, data)
        for changes in ({"inbox": [True]}, {"inbox": [2]}, {"events": []}, {"project": "comet"}):
            with self.assertRaises(engine.Refusal):
                assistant.checkpoint(*s._scope, {**data, **changes}, approval=preview["digest"])
        s.turn("/consolidate 1")
        s.turn("/note Our goal is offline reading.")
        with self.assertRaises(engine.Refusal):
            s.review()
        s.turn("/consolidate none")
        self.assertEqual(s.unsaved, 1)
        s.discard()
        self.assertEqual(self.mem("head"), s.revision)

    def test_health_is_scoped_read_only_and_reports_inactive_links(self):
        self.seed("Hidden", "Unrelated record.", project="comet")
        a = self.seed("Reader timeout", "The reader waits 15 seconds.")
        self.seed("Reader limit", "The reader waits 30 seconds.", extra=("--confidence", "low"))
        self.session = self.open()
        b, = self.commit("/learn limits Units | Timers use seconds.")
        self.commit(f"/link {a} {b}")
        self.commit(f"/correct {b} Timers use milliseconds.")
        s = self.captures("? atlas / Check duration", "? comet / Hidden question", "Private capture.")
        report = s.turn("/health")
        self.assertEqual(self.cli("health"), report)
        counts = report["counts"]
        self.assertEqual(counts["active"], 3)
        for k in ("uncertain", "conflict_pairs", "inactive_links", "project_questions", "shared_captures"):
            self.assertEqual(counts[k], 1, k)
        for text in ("comet", "Hidden", "Private", "Timers", "duration", a, b):
            self.assertNotIn(text, str(report))
        self.assertEqual(self.mem("head"), s.revision)

    def test_recall_ranks_exact_then_confident_on_tied_text_matches(self):
        exact = self.seed("Parser", "Parser reads headers.", extra=("--confidence", "low"))
        strong = self.seed("Parser output", "Parser emits tables.", extra=("--confidence", "high"))
        weak = self.seed("Parser notes", "Parser trims columns.", extra=("--confidence", "low"))
        s = self.open()
        self.assertEqual([i["ids"][0] for i in s.turn("/recall parser")["items"]], [exact, strong, weak])
        self.assertEqual(s.turn("/recall parser unknown")["status"], "not_stored")
