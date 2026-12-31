#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["sounddevice==0.5.3"]
# ///
"""Stdio MCP bridge and on-demand microphone worker for macOS."""

import base64
import fcntl
import io
import os
import socket
import stat
import subprocess
import sys
import threading
import time
import wave
from collections import deque
from http.client import HTTPResponse, RemoteDisconnected
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from typing import Any

from stdio_tool import Message, Server, tool_error

RATE = 24000
BLOCK = 2400
BUFFER_SECONDS = 60
IDLE = 600
TOOL = {
    "name": "get_recent_audio",
    "description": (
        "Starts recording the default microphone on the first call. Call again "
        f"to get the last up to {BUFFER_SECONDS} seconds as mono PCM16 WAV at 24 kHz. "
        "Recording stops after 10 minutes without calls."
    ),
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
}


class Recorder:
    def __init__(self) -> None:
        self.blocks: deque[bytes] = deque(maxlen=BUFFER_SECONDS * RATE // BLOCK)
        self.stream: Any = None
        self.deadline = time.monotonic() + IDLE

    def capture(self, data: Any, frames: int, timing: Any, status: Any) -> None:
        self.blocks.append(bytes(data))

    def read(self) -> bytes | None:
        self.deadline = time.monotonic() + IDLE
        if self.stream is None:
            import sounddevice  # type: ignore[import-not-found,import-untyped]

            self.stream = sounddevice.RawInputStream(
                samplerate=RATE,
                channels=1,
                dtype="int16",
                blocksize=BLOCK,
                callback=self.capture,
            )
            self.stream.start()
            return None
        if not self.stream.active:
            raise RuntimeError("Microphone stream stopped")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", ""))
            wav.writeframes(b"".join(self.blocks.copy()))
        return buf.getvalue()

    def close(self) -> None:
        if self.stream is not None:
            self.stream.close()


def serve(path: Path) -> None:
    recorder = Recorder()

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_POST(self) -> None:
            if self.path != "/get_recent_audio":
                self.send_error(404)
                return
            try:
                data = recorder.read()
            except Exception as exc:  # noqa: BLE001
                recorder.deadline = 0
                self.send_response_only(503)
                data = f"Cannot record microphone: {exc}".encode()
            else:
                self.send_response_only(204 if data is None else 200)
            self.send_header("Content-Length", str(len(data or b"")))
            self.end_headers()
            if data:
                self.wfile.write(data)

    with path.with_suffix(".lock").open("a") as lock:
        # Concurrent bridges may both find a stale socket after a crash.
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if path.is_socket():
            path.unlink()
        with UnixStreamServer(str(path), Handler) as server:
            try:
                while (remaining := recorder.deadline - time.monotonic()) > 0:
                    server.timeout = remaining
                    server.handle_request()
            finally:
                path.unlink(missing_ok=True)
                recorder.close()


def fetch(path: Path) -> Message:
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(30)
        sock.connect(str(path))
        sock.sendall(b"POST /get_recent_audio HTTP/1.0\r\nContent-Length: 0\r\n\r\n")
        with HTTPResponse(sock) as response:
            response.begin()
            data = response.read()
            if response.status == 204:
                return {
                    "content": [
                        {
                            "type": "text",
                            "text": "Microphone recording started. Call again to get recent audio.",
                        }
                    ]
                }
            if response.status != 200:
                return tool_error(data.decode(errors="replace"))
            return {
                "content": [
                    {
                        "type": "audio",
                        "mimeType": "audio/wav",
                        "data": base64.b64encode(data).decode("ascii"),
                    }
                ]
            }


def socket_path() -> Path:
    directory = Path.home() / ".cache/1mcp/mic"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise PermissionError(f"Expected a private directory: {directory}")
    return directory / "mic.sock"


def get_recent_audio(arguments: Message) -> Message:
    if arguments != {}:
        return tool_error("get_recent_audio takes no arguments")
    try:
        path = socket_path()
    except OSError as exc:
        return tool_error(str(exc))
    until = time.monotonic() + 5
    worker = None
    while True:
        try:
            return fetch(path)
        except (
            FileNotFoundError,
            ConnectionRefusedError,
            ConnectionResetError,
            RemoteDisconnected,
        ):
            if time.monotonic() >= until:
                return tool_error("Microphone worker did not start")
            if worker is None or worker.poll() is not None:
                worker = subprocess.Popen(
                    [sys.executable, __file__, "--serve"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                threading.Thread(target=worker.wait, daemon=True).start()
            time.sleep(0.05)


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        serve(socket_path())
    else:
        Server("mic", TOOL, get_recent_audio).main()
