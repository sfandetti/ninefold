"""The smoke script prints pass or fail and never the vendor keys."""

from __future__ import annotations

import importlib.util
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path


def load_smoke():
    path = Path(__file__).resolve().parents[1] / "scripts" / "smoke_test"
    loader = SourceFileLoader("ninefold_smoke", str(path))
    spec = importlib.util.spec_from_loader("ninefold_smoke", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class SmokeReportTest(unittest.TestCase):
    def setUp(self):
        self.smoke = load_smoke()

    def test_missing_keys_name_the_variable_only(self):
        lines = self.smoke.report({}, lambda path, body: (_ for _ in ()).throw(AssertionError("should not call")))
        self.assertEqual(
            lines,
            [
                "claude fail: ANTHROPIC_API_KEY is not set",
                "chatgpt fail: OPENAI_API_KEY is not set",
                "cursor fail: CURSOR_API_KEY is not set",
            ],
        )

    def test_pass_lines_hide_replies_and_keys(self):
        secret = "sk-live-smoke-secret-value"
        env = {
            "ANTHROPIC_API_KEY": secret,
            "OPENAI_API_KEY": secret,
            "CURSOR_API_KEY": secret,
        }

        def post(path, body):
            self.assertNotIn(secret, str(body))
            if path == "/send_to_cursor":
                return 200, {"id": "bc-smoke", "text": f"leaked {secret}"}
            return 200, {"text": f"pong and {secret}"}

        lines = self.smoke.report(env, post)
        self.assertEqual(lines, ["claude pass", "chatgpt pass", "cursor pass"])
        self.assertNotIn(secret, "\n".join(lines))

    def test_vendor_error_redacts_the_key(self):
        secret = "sk-live-smoke-secret-value"
        line = self.smoke.judge("claude", 502, {"error": f"rejected {secret}"}, [secret])
        self.assertEqual(line, "claude fail: rejected [redacted]")
        self.assertNotIn(secret, line)


if __name__ == "__main__":
    unittest.main()
