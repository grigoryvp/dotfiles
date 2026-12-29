import asyncio
from types import SimpleNamespace

import iterm2
import pytest
import startup
from fake_iterm import FakeTab, FakeWindow


def run(monkeypatch: pytest.MonkeyPatch, windows: list, opens: list | None = None):
    app = SimpleNamespace(windows=windows)

    async def get_app(connection):
        return app

    async def scenario():
        script = asyncio.create_task(startup.main(None))
        await asyncio.sleep(0.03)
        app.windows = opens or windows
        await script

    monkeypatch.setattr(iterm2, "async_get_app", get_app)
    monkeypatch.setattr(startup, "POLL_SEC", 0.01)
    monkeypatch.setattr(startup, "WINDOW_TIMEOUT_SEC", 0.2)
    asyncio.run(scenario())


def title(tab: FakeTab) -> str | None:
    return tab.variables["titleOverride"]


def test_names_the_only_tab(monkeypatch):
    tab = FakeTab(None, ["/w"])
    run(monkeypatch, [FakeWindow([tab])])
    assert title(tab) == "main"


def test_waits_for_the_window(monkeypatch):
    tab = FakeTab(None, ["/w"])
    run(monkeypatch, [], opens=[FakeWindow([tab])])
    assert title(tab) == "main"


def test_gives_up_without_a_window(monkeypatch):
    run(monkeypatch, [])


def test_keeps_other_tabs(monkeypatch):
    named = FakeTab("repo", ["/w"])
    run(monkeypatch, [FakeWindow([named])])
    assert title(named) == "repo"
    several = [FakeTab(None, ["/w"]), FakeTab(None, ["/w"])]
    run(monkeypatch, [FakeWindow([tab]) for tab in several])
    assert [title(tab) for tab in several] == [None, None]
