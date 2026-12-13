#!/usr/bin/env python3
# Script Reloader: restarts the AutoLaunch scripts whose code changed after
# they started, through their items in the Scripts menu. Called via
# AppleScript `invoke API expression` by the Wox plugin
# (wox/plugins/single-file/iterm.py). See specs/reload.spec.md.
import ast
import asyncio
import os
import time
from pathlib import Path

import iterm2

# In the same AutoLaunch dir, which Python puts on sys.path.
import workflow
from workflow import (
    finish_command,
    log,
    notify,
    report,
    retract,
    run_cli,
    run_command,
    run_in_background,
)

# Not resolved: the Scripts menu and `ps` show the path iTerm launched with.
SELF = Path(os.path.abspath(__file__))
AUTOLAUNCH = SELF.parent
# iTerm rebuilds the Scripts menu on changes in this folder, but doesn't see
# those behind its AutoLaunch symlink into dotfiles.
WATCHED_DIR = Path.home() / "Library" / "Application Support" / "iTerm2" / "Scripts"
MENU_TIMEOUT_SEC = 5
CHECK_INTERVAL_SEC = 60
NOTIFICATION = "iterm.reload.stale"
STOP_TIMEOUT_SEC = 5
POLL_SEC = 0.1


def scripts() -> list[Path]:
    return sorted(p for p in AUTOLAUNCH.glob("*.py") if not p.name.startswith("."))


def local_imports(path: Path, stems: set[str]) -> set[str]:
    # A half-written script doesn't parse; only its own mtime counts then.
    try:
        tree = ast.parse(path.read_text(), str(path))
    except SyntaxError:
        return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module)
    return found & stems


# Returns the newest mtime of each script with the local modules it imports,
# and the names of the scripts that others import.
def code_mtimes(paths: list[Path]) -> tuple[dict[str, float], set[str]]:
    by_stem = {p.stem: p for p in paths}
    imports = {stem: local_imports(p, set(by_stem)) for stem, p in by_stem.items()}
    mtimes = {}
    for stem, path in by_stem.items():
        seen = {stem}
        todo = [stem]
        while todo:
            for dep in imports[todo.pop()] - seen:
                seen.add(dep)
                todo.append(dep)
        mtimes[path.name] = max(by_stem[s].stat().st_mtime for s in seen)
    imported = {f"{stem}.py" for deps in imports.values() for stem in deps}
    return mtimes, imported


# Start times of the scripts in "autolaunch" by name, from the output of
# `ps -o lstart=,args=` in the C locale.
def parse_start_times(output: str, autolaunch: Path) -> dict[str, float]:
    starts: dict[str, float] = {}
    # Found by its dir, since the path may have spaces, as iTerm's default
    # "Application Support" one does.
    prefix = f"{autolaunch}/"
    for line in output.splitlines():
        *date, args = line.split(None, 5)
        index = args.find(prefix)
        name = args[index + len(prefix) :]
        if len(date) != 5 or index < 0 or "/" in name or not name.endswith(".py"):
            continue
        start = time.mktime(time.strptime(" ".join(date), "%a %b %d %H:%M:%S %Y"))
        # iTerm's wrapper shell and the Python process.
        starts[name] = min(start, starts.get(name, start))
    return starts


async def start_times() -> dict[str, float] | None:
    output = await run_cli("ps", "-Ao", "lstart=,args=", env={"LC_ALL": "C"})
    return None if output is None else parse_start_times(output, AUTOLAUNCH)


# "started" is when a running script's code was loaded, "ran" the code
# mtime a stopped one last ran with, both by name.
def is_stale(
    name: str,
    running: bool,
    mtimes: dict[str, float],
    imported: set[str],
    started: dict[str, float],
    ran: dict[str, float],
) -> bool:
    if running:
        return mtimes[name] > started.get(name, 0)
    # Modules aren't scripts, though iTerm runs them too.
    return name not in imported and mtimes[name] > ran.get(name, 0)


async def main(connection: iterm2.Connection) -> None:
    workflow.init("reload")
    # iTerm runs the one-shot scripts (settings.py) along with this one, so
    # their current code is what ran last.
    ran, _ = code_mtimes(scripts())
    # Code of the scripts restarted or launched by `iterm reload`: a new
    # process may not be in `ps` yet.
    restarted: dict[str, float] = {}

    async def is_running(script: Path) -> bool:
        state = await iterm2.MainMenu.async_get_menu_item_state(connection, str(script))
        return state.checked

    async def in_menu(script: Path) -> bool:
        try:
            await is_running(script)
        except iterm2.MenuItemException:
            return False
        return True

    # A script added since iTerm started has no menu item until a rebuild.
    async def update_menu(paths: list[Path]):
        missing = [p for p in paths if not await in_menu(p)]
        if not missing:
            return
        trigger = WATCHED_DIR / ".reload"
        trigger.touch()
        trigger.unlink()
        deadline = time.monotonic() + MENU_TIMEOUT_SEC
        while missing and time.monotonic() < deadline:
            await asyncio.sleep(POLL_SEC)
            missing = [p for p in missing if not await in_menu(p)]

    # A script's menu item stops it if it's running and launches it otherwise.
    async def toggle(script: Path):
        await iterm2.MainMenu.async_select_menu_item(connection, str(script))

    async def restart(script: Path) -> bool:
        await toggle(script)
        deadline = time.monotonic() + STOP_TIMEOUT_SEC
        while await is_running(script):
            if time.monotonic() > deadline:
                report(f"{script.name} didn't stop")
                return False
            await asyncio.sleep(POLL_SEC)
        await toggle(script)
        return True

    # Returns the scripts whose code changed, each with whether it runs, and
    # the code mtimes.
    async def stale_scripts() -> (
        tuple[list[tuple[Path, bool]], dict[str, float]] | None
    ):
        paths = scripts()
        mtimes, imported = code_mtimes(paths)
        starts = await start_times()
        if starts is None:
            return None
        await update_menu(paths)
        started = {
            name: max(starts.get(name, 0), restarted.get(name, 0)) for name in mtimes
        }
        stale = []
        for path in paths:
            name = path.name
            try:
                running = await is_running(path)
            except iterm2.MenuItemException as error:
                report(f"{name}: {error}")
                continue
            if is_stale(name, running, mtimes, imported, started, ran):
                stale.append((path, running))
        return stale, mtimes

    # Posted on every check, so a notification deleted by the user comes back
    # while the scripts stay stale.
    async def check_stale():
        found = await stale_scripts()
        if found is None:
            return
        names = [path.name for path, _ in found[0]]
        if not names:
            retract(NOTIFICATION)
            return
        text = f"iTerm scripts changed: {', '.join(names)}. Run `iterm reload`"
        if SELF.name in names:
            text += f", then restart {SELF.name} by hand"
        notify(NOTIFICATION, text)

    async def watch_stale():
        while True:
            try:
                await check_stale()
            # E.g. a half-written script doesn't parse; the loop must go on.
            except Exception as error:  # noqa: BLE001
                log(f"stale check failed: {error!r}")
            await asyncio.sleep(CHECK_INTERVAL_SEC)

    async def reload_now():
        found = await stale_scripts()
        if found is None:
            return
        stale, mtimes = found
        reloaded = []
        manual = []
        for path, running in stale:
            name = path.name
            if not running:
                await toggle(path)
                ran[name] = mtimes[name]
                # Not only one-shots: e.g. a script added since iTerm started.
                restarted[name] = mtimes[name]
                reloaded.append(name)
            # Stopping itself would end this coroutine before the launch.
            elif path == SELF:
                manual.append(name)
            elif await restart(path):
                restarted[name] = mtimes[name]
                reloaded.append(name)
        parts = [", ".join(reloaded) or "nothing changed"]
        if manual:
            parts.append(f"restart by hand: {', '.join(manual)}")
        await finish_command("; ".join(parts))
        await check_stale()

    @iterm2.RPC
    async def iterm_reload():
        run_command("iterm RELOAD", reload_now())

    await iterm_reload.async_register(connection)
    run_in_background(watch_stale())


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_forever(main)
