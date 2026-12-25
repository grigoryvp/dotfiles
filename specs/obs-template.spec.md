# OBS Template

Scenes, sources and filters of OBS are shared between the laptops through git,
everything else in its config belongs to a computer. OBS keeps both in one
file and rewrites it on every start and exit, so that file is not in git.

Status: done.

## Commands

- `obs save`: OBS -> `obs/template.json`, before a commit.
- `obs load`: `obs/template.json` -> OBS, after a `git pull`.

`obs` is a function in `shell-cfg.sh`, other arguments go to the `obs` of
Homebrew, which starts the app. `configure_macos.sh` loads the template only
if OBS has no `main` collection, later updates are up to the user.

## What is local

- The selected camera, display and window. The camera mode too: modes differ
  between cameras.
- The file of an image source: pictures from `~/Pictures` are not in git.
- Microphones and audio outputs except their filters: level and mute depend on
  the device. Mute and level of other sources are in the template: screen
  captures are muted on purpose to record system audio once.
- Hotkeys and everything outside of sources: current scene, transitions,
  preview zoom, settings of scripts.

A source keeps its local values by `uuid`, so it can be renamed. New sources
come without a device, `obs load` lists them.

Lua scripts are not in the template, but `obs load` registers every
`obs/*.lua` in OBS and removes the deleted ones: otherwise a new script would
have to be added by hand on each laptop.

Paths in the template are absolute: the repo has to be in the same place on
all laptops.

## Design

- **Load restarts OBS.** It reads the collection only on start and overwrites
  it on exit. So `obs load` refuses to work during a recording, a stream or a
  call through the virtual camera, which it finds in the OBS log.
- **Save doesn't.** OBS doesn't write moves in the preview and visibility
  changes to disk until exit or another edit, so `save-on-request.lua` makes
  it save when `obs save` creates a request file.
- **No silent loss.** A copy of the last loaded or saved template lies next to
  the config of OBS. If OBS differs from it, `obs load` would drop edits; if
  `obs/template.json` does, `obs save` would revert a `git pull`. Both refuse
  without `--force`. With changes on both sides: save and commit first, then
  pull and merge in git. The config replaced by the last `obs load` is in
  `main.json.before-load`.
- **Parked audio.** `capture-on-demand.lua` removes system audio sources from
  scenes while nothing is recorded. The template always has them in scenes,
  without a transform: it is lost with the removed scene item.
- **`id_counter`** grows with each such removal, so it is local, but never
  lower than the ids of the items, or OBS would repeat them.
- **`prev_ver`**, the OBS version that OBS uses to migrate old settings, is
  stored once instead of in each source, and a new version alone is not a
  change. `obs save` never lowers it, or laptops with different versions of
  OBS would change it back and forth.
