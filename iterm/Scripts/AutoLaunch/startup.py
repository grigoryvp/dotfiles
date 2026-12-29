#!/usr/bin/env python3
# Names the tab iTerm starts with. Its directory is set by settings.py.
import asyncio
import time

import iterm2

TITLE = "main"
WINDOW_TIMEOUT_SEC = 10
POLL_SEC = 0.1


async def main(connection: iterm2.Connection) -> None:
    app = await iterm2.async_get_app(connection)
    if app is None:
        return
    # iTerm may run the scripts before it opens the window.
    deadline = time.monotonic() + WINDOW_TIMEOUT_SEC
    while not app.windows:
        if time.monotonic() > deadline:
            return
        await asyncio.sleep(POLL_SEC)
    tabs = [tab for window in app.windows for tab in window.tabs]
    # Also runs on `iterm reload` and after iTerm restored the tabs.
    if len(tabs) == 1 and not await tabs[0].async_get_variable("titleOverride"):
        await tabs[0].async_set_title(TITLE)


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_until_complete(main)
