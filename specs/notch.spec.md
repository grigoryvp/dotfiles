# Notch Status

The observability state (`specs/observability.spec.md`) and the ping
graphs next to the notch of the built-in display: a command started from
Wox (e.g. `gm merge`) shows its progress and result there, notifications
show an icon, and a click opens the observability window.

Why: always visible, unlike an iTerm window title, which the Minimal theme
hides. A tinted menu bar makes the black notch visible, so drawing at its
sides looks like part of the notch, like Boring Notch does. The tint is a
TODO in `hammerspoon/AGENTS.md`.

Status: done.

## Components

- **Hammerspoon module** (`hammerspoon/notch.lua`): draws the ears from
  the observability state, redrawn on its changes, ticks the elapsed time,
  expires results and passes the clicks to `init.lua`, which opens the
  observability window.
- **Hammerspoon app** (`hammerspoon/main.lua`): passes the ping graphs to
  the ears on every heartbeat (0.2 s), as it draws its menu bar item; they
  are drawn by `menuitem.graphElements()`, shared with that item. The item
  keeps only the CPU graph and the battery, unless there is no notch: see
  Without the notch.

## Geometry

- **Notch**: Hammerspoon has no API for it. `NSScreen`'s
  `auxiliaryTopLeftArea` and `auxiliaryTopRightArea` are the menu bar parts
  at its sides, so the notch is the gap between them. Read through
  `hs.osascript.javascript()` on start and on screen changes, and matched
  to `hs.screen` by x, the axis they share. Each call leaks its JavaScript
  VM with the AppKit bridge, megabytes, and macOS reports dozens of screen
  changes per second while the emoji picker is used: the result is cached
  by the screens' UUIDs and frames, and a change that keeps them is
  ignored. On the current MacBook: the
  left area ends at x = 771.5, the right one starts at 956.5, so the notch
  is 185 pt wide, the areas are 32 pt high and the menu bar 33 pt.
- **Ears**: two black shapes of the notch height, one on each side of it,
  with the outer bottom corner rounded like the notch's own, so the notch
  looks wider. Width: 80 pt each, from the content: a 6 pt pad off the
  rounded corner, 24 pt of text, the 42 pt ping graph of 20 columns, 4 pt
  gaps.
- **Screens**: only a screen with a notch, i.e. with non-empty auxiliary
  areas. No ears on external displays.
- **Level**: `mainMenu + 1`, above the menu bar, so the ears cover its
  tint. macOS moves a window one level below the menu bar (`mainMenu - 1`)
  down out of the menu bar area, but leaves this one in place. At this level
  macOS shows the ears in fullscreen spaces too, so they are hidden there,
  checked every second with the graphs.
- **Shape**: the black rectangle sticks out of the canvas at the top and
  10 pt under the notch, so only its outer bottom corner is rounded (8 pt,
  as the notch's) and the ear merges with the notch.
- **Overlap**: the ears cover the menu bar next to the notch: the end of
  the app menus on the left and the leftmost status items on the right.
  macOS itself moves menus and status items that don't fit away from the
  notch, but doesn't know about the ears: see App menus.

## App menus

macOS moves the app menus that don't fit at the left of the notch to its
right, but doesn't know about the ears, so a long menu bar can reach under
them. Then that ear narrows to an 8 pt strip, as wide as its rounded
corner, without content: the notch keeps its shape and the menu is visible.
The other ear stays.

- **Check**: the frames of the active app's menu bar items through
  Accessibility (`AXMenuBar` children, `AXFrame`), compared with the ears.
- **When**: on app activation (`hs.application.watcher`), on start and on
  screen changes, not by polling: an app rarely changes its menus while
  active. The result is cached by bundle ID; screen changes clear the
  cache, since the notch position changes.
- **Not handled**: an app that changes its menus while active, and status
  items on the right reaching the right ear (they are drawn by many apps;
  there are usually far fewer than fit the 771 pt).

On the current apps the menus end at 277 to 623 pt, before the left ear
at 691.5 pt.

## Content

The status is next to the notch, the graphs outside of it: there is no
status most of the time, and the empty part then looks like the notch
itself. The ping to the internet and the status icon matter more, so they
are on the right.

- **Left ear**: the ping graph to the router and what needs attention:
  the elapsed time of the latest started running task, so a ticking timer
  means that something runs (seconds, then `1m`, `1h`, `1d`, ticking once
  per unit to save battery); without running tasks 🔔 if there are
  notifications.
- **Right ear**: the ping graph to the internet and the state icon of the
  latest started task: ⌛ running, ✅ success, ⚠️ error.
- **Idle**: no tasks or notifications, or an expired result: the ears stay
  with the graphs only.
- **Narrowed**: neither status nor graph.
- **Expiry**: a result disappears from the right ear 10 minutes after the
  task finished; it stays in the observability window.
- **Texts**: task texts are not shown, there is no room; they are in the
  observability window. Menlo 12, white, centered.

## Without the notch

When no screen has a notch, e.g. a MacBook without one, or the geometry
can't be read, there are no ears, and their content goes into the menu bar
on the left of the CPU graph, from right to left: the ping graph to the
internet, the one to the router, the task icon, the attention text (time
or 🔔), then the message notifications and the timer, as before.

- **Items**: each graph and each ear text is a separate menu bar item; a
  text item is hidden while empty.
- **Order**: macOS puts an item shown back where it was removed, so each
  item is created on its first show, not on start: created and hidden at
  once, the items came back in a wrong order, the task icon between the
  ping graphs, once the graphs on their right got wider.
- **Same rules**: the texts, ticking and expiry are those of the ears.
- **Click**: on the text and ping graph items opens the observability
  window at the item, on the tab of the ear that holds them.
- **Switch**: checked on every heartbeat, so connecting or disconnecting a
  screen with a notch moves the content between the ears and the menu bar.

## Click

A click on the left ear opens the observability window on Notifications,
on the right one on Tasks (`specs/observability.spec.md`). The ears are
`hs.canvas` objects with mouse events enabled for this.

## Open questions

- Emoji or drawn icons: emoji are colored and may look foreign next to the
  black notch; a drawn spinner would show progress without the time.
