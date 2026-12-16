"""Review operations on synthetic data in disposable Git folders."""
from datetime import date, timedelta
import json
import subprocess
import sys
import unittest

import test_agent
from agent import engine
import assistant
import quality


class QualityTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save

    def seed(self, title, text, *, project="atlas", kind="fact", source="user", extra=()):
        result = self.mem("add", "--group", "projects", "--about", project, "--kind", kind,
                          "--source", source, "--title", title, "--text", text, *extra)
        return result.split()[-2]

    def pair(self):
        return (self.seed("Default timeout", "The reader waits 15 seconds."),
                self.seed("Reader limit", "The reader waits 30 seconds."))

    def test_review_pair_cancel_then_archive_preserves_evidence_and_history(self):
        a, b = self.pair()
        session = self.open()
        rev = session.revision
        check = session.turn("/audit")
        self.assertEqual(check["items"][0]["ids"], [a, b])
        self.assertIn("Possible conflict", session.turn("/search 30")["answer"])
        session.turn(f"/keep {a} {b}")
        preview = session.review()
        self.assertEqual(preview["changes"][0]["before"]["id"], b)
        self.assertEqual(preview["changes"][0]["keep"]["id"], a)
        self.assertNotIn(b, preview["mark_read"])
        self.assertEqual(session.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(self.mem("head"), rev)
        session.review()
        saved = session.confirm(lambda _: True)
        self.assertEqual(saved["records"], [b])
        self.assertEqual(len(self.mem("changes", rev).splitlines()), 1)
        fresh = self.open()
        self.assertEqual(fresh.turn("/audit")["total"], 0)
        self.assertIn(a, fresh.turn("/search waits")["answer"])
        self.assertNotIn(b, fresh.turn("/search waits")["answer"])
        self.assertIn(b, fresh.turn("/history waits")["answer"])
        self.assertIn(f"Kept {a}", self.mem("show", b))
        self.assertIn("OK", self.mem("lint"))

    def test_claim_checks_compare_different_titles_and_preserve_negation(self):
        examples = [
            ("fact", "The reader accepts UTF-8.", "The reader does not accept UTF-8.", "conflict"),
            ("fact", "The reader accepts UTF-8.", "The reader rejects UTF-8.", "conflict"),
            ("fact", "Local caching is enabled.", "Local caching is disabled.", "conflict"),
            ("fact", "Reader timeout is 1.5 seconds.", "Reader timeout is 3.2 seconds.", "conflict"),
            ("decision", "We chose CSV for exports.", "We selected TSV for exports because it is smaller.", "conflict"),
            ("fact", "Fact: Encoding — The reader uses UTF-8.", "The reader uses UTF-8!", "duplicate"),
            ("fact", "The reader uses C++.", "The reader uses C#.", None),
            ("decision", "We chose CSV for imports.", "We chose TSV for exports.", None),
            ("fact", "First sample has 12 rows.", "Second sample has 14 rows.", None),
        ]
        for kind, left, right, expected in examples:
            rows = [{"title": t, "text": v, "kind": kind} for t, v in (("Encoding", left), ("Contract", right))]
            with self.subTest(left=left, right=right):
                hits = list(quality.issues(engine, rows))
                self.assertEqual([match[0] for _, _, match in hits], [expected] if expected else [])
                self.assertEqual(bool(hits), bool(quality.compare(engine, *rows)))

    def test_duplicate_and_conflict_are_held_at_capture_boundary(self):
        a = self.seed("Default timeout", "The reader waits 15 seconds.")
        self.session = self.open()
        self.session.note("Fact: Reader limit — The reader waits 20 seconds.")
        self.session.note("Fact: Waiting time — The reader waits 15 seconds!")
        review = self.session.review()
        self.assertEqual([c["action"] for c in review["changes"]], ["ask", "ask"])
        self.assertTrue(all(a in c["conflicts"] for c in review["changes"]))
        self.assertIn("duplicate", str(review["changes"][1]["findings"]))
        self.session.confirm(lambda _: True)
        self.assertEqual(self.open().turn("/audit")["questions"], 2)
        self.assertEqual(self.open().turn("/search 20")["status"], "not_stored")

    def test_same_batch_collision_never_elects_a_winner(self):
        self.session.note("Fact: Cache setting — Local caching is enabled.")
        self.session.note("Fact: Cache behavior — Local caching is disabled.")
        review = self.session.review()
        self.assertEqual([c["findings"][0]["event"] for c in review["changes"]], [2, 1])
        self.assertEqual(self.session.confirm(lambda _: True)["records"], [])
        self.assertEqual(self.open().turn("/resume")["status"], "not_stored")

    def test_review_keeps_model_and_other_projects_out(self):
        a, b = self.pair()
        foreign = self.seed("Fixture", "The reader waits 90 seconds.", project="boreal")
        other = self.seed("Notes", "Another project note about input.")
        proposal = self.seed("Hypothesis", "The reader waits 65 seconds.", source="ai-suggested")

        def never(_):
            self.fail("Quality operations must remain local")

        s = self.open(planner=never, classifier=never, include_projects=["boreal"])
        for item in (s.ask("Audit memory"), s.turn(f"/related {a}")):
            self.assertNotIn(foreign, str(item))
            self.assertNotIn(proposal, str(item))
        with self.assertRaises(engine.Refusal):
            s.turn(f"/related {foreign}")
        for invalid in (foreign, other, proposal):
            s.turn(f"/keep {a} {invalid}")
            with self.assertRaises(engine.Refusal):
                s.review()
            s.turn("/undo-check")
        s.turn(f"/keep {a} {b}")
        preview = s.review()
        self.assertEqual(preview["mark_read"], [])
        s.turn("/undo-check")
        with self.assertRaises(engine.Refusal):
            s.confirm(lambda _: True)
        self.assertEqual(s.revision, self.mem("head"))

    def test_stale_review_recovery_and_age_limits(self):
        fact = self.seed("Encoding", "The reader uses UTF-8.")
        path = self.root / "projects/atlas.md"
        earlier = (date.today() - timedelta(days=181)).isoformat()
        path.write_text(path.read_text().replace(date.today().isoformat(), earlier))
        self.mem("git", "Backdate test fixture")
        s = self.open()
        self.assertEqual(s.turn("/audit")["items"][0]["kind"], "aging")
        self.assertIn("Check freshness", s.turn("/search reader")["answer"])
        s.turn(f"/stale {fact}")
        self.assertFalse(s.review()["mark_read"])
        s.confirm(lambda _: True)
        self.assertEqual(self.open().turn("/search reader")["status"], "not_stored")
        self.assertEqual(s.turn("/audit")["items"][0]["kind"], "stale")
        s.turn(f"/verify {fact}")
        s.note("Fact: Reader settings — The reader does not use UTF-8.")
        with self.assertRaisesRegex(engine.Refusal, "competing"):
            s.review()
        s.turn("/undo")
        self.assertEqual(s.review()["changes"][0]["after"]["confidence"], "high")
        s.confirm(lambda _: True)
        self.assertIn(fact, self.open().turn("/search reader")["answer"])
        self.assertEqual(self.open().turn("/audit")["total"], 0)
        s.turn(f"/stale {fact}")
        with self.assertRaises(engine.Refusal):
            s.review()

    def test_related_distinguishes_sources_dependencies_and_term_overlap(self):
        a, b = self.save("Task: Parser — Read samples.", "Task: Release — Ship files.")["records"]
        self.session.turn(f"/depends {b} {a}")
        self.session.review()
        self.session.confirm(lambda _: True)
        self.assertEqual(self.open().turn(f"/related {a}")["items"][0]["kind"], "required_by")
        self.assertEqual(self.open().turn(f"/related {b}")["items"][0]["kind"], "requires")
        doc = {"source": "document", "extra": ("--source-ref", "Guide 7")}
        first = self.seed("Offline format", "Reader imports CSV files.", **doc)
        second = self.seed("Cache", "Caches previews in RAM.", **doc)
        third = self.seed("Conversion", "Reader converts CSV input.")
        links = self.open().turn(f"/related {first}")
        self.assertEqual([(i["kind"], i["ids"]) for i in links["items"]], [("source", [second]), ("overlap", [third])])

    def test_rejected_review_replay_and_different_survivor(self):
        a, b = self.pair()
        scope = (self.root, "atlas", "work")
        data = {"project": "atlas", "context": "work", "summary": "Reviewed timeouts.",
                "revision": self.mem("head"), "events": [], "maintenance": [{"op": "keep", "id": b, "keep": a}]}
        approved = assistant.checkpoint(*scope, data)["digest"]
        flipped = dict(data, maintenance=[{"op": "keep", "id": a, "keep": b}])
        with self.assertRaises(engine.Refusal):
            assistant.checkpoint(*scope, flipped, approval=approved)
        self.mem("capture", "Another agent worked here.")
        with self.assertRaises(engine.Refusal):
            assistant.checkpoint(*scope, data, approval=approved)
        self.assertEqual(self.open().turn("/audit")["total"], 1)

    def test_one_survivor_can_consolidate_multiple_drafts(self):
        a, b = self.pair()
        c = self.seed("Wait duration", "The reader waits 45 seconds.")
        s = self.open()
        s.turn(f"/keep {a} {b}")
        s.turn(f"/keep {a} {c}")
        self.assertEqual(len(s.review()["changes"]), 2)
        s.confirm(lambda _: True)
        self.assertEqual(self.open().turn("/audit")["total"], 0)
        self.assertEqual([r["id"] for r in s.turn("/search waits")["evidence"]], [a])

    def test_cli_pagination_and_near_duplicate_consolidation(self):
        a = self.seed("Character set", "The reader uses UTF-8.")
        b = self.seed("Encoding", "The reader uses UTF-8!")
        for i in range(9):
            self.seed(f"Question {i}", f"Item {i}.", extra=("--confidence", "low"))

        def cli(*args):
            return json.loads(subprocess.check_output([sys.executable, test_agent.SOURCE / "assistant.py",
                              "--root", self.root, "--project", "atlas", *args], text=True))

        pages = [cli("audit"), cli("audit", "--page", "2")]
        self.assertEqual(sum(len(p["items"]) for p in pages), 10)
        self.assertTrue(all(engine.size(p["answer"]) <= 2000 for p in pages))
        self.assertEqual(cli("related", a)["items"][0]["kind"], "duplicate")
        s = self.open()
        s.turn(f"/keep {a} {b}")
        s.review()
        s.confirm(lambda _: True)
        self.assertEqual(self.open().turn("/audit")["total"], 9)
