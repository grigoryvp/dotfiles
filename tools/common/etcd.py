import re
import time

import httpx

from common.env import from_file

URL = "http://127.0.0.1:2379"


def is_leader(url: str = URL, wait: float = 60) -> bool | None:
    """Tell if leader tasks run on this computer, None if it is not known."""
    # Etcd may elect such a computer until etcd-sync.sh passes the leadership
    if not from_file("IS_ETCD_LEADER"):
        return False
    deadline = time.monotonic() + wait
    # Without a quorum etcd itself answers in up to 11 seconds
    with httpx.Client(base_url=url, timeout=15, trust_env=False) as http:
        while True:
            try:
                # Needs a quorum, so it goes first: after sleep a former leader
                # takes itself for the leader until it hears from the others
                if http.get("/health").status_code == 200:
                    return _metric(http.get("/metrics").raise_for_status().text)
            except httpx.TransportError:
                pass
            # Peers are not reachable at once after sleep
            if time.monotonic() >= deadline:
                return None
            time.sleep(1)


def _metric(text: str) -> bool:
    found = re.search(r"^etcd_server_is_leader (\d)$", text, re.MULTILINE)
    if not found:
        # Not None: an etcd upgrade would silently turn leader tasks off
        raise RuntimeError("no etcd_server_is_leader in the metrics of etcd")
    return found[1] == "1"
