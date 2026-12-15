"""Disposable local repositories. No provider calls or personal data."""
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "vault"
        subprocess.run([sys.executable, str(SOURCE / "mem"), "init", str(self.root)],
                       capture_output=True, check=True)

    def call(self, *args, code=0, data=None):
        p = subprocess.run([sys.executable, str(self.root / "mem"), *args], capture_output=True,
                           text=True, input=json.dumps(data) if data else "", timeout=15)
        self.assertEqual(p.returncode, code, (args, p.stderr, p.stdout))
        return p.stdout if not code else p.stderr

    def revision(self):
        return self.call("head").strip()

    def add(self, about="atlas", kind="decision", text="Choose CSV for offline export.", *extra):
        result = self.call("add", "--about", about, "--kind", kind, "--text", text,
                           "--source", "user", *extra)
        return re.search(r"m_[a-z0-9]{6}", result)[0]

    def test_empty_and_cold_reads(self):
        before = self.revision()
        self.assertIn("Inbox 0", self.call("load"))
        self.call("search", "address", code=1)
        self.call("lint")
        self.assertEqual(before, self.revision())
        self.assertFalse(subprocess.check_output(["git", "-C", self.root, "remote"]))

    def test_context_does_not_bleed(self):
        out = self.call("--context", "work", "add", "--kind", "preference", "--about", "self",
                        "--source", "user", "--text", "Use short reports.")
        key = re.search(r"m_\w+", out)[0]
        self.assertIn("short reports", self.call("--context", "work", "load"))
        self.assertNotIn("short reports", self.call("--context", "personal", "load"))
        self.call("show", key, code=1)
        self.call("forget", key, "--reason", "test", code=2)
        self.call("--context", "../work", "load", code=2)

    def test_history_chain_and_archive(self):
        old = self.add()
        result = self.call("supersede", old, "--text", "Use TSV for the new reader.", "--source", "user")
        new = re.search(r"m_\w+", result)[0]
        self.assertIn("superseded_by: " + new, self.call("show", old))
        self.assertIn("supersedes: " + old, self.call("show", new))
        self.call("search", "CSV", code=1)
        self.assertIn(old, self.call("search", "CSV", "--history"))
        self.call("update", old, "--text", "bad", code=2)
        self.call("forget", new, "--reason", "Completed")
        self.call("search", "TSV", code=1)
        self.assertIn("archive/projects/atlas.md", self.call("show", new))
        self.assertIn("Completed", self.call("show", new))
        self.call("lint")

    def test_targeted_edit_and_duplicate(self):
        one = self.add("atlas", "fact", "Parser is ready.", "--group", "projects")
        two = self.add()
        self.call("update", one, "--text", "Parser is verified.")
        self.assertIn("Choose CSV", self.call("show", two))
        before = self.revision()
        self.call("add", "--kind", "decision", "--about", "atlas", "--source", "user",
                  "--text", "Choose CSV for offline export.", code=2)
        self.assertEqual(before, self.revision())
        self.call("lint")

    def test_proposals_and_low_confidence(self):
        result = self.call("add", "--about", "atlas", "--kind", "decision", "--source",
                           "ai-suggested", "--text", "Try a parser.", "--confidence", "low")
        key = re.search(r"m_\w+", result)[0]
        self.call("search", "parser", code=1)
        self.assertNotIn("parser", self.call("load", "--subject", "projects/atlas"))
        self.call("confirm", key)
        self.assertIn("UNCERTAIN", self.call("search", "parser"))

    def test_batch_retains_ambiguity_and_rejects_replay(self):
        self.call("capture", "Use CSV")
        self.call("capture", "Conflicting report")
        rev = self.revision()
        plan = {"revision": rev, "summary": "Reviewed the export.", "project": "atlas",
                "actions": [{"line": 1, "op": "add", "kind": "decision", "about": "atlas",
                             "source": "user", "text": "Use CSV."}, {"line": 2, "op": "ask"}]}
        self.call("consolidate", "--plan", "-", data=plan)
        self.assertEqual(self.revision(), rev)
        self.call("consolidate", "--plan", "-", "--apply", data=plan)
        self.assertIn("? Conflicting", (self.root / "inbox.md").read_text())
        self.assertIn("Inbox 1", self.call("load"))
        self.call("consolidate", "--plan", "-", "--apply", code=2, data=plan)
        self.assertIn("sessions/", self.call("search", "Reviewed", "--history"))
        self.call("lint")

    def test_invalid_batch_commits_nothing(self):
        self.call("capture", "First note")
        rev = self.revision()
        plan = {"revision": rev, "summary": "Reviewed.", "actions": [
            {"line": 1, "op": "add", "kind": "fact", "about": "atlas", "source": "user", "text": "A fact."},
            {"line": 1, "op": "drop"}]}
        self.call("consolidate", "--plan", "-", "--apply", data=plan, code=2)
        self.assertEqual(rev, self.revision())
        self.call("search", "atlas", code=1)

    def test_invalid_inputs_do_not_commit(self):
        rev = self.revision()
        for text in ("password=example", "rate limited", "https://user:pass@example.org", "a\nb"):
            self.call("capture", text, code=2)
        self.call("add", "--kind", "decision", "--about", "../other", "--text", "Bad",
                  "--source", "user", code=2)
        self.assertEqual(rev, self.revision())

    def test_lock_and_stale_agent(self):
        rev = self.revision()
        with (self.root / ".git/mem.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.call("--wait", "0", "capture", "One", code=2)
        self.call("--expect", rev, "capture", "Two")
        self.call("--expect", rev, "capture", "Three", code=2)
        self.assertIn("Inbox 1", self.call("load"))

    def test_two_writers_keep_both_notes(self):
        processes = [subprocess.Popen([sys.executable, str(self.root / "mem"), "capture", text],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for text in ("First note", "Second note")]
        for p in processes:
            output = p.communicate(timeout=15)
            self.assertEqual(p.returncode, 0, output)
        self.assertIn("Inbox 2", self.call("load"))

    def test_corrupt_input_and_oversize(self):
        self.call("add", "--kind", "identity", "--about", "self", "--source", "user",
                  "--text", "x" * 500, code=2)
        self.add()
        path = self.root / "projects/atlas.md"
        path.write_text(path.read_text() + "malformed\n")
        self.call("lint", code=3)
        self.call("capture", "Change", code=2)
