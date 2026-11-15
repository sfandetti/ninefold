"""Local HTTP server. cloudflared publishes it. Nothing here listens on the public internet."""

from __future__ import annotations

import hmac
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from matrix_connector.errors import MatrixError
from matrix_connector.mcp import handle_mcp
from matrix_connector.service import MatrixService

MAX_BODY = 1_000_000
ROUTES = {
    "/send_to_claude": ("message",),
    "/send_to_chatgpt": ("message",),
    "/send_to_cursor": ("message", "repo"),
    "/read_reply": ("id",),
}


def token_matches(presented: str, expected: str) -> bool:
    return hmac.compare_digest(
        hashlib.sha256(presented.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


class ConnectorHandler(BaseHTTPRequestHandler):
    service: MatrixService
    bearer: str
    server_version = "matrix-connector"

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_POST(self) -> None:
        self._route()

    def do_GET(self) -> None:
        try:
            self._check_auth()
        except MatrixError as exc:
            self._send(exc.status, {"error": exc.message})
            return
        if self.path.split("?", 1)[0] == "/mcp":
            self._send(405, {"error": "MCP uses POST"})
            return
        self._send(404, {"error": "not found"})

    def _route(self) -> None:
        try:
            self._check_auth()
            path = self.path.split("?", 1)[0]
            body = self._read_json()
            if path == "/mcp":
                protocol = self.headers.get("MCP-Protocol-Version")
                status, payload = handle_mcp(self.service, body, protocol)
                if payload is None:
                    self.send_response(status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send(status, payload)
                return
            if path not in ROUTES:
                raise MatrixError(404, "not found")
            if not isinstance(body, dict):
                raise MatrixError(400, "JSON object required")
            result = self.service.call(path[1:], {key: body.get(key) for key in ROUTES[path]})
            if path in {"/send_to_cursor", "/read_reply"}:
                self._send(200, json.loads(result))
            else:
                self._send(200, {"text": result})
        except MatrixError as exc:
            self._send(exc.status, {"error": exc.message})
        except Exception:
            self._send(500, {"error": "internal error"})

    def _check_auth(self) -> None:
        if not self.bearer:
            raise MatrixError(503, "MATRIX_BEARER_TOKEN is not set")
        header = self.headers.get("Authorization", "")
        presented = header[7:] if header.startswith("Bearer ") else ""
        if not presented or not token_matches(presented, self.bearer):
            raise MatrixError(401, "unauthorized")

    def _read_json(self) -> object:
        length = int(self.headers.get("Content-Length") or "0")
        if length < 0 or length > MAX_BODY:
            raise MatrixError(400, "body is too large")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MatrixError(400, "body is not JSON") from exc

    def _send(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)


def make_server(host: str, port: int, service: MatrixService, bearer: str) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (ConnectorHandler,), {"service": service, "bearer": bearer})
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.daemon_threads = True
    return httpd
