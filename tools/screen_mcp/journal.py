import os
import socket
import threading
import uuid
from collections import deque
from datetime import UTC, datetime
from importlib.metadata import version
from itertools import count
from typing import Any

import httpx

from common import couchdb
from common.couchdb import Doc

DB = "screen-mcp"
HEARTBEAT_SEC = 300
RETRY_SEC = 10


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Journal:
    """Writes to CouchDB in background: it may start later than this program."""

    def __init__(self, http: httpx.Client) -> None:
        self._http = http
        self._events: deque[Doc] = deque(maxlen=1000)
        self._numbers = count()
        self._wake = threading.Event()
        self._stopping = False
        self._ready = False
        self._host: Doc = {
            "type": "host",
            "host": socket.gethostname(),
            "version": version("tools"),
            "pid": os.getpid(),
            "started_at": _now(),
        }
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self.event("start")
        self._thread.start()

    def stop(self) -> None:
        self.event("stop")
        self._stopping = True
        self._wake.set()
        self._thread.join(timeout=5)

    def event(self, kind: str, **fields: Any) -> None:
        at = _now()
        # Orders events of the same millisecond
        number = next(self._numbers)
        self._events.append(
            {
                "_id": f"event:{at}:{number:06}:{uuid.uuid4().hex[:8]}",
                "type": "event",
                "event": kind,
                "at": at,
                "host": self._host["host"],
                **fields,
            }
        )
        self._wake.set()

    def _loop(self) -> None:
        while True:
            self._wake.clear()
            stopping = self._stopping
            try:
                self.flush(running=not stopping)
                delay = HEARTBEAT_SEC
            except httpx.HTTPError:
                delay = RETRY_SEC
            if stopping:
                return
            self._wake.wait(delay)

    def flush(self, running: bool = True) -> None:
        if not self._ready:
            couchdb.create_db(self._http, DB)
            self._host["_id"] = couchdb.host_id(self._http)
            self._ready = True
        while self._events:
            doc = self._events[0]
            # 409: written by an attempt whose response was lost
            couchdb.request(self._http, DB, "PUT", doc["_id"], 409, json=doc)
            self._events.popleft()
        host = self._host | {"running": running, "seen_at": _now()}
        couchdb.replace(self._http, DB, host)
