"""One project beyond the startup window, across all supported local interfaces."""
import json
import re
import subprocess
import sys
import unittest

import assistant
import handoff
import test_agent
import test_memory
import test_personal
from agent import engine
import test_portability
from test_portability import call, INIT, READY


class ScaleTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    mem = test_agent.SessionTests.mem
    low = test_memory.Contract.call
    save = test_agent.SessionTests.save
    run_script = test_portability.PortabilityTests.run_script
    exchange = test_portability.PortabilityTests.exchange

    def large(self):
        records = []
        for start in (0, 18):
            saved = self.save(*(f"Task: Reader {i} — Verify sample {i} from the multilingual file {'影' * 35}."
                                for i in range(start, start + 18)))
            records.extend(saved["records"])
        return records

    def test_large_checkpoint_round_trip_and_supersession(self):
        ids = self.large()
        path = self.root / "projects/atlas.md"
        raw = path.read_text()
        self.assertGreater(raw.count(engine.PAGE_BREAK), 1)
        sections = raw.split(engine.PAGE_BREAK)
        for n, section in enumerate(sections):
            text = "# Atlas\n\n" + section.strip() if n else section
            rows = engine.parse("projects/atlas.md", text)[1]
            self.assertLessEqual(engine.size(engine.visible(rows)), 2000)
        self.assertEqual([r["id"] for r in assistant.local_rows(self.root, "projects/atlas.md")], ids)
        self.save("Reader 17 is done.")
        self.assertIn(ids[17], self.session.turn("/history Reader 17")["answer"])
        self.assertIn("OK", self.mem("lint"))
        self.assertLessEqual(len((self.root / "INDEX.md").read_bytes()), 400)
        self.assertEqual(len(self.mem("changes", self.session.opening["revision"]).splitlines()), 3)

    def test_whole_page_reads_and_no_missing_evidence(self):
        ids = self.large()
        s = self.open(planner=test_personal.forbidden, classifier=test_personal.forbidden)
        for command, limit in (("/resume", 2000), ("/tasks", 1500), ("/search Reader", 1500), ("/handoff", 2000)):
            seen = []
            first = s.turn(command)
            self.assertGreater(first["pages"], 1)
            for i in range(1, first["pages"]+1):
                result = s.turn(f"{command} --page {i}")
                self.assertEqual(result["revision"], s.revision)
                self.assertEqual(result["page"], i)
                self.assertLessEqual(engine.size(result["answer"]), limit)
                for item in result["evidence"]:
                    self.assertIn(item["id"], result["answer"])
                    seen.append(item["id"])
            self.assertCountEqual(ids, seen)
            with self.assertRaises(engine.Refusal):
                s.turn(f"{command} --page {first['pages'] + 1}")
        self.assertEqual(s.revision, self.mem("head"))

    def test_raw_load_and_search_page_boundaries(self):
        ids = self.large()
        for args, limit in ((["load", "--subject", "projects/atlas"], 2800),
                            (["search", "Reader", "--subject", "projects/atlas"], 1000)):
            hits = []
            for page in range(1, 40):
                p = subprocess.run([sys.executable, self.root / "mem", *args, "--page", str(page)],
                                   capture_output=True, text=True, check=True)
                self.assertLessEqual(engine.size(p.stdout), limit)
                # The core INDEX includes an episode ID, so read just the matching record labels.
                hits.extend(k for k in re.findall(engine.ID, p.stdout) if k in ids)
                if f"Page {page} of {page}." in p.stderr:
                    break
            self.assertCountEqual(ids, hits)
        self.low("load", "--page", "2", code=2)
        self.low("search", "Reader", "--page", "0", code=2)

    def test_legacy_large_subject_can_be_repaired_independently(self):
        for i in range(8):
            self.mem("add", "--group", "projects", "--about", "other", "--kind", "fact", "--source", "user",
                     "--title", f"Fixture {i}", "--text", f"Record {i} " + "z" * 250)
        self.low("lint", code=3)
        self.session = self.open()
        self.save("Our goal is offline reading.")
        start = self.mem("head")
        before = assistant.local_rows(self.root, "projects/other.md")
        self.assertIn("other.md", self.mem("paginate"))
        self.low("paginate", "--apply", code=2)
        self.assertEqual(self.mem("head"), start)
        self.mem("capture", "Another change.")
        self.low("--expect", start, "paginate", "--apply", code=2)
        self.mem("--expect", self.mem("head"), "paginate", "--apply")
        self.assertEqual(assistant.local_rows(self.root, "projects/other.md"), before)
        self.low("paginate", code=1)
        self.mem("lint")

    def test_question_beyond_first_page_can_be_resolved(self):
        self.save(*(f"Open question: Is fixture {i} available?" for i in range(13)))
        self.assertEqual(len(self.session.turn("/questions")["questions"]), 8)
        self.assertIn(12, self.session.turn("/questions --page 2")["questions"])
        self.session.turn("/resolve 12")
        self.session.review()
        self.session.confirm(lambda _: True)
        remaining = self.session.turn("/questions --page 2")["questions"]
        self.assertNotIn("fixture 11 ", str(remaining))
        self.assertIn("fixture 12 ", str(remaining))

    def test_assistant_cli_and_cold_clone(self):
        self.large()
        clone = self.root.parent / "cold"
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", self.root, str(clone)], check=True)
        data = json.loads(self.run_script("assistant.py", "ask", "Reader", "--mode", "search", "--page", "2").stdout)
        cold = assistant.answer(clone, "atlas", "work", "Reader", "search", page=2)
        self.assertEqual(data, cold)
        self.assertEqual(cold["page"], 2)

    def test_paging_contract_and_corruption_checks(self):
        self.assertEqual(engine.pages(["a", "b", "cccc", "d"], len, 4), [["a", "b"], ["cccc"], ["d"]])
        with self.assertRaises(engine.Refusal):
            engine.pages(["oversize"], len, 5)
        with self.assertRaises(engine.Refusal):
            engine.select_page([[]], True)
        self.save("Next, write fixtures.")
        path = self.root / "projects/atlas.md"
        original = path.read_text()
        for value in (original + engine.PAGE_BREAK, original.replace("## ", engine.PAGE_BREAK + "\n## ", 1),
                      original.replace("## ", "<!-- unknown -->\n## ", 1)):
            path.write_text(value)
            self.low("lint", code=3)

    def test_mcp_pins_later_pages_and_rejects_partial_or_wrong_revisions(self):
        self.large()
        rev = self.session.revision
        replies = self.exchange(INIT, READY, call("memory_handoff"), call("memory_handoff", revision=rev, page=2),
                                call("memory_search", query="reader", revision=rev, page=2),
                                call("memory_handoff", page=2), call("memory_handoff", revision=None, page=1),
                                call("memory_search", query="reader", revision=rev, page=False),
                                call("memory_handoff", revision=rev, page=999))
        for result in replies[1:4]:
            self.assertFalse(result["result"]["isError"])
        first, second, search = [r["result"]["structuredContent"] for r in replies[1:4]]
        self.assertEqual(second["page"], 2)
        self.assertEqual(search["page"], 2)
        self.assertFalse({i["id"] for i in first["evidence"]} & {i["id"] for i in second["evidence"]})
        for result in replies[4:]:
            self.assertTrue(result["result"]["isError"])
        self.mem("capture", "Unrelated.")
        stale = self.exchange(INIT, READY, call("memory_handoff", revision=rev, page=2))
        self.assertTrue(stale[-1]["result"]["isError"])

    def test_big_bundle_contains_each_record_once_only_on_request(self):
        ids = self.large()
        first = self.run_script("handoff.py", "bundle").stdout
        self.assertLess(sum(k in first for k in ids), len(ids))
        full = self.run_script("handoff.py", "bundle", "--all-pages", "--expect", self.session.revision).stdout
        self.assertTrue(all(full.count(k) == 1 for k in ids))
        self.assertEqual(self.mem("head"), self.session.revision)
        self.assertEqual(self.run_script("handoff.py", "bundle", "--page", "2", "--all-pages",
                                         check=False).returncode, 2)

    def test_selected_bundle_is_standalone_and_round_trips_without_authorizing_a_write(self):
        self.save("We chose CSV for exports.", "Next, review the parser.", "Open question: Confidential question?")
        s = test_agent.Session(self.root, "north-star", "personal")
        s.note("We chose TSV for tables.")
        s.note("Next, internal development.")
        s.review()
        saved = s.confirm(lambda _: True)
        selected, other = saved["records"]
        doc = handoff.bundle(*s._scope, ids=[selected])
        self.assertIn("TSV", doc)
        for excluded in ("CSV", "internal development", "Confidential question", other, "atlas", str(self.root)):
            self.assertNotIn(excluded, doc)
        template = json.loads(doc.split("\x60\x60\x60json\n")[1].split("\x60\x60\x60")[0])
        self.assertEqual(template["notes"], [])
        self.assertEqual(template["project"], "north-star")
        self.assertEqual(template["context"], "personal")
        self.assertEqual(template["revision"], saved["revision"])
        template["notes"] = ["Next, inspect tables."]
        self.assertEqual(handoff.review_packet(*s._scope, template)["status"], "preview")
        self.assertEqual(self.mem("head"), saved["revision"])

    def test_selection_refuses_history_and_nonproject_ids_or_mixed_scopes(self):
        old = self.save("We chose CSV for exports.")["records"][0]
        new = self.save("We switched to TSV for exports.")["records"][0]
        self.session.turn("Remember that I prefer brief examples.")
        self.session.review()
        pref = self.session.confirm(lambda _: True)["records"][0]
        for ids in ([old], [pref], [new, new], [], ["../data"], [new, pref]):
            with self.assertRaises(engine.Refusal):
                handoff.bundle(*self.session._scope, ids=ids)
        with self.assertRaises(engine.Refusal):
            handoff.bundle(*self.session._scope, ids=[new], since=self.session.revision)
        with self.assertRaises(engine.Refusal):
            handoff.bundle(*self.session._scope, expected="bad")
        document = self.run_script("handoff.py", "bundle", "--id", new).stdout
        self.assertIn("TSV", document)
        self.assertNotIn("CSV", document)
        self.assertNotIn(pref, document)
        self.assertNotIn("brief examples", document)

    def test_512_records_survive_verified_backup_and_fresh_session(self):
        import vault
        ids = []
        for start in range(0, 512, 24):
            saved = self.save(*(f"Task: Unit {n} — Inspect unique fixture {n}."
                                for n in range(start, min(start + 24, 512))))
            ids.extend(saved["records"])
        self.assertEqual(len(set(ids)), 512)
        self.mem("lint")
        backup = self.root.parent / "snapshot.bundle"
        clone = self.root.parent / "restore"
        report = vault.backup(self.root, backup, saved["revision"])
        vault.restore(backup, clone, report["sha256"])
        pages = handoff.snapshot_pages(clone, "atlas", "work", expected=saved["revision"])
        self.assertGreaterEqual(len(pages), 64)
        self.assertTrue(all(engine.size(p["answer"]) <= 2000 for p in pages))
        self.assertCountEqual(ids, [e["id"] for p in pages for e in p["evidence"]])
        for i in (0, 1, 7, 8, 17, 23, 24, 99, 127, 128, 255, 256, 333, 500, 510, 511):
            result = assistant.answer(clone, "atlas", "work", f"Unit {i}", "search")
            self.assertEqual(result["evidence"][0]["id"], ids[i])
        self.assertEqual(assistant.answer(clone, "atlas", "work", "unrelated", "search")["status"],
                         "not_stored")
        self.assertEqual(assistant.answer(clone, "atlas", "work", "", "health")["counts"]["near_limit"], 0)
