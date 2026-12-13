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
from workflow import finish_command, report, run_cli, run_command

# Not resolved: the Scripts menu and `ps` show the path iTerm launched with.
SELF = Path(os.path.abspath(__file__))
AUTOLAUNCH = SELF.parent
LOG_PATH = Path.home() / ".cache" / "grigoryvp-reload" / "reload.log"
# The other scripts report through it.
FIRST = "status.py"
# iTerm rebuilds the Scripts menu on changes in this folder, but doesn't see
# those behind its AutoLaunch symlink into dotfiles.
WATCHED_DIR = Path.home() / "Library" / "Application Support" / "iTerm2" / "Scripts"
MENU_TIMEOUT_SEC = 5
STOP_TIMEOUT_SEC = 5
POLL_SEC = 0.1


def scripts() -> list[Path]:
    paths = [p for p in AUTOLAUNCH.glob("*.py") if not p.name.startswith(".")]
    return sorted(paths, key=lambda p: (p.name != FIRST, p.name))


def local_imports(path: Path, stems: set[str]) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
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


# Start times of the AutoLaunch scripts' processes, by script name.
async def start_times() -> dict[str, float] | None:
    # `lstart` is in the C locale's format.
    output = await run_cli("ps", "-Ao", "lstart=,args=", env={"LC_ALL": "C"})
    if output is None:
        return None
    starts: dict[str, float] = {}
    for line in output.splitlines():
        *date, args = line.split(None, 5)
        script = Path(args.rsplit(" ", 1)[-1])
        if len(date) != 5 or script.parent != AUTOLAUNCH:
            continue
        start = time.mktime(time.strptime(" ".join(date), "%a %b %d %H:%M:%S %Y"))
        # iTerm's wrapper shell and the Python process.
        starts[script.name] = min(start, starts.get(script.name, start))
    return starts


async def main(connection):
    workflow.init(connection, LOG_PATH)
    # iTerm runs the one-shot scripts (settings.py) along with this one, so
    # their current code is what ran last.
    ran, _ = code_mtimes(scripts())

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

    async def reload_now():
        paths = scripts()
        mtimes, imported = code_mtimes(paths)
        starts = await start_times()
        if starts is None:
            return
        await update_menu(paths)
        reloaded = []
        manual = []
        for path in paths:
            name = path.name
            try:
                running = await is_running(path)
            except iterm2.MenuItemException as error:
                report(f"{name}: {error}")
                continue
            if running:
                # Missing from `ps` only if it's exiting; a restart is harmless.
                if mtimes[name] <= starts.get(name, 0):
                    continue
                # Stopping itself would end this coroutine before the launch.
                if path == SELF:
                    manual.append(name)
                elif await restart(path):
                    reloaded.append(name)
            # Modules aren't scripts, though iTerm runs them too.
            elif name not in imported and mtimes[name] > ran.get(name, 0):
                await toggle(path)
                ran[name] = mtimes[name]
                reloaded.append(name)
        parts = [", ".join(reloaded) or "nothing changed"]
        if manual:
            parts.append(f"restart by hand: {', '.join(manual)}")
        await finish_command("; ".join(parts))

    @iterm2.RPC
    async def iterm_reload():
        run_command("iterm RELOAD", reload_now())

    await iterm_reload.async_register(connection)


iterm2.run_forever(main)
