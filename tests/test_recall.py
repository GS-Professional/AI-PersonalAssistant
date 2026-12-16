"""Twenty cold recall cases against a clean local clone of fictional memory."""
import json
import subprocess
import sys
import unittest

import test_agent


class ColdRecallTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    mem = test_agent.SessionTests.mem
    save = test_agent.SessionTests.save
    open = test_agent.SessionTests.open

    def test_cold_recall(self):
        ids = self.save("Our goal is offline reading.", "We finished the parser.",
                        "We chose CSV for exports because readers support it.",
                        "Task: Documentation — Explain file formats.",
                        "Parser tests are blocked on a missing fixture.", "Next, collect the fixture.",
                        "Fact: Parser notes — Quoted fields use double quotes.",
                        "Fact: Configuration — The parser reads Unicode headers.")
        goal, progress, old, docs, tests, step, quotes, encoding = ids["records"]
        current = self.save("We switched to TSV for exports because tabs preserve commas.")["records"][0]
        self.session.turn("/goal Understand streaming input.")
        self.session.review()
        objective = self.session.confirm(lambda _: True)["records"][0]

        def add(kind, subject, title, text, *opts):
            out = self.mem("--context", "work", "add", "--kind", kind, "--about", subject,
                           "--title", title, "--text", text, "--source", "user", *opts)
            return out.split()[-2]

        pref = add("preference", "self", "Style", "Show a small example first.")
        identity = add("identity", "self", "Occupation", "I design fictional libraries.")
        person = add("fact", "river", "Schedule", "River prefers afternoon meetings.", "--group", "people")
        procedure = add("procedure", "release", "Checklist", "Run the formatter before release.")
        uncertain = add("fact", "atlas", "Locale", "Swedish punctuation is tentative.",
                        "--group", "projects", "--confidence", "low")
        add("decision", "boreal", "Other format", "Use YAML for external manifests.")
        retired = add("fact", "atlas", "Legacy input", "Legacy reader handles EBCDIC.", "--group", "projects")
        self.mem("forget", retired, "--reason", "Obsolete")
        head = self.mem("head")
        clone = self.root.parent / "fresh"
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", self.root, clone], check=True)
        # Each request starts a new executable. Answers must carry the expected source ID.
        cases = [
            ("Where were we on Atlas?", goal, "offline reading"),
            ("Continue", progress, "finished the parser"),
            ("Why did we choose TSV?", current, "tabs preserve commas"),
            ("What did we choose before?", old, "Superseded"),
            ("What is blocked?", tests, "missing fixture"),
            ("/tasks", step, "collect the fixture"),
            ("What should I work on next?", docs, "Explain file formats"),
            ("/today", docs, "Documentation"),
            ("What are my goals?", objective, "streaming input"),
            ("How do I prefer answers?", pref, "small example"),
            ("/search quoted field", quotes, "double quotes"),
            ("/search parser header", encoding, "Unicode headers"),
            ("/search Swedish", uncertain, "Uncertain"),
            ("/history EBCDIC", retired, "Archived"),
            ("What is my home address?", None, "not_stored"),
            ("/search EBCDIC", None, "not_stored"),
            ("/search YAML", None, "not_stored"),
        ]
        for question, expected, excerpt in cases:
            with self.subTest(question=question):
                run = subprocess.run([sys.executable, test_agent.SOURCE / "agent.py", "--root", clone,
                                      "--context", "work", "--project", "atlas"], input=question + "\n/quit\n",
                                     capture_output=True, text=True, timeout=15, check=True)
                opening, result, closed = map(json.loads, run.stdout.splitlines())
                self.assertEqual(opening["revision"], head)
                self.assertEqual(closed["unsaved"], 0)
                self.assertNotIn("YAML", run.stdout)
                if expected is None:
                    self.assertEqual(result["status"], excerpt)
                    self.assertFalse(result["evidence"])
                else:
                    self.assertIn(expected, {r["id"] for r in result["evidence"]})
                    self.assertIn(expected, result["answer"])
                    self.assertIn(excerpt, result["answer"])
                    if question == "/search parser header":
                        self.assertEqual(result["evidence"][0]["id"], encoding)
                    if question == "Why did we choose TSV?":
                        self.assertNotIn(old, result["answer"])
        extra = [("occupation", identity), ("afternoon", person), ("formatter", procedure)]
        for term, key in extra:
            with self.subTest(query=term):
                hits = subprocess.check_output([sys.executable, clone / "mem", "--context", "work", "search", term],
                                               text=True, timeout=15)
                self.assertIn(key, hits)
        self.assertEqual(len(cases) + len(extra), 20)
        self.assertEqual(subprocess.check_output(["git", "-C", clone, "status", "--porcelain"]), b"")
        self.assertEqual(subprocess.check_output(["git", "-C", clone, "rev-parse", "HEAD"], text=True).strip(), head)
