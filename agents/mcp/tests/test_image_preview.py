import base64
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import DIR, killed_after
from image_preview import MAX_BYTES, TOOL, handle, preview_image_in_terminal

PNG = b"\x89PNG\r\n\x1a\n" + bytes(8)
SCRIPT = DIR / "image_preview.py"


def text(result: dict[str, Any]) -> str:
    return str(result["content"][0]["text"])


def request(msg_id: int, method: str, params: dict[str, Any] | None = None) -> bytes:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        msg["params"] = params
    return json.dumps(msg).encode() + b"\n"


def call(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    reply = handle(request(7, method, params))
    assert reply is not None
    assert reply["id"] == 7
    return reply


def tool_call(path: str) -> dict[str, Any]:
    return {"name": TOOL["name"], "arguments": {"path": path}}


# Tool


# The server does not decode the image, so a signature is a full image to it
@pytest.mark.parametrize(
    ("head", "mime"),
    [
        (PNG, "image/png"),
        (b"\xff\xd8\xff\xe0", "image/jpeg"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
        (b"RIFF\0\0\0\0WEBPVP8 ", "image/webp"),
    ],
)
def test_shows_image(tmp_path: Path, head: bytes, mime: str) -> None:
    path = tmp_path / "image.bin"
    data = head + bytes(range(256))
    path.write_bytes(data)
    result = preview_image_in_terminal(str(path))
    assert "isError" not in result
    note, image = result["content"]
    assert note == {"type": "text", "text": f"{path} ({mime}, {len(data)} bytes)"}
    assert image["type"] == "image"
    assert image["mimeType"] == mime
    assert base64.b64decode(image["data"]) == data


def test_expands_home(home: Path) -> None:
    (home / "chart.png").write_bytes(PNG)
    result = preview_image_in_terminal("~/chart.png")
    assert "isError" not in result
    assert text(result).startswith(f"{home / 'chart.png'} (image/png,")


def test_size_limit(tmp_path: Path) -> None:
    path = tmp_path / "chart.png"
    path.write_bytes(PNG + bytes(MAX_BYTES - len(PNG)))
    assert "isError" not in preview_image_in_terminal(str(path))
    with path.open("ab") as f:
        f.write(b"\0")
    result = preview_image_in_terminal(str(path))
    assert result["isError"] is True
    assert f"is over {MAX_BYTES} bytes" in text(result)


def relative(tmp_path: Path) -> str:
    return "chart.png"


def missing(tmp_path: Path) -> str:
    return str(tmp_path / "missing.png")


def directory(tmp_path: Path) -> str:
    return str(tmp_path)


def fifo(tmp_path: Path) -> str:
    path = tmp_path / "chart.png"
    os.mkfifo(path)
    return str(path)


def svg(tmp_path: Path) -> str:
    path = tmp_path / "chart.png"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    return str(path)


def unreadable(tmp_path: Path) -> str:
    path = tmp_path / "chart.png"
    path.write_bytes(PNG)
    path.chmod(0)
    return str(path)


@pytest.mark.timeout(5)
@pytest.mark.parametrize(
    ("make", "error"),
    [
        (relative, "path must be absolute: chart.png"),
        (missing, "No such file or directory"),
        (directory, "is not a regular file"),
        (fifo, "is not a regular file"),
        (svg, "is not a PNG, JPEG, GIF or WebP image"),
        (unreadable, "Permission denied"),
    ],
)
def test_refuses(tmp_path: Path, make: Callable[[Path], str], error: str) -> None:
    result = preview_image_in_terminal(make(tmp_path))
    assert result["isError"] is True
    assert len(result["content"]) == 1
    assert error in text(result)


# Protocol


@pytest.mark.parametrize(
    ("asked", "answered"),
    [("2025-06-18", "2025-06-18"), ("2099-01-01", "2025-11-25"), (None, "2025-11-25")],
)
def test_initialize(asked: str | None, answered: str) -> None:
    result = call("initialize", {"protocolVersion": asked})["result"]
    assert result["protocolVersion"] == answered
    assert result["capabilities"] == {"tools": {}}


# 1mcp probes for the 2026-07-28 protocol, and an immediate refusal spares
# it the probe timeout before it falls back to the legacy one
def test_refuses_discover() -> None:
    assert call("server/discover")["error"]["code"] == -32601


def test_ping() -> None:
    assert call("ping")["result"] == {}


@pytest.mark.parametrize(
    "msg",
    [
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 1, "result": {}},
    ],
)
def test_ignores_notifications_and_responses(msg: dict[str, Any]) -> None:
    assert handle(json.dumps(msg).encode()) is None


def test_lists_tool() -> None:
    (tool,) = call("tools/list")["result"]["tools"]
    assert tool["name"] == "preview_image_in_terminal"
    assert tool["inputSchema"]["type"] == "object"
    assert tool["inputSchema"]["required"] == ["path"]


def test_calls_tool(tmp_path: Path) -> None:
    path = tmp_path / "chart.png"
    path.write_bytes(PNG)
    result = call("tools/call", tool_call(str(path)))["result"]
    assert base64.b64decode(result["content"][1]["data"]) == PNG


def test_unknown_tool() -> None:
    assert call("tools/call", {"name": "nope"})["error"]["code"] == -32602


@pytest.mark.parametrize("params", [{}, {"arguments": None}, {"arguments": {}}])
def test_call_without_path(params: dict[str, Any]) -> None:
    result = call("tools/call", {"name": TOOL["name"], **params})["result"]
    assert result["isError"] is True
    assert text(result) == "path must be a string"


def test_params_not_object() -> None:
    assert call("tools/call", [1])["error"]["code"] == -32603  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("line", "code"),
    [(b"\xff\n", -32700), (b"not json\n", -32700), (b"[1,2]\n", -32600)],
)
def test_bad_line(line: bytes, code: int) -> None:
    reply = handle(line)
    assert reply is not None
    assert reply["id"] is None
    assert reply["error"]["code"] == code


# Process


def start() -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, str(SCRIPT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )


# 1mcp sends the probe to a separate process and closes its stdin after it
def test_probe_process() -> None:
    with start() as proc, killed_after(proc):
        out, _ = proc.communicate(request(1, "server/discover"), timeout=5)
        assert proc.returncode == 0
        (line,) = out.splitlines()
        assert json.loads(line)["error"]["code"] == -32601


def test_stdio_process(tmp_path: Path) -> None:
    image = tmp_path / "график.png"
    data = PNG + os.urandom(MAX_BYTES - len(PNG))
    image.write_bytes(data)
    with start() as proc, killed_after(proc):
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(
            request(1, "initialize", {"protocolVersion": "2025-11-25"})
            + b'{"jsonrpc": "2.0", "method": "notifications/initialized"}\n'
            + request(2, "tools/list")
            + b"not json\n"
            + request(3, "tools/call", tool_call(str(image)))
            + request(4, "tools/call", tool_call("chart.png"))
        )
        proc.stdin.flush()
        replies = {}
        for _ in range(5):
            reply = json.loads(proc.stdout.readline())
            replies[reply["id"]] = reply
        assert replies[1]["result"]["protocolVersion"] == "2025-11-25"
        assert replies[2]["result"]["tools"] == [TOOL]
        assert replies[None]["error"]["code"] == -32700
        content = replies[3]["result"]["content"]
        assert base64.b64decode(content[1]["data"]) == data
        assert replies[4]["result"]["isError"] is True
        # 1mcp sends SIGTERM 2 seconds after closing stdin
        proc.stdin.close()
        assert proc.wait(timeout=2) == 0
        assert proc.stdout.read() == b""
