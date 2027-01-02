# Sub-projects

If a sub-project is implemented according to a spec then keep spec in sync
with the project code and keep it as short as possible: only key decisions
that are not observable from code.

For iTerm plugins we write Python 3.12 code.

## Key remap

Implemented via Karabiner on macOS (main implementation), AutoHotkey
on Windows (tries to catch-up) and keyd under Linux. Remap is documented
as `keyboard.md`, this file should be kept in sync with the actual
implementations.

## Git Manager

Provides fast switching between worktrees. Implemented according to
`specs/gm.spec.md` as 3 separate plugins. The core is iTerm2 plugin
`iterm/Scripts/AutoLaunch/gm.py` (since git manager relies on iTerm2
tabs), Wox plugin `wox/plugins/single-file/gm.py` for command access and
hammerspoon code `hammerspoon/gm.lua` for UI.

## Skill Manager

Links skills from git repositories in `~/skills` into the agents' skill
directories and updates skills with `git pull`. Specified in
`specs/sm.spec.md`, split into plugins the same way as Git Manager.

## Bookmarks

Opens iTerm tabs of frequently used directories from Wox. Commands, tab names
and paths are in `bookmarks.json`, which `shell-cfg.sh` and `profile.ps1` also
turn into `cd` commands. Specified in `specs/bookmarks.spec.md`, split into
plugins the same way as Skill Manager.

## Git Watch

Polls the remotes of the repositories listed in `watch.json` and notifies
about new commits there. Implemented according to `specs/gw.spec.md` as
iTerm plugin `iterm/Scripts/AutoLaunch/gw.py`.

## MCP servers

Local stdio servers live in `agents/mcp/` and share `stdio_tool.py`.
`image_preview.py` shows images in the agent chat. `mic.py` returns recent
microphone audio. `speaker.py` plays local audio files. See `specs/mcp.spec.md`.

## MCP Gateway

1mcp aggregates MCP servers behind OAuth for all agents. Configured by
`configure_macos.sh` from `1mcp/` according to `specs/1mcp.spec.md`;
`1mcp/app_bridge.py` starts and stops desktop apps that serve MCP.

## Script Reloader

Restarts the iTerm AutoLaunch scripts whose code changed. Implemented
according to `specs/reload.spec.md` as Wox plugin
`wox/plugins/single-file/iterm.py` and iTerm plugin
`iterm/Scripts/AutoLaunch/reload.py`.

## Observability

Log, tasks and notifications of all workflows, kept by Hammerspoon in
SQLite and shown next to the notch and in a window under it. Implemented
according to `specs/observability.spec.md` in
`hammerspoon/observability.lua`, `hammerspoon/observabilityui.lua` and
`hammerspoon/observability.html`; iTerm scripts write to it through
`iterm/Scripts/AutoLaunch/workflow.py`.

## OBS Template

Keeps scenes, sources and filters of OBS in `obs/template.json`, the only
part of its config under git; `obs load` and `obs save` move them to and from
OBS. Implemented according to `specs/obs-template.spec.md` in
`obs/template.py` and `obs/save-on-request.lua`.

## CouchDB Sync

Pulls the CouchDB databases of all online tailnet devices of the same user.
Implemented according to `specs/couchdb-sync.spec.md` in `couchdb-sync.sh`,
installed by `configure_macos.sh`, `configure_linux.sh` and
`configure_win.ps1`.

## etcd Sync

Joins the device to the etcd cluster of the online tailnet devices of the
same user. Implemented according to `specs/etcd-sync.spec.md` in
`etcd-sync.sh`, installed by `configure_macos.sh` and `configure_win.ps1`.

## Tools

Python programs run with uv, a public counterpart of the private `~/tools`.
`screen-mcp` serves screenshots of a Windows laptop over MCP and logs to
CouchDB; specified in `tools/specs/screen_mcp.md`, started by
`configure_win.ps1`. Periodic tasks of both directories are run every hour by
`tools/periodic.sh` and `tools/periodic.ps1`, which all `configure_*` scripts
schedule; specified in `tools/specs/periodic.md`. Conventions are in
`tools/AGENTS.md`.

## Hammerspoon

Descriptions of its features are in `hammerspoon/AGENTS.md`.

# Wox plugins

Wox doesn't filter plugin results: every plugin filters them by the typed
text itself, with `wox/plugins/single-file/shared/commands.py`. Each result
runs its command right away, so Enter runs the first one in the list; only a
command that needs an argument or shows more results completes the query.

# Tests

After changing code of Hammerspoon, iTerm plugins, Wox plugins, OBS template,
tools or agent hooks, `watch.json`, `bookmarks.json` or its use in
`shell-cfg.sh` and `profile.ps1` run `./test.sh`: tests, ruff and mypy; fix
what it reports. New logic and changed behavior come with tests; outdated
tests are updated, not deleted to make them pass. Tests check behavior of the
code, not of mocks.

- Hammerspoon: `hammerspoon/test.lua`, plain Lua with `assert` and a mock
  of the `hs` API, runs the tests of each area from `hammerspoon/tests/`;
  Hammerspoon loads neither.
- iTerm plugins: pytest in `iterm/tests`, Wox plugins: pytest in
  `wox/tests`. Keep tests separate because iTerm runs every file in
  AutoLaunch and Wox loads every file in its plugins dir.
- MCP servers: pytest in `agents/mcp/tests` with synthetic audio. Gateway
  bridges and integration contracts: pytest in `1mcp/tests`.
- OBS template: pytest in `obs/tests`, with a fake OBS that reads its config
  on start and writes it on exit.
- agent hooks: pytest in `agents/hooks/tests`, cases of commands the
  Bash hook allows, asks about or denies.
- tools: pytest in `tools/tests`, with a fake CouchDB, synthetic images and a
  temporary cluster of real etcd processes.
- Contracts between the parts are tested too: the RPCs that Wox calls exist
  in the iTerm scripts, the commands that iTerm scripts send exist in
  Hammerspoon. A new call across the parts must pass them.
- Not automated: what needs live iTerm or Hammerspoon (tabs, ears, the
  window). Check it by hand and say what wasn't checked.
