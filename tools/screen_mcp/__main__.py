import uvicorn

from common import couchdb
from common.env import secret

from .journal import Journal
from .server import build

PORT = 3051


def main() -> None:
    token = secret("SCREEN_MCP_TOKEN")
    with couchdb.connect() as http:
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
