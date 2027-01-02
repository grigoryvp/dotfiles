import json
import os
import socket
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from common import couchdb
from common.etcd import is_leader

DB = "heartbeat"


def name() -> str:
    """Name in the tailnet, which is also the one in the etcd cluster.

    Hostnames are not unique, and on macOS depend on the network.
    """
    conf = Path.home() / ".config" / "etcd" / "etcd.yml"
    for line in conf.read_text().splitlines() if conf.exists() else []:
        if line.startswith("name: "):
            return line.removeprefix("name: ").strip()
    return tailnet_name() or socket.gethostname()


def tailnet_name() -> str:
    # The cask does not add the cli to PATH
    app = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    try:
        status = subprocess.run(
            [app if os.path.exists(app) else "tailscale", "status", "--json"],
            env=os.environ | {"TAILSCALE_BE_CLI": "1"},
            capture_output=True,
            check=True,
            timeout=10,
        )
        return json.loads(status.stdout)["Self"]["DNSName"].split(".")[0]
    except OSError, subprocess.SubprocessError, ValueError, KeyError:
        return ""


def beat(http: httpx.Client) -> None:
    leader = None
    error = None
    try:
        leader = is_leader()
    except (httpx.HTTPError, RuntimeError) as e:
        # Reported after the write, the computer itself is alive
        error = e
    doc = {
        "host": name(),
        "leader": leader,
        "seen_at": datetime.now(UTC).isoformat(timespec="milliseconds"),
    }
    couchdb.create_db(http, DB)
    couchdb.replace(http, DB, doc | {"_id": couchdb.host_id(http)})
    if error:
        raise RuntimeError(f"etcd: {error}") from error


def main() -> None:
    # CouchDB may still be starting after login, this waits for half a minute
    with couchdb.connect(retries=7) as http:
        try:
            beat(http)
        except httpx.HTTPError as e:
            sys.exit(f"❌ CouchDB: {e}")
        except RuntimeError as e:
            sys.exit(f"❌ {e}")


if __name__ == "__main__":
    main()
