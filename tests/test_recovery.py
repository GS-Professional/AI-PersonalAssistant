"""Simulate process death during approved saves in disposable local checkouts."""
import fcntl
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_agent
import test_memory
from agent import engine


# The child exits without exception cleanup. A fresh CLI must be able to recover
# solely from the folder. The wrapper calls the real Git and filesystem code.
INTERRUPT = """
import os, sys
from agent import Session, engine
root, boundary = sys.argv[1:]
session = Session(root, 'atlas', 'work')
session.turn('/consolidate 1 2 3')
real_git, real_replace = engine.git, engine.replace
def interrupted_write(root, name, text, **kwargs):
    real_replace(root, name, text, **kwargs)
    if name == boundary:
        os._exit(77)
def interrupted_git(root, *args, **kwargs):
    result = real_git(root, *args, **kwargs)
    if args[0] == boundary:
        os._exit(77)
    return result
engine.replace, engine.git = interrupted_write, interrupted_git
session.confirm(lambda preview: True)
"""


class RecoveryTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    call = test_memory.Contract.call

    def crash(self, boundary):
        self.mem("capture", "We chose CSV for exports.")
        self.mem("capture", "I prefer short examples.")
        self.mem("capture", "Task: Parser — Read the header.")
        self.start = self.mem("head")
        self.journal = self.root / engine.JOURNAL
        child = subprocess.run([sys.executable, "-c", INTERRUPT, self.root, boundary],
                               cwd=test_agent.SOURCE, capture_output=True, text=True, timeout=20)
        self.assertEqual(child.returncode, 77, child.stderr)
        self.assertTrue(self.journal.is_file())
        self.assertEqual(self.journal.stat().st_mode & 0o077, 0)

    def preview(self):
        raw = self.call("recover")
        for phrase in ("short examples", "Read the header", "CSV"):
            self.assertNotIn(phrase, raw + self.journal.read_text())
        self.assertEqual(raw, self.call("recover"))
        return json.loads(raw)

    def complete(self, preview):
        result = self.call("recover", "--apply", preview["approval"])
        self.assertIn(self.mem("head"), result)
        self.assertFalse(self.journal.exists())
        self.call("recover", "--apply", preview["approval"], code=1)
        self.assertEqual(engine.git(self.root, "status", "--porcelain"), "")
        self.assertEqual(engine.git(self.root, "rev-list", "--count", self.start + "..HEAD"), "1")
        self.assertIn("OK", self.call("lint"))
        self.assertNotIn("mem-pending", engine.git(self.root, "ls-files"))
        fresh = self.open()
        self.assertIn("short examples", fresh.opening["core"])
        self.assertIn("CSV", fresh.turn("continue")["answer"])
        self.assertIn("Read the header", fresh.turn("/tasks")["answer"])
        self.assertEqual(fresh.turn("/inbox")["status"], "empty")
        self.assertEqual(sum(p.read_text().count("<!-- id:") for p in (self.root/"sessions").glob("*.md")), 1)

    def test_before_first_file_and_stale_approval(self):
        self.crash(engine.JOURNAL)
        review = self.preview()
        self.assertEqual(review["pending"], review["files"])
        self.assertFalse(review["committed"])
        self.assertEqual(engine.git(self.root, "status", "--porcelain"), "")
        self.call("recover", "--apply", "wrong", code=2)
        self.assertEqual(review, self.preview())
        self.complete(review)

    def test_partial_checkpoint_blocks_other_readers_and_writers(self):
        self.crash("inbox.md")
        for command in (("load",), ("lint",), ("capture", "Other note."), ("git", "Attempt"),
                        ("search", "CSV"), ("add", "--kind", "decision", "--about", "atlas",
                                            "--text", "Other decision.", "--source", "user")):
            code = 3 if command[0] == "lint" else 2
            self.assertIn("mem recover", self.call(*command, code=code))
        with self.assertRaisesRegex(engine.Refusal, "mem recover"):
            self.open()
        review = self.preview()
        self.assertIn("projects/atlas.md", review["pending"])
        self.assertNotIn("inbox.md", review["pending"])
        self.complete(review)

    def test_interrupted_after_staging(self):
        self.crash("add")
        review = self.preview()
        self.assertFalse(review["pending"])
        self.assertEqual(review["staged"], review["files"])
        self.assertFalse(review["committed"])
        self.complete(review)

    def test_after_commit_only_removes_marker(self):
        self.crash("commit")
        revision = engine.head(self.root)
        review = self.preview()
        self.assertTrue(review["committed"])
        self.complete(review)
        self.assertEqual(engine.head(self.root), revision)

    def test_repeat_interruption_invalidates_earlier_preview(self):
        self.crash(engine.JOURNAL)
        review = self.preview()
        original = engine.replace
        def fail(root, name, data, **kwargs):
            original(root, name, data, **kwargs)
            raise OSError("simulated disk failure")
        with engine.locked(self.root, True, 1, recovery=True), patch.object(engine, "replace", fail):
            with self.assertRaises(OSError):
                engine.recover(self.root, review["approval"])
        self.assertIn("preview changed", self.call("recover", "--apply", review["approval"], code=2))
        self.complete(self.preview())

    def test_external_edit_is_preserved_and_no_later_file_is_written(self):
        self.crash("INDEX.md")
        review = self.preview()
        path = self.root / "inbox.md"
        path.write_text(path.read_text() + "- 12:00 — Later edit\n")
        self.call("recover", "--apply", review["approval"], code=2)
        self.assertIn("Later edit", path.read_text())
        self.assertFalse((self.root / "projects/atlas.md").exists())
        self.assertTrue(self.journal.exists())
        self.assertEqual(self.start, engine.head(self.root))

    def test_unrelated_and_conflicting_staged_changes_are_refused(self):
        self.crash("add")
        reviewed = self.preview()
        unrelated = self.root / "extra.txt"
        unrelated.write_text("Personal edit")
        self.assertIn("Unexpected", self.call("recover", code=2))
        unrelated.unlink()
        path = self.root / "projects/atlas.md"
        saved = path.read_bytes()
        path.write_text("A new staged edit")
        engine.git(self.root, "add", "--", "projects/atlas.md")
        path.write_bytes(saved)
        self.assertIn("staged", self.call("recover", "--apply", reviewed["approval"], code=2))
        self.assertEqual(engine.git(self.root, "show", ":projects/atlas.md"), "A new staged edit")
        self.assertTrue(self.journal.exists())

    def test_revision_and_branch_change_refused(self):
        self.crash(engine.JOURNAL)
        current = self.preview()
        branch = engine.git(self.root, "branch", "--show-current")
        engine.git(self.root, "switch", "-qc", "another")
        self.assertIn("Branch changed", self.call("recover", code=2))
        engine.git(self.root, "switch", "-q", branch)
        engine.git(self.root, "commit", "--allow-empty", "-qm", "Unrelated")
        self.assertIn("Revision changed", self.call("recover", "--apply", current["approval"], code=2))
        self.assertTrue(self.journal.exists())

    def test_invalid_journal_and_missing_object_are_refused(self):
        self.crash(engine.JOURNAL)
        record = json.loads(self.journal.read_text())
        record["plan"]["message"] = "damaged"
        self.journal.write_text(json.dumps(record))
        self.assertIn("Invalid save journal", self.call("recover", code=2))
        record["plan"]["files"]["INDEX.md"]["blob"] = "0" * len(self.start)
        record["checksum"] = engine.fingerprint(record["plan"])
        self.journal.write_text(json.dumps(record))
        self.call("recover", code=2)
        self.assertFalse((self.root / "projects/atlas.md").exists())
        self.assertTrue(self.journal.exists())

    def test_recovery_uses_writer_lock(self):
        self.crash("add")
        review = self.preview()
        with (self.root / ".git/mem.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            self.assertIn("Another agent", self.call("--wait", "0", "recover", "--apply",
                                                     review["approval"], code=2))
        self.complete(review)

    def test_direct_capture_failure_can_be_recovered(self):
        self.call("recover", code=1)
        original = engine.git
        def fail(root, *args, **kwargs):
            if args[0] == "commit":
                raise engine.Refusal("test")
            return original(root, *args, **kwargs)
        with engine.locked(self.root, True, 1), patch.object(engine, "git", fail):
            with self.assertRaisesRegex(engine.Refusal, "mem recover"):
                engine.dispatch(self.root, engine.parser().parse_args(["capture", "Selected note."]))
        review = json.loads(self.call("recover"))
        self.call("recover", "--apply", review["approval"])
        self.assertEqual(len(self.open().turn("/inbox")["items"]), 1)
        self.call("lint")

    def test_ignored_destinations_stop_before_partial_write(self):
        (self.root / ".git/info/exclude").write_text("projects/atlas.md\n")
        result = self.call("add", "--kind", "decision", "--about", "atlas", "--source", "user",
                           "--text", "We chose CSV for exports.", code=2)
        self.assertIn("Ignored memory destination", result)
        self.assertFalse((self.root / engine.JOURNAL).exists())
        self.assertFalse((self.root / "projects/atlas.md").exists())
        self.assertEqual(self.mem("head"), self.session.revision)
        self.call("lint")

    def test_active_git_operation_blocks_save_and_recovery(self):
        lock = self.root / ".git/index.lock"
        lock.touch()
        self.assertIn("Git operation", self.call("capture", "Fictional note.", code=2))
        self.assertFalse((self.root / engine.JOURNAL).exists())
        lock.unlink()
        self.crash("INDEX.md")
        preview = self.preview()
        lock.touch()
        self.assertIn("Git operation", self.call("recover", "--apply", preview["approval"], code=2))
        self.assertTrue(lock.exists())
        lock.unlink()
        self.complete(preview)

    def test_changed_path_and_link_are_refused_before_replacement(self):
        self.crash(engine.JOURNAL)
        target = self.root.parent / "outside.md"
        target.write_text("Unrelated document")
        (self.root / "projects/atlas.md").symlink_to(target)
        self.call("recover", code=2)
        self.assertEqual(target.read_text(), "Unrelated document")
        self.assertIn("CSV", (self.root / "inbox.md").read_text())
        (self.root / "projects/atlas.md").unlink()
        record = json.loads(self.journal.read_text())
        paths = record["plan"]["files"]
        paths["../outside.md"] = paths.pop("projects/atlas.md")
        record["checksum"] = engine.fingerprint(record["plan"])
        self.journal.write_text(json.dumps(record))
        self.assertIn("Invalid memory destination", self.call("recover", code=2))
        self.assertEqual(target.read_text(), "Unrelated document")
