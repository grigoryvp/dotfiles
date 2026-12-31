# screen-mcp

Lets an agent on another computer see the screen of this one, for example to
advise on a game that runs on a separate laptop.

## Design

- MCP over streamable HTTP, so a gateway connects to it without a bridge. One
  tool, `get_screenshot`.
- Listens on `127.0.0.1:3051`, `tailscale serve` forwards the tailnet port.
  Requests need `Authorization: Bearer <SCREEN_MCP_TOKEN>`.
- `SCREEN_MCP_TOKEN` and `COUCHDB_PASSWORD` come from the environment or
  `~/.env`. The token is the `screen-mcp` entry of KeePassXC, the same on all
  computers.
- The default is a downscaled JPEG to save tokens. Small text is read with
  `region`, which is in pixels of the full-size screen.
- Images over 3 MB are refused: 1mcp rejects results over 4 MiB, and base64
  adds a third.
- Exclusive fullscreen can't be captured and gives a black image, which the
  reply points out. Games have to run in borderless windowed mode.

## Windows

`configure_win.ps1` registers the scheduled task `screen-mcp`. It runs in the
desktop session, since a service has no screen. `uvw` and `gui-scripts` keep it
without a console window. The task fires every minute and does nothing while
the program runs, which restarts it after a crash.

## Journal

The local CouchDB database `screen-mcp`, which
[CouchDB Sync](../../specs/couchdb-sync.spec.md) copies to all computers.
Images are never written.

- `host:<CouchDB server uuid>`: one per computer, `host`, `version`,
  `started_at`, `running`, `seen_at`. Updated every 5 minutes and after each
  event. `running` with an old `seen_at` means a crash, a shutdown or no
  connection.
- `event:<UTC time>:<number>:<random>`: `start`, `stop`, `screenshot` with its
  parameters and result, `error`, `denied` for a wrong token.

Events wait in memory while CouchDB is down, up to 1000 of them.
