import asyncio
from collections.abc import Callable
from types import SimpleNamespace

import iterm2
import pytest
import startup
from fake_iterm import FakeTab, FakeWindow


# Runs the script with these windows, then replaces them with each of the next
# ones, as if a session was created.
def run(monkeypatch: pytest.MonkeyPatch, windows: list, *changes: list) -> None:
    app = SimpleNamespace(windows=windows)

    async def get_app(connection):
        return app

    callbacks: list[Callable] = []

    async def subscribe(connection, callback) -> None:
        callbacks.append(callback)

    async def scenario() -> None:
        # Returns, or the script would outlive iTerm.
        await asyncio.wait_for(startup.main(None), 5)
        for change in changes:
            app.windows = change
            for callback in callbacks:
                await callback(None, None)

    monkeypatch.setattr(
        iterm2.notifications, "async_subscribe_to_new_session_notification", subscribe
    )
    monkeypatch.setattr(iterm2, "async_get_app", get_app)
    asyncio.run(scenario())


def title(tab: FakeTab) -> str | None:
    return tab.variables["titleOverride"]


def test_names_the_only_tab(monkeypatch):
    tab = FakeTab(None, ["/w"])
    run(monkeypatch, [FakeWindow([tab])])
    assert title(tab) == "main"


def test_names_the_tab_of_a_late_window(monkeypatch):
    tab = FakeTab(None, ["/w"])
    run(monkeypatch, [], [FakeWindow([tab])])
    assert title(tab) == "main"


def test_names_the_tab_opened_after_all_closed(monkeypatch):
    first, second, reopened = (FakeTab(None, ["/w"]) for _ in range(3))
    run(
        monkeypatch,
        [FakeWindow([first])],
        [FakeWindow([first, second])],
        [FakeWindow([reopened])],
    )
    assert [title(t) for t in (first, second, reopened)] == ["main", None, "main"]


def test_keeps_other_tabs(monkeypatch):
    named = FakeTab("repo", ["/w"])
    run(monkeypatch, [FakeWindow([named])])
    assert title(named) == "repo"
    several = [FakeTab(None, ["/w"]), FakeTab(None, ["/w"])]
    run(monkeypatch, [FakeWindow([tab]) for tab in several])
    assert [title(tab) for tab in several] == [None, None]
    split = FakeTab(None, ["/w", "/w"])
    run(monkeypatch, [FakeWindow([split])])
    assert title(split) is None


def test_survives_a_tab_closed_meanwhile(monkeypatch):
    class ClosedTab(FakeTab):
        async def async_set_title(self, title: str) -> None:
            raise iterm2.RPCException("closed")

    tab = FakeTab(None, ["/w"])
    run(monkeypatch, [FakeWindow([ClosedTab(None, ["/w"])])], [FakeWindow([tab])])
    assert title(tab) == "main"
