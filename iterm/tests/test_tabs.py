import asyncio
from pathlib import Path
from types import SimpleNamespace

import tabs
from fake_iterm import FakeTab

DIRECTORY = Path("/w/repo--x")
MARKER = "user.worktree"


def restored_tab(*windows: list[FakeTab], title: str = "repo") -> FakeTab | None:
    app = SimpleNamespace(windows=[SimpleNamespace(tabs=group) for group in windows])
    return asyncio.run(tabs.find_restored_tab(app, MARKER, DIRECTORY, title))


def test_find_restored_tab():
    path = str(DIRECTORY)
    linked = FakeTab("repo", [path], worktree="/elsewhere")
    other_title = FakeTab("other", [path])
    untitled = FakeTab(None, [path])
    other_dir = FakeTab("repo", ["/elsewhere"])
    restored = FakeTab("repo", ["/elsewhere", path])
    second = FakeTab("repo", [path])
    skipped = [linked, other_title]
    assert restored_tab(skipped, [untitled, other_dir, restored, second]) is restored
    assert restored_tab(skipped) is None
    assert restored_tab([untitled, other_dir]) is None


def test_find_tabs_by_marker():
    path = str(DIRECTORY)
    marked = FakeTab("a", [path], worktree=path)
    window = SimpleNamespace(tabs=[FakeTab("b", [path], bookmark=path), marked])
    app = SimpleNamespace(windows=[window])
    assert asyncio.run(tabs.find_tabs(app, MARKER, DIRECTORY)) == [marked]


# HTML titles, and a backslash would start interpolation.
def test_title_is_escaped():
    path = str(DIRECTORY)
    raw = FakeTab("<a\\b>", [path])
    escaped = FakeTab("&lt;a\\\\b&gt;", [path])
    assert restored_tab([raw, escaped], title="<a\\b>") is escaped
