import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import iterm2
import new_tab
import pytest

AUTOLAUNCH = Path(new_tab.__file__).parent


# Opens a tab as iTerm does: some state reads after the menu item was selected.
class FakeMenuITerm:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, tabs: int, opens: bool = True):
        self.tabs = [SimpleNamespace(tab_id=str(i)) for i in range(tabs)]
        self.opens = opens
        self.reads_left: int | None = None
        # Menu items, each with the tab selected at that time.
        self.selected: list[tuple[str, str | None]] = []
        self.rpc = None

        def rpc(func):
            async def async_register(connection) -> None:
                self.rpc = func

            func.async_register = async_register
            return func

        monkeypatch.setattr(iterm2, "RPC", rpc)
        monkeypatch.setattr(iterm2, "MainMenu", self)
        monkeypatch.setattr(iterm2, "async_get_app", self.get_app)
        monkeypatch.setattr(new_tab, "POLL_SEC", 0)
        monkeypatch.setattr(new_tab, "TAB_TIMEOUT_SEC", 0.1)

    async def get_app(self, connection):
        if self.reads_left is not None and self.opens:
            self.reads_left -= 1
            if self.reads_left == 0:
                self.tabs.append(SimpleNamespace(tab_id="new"))
        if not self.tabs:
            return SimpleNamespace(windows=[], current_window=None)
        window = SimpleNamespace(tabs=list(self.tabs), current_tab=self.tabs[-1])
        return SimpleNamespace(windows=[window], current_window=window)

    async def async_select_menu_item(self, connection, identifier: str) -> None:
        self.selected.append((identifier, self.tabs[-1].tab_id if self.tabs else None))
        if identifier == "New Tab":
            self.reads_left = 3

    def press(self) -> list[tuple[str, str | None]]:
        async def scenario() -> None:
            await new_tab.main(None)
            await self.rpc()

        asyncio.run(scenario())
        return self.selected


def test_asks_for_the_title_of_the_new_tab(monkeypatch):
    iterm = FakeMenuITerm(monkeypatch, tabs=2)
    assert iterm.press() == [("New Tab", "1"), ("Edit Tab Title", "new")]


def test_leaves_the_only_tab_to_startup(monkeypatch):
    assert FakeMenuITerm(monkeypatch, tabs=0).press() == [("New Tab", None)]


def test_keeps_the_old_title_without_a_new_tab(monkeypatch):
    iterm = FakeMenuITerm(monkeypatch, tabs=1, opens=False)
    assert iterm.press() == [("New Tab", "0")]


# settings.py runs on import, so it's only read.
def test_bound_functions_exist():
    settings = (AUTOLAUNCH / "settings.py").read_text()
    bound = set(re.findall(r'^\w+_FUNCTION = "(\w+)"', settings, re.MULTILINE))
    scripts = "".join(p.read_text() for p in AUTOLAUNCH.glob("*.py"))
    served = set(re.findall(r"@iterm2\.RPC\n\s+async def (\w+)\(", scripts))
    assert "custom_new_tab" in bound
    assert bound <= served
