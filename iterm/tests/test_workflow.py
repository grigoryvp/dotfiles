import asyncio
import http.server
import json
import socket
import threading
import time
from typing import ClassVar

import pytest
import workflow


async def run_command_async(coro_fn) -> None:
    # Already running, such as the endless _post_loop() of init()
    running = set(workflow._background)
    workflow.run_command("cmd X", coro_fn())
    while workflow._background - running:
        await asyncio.sleep(0)


def run_command(coro_fn) -> None:
    asyncio.run(run_command_async(coro_fn))


def of(posts: list[dict], command: str) -> list[dict]:
    return [p for p in posts if p["command"] == command]


def logged(posts: list[dict]) -> list[str]:
    return [p["text"] for p in of(posts, "log")]


def test_command_lifecycle(posts):
    async def command():
        workflow.progress("step")
        await workflow.finish_command("details")

    run_command(command)
    tasks = [p for p in posts if p["command"].startswith("task_")]
    assert [p["command"] for p in tasks] == [
        "task_start",
        "task_progress",
        "task_finish",
    ]
    assert {p["id"] for p in tasks} == {tasks[0]["id"]}
    # A task recreated from any update keeps its title.
    assert {p["title"] for p in tasks} == {"cmd X"}
    assert tasks[2]["ok"] is True
    assert tasks[2]["text"] == "details"
    assert logged(posts) == ["cmd X: started", "cmd X: step", "cmd X: details"]


def test_first_failure_wins(posts):
    async def command():
        workflow.report("first")
        workflow.report("second")
        await workflow.finish_command("done anyway")

    run_command(command)
    finishes = of(posts, "task_finish")
    assert len(finishes) == 1
    assert finishes[0]["ok"] is False
    assert finishes[0]["text"] == "first"
    # Later failures aren't lost.
    assert "second" in logged(posts)


def test_command_without_outcome_succeeds(posts):
    async def command():
        pass

    run_command(command)
    [finish] = of(posts, "task_finish")
    assert finish["ok"] is True
    assert finish["text"] == ""


def test_exception_fails_command(posts):
    async def command():
        raise RuntimeError("boom")

    run_command(command)
    [finish] = of(posts, "task_finish")
    assert finish["ok"] is False
    assert "boom" in finish["text"]


def test_multiline_failure_is_one_line(posts):
    async def command():
        workflow.fail_command("a\nb")

    run_command(command)
    assert of(posts, "task_finish")[0]["text"] == "a | b"
    assert "cmd X: a | b" in logged(posts)


def test_report_outside_command_only_logs(posts):
    workflow.report("periodic failure")
    assert [p["command"] for p in posts] == ["log"]


def test_notifications_are_not_logged(posts):
    workflow.notify("test.id", "text")
    workflow.retract("test.id")
    assert [p["command"] for p in posts] == ["notify", "retract"]


def test_send_swallows_errors(monkeypatch):
    # Nothing listens on the discard port.
    monkeypatch.setattr(workflow, "HAMMERSPOON_URL", "http://127.0.0.1:9")
    workflow._send({"command": "log", "source": "test", "text": "x"})


def test_progress_and_report_after_finish_only_log(posts):
    async def command():
        await workflow.finish_command("done")
        workflow.progress("late")
        workflow.report("later")

    run_command(command)
    tasks = [p["command"] for p in posts if p["command"].startswith("task_")]
    assert tasks == ["task_start", "task_finish"]
    assert of(posts, "task_finish")[0]["ok"] is True
    assert logged(posts)[-2:] == ["late", "later"]


@pytest.fixture
def sent(monkeypatch) -> list[dict]:
    bodies: list[dict] = []

    # The first send is slow: the next ones must wait for it.
    def send(body: dict) -> None:
        if not bodies:
            time.sleep(0.05)
        bodies.append(body)

    monkeypatch.setattr(workflow, "_send", send)
    # Restored after the test, as init() changes them.
    monkeypatch.setattr(workflow, "_queue", None)
    monkeypatch.setattr(workflow, "_source", "iterm")
    return bodies


async def wait_for(bodies: list[dict], count: int) -> None:
    deadline = time.monotonic() + 2
    while len(bodies) < count and time.monotonic() < deadline:
        await asyncio.sleep(0.01)


def test_queue_keeps_order(sent):
    async def command():
        workflow.progress("s")

    async def main():
        workflow.init("gm")
        await run_command_async(command)
        await wait_for(sent, 6)

    asyncio.run(main())
    assert [b["command"] for b in sent] == [
        "task_start",
        "log",
        "log",
        "task_progress",
        "log",
        "task_finish",
    ]
    assert [b["text"] for b in sent if b["command"] == "log"] == [
        "cmd X: started",
        "cmd X: s",
        "cmd X: done",
    ]
    assert {b["source"] for b in sent} == {"gm"}


def test_queue_keeps_order_of_posts(sent):
    async def main():
        workflow.init("gm")
        for text in "abc":
            workflow.log(text)
        await wait_for(sent, 3)

    asyncio.run(main())
    assert [b["text"] for b in sent] == ["a", "b", "c"]


def test_post_before_init_prints(monkeypatch, capsys):
    monkeypatch.setattr(workflow, "_queue", None)
    workflow.log("x")
    assert "observability: {'command': 'log'" in capsys.readouterr().out


# Answers POSTs with "status", keeping the requests.
@pytest.fixture
def hammerspoon(monkeypatch):
    class Handler(http.server.BaseHTTPRequestHandler):
        status = 200
        requests: ClassVar[list[tuple[str, bytes]]] = []

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            Handler.requests.append((self.command, self.rfile.read(length)))
            self.send_response(Handler.status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # The system proxy settings must not get the request.
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setattr(
        workflow, "HAMMERSPOON_URL", f"http://127.0.0.1:{server.server_port}"
    )
    yield Handler
    server.shutdown()
    server.server_close()


def test_send_posts_json(hammerspoon, capsys):
    body = {"command": "log", "source": "test", "text": "x"}
    workflow._send(body)
    [(method, data)] = hammerspoon.requests
    assert method == "POST"
    assert json.loads(data) == body
    assert "failed" not in capsys.readouterr().out


def test_send_swallows_http_errors(hammerspoon, capsys):
    hammerspoon.status = 400
    workflow._send({"command": "log", "source": "test", "text": "x"})
    assert len(hammerspoon.requests) == 1
    assert "observability log failed" in capsys.readouterr().out


def test_send_swallows_timeout(monkeypatch, capsys):
    # Accepts connections, but never answers.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        monkeypatch.setenv("no_proxy", "*")
        monkeypatch.setattr(workflow, "HAMMERSPOON_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setattr(workflow, "POST_TIMEOUT_SEC", 0.1)
        start = time.monotonic()
        workflow._send({"command": "log", "source": "test", "text": "x"})
        assert time.monotonic() - start < 1
    assert "observability log failed" in capsys.readouterr().out


def test_command_alerts_its_outcome(posts):
    async def succeed():
        await workflow.finish_command()

    async def fail():
        workflow.report("broken")

    async def main():
        for coro_fn in (succeed, fail):
            running = set(workflow._background)
            workflow.run_command("cmd X", coro_fn(), alert=True)
            while workflow._background - running:
                await asyncio.sleep(0)

    asyncio.run(main())
    assert [p["text"] for p in of(posts, "alert")] == [
        "cmd X: done",
        "cmd X: broken",
    ]
    posts.clear()
    run_command(succeed)
    assert of(posts, "alert") == []
