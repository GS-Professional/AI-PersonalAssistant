"""Protocol fixtures and a loopback model. No cloud accounts, vaults or live API traffic."""
import http.server
import json
import os
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

import test_agent
import providers as p


ANSWER = {"action": "answer", "ids": []}
PACKET = {"question": "Where were we?", "lookups_left": 3, "observations": []}


def chat(content, reason="stop", **extra):
    return {"choices": [{"finish_reason": reason, "message": {
        "role": "assistant", "content": content, **extra}}]}


def wire(body):
    return json.dumps(body).encode()


class AdapterTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("providers.send")
    def test_wire_formats_and_authentication(self, send):
        content = json.dumps(ANSWER)
        fixtures = {
            "chat": chat(content, reasoning_content="ignored"),
            "responses": {"status": "completed", "output": [
                {"type": "reasoning"}, {"type": "message", "role": "assistant",
                                        "content": [{"type": "output_text", "text": content}]}]},
            "messages": {"role": "assistant", "stop_reason": "end_turn", "content": [
                {"type": "thinking"}, {"type": "text", "text": content}]},
            "generate": {"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
                {"thought": True, "text": "ignored"}, {"text": content}]}}]},
        }
        expected = {
            "openai": ("api.openai.com/v1/responses", "OPENAI_API_KEY"),
            "anthropic": ("api.anthropic.com/v1/messages", "ANTHROPIC_API_KEY"),
            "gemini": ("generativelanguage.googleapis.com/v1beta/models/demo:generateContent", "GEMINI_API_KEY"),
            "deepseek": ("api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
            "zai": ("api.z.ai/api/paas/v4/chat/completions", "ZAI_API_KEY"),
            "ollama": ("127.0.0.1:11434/v1/chat/completions", ""),
            "compatible": ("fixture.invalid/chat/completions", "MEMORY_COMPATIBLE_API_KEY"),
        }
        for _, env in expected.values():
            if env:
                os.environ[env] = "fictional-" + env
        for name, (dest, env) in expected.items():
            with self.subTest(provider=name):
                url = ("http://" if name == "ollama" else "https://") + dest
                model = p.Provider(name, "demo", endpoint=url if name == "compatible" else None, timeout=9)
                send.return_value = wire(fixtures[model.service.protocol])
                self.assertEqual(model.plan({**PACKET, "notes": "hidden"}), ANSWER)
                target, headers, raw, timeout = send.call_args.args
                self.assertEqual((target, timeout), (url, 9))
                self.assertNotIn(b"fictional-", raw)
                body = json.loads(raw)
                if name == "gemini":
                    self.assertEqual(headers["x-goog-api-key"], os.environ[env])
                    self.assertNotIn("Authorization", headers)
                    self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")
                    payload = body["contents"][0]["parts"][0]["text"]
                else:
                    self.assertEqual(body["model"], "demo")
                    if env:
                        self.assertEqual(headers["Authorization"], "Bearer " + os.environ[env])
                    else:
                        self.assertNotIn("Authorization", headers)
                    if name == "openai":
                        self.assertIs(body["store"], False)
                        payload = body["input"]
                    else:
                        payload = body["messages"][-1]["content"]
                    if name == "anthropic":
                        self.assertEqual(headers["anthropic-version"], "2026-10-21")
                        self.assertEqual(body["system"][0]["text"], p.PLAN)
                self.assertEqual(json.loads(payload), PACKET)
        self.assertEqual(send.call_count, len(expected))

    @patch.dict(os.environ, {"OPENAI_API_KEY": "fake"}, clear=True)
    @patch("providers.send")
    def test_credentials_and_endpoints_are_not_interchangeable(self, send):
        for url in (None, "ftp://host/path", "http://fixture.invalid/path", "http://localhost/path",
                    "https://me:fake@host/path", "https://host/path?x=1", "https://host/path#f",
                    "https://host:0/path", "https://host\n/path", "https://host:bad/path"):
            with self.subTest(url=url), self.assertRaises(p.ProviderError):
                p.Provider("compatible", "demo", endpoint=url)
        for opts in ({"timeout": 121}, {"timeout": 0}, {"endpoint": "https://fixture.invalid/path"}):
            with self.assertRaises(p.ProviderError):
                p.Provider("openai", "demo", **opts)
        with self.assertRaises(p.ProviderError):
            p.Provider("gemini", "models/demo")
        for name in ("gemini", "anthropic", "zai", "deepseek"):
            with self.assertRaisesRegex(p.ProviderError, "Missing"):
                p.Provider(name, "demo").plan(PACKET)
        os.environ["OPENAI_API_KEY"] = "invalid\nkey"
        with self.assertRaises(p.ProviderError):
            p.Provider("openai", "demo").plan(PACKET)
        send.assert_not_called()
        send.return_value = wire(chat(json.dumps(ANSWER)))
        p.Provider("compatible", "demo", endpoint="http://[::1]/chat").plan(PACKET)
        self.assertNotIn("Authorization", send.call_args.args[1])

    @patch("providers.send")
    def test_sensitive_or_oversized_packets_stop_locally(self, send):
        model = p.Provider("ollama", "demo")
        for text in ("a@b.invalid", "first.last+mail@sub.example.invalid", "password=example",
                     "Bearer example-example", "a" * p.MAX_REQUEST):
            with self.assertRaises(p.ProviderError):
                model.classify({"excerpts": {"r1": text}})
            row = {"id": "m_abc123", "confidence": "low", "updated": "2026-01-01", "excerpt": text}
            with self.assertRaises(p.ProviderError):
                model.plan({**PACKET, "observations": [{"evidence": [row]}]})
        with self.assertRaisesRegex(p.ProviderError, "request too large"):
            model.classify({"excerpts": {str(i): "字" * 1000 for i in range(24)}})
        send.assert_not_called()

    @patch("providers.send")
    def test_incomplete_unsafe_and_malformed_responses(self, send):
        model = p.Provider("ollama", "demo")
        answer = json.dumps(ANSWER)
        for raw in (b"private error body", b"\xff", b"[]", b'{"x":1,"x":2}', wire(chat(answer, "length")),
                    wire(chat(answer, tool_calls=[{"type": "function"}])), wire(chat(answer, refusal="no")),
                    wire(chat('{"action":"save","action":"answer","ids":[]}')), wire(chat('{"x":NaN}')),
                    wire(chat('{"x":"\\ud800"}')), wire(chat("private error body")), wire(chat(None)),
                    wire(chat("[]")), wire({"choices": [None]}), wire({"error": "private error body"})):
            send.return_value = raw
            with self.assertRaises(p.ProviderError) as exc:
                model.plan(PACKET)
            self.assertNotIn("private", str(exc.exception))
        for result in ({"labels": [], "approve": True}, {"labels": {}}, ANSWER):
            send.return_value = wire(chat(json.dumps(result)))
            with self.assertRaises(p.ProviderError):
                model.classify({"excerpts": {"r1": "A line."}})
        for protocol, result in (("responses", {"status": "incomplete"}),
                                 ("messages", {"role": "assistant", "stop_reason": "tool_use"}),
                                 ("generate", {"promptFeedback": {"blockReason": "SAFETY"}})):
            with self.assertRaises(p.ProviderError):
                p.text_result(protocol, result)

    @patch("providers.http.client.HTTPSConnection")
    def test_timeout_does_not_retry_or_echo(self, connection):
        connection.return_value.request.side_effect = TimeoutError("private")
        with self.assertRaisesRegex(p.ProviderError, "^Model request timed out$"):
            p.send("https://fixture.invalid/path", {}, b"{}", 2)
        connection.assert_called_once()
        connection.return_value.close.assert_called_once()


class LoopbackTests(unittest.TestCase):
    mem = test_agent.SessionTests.mem
    open = test_agent.SessionTests.open
    save = test_agent.SessionTests.save

    def setUp(self):
        test_agent.SessionTests.setUp(self)
        self.key = self.save("We chose CSV for exports.")["records"][0]
        self.requests = []
        self.status = 200
        self.override = None
        fixture = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                data = json.loads(body["messages"][-1]["content"])
                fixture.requests.append((self.path, self.headers.get("Authorization"), data))
                if fixture.override is not None:
                    raw = fixture.override
                elif "excerpts" in data:
                    ref = next(iter(data["excerpts"]))
                    raw = wire(chat(json.dumps({"labels": [{"ref": ref, "type": "fact", "title": "reader"}]})))
                elif data["observations"]:
                    raw = wire(chat(json.dumps({"action": "answer", "ids": [fixture.key]})))
                else:
                    raw = wire(chat(json.dumps({"action": "lookup", "mode": "search", "query": "exports"})))
                self.send_response(fixture.status)
                self.send_header("Content-Length", str(len(raw)))
                if fixture.status == 307:
                    self.send_header("Location", "/private")
                self.end_headers()
                self.wfile.write(raw)

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/chat"

    def cli(self, lines, role=None, extra=(), code=0):
        args = [sys.executable, test_agent.SOURCE / "agent.py", "--root", self.root,
                "--context", "work", "--project", "atlas"]
        if role:
            args += ["--provider", "compatible", "--use-for", role, "--endpoint", self.url, "--model", "demo"]
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env["MEMORY_COMPATIBLE_API_KEY"] = "fixture-only"
        run = subprocess.run([*args, *extra], input=lines, capture_output=True, text=True, env=env, timeout=15)
        self.assertEqual(run.returncode, code, run.stderr)
        return [json.loads(line) for line in run.stdout.splitlines()]

    def test_full_session_and_local_override(self):
        self.mem("--context", "work", "add", "--kind", "preference", "--about", "self",
                 "--source", "user", "--text", "Private work profile.")
        self.mem("add", "--kind", "decision", "--about", "boreal", "--source", "user",
                 "--text", "Another project.")
        rev = self.mem("head")
        rows = self.cli("/preferences\n/tasks\n/resume\n/search exports\n/history CSV\n/questions\n"
                        "/note password=sample\n/note The reader accepts UTF-8.\nWhy did we choose CSV?\n"
                        "/review\n/save\n/local\ncontinue\n/notes\n/quit\n", "both")
        self.assertEqual(rows[0]["use_for"], ["planner", "classifier"])
        self.assertIn(self.key, rows[9]["answer"])
        self.assertEqual(rows[10]["changes"][0]["after"]["title"], "reader")
        self.assertEqual(rows[11]["status"], "refused")
        self.assertEqual(rows[12]["status"], "local")
        self.assertIn(self.key, rows[13]["answer"])
        self.assertEqual(rows[14]["notes"], ["The reader accepts UTF-8."])
        self.assertEqual(rows[-1]["unsaved"], 1)
        self.assertEqual(rev, self.mem("head"))
        self.assertEqual(len(self.requests), 3)
        for path, auth, packet in self.requests:
            self.assertEqual((path, auth), ("/chat", "Bearer fixture-only"))
            for forbidden in (str(self.root), "Private work", "Another project", "password", rev, "source_ref"):
                self.assertNotIn(forbidden, json.dumps(packet))
        first, second, third = [r[2] for r in self.requests]
        self.assertEqual(first["observations"], [])
        self.assertNotIn("UTF-8", json.dumps(second))
        self.assertEqual(second["observations"][0]["evidence"][0]["id"], self.key)
        self.assertEqual(set(third), {"excerpts"})
        self.assertEqual(list(third["excerpts"].values()), ["The reader accepts UTF-8."])

    def test_roles_are_explicit_and_independent(self):
        for role, count in ((None, 0), ("planner", 2), ("classifier", 1)):
            with self.subTest(role=role):
                self.requests.clear()
                rows = self.cli("continue\n/note The reader accepts UTF-8.\n/review\n/quit\n", role)
                self.assertEqual(len(self.requests), count)
                self.assertEqual(rows[0]["provider"], "compatible" if role else "offline")
                self.assertEqual(rows[3]["status"], "preview" if role == "classifier" else "no_changes")
        self.requests.clear()
        for extra in (("--provider", "ollama", "--model", "test"), ("--model", "test"),
                      ("--use-for", "both"), ("--timeout", "10")):
            self.cli("continue\n", extra=extra, code=2)
        self.assertFalse(self.requests)

    def test_provider_failure_keeps_staged_notes_for_local_review(self):
        rev = self.mem("head")
        for self.status in (307, 429, 200):
            self.requests.clear()
            self.override = b"private failure" if self.status != 200 else b"x" * (p.MAX_RESPONSE + 1)
            rows = self.cli("/note Next, collect data.\n/review\n/local\n/review\n/quit\n", "classifier")
            self.assertEqual(rows[2]["status"], "refused")
            self.assertNotIn("private failure", str(rows))
            self.assertEqual(rows[4]["status"], "preview")
            self.assertEqual(len(self.requests), 1)
        self.assertEqual(rev, self.mem("head"))

    @patch.dict(os.environ, {"MEMORY_COMPATIBLE_API_KEY": "fixture-only"})
    def test_approval_uses_local_preview_without_another_model_call(self):
        model = p.Provider("compatible", "demo", endpoint=self.url)
        session = self.open(classifier=model.classify)
        session.note("The reader accepts UTF-8.")
        preview = session.review()
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(self.mem("head"), session.revision)
        saved = session.confirm(lambda current: current["changes"] == preview["changes"])
        self.assertEqual(saved["revision"], self.mem("head"))
        self.assertIn("The reader accepts UTF-8.", self.open().turn("/search reader")["answer"])
        session.note("The reader accepts ASCII.")
        session.review()
        session.turn("/local")
        with self.assertRaisesRegex(p.engine.Refusal, "Review"):
            session.confirm(lambda _: self.fail("Old preview survived /local"))
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.mem("head"), saved["revision"])

    def test_model_cannot_write_or_choose_unobserved_ids(self):
        rev = self.mem("head")
        for value in ({"action": "save"}, {"action": "answer", "ids": [self.key]},
                      {"labels": [{"ref": "invented", "type": "fact", "title": "reader"}]}):
            self.override = wire(chat(json.dumps(value)))
            rows = self.cli("continue\n/note The reader accepts UTF-8.\n/review\n/quit\n", "both")
            self.assertEqual([rows[1]["status"], rows[3]["status"]], ["refused", "refused"])
        self.assertEqual(rev, self.mem("head"))
