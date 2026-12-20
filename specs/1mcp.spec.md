# MCP Gateway

All agents reach MCP servers through one 1mcp instance on
`127.0.0.1:3050` with OAuth enabled, so no MCP server without
authentication listens on the laptop on its own behalf.

* 1mcp runs as the `app.1mcp.agent` launch agent; `1mcp/mcp.json` is
  symlinked into `~/.config/1mcp`. Commands in it are found via the agent
  `PATH`, which includes `~/dotfiles/1mcp`.
* Secrets live in `~/.env`, written by `configure_macos.sh`: Telegram app
  credentials from the KeePassXC `Telegram` entry and a generated AnkiMCP
  key. The admin password for the OAuth consent page is in the login
  keychain (`1mcp-admin`).
* mcp-tg runs over stdio. Pinned 1mcp 0.40.4 has no Backend Sleep yet, so
  it stays up while 1mcp runs.
* 1mcp talks to mcp-tg on the 2026-07-28 protocol and drops the keepalive
  pings mcp-tg sends every 30 seconds, after which mcp-tg exits.
  `answer_pings.py` answers them instead. The legacy protocol would allow
  the pings, but then 1mcp runs a separate mcp-tg per Claude Code call, and
  Telegram revokes a session used from two processes at once. If mcp-tg
  exits anyway, the wrapper exits with its code and 1mcp restarts it.
* Sketch and Anki serve MCP over HTTP from inside the app. `app_bridge.py`
  is a stdio server in front of them:
  * 1mcp starts all backends on its own start, so `initialize` and list
    results come from `~/.cache/1mcp/<bundle id>.json`, and only methods
    that need the app launch it (hidden, in background).
  * An app running before the bridge needed it belongs to the user and is
    never quit. An app launched by the bridge is quit after 10 minutes
    without calls, unless the user brought it to front since. The front
    app is polled every 5 seconds, not during a call and not in the first
    30 seconds after the launch: an app may activate itself while starting.
  * For clients with roots or elicitation (Claude Code) 1mcp runs each call
    in a separate short-lived backend process. Ownership and last activity
    are therefore shared in `~/.cache/1mcp/<bundle id>.state.json`. Every
    bridge process runs the idle check, short-lived ones too, and only the
    idle check quits the app, never a bridge exit.
  * Known limitation: the state file has no inter-process lock, so of two
    bridges writing it at once one update may be lost.
* `image_preview.py` serves `preview_image_in_terminal`: Claude Code draws
  an image from an MCP tool result in the chat, while an image the agent
  opens with Read reaches only the model.
  * It speaks only the legacy protocol, like `app_bridge.py`: a stateless
    server gains nothing from one long-lived process. 1mcp then runs it per
    Claude Code call, so it imports only the standard library.
  * Paths must be absolute: the server runs in the working directory of the
    1mcp agent, not of the agent session.
  * Files over 2 MB are refused, not downscaled: 1mcp fails tool results
    over 4 MiB, base64 adds a third, and the agent can save a smaller image
    itself.
* OAuth grants are per tag and a refresh cannot widen them: after adding a
  backend, log every agent in again and tick its tag.
* After changing a tool definition of a legacy backend restart 1mcp, or
  Claude Code calls fail with `interaction_lost`: the long-lived process
  keeps the old definition.
* Sketch has no MCP authentication; AnkiConnect is removed since it has
  none either, and AnkiMCP requires the bearer key.
