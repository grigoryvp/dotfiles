#!/usr/bin/env python3
"""Stdio MCP server with one tool that shows an image file in the agent chat.

It answers the server/discover probe with "method not found", so 1mcp talks
the legacy protocol to it and, for Claude Code, starts it anew for every
call: the server keeps no state and imports only the standard library.
"""

import base64
import json
import os
import stat
import sys
from typing import Any

Message = dict[str, Any]

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# 1mcp fails tool results over 4 MiB, and base64 adds a third
MAX_BYTES = 2_000_000
NOT_FOUND = {"error": {"code": -32601, "message": "Method not found"}}
SERVER_INFO = {"name": "image_preview", "version": "1"}
DESCRIPTION = (
    "Shows (displays) an image file to the user inline in this chat: a chart,"
    " plot, diagram or screenshot you have rendered. Images you load yourself"
    " reach only you, so call this whenever the user should see a picture;"
    " you see the image in the result too. Takes an absolute path (~ is"
    " expanded) to a PNG, JPEG, GIF or WebP file of up to 2 MB."
)
TOOL = {
    "name": "preview_image_in_terminal",
    "description": DESCRIPTION,
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Absolute path of the image file, ~ is expanded",
            }
        },
        "required": ["path"],
    },
    "annotations": {"readOnlyHint": True},
}


def log(text: str) -> None:
    print(f"image_preview: {text}", file=sys.stderr, flush=True)


def image_type(data: bytes) -> str | None:
    # By content: mimeType must describe the bytes, whatever the extension
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def tool_error(text: str) -> Message:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def preview_image_in_terminal(path: str) -> Message:
    """Tool result that shows the image at path to the user in the chat.

    Claude Code draws an image from an MCP tool result in the terminal,
    while an image the agent opens with Read reaches only the model. The
    agent calls this tool when the user should see a chart or diagram it
    has rendered.
    """
    path = os.path.expanduser(path)
    # The server runs in the working directory of 1mcp, not of the agent
    if not os.path.isabs(path):
        return tool_error(f"path must be absolute: {path}")
    try:
        # Opening a FIFO would block the server for every later call
        if not stat.S_ISREG(os.stat(path).st_mode):
            return tool_error(f"{path} is not a regular file")
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        return tool_error(str(e))
    if len(data) > MAX_BYTES:
        return tool_error(f"{path} is over {MAX_BYTES} bytes, save a smaller image")
    mime = image_type(data)
    if mime is None:
        return tool_error(f"{path} is not a PNG, JPEG, GIF or WebP image")
    return {
        "content": [
            {"type": "text", "text": f"{path} ({mime}, {len(data)} bytes)"},
            {
                "type": "image",
                "data": base64.b64encode(data).decode("ascii"),
                "mimeType": mime,
            },
        ]
    }


def call_tool(params: Message) -> Message:
    name = params.get("name")
    if name != TOOL["name"]:
        return {"error": {"code": -32602, "message": f"Unknown tool: {name}"}}
    path = (params.get("arguments") or {}).get("path")
    if not isinstance(path, str):
        return {"result": tool_error("path must be a string")}
    return {"result": preview_image_in_terminal(path)}


def dispatch(method: str, params: Message) -> Message:
    if method == "initialize":
        version = params.get("protocolVersion")
        return {
            "result": {
                "protocolVersion": version if version in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            }
        }
    if method == "ping":
        return {"result": {}}
    if method == "tools/list":
        return {"result": {"tools": [TOOL]}}
    if method == "tools/call":
        return call_tool(params)
    return NOT_FOUND


def handle(line: bytes) -> Message | None:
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
        reply = dispatch(method, msg.get("params") or {})
    except Exception as e:  # noqa: BLE001
        log(f"{method} failed: {e!r}")
        reply = {"error": {"code": -32603, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": msg["id"], **reply}


def main() -> None:
    out = sys.stdout.buffer
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        reply = handle(line)
        if reply is not None:
            out.write(json.dumps(reply).encode() + b"\n")
            out.flush()


if __name__ == "__main__":
    main()
