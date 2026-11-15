"""Remote MCP over Streamable HTTP, one JSON response per POST."""

from __future__ import annotations

from matrix_connector import __version__
from matrix_connector.errors import MatrixError
from matrix_connector.service import TOOLS, MatrixService

PROTOCOL = "2025-06-18"
ACCEPTED_PROTOCOLS = {PROTOCOL, "2025-03-26"}


def handle_mcp(service: MatrixService, message: object, protocol: str | None) -> tuple[int, dict | None]:
    if protocol and protocol not in ACCEPTED_PROTOCOLS:
        raise MatrixError(400, "unsupported MCP protocol version")
    if not isinstance(message, dict):
        raise MatrixError(400, "MCP body must be a JSON object")
    method = message.get("method")
    request_id = message.get("id")
    if request_id is None and isinstance(method, str):
        return 202, None
    if not isinstance(method, str):
        return 200, _error(request_id, -32600, "invalid request")
    try:
        result = _dispatch(service, method, message.get("params"))
    except MatrixError as exc:
        return 200, {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": exc.message}], "isError": True},
        }
    except KeyError:
        return 200, _error(request_id, -32601, "method not found")
    return 200, {"jsonrpc": "2.0", "id": request_id, "result": result}


def _dispatch(service: MatrixService, method: str, params: object) -> dict:
    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "matrix-connector", "version": __version__},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        if not isinstance(params, dict):
            raise MatrixError(400, "tools/call params are required")
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise MatrixError(400, "tools/call needs a tool name and arguments")
        try:
            text = service.call(name, arguments)
        except KeyError:
            raise MatrixError(400, f"unknown tool {name}") from None
        return {"content": [{"type": "text", "text": text}], "isError": False}
    raise KeyError(method)


def _error(request_id: object, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
