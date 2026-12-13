#!/usr/bin/env python3
"""Runs a stdio MCP server and answers its keepalive pings itself.

1mcp talks to a server on the 2026-07-28 protocol, where a server may not
send requests of its own, and drops the ping. mcp-tg closes its session on
the first unanswered ping. Pinning the server to the legacy protocol would
make 1mcp run a separate server process per call for Claude Code, and
Telegram revokes a session used from two processes at once.
"""

import json
import os
import signal
import subprocess
import sys
import threading
from types import FrameType
from typing import IO


def pump_input(src: IO[bytes], dst: IO[bytes], lock: threading.Lock) -> None:
    try:
        for line in src:
            with lock:
                dst.write(line)
                dst.flush()
        with lock:
            dst.close()
    except BrokenPipeError:
        # The server exited; main() reports its exit code
        pass


def is_ping(line: bytes) -> int | str | None:
    """Id of a ping request, None for anything else."""
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    if not isinstance(msg, dict) or msg.get("method") != "ping":
        return None
    msg_id = msg.get("id")
    return msg_id if isinstance(msg_id, (int, str)) else None


def main() -> None:
    child = subprocess.Popen(
        sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    assert child.stdin is not None and child.stdout is not None
    child_in = child.stdin
    lock = threading.Lock()

    def on_term(signum: int, frame: FrameType | None) -> None:
        child.terminate()

    signal.signal(signal.SIGTERM, on_term)
    threading.Thread(
        target=pump_input, args=(sys.stdin.buffer, child_in, lock), daemon=True
    ).start()
    out = sys.stdout.buffer
    for line in child.stdout:
        msg_id = is_ping(line)
        if msg_id is None:
            out.write(line)
            out.flush()
            continue
        reply: dict[str, object] = {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        with lock:
            if not child_in.closed:
                try:
                    child_in.write(json.dumps(reply).encode() + b"\n")
                    child_in.flush()
                except BrokenPipeError:
                    pass
    out.flush()
    code = child.wait()
    # sys.exit would abort on the stdin lock that pump_input holds, and the
    # exit code would be lost. A signal is reported the way shells do.
    os._exit(code if code >= 0 else 128 - code)


if __name__ == "__main__":
    main()
