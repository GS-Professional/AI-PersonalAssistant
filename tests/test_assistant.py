"""End-to-end checks using fresh processes and disposable Git folders."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]


def event(kind, text, **fields):
    return {"type": kind, "text": text, "source": "user", **fields}


class AssistantTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "private"
        subprocess.run([sys.executable, SOURCE / "mem", "init", self.root],
                       check=True, capture_output=True)

    def mem(self, *args):
        return subprocess.check_output([sys.executable, self.root / "mem", *args], text=True).strip()

    def cli(self, *args, payload=None, project="atlas", context="work", code=0):
        cmd = [sys.executable, SOURCE / "assistant.py", "--root", self.root, "--project", project,
               "--context", context, *args]
        proc = subprocess.run(cmd, input=json.dumps(payload), capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, code, (args, proc.stdout, proc.stderr))
        return json.loads(proc.stderr if code else proc.stdout)

    def batch(self, *events, **kwargs):
        return {"project": "atlas", "context": "work", "revision": self.mem("head"),
                "summary": "Reviewed Atlas progress.", "events": list(events), **kwargs}

    def save(self, data):
        preview = self.cli("review", payload=data)
        self.assertEqual(self.mem("head"), data["revision"])
        return self.cli("save", "--approval", preview["digest"], payload=data)

    def test_fresh_handoff_with_evidence_and_no_extra_writes(self):
        result = self.save(self.batch(
            event("goal", "Read data offline."),
            event("progress", "Parsing works.", source="document", source_ref="parser test"),
            event("decision", "CSV because the reader supports it.", title="Export format"),
            event("task", "Check quoted fields.", state="blocked", title="Parser tests"),
            event("next", "Collect more fixtures.")))
        self.assertEqual(len(self.mem("changes", self.git("rev-parse", "HEAD~1")).splitlines()), 1)
        handoff = self.cli("ask", "Where were we on Atlas?")
        self.assertEqual(handoff["mode"], "resume")
        self.assertEqual({e["id"] for e in handoff["evidence"]}, set(result["records"]))
        for key in result["records"]:
            self.assertIn(f"[{key}]", handoff["answer"])
        answer = self.cli("ask", "Why did we choose CSV?")
        self.assertIn("because", answer["answer"])
        self.assertEqual(len(answer["evidence"]), 1)
        self.assertNotIn("Collect", answer["answer"])
        self.assertEqual(self.cli("resume", project="boreal")["status"], "not_stored")
        self.assertEqual(self.cli("ask", "What is my address?")["status"], "not_stored")
        self.assertEqual(self.cli("ask", "What is 2+2?")["status"], "skipped")
        self.assertEqual(self.mem("head"), result["revision"])
        self.mem("lint")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, *args], text=True).strip()

    def test_conflict_requires_explicit_id_then_retains_history(self):
        key = self.save(self.batch(event("decision", "Use CSV.", title="Format")))["records"][0]
        draft = event("decision", "Use TSV.", title="Format")
        change = self.batch(draft)
        report = self.cli("review", payload=change)
        self.assertEqual(report["changes"][0]["conflicts"], [key])
        self.assertEqual(report["changes"][0]["action"], "ask")
        self.assertEqual(self.save(change)["records"], [])
        self.assertIn("? atlas / Format", (self.root / "inbox.md").read_text())
        self.assertIn("CSV", self.cli("resume")["answer"])
        corrected = self.batch(dict(draft, replaces=key), read=[key])
        self.save(corrected)
        self.assertNotIn("CSV", self.cli("resume")["answer"])
        old = self.cli("ask", "What did we decide before?")
        self.assertIn("Superseded", old["answer"])
        self.assertEqual(old["evidence"][0]["id"], key)
        self.assertEqual(self.cli("ask", "CSV", "--mode", "search")["status"], "not_stored")
        self.mem("lint")

    def test_tasks_transition_without_losing_prior_state(self):
        task = event("task", "Write export tests.", state="open", title="Tests")
        key = self.save(self.batch(task))["records"][0]
        blocked = dict(task, state="blocked", replaces=key, text="Need the fixture.")
        key = self.save(self.batch(blocked))["records"][0]
        self.assertIn("fixture", self.cli("ask", "What is blocked?")["answer"])
        done = dict(task, state="done", replaces=key, text="Added the missing fixture.")
        self.save(self.batch(done))
        self.assertEqual(self.cli("tasks")["status"], "not_stored")
        self.assertIn("done", self.cli("resume")["answer"])
        self.assertIn(key, self.cli("ask", "Show previous tests", "--mode", "history")["answer"])

    def test_stale_changed_and_cross_scope_approvals_fail(self):
        data = self.batch(event("goal", "Read data."))
        token = self.cli("review", payload=data)["digest"]
        cmd = ("save", "--approval", token)
        self.cli(*cmd, payload=dict(data, summary="Tampered."), code=2)
        self.cli(*cmd, payload=data, context="personal", code=2)
        self.cli(*cmd, payload=data, project="boreal", code=2)
        self.assertEqual(self.mem("head"), data["revision"])
        self.mem("capture", "Separate agent checkpoint.")
        self.cli(*cmd, payload=data, code=2)
        self.assertEqual(self.cli("resume")["status"], "not_stored")

    def test_cross_project_target_and_untrusted_fields_refused(self):
        key = self.save(self.batch(event("goal", "A private goal.")))["records"][0]
        data = self.batch(event("goal", "Change it.", replaces=key), project="boreal")
        self.cli("review", payload=data, project="boreal", code=2)
        for item in [event("goal", "password=example"), event("goal", "test", group="core"),
                     event("decision", "Unverified.", title="Format", source="document"),
                     event("task", "Check.", title="Test", state="unknown")]:
            self.cli("review", payload=self.batch(item), code=2)
        self.assertEqual(self.mem("head"), data["revision"])

    def test_proposals_noise_duplicates_and_open_questions(self):
        old = event("fact", "The file may be compressed.", title="Compression", confidence="low")
        self.save(self.batch(old))
        data = self.batch(old, event("decision", "Try XML.", source="ai-suggested", title="Format"),
                          event("temporary", "Viewing the dashboard."), event("question", "Which reader?"))
        plan = self.cli("review", payload=data)
        self.assertEqual([e["action"] for e in plan["changes"]], ["unchanged", "skip", "skip", "ask"])
        self.save(data)
        self.assertIn("Uncertain", self.cli("resume")["answer"])
        self.assertNotIn("Try XML", self.git("grep", "-e", ".", "--", "*.md"))
        self.assertIn("Which reader?", (self.root / "inbox.md").read_text())

    def test_preferences_require_selected_context(self):
        self.mem("--context", "work", "add", "--kind", "preference", "--about", "self",
                 "--text", "Prefer diagrams.", "--source", "user")
        self.assertIn("diagrams", self.cli("ask", "How do I like explanations?")["answer"])
        self.assertEqual(self.cli("preferences", context="personal")["status"], "not_stored")
        self.assertNotIn("diagrams", self.cli("resume")["answer"])

    def test_questions_stay_scoped_deduplicated_and_resolvable(self):
        self.mem("capture", "Unrelated inbox note.")
        q = event("question", "Which reader?")
        self.save(self.batch(q))
        self.save(self.batch(q))
        result = self.cli("questions")
        self.assertEqual(result["questions"], {"2": "Question — Which reader?"})
        self.assertEqual(self.cli("questions", project="boreal")["questions"], {})
        self.cli("review", payload=self.batch(project="boreal", resolve=[2]), project="boreal", code=2)
        self.cli("review", payload=self.batch(resolve=[1]), code=2)
        data = self.batch(event("decision", "Use the offline reader.", title="Reader"), resolve=[2])
        preview = self.cli("review", payload=data)
        self.assertEqual(preview["changes"][0]["action"], "resolve")
        self.assertEqual(preview["changes"][0]["question"], "Question — Which reader?")
        self.save(data)
        self.assertEqual(self.cli("questions")["questions"], {})
        self.assertIn("Unrelated inbox note.", (self.root / "inbox.md").read_text())
        self.assertIn("offline reader", self.cli("resume")["answer"])

    def test_digest_is_repeatable_and_before_image_is_unmodified(self):
        key = self.save(self.batch(event("next", "Write the parser.")))["records"][0]
        proposal = self.batch(event("next", "Review the parser.", replaces=key))
        first = self.cli("review", payload=proposal)
        second = self.cli("review", payload=proposal)
        self.assertEqual(first, second)
        self.assertEqual(first["changes"][0]["before"]["status"], "active")
        self.assertNotIn("superseded_by", first["changes"][0]["before"])
        self.assertEqual(self.mem("head"), proposal["revision"])
