"""Scoped personal memory, connections and consolidation on fictional Git checkouts."""
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_agent
import test_daily
from agent import Session, engine
import assistant
import handoff
import mcp_server


def forbidden(_):
    raise AssertionError("Local memory reached a model")


class PersonalTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit
    open = test_agent.SessionTests.open

    def cli(self, *args):
        return json.loads(subprocess.check_output(
            [sys.executable, test_agent.SOURCE / "assistant.py", "--root", self.root,
             "--context", "work", "--project", "atlas", *args], text=True))

    def seed(self):
        decision = self.save("We chose CSV for exports because the reader supports it.")["records"][0]
        person, knowledge, workflow, preference = self.commit(
            "/person maya Meetings | Maya prefers morning meetings.",
            "/learn delimiters Format | Commas separate fields.",
            "/workflow testing Checklist | Run the offline smoke test.",
            "Remember that I prefer examples before formulas.")
        return decision, person, knowledge, workflow, preference

    def test_single_approval_private_targets_cold_recall_and_no_provider(self):
        self.session = s = self.open(planner=forbidden, classifier=forbidden)
        start = s.revision
        for line in ("Remember that I study mathematics.", "Remember that I prefer examples before formulas.",
                     "Please remember that Maya prefers early meetings.", "/learn algebra Rank | Rank counts pivots.",
                     "/workflow notes Format | Use an index of definitions."):
            self.assertEqual(s.turn(line)["status"], "staged")
        self.assertFalse(self.open().turn("/recall maya")["items"])
        preview = s.review()
        self.assertEqual([change["file"] for change in preview["changes"]],
                         ["contexts/work/SOUL.md"] * 2 + ["people/maya.md", "knowledge/algebra.md", "workflows/notes.md"])
        self.assertEqual(s.confirm(lambda _: False)["status"], "cancelled")
        self.assertEqual(start, self.mem("head"))
        s.review()
        saved = s.confirm(lambda _: True)
        self.assertEqual(len(saved["records"]), 5)
        self.assertEqual(len(self.mem("changes", start).splitlines()), 1)
        self.assertFalse((self.root / "projects/atlas.md").exists())
        for path in (self.root / "sessions").glob("*.md"):
            self.assertNotIn("mathematics", path.read_text())
            self.assertNotIn("Maya", path.read_text())
        clone = self.root.parent / "cold"
        subprocess.run(["git", "clone", "-q", str(self.root), str(clone)], check=True)
        fresh = Session(clone, "atlas", "work", planner=forbidden, classifier=forbidden)
        self.assertIn("mathematics", fresh.opening["core"])
        self.assertIn("examples", fresh.turn("/preferences")["answer"])
        self.assertIn("early meetings", fresh.ask("What do you remember about Maya?")["answer"])
        self.assertIn("pivots", fresh.turn("/recall algebra")["answer"])
        self.assertIn("definitions", fresh.turn("Recall notes")["answer"])
        self.assertEqual(fresh.ask("Show evidence")["status"], "clarify")
        self.assertEqual(saved["revision"], fresh.revision)

    def test_direct_matches_before_one_hop_no_project_export(self):
        project, person, knowledge, workflow, preference = self.seed()
        links = self.commit(f"/link {project} {person}", f"/link {project} {knowledge}",
                            f"/link {knowledge} {workflow}", f"/link {project} {preference}")
        fresh = self.open(planner=forbidden)
        hits = fresh.turn("/recall maya")
        self.assertEqual([i["kind"] for i in hits["items"]], ["match", "linked"])
        self.assertEqual({e["id"] for e in hits["evidence"]}, {person, project, links[0]})
        self.assertNotIn("Commas", str(hits))
        self.assertEqual(self.cli("ask", "What do you know about Maya?"), hits)
        self.assertIn("examples", fresh.turn("/recall exports")["answer"])
        self.assertIn("offline smoke", fresh.turn("/connections " + knowledge)["answer"])
        server = mcp_server.Server(self.root, "atlas", "work")
        for obj in (fresh.turn("/handoff"), fresh.turn("/resume"), fresh.turn("/related " + project),
                    server.invoke("memory_handoff", {}),
                    server.invoke("memory_search", {"revision": fresh.revision, "query": "exports"})):
            for denied in ("Maya", "formulas", "Commas", person, knowledge, preference, *links):
                self.assertNotIn(denied, str(obj))
        self.assertEqual(fresh.revision, self.mem("head"))
        self.assertIn("OK", self.mem("lint"))

    def test_unconfirmed_overlap_is_not_a_recalled_fact(self):
        a, b = self.commit("/learn tables Reader | Offline readers parse quoted fields.",
                           "/workflow tests Check | Test quoted fields in the offline reader.")
        result = self.session.turn("/connections " + a)
        self.assertEqual([r["kind"] for r in result["items"]], ["origin", "suggested"])
        self.assertNotIn(b, str(self.session.turn("/recall tables")))
        self.session.turn(f"/link {b} {a}")
        self.session.review()
        self.session.confirm(lambda _: False)
        self.assertNotIn(b, str(self.session.turn("/recall tables")))
        self.session.discard()
        key, = self.commit(f"/link {a} {b}")
        self.assertIn(b, str(self.open().turn("/recall tables")))
        self.session.turn(f"/link {b} {a}")
        self.assertEqual(self.session.review()["status"], "no_changes")
        self.session.discard()
        self.commit(f"/unlink {key}")
        self.assertFalse(self.open().turn("/links")["items"])
        self.assertIn("archive/contexts/work/links", self.mem("--context", "work", "show", key))
        self.assertIn("OK", self.mem("lint"))

    def test_profile_question_reads_only_the_selected_profile(self):
        project, _, _, _, preference = self.seed()
        self.commit(f"/link {project} {preference}")
        session = self.open(planner=forbidden)
        for question in ("What do you remember about me?", "Who am I?", "/recall my profile"):
            with patch.object(engine, "read", wraps=engine.read) as reads:
                result = session.turn(question)
            self.assertEqual({call.args[1] for call in reads.call_args_list}, {".mem-v1", "contexts/work/SOUL.md"})
            self.assertIn("formulas", result["answer"])
            self.assertNotIn(project, str(result))
        other = Session(self.root, "atlas", "personal", planner=forbidden)
        self.assertEqual(other.ask("Who am I?")["status"], "not_stored")

    def test_profile_and_links_are_scoped_while_subjects_are_shared(self):
        project, person, knowledge, _, pref = self.seed()
        edge, = self.commit(f"/link {project} {person}")
        for name, context in (("atlas", "personal"), ("boreal", "work"), ("atlas", "default")):
            other = Session(self.root, name, context, include_projects=["atlas"])
            self.assertFalse(other.turn("/links")["items"])
            self.assertNotIn(edge, str(other.turn("/connections " + person)))
            self.assertIn("morning meetings", other.turn("/recall maya")["answer"])
            self.assertNotIn(project, str(other.turn("/recall maya")))
            if context != "work":
                self.assertNotIn("formulas", str(other.turn("/recall examples")))
            for command in (f"/unlink {edge}", f"/link {knowledge} {pref if context != 'work' else project}"):
                other.turn(command)
                with self.assertRaises(engine.Refusal):
                    other.review()
                other.discard()
        self.assertNotIn("links/", (self.root / "INDEX.md").read_text())
        self.assertIn("OK", self.mem("lint"))

    def test_corrections_keep_history_and_deactivate_links(self):
        project, person, *_ = self.seed()
        edge, = self.commit(f"/link {project} {person}")
        current, = self.commit(f"/correct {person} Maya prefers afternoon meetings.")
        fresh = self.open()
        now = fresh.turn("/recall maya")
        self.assertIn("afternoon", now["answer"])
        self.assertNotIn("morning", str(now))
        self.assertNotIn(project, str(now))
        past = fresh.turn("/timeline " + current)
        self.assertEqual([i["kind"] for i in past["items"]], ["current", "superseded"])
        self.assertIn("morning", past["answer"])
        self.assertLessEqual(engine.size(past["answer"]), 1000)
        self.assertFalse(fresh.turn("/timeline " + person)["items"])
        self.assertIn("Inactive endpoint", fresh.turn("/links")["answer"])
        self.assertNotIn("morning", str(fresh.turn("/links")))
        self.commit(f"/unlink {edge}", f"/link {project} {current}")
        self.assertIn("afternoon", self.open().turn("/recall exports")["answer"])
        self.commit(f"/forget {current} Coordination ended.")
        self.assertFalse(self.open().turn("/recall maya")["items"])
        self.assertNotIn("afternoon", str(self.open().turn("/links")))
        self.assertIn("Coordination ended", self.mem("show", current))
        self.assertIn("OK", self.mem("lint"))

    def test_project_decision_chain_only_on_request(self):
        old, person, *_ = self.seed()
        self.commit(f"/link {old} {person}")
        new = self.save("We switched to TSV for exports because tabs preserve commas.")["records"][0]
        results = self.open().turn("/recall exports")
        self.assertNotIn("CSV", str(results))
        self.assertNotIn("Maya", str(results))
        self.assertIn("TSV", results["answer"])
        history = self.cli("timeline", new)
        self.assertIn("CSV", history["answer"])
        self.assertIn("because", history["answer"])
        self.assertIn(old, history["answer"])
        self.assertIn("Inactive endpoint", self.cli("links")["answer"])
        for action in (f"/correct {new} Replace decision.", f"/forget {new} Discard choice.",
                       f"/link {old} {person}"):
            self.session.turn(action)
            with self.assertRaises(engine.Refusal):
                self.session.review()
            self.session.discard()

    def test_consolidation_rejects_ambiguous_or_duplicate_statements(self):
        key, = self.commit("Remember that I prefer diagrams for explanations.")
        self.session.turn("Remember that I prefer diagrams for explanations.")
        self.assertEqual(self.session.review()["status"], "no_changes")
        self.session.discard()
        self.session.turn("Remember that I prefer examples for explanations.")
        with self.assertRaisesRegex(engine.Refusal, key):
            self.session.review()
        self.session.turn("/undo-memory")
        self.assertFalse(self.session.unsaved)
        self.commit(f"/correct {key} I prefer examples for explanations.")
        self.assertNotIn("diagrams", self.open().opening["core"])
        number, = self.commit("/learn limits Timeout | Reader waits 15 seconds.")
        self.session.turn("/learn limits Delay | Reader waits 30 seconds.")
        with self.assertRaisesRegex(engine.Refusal, number):
            self.session.review()
        self.assertIn("OK", self.mem("lint"))

    def test_local_notes_do_not_enter_classification_or_return_packets(self):
        captured = []

        def classify(packet):
            captured.extend(packet["excerpts"].values())
            return [{"type": "next", "ref": next(iter(packet["excerpts"]))}]

        s = self.open(classifier=classify)
        s.turn("Remember that I prefer illustrated proofs.")
        s.turn("/note Next, collect fixtures.")
        self.assertEqual(len(s.review()["changes"]), 2)
        self.assertEqual(captured, ["Next, collect fixtures."])
        s.confirm(lambda _: True)
        self.assertNotIn("illustrated", (self.root / "projects/atlas.md").read_text())
        for claim in ("I prefer illustrated proofs.", "Remember that Maya prefers early meetings."):
            payload = {"project": "atlas", "context": "work", "turns": [{"role": "user", "text": claim}]}
            result = assistant.draft(self.root, "atlas", "work", payload, classify=forbidden)
            self.assertEqual(result["status"], "no_changes")
            self.assertNotIn(claim, str(result))
            packet = {"format": handoff.FORMAT, "project": "atlas", "context": "work",
                      "revision": s.revision, "notes": [claim]}
            with self.assertRaises(engine.Refusal):
                handoff.validate_packet("atlas", "work", packet)

    def test_subject_filter_and_negative_questions_do_not_borrow_another_person(self):
        maya, river = self.commit("Remember that Maya prefers morning meetings.",
                                  "Remember that River prefers evening meetings.")
        s = self.open(planner=forbidden)
        for query in ("When does Maya prefer meetings?", "/recall people/maya",
                      "What do you know about Maya's meetings?"):
            result = s.turn(query)
            self.assertIn(maya, result["answer"])
            self.assertNotIn(river, str(result))
        for query in ("When does Noor prefer meetings?", "/recall Maya evening", "/recall people/maya unknown"):
            self.assertEqual(s.turn(query)["status"], "not_stored")

    def test_malformed_sensitive_and_temporary_claims_do_not_stage(self):
        for line in ("/person ../other Role | Sample", "/learn empty No delimiter", "/prefer Style | For now, brief",
                     "/person alex Contact | alex@example.org", "/identity Key | password=demo",
                     "Remember that I prefer maybe studying.", "/link m_ab1234 ../m_ab1235"):
            with self.subTest(line=line), self.assertRaises(engine.Refusal):
                self.session.turn(line)
        self.assertEqual(self.session.unsaved, 0)
        self.session.turn("/identity Role | I study mathematics.")
        self.session.turn("Don't remember that.")
        self.assertFalse(self.session.unsaved)

    def test_faulty_or_racing_edits_never_commit(self):
        project, person, *_ = self.seed()
        s = self.session
        start = s.revision
        s.turn(f"/link {project} {person}")
        s.review()
        with self.assertRaisesRegex(engine.Refusal, "changed during approval"):
            s.confirm(lambda _: (s.discard(), True)[1])
        self.assertEqual(start, self.mem("head"))
        s.turn(f"/link {project} {person}")
        s.review()
        self.mem("capture", "Another writer.")
        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            s.confirm(lambda _: self.fail("Stale approval"))
        self.assertFalse(s.reload()["staged"])
        s.turn(f"/link {project} {person}")
        s.turn(f"/forget {person} No longer needed.")
        with self.assertRaises(engine.Refusal):
            s.review()
        self.assertIn("Maya", self.open().turn("/recall maya")["answer"])

    def test_paged_lookup_confidence_age_and_proposals(self):
        keys = self.commit(*(f"/learn item-{i} Record | Practice sample {i}." for i in range(10)))
        self.mem("update", keys[0], "--confidence", "low")
        self.mem("add", "--kind", "fact", "--about", "misc", "--text", "Practice excluded.", "--source", "ai-suggested")
        s = self.open()
        with patch.object(engine, "age", return_value=200):
            pages = [s.turn("/recall Practice"), s.turn("/recall Practice --page 2")]
        self.assertEqual({e["id"] for p in pages for e in p["evidence"]}, set(keys))
        self.assertTrue(all(engine.size(p["answer"]) <= 2000 for p in pages))
        self.assertIn("uncertain", str(pages))
        self.assertIn("check freshness", str(pages))
        self.assertNotIn("excluded", str(pages))
        self.assertFalse(s.turn("/recall unrecorded")["items"])
        with self.assertRaises(engine.Refusal):
            s.turn("/recall Practice --page 0")

    def test_digest_and_default_context_connection_integrity(self):
        self.session = Session(self.root, "atlas", "default")
        a, b = self.commit("/prefer Examples | Use examples first.", "/workflow testing Checks | Run local checks.")
        payload = {"project": "atlas", "context": "default", "summary": "Reviewed personal memory.",
                   "revision": self.mem("head"), "events": [], "personal": [{"op": "link", "id": a, "other": b}]}
        scope = self.root, "atlas", "default"
        digest = assistant.checkpoint(*scope, payload)["digest"]
        for edit in ({"op": "link", "id": a, "other": a}, {"op": "forget", "id": b, "text": "Unused."},
                     {"op": "link", "id": a, "other": b, "approved": True}):
            with self.assertRaises(engine.Refusal):
                assistant.checkpoint(*scope, {**payload, "personal": [edit]}, approval=digest)
        self.assertEqual(self.mem("head"), payload["revision"])
        self.commit(f"/link {a} {b}")
        path = self.root / "links/atlas.md"
        self.assertIn(" ↔ ", path.read_text())
        path.write_text(path.read_text().replace(a, "m_000000"))
        with self.assertRaises(engine.Refusal):
            engine.Memory(self.root, "default").check()
