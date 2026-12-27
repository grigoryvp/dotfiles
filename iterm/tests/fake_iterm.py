# Fake iTerm for running the scripts' main() without iTerm: RPCs are
# registered by name for the test to call, the Scripts menu and `ps` are
# state of the fake.
import asyncio
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace

import iterm2
import pytest
import tabs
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


# Stand-ins for the iTerm API objects the scripts read and change.
class FakeSession:
    def __init__(self, path: str):
        self.path = path
        self.typed: list[str] = []
        self.active = False

    async def async_get_variable(self, name: str) -> str | None:
        return self.path if name == "path" else None

    async def async_send_text(self, text: str) -> None:
        self.typed.append(text)

    async def async_activate(self) -> None:
        self.active = True


class FakeTab:
    # Keywords are user variables: worktree="/x" is user.worktree.
    def __init__(self, title: str | None, paths: list[str], **user: str):
        self.variables: dict[str, str | None] = {"titleOverride": title}
        self.variables.update({f"user.{name}": v for name, v in user.items()})
        self.sessions = [FakeSession(path) for path in paths]
        self.current_session = self.sessions[0] if self.sessions else None
        self.active = False

    async def async_get_variable(self, name: str) -> str | None:
        return self.variables.get(name)

    async def async_set_variable(self, name: str, value: str) -> None:
        self.variables[name] = value

    async def async_set_title(self, title: str) -> None:
        self.variables["titleOverride"] = title

    async def async_activate(self) -> None:
        self.active = True


class FakeWindow:
    def __init__(self, tabs: list[FakeTab]):
        self.tabs = tabs
        self.current_tab = tabs[0] if tabs else None

    async def async_create_tab(self, profile_customizations=None) -> FakeTab:
        directory = json.loads(profile_customizations.values["Working Directory"])
        tab = FakeTab(None, [directory])
        self.tabs.append(tab)
        return tab


# Starts the script's main() with these windows and returns its RPCs by name.
async def start(
    monkeypatch: pytest.MonkeyPatch, script: ModuleType, windows: list[FakeWindow]
) -> dict[str, Callable]:
    iterm = FakeITerm(monkeypatch)
    app = SimpleNamespace(windows=windows, current_window=windows[0])

    async def activate(**kwargs) -> None:
        pass

    app.async_activate = activate

    async def get_app(connection):
        return app

    async def split(window, tab, session, profile_customizations=None):
        # Lets concurrent calls interleave, as the real API does.
        await asyncio.sleep(0)
        pane = FakeSession(session.path)
        tab.sessions.append(pane)
        return pane

    monkeypatch.setattr(iterm2, "async_get_app", get_app)
    monkeypatch.setattr(tabs, "split_with_bottom_pane", split)
    monkeypatch.setattr(tabs, "split_with_right_pane", split)
    await script.main(None)
    return iterm.rpcs


def finished(posts: list[dict]) -> list[dict]:
    return [p for p in posts if p["command"] == "task_finish"]


# Calls one RPC of the script and returns the finished command's task_finish.
def run_rpc(
    monkeypatch: pytest.MonkeyPatch,
    posts: list[dict],
    script: ModuleType,
    windows: list[FakeWindow],
    rpc: str,
    **kwargs,
) -> dict:
    async def main() -> dict:
        rpcs = await start(monkeypatch, script, windows)
        await rpcs[rpc](**kwargs)
        await until(lambda: finished(posts), 30)
        return finished(posts)[0]

    return asyncio.run(main())
