import os
import shlex
import sys
from pathlib import Path

import httpx
import uvicorn

from .journal import Journal
from .server import build

COUCHDB_URL = "http://127.0.0.1:5984"
PORT = 3051


def secret(name: str) -> str:
    if value := os.environ.get(name):
        return value
    path = Path.home() / ".env"
    for line in path.read_text().splitlines() if path.exists() else []:
        key, _, value = line.strip().removeprefix("export ").partition("=")
        # An empty token would let everyone in
        if key.strip() == name and value.strip():
            return "".join(shlex.split(value, comments=True))
    sys.exit(f"❌ {name} is not set in ~/.env")


def main() -> None:
    token = secret("SCREEN_MCP_TOKEN")
    auth = httpx.BasicAuth("admin", secret("COUCHDB_PASSWORD"))
    with httpx.Client(
        base_url=COUCHDB_URL, auth=auth, timeout=5, trust_env=False
    ) as http:
        journal = Journal(http)
        journal.start()
        try:
            # Localhost only, Tailscale forwards the tailnet port. The default
            # log config needs stdout, which a GUI program does not have.
            uvicorn.run(
                build(token, journal), host="127.0.0.1", port=PORT, log_config=None
            )
        except BaseException as e:
            # Uvicorn exits with SystemExit if the port is taken
            if not isinstance(e, KeyboardInterrupt):
                journal.event("error", error=f"{type(e).__name__}: {e}")
            raise
        finally:
            journal.stop()


if __name__ == "__main__":
    main()
