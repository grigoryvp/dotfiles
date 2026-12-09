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
* Sketch and Anki serve MCP over HTTP from inside the app. `app_bridge.py`
  is a stdio server in front of them:
  * 1mcp starts all backends on its own start, so `initialize` and list
    results come from `~/.cache/1mcp/<bundle id>.json`, and only methods
    that need the app launch it (hidden, in background).
  * An app running before the bridge needed it belongs to the user and is
    never quit. An app launched by the bridge is quit after 10 minutes
    without calls, unless the user brought it to front since.
* Sketch has no MCP authentication; AnkiConnect is removed since it has
  none either, and AnkiMCP requires the bearer key.
