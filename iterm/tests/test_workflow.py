import asyncio

import workflow


def run_command(coro_fn) -> None:
    async def main():
        workflow.run_command("cmd X", coro_fn())
        while workflow._background:
            await asyncio.sleep(0)

    asyncio.run(main())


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
