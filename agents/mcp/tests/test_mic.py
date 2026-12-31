import base64
import io
import json
import socket
import subprocess
import sys
import tempfile
import time
import wave
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import mic
import pytest
from conftest import DIR

CALL = {"name": "get_recent_audio", "arguments": {}}


def request(method: str, **params: Any) -> dict[str, Any]:
    msg = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    result = subprocess.run(
        [sys.executable, str(DIR / "mic.py")],
        input=json.dumps(msg).encode() + b"\n",
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(result.stdout)


def test_discovery_and_invalid_calls_do_not_start_worker(home: Path) -> None:
    assert request("server/discover")["error"]["code"] == -32601
    assert request("initialize")["result"]["serverInfo"]["name"] == "mic"
    (tool,) = request("tools/list")["result"]["tools"]
    assert tool["name"] == CALL["name"]
    assert tool["inputSchema"] == {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    assert request("tools/call", name="unknown")["error"]["code"] == -32602
    assert request("tools/call", name=CALL["name"], arguments={"seconds": 1})["result"][
        "isError"
    ]
    assert not (home / ".cache/1mcp/mic").exists()


def test_refuse_shared_directory(home: Path) -> None:
    path = home / ".cache/1mcp/mic"
    path.mkdir(parents=True)
    path.chmod(0o755)
    assert mic.get_recent_audio({})["isError"]
    assert not list(path.iterdir())


@pytest.fixture
def synthetic(monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    # The pytest temp path can exceed the macOS Unix socket path limit.
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        home = Path(tmp)
        monkeypatch.setenv("HOME", tmp)
        monkeypatch.setenv("PYTHONPATH", tmp)
        (home / "sounddevice.py").write_text("""
import __main__
import os
from pathlib import Path

__main__.IDLE = 1

class RawInputStream:
    active = True

    def __init__(self, *, samplerate, channels, dtype, blocksize, callback):
        assert (samplerate, channels, dtype, blocksize) == (24000, 1, "int16", 2400)
        self.callback = callback

    def start(self):
        if os.getenv("FAIL_MIC"):
            raise RuntimeError("no input device")
        for i in range(int(os.getenv("BLOCKS", "610"))):
            self.callback(i.to_bytes(2, "little") * 2400, 2400, None, None)

    def close(self):
        Path.home().joinpath("closed").touch()
""")
        yield home


def wait_for_close(home: Path) -> None:
    until = time.monotonic() + 4
    while not (home / "closed").exists():
        assert time.monotonic() < until
        time.sleep(0.05)
    assert not (home / ".cache/1mcp/mic/mic.sock").exists()


def test_concurrent_bridges_share_recording_and_expire(synthetic: Path) -> None:
    def call() -> dict[str, Any]:
        return request("tools/call", **CALL)["result"]["content"][0]

    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(call) for _ in range(2)]
        audio, start = sorted([c.result() for c in calls], key=lambda b: b["type"])
    assert start["type"] == "text" and "started" in start["text"]
    assert audio["type"] == "audio" and audio["mimeType"] == "audio/wav"
    with wave.open(io.BytesIO(base64.b64decode(audio["data"]))) as wav:
        assert wav.getparams()[:5] == (1, 2, 24000, 1_440_000, "NONE")
        assert wav.readframes(1_440_000) == b"".join(
            i.to_bytes(2, "little") * 2400 for i in range(10, 610)
        )
    time.sleep(0.55)
    assert call() == audio
    time.sleep(0.55)
    assert call() == audio
    wait_for_close(synthetic)


def test_start_failure(synthetic: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAIL_MIC", "1")
    result = request("tools/call", **CALL)["result"]
    assert result["isError"] and "no input device" in result["content"][0]["text"]
    wait_for_close(synthetic)


def test_short_recording_after_stale_socket(
    synthetic: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = synthetic / ".cache/1mcp/mic"
    directory.mkdir(mode=0o700, parents=True)
    with socket.socket(socket.AF_UNIX) as stale:
        stale.bind(str(directory / "mic.sock"))
    monkeypatch.setenv("BLOCKS", "2")
    first = request("tools/call", name=CALL["name"])["result"]
    assert "started" in first["content"][0]["text"]
    audio = request("tools/call", **CALL)["result"]["content"][0]
    with wave.open(io.BytesIO(base64.b64decode(audio["data"]))) as wav:
        assert wav.getnframes() == 4800
        assert wav.readframes(4800) == bytes(4800) + b"\x01\x00" * 2400
    wait_for_close(synthetic)
