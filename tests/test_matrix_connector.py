"""The connector is tested with a fake vendor transport. No live API keys."""

from __future__ import annotations

import json
import os
import threading
import unittest
import urllib.error
import urllib.request

from matrix_connector.server import make_server
from matrix_connector.service import MatrixService
from matrix_connector.vendors import Vendors


BEARER = "test-bearer-token"
CLAUDE_KEY = "sk-ant-test-value-1234"
OPENAI_KEY = "sk-openai-test-value-1234"
CURSOR_KEY = "cursor-test-value-1234"


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.handler = self.default

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, body))
        return self.handler(method, url, headers, body, timeout)

    def default(self, method, url, headers, body, timeout):
        if url.endswith("/v1/messages"):
            return 200, {"content": [{"type": "text", "text": "claude says hello"}]}
        if url.endswith("/v1/responses"):
            return 200, {"output": [{"type": "message", "content": [{"type": "output_text", "text": "chatgpt says hello"}]}]}
        if url.endswith("/v1/agents") and method == "POST":
            return 200, {
                "agent": {"id": "bc-abc", "status": "ACTIVE", "url": "https://cursor.com/agents/bc-abc"},
                "run": {"id": "run-abc", "status": "CREATING"},
            }
        if url.endswith("/runs/run-1"):
            return 200, {"id": "run-1", "status": "FINISHED", "result": "done with the readme"}
        if "/runs" in url:
            return 200, {"items": [{"id": "run-1", "status": "FINISHED"}]}
        if "/v1/agents/bc-abc" in url:
            return 200, {"id": "bc-abc", "status": "IDLE", "url": "https://cursor.com/agents/bc-abc", "latestRunId": "run-1"}
        return 500, {"error": {"message": "unexpected " + url}}


class ConnectorTest(unittest.TestCase):
    def setUp(self):
        self.transport = FakeTransport()
        env = {
            "ANTHROPIC_API_KEY": CLAUDE_KEY,
            "OPENAI_API_KEY": OPENAI_KEY,
            "CURSOR_API_KEY": CURSOR_KEY,
            "MATRIX_BEARER_TOKEN": BEARER,
        }
        self.service = MatrixService(Vendors(env, self.transport))
        self.httpd = make_server("127.0.0.1", 0, self.service, BEARER)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)

    def request(self, path, payload=None, bearer=BEARER, protocol=None):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        if bearer is not None:
            headers["Authorization"] = f"Bearer {bearer}"
        if protocol:
            headers["MCP-Protocol-Version"] = protocol
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method="POST" if data is not None or path else "POST")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                raw = response.read().decode()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode()
            return exc.code, json.loads(raw) if raw else None

    def test_claude_and_chatgpt_return_text(self):
        status, body = self.request("/send_to_claude", {"message": "hi"})
        self.assertEqual(status, 200)
        self.assertEqual(body["text"], "claude says hello")
        self.assertNotIn(CLAUDE_KEY, json.dumps(body))
        status, body = self.request("/send_to_chatgpt", {"message": "hi"})
        self.assertEqual(body["text"], "chatgpt says hello")
        sent = self.transport.calls[0]
        self.assertEqual(sent[2]["x-api-key"], CLAUDE_KEY)
        self.assertEqual(sent[3]["model"], "claude-sonnet-5-5")

    def test_cursor_launch_returns_id_and_does_not_open_a_pr(self):
        status, body = self.request("/send_to_cursor", {"message": "add a note", "repo": "sfandetti/example"})
        self.assertEqual(status, 200)
        self.assertEqual(body["id"], "bc-abc")
        self.assertEqual(body["runId"], "run-abc")
        posted = self.transport.calls[-1][3]
        self.assertEqual(posted["repos"][0]["url"], "https://github.com/sfandetti/example")
        self.assertFalse(posted["autoCreatePR"])

    def test_read_reply_returns_status_and_finished_text(self):
        status, body = self.request("/read_reply", {"id": "bc-abc"})
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "IDLE")
        self.assertEqual(body["transcript"][0]["text"], "done with the readme")
        self.assertEqual(body["latestRun"]["status"], "FINISHED")

    def test_auth_and_missing_vendor_key(self):
        status, body = self.request("/send_to_claude", {"message": "hi"}, bearer="nope")
        self.assertEqual(status, 401)
        self.assertNotIn(CLAUDE_KEY, json.dumps(body))
        bare = Vendors({"MATRIX_BEARER_TOKEN": BEARER}, self.transport)
        server = make_server("127.0.0.1", 0, MatrixService(bare), BEARER)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/send_to_claude"
            request = urllib.request.Request(url, data=b'{"message":"hi"}', headers={"Authorization": f"Bearer {BEARER}", "Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(caught.exception.code, 503)
            payload = json.loads(caught.exception.read().decode())
            self.assertEqual(payload["error"], "ANTHROPIC_API_KEY is not set")
        finally:
            server.shutdown()
            thread.join(timeout=3)

    def test_rejects_bad_repo_and_bad_id(self):
        status, body = self.request("/send_to_cursor", {"message": "hi", "repo": "http://evil.example/repo"})
        self.assertEqual(status, 400)
        status, body = self.request("/read_reply", {"id": "../etc/passwd"})
        self.assertEqual(status, 400)
        self.assertEqual(self.transport.calls, [])

    def test_mcp_lists_tools_and_calls_claude(self):
        status, body = self.request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, protocol="2025-06-18")
        self.assertEqual(body["result"]["serverInfo"]["name"], "matrix-connector")
        self.assertEqual(body["result"]["protocolVersion"], "2025-06-18")
        status, body = self.request("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [tool["name"] for tool in body["result"]["tools"]]
        self.assertEqual(names, ["send_to_claude", "send_to_chatgpt", "send_to_cursor", "read_reply"])
        status, body = self.request("/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "send_to_claude", "arguments": {"message": "hi"}}})
        self.assertEqual(body["result"]["content"][0]["text"], "claude says hello")
        self.assertFalse(body["result"]["isError"])

    def test_mcp_requires_bearer_and_hides_vendor_errors(self):
        status, body = self.request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, bearer=None)
        self.assertEqual(status, 401)
        self.transport.handler = lambda *args: (401, {"error": {"message": f"bad key {CLAUDE_KEY}"}})
        status, body = self.request("/mcp", {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "send_to_claude", "arguments": {"message": "hi"}}})
        text = body["result"]["content"][0]["text"]
        self.assertNotIn(CLAUDE_KEY, text)
        self.assertIn("[redacted]", text)
        self.assertTrue(body["result"]["isError"])

    def test_unconfigured_bearer_refuses_everyone(self):
        server = make_server("127.0.0.1", 0, self.service, "")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/send_to_claude"
            request = urllib.request.Request(url, data=b'{"message":"hi"}', headers={"Authorization": f"Bearer {BEARER}"})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(caught.exception.code, 503)
        finally:
            server.shutdown()
            thread.join(timeout=3)

    def test_vendor_keys_are_not_required_to_import(self):
        self.assertNotIn("ANTHROPIC_API_KEY", os.environ)


if __name__ == "__main__":
    unittest.main()
