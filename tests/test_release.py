"""Distribution, continuity and host-isolation regressions on temporary copies only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import assistant
import handoff
import release
import test_agent
import test_daily
from test_extraction import notes

engine = assistant.engine
SOURCE = test_agent.SOURCE


class HostTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    commit = test_daily.DailyTests.commit

    def test_git_path_overrides_refused_before_writes(self):
        rev = self.mem("head")
        alternate = self.root.parent / "outside"
        for key in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR"):
            with patch.dict(os.environ, {key: str(alternate)}):
                with self.assertRaisesRegex(engine.Refusal, "overrides"):
                    self.open()
                with self.assertRaisesRegex(engine.Refusal, "overrides"):
                    engine.init(self.root.parent / "new")
                self.assertFalse((self.root.parent / "new").exists())
                self.assertFalse(alternate.exists())
        self.assertEqual(self.mem("head"), rev)

    def test_git_identity_and_hidden_status_do_not_override_engine(self):
        with patch.dict(os.environ, GIT_COMMITTER_EMAIL="someone@example.test",
                        GIT_AUTHOR_NAME="External identity", GIT_AUTHOR_EMAIL="another@example.test"):
            self.save("Our goal is offline reading.")
        self.assertEqual(engine.git(self.root, "log", "-1", "--format=%an %ae %ce"),
                         "Memory memory@localhost memory@localhost")
        engine.git(self.root, "config", "status.showUntrackedFiles", "no")
        (self.root / "work.txt").write_text("Other changes.")
        with self.assertRaisesRegex(engine.Refusal, "uncommitted"):
            self.open()

    def test_ignored_subject_cannot_appear_in_pinned_handoff(self):
        self.save("Our goal is offline reading.")
        original = self.root / "projects/atlas.md"
        (self.root / ".git/info/exclude").write_text("projects/hidden.md\n")
        (self.root / "projects/hidden.md").write_text(original.read_text().replace("atlas", "hidden"))
        self.assertEqual(engine.git(self.root, "status", "--porcelain"), "")
        with self.assertRaisesRegex(engine.Refusal, "Ignored memory"):
            handoff.snapshot(self.root, "hidden", "work")

    def test_init_interruption_cleans_stage_and_preserves_destination(self):
        target = self.root.parent / "another"
        with patch.object(engine, "initialize_checkout", side_effect=OSError("No space")):
            with self.assertRaises(OSError):
                engine.init(target)
        self.assertFalse(target.exists())
        self.assertFalse(list(target.parent.glob(".mem-init-*")))
        target.symlink_to(self.root.parent / "missing")
        with self.assertRaisesRegex(engine.Refusal, "symlink"):
            engine.init(target)
        self.assertTrue(target.is_symlink())
        self.assertFalse(target.exists())

    def test_task_replacement_preserves_settings_and_downstream_links(self):
        a, b = self.save("Task: Parser — Read files.", "Task: Export — Write files.")["records"]
        self.commit(f"/estimate {a} 18", f"/depends {b} {a}")
        self.mem("supersede", a, "--source", "user", "--text", "Read offline files.")
        fresh = self.open()
        items = fresh.turn("/plan")["items"]
        key = items[0]["id"]
        self.assertNotEqual(key, a)
        self.assertEqual(items[0]["minutes"], 18)
        self.assertEqual(fresh.turn("/trace Export")["prerequisites"], [key])
        self.assertEqual(fresh.turn("/trace Parser")["group"], "ready")
        for command in (["update", key, "--title", "Task [done] Parser"],
                        ["supersede", key, "--source", "user", "--text", "A new task.",
                         "--title", "Task [open] Other"]):
            p = subprocess.run([sys.executable, self.root / "mem", *command], capture_output=True)
            self.assertEqual(p.returncode, 2)
        self.assertEqual(engine.head(self.root), fresh.revision)
        self.mem("lint")

    def test_explicit_progress_and_next_revisions_survive_restart(self):
        first = self.save("We finished the reader.", "Next, test the reader.")
        self.session.note("We finished the tests.")
        self.session.note("Next, document the release.")
        review = self.session.review()
        self.assertEqual([r["action"] for r in review["changes"]], ["supersede", "supersede"])
        self.assertIn("test the reader", self.open().turn("/brief")["answer"])
        saved = self.session.confirm(lambda _: True)
        cold = self.open()
        current = cold.turn("/brief")["answer"]
        self.assertIn("document the release", current)
        self.assertNotIn("test the reader", current)
        self.assertIn("test the reader", cold.turn("/session " + first["session"])["answer"])
        self.assertEqual(saved["inbox_remaining"], 0)
        self.mem("update", saved["records"][1], "--text", "Next, write the guide.")
        self.assertIn("write the guide", self.open().turn("/tasks")["answer"])

    def test_classification_without_an_explicit_update_cannot_retire_next(self):
        old = self.save("Next, test offline import.")["records"][0]
        def label(packet):
            return [{"ref": next(iter(packet["excerpts"])), "type": "next"}]
        draft = assistant.draft(*self.session._scope, notes("A different suggestion about imports."), classify=label)
        change = draft["review"]["changes"][0]
        self.assertEqual(change["action"], "ask")
        self.assertIn(old, change["conflicts"])

    def test_negated_completion_is_not_confirmed_by_model_label(self):
        def classify(packet):
            return [{"ref": next(iter(packet["excerpts"])), "type": "task", "title": "Reader", "state": "done"}]
        for line in ("Reader has not been completed.", "Reader isn’t fully done.", "Reader wasn't finished."):
            draft = assistant.draft(*self.session._scope, notes(line), classify=classify)
            self.assertEqual(draft["proposal"]["events"][0]["type"], "question")
            self.assertEqual(draft["review"]["changes"][0]["action"], "ask")

    def test_no_change_classifier_still_checks_revision(self):
        def race(packet):
            self.mem("capture", "Changed by another writer.")
            return []
        with self.assertRaisesRegex(engine.Refusal, "Stale"):
            assistant.draft(*self.session._scope, notes("Next, test offline import."), classify=race)


class DistributionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.parent = Path(folder.name)
        self.target = self.parent / "software with spaces"
        self.target.mkdir()

    def extract(self):
        report = release.build(self.parent)
        archive = self.parent / report["filename"]
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), report["sha256"])
        with zipfile.ZipFile(archive) as package:
            prefix = release.NAME + "/"
            self.assertEqual(set(package.namelist()), {prefix + k for k in (*release.FILES, release.MANIFEST)})
            self.assertEqual((package.getinfo(prefix + "mem").external_attr >> 16) & 0o777, 0o755)
            package.extractall(self.target)
        return self.target / release.NAME

    def run_pa(self, root, *args, stdin="", ok=True):
        p = subprocess.run([sys.executable, "-I", root / "pa.py", *args], input=stdin, cwd=self.parent,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0 if ok else 2, p.stderr)
        return p

    def test_clean_distribution_diagnostic_and_demo(self):
        root = self.extract()
        self.assertEqual(self.run_pa(root, "--version").stdout.strip(), release.VERSION)
        data = json.loads(self.run_pa(root, "doctor", "--json").stdout)
        self.assertEqual(data["distribution"], "checksums verified")
        before = set(self.parent.iterdir())
        demo = json.loads(self.run_pa(root, "demo", "--json").stdout)
        self.assertEqual(demo["status"], "ok")
        self.assertIn("now superseded", demo["earlier_decision"])
        self.assertEqual(set(self.parent.iterdir()), before)
        self.assertFalse(list(root.rglob(".mem-v1")))

    def test_rebuild_excludes_extras_and_preserves_bytes(self):
        root = self.extract()
        (root / ".env").write_text("Private fixture.")
        (root / "tests/test_unlisted.py").write_text("This file must stay out.")
        copy = release.build(self.target, root)
        filename = copy["filename"]
        self.assertEqual((self.parent / filename).read_bytes(), (self.target / filename).read_bytes())
        with self.assertRaises(FileExistsError):
            release.build(self.target, root)
        with self.assertRaises(ValueError):
            release.build(root, root)
        (root / ".mem-v1").write_text("memory-v1\n")
        with self.assertRaisesRegex(ValueError, "private"):
            release.contents(root)

    def test_corrupt_or_linked_release_detected(self):
        root = self.extract()
        path = root / "SYSTEM.md"
        path.write_text("Unexpected local edit.")
        self.assertIn("checksum", self.run_pa(root, "doctor", ok=False).stderr)
        path.unlink()
        path.symlink_to(SOURCE / "SYSTEM.md")
        with self.assertRaisesRegex(ValueError, "linked"):
            release.contents(root)

    def test_launcher_routes_cli_stdio_and_keeps_memory_outside_package(self):
        root = self.extract()
        private = str(self.parent / "private folder")
        self.run_pa(root, "mem", "init", str(root / "private"), ok=False)
        self.run_pa(root, "mem", "init", private)
        self.run_pa(root, "mem", "--root", private, "lint")
        scope = ("--root", private, "--project", "atlas", "--context", "work")
        p = self.run_pa(root, "chat", *scope, stdin="/brief\n/quit\n")
        opening, brief, closed = map(json.loads, p.stdout.splitlines())
        self.assertEqual(opening["provider"], "offline")
        self.assertEqual(brief["status"], "not_stored")
        self.assertEqual(closed["unsaved"], 0)
        request = '{"jsonrpc":"2.0","id":1,"method":"ping"}\n'
        self.assertEqual(json.loads(self.run_pa(root, "mcp", *scope, stdin=request).stdout)["result"], {})
        for command in ("assistant", "calendar", "vault", "handoff", "package"):
            self.assertIn("usage:", self.run_pa(root, command, "--help").stdout)
        self.assertFalse((root / ".git").exists())
