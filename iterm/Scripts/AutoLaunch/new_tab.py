#!/usr/bin/env python3
# Opens a new tab and asks for its title.
import asyncio
import time

import iterm2

NEW_TAB = "New Tab"
EDIT_TITLE = "Edit Tab Title"
TAB_TIMEOUT_SEC = 5
POLL_SEC = 0.02


async def selected_tab_id(connection: iterm2.Connection) -> str | None:
    app = await iterm2.async_get_app(connection)
    window = app.current_window if app else None
    tab = window.current_tab if window else None
    return tab.tab_id if tab else None


async def main(connection: iterm2.Connection) -> None:
    # Bound to cmd-t by settings.py.
    @iterm2.RPC
    async def custom_new_tab():
        app = await iterm2.async_get_app(connection)
        if app is None:
            return
        old = {tab.tab_id for window in app.windows for tab in window.tabs}
        # Menu items rather than the API: "New Tab" keeps the directory, and
        # the API's text prompt has no Cancel.
        await iterm2.MainMenu.async_select_menu_item(connection, NEW_TAB)
        # startup.py names the only tab.
        if not old:
            return
        # iTerm looks up the directory first, and until the tab opens the
        # title would go to the old one.
        deadline = time.monotonic() + TAB_TIMEOUT_SEC
        while (tab_id := await selected_tab_id(connection)) is None or tab_id in old:
            if time.monotonic() > deadline:
                return
            await asyncio.sleep(POLL_SEC)
        await iterm2.MainMenu.async_select_menu_item(connection, EDIT_TITLE)

    await custom_new_tab.async_register(connection)


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_forever(main)
