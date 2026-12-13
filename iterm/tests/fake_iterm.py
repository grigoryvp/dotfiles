# Fake iTerm for running the scripts' main() without iTerm: RPCs are
# registered by name for the test to call, the Scripts menu and `ps` are
# state of the fake.
import asyncio
import os
import time
from collections.abc import Callable
from pathlib import Path

import iterm2
import pytest
import workflow


class FakeITerm:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, autolaunch: Path = Path()):
        self.autolaunch = autolaunch
        self.rpcs: dict[str, Callable] = {}
        # Scripts menu items by script name: whether checked.
        self.checked: dict[str, bool] = {}
        # Script name -> process start epoch, as `ps` lists them.
        self.ps: dict[str, float] = {}
        # Scripts launched and stopped through the menu, in order.
        self.launched: list[str] = []
        self.stopped: list[str] = []
        # Scripts that exit right after a launch.
        self.one_shot: set[str] = set()
        # Scripts whose menu item doesn't stop them.
        self.stuck: set[str] = set()
        # Scripts whose new process isn't in `ps` yet.
        self.ps_lag: set[str] = set()
        # Scripts without a menu item until the watched folder changes and
        # the menu is rebuilt, after this many state reads.
        self.pending: set[str] = set()
        self.rebuild_reads = 2
        self.watched: Path | None = None
        self._watched_mtime = 0
        self._reads_since_change = 0
        # A stopped script keeps its checkmark for this many state reads.
        self.stop_reads = 2
        self._stopping: dict[str, int] = {}

        # Keeps the post loop out of the event loop; posts go to the "posts"
        # fixture.
        monkeypatch.setattr(workflow, "_source", workflow._source)
        monkeypatch.setattr(
            workflow, "init", lambda source: setattr(workflow, "_source", source)
        )
        monkeypatch.setattr(iterm2, "RPC", self._rpc)
        monkeypatch.setattr(iterm2, "MainMenu", self)

    def _rpc(self, func: Callable) -> Callable:
        async def async_register(connection) -> None:
            self.rpcs[func.__name__] = func

        func.async_register = async_register  # type: ignore[attr-defined]
        return func

    # iTerm rebuilds the menu when the watched folder changes.
    def watch(self, folder: Path) -> None:
        os.utime(folder, ns=(0, 0))
        self.watched = folder
        self._watched_mtime = folder.stat().st_mtime_ns

    def add(self, name: str, start: float | None = None) -> None:
        self.checked[name] = start is not None
        if start is not None:
            self.ps[name] = start

    def _rebuilt(self) -> bool:
        if self.watched is None:
            return False
        if self.watched.stat().st_mtime_ns == self._watched_mtime:
            return False
        self._reads_since_change += 1
        return self._reads_since_change > self.rebuild_reads

    def _name(self, identifier: str) -> str:
        path = Path(identifier)
        if path.parent == self.autolaunch:
            if path.name in self.pending and self._rebuilt():
                self.checked.update(dict.fromkeys(self.pending, False))
                self.pending.clear()
            if path.name in self.checked:
                return path.name
        raise iterm2.MenuItemException("BAD_IDENTIFIER")

    async def async_get_menu_item_state(self, connection, identifier: str):
        name = self._name(identifier)
        if name in self._stopping:
            self._stopping[name] -= 1
            if self._stopping[name] < 0:
                del self._stopping[name]
                self.checked[name] = False
                self.ps.pop(name, None)
        return iterm2.MenuItemState(self.checked[name], True)

    async def async_select_menu_item(self, connection, identifier: str) -> None:
        name = self._name(identifier)
        if name in self._stopping:
            return
        if self.checked[name]:
            self.stopped.append(name)
            if name not in self.stuck:
                self._stopping[name] = self.stop_reads
            return
        self.launched.append(name)
        if name in self.one_shot:
            return
        self.checked[name] = True
        if name not in self.ps_lag:
            self.ps[name] = time.time()

    def ps_output(self) -> str:
        return "".join(
            f"{time.strftime('%a %b %d %H:%M:%S %Y', time.localtime(start))}"
            f"     /usr/bin/python3 {self.autolaunch / name}\n"
            for name, start in self.ps.items()
        )


# Polls the condition while the code under test runs in the same loop.
async def until(condition: Callable[[], object], timeout: float = 5) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("timed out")
        await asyncio.sleep(0.01)
