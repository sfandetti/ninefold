"""The four operations, shared by plain HTTP and MCP."""

from __future__ import annotations

import json

from matrix_connector.vendors import Vendors, require_agent_id, require_message, normalize_repo


class MatrixService:
    def __init__(self, vendors: Vendors):
        self.vendors = vendors

    def send_to_claude(self, message: object) -> str:
        return self.vendors.send_to_claude(require_message(message))

    def send_to_chatgpt(self, message: object) -> str:
        return self.vendors.send_to_chatgpt(require_message(message))

    def send_to_cursor(self, message: object, repo: object) -> dict:
        return self.vendors.send_to_cursor(require_message(message), normalize_repo(repo))

    def read_reply(self, agent_id: object) -> dict:
        return self.vendors.read_reply(require_agent_id(agent_id))

    def call(self, name: str, arguments: dict) -> str:
        if name == "send_to_claude":
            return self.send_to_claude(arguments.get("message"))
        if name == "send_to_chatgpt":
            return self.send_to_chatgpt(arguments.get("message"))
        if name == "send_to_cursor":
            result = self.send_to_cursor(arguments.get("message"), arguments.get("repo"))
            return json.dumps(result)
        if name == "read_reply":
            return json.dumps(self.read_reply(arguments.get("id")))
        raise KeyError(name)


TOOLS = [
    {
        "name": "send_to_claude",
        "description": "Send one message to Claude and return the reply text.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
            "additionalProperties": False,
        },
    },
    {
        "name": "send_to_chatgpt",
        "description": "Send one message to ChatGPT and return the reply text.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
            "additionalProperties": False,
        },
    },
    {
        "name": "send_to_cursor",
        "description": "Launch a Cursor cloud agent on a repository. Returns the agent id. This is a long job, not a chat reply.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
                "repo": {"type": "string", "description": "owner/name or an https repository URL"},
            },
            "required": ["message", "repo"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_reply",
        "description": "Read a Cursor agent's status and the text of finished runs. A run that is still going has empty text until it finishes.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string", "description": "Agent id returned by send_to_cursor"}},
            "required": ["id"],
            "additionalProperties": False,
        },
    },
]
