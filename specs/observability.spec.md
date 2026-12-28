# Observability

One place to watch the state of the user's workflows on the laptop (GM, SM,
the iTerm scripts, Hammerspoon, Wox): what runs, what needs attention, what
happened. Hammerspoon keeps it, shows it next to the notch
(`specs/notch.spec.md`) and in a window under it; everyone else writes to
it over HTTP, like metrics to Prometheus.

Status: done.

## Non-goals

A tool for one user's workflows, not fault tolerant. If Hammerspoon is down
or reloading, the workflows are down too, so whatever is written meanwhile
is lost, and that's fine: clients don't retry or buffer. A write has a 1 s
timeout; its error goes to the client's own output (Script Console for
iTerm scripts) and is swallowed.

## Entities

Three independent ones, which don't reference each other.

- **Log**: lines of text with time and source. Plain text for now; levels
  and structure may come later.
- **Task**: a command, e.g. `gm merge`, with a start, progress steps and an
  end with success or failure. Several may run at once.
- **Notification**: something that needs attention, without a start or an
  end, e.g. "iTerm scripts changed: gm.py". No actions: the user knows what
  to run.

### Task

- `id` is made by the client. Every update carries the source and the
  title, so an update of an unknown id creates the task: its start may be
  lost with a Hammerspoon restart, or the user deleted it while it ran. Such
  a task may lack a start or progress; its start time is when Hammerspoon
  first saw it.
- Tasks are ordered by a sequence number given on creation: the latest task
  is the latest started one.
- A late start or progress doesn't bring a finished task back.
- A task whose client died stays running until the user deletes it.

### Notification

- `notify` upserts by `id`, a namespaced string (`iterm.reload.stale`,
  `hammerspoon.stale`); an unchanged one isn't written. `retract` removes it
  when its condition is gone.
- Sources post their conditions on every check, so a notification deleted by
  the user comes back while the condition holds.

## HTTP API

The Hammerspoon server (`App:startHttpServer()`, localhost:2020): a POST
with a JSON body and a `command`, as its other commands. Commands: `log`,
`task_start`, `task_progress`, `task_finish`, `notify`, `retract`,
`alert` and `observability_read`, which returns the in-memory state, so
Wox (`gm status`), an agent or `curl` can read it.

`alert` shows its `text` over the screen with `hs.alert` and keeps nothing:
it is for outcomes the user waits for and can't see otherwise, e.g. a
copied URL. `workflow.py` posts it with `alert()`, and a command started
with `run_command(..., alert=True)` alerts its outcome as `<name>:
<text>`, failures included.

## Storage

SQLite (`hs.sqlite3`) in
`~/.cache/grigoryvp-observability/observability.db`, with a minimal load
on the system as the main criterion:

- On start all tasks and notifications and the last 500 log lines are read
  into memory; the UI works from memory only.
- One small insert or update per write, WAL without a sync per commit, so a
  write doesn't wait for fsync on the main thread that also draws the ears.
- Deletes only by the user's buttons; no retention job.

## UI

- **Ears**: the left one shows what needs attention: the time of the
  latest started running task, else 🔔 for notifications; the right one
  the latest task's state. Details in `specs/notch.spec.md`.
- **Window**: an `hs.webview` under the notch (under the menu bar item
  without it) with three tabs: Notifications (a click on the left ear),
  Tasks (the right ear) and Log (only by switching to it). A click on the
  ear of the open tab closes it, on the other ear switches the tab; Escape
  and a click outside close it too. Each tab has Clear: all notifications,
  the finished tasks or the whole log. Notifications and tasks, running ones
  too, are also deleted one by one. The Log tab links the iTerm Script
  Console, where tracebacks stay.

## Clients

- **iTerm scripts**: `workflow.py` posts through one queue per process, so
  a task's updates keep their order. A user's command is a task; its steps
  and outcome also go to the log, so the log is the full history.
  Notifications are not logged: they are posted on every check.
- **Wox**: only reads, for `gm status`; its commands run in iTerm scripts,
  which write.
- **Hammerspoon**: calls `observability.lua` directly.

## Sources

- **Stale iTerm scripts**: `reload.py`, see `specs/reload.spec.md`.
- **New commits in remotes**: `gw.py`, see `specs/gw.spec.md`.
- **Stale Hammerspoon config**: every minute Hammerspoon compares the
  mtimes of the `*.lua` and `*.html` files it loads and `symbols.csv` with
  the time it loaded and posts `hammerspoon.stale` or retracts it.
