# Bookmarks

Goes to a frequently used directory by a command such as `cdc`: in Wox to
its iTerm tab, in a shell with `cd`. `bookmarks.json` in the repo root is the
only source of commands, tab names and paths.

Status: done, not tested end to end in iTerm and Wox.

## Components

Same split as GM (`specs/gm.spec.md`):

- **Wox plugin** (`wox/plugins/single-file/bookmarks.py`): `cdc` offers its
  bookmark, so Enter opens it; `bookmarks ` lists all of them.
- **iTerm script** (`iterm/Scripts/AutoLaunch/bookmarks.py`): RPC
  `bookmarks_go(command)` focuses the bookmark's tab or opens it as `gm go`
  does, with the same splits and `claude` typed. The tab code is shared with
  GM in `tabs.py`.
- **Shells**: `shell-cfg.sh` makes aliases and `profile.ps1` functions. `~`
  is the host's home, on WSL the Windows one. Without `yq` there are no
  aliases and no message.

## Design

- **Global trigger**: Wox passes a query to the plugin of a keyword only after
  a space, before it Enter just adds the space. So the plugin has the `*`
  keyword, gets every query without a keyword and answers only to a full
  command. New commands work without a restart. Wox asks to allow background
  running for `*`; without it only `bookmarks ` works.
- **Old keywords**: earlier versions registered each command as a keyword,
  which Wox keeps across restarts, so the plugin unregisters them on start.
- **Marker**: the tab variable `user.bookmark` holds the path, not the
  command, so a renamed command or tab still finds the open tab and a
  changed path opens a new one. An open tab keeps its old title.
- **Restart of iTerm** loses the marker, so without a marked tab the first
  unmarked one with the bookmark's title and directory is taken and marked
  again. This also takes a tab the user named by hand.
