#!/usr/bin/env python3
"""Stdio MCP server with one tool that shows an image file in the agent chat.

It answers the server/discover probe with "method not found", so 1mcp talks
the legacy protocol to it and, for Claude Code, starts it anew for every
call: the server keeps no state and imports only the standard library.
"""

import base64
import os
import stat

from stdio_tool import Message, Server, tool_error

# 1mcp fails tool results over 4 MiB, and base64 adds a third
MAX_BYTES = 2_000_000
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


def call_tool(arguments: Message) -> Message:
    path = arguments.get("path")
    if not isinstance(path, str):
        return tool_error("path must be a string")
    return preview_image_in_terminal(path)


server = Server("image_preview", TOOL, call_tool)
handle = server.handle

if __name__ == "__main__":
    server.main()
