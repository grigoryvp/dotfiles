import asyncio
import json
from pathlib import Path

import bookmarks
import pytest
from fake_iterm import FakeTab, FakeWindow, finished, run_rpc, start, until


@pytest.fixture
def config(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("dotfiles", "other"):
        (tmp_path / name).mkdir()
    path = tmp_path / "bookmarks.json"
    write(path, cdc=("config", "~/dotfiles"), cdz=("z", "~/missing"))
    monkeypatch.setattr(bookmarks, "CONFIG_PATH", path)
    return path


def write(config: Path, **entries: tuple[str, str]) -> None:
    text = {c: {"tab": tab, "path": path} for c, (tab, path) in entries.items()}
    config.write_text(json.dumps(text))


def user_tab() -> FakeTab:
    return FakeTab("mine", ["/elsewhere"])


def go(monkeypatch, posts, window: FakeWindow, command: str = "cdc") -> dict:
    return run_rpc(
        monkeypatch, posts, bookmarks, [window], "bookmarks_go", command=command
    )


def test_opens_missing_tab(config, monkeypatch, posts):
    window = FakeWindow([user_tab()])
    finish = go(monkeypatch, posts, window)
    assert (finish["title"], finish["ok"]) == ("bookmarks GO cdc", True)
    path = str(config.parent / "dotfiles")
    [_, tab] = window.tabs
    assert tab.variables == {"titleOverride": "config", "user.bookmark": path}
    assert [s.path for s in tab.sessions] == [path] * 3
    assert [s.typed for s in tab.sessions] == [["claude"], [], []]
    assert tab.sessions[0].active


def test_focuses_marked_tab(config, monkeypatch, posts):
    # The marker wins over the title and the current directory.
    path = str(config.parent / "dotfiles")
    window = FakeWindow([user_tab(), FakeTab("x", ["/elsewhere"], bookmark=path)])
    assert go(monkeypatch, posts, window)["ok"] is True
    [_, tab] = window.tabs
    assert tab.active
    assert tab.sessions[0].typed == []


def test_marks_restored_tab(config, monkeypatch, posts):
    path = str(config.parent / "dotfiles")
    window = FakeWindow([FakeTab("config", [path])])
    assert go(monkeypatch, posts, window)["ok"] is True
    [tab] = window.tabs
    assert tab.active
    assert tab.variables["user.bookmark"] == path
    assert tab.sessions[0].typed == []


# Calls the RPCs of one running script, waiting for all of them.
def go_all(monkeypatch, posts, window: FakeWindow, steps: list) -> None:
    async def main() -> None:
        rpcs = await start(monkeypatch, bookmarks, [window])
        done = 0
        for edit, commands in steps:
            edit()
            for command in commands:
                await rpcs["bookmarks_go"](command=command)
            done += len(commands)
            await until(lambda count=done: len(finished(posts)) == count)

    asyncio.run(main())
    assert all(p["ok"] for p in finished(posts))


def test_concurrent_calls_open_one_tab(config, monkeypatch, posts):
    window = FakeWindow([user_tab()])
    go_all(monkeypatch, posts, window, [(lambda: None, ["cdc", "cdc"])])
    [_, tab] = window.tabs
    assert tab.sessions[0].typed == ["claude"]


def test_config_edits_need_no_restart(config, monkeypatch, posts):
    window = FakeWindow([user_tab()])
    renamed = {"cdn": ("new", "~/dotfiles")}
    moved = {"cdn": ("new", "~/other")}
    steps = [
        (lambda: None, ["cdc"]),
        (lambda: write(config, **renamed), ["cdn"]),
        (lambda: write(config, **moved), ["cdn"]),
    ]
    go_all(monkeypatch, posts, window, steps)
    home = config.parent
    assert [t.variables.get("user.bookmark") for t in window.tabs[1:]] == [
        str(home / "dotfiles"),
        str(home / "other"),
    ]


def test_failures(config, monkeypatch, posts):
    window = FakeWindow([user_tab()])

    def failure(command: str) -> str:
        posts.clear()
        finish = go(monkeypatch, posts, window, command)
        assert finish["ok"] is False
        assert len(window.tabs) == 1
        return finish["text"]

    assert failure("nope") == "no nope in bookmarks.json"
    assert failure("cdz") == f"no directory {config.parent / 'missing'}"
    config.write_text("{")
    assert "JSONDecodeError" in failure("cdc")
    config.unlink()
    assert "FileNotFoundError" in failure("cdc")
