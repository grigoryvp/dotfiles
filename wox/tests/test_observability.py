import http.server
import re
import socket
import threading
from pathlib import Path

import gm
import pytest

ROOT = Path(__file__).parents[2]


def test_read_without_hammerspoon(monkeypatch):
    # A port nobody listens on
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setattr(gm, "HAMMERSPOON_URL", f"http://127.0.0.1:{port}")
    assert gm.observability_read() is None


# Answers every POST with "body".
@pytest.fixture
def hammerspoon(monkeypatch):
    class Handler(http.server.BaseHTTPRequestHandler):
        body = b""

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", str(len(Handler.body)))
            self.end_headers()
            self.wfile.write(Handler.body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The system proxy settings must not get the request.
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setattr(gm, "HAMMERSPOON_URL", f"http://127.0.0.1:{server.server_port}")
    yield Handler
    server.shutdown()
    server.server_close()


def test_read_non_json(hammerspoon):
    hammerspoon.body = b"not json"
    assert gm.observability_read() is None
    hammerspoon.body = b'{"tasks": [], "notifications": [], "log": []}'
    state = gm.observability_read()
    assert gm.observability_status(state)[0] == (
        "Observability",
        "0 running, 0 notifications",
    )


# Hammerspoon loads the tasks from SQLite as rows, so after its restart the
# state has the table's columns.
def test_status_reads_task_columns():
    lua = (ROOT / "hammerspoon" / "observability.lua").read_text()
    table = re.search(r"CREATE TABLE IF NOT EXISTS tasks \((.*?)\n\);", lua, re.DOTALL)
    assert table
    columns = set(re.findall(r"^  (\w+) ", table[1], re.MULTILINE))
    source = Path(gm.__file__).read_text()
    status = source.split("def observability_status", 1)[1].split("\n\n\n", 1)[0]
    read = set(re.findall(r'(?:t|task)\["(\w+)"\]|\.get\("(\w+)"', status))
    fields = {name for pair in read for name in pair if name}
    assert len(columns) >= 5 and len(fields) >= 4
    assert fields <= columns
