# Script Reloader

Restarts the iTerm AutoLaunch scripts whose code changed after they started,
so an edited `gm.py` doesn't keep running its old code until iTerm restarts.

Status: `iterm reload` and the notification about changed scripts are
done.

## Components

- **Wox plugin** (`wox/plugins/single-file/iterm.py`): `iterm` keyword and
  commands, only forwards them, as GM's does.
- **iTerm script** (`iterm/Scripts/AutoLaunch/reload.py`): all logic,
  reports to Observability (`specs/observability.spec.md`) like GM.

## Call chain

```
Wox (iterm reload, Enter)
  -> osascript: invoke API expression "iterm_reload()"
iTerm script: RPC iterm_reload() -> run_in_background(): restart
```

## Design

- **Restart**: through the script's item in the Scripts menu
  (`iterm2.MainMenu`), whose identifier is the script's path. The item stops
  a running script and launches a stopped one, so a restart selects it,
  waits until its checkmark is gone and selects it again. Why the menu: the
  API has no call to launch a script, and a script can't relaunch itself,
  since its auth cookie is single-use.
- **New scripts**: iTerm rebuilds the menu on changes in its Scripts
  folder, but its AutoLaunch is a symlink into dotfiles, and changes behind
  it aren't seen. So if a script has no menu item, a file is created and
  removed in the Scripts folder itself to trigger a rebuild.
- **Changed**: the newest mtime of the script and of the AutoLaunch modules
  it imports (transitively, found with `ast`) is later than its process
  start (`ps -o lstart`, one-second precision). So a change in `workflow.py`
  restarts `gm.py`, `sm.py` and `bookmarks.py`. A half-written script that doesn't
  parse counts by its own mtime, so neither the check nor the start of
  `reload.py` fails on it.
- **Not running scripts**: one-shot ones like `settings.py` are launched if
  their code changed since `reload.py` started: iTerm runs them together, so
  that's the code they ran. Scripts imported by others are skipped as
  modules, even `split.py`, which also runs as a script.
- **Notification**: every minute, and right after `iterm reload`, the same
  check posts `iterm.reload.stale` with the changed scripts or retracts it.
  A script restarted or launched by `iterm reload` counts as running the
  code it was started with: the new process may not be in `ps` yet.
- **Itself**: `reload.py` can't restart itself, as the stop would end the
  restart before the launch; the result and the notification ask to
  restart it by hand.
