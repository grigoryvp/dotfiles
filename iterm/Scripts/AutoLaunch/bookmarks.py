#!/usr/bin/env python3
# Bookmarks: goes to the iTerm tab of a directory from bookmarks.json, opening
# it if missing. Called via AppleScript `invoke API expression` by the Wox
# plugin (wox/plugins/single-file/bookmarks.py). See specs/bookmarks.spec.md.
import asyncio
import json
from pathlib import Path

import iterm2

# In the same AutoLaunch dir, which Python puts on sys.path.
import workflow
from tabs import find_restored_tab, find_tabs, open_tab
from workflow import report, run_command

# Resolved, since AutoLaunch is a symlink into dotfiles.
CONFIG_PATH = Path(__file__).resolve().parents[3] / "bookmarks.json"
# Tab variable with the bookmark's path, see tabs.py.
MARKER = "user.bookmark"


async def main(connection):
    workflow.init("bookmarks")
    app = await iterm2.async_get_app(connection)
    # A tab gets its marker last, so a second call meanwhile would open
    # another one.
    lock = asyncio.Lock()

    async def go_bookmark(command: str):
        bookmark = json.loads(CONFIG_PATH.read_text()).get(command)
        if bookmark is None:
            report(f"no {command} in {CONFIG_PATH.name}")
            return
        directory = Path(bookmark["path"]).expanduser()
        # iTerm would open the tab elsewhere.
        if not directory.is_dir():
            report(f"no directory {directory}")
            return
        title = bookmark["tab"]
        async with lock:
            if not await find_tabs(app, MARKER, directory):
                restored = await find_restored_tab(app, MARKER, directory, title)
                if restored is not None:
                    await restored.async_set_variable(MARKER, str(directory))
            await open_tab(app, MARKER, directory, title)

    # Called by wox/plugins/single-file/bookmarks.py.
    @iterm2.RPC
    async def bookmarks_go(command: str):
        run_command(f"bookmarks GO {command}", go_bookmark(command))

    await bookmarks_go.async_register(connection)


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_forever(main)
