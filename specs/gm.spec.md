# Git Manager (GM)

Housekeeping for many parallel tasks: one git worktree and one iTerm tab per
task. Repositories are cloned once into `~/git`, each task gets a worktree in
`~/Documents`, a named iTerm tab and its runtime dependencies installed.

Status: `gm new`, `gm create`, `gm go`, `gm rm`, `gm merge` and `gm
refresh` work end to end, `gm fetch` is not tested end to end. Everything marked *planned* is not implemented yet.

## Components

- **Wox plugin** (`wox/plugins/single-file/gm.py`): entry point, `gm`
  keyword and commands.
- **iTerm script** (`iterm/Scripts/AutoLaunch/gm.py`): all logic (git,
  worktrees, tabs) and the RPC functions.
- **Hammerspoon module** (`hammerspoon/gm.lua`): native UI (`hs.chooser`).

The UI layer never touches git, and the Wox plugin only forwards commands.
All logic lives in the iTerm script so it can manage tabs through the iTerm
Python API.

Why this split: Wox gives a launcher with commands without memorizing
hotkeys; Hammerspoon is always running, so its native windows open in well
under 0.5s with no extra resident process; the iTerm script is the only place
with first-class access to tabs and sessions.

## Commands

- `gm new` (done): picks a project and a branch, creates a worktree and a
  tab, and installs dependencies there.
- `gm create <name>` (done): creates a private repo on a GitHub or GitLab
  host and continues as `gm new` with branch `new`.
- `gm fetch <url>` (done, not tested end to end): clones a repo into
  `~/git` only, to read its code before (or instead of) `gm new`. Without
  a URL, picks a clone in `~/git` and updates it.
- `gm rm` (done): removes a worktree and closes its tab.
- `gm merge` (done): merges a worktree's branch into the default one,
  pushes it, then removes the worktree as `gm rm` does.
- `gm go` (done): focuses a worktree's tab, creating it and its splits if
  missing.
- `gm mr` (done, not tested end to end): copies the URL of the pull or
  merge request of the active tab's branch to the clipboard.
- `gm origin` (done, not tested end to end): copies the browser URL of the
  active tab's repo to the clipboard.
- `gm sync` (done, not tested end to end): opens the missing tabs of all
  worktrees, as `gm go` would for each.
- `gm archive` (done, not tested end to end): picks a project and
  archives it on its host; a public one only after a confirmation.
- `gm refresh` (done): fetches the project list now instead of waiting
  for the periodic refresh.
- `gm status` (done): debug info: query fields, plugin Python, whether
  iTerm2, the iTerm script and Hammerspoon are running, project cache age
  (file mtime), project count per host, observability state and the last 5
  failed GM tasks (`observability_read`, see `specs/observability.spec.md`).

`gm` lists the commands matching the typed text and Enter runs the selected
one, by default the first. `create` and `status` change the query to
`gm <command> ` instead: they need a name and show more rows. Wox also
suggests commands itself from the `Commands` metadata, and its Indicator
plugin finds GM by keyword, name or command.

## Call chain

```
Wox (gm new, Enter)
  -> osascript: tell application id "com.googlecode.iterm2"
       to invoke API expression "gm_new()"
iTerm script: RPC gm_new()
  -> HTTP POST localhost:2020 {"command": "gm_new"}
Hammerspoon: App:startHttpServer() -> gm:showNew() -> project hs.chooser
  ... user selects a project or dismisses ...
Hammerspoon: completion callback -> gm:_showBranch() -> branch hs.chooser
  ... user types or pastes a branch and presses Enter, or dismisses ...
Hammerspoon: completion callback -> hs.task osascript
  -> invoke API expression
       "gm_new_done(project: \"<host>/<path>\", branch: \"<branch>\")"
iTerm script: RPC gm_new_done(project, branch) -> clone, worktree, tab
```

`gm create` takes the name in Wox itself and offers one result per host
from the cache, so there is no Hammerspoon UI:

```
Wox (gm create <name>, pick a host, Enter)
  -> osascript: invoke API expression
       "gm_create(name: \"<name>\", host: \"<host>\")"
iTerm script: RPC gm_create(name, host) -> create the repo, then as
  gm_new_done()
```

`gm fetch` is the same with `gm_fetch(url: "<url>")`; the URL is passed as
typed and parsed by the iTerm script. Without a URL the iTerm script lists
the clones, as `gm go` lists worktrees:

```
Wox (gm fetch, Enter)
  -> osascript: invoke API expression "gm_fetch_pick()"
iTerm script: RPC gm_fetch_pick() -> clones in ~/git
  -> HTTP POST localhost:2020 {"command": "gm_fetch", "clones":
       ["<host>/<path>", ...]}
Hammerspoon: gm:showFetch(clones) -> hs.chooser
  -> invoke API expression "gm_fetch_done(clone: \"<host>/<path>\")"
iTerm script: RPC gm_fetch_done(clone) -> update the clone
```

`gm go` follows the same chain with `gm_go()`, except that the iTerm script
first collects the worktrees and passes them in the HTTP request, since the
UI never touches git:

```
iTerm script: RPC gm_go() -> worktrees of all clones in ~/git
  -> HTTP POST localhost:2020 {"command": "gm_go", "worktrees": [{"path":
       ..., "project": "<host>/<path>", "branch": ...}, ...]}
Hammerspoon: gm:showGo(worktrees) -> hs.chooser
  -> invoke API expression "gm_go_done(worktree: \"<path>\")"
iTerm script: RPC gm_go_done(worktree) -> focus or open its tab
```

`gm rm` is the same with `gm_rm()` and `gm_rm_done(worktree)`, plus a
confirmation round trip when the worktree has unsaved work:

```
iTerm script: RPC gm_rm_done(worktree) -> unsaved work found
  -> HTTP POST localhost:2020 {"command": "gm_rm_confirm", "worktree": ...,
       "reasons": "2 uncommitted changes, 1 unpushed commits"}
Hammerspoon: gm:showRmConfirm() -> hs.chooser
  -> invoke API expression "gm_rm_force(worktree: \"<path>\")"
iTerm script: RPC gm_rm_force(worktree) -> remove with --force, close tab
```

`gm merge` is the same with `gm_merge()` and `gm_merge_done(worktree)`; the
request also carries `"active": "<path>"`, the worktree of iTerm's active
tab, if any. A failure is shown instead of a confirmation:

```
iTerm script: RPC gm_merge_done(worktree) -> not merged
  -> HTTP POST localhost:2020 {"command": "gm_merge_failed", "worktree": ...,
       "reason": "2 uncommitted changes"}
Hammerspoon: gm:showMergeFailed() -> hs.chooser with a single row
```

`gm archive` picks from the same project list as `gm new`. The cache tells
public projects apart, so Hammerspoon confirms them itself:

```
Wox (gm archive, Enter)
  -> osascript: invoke API expression "gm_archive()"
iTerm script: RPC gm_archive()
  -> HTTP POST localhost:2020 {"command": "gm_archive"}
Hammerspoon: gm:showArchive() -> project hs.chooser
  ... a public project: gm:_showArchiveConfirm() -> hs.chooser, Keep first ...
  -> invoke API expression "gm_archive_done(project: \"<host>/<path>\")"
iTerm script: RPC gm_archive_done(project) -> archive, refetch the host
```

Behavior today: the chooser lists projects from the cache in its order (path
as text, prefixed with 🔐 for private projects, host as subtext colored per
host, since the same path can exist on several hosts, filtered as described
under **Filtering**; "No projects" shows for any query); selecting one opens
the branch chooser, whose only row mirrors the query with surrounding
whitespace trimmed (`new` for an empty query). The query starts with the last
selected branch, kept in `hs.settings` across reloads; `show()` selects it,
so Enter reuses it and typing replaces it. Selecting
that row calls `gm_new_done()`, which clones the project if needed and
creates the worktree and its tab (see **Clone**, **Worktree** and **Tabs**
below). Dismissing either chooser or a failure does nothing.

### Transports

- **Wox / Hammerspoon -> iTerm**: AppleScript `invoke API expression`
  (`iTerm2.sdef`). Needs no Python API cookie and no extra process. macOS asks
  once for Automation permission per calling app (Wox, Hammerspoon).
  Hammerspoon passes the expression to osascript in `argv`, so only the
  iTerm expression's string literals need escaping (`\` and `"`; a
  backslash also starts `\(...)` interpolation there).
- **iTerm -> Hammerspoon**: the existing JSON-over-HTTP server on
  `localhost:2020` in `hammerspoon/main.lua`, also used by Karabiner. GM adds
  `gm_*` commands to its dispatch.

## Constraints and gotchas

- **iTerm RPCs must return immediately.** iTerm suspends an AppleScript
  `invoke API expression` until the RPC returns and queues every other
  AppleEvent meanwhile. An RPC that calls the iTerm API before returning
  never returns, and iTerm stops answering AppleScript until the script is
  killed. RPCs therefore only schedule work with `run_in_background()`.
  Downside: nobody awaits that work, so its errors have to be reported
  separately (see **Error reporting**).
- **Blocking calls** (`urllib`) run in `asyncio.to_thread()` so they don't
  stall the API connection.
- **`hs.chooser` objects are never freed**, so each chooser is created once and
  reused (same as `App:showSymbolPicker`).
- **`hs.chooser` callbacks**: `hideCallback` fires on every hide, sometimes
  twice. GM uses the completion callback instead: it gets the row once on
  selection and `nil` on dismissal (twice on Esc), so `nil` is ignored.
  `queryChangedCallback` fires on typing, pasting and `show()`, but not on
  `query()`, so the branch chooser sets its rows for the prefilled query
  explicitly before `show()`. With this callback set, the chooser doesn't filter at all and
  ignores `searchSubText`; the new, go, rm, merge and archive choosers use it
  for **Filtering**, keeping their full rows in `gm._allChoices`.
- **Filtering**: the query is trimmed and
  case-insensitive; an empty one shows all rows in their order. Matches come
  in tiers, each keeping the row order: a substring of the text (without the
  🔐 prefix), a substring of the subtext, then a subsequence of the text
  (query without whitespace, so "yandexgo" and "yandex go" find
  "yandex-cards-go"). Subsequences aren't searched in the subtext, which is
  long enough to match almost anything. The first row is selected; rows
  marked `unfiltered` ("No projects", "No worktrees") show for any query.
- **`hs.chooser:show()` right after `select()` in the same run loop turn**
  crashed Hammerspoon once in a test (AppKit layout exception in
  `-[HSChooser resizeWindow]`). Real use shows and selects from separate
  events, so GM does nothing about it; tests should space steps with
  `hs.timer.doAfter` and keep the timers referenced, or they get collected.
  Also, `hs -c` with non-ASCII text in the command hung the CLI in a test;
  build such strings with `string.char()`.
- **Hammerspoon -> iTerm uses `hs.task`**, not `hs.osascript`, so a pending
  Automation prompt doesn't block Hammerspoon's main thread.
- **CLI lookup**: the iTerm script resolves `gh` and `glab` with
  `shutil.which()`, falling back to `/opt/homebrew/bin` since GUI-launched
  iTerm may lack Homebrew in `PATH`, and prints both paths to the Script
  Console on start.
- **Reloading**: Wox reloads the plugin ~0.5s after the file is saved; iTerm
  needs the script restarted from its Scripts menu; Hammerspoon needs
  `hs.reload()`.

## Installation

- `~/.wox/wox-user` is a symlink to `~/dotfiles/wox`, set up by
  `configure_macos.sh` and `configure_win.ps1`. Git tracks only
  `wox/plugins/single-file/`; settings, database and notes stay local.
- iTerm's `Scripts/AutoLaunch` is a symlink to
  `~/dotfiles/iterm/Scripts/AutoLaunch`, so `gm.py` starts with iTerm.
- `hammerspoon/init.lua` requires `gm` with the other modules.
- The Wox plugin is single-file SDK type and needs Wox 2.4.2+.

## Design

- **Project list**: the iTerm script periodically fetches repositories from
  the hosts the `gh` and `glab` CLIs are logged in to into a JSON cache.
  The CLIs own hosts, authentication and pagination, so GM needs no config
  or tokens.
  The UI reads the cache and shows it instantly; a refresh runs in the
  background. `gm:showNew()` re-reads the cache on every show (~10ms for
  100 projects); a missing cache shows a single "No projects" row.
- **Cache location**: `~/.cache/grigoryvp-gm/projects.json`. iTerm gives scripts no data
  directory, and the cache is written by the iTerm script but read by
  Hammerspoon and the Wox plugin, so it lives outside all three.
  The prefix avoids clashes with other tools named `gm`. Each part keeps the
  path in a constant that names the other users.
- **Cache format**: `{"projects": [{"host": "github.com", "path":
  "owner/repo", "private": true, "own": true}, ...], "hosts":
  ["github.com", ...]}`, `own` meaning the project is in the user's
  namespace on that host. `hosts` are the ones with a token as of the last
  refresh, in host order, for `gm create`: hosts and tokens are the iTerm
  script's business, and the Wox plugin only reads the cache. Sorted into own private,
  own public, others' private and others' public; within each, github.com,
  then gitlab.com, then other hosts by name, then by path. Written atomically
  (temp file + `os.replace()`) so readers never see a partial file. Each fetch
  replaces only its host's entries; the read-modify-write has no `await`
  inside, so concurrent fetches don't lose each other's entries.
- **Fetch** (done): on script start, then every 10 minutes and on `gm
  refresh` (RPC `gm_refresh()`, no UI), all hosts are fetched concurrently
  via `asyncio.create_subprocess_exec()`. A non-zero exit prints stderr to
  the Script Console and leaves the host's entries as is; an exception is
  printed too and doesn't stop the refresh loop.
  - Hosts: read from the CLIs' configs on every refresh, so a new login
    needs no restart: the top-level keys of gh's `hosts.yml` and the keys of
    the `hosts` section of glab's `config.yml`. The config dirs are
    `$GH_CONFIG_DIR` and `$GLAB_CONFIG_DIR`, else `gh` and `glab-cli` in
    `$XDG_CONFIG_HOME` or `~/.config`. Neither CLI has a command that lists
    hosts without calling the API (`glab auth status --all` does). The YAML
    is parsed by hand: only the mapping keys are needed, and that avoids
    installing a YAML parser into iTerm's Python runtime.
  - Authentication: a host without a token isn't called and its entries
    stay as is; that's not an error, only a line in the Script Console. A
    config may list a host without a token, e.g. glab lists gitlab.com by
    default. The check is local, `gh auth token --hostname <host>` (non-zero
    exit without a token) and `glab config get token --host <host>` (empty
    output without a token): `auth status` calls the API and offline
    reports a valid token as invalid. An expired or revoked token passes the
    check and fails the fetch as above.
  - `gm refresh` writes its success with the outcome per host, e.g. `gm
    REFRESH: github.com 99 projects, gitlab.com not authenticated`; a host
    whose CLI isn't found shows `no CLI`, and no hosts at all show `no hosts
    logged in to`.
  - Each fetch first asks the host for the user's login (`gh api user
    --jq .login`, `glab api user` with `username`) to tell own projects.
  - GitHub: `gh api --hostname <host>
    'user/repos?affiliation=owner,collaborator,organization_member&per_page=100'
    --paginate --jq '.[] | select(.archived | not) | {path: .full_name,
    private, owner: .owner.login}'`, one JSON object per line; own means
    `owner` is the login. `--jq` is needed because plain
    `--paginate` prints one JSON array per page, which is not valid JSON
    as a whole; it also skips archived repos, which the
    endpoint can't filter.
  - GitLab: `glab api --hostname <host>
    'projects?membership=true&archived=false&simple=true&per_page=100'
    --paginate --output ndjson`, taking `path_with_namespace` and `visibility`
    from each line; any visibility but `public` counts as private, as
    `internal` projects are visible only to the instance's users. Own means
    `namespace.full_path` is the login. Plain `--paginate` prints one JSON
    array per page, despite `glab api --help` promising a single array (glab
    1.106).
- **Archive** (done): `gh repo archive <host>/<path> --yes`, since without
  `--yes` gh waits for a confirmation it can't read; for GitLab `glab api
  --hostname <host> --method POST projects/<url-encoded path>/archive`, as
  `glab repo archive` downloads a tarball instead (glab 1.124). The host is
  then refetched, so the project leaves the cache and the pickers before
  the periodic refresh. Local clones and worktrees stay as they are.
- **Clone** (done): into `~/git/<host>/<path>` unless that directory
  exists, with `gh repo clone` or `glab repo clone`, so the protocol and
  credentials come from the CLI's own config (gh: https, glab: ssh here).
  The CLI is the one whose config lists the host (see **Fetch**), and as
  `repo clone` has no `--hostname`, the host goes in `GH_HOST` and
  `GITLAB_HOST`, each CLI reading only its own. A
  failure prints the CLI's stderr to the Script Console. A clone is only a
  cache to make worktrees from and to read code in: only `gm fetch` lists
  it, no command opens a tab in it or removes it.
- **Worktree** (done): the branch name is checked with `git check-ref-format
  --branch` (which also rejects a leading `-`). Then `git worktree prune`
  drops entries whose directory was deleted by hand, and if `git worktree
  list --porcelain` shows the branch checked out in a worktree other than
  the clone, that path is used as is, without a fetch.
  Otherwise `git fetch` runs with
  the host's CLI as the only credential helper (`-c credential.helper=` plus
  `-c 'credential.helper=!<cli> auth git-credential'`), the way `gh repo
  clone` does: plain git doesn't see the CLI's credentials for https remotes,
  and gh doesn't register itself as git's helper. A failed fetch aborts.
  Then `git switch --detach` in the clone frees whatever branch it holds
  (a fresh clone holds the default one), since git checks out a branch in
  one worktree only; the clone's files stay as they are. The
  worktree goes to `~/Documents/<repo>--<branch>` with `/` in the branch
  replaced by `-`:
  - a local branch is checked out as is;
  - otherwise `origin/<branch>` is tracked with `--track -b`;
  - otherwise a new branch starts from `origin/HEAD` with `--no-track`, since
    by default it would track the default branch and `git push` would target
    it.

  The new path is returned resolved, in the same form `git worktree list`
  gives, since tabs are matched by the exact string. An existing directory
  that isn't a worktree of this branch makes `git worktree add` fail; that
  is printed to the Script Console.
- **`gm new`**: fuzzy-pick a project, enter a branch. Clone into `~/git` on
  first use, `git fetch`, then create a worktree in `~/Documents`: track the
  remote branch if it exists, otherwise branch off the fresh default branch.
  If the branch already has a worktree, switch to its tab instead (git allows
  one worktree per branch).
- **Tabs**: one named tab per worktree. The tab <-> worktree link is the tab
  variable `user.worktree` holding the worktree path, not the title: shells
  and users rewrite titles, and titles of different projects can collide. A
  tab variable rather than a session one, so splits share it. If several
  tabs match, the first one is reused and the rest are left alone; `gm rm`
  closes them all. iTerm restores tabs after a restart without user
  variables, so if no tab matches, `gm go`, `gm sync` and `gm rm` fall
  back to the first tab without `user.worktree` whose title equals the one
  GM sets and one of whose sessions has `path` equal to the worktree. `gm
  rm` looks for tabs before removal, while shells still report the
  directory.
  Opening (done): a new tab in the current window, or a new window if there
  is none, with the profile's initial directory overridden to the worktree.
  `Tab.async_set_title()` sets the title to the repo name, which relies on
  "HTML titles" enabled by `settings.py`; the name is HTML-escaped. The
  branch goes to the tab variable `user.branch`, which rich tabs (enabled
  by `settings.py`) show under the title: they take the subtitle format
  from the window's profile, not from per-session customizations, so
  `settings.py` sets the default profile's subtitle to
  `\(tab.user.branch)`. A detached worktree shows the branch part of its
  directory name. A one-line `.metadata.tab` in the
  worktree's `catalog-info.yaml` replaces the repo name; it is parsed by
  hand like the CLI configs (see **Fetch**). The title is an interpolated
  string; repo names can't contain `\`, and in `.metadata.tab` it is
  doubled. Then the window
  and iTerm are activated with `ignoring_other_apps`, since Wox or
  Hammerspoon is frontmost at that point.
  Splits (done): every tab GM opens, for `gm new`, `gm go` and `gm sync`
  alike, gets the shift-cmd-d layout, a bottom pane of 10 rows, and then
  the top pane is split with cmd-d into a right pane of 80 columns. The
  layout lives in `split_with_bottom_pane()` and `split_with_right_pane()`
  in `iterm/Scripts/AutoLaunch/split.py`, which `tabs.py`, the tab code
  shared with Bookmarks, imports (the AutoLaunch dir is on `sys.path`) rather
  than calling its RPC, so GM doesn't depend on that script running. The new panes get the same initial
  directory as the tab, since the profile's "recycle" mode would depend on
  the top shell having started. `gm new` and `gm go` type `claude` into the
  top left pane and the install command, if any, into the right one,
  which is then focused; otherwise the top left pane is. `gm sync` types
  nothing.
  Reuse (done): before opening, all tabs of all windows are searched for
  `user.worktree`; a match is selected with `Tab.async_activate()` instead,
  keeping its title. GM sends nothing to a reused tab, so if the worktree was
  removed and recreated, its shell still sits in the removed directory until
  `cd`.
- **Dependencies** (done, except the override): detect the stack by
  lockfiles in the worktree root (`uv.lock` -> `uv sync`, `poetry.lock` ->
  `poetry install`, `pnpm-lock.yaml` -> `pnpm i`, `package-lock.json` -> `npm
  ci`, `yarn.lock` -> `yarn install`, `bun.lock` -> `bun install`); all
  matches run, joined with `&&`. *Planned*: an optional per-repo override.
  The command is typed with `async_send_text()` once the tab, its splits
  and its title are set up; if the shell hasn't started by then, it reads the
  command as typeahead. It is typed
  without a newline: the user reviews it and presses Enter. It is typed only
  in a tab GM just opened for a worktree it just created: an existing
  worktree presumably has its dependencies, and GM never types into a tab
  that may be running something.
- **`gm create`** (done): the name must match
  `[A-Za-z0-9_.][A-Za-z0-9_.-]*` (characters GitHub keeps, no leading `-`
  that gh would take for an option), checked by both the Wox plugin and the
  iTerm script; it also needs no escaping in the iTerm expression. The
  repo is private, in the user's namespace, with a README that gives it a
  default branch to start from. On a gh host `gh repo create <name>
  --private --add-readme` with the host in `GH_HOST`; without a TTY gh
  prints only the repo URL, whose last two parts are `<owner>/<name>`. On a
  glab host `glab api --hostname <host> --method POST projects` with
  `path=<name>`, `visibility=private` and `initialize_with_readme=true`,
  taking `path_with_namespace` from the answer: `glab repo create` also
  inits or clones a local repo in the current dir (glab 1.106). Then a
  fetch of that host for the project list runs in the background, and the
  rest is
  `gm new` with branch `new`: clone, worktree `~/Documents/<name>--new` off
  `origin/HEAD`, tab. Before the tab opens, an uncommitted Backstage
  `catalog-info.yaml` with `metadata.name` and `metadata.tab` set to the
  name is written to the worktree. A failure is reported as everywhere else.
- **`gm fetch`** (done, not tested end to end): takes git URLs (https,
  ssh, scp-like `git@host:path`) and browser links, which lose GitLab's
  `/-/...` and on github.com everything after `owner/repo`. The path
  becomes `~/git/<host>/<path>`, so its parts must match `REPO_NAME` and
  can't be `.` or `..`. A host the CLIs are logged in to is cloned as
  **Clone** says; any other one, e.g. a public repo elsewhere, with plain
  `git clone` from the URL (an https link without its views and query). An
  existing clone is updated instead: with uncommitted changes (counted as
  in `gm rm`) it fails, otherwise `git fetch` with the CLI's credentials as
  in **Worktree** and `git switch --detach origin/HEAD`; the success says
  `updated`, a new clone `cloned`. Either way the clone's path is copied to
  the clipboard with `pbcopy` and added to the success text, and the
  outcome, failures included, is shown over the screen (`alert`) as in `gm
  mr`. Neither
  the project list nor `gm new` learns about it: `gm new` reuses the clone
  only if the project is in the cache anyway. Without a URL the chooser
  lists the clones (`find_clones()`) as `<path>` with the host as colored
  subtext, filtered as described under **Filtering**; the picked one comes
  back over RPC, so it is updated as above only if it is one of them. Its
  path is copied to the clipboard before the update, so a failed update
  copies it too. No
  clones show a single "No clones" row.
- **`gm go`** (done): the chooser lists the worktrees in `~/Documents`,
  i.e. the linked worktrees of all clones in `~/git` (`git worktree list
  --porcelain` minus its first entry, the clone itself), collected
  concurrently; a detached worktree has no `branch`. The chooser row is the
  directory name with `<host>/<path> @ <branch>` as subtext, filtered as
  described under **Filtering**. Selecting a row focuses or opens the tab as `gm
  new` does, but never types an install command; a path that isn't a
  worktree of a clone in `~/git` is reported. No worktrees show a single "No
  worktrees" row.
- **`gm sync`** (done, not tested end to end): RPC `gm_sync()`, no UI. Every
  worktree `gm go` lists without a tab gets one with its splits, as `gm go`
  opens it, but the tabs are not focused one by one: iTerm is activated
  once at the end if any tab was opened. Existing tabs, restored ones
  included (see **Tabs**), are left alone. The
  success shows the count, e.g. `gm SYNC: 3 tabs opened`.
- **`gm rm`** (done): the chooser lists worktrees as `gm go` does. The
  picked path comes back over RPC, so it is removed only if it is a linked
  worktree of a clone in `~/git`. Unsaved work is `git status --porcelain` lines
  (uncommitted and untracked; ignored files like `node_modules` don't count)
  and `git rev-list --count HEAD --not --remotes` (commits on no
  remote-tracking branch, as of the last fetch, so a new branch without own
  commits is clean). Unpushed commits don't count if `HEAD` is among the
  commits of a merged pull request from the branch (`gh pr list --head
  <branch> --state merged`, GitLab's `merge_requests?state=merged&
  source_branch=<branch>` and their `commits`): squash and rebase merges
  keep them out of the default branch, and the remote branch is often
  deleted after the merge. Without unsaved work the worktree is removed at once;
  with it, a confirmation chooser opens with "Keep" as the first row, so a
  reflexive Enter removes nothing, and "Remove anyway" runs `git worktree
  remove --force`. The local branch stays, so unpushed commits survive and a
  later `gm new` with that branch checks it out again. After removal all
  its tabs are closed with `Tab.async_close()` without force: iTerm still
  asks if something runs there.
- **`gm merge`** (done): the chooser lists worktrees as `gm go` does, with
  the active tab's worktree moved to the first row, which the chooser
  selects; a query keeps it first within its filtering tier. The picked worktree is refused if it is detached or has
  uncommitted changes (counted as in `gm rm`; unpushed commits are what gets
  merged). Then, in the clone, `git fetch` with the CLI's credentials as in
  **Worktree**. If the branch is already in `origin/<default>` (`git
  merge-base --is-ancestor`, e.g. merged by a pull request), the worktree is
  just removed. Otherwise `git switch --detach origin/<default>`, `git merge
  -m "Merge branch '<branch>'"` (detached HEAD would make git's own message
  say "into HEAD") and `git push origin HEAD:refs/heads/<default>`. The
  clone is used because it is detached and otherwise unused, while the local
  default branch may be checked out in some worktree; the local default
  branch is left behind. A failed merge is aborted with `git merge --abort`.
  Any refusal or failure opens a chooser with the reason, details are in `gm
  status`. After the push, or if already merged, the worktree has no unsaved
  work, so `gm rm` logic removes it without a confirmation and closes its
  tabs.
- **`gm mr`** (done, not tested end to end): RPC `gm_mr()`, no UI. The
  directory is the active tab's `user.worktree`, since its shell may have
  left the worktree, else the path of its current session, so a tab GM
  didn't open works too. Host, path and branch come from that checkout's
  `origin` (parsed as in `gm fetch`) and `git branch --show-current`; a
  detached HEAD fails. The request is looked up by the source branch with
  the host's CLI: `gh pr list --repo <host>/<path> --head <branch> --state
  all --json url,state` or GitLab's `merge_requests?source_branch=<branch>`
  (`web_url`). An open one wins, else the newest. Its URL goes to the
  clipboard with `pbcopy` and to the success text; no request fails the
  command. The outcome, success or failure, is also shown over the screen
  (`alert`, see `specs/observability.spec.md`), since nothing else shows
  it.
- **`gm origin`** (done, not tested end to end): RPC `gm_origin()`, no UI.
  The directory and `origin` are found as in `gm mr`, but no branch is
  needed, so a detached HEAD works. The URL is `https://<host>/<path>`
  rather than the remote itself, which may be SSH or carry credentials.
  It goes to the clipboard and the success text, and the outcome is shown
  over the screen as in `gm mr`.
- **Source of truth** for existing worktrees is `git worktree list` across the
  clones in `~/git`; GM keeps no separate state. Every listing, for `gm new`,
  `gm go`, `gm rm` and `gm merge` alike, runs `git worktree prune` first, so worktrees
  whose directory was deleted by hand don't show up.
- **Tasks** (done): each user's command is an observability task
  (`specs/observability.spec.md`) through `workflow.py`: progress before
  steps that can take long or fail on the network (clone, fetch, push, `gh
  repo create`, `gm refresh`, worktree removal), then success or the first
  failure. The command is named in caps, e.g. `gm RM pycon25`, to stand
  out. The periodic refresh is no task: offline it would fail all the
  time. RPCs start commands with `run_command()`, which sets a
  `ContextVar` the command's tasks and their done callback copy, so
  `report()` fails the running command with its message with no error
  plumbing through the steps; later failures are usually consequences and
  only go to the log. A merge refusal isn't reported and fails the command
  explicitly. A command that returns without an outcome succeeds, e.g.
  `gm rm` waiting for a confirmation.
- **Error reporting** (done): every failure described above as printed to
  the Script Console goes through `report()` (in `workflow.py`, shared with
  SM) to the observability log as one line (multi-line stderr, or stdout if
  stderr is empty, since git merge prints conflicts there, is joined with
  ` | `). `run_in_background()` reports unhandled exceptions of its tasks
  too, with the traceback in the console only. Hammerspoon's own failures
  to call iTerm (`osascript` exit code) go to the same log via
  `gm:_logError()`.
