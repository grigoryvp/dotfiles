# Git Watch (GW)

Tells when remotes of the user's repositories have new commits, e.g. pushed
from another computer. `watch.json` in the repo root lists the repositories
and sets the pause between checks in seconds. It is read before every check,
so an edit needs no restart.

Status: done, not tested end to end in iTerm.

## Components

Only an iTerm script (`iterm/Scripts/AutoLaunch/gw.py`) that posts to
Observability (`specs/observability.spec.md`); no Wox commands yet.

## Design

- **New** means that the tip of the checked-out branch's upstream isn't in
  `HEAD`. Other branches aren't checked. The notification goes away by
  itself after a pull.
- **`git ls-remote`, not a fetch**: a check changes nothing in the
  repository, so it can't collide with the user's own pull or push. The
  price: the commits aren't here, so they can't be counted or listed.
- **One notification per repository**, which a failed check leaves as it is:
  Hammerspoon keeps it, so GW doesn't have to remember it over restarts.
- **A missing directory** is skipped without an error: `watch.json` is
  shared by the computers, and a repository may be cloned on some of
  them only. Its notification, if any, goes away.
- **Failures** share one more notification. A broken `watch.json` and a
  wrong path, a directory that isn't a repository, are shown at once,
  since waiting doesn't help. The rest only after 30 minutes without a
  successful check, not counting sleep: a laptop
  is often offline and a rebase detaches `HEAD`, but a revoked key or a
  branch without an upstream must not pass for "nothing new". They don't go
  to the log: at a check a minute they would bury the history of the user's
  commands.
