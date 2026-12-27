#!/usr/bin/env python3
# Tabs of gm.py and bookmarks.py: one named tab per directory. A tab variable,
# the marker (user.worktree or user.bookmark), holds the directory's path,
# since shells and users rewrite titles.
import html
from pathlib import Path

import iterm2

# In the same AutoLaunch dir, which Python puts on sys.path.
from split import split_with_bottom_pane, split_with_right_pane
from workflow import report


# Needs "HTML titles", enabled by settings.py. The title is also an
# interpolated string, where a backslash starts interpolation.
def _title_markup(title: str) -> str:
    return html.escape(title, quote=False).replace("\\", "\\\\")


async def find_tabs(app: iterm2.App, marker: str, directory: Path) -> list[iterm2.Tab]:
    return [
        tab
        for window in app.windows
        for tab in window.tabs
        if await tab.async_get_variable(marker) == str(directory)
    ]


# iTerm restores tabs after a restart without the marker, but with their title
# and directory.
async def find_restored_tab(
    app: iterm2.App, marker: str, directory: Path, title: str
) -> iterm2.Tab | None:
    wanted = _title_markup(title)
    for window in app.windows:
        for tab in window.tabs:
            if await tab.async_get_variable(marker) is not None:
                continue
            if await tab.async_get_variable("titleOverride") != wanted:
                continue
            for session in tab.sessions:
                if await session.async_get_variable("path") == str(directory):
                    return tab
    return None


# Returns the top left session and the top right one; the splits are
# shift-cmd-d and then cmd-d of the top session.
async def create_tab(
    app: iterm2.App,
    marker: str,
    directory: Path,
    title: str,
    variables: dict[str, str] | None = None,
) -> tuple[iterm2.Session, iterm2.Session] | None:
    profile = iterm2.LocalWriteOnlyProfile()
    profile.set_initial_directory_mode(
        iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_CUSTOM
    )
    profile.set_custom_directory(str(directory))
    window = app.current_window
    if window is None:
        window = await iterm2.Window.async_create(
            app.connection, profile_customizations=profile
        )
        tab = window.current_tab if window else None
    else:
        tab = await window.async_create_tab(profile_customizations=profile)
    session = tab.current_session if tab else None
    if window is None or tab is None or session is None:
        return None
    await split_with_bottom_pane(window, tab, session, profile_customizations=profile)
    right = await split_with_right_pane(
        window, tab, session, profile_customizations=profile
    )
    await tab.async_set_title(_title_markup(title))
    # Tab variables rather than session ones, so splits share them.
    for name, value in {marker: str(directory), **(variables or {})}.items():
        await tab.async_set_variable(name, value)
    return session, right


# Never types into a tab it didn't just create: something may be running there.
async def open_tab(
    app: iterm2.App,
    marker: str,
    directory: Path,
    title: str,
    variables: dict[str, str] | None = None,
    command: str | None = None,
) -> None:
    tabs = await find_tabs(app, marker, directory)
    if tabs:
        await tabs[0].async_activate()
    else:
        sessions = await create_tab(app, marker, directory, title, variables)
        if sessions is None:
            report(f"failed to open a tab for {directory}")
            return
        top, right = sessions
        # The shell reads it once started; no newline, so the user
        # reviews it and presses Enter.
        await top.async_send_text("claude")
        focused = top
        if command is not None:
            await right.async_send_text(command)
            focused = right
        # Selects the tab too; focus goes where the command to run first is.
        await focused.async_activate()
    # The launcher or Hammerspoon is frontmost at this point.
    await app.async_activate(ignoring_other_apps=True)


# A module only; iTerm runs every AutoLaunch file, so this one exits at once.
if __name__ == "__main__":
    pass
