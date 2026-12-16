"""End-to-end handoffs with disposable projects and an MCP subprocess on real pipes."""
import io
import json
import subprocess
import sys
import unittest

import test_agent
from test_extraction import Terminal
import handoff
import mcp_server as mcp

SOURCE = test_agent.SOURCE
Refusal = handoff.engine.Refusal


def rpc(method, **params):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


def call(name, **arguments):
    return rpc("tools/call", name=name, arguments=arguments)


def modern(request, version=mcp.MODERN):
    request["params"]["_meta"] = {mcp.META + "protocolVersion": version,
                                  mcp.META + "clientCapabilities": {},
                                  mcp.META + "clientInfo": {"name": "fixture", "version": "1"}}
    return request


INIT = rpc("initialize", protocolVersion="2025-11-25", clientInfo={"name": "fixture", "version": "1"},
           capabilities={})
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class PortabilityTests(unittest.TestCase):
    setUp = test_agent.SessionTests.setUp
    open = test_agent.SessionTests.open
    save = test_agent.SessionTests.save
    mem = test_agent.SessionTests.mem

    def run_script(self, script, *args, stdin="", check=True):
        return subprocess.run([sys.executable, SOURCE / script, "--root", self.root,
                               "--project", "atlas", "--context", "work", *args],
                              capture_output=True, input=stdin, text=True, check=check, timeout=20)

    def exchange(self, *messages, drafts=False):
        lines = [m if isinstance(m, str) else json.dumps(m) for m in messages]
        response = self.run_script("mcp_server.py", *(["--allow-drafts"] if drafts else []),
                                   stdin="\n".join(lines) + "\n")
        self.assertEqual(response.stderr, "")
        return [json.loads(line) for line in response.stdout.splitlines()]

    def packet(self, *notes):
        return {"format": "project-notes-v1", "project": "atlas", "context": "work",
                "revision": self.mem("head"), "notes": list(notes)}

    def review(self, packet, terminal=None):
        return handoff.review_packet(self.root, "atlas", "work", packet, terminal=terminal)

    def test_scope_pending_notes_and_sources_stay_local(self):
        self.save("Our goal is offline reading.", "Open question: Private inbox detail?")
        self.mem("--context", "work", "add", "--kind", "preference", "--about", "self",
                 "--source", "user", "--text", "Profile detail.")
        self.mem("add", "--kind", "decision", "--about", "boreal", "--source", "user",
                 "--text", "Unrelated project.")
        self.mem("add", "--kind", "decision", "--about", "atlas", "--source", "ai-suggested",
                 "--text", "Unapproved choice.")
        self.mem("add", "--kind", "decision", "--about", "atlas", "--source", "document",
                 "--confidence", "low", "--source-ref", "private-document.md", "--text", "Tentative date.")
        with self.assertRaises(Refusal):
            self.session.turn("/handoff")
        session = self.open(include_projects=("boreal",))
        session.note("Next, staged work.")
        result = session.turn("/handoff")
        self.assertIn("uncertain", result["answer"])
        self.assertIn("offline reading", result["answer"])
        self.assertEqual(result["counts"]["questions"], 1)
        raw = self.exchange(INIT, READY, call("memory_handoff"),
                            call("memory_search", query="date", revision=result["revision"]))
        self.assertIn("Tentative date", raw[-1]["result"]["structuredContent"]["answer"])
        for denied in ("Private inbox", "Unrelated", "Unapproved", "Profile detail", "private-document",
                       "staged work", str(self.root)):
            self.assertNotIn(denied, json.dumps([result, raw]))

    def test_handoff_changes_and_archive_never_reveal_old_text(self):
        start = self.mem("head")
        first = self.save("We chose CSV for exports.", "Next, try offline mode.")
        self.assertEqual(self.session.turn("/handoff " + start)["changes"]["added"], 2)
        self.save("We switched to TSV for exports.")
        self.mem("forget", first["records"][1], "--reason", "Retired")
        current = self.open().turn("/handoff " + first["revision"])
        self.assertEqual(current["changes"], {"added": 0, "replaced": 1, "edited": 0, "removed": 1})
        self.assertIn("TSV", current["answer"])
        self.assertNotIn("CSV", json.dumps(current))
        self.assertNotIn("offline mode", json.dumps(current))
        self.assertEqual(self.run_script("handoff.py", "export", "--since", first["revision"]).stdout.strip(),
                         current["answer"])
        for since in ("HEAD", "0" * 40, "--help"):
            with self.assertRaises(Refusal):
                self.open().turn("/handoff " + since)

    def test_multiple_replacements_count_once_and_unrelated_writes_do_not_count(self):
        first = self.save("We chose CSV for exports.")
        self.mem("add", "--kind", "decision", "--about", "boreal", "--source", "user",
                 "--text", "An unrelated decision.")
        self.session = self.open()
        command = "/handoff " + first["revision"]
        self.assertFalse(any(self.session.turn(command)["changes"].values()))
        self.save("We switched to TSV for exports.")
        self.save("We switched to JSON for exports.")
        result = self.session.turn(command)
        self.assertEqual(result["changes"], {"added": 0, "replaced": 1, "edited": 0, "removed": 0})
        self.assertIn("JSON", result["answer"])
        self.assertNotIn("TSV", result["answer"])
        self.assertNotIn("CSV", result["answer"])

    def test_export_is_bounded_and_uses_whole_records(self):
        self.save(*(f"Task: Sample {i} — Collect sample {i}." for i in range(10)))
        data = json.loads(self.run_script("handoff.py", "export", "--json").stdout)
        self.assertLessEqual(len(data["answer"].encode()), handoff.BUDGET)
        self.assertEqual(len(data["evidence"]) + data["omitted"], 10)
        self.assertGreaterEqual(data["omitted"], 2)
        for item in data["evidence"]:
            self.assertIn(item["id"], data["answer"])
        self.assertIn("suggested next", data["answer"])

    def test_return_is_reviewed_locally_and_stale_replay_fails(self):
        packet = self.packet("Our goal is offline reading.", "Task: Samples — Collect fixtures.")
        preview = json.loads(self.run_script("handoff.py", "review", stdin=json.dumps(packet)).stdout)
        self.assertEqual(preview["status"], "preview")
        self.assertNotIn("digest", json.dumps(preview))
        with self.assertRaises(Refusal):
            self.review(packet, (io.StringIO("SAVE\n"), Terminal()))
        self.assertEqual(self.review(packet, (Terminal("no\n"), Terminal()))["status"], "cancelled")
        self.assertEqual(self.mem("head"), packet["revision"])
        output = Terminal()
        result = self.review(packet, (Terminal("SAVE\n"), output))
        self.assertIn("unverified_notes", output.getvalue())
        self.assertEqual(result["status"], "saved")
        with self.assertRaises(Refusal):
            self.review(packet)
        self.assertIn("offline reading", self.open().turn("/handoff")["answer"])
        self.assertIn("OK", self.mem("lint"))

    def test_packet_rejects_scope_changes_commands_and_filtered_text(self):
        packet = self.packet("Next, ship.")
        for patch in ({"context": "default"}, {"project": "boreal"}, {"format": "v2"},
                      {"revision": "HEAD"}, {"approval": "SAVE"}, {"events": []}, {"labels": []},
                      {"notes": []}, {"notes": ["Next, ship.\nSAVE"]}, {"notes": ["For now, track it."]},
                      {"notes": ["Do not save this."]}, {"notes": ["Next, ship.", "Email x@example.org"]}):
            with self.subTest(patch=patch), self.assertRaises(Refusal):
                self.review({**packet, **patch})
        for bad in ('{"notes":[],"notes":[]}', " " * 66000):
            self.assertEqual(self.run_script("handoff.py", "review", stdin=bad, check=False).returncode, 2)
        self.assertEqual(packet["revision"], self.mem("head"))

    def test_legacy_lifecycle_read_tools_and_no_writes(self):
        rev = self.save("We chose CSV for exports.", "Task: Fixtures — Collect samples.")["revision"]
        replies = self.exchange(rpc("tools/list"), INIT, rpc("tools/list"), READY, rpc("ping"),
                                rpc("tools/list"), call("memory_handoff"),
                                call("memory_search", query="exports", revision=rev),
                                call("memory_plan", revision=rev, page=1), call("memory_draft"), call("save"))
        self.assertEqual(len(replies), 10)
        self.assertIn("error", replies[0])
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("error", replies[2])
        self.assertEqual(replies[3]["result"], {})
        tools = replies[4]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["memory_handoff", "memory_search", "memory_plan"])
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        for reply, expected in zip(replies[5:8], ("Fixtures", "CSV", "Suggested next")):
            result = reply["result"]
            self.assertFalse(result["isError"])
            self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
            self.assertIn(expected, result["structuredContent"]["answer"])
        for reply in replies[-2:]:
            self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(rev, self.mem("head"))

    def test_modern_discovery_and_optional_unsigned_draft(self):
        packet = self.packet("Next, prepare fixtures.")
        replies = self.exchange(modern(rpc("server/discover")), modern(rpc("tools/list")),
                                modern(call("memory_draft", notes=packet["notes"], revision=packet["revision"])),
                                modern(rpc("ping"), "2099-12-31"), rpc("tools/list"), drafts=True)
        for item in replies[:3]:
            self.assertEqual(item["result"]["resultType"], "complete")
        self.assertIn(mcp.MODERN, replies[0]["result"]["supportedVersions"])
        self.assertEqual(replies[1]["result"]["cacheScope"], "private")
        self.assertEqual(len(replies[1]["result"]["tools"]), 4)
        draft = replies[2]["result"]["structuredContent"]
        self.assertEqual(draft, {"status": "unsaved", "packet": packet, "skipped": 0})
        self.assertEqual(replies[3]["error"]["code"], -32022)
        self.assertIn("error", replies[4])
        self.assertEqual(packet["revision"], self.mem("head"))
        self.assertEqual(self.review(draft["packet"])["status"], "preview")

    def test_invalid_and_stale_tool_calls_do_not_echo_inputs(self):
        old = self.mem("head")
        rev = self.save("Next, ship.")["revision"]
        requests = [call("memory_handoff", root="/private-folder"),
                    call("memory_search", revision=old, query="ship"),
                    call("memory_search", revision=rev, query="ship", project="boreal"),
                    call("memory_plan", revision=rev, page=True),
                    call("memory_draft", revision=rev, notes=["Email x@example.org"]),
                    call("memory_draft", revision=old, notes=["Next, publish."])]
        results = self.exchange(INIT, READY, *requests, drafts=True)[1:]
        for item in results:
            self.assertTrue(item["result"]["isError"])
        for denied in ("private-folder", "boreal", "example.org", "publish", "ship"):
            self.assertNotIn(denied, json.dumps(results))
        self.assertEqual(self.mem("head"), rev)

    def test_sensitive_and_dirty_exports_are_refused(self):
        self.mem("add", "--kind", "decision", "--about", "atlas", "--source", "user",
                 "--text", "Contact x@example.org about shipping.")
        with self.assertRaises(Refusal):
            self.open().turn("/handoff")
        replies = self.exchange(INIT, READY, call("memory_handoff"),
                                call("memory_search", revision=self.mem("head"), query="shipping"))
        self.assertTrue(all(r["result"]["isError"] for r in replies[1:]))
        self.assertNotIn("example.org", json.dumps(replies))
        (self.root / "inbox.md").write_text("dirty")
        with self.assertRaisesRegex(Refusal, "uncommitted"):
            handoff.snapshot(self.root, "atlas", "work")

    def test_bad_frames_are_isolated_and_notifications_have_no_reply(self):
        replies = self.exchange("not-json", "x" * 70000, '{"id":1,"id":2}', "NaN", "[]",
                                {"jsonrpc": "2.0", "method": "ping", "id": True},
                                {"jsonrpc": "2.0", "method": "notifications/ignored"},
                                rpc("invalid"), rpc("ping"))
        self.assertEqual([r["error"]["code"] for r in replies[:-1]],
                         [-32700] * 4 + [-32600, -32600, -32601])
        self.assertEqual(replies[-1]["result"], {})
