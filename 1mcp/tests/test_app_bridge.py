import argparse
import ast
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
from collections.abc import Callable, Iterator
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import app_bridge
import pytest
from app_bridge import App, Bridge, Upstream, load_json, read_env_file, save_json
from conftest import DIR, killed_after, write_shim

APP_ID = "com.example.app"
INIT = {"protocolVersion": "v1", "capabilities": {"tools": {}}}
TOOLS = {"tools": [{"name": "a"}]}
REFUSED = urllib.error.URLError(ConnectionRefusedError())


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://app", code, "error", Message(), None)


class FakeApp(App):
    """The desktop app as the bridge sees it through lsappinfo and open."""

    def __init__(self, running: bool = False) -> None:
        self.bundle_id = APP_ID
        self.running = running
        self.front = False
        self.launches = 0
        self.quits = 0
        self.launch_delay = 0.0

    def running_asn(self) -> str | None:
        return "ASN:0x0-0x1" if self.running else None

    def is_front(self) -> bool:
        return self.running and self.front

    def launch(self) -> None:
        time.sleep(self.launch_delay)
        self.launches += 1
        self.running = True

    def quit(self) -> None:
        self.quits += 1
        self.running = False


class FakeUpstream(Upstream):
    """MCP endpoint of FakeApp: refuses connections while the app is down."""

    def __init__(self, app: FakeApp) -> None:
        self.app = app
        self.init: dict[str, Any] = INIT
        # Pages of each list method, chained by nextCursor
        self.lists: dict[str, list[dict[str, Any]]] = {"tools/list": [TOOLS]}
        self.call_replies: list[Any] = []
        self.init_error: Exception | None = None
        # Initialize attempts refused while the app's MCP server starts
        self.starting = 0
        self.requests: list[dict[str, Any]] = []
        self.protocol_version: str | None = None

    def reset(self) -> None:
        self.protocol_version = None

    def methods(self) -> list[str]:
        return [r["method"] for r in self.requests]

    def post(
        self, msg: dict[str, Any], timeout: float, on_notify: Callable[..., None]
    ) -> dict[str, Any] | None:
        self.requests.append(msg)
        if not self.app.running:
            raise REFUSED
        method = msg["method"]
        if method == "initialize":
            if self.starting:
                self.starting -= 1
                raise REFUSED
            if self.init_error:
                raise self.init_error
            return {"id": msg["id"], "result": self.init}
        if "id" not in msg:
            return None
        cursor = msg["params"].get("cursor", "0")
        if method in self.lists and cursor.isdigit():
            pages = self.lists[method]
            page = dict(pages[int(cursor)])
            if int(cursor) + 1 < len(pages):
                page["nextCursor"] = str(int(cursor) + 1)
            return {"id": msg["id"], "result": page}
        if method in app_bridge.LIST_METHODS and method not in self.lists:
            return {"id": msg["id"], "error": {"code": -32601}}
        if self.call_replies:
            reply = self.call_replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return {"id": msg["id"], "result": {"echo": msg.get("params")}}


def bridge_args(**overrides: Any) -> argparse.Namespace:
    args = {
        "app": APP_ID,
        "url": "http://127.0.0.1:9/",
        "token_env": None,
        "idle_sec": 600.0,
        "start_timeout_sec": -1.0,
    }
    return argparse.Namespace(**(args | overrides))


def make_bridge(app: FakeApp | None = None, **overrides: Any) -> Bridge:
    bridge = Bridge(bridge_args(**overrides))
    app = app or FakeApp()
    bridge.app = app
    bridge.upstream = FakeUpstream(app)
    return bridge


def upstream(bridge: Bridge) -> FakeUpstream:
    assert isinstance(bridge.upstream, FakeUpstream)
    return bridge.upstream


def fake_app(bridge: Bridge) -> FakeApp:
    assert isinstance(bridge.app, FakeApp)
    return bridge.app


def output(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def request(msg_id: int, method: str, **params: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params}


def cache_path(home: Path) -> Path:
    return home / ".cache" / "1mcp" / f"{APP_ID}.json"


def state_path(home: Path) -> Path:
    return home / ".cache" / "1mcp" / f"{APP_ID}.state.json"


def write_cache(home: Path) -> None:
    save_json(cache_path(home), {"initialize": INIT, "lists": {"tools/list": TOOLS}})


# Cache


@pytest.mark.parametrize(
    "method, result", [("initialize", INIT), ("tools/list", TOOLS)]
)
def test_serves_cached_results_without_app(home, capsys, method, result) -> None:
    write_cache(home)
    bridge = make_bridge()
    bridge.handle(request(1, method))
    assert output(capsys) == [{"jsonrpc": "2.0", "id": 1, "result": result}]
    assert fake_app(bridge).launches == 0
    assert upstream(bridge).requests == []


def test_first_start_launches_app_and_fills_cache(home, capsys) -> None:
    bridge = make_bridge()
    bridge.handle(request(1, "initialize"))
    assert output(capsys) == [{"jsonrpc": "2.0", "id": 1, "result": INIT}]
    assert fake_app(bridge).launches == 1
    assert load_json(cache_path(home)) == {
        "initialize": INIT,
        "lists": {"tools/list": TOOLS},
    }
    # The next start of 1mcp is served from the cache
    restarted = make_bridge()
    restarted.handle(request(2, "initialize"))
    restarted.handle(request(3, "tools/list"))
    assert [m["result"] for m in output(capsys)] == [INIT, TOOLS]
    assert upstream(restarted).requests == []


# App


def test_call_launches_app_and_takes_ownership(home, capsys) -> None:
    bridge = make_bridge()
    before = time.time()
    bridge.handle(request(1, "tools/call", name="a"))
    assert output(capsys) == [
        {"jsonrpc": "2.0", "id": 1, "result": {"echo": {"name": "a"}}}
    ]
    assert fake_app(bridge).launches == 1
    state = load_json(state_path(home))
    assert state["launched"] is True
    assert before <= state["launched_at"] <= time.time()
    assert upstream(bridge).methods() == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/call",
    ]
    assert load_json(cache_path(home))["lists"] == {"tools/list": TOOLS}


def test_call_leaves_running_app_to_user(home, capsys) -> None:
    bridge = make_bridge(FakeApp(running=True))
    bridge.handle(request(1, "tools/call"))
    assert "result" in output(capsys)[0]
    assert fake_app(bridge).launches == 0
    assert "launched" not in load_json(state_path(home))


def test_call_replies_with_app_result_or_error_only(capsys) -> None:
    bridge = make_bridge()
    upstream(bridge).call_replies = [
        {"id": 1, "result": {"x": 1}, "extra": 1},
        {"id": 2, "error": {"code": -32000, "message": "bad"}},
    ]
    bridge.handle(request(1, "tools/call"))
    bridge.handle(request(2, "tools/call"))
    assert output(capsys) == [
        {"jsonrpc": "2.0", "id": 1, "result": {"x": 1}},
        {"jsonrpc": "2.0", "id": 2, "error": {"code": -32000, "message": "bad"}},
    ]


def test_concurrent_calls_launch_app_once(capsys) -> None:
    app = FakeApp()
    app.launch_delay = 0.1
    bridge = make_bridge(app)
    threads = [
        threading.Thread(target=bridge.handle, args=(request(i, "tools/call"),))
        for i in (1, 2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sorted(m["id"] for m in output(capsys) if "result" in m) == [1, 2]
    assert app.launches == 1
    assert upstream(bridge).methods().count("initialize") == 1
    assert bridge.in_flight == 0


# Idle check


def watch(bridge: Bridge, home: Path, **state: float | bool) -> dict[str, Any]:
    now = time.time()
    values = {k: now - v if k != "launched" else v for k, v in state.items()}
    save_json(state_path(home), values)
    bridge._watch_step()
    return load_json(state_path(home))


@pytest.mark.parametrize(
    "launched, launched_ago, idle, front, quit",
    [
        # Launched by a bridge
        (True, 100, 700, False, True),
        (True, 100, 10, False, False),
        # The user's app is never quit
        (False, 100, 700, False, False),
        # The user switched to the app since the launch
        (True, 100, 700, True, False),
        # The app activates itself while starting
        (True, 5, 700, True, True),
    ],
)
def test_idle_check(home, launched, launched_ago, idle, front, quit) -> None:
    app = FakeApp(running=True)
    app.front = front
    bridge = make_bridge(app)
    bridge.connected = True
    state = watch(
        bridge, home, launched=launched, launched_at=launched_ago, activity=idle
    )
    assert app.quits == int(quit)
    assert state["launched"] is (launched and not quit and not front)
    # An idle session may expire in the app, so the next call reconnects
    assert bridge.connected is (idle < 600)


def test_idle_check_extends_activity_during_call(home) -> None:
    bridge = make_bridge(FakeApp(running=True))
    bridge.in_flight = 1
    state = watch(bridge, home, launched=True, launched_at=1000, activity=700)
    assert fake_app(bridge).quits == 0
    assert state["activity"] >= time.time() - 5


def test_idle_check_forgets_ownership_of_quit_app(home) -> None:
    bridge = make_bridge()
    bridge.connected = True
    state = watch(bridge, home, launched=True, launched_at=100, activity=700)
    assert state["launched"] is False
    assert bridge.connected is False
    assert fake_app(bridge).quits == 0


def test_idle_check_takes_corrupt_state_for_user_app(home) -> None:
    bridge = make_bridge(FakeApp(running=True))
    state_path(home).parent.mkdir(parents=True)
    state_path(home).write_text("{")
    bridge._watch_step()
    assert fake_app(bridge).quits == 0


# 1mcp runs each call of some clients in a short-lived bridge process
def test_app_launched_by_short_lived_bridge_is_quit_by_another(home) -> None:
    app = FakeApp()
    long_lived = make_bridge(app)
    make_bridge(app).handle(request(1, "tools/call"))
    long_lived._watch_step()
    assert app.quits == 0
    state = load_json(state_path(home))
    save_json(state_path(home), state | {"activity": time.time() - 700})
    long_lived._watch_step()
    assert app.quits == 1


def test_bridge_records_activity_at_call_end(home, monkeypatch) -> None:
    bridge = make_bridge(FakeApp(running=True))
    done = []
    upstream(bridge).call_replies = [{"id": 1, "result": {}}]
    original = upstream(bridge).post

    def slow_post(*args: Any) -> Any:
        if args[0]["method"] == "tools/call":
            time.sleep(0.2)
            done.append(time.time())
        return original(*args)

    monkeypatch.setattr(upstream(bridge), "post", slow_post)
    bridge.handle(request(1, "tools/call"))
    assert load_json(state_path(home))["activity"] >= done[0]
    assert bridge.in_flight == 0


def test_idle_sec_default_is_10_minutes() -> None:
    tree = ast.parse((DIR / "app_bridge.py").read_text())
    defaults = {
        node.args[0].value: kw.value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_argument"
        and isinstance(node.args[0], ast.Constant)
        for kw in node.keywords
        if kw.arg == "default" and isinstance(kw.value, ast.Constant)
    }
    assert defaults["--idle-sec"] == 600


# Dispatch


def test_dispatch_without_app(home, capsys) -> None:
    write_cache(home)
    bridge = make_bridge()
    bridge.handle(request(3, "ping"))
    bridge.handle(request(4, "server/discover"))
    bridge.handle(request(5, "prompts/list"))
    bridge.handle(request(6, "resources/templates/list"))
    bridge.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    bridge.handle({"jsonrpc": "2.0", "id": 7})
    not_found = {"code": -32601, "message": "Method not found"}
    assert output(capsys) == [
        {"jsonrpc": "2.0", "id": 3, "result": {}},
        {"jsonrpc": "2.0", "id": 4, "error": not_found},
        {"jsonrpc": "2.0", "id": 5, "error": not_found},
        {"jsonrpc": "2.0", "id": 6, "error": not_found},
    ]
    assert upstream(bridge).requests == []


def test_list_page_goes_to_app(home, capsys) -> None:
    write_cache(home)
    bridge = make_bridge()
    bridge.handle(request(1, "tools/list", cursor="c"))
    assert upstream(bridge).requests[-1] == request(1, "tools/list", cursor="c")
    assert output(capsys)[-1]["result"] == {"echo": {"cursor": "c"}}


def test_list_missing_from_cache_goes_to_app(home, capsys) -> None:
    save_json(cache_path(home), {"initialize": INIT, "lists": {}})
    bridge = make_bridge()
    bridge.handle(request(1, "tools/list"))
    assert upstream(bridge).requests[-1] == request(1, "tools/list")
    assert output(capsys)[-1] == {"jsonrpc": "2.0", "id": 1, "result": TOOLS}


# Lists


def test_fetches_all_list_pages(home) -> None:
    bridge = make_bridge()
    upstream(bridge).lists["tools/list"] = [TOOLS, {"tools": [{"name": "b"}]}]
    bridge.handle(request(1, "initialize"))
    pages = [r for r in upstream(bridge).requests if r["method"] == "tools/list"]
    assert [p["params"] for p in pages] == [{}, {"cursor": "1"}]
    merged = {"tools": [{"name": "a"}, {"name": "b"}]}
    assert load_json(cache_path(home))["lists"] == {"tools/list": merged}


def test_skips_list_that_fails(home) -> None:
    bridge = make_bridge()
    upstream(bridge).init = {"capabilities": {"tools": {}, "prompts": {}}}
    bridge.handle(request(1, "initialize"))
    # FakeUpstream has no prompts/list and replies with an error
    assert load_json(cache_path(home))["lists"] == {"tools/list": TOOLS}


CAPS: dict[str, Any] = {"tools": {}, "resources": {}}
RESOURCES = {"resources": [{"uri": "r"}]}
TEMPLATES = {"resourceTemplates": [{"uriTemplate": "t"}]}


@pytest.mark.parametrize(
    "cached, notified",
    [
        (None, []),
        ({"tools/list": TOOLS}, ["resources"]),
        (
            {
                "tools/list": TOOLS,
                "resources/list": RESOURCES,
                "resources/templates/list": TEMPLATES,
            },
            [],
        ),
        (
            {"tools/list": {"tools": []}, "resources/list": RESOURCES},
            ["resources", "tools"],
        ),
    ],
)
def test_notifies_changed_lists(home, capsys, cached, notified) -> None:
    cache: dict[str, Any] = {"initialize": INIT | {"capabilities": CAPS}}
    if cached is not None:
        cache["lists"] = cached
    save_json(cache_path(home), cache)
    bridge = make_bridge()
    upstream(bridge).init = INIT | {"capabilities": CAPS}
    upstream(bridge).lists |= {
        "resources/list": [RESOURCES],
        "resources/templates/list": [TEMPLATES],
    }
    bridge.handle(request(1, "tools/call"))
    assert [m["method"] for m in output(capsys) if "method" in m] == [
        f"notifications/{cap}/list_changed" for cap in notified
    ]


# SSE


def sse(*lines: bytes) -> list[Any]:
    events: list[Any] = []
    reply = Upstream._read_sse(iter(lines), 7, events.append)
    return [reply, events]


def test_sse_reply_and_notifications() -> None:
    progress = {"jsonrpc": "2.0", "method": "notifications/progress"}
    assert sse(
        b'data: {"jsonrpc":"2.0","method":"notifications/progress"}\r\n',
        b"\r\n",
        b'data: {"id":7,"result":{}}\n',
        b"\n",
    ) == [{"id": 7, "result": {}}, [progress]]


def test_sse_multiline_event_and_other_fields() -> None:
    assert sse(
        b": keepalive\n",
        b"\n",
        b"event: message\n",
        b"id: 1\n",
        b": comment\n",
        b'data:{"id":7,\n',
        b'data: "result":{}}\n',
        b"\n",
    ) == [{"id": 7, "result": {}}, []]


def test_sse_skips_other_replies_and_server_requests() -> None:
    assert sse(
        b'data: {"id":8,"result":{}}\n',
        b"\n",
        b'data: {"id":9,"method":"sampling/createMessage"}\n',
        b"\n",
        # Ids of server requests are not ours
        b'data: {"id":7,"method":"roots/list"}\n',
        b"\n",
        b'data: {"id":7,"result":{"ok":1}}\n',
        b"\n",
    ) == [{"id": 7, "result": {"ok": 1}}, []]


def test_sse_without_reply() -> None:
    assert sse(b'data: {"id":8,"result":{}}\n', b"\n") == [None, []]


# Retry


def connected_bridge(capsys: pytest.CaptureFixture[str]) -> Bridge:
    bridge = make_bridge()
    bridge.handle(request(1, "tools/call"))
    upstream(bridge).requests.clear()
    output(capsys)
    return bridge


def test_relaunches_app_quit_since(home, capsys) -> None:
    bridge = connected_bridge(capsys)
    fake_app(bridge).quit()
    save_json(state_path(home), {})
    bridge.handle(request(2, "tools/call"))
    assert output(capsys)[-1]["result"] == {"echo": {}}
    assert fake_app(bridge).launches == 2
    assert upstream(bridge).methods()[:2] == ["tools/call", "initialize"]
    assert load_json(state_path(home))["launched"] is True


def test_reconnects_on_expired_session(capsys) -> None:
    bridge = connected_bridge(capsys)
    upstream(bridge).call_replies = [http_error(404)]
    bridge.handle(request(2, "tools/call"))
    assert output(capsys) == [{"jsonrpc": "2.0", "id": 2, "result": {"echo": {}}}]
    assert upstream(bridge).methods()[:2] == ["tools/call", "initialize"]
    assert upstream(bridge).methods()[-1] == "tools/call"


@pytest.mark.parametrize(
    "replies, calls, message",
    [
        ([http_error(404), http_error(404)], 2, "HTTP Error 404"),
        ([REFUSED, REFUSED], 2, "urlopen error"),
        ([http_error(500)], 1, "HTTP Error 500"),
        ([None], 1, "no reply from the app"),
    ],
)
def test_call_errors_become_internal_error(capsys, replies, calls, message) -> None:
    bridge = connected_bridge(capsys)
    upstream(bridge).call_replies = replies
    bridge.handle(request(2, "tools/call"))
    reply = output(capsys)[-1]
    assert reply["error"]["code"] == -32603
    assert message in reply["error"]["message"]
    assert upstream(bridge).methods().count("tools/call") == calls


def test_failed_launch_becomes_internal_error(capsys, monkeypatch) -> None:
    app = FakeApp()

    def launch() -> None:
        raise subprocess.CalledProcessError(1, ["open"])

    monkeypatch.setattr(app, "launch", launch)
    make_bridge(app).handle(request(1, "tools/call"))
    assert output(capsys)[0]["error"]["code"] == -32603


def test_waits_for_app_to_start(capsys) -> None:
    bridge = make_bridge(start_timeout_sec=5)
    upstream(bridge).starting = 1
    bridge.handle(request(1, "tools/call"))
    assert output(capsys)[-1]["result"] == {"echo": {}}
    assert upstream(bridge).methods()[:2] == ["initialize", "initialize"]


def test_app_that_does_not_start_in_time() -> None:
    bridge = make_bridge(FakeApp())
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="did not start"):
        bridge._initialize()
    assert time.monotonic() - started < 0.5


def test_initialize_http_error_is_not_retried() -> None:
    bridge = make_bridge(FakeApp(running=True), start_timeout_sec=2)
    upstream(bridge).init_error = http_error(401)
    with pytest.raises(urllib.error.HTTPError):
        bridge._initialize()
    assert upstream(bridge).methods() == ["initialize"]


# HTTP


class Server:
    """MCP endpoint over real HTTP that keeps the headers of each request."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, Message]] = []
        self.sessions: set[str] = set()
        self.started = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                server.handle(self, json.loads(body))

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/mcp"
        threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        ).start()

    def handle(self, h: BaseHTTPRequestHandler, msg: dict[str, Any]) -> None:
        self.requests.append((msg["method"], h.headers))
        session = h.headers.get("Mcp-Session-Id")
        if msg["method"] == "initialize":
            self.started += 1
            session = f"s{self.started}"
            self.sessions.add(session)
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": INIT}
            self.respond(h, "application/json", json.dumps(reply), session)
        elif session not in self.sessions:
            h.send_response(404)
            h.end_headers()
        elif "id" not in msg:
            h.send_response(202)
            h.end_headers()
        elif msg["method"] == "tools/list":
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": TOOLS}
            self.respond(h, "application/json", json.dumps(reply))
        else:
            progress = {"jsonrpc": "2.0", "method": "notifications/progress"}
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": {"ok": 1}}
            events = "".join(f"data: {json.dumps(e)}\n\n" for e in (progress, reply))
            self.respond(h, "text/event-stream", events)

    @staticmethod
    def respond(
        h: BaseHTTPRequestHandler, kind: str, body: str, session: str | None = None
    ) -> None:
        h.send_response(200)
        h.send_header("Content-Type", kind)
        h.send_header("Content-Length", str(len(body)))
        if session:
            h.send_header("Mcp-Session-Id", session)
        h.end_headers()
        h.wfile.write(body.encode())

    def headers(self, name: str) -> list[str | None]:
        return [headers.get(name) for _, headers in self.requests]


@pytest.fixture
def server() -> Iterator[Server]:
    server = Server()
    yield server
    server.httpd.shutdown()
    server.httpd.server_close()


def http_bridge(server: Server, **overrides: Any) -> Bridge:
    bridge = Bridge(bridge_args(url=server.url, **overrides))
    bridge.app = FakeApp(running=True)
    return bridge


def test_http_headers_and_session(home, server, capsys) -> None:
    (home / ".env").write_text("export ANKIMCP_API_KEY=abc\n")
    bridge = http_bridge(server, token_env="ANKIMCP_API_KEY")
    bridge.handle(request(1, "tools/call"))
    progress = {"jsonrpc": "2.0", "method": "notifications/progress"}
    assert output(capsys) == [
        progress,
        {"jsonrpc": "2.0", "id": 1, "result": {"ok": 1}},
    ]
    assert [m for m, _ in server.requests] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/call",
    ]
    assert set(server.headers("Authorization")) == {"Bearer abc"}
    assert server.headers("Mcp-Session-Id") == [None, "s1", "s1", "s1"]
    assert server.headers("MCP-Protocol-Version") == [None, "v1", "v1", "v1"]
    assert set(server.headers("Accept")) == {"application/json, text/event-stream"}
    # The session expires: initialize starts a new one
    server.sessions.clear()
    server.requests.clear()
    bridge.handle(request(2, "tools/call"))
    assert output(capsys)[-1] == {"jsonrpc": "2.0", "id": 2, "result": {"ok": 1}}
    assert [m for m, _ in server.requests][:2] == ["tools/call", "initialize"]
    assert server.headers("Mcp-Session-Id")[1:3] == [None, "s2"]
    assert server.headers("MCP-Protocol-Version")[1:3] == [None, "v1"]


def test_http_without_token(server, capsys) -> None:
    http_bridge(server).handle(request(1, "tools/call"))
    assert set(server.headers("Authorization")) == {None}


# Env file


@pytest.mark.parametrize(
    "text, expected",
    [
        ("export ANKIMCP_API_KEY=abc\n", "abc"),
        ("ANKIMCP_API_KEY='abc'\n", "abc"),
        ('export ANKIMCP_API_KEY="abc"\n', "abc"),
        ("  export ANKIMCP_API_KEY=abc  \n", "abc"),
        ("export\tANKIMCP_API_KEY=abc\n", "abc"),
        ("export A=1\nexport ANKIMCP_API_KEY=abc\n", "abc"),
        ("export ANKIMCP_API_KEY2=x\nexport X_ANKIMCP_API_KEY=x\n", None),
        ("export OTHER=x\n", None),
        (None, None),
    ],
)
def test_read_env_file(home, text, expected) -> None:
    if text is not None:
        (home / ".env").write_text(text)
    assert read_env_file("ANKIMCP_API_KEY") == expected


# Files


def test_load_json_of_missing_or_corrupt_file(tmp_path) -> None:
    assert load_json(tmp_path / "missing.json") == {}
    (tmp_path / "corrupt.json").write_text("not json")
    assert load_json(tmp_path / "corrupt.json") == {}


def test_save_json_creates_dirs_and_leaves_no_tmp(tmp_path) -> None:
    path = tmp_path / "a" / "b" / "x.json"
    save_json(path, {"k": 1})
    assert load_json(path) == {"k": 1}
    assert os.listdir(path.parent) == ["x.json"]


# Bridge processes of an app write the same files
def test_save_json_from_processes_at_once(tmp_path) -> None:
    path = tmp_path / "x.json"
    code = (
        f"import sys; sys.path.insert(0, {str(DIR)!r}); import app_bridge, pathlib\n"
        f"for i in range(300): app_bridge.save_json(pathlib.Path({str(path)!r}), {{}})"
    )
    procs = [subprocess.Popen([sys.executable, "-c", code]) for _ in range(3)]
    assert [proc.wait(timeout=30) for proc in procs] == [0, 0, 0]


# Bridge processes of an app read the files that others write
def test_save_json_never_shows_partial_file(tmp_path) -> None:
    path = tmp_path / "x.json"
    data = {"k": "x" * 1_000_000}
    save_json(path, data)
    stop = threading.Event()

    def write() -> None:
        while not stop.is_set():
            save_json(path, data)

    writer = threading.Thread(target=write)
    writer.start()
    try:
        for _ in range(200):
            assert load_json(path) == data
    finally:
        stop.set()
        writer.join()


# lsappinfo


def test_app_is_found_and_front_by_asn(shims, monkeypatch) -> None:
    asn = {"find": "ASN:0x0-0x1d01d", "front": "ASN:0x0-0x2"}
    script = 'case "$1" in find) echo "\\"App\\" $FIND:";; front) echo "$FRONT:";; esac'
    write_shim(shims, "lsappinfo", script)
    monkeypatch.setenv("FIND", asn["find"])
    monkeypatch.setenv("FRONT", asn["front"])
    app = App(APP_ID)
    assert app.running_asn() == asn["find"]
    assert app.is_front() is False
    monkeypatch.setenv("FRONT", asn["find"])
    assert app.is_front() is True
    assert (shims / "lsappinfo.log").read_text().startswith(f"find bundleid={APP_ID}\n")


def test_app_not_running(shims) -> None:
    app = App(APP_ID)
    assert app.running_asn() is None
    assert app.is_front() is False


# Process


def test_stdio_process(home, shims) -> None:
    write_cache(home)
    save_json(state_path(home), {"launched": True})
    args = ["--app", APP_ID, "--url", "http://127.0.0.1:9/"]
    with (
        subprocess.Popen(
            [sys.executable, str(DIR / "app_bridge.py"), *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc,
        killed_after(proc),
    ):
        assert proc.stdin is not None and proc.stdout is not None
        lines = [
            request(1, "initialize"),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request(2, "tools/list"),
            request(3, "ping"),
        ]
        proc.stdin.write("".join(json.dumps(m) + "\n" for m in lines).encode())
        proc.stdin.flush()
        replies = {}
        for _ in range(3):
            reply = json.loads(proc.stdout.readline())
            replies[reply["id"]] = reply["result"]
        assert replies == {1: INIT, 2: TOOLS, 3: {}}
        # Closed by the client: no more replies, and the app stays
        proc.stdin.close()
        assert proc.wait(timeout=app_bridge.POLL_SEC - 1) == 0
        assert proc.stdout.read() == b""
        assert not (shims / "osascript.log").exists()
        assert not (shims / "open.log").exists()
