"""Calls to Anthropic, OpenAI, and the Cursor Cloud Agents API."""

from __future__ import annotations

import re
from typing import Callable
from urllib.parse import quote

from ninefold.errors import NinefoldError
from ninefold.http_json import request_json
from ninefold.redact import redact

Transport = Callable[[str, str, dict[str, str], dict | None, float], tuple[int, object]]

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
OPENAI_URL = "https://api.openai.com/v1/responses"
CURSOR_AGENTS_URL = "https://api.cursor.com/v1/agents"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_OPENAI_MODEL = "gpt-6-astra"
MAX_MESSAGE = 100_000
AGENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,120}$")
GITHUB_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
ALLOWED_REPO_HOSTS = {"github.com", "gitlab.com", "bitbucket.org"}


def require_message(message: object) -> str:
    if not isinstance(message, str) or not message.strip():
        raise NinefoldError(400, "message is required")
    if len(message) > MAX_MESSAGE:
        raise NinefoldError(400, "message is too long")
    return message


def normalize_repo(repo: object) -> str:
    if not isinstance(repo, str) or not repo.strip():
        raise NinefoldError(400, "repo is required")
    text = repo.strip()
    if text.endswith(".git"):
        text = text[:-4]
    if "://" not in text:
        if not GITHUB_REPO.fullmatch(text):
            raise NinefoldError(400, "repo must be owner/name or an https URL on github.com, gitlab.com, or bitbucket.org")
        return f"https://github.com/{text}"
    if not text.startswith("https://"):
        raise NinefoldError(400, "repo must be an https URL")
    host_and_path = text[len("https://"):]
    host, _, path = host_and_path.partition("/")
    host = host.lower().split(":", 1)[0]
    parts = [part for part in path.split("/") if part]
    if host not in ALLOWED_REPO_HOSTS or len(parts) < 2:
        raise NinefoldError(400, "repo must be an https URL on github.com, gitlab.com, or bitbucket.org")
    if any(part in {".", ".."} for part in parts):
        raise NinefoldError(400, "repo path is not valid")
    return f"https://{host}/{'/'.join(parts[:2])}"


def require_agent_id(agent_id: object) -> str:
    if not isinstance(agent_id, str) or not AGENT_ID.fullmatch(agent_id):
        raise NinefoldError(400, "id is not a valid agent id")
    return agent_id


class Vendors:
    def __init__(self, env: dict[str, str], transport: Transport | None = None):
        self.env = env
        self.transport = transport or request_json
        self._secrets = [env.get(name, "") for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CURSOR_API_KEY", "NINEFOLD_BEARER_TOKEN")]

    def _call(self, method: str, url: str, headers: dict[str, str], body: dict | None, timeout: float) -> tuple[int, object]:
        try:
            return self.transport(method, url, headers, body, timeout)
        except (ConnectionError, TimeoutError, OSError):
            raise NinefoldError(502, "the vendor could not be reached") from None

    def _missing(self, name: str) -> str:
        value = self.env.get(name, "").strip()
        if not value:
            raise NinefoldError(503, f"{name} is not set")
        return value

    def _vendor(self, status: int, payload: object, ok: range = range(200, 300)) -> dict:
        if status not in ok or not isinstance(payload, dict):
            message = "the vendor request failed"
            if isinstance(payload, dict):
                error = payload.get("error")
                if isinstance(error, dict) and isinstance(error.get("message"), str):
                    message = error["message"]
                elif isinstance(error, str):
                    message = error
                elif isinstance(payload.get("message"), str):
                    message = payload["message"]
            elif isinstance(payload, str) and payload:
                message = payload
            raise NinefoldError(502, redact(message, self._secrets)[:500])
        return payload

    def send_to_claude(self, message: str) -> str:
        key = self._missing("ANTHROPIC_API_KEY")
        model = self.env.get("ANTHROPIC_MODEL", "").strip() or DEFAULT_ANTHROPIC_MODEL
        status, payload = self._call(
            "POST",
            ANTHROPIC_URL,
            {
                "content-type": "application/json",
                "x-api-key": key,
                "anthropic-version": "2026-10-21",
            },
            {
                "model": model,
                "max_tokens": 4096,
                "messages": [{"role": "user", "content": message}],
            },
            90,
        )
        body = self._vendor(status, payload)
        parts: list[str] = []
        for block in body.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
        if not parts:
            raise NinefoldError(502, "Claude returned no text")
        return redact("".join(parts), self._secrets)

    def send_to_chatgpt(self, message: str) -> str:
        key = self._missing("OPENAI_API_KEY")
        model = self.env.get("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL
        status, payload = self._call(
            "POST",
            OPENAI_URL,
            {"content-type": "application/json", "authorization": f"Bearer {key}"},
            {"model": model, "input": message},
            90,
        )
        body = self._vendor(status, payload)
        if isinstance(body.get("output_text"), str) and body["output_text"]:
            return redact(body["output_text"], self._secrets)
        parts: list[str] = []
        for item in body.get("output") or []:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            for block in item.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "output_text" and isinstance(block.get("text"), str):
                    parts.append(block["text"])
        if not parts:
            raise NinefoldError(502, "ChatGPT returned no text")
        return redact("".join(parts), self._secrets)

    def send_to_cursor(self, message: str, repo: str) -> dict:
        key = self._missing("CURSOR_API_KEY")
        status, payload = self._call(
            "POST",
            CURSOR_AGENTS_URL,
            {"content-type": "application/json", "authorization": f"Bearer {key}"},
            {
                "prompt": {"text": message},
                "repos": [{"url": repo}],
                "autoCreatePR": False,
            },
            60,
        )
        body = self._vendor(status, payload)
        agent = body.get("agent") if isinstance(body.get("agent"), dict) else {}
        run = body.get("run") if isinstance(body.get("run"), dict) else {}
        agent_id = agent.get("id")
        if not isinstance(agent_id, str) or not agent_id:
            raise NinefoldError(502, "Cursor did not return an agent id")
        return {
            "id": agent_id,
            "runId": run.get("id"),
            "status": agent.get("status"),
            "url": agent.get("url"),
        }

    def read_reply(self, agent_id: str) -> dict:
        key = self._missing("CURSOR_API_KEY")
        headers = {"authorization": f"Bearer {key}"}
        encoded = quote(agent_id, safe="")
        status, payload = self._call("GET", f"{CURSOR_AGENTS_URL}/{encoded}", headers, None, 30)
        agent = self._vendor(status, payload)
        status, payload = self._call("GET", f"{CURSOR_AGENTS_URL}/{encoded}/runs?limit=20", headers, None, 30)
        listing = self._vendor(status, payload)
        items = listing.get("items") if isinstance(listing.get("items"), list) else []
        transcript = []
        for item in reversed(items):
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            run_id = quote(item["id"], safe="")
            run_status, run_payload = self._call(
                "GET",
                f"{CURSOR_AGENTS_URL}/{encoded}/runs/{run_id}",
                headers,
                None,
                30,
            )
            run = self._vendor(run_status, run_payload)
            text = run.get("result") if isinstance(run.get("result"), str) else ""
            transcript.append({"runId": run.get("id"), "status": run.get("status"), "text": redact(text, self._secrets)})
        latest = transcript[-1] if transcript else None
        return {
            "id": agent.get("id") or agent_id,
            "status": agent.get("status"),
            "url": agent.get("url"),
            "latestRunId": agent.get("latestRunId"),
            "latestRun": latest,
            "transcript": transcript,
        }
