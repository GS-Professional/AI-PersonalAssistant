"""Conversation drafts, host classification, evidence and human approval."""
import io
import json
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

import test_assistant

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant


def notes(*lines):
    return {"project": "atlas", "context": "work",
            "turns": [{"role": "user", "text": line} for line in lines]}


class Terminal(io.StringIO):
    def isatty(self):
        return True


class ConversationTests(unittest.TestCase):
    setUp = test_assistant.AssistantTests.setUp
    cli = test_assistant.AssistantTests.cli
    mem = test_assistant.AssistantTests.mem
    git = test_assistant.AssistantTests.git

    def commit_draft(self, payload):
        draft = self.cli("draft", payload=payload)
        return self.cli("save", "--approval", draft["review"]["digest"], payload=draft["proposal"])

    def test_selected_lines_become_cited_evidence_in_fresh_session(self):
        data = notes("Our goal is offline support.\nWe chose CSV for exports because it is portable.",
                     "Parser tests are blocked on a missing fixture.", "Next, collect the fixture.")
        rev = self.mem("head")
        draft = self.cli("draft", payload=data)
        self.assertEqual(rev, self.mem("head"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        events = draft["proposal"]["events"]
        self.assertEqual([e["type"] for e in events], ["goal", "decision", "task", "next"])
        self.assertEqual(events[2]["state"], "blocked")
        self.assertEqual(events[1]["text"], data["turns"][0]["text"].splitlines()[1])
        self.assertTrue(events[1]["source_ref"].startswith("t1.l2."))
        self.assertEqual(self.cli("review", payload=draft["proposal"]), draft["review"])
        self.commit_draft(data)
        reply = self.cli("ask", "Why did we choose CSV?")
        self.assertEqual(reply["evidence"][0]["source_ref"], events[1]["source_ref"])
        self.assertIn("portable", reply["answer"])
        self.assertIn("missing fixture", self.cli("tasks")["answer"])
        self.assertEqual(self.cli("draft", payload=data)["status"], "no_changes")
        self.mem("lint")

    def test_irrelevant_or_filtered_turns_never_echo(self):
        data = notes("For now, use a TEMPORARY_SETTING.", "password=EXCLUDED_SECRET",
                     "What about OMIT_QUESTION?", "Yes.", "> We chose a QUOTED choice for storage.")
        data["turns"].extend({"role": role, "text": "We chose OMIT_REPLY for exports."}
                             for role in ("assistant", "tool", "system"))
        before = self.mem("head")
        for op in ("draft", "packet"):
            result = self.cli(op, payload=data)
            for canary in ("EXCLUDED_SECRET", "OMIT_REPLY", "OMIT_QUESTION", "QUOTED", "TEMPORARY_SETTING"):
                self.assertNotIn(canary, json.dumps(result))
        self.assertEqual(result["request"]["excerpts"], {})
        self.assertEqual(self.mem("head"), before)
        self.assertNotIn("OMIT_REPLY", self.git("grep", "-e", ".", "--", "*.md"))

    def test_user_withdrawal_stops_entire_batch(self):
        data = notes("Our goal is the confidential example.", "Don't remember that.")
        for command in ("packet", "draft"):
            error = self.cli(command, payload=data, code=2)
            self.assertNotIn("confidential", str(error))
        self.assertEqual(self.cli("resume")["status"], "not_stored")

    def test_unresolved_statements_do_not_become_facts(self):
        data = notes("Goal: Publish a reader.", "Goal: Deliver a server.",
                     "Decision: Storage — Maybe use SQLite.", "Open question: Which region?")
        draft = self.cli("draft", payload=data)
        self.assertEqual([change["action"] for change in draft["review"]["changes"]], ["ask"] * 4)
        self.commit_draft(data)
        self.assertEqual(len(self.cli("questions")["questions"]), 4)
        self.assertEqual(self.cli("resume")["status"], "not_stored")

    def test_explicit_switch_preserves_prior_decision_and_other_changes_wait(self):
        old = self.commit_draft(notes("We chose CSV for exports."))["records"][0]
        unclear = self.cli("draft", payload=notes("We chose XML for exports."))
        self.assertEqual(unclear["review"]["changes"][0]["conflicts"], [old])
        correction = notes("We switched to TSV for exports because tabs work.")
        event = self.cli("draft", payload=correction)["proposal"]["events"][0]
        self.assertEqual(event["replaces"], old)
        self.commit_draft(correction)
        self.assertIn("TSV", self.cli("resume")["answer"])
        self.assertNotIn("CSV", self.cli("resume")["answer"])
        self.assertIn(old, self.cli("ask", "CSV", "--mode", "history")["answer"])

    def test_task_progression_is_traced_to_the_previous_task(self):
        self.commit_draft(notes("Task: Parser tests — Collect fixtures."))
        self.commit_draft(notes("Parser tests are blocked on sample input."))
        self.assertIn("blocked", self.cli("tasks")["answer"])
        self.commit_draft(notes("Parser tests are done."))
        self.assertEqual(self.cli("tasks")["status"], "not_stored")
        self.assertIn("done", self.cli("resume")["answer"])

    def test_model_labels_only_select_real_user_text(self):
        data = notes("The reader accepts UTF-8 encoded files.")
        packet = self.cli("packet", payload=data)
        ref = next(iter(packet["request"]["excerpts"]))
        label = {"ref": ref, "type": "fact", "title": "reader"}
        data["labels"] = [label]
        data["revision"] = packet["revision"]
        event = self.cli("draft", payload=data)["proposal"]["events"][0]
        self.assertEqual(event["text"], data["turns"][0]["text"])
        for changes in ({"text": "Invented"}, {"title": "database"}, {"source": "document"},
                        {"replaces": "m_000000"}, {"ref": "t2"}, {"type": "task", "state": "done"}):
            self.cli("draft", payload=dict(data, labels=[dict(label, **changes)]), code=2)
        self.cli("draft", payload=dict(data, labels=[label, label]), code=2)
        self.cli("draft", payload=dict(data, project="boreal"), project="boreal", code=2)
        changed = dict(notes("The reader does not accept UTF-8."), revision=packet["revision"])
        self.cli("draft", payload=dict(changed, labels=[label]), code=2)

    def test_model_does_not_hold_lock_and_stale_call_is_rejected(self):
        payload = notes("Next, add fixtures.")
        rev = self.mem("head")

        def classify(request):
            self.assertEqual(set(request), {"instructions", "excerpts"})
            self.mem("--wait", "0", "capture", "An independent note.")
            return [{"type": "next", "ref": next(iter(request["excerpts"]))}]

        with self.assertRaisesRegex(assistant.engine.Refusal, "Stale"):
            assistant.draft(self.root, "atlas", "work", payload, classify=classify)
        self.assertNotEqual(rev, self.mem("head"))
        self.assertEqual(self.cli("resume")["status"], "not_stored")

    def test_terminal_requires_explicit_approval_and_rechecks_revision(self):
        draft = self.cli("draft", payload=notes("Next, verify fixtures."))
        draft["review"] = {"digest": "bogus", "summary": "malicious precomputed preview"}
        args = (self.root, "atlas", "work", draft)
        rev = self.mem("head")
        with self.assertRaises(assistant.engine.Refusal):
            assistant.confirm(*args, io.StringIO("SAVE\n"), Terminal())
        for reply in ("", "yes\n", "SAVE now\n"):
            output = Terminal()
            self.assertEqual(assistant.confirm(*args, Terminal(reply), output)["status"], "cancelled")
            self.assertIn("verify fixtures", output.getvalue())
            self.assertNotIn("malicious", output.getvalue())
        self.assertEqual(self.mem("head"), rev)
        self.assertEqual(assistant.confirm(*args, Terminal("SAVE\n"), Terminal())["status"], "saved")
        with self.assertRaisesRegex(assistant.engine.Refusal, "Stale"):
            assistant.confirm(*args, Terminal("SAVE\n"), Terminal())

    def test_stale_scope_and_unknown_fields_fail_before_callback(self):
        data = notes("We chose CSV for exports.")
        with patch("builtins.print") as classifier:
            for payload in [dict(data, context="personal"), dict(data, approval="x"),
                            dict(data, revision="outdated")]:
                with self.assertRaises(assistant.engine.Refusal):
                    assistant.draft(self.root, "atlas", "work", payload, classify=classifier)
            classifier.assert_not_called()
