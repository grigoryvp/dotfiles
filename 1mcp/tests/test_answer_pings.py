import contextlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from answer_pings import is_ping
from conftest import DIR, killed_after

WRAPPER = str(DIR / "answer_pings.py")

# Pings the client, reports the reply, then echoes stdin until EOF
PINGING_SERVER = """
import json, sys
print(json.dumps({"jsonrpc": "2.0", "id": PING_ID, "method": "ping"}), flush=True)
print(json.dumps({"got": json.loads(sys.stdin.readline())}), flush=True)
for line in sys.stdin:
    print(json.dumps({"echo": json.loads(line)}), flush=True)
sys.exit(3)
"""


@pytest.mark.parametrize(
    "line, expected",
    [
        (b'{"jsonrpc":"2.0","id":5,"method":"ping"}\n', 5),
        (b'{"jsonrpc":"2.0","id":"abc","method":"ping"}\n', "abc"),
        (b'{"jsonrpc":"2.0","method":"ping"}\n', None),
        (b'{"jsonrpc":"2.0","id":null,"method":"ping"}\n', None),
        (b'{"jsonrpc":"2.0","id":1.5,"method":"ping"}\n', None),
        (b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n', None),
        (b'{"jsonrpc":"2.0","id":1,"result":{}}\n', None),
        (b"not json\n", None),
        (b"[1,2]\n", None),
        (b"", None),
        (b"\xff\n", None),
    ],
)
def test_is_ping(line: bytes, expected: object) -> None:
    assert is_ping(line) == expected


def start(tmp_path: Path, server: str) -> subprocess.Popen[bytes]:
    script = tmp_path / "server.py"
    script.write_text(server)
    return subprocess.Popen(
        [sys.executable, WRAPPER, sys.executable, str(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )


def read(proc: subprocess.Popen[bytes]) -> object:
    assert proc.stdout is not None
    return json.loads(proc.stdout.readline())


@pytest.mark.parametrize("ping_id", ["k1", 7])
def test_answers_server_ping_and_passes_other_traffic(tmp_path, ping_id) -> None:
    server = PINGING_SERVER.replace("PING_ID", repr(ping_id))
    with start(tmp_path, server) as proc, killed_after(proc):
        assert proc.stdin is not None
        # The ping is not forwarded: the first line is the server's report
        reply = {"jsonrpc": "2.0", "id": ping_id, "result": {}}
        assert read(proc) == {"got": reply}
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        proc.stdin.write(json.dumps(request).encode() + b"\n")
        proc.stdin.flush()
        assert read(proc) == {"echo": request}
        proc.stdin.close()
        assert proc.wait(timeout=10) == 3


# 1mcp restarts the server only when the wrapper exits (restartOnExit), so
# the client must not have to close stdin first
def test_exits_with_code_of_server_that_exits_on_its_own(tmp_path) -> None:
    server = "print('{}', flush=True)\nraise SystemExit(5)\n"
    with start(tmp_path, server) as proc, killed_after(proc):
        assert read(proc) == {}
        assert proc.wait(timeout=10) == 5


def test_forwards_sigterm_to_server(tmp_path) -> None:
    server = "import os, time\nprint(os.getpid(), flush=True)\ntime.sleep(60)\n"
    pid = None
    try:
        with start(tmp_path, server) as proc, killed_after(proc):
            pid = read(proc)
            assert isinstance(pid, int)
            proc.send_signal(signal.SIGTERM)
            assert proc.wait(timeout=10) == 128 + signal.SIGTERM
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
    finally:
        if isinstance(pid, int):
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
