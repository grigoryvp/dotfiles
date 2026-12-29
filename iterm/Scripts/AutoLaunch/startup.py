#!/usr/bin/env python3
# Names the tab iTerm starts with, and the one opened after all others were
# closed. Its directory is set by settings.py.
import iterm2

TITLE = "main"


async def name_only_tab(connection: iterm2.Connection) -> None:
    # Reloads the windows, which may lag behind the notification.
    app = await iterm2.async_get_app(connection)
    if app is None:
        return
    tabs = [tab for window in app.windows for tab in window.tabs]
    # With splits it's not a new tab: tabs.py makes them before its title.
    if len(tabs) != 1 or len(tabs[0].sessions) != 1:
        return
    try:
        # Set on a restored tab, and on `iterm reload`.
        if not await tabs[0].async_get_variable("titleOverride"):
            await tabs[0].async_set_title(TITLE)
    except iterm2.RPCException:
        # Closed meanwhile.
        pass


async def main(connection: iterm2.Connection) -> None:
    async def on_new_session(connection: iterm2.Connection, _) -> None:
        await name_only_tab(connection)

    # Not a NewSessionMonitor loop: the script exits with iTerm only once
    # main() has returned.
    await iterm2.notifications.async_subscribe_to_new_session_notification(
        connection, on_new_session
    )
    # iTerm may run the scripts before or after it opens the window.
    await name_only_tab(connection)


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_forever(main)
