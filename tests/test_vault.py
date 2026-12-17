"""Offline transfer of synthetic private folders. No hosted accounts or providers."""
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_agent
import vault
from agent import Session, engine


class VaultTests(unittest.TestCase):
    mem = test_agent.SessionTests.mem
    open = test_agent.SessionTests.open
    save = test_agent.SessionTests.save

    def setUp(self):
        test_agent.SessionTests.setUp(self)
        self.file = self.root.parent / "full backup.bundle"
        self.target = self.root.parent / "restored folder"

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, test_agent.SOURCE / "vault.py", *args],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if ok:
            return json.loads(result.stdout)
        self.assertFalse(result.stdout)
        return result.stderr

    def test_offline_round_trip_with_profiles_archive_and_history(self):
        first = self.save("We chose CSV for exports.", "Fact: Input — Private sample value.")
        self.save("We switched to TSV for exports.")
        self.mem("forget", first["records"][1], "--reason", "Test sample retired.")
        self.mem("--context", "work", "add", "--kind", "preference", "--about", "self",
                 "--source", "user", "--text", "Private work preference.")
        self.mem("capture", "Private draft.")
        head = self.mem("head")
        report = self.cli("check", self.root)
        self.assertTrue(report["engine_matches_source"] and report["policy_matches_source"])
        self.assertEqual(report["captures"], 1)
        created = self.cli("backup", self.root, self.file, "--expect", head)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        for action in (["verify", self.file], ["restore", self.file, self.target]):
            result = self.cli(*action, "--sha256", created["sha256"])
            self.assertEqual(result["revision"], head)
            self.assertEqual(result["records"], report["records"])
            self.assertNotIn("Private", json.dumps(result))
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o700)
        self.assertEqual(engine.git(self.target, "remote"), "")
        self.assertEqual(engine.git(self.target, "rev-list", "HEAD"), engine.git(self.root, "rev-list", "HEAD"))
        restored = Session(self.target, "atlas", "work")
        history = restored.turn("/session " + first["session"])["answer"]
        self.assertIn("CSV", history)
        self.assertNotIn("Private sample", history)
        self.assertIn("TSV", restored.turn("/resume")["answer"])
        self.assertIn("Private sample", engine.read(self.target, "archive/projects/atlas.md"))
        self.assertIn("Private work", engine.read(self.target, "contexts/work/SOUL.md"))
        restored.note("Next, check imports.")
        restored.review()
        restored.confirm(lambda _: True)
        self.assertNotEqual(engine.head(self.target), head)
        self.assertEqual(self.mem("head"), head)

    def test_reject_changed_digest_and_damaged_backup(self):
        report = vault.backup(self.root, self.file)
        self.assertIn("checksum", self.cli("restore", self.file, self.target, "--sha256", "0"*64, ok=False))
        self.file.write_bytes(self.file.read_bytes()[:80])
        self.cli("verify", self.file, "--sha256", report["sha256"], ok=False)
        self.cli("restore", self.file, self.target, ok=False)
        self.assertFalse(self.target.exists())

    def test_refuse_stale_dirty_and_interrupted_checkouts(self):
        rev = engine.head(self.root)
        self.mem("capture", "Other agent.")
        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            vault.backup(self.root, self.file, rev)
        pending = self.root / engine.JOURNAL
        pending.write_text("{}")
        with self.assertRaisesRegex(engine.Refusal, "Interrupted"):
            vault.backup(self.root, self.file)
        pending.unlink()
        (self.root / "inbox.md").write_text("# Inbox\n")
        for stage in (False, True):
            if stage:
                engine.git(self.root, "add", "inbox.md")
            with self.assertRaisesRegex(engine.Refusal, "uncommitted"):
                vault.backup(self.root, self.file)
        self.assertFalse(self.file.exists())

    def test_never_overwrite_or_publish_under_git(self):
        with self.assertRaises(engine.Refusal):
            vault.backup(self.root, self.root / "backup.bundle")
        vault.backup(self.root, self.file)
        with self.assertRaises(engine.Refusal):
            vault.backup(self.root, self.file)
        self.target.mkdir()
        link = self.root.parent / "link"
        link.symlink_to(self.root.parent / "missing")
        for name in (self.target, self.file, self.root / "nested", link):
            with self.assertRaises(engine.Refusal):
                vault.restore(self.file, name)
        self.assertTrue(link.is_symlink())
        self.assertFalse(list(self.target.iterdir()))

    def test_validate_tree_before_checkout(self):
        for name in ("unrelated.txt", "projects/bad.md"):
            path = self.root / name
            if path.suffix == ".txt":
                path.write_text("Unrelated file")
            else:
                path.parent.mkdir(exist_ok=True)
                path.symlink_to(self.file)
            engine.git(self.root, "add", name)
            engine.git(self.root, "commit", "-qm", "unexpected file")
            engine.git(self.root, "bundle", "create", str(self.file), "HEAD")
            with self.assertRaisesRegex(engine.Refusal, "Unexpected"):
                vault.restore(self.file, self.target)
            self.assertFalse(self.target.exists())
            self.file.unlink()
            engine.git(self.root, "rm", "-q", name)
            engine.git(self.root, "commit", "-qm", "cleanup")

    def test_never_run_saved_engine(self):
        marker = self.root.parent / "invoked"
        (self.root / "mem").write_text(f"#!/usr/bin/env python3\nopen({str(marker)!r}, 'w').close()\n")
        engine.git(self.root, "commit", "-qam", "different engine")
        result = vault.backup(self.root, self.file)
        self.assertFalse(result["engine_matches_source"])
        vault.restore(self.file, self.target)
        self.assertFalse(marker.exists())

    def test_failed_validation_leaves_no_backup(self):
        with patch.object(vault, "verify", side_effect=engine.Refusal("invalid")):
            with self.assertRaisesRegex(engine.Refusal, "invalid"):
                vault.backup(self.root, self.file)
        self.assertFalse(self.file.exists())
        self.assertFalse(list(self.root.parent.glob(".mem-backup-*")))

    def test_shallow_copy_cannot_be_treated_as_full_history(self):
        self.save("Our goal is offline reading.")
        subprocess.run(["git", "clone", "-q", "--depth=1", self.root.as_uri(), self.target], check=True)
        with self.assertRaisesRegex(engine.Refusal, "full local history"):
            vault.backup(self.target, self.file)
        self.assertFalse(self.file.exists())

    def test_refuse_redirected_git_writes(self):
        vault.backup(self.root, self.file)
        redirected = self.root.parent / "outside"
        with patch.dict(os.environ, GIT_DIR=str(redirected)):
            with self.assertRaisesRegex(engine.Refusal, "overrides"):
                vault.restore(self.file, self.target)
        self.assertFalse(redirected.exists())
        self.assertFalse(self.target.exists())

    def test_sha256_object_format(self):
        other = self.root.parent / "other"
        with patch.dict(os.environ, GIT_DEFAULT_HASH="sha256"):
            self.mem("init", str(other))
        if len(engine.head(other)) != 64:
            self.skipTest("Git SHA-256 support unavailable")
        vault.backup(other, self.file)
        vault.restore(self.file, self.target)
        self.assertEqual(engine.head(other), engine.head(self.target))
