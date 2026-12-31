"""Legacy stdio MCP transport for single-tool backends."""

import json
import sys
from collections.abc import Callable
from typing import Any

Message = dict[str, Any]
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
NOT_FOUND = {"error": {"code": -32601, "message": "Method not found"}}


def tool_error(text: str) -> Message:
    return {"content": [{"type": "text", "text": text}], "isError": True}


class Server:
    def __init__(self, name: str, tool: Message, call: Callable[[Message], Message]):
        self.info = {"name": name, "version": "1"}
        self.tool = tool
        self.call = call

    def dispatch(self, method: str, params: Message) -> Message:
        if method == "initialize":
            version = params.get("protocolVersion")
            return {
                "result": {
                    "protocolVersion": version if version in VERSIONS else VERSIONS[0],
                    "capabilities": {"tools": {}},
                    "serverInfo": self.info,
                }
            }
        if method == "ping":
            return {"result": {}}
        if method == "tools/list":
            return {"result": {"tools": [self.tool]}}
        if method == "tools/call":
            if params.get("name") != self.tool["name"]:
                error = {
                    "code": -32602,
                    "message": f"Unknown tool: {params.get('name')}",
                }
                return {"error": error}
            return {"result": self.call(params.get("arguments") or {})}
        return NOT_FOUND

    def handle(self, line: bytes) -> Message | None:
        """Reply to one input line, None for a notification or a response."""
        # A bad line must not kill the server: 1mcp restarts it only a few times
        try:
            msg = json.loads(line)
        except ValueError as e:
            error = {"code": -32700, "message": f"Parse error: {e}"}
            return {"jsonrpc": "2.0", "id": None, "error": error}
        if not isinstance(msg, dict):
            error = {"code": -32600, "message": "Invalid request"}
            return {"jsonrpc": "2.0", "id": None, "error": error}
        method = msg.get("method")
        if method is None or "id" not in msg:
            return None
        try:
            reply = self.dispatch(method, msg.get("params") or {})
        except Exception as e:  # noqa: BLE001
            print(f"{self.info['name']}: {method} failed: {e!r}", file=sys.stderr)
            reply = {"error": {"code": -32603, "message": str(e)}}
        return {"jsonrpc": "2.0", "id": msg["id"], **reply}

    def main(self) -> None:
        out = sys.stdout.buffer
        for line in sys.stdin.buffer:
            if not line.strip():
                continue
            reply = self.handle(line)
            if reply is not None:
                out.write(json.dumps(reply).encode() + b"\n")
                out.flush()
