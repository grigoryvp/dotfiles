import asyncio
from types import SimpleNamespace

import iterm2
import pytest
import startup
from fake_iterm import FakeTab, FakeWindow, until


# Runs the script with these windows, then replaces them with each of the next
# ones, as if a session was created.
def run(monkeypatch: pytest.MonkeyPatch, windows: list, *changes: list) -> None:
    app = SimpleNamespace(windows=windows)

    async def get_app(connection):
        return app

    async def scenario() -> None:
        created: asyncio.Queue[str] = asyncio.Queue()
        waiting = 0

        class Monitor:
            def __init__(self, connection):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def async_get(self) -> str:
                nonlocal waiting
                waiting += 1
                return await created.get()

        monkeypatch.setattr(iterm2, "NewSessionMonitor", Monitor)
        script = asyncio.create_task(startup.main(None))
        await until(lambda: waiting == 1)
        for count, change in enumerate(changes, 2):
            app.windows = change
            created.put_nowait("session")
            await until(lambda count=count: waiting == count)
        script.cancel()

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
