import os
import socket
import threading
import uuid
from collections import deque
from datetime import UTC, datetime
from importlib.metadata import version
from itertools import count
from typing import Any
from urllib.parse import quote

import httpx

Doc = dict[str, Any]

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
            self._request("PUT", "", 412)
            root = self._http.get("/")
            root.raise_for_status()
            # Stable, unlike a hostname that depends on the network
            self._host["_id"] = f"host:{root.json()['uuid']}"
            self._ready = True
        while self._events:
            doc = self._events[0]
            # 409: written by an attempt whose response was lost
            self._request("PUT", _path(doc["_id"]), 409, json=doc)
            self._events.popleft()
        self._write_host(running)

    def _write_host(self, running: bool) -> None:
        path = _path(self._host["_id"])
        old = self._request("GET", path, 404)
        doc = self._host | {"running": running, "seen_at": _now()}
        if old.status_code != 404:
            doc["_rev"] = old.json()["_rev"]
        self._request("PUT", path, json=doc)

    def _request(
        self, method: str, path: str, *ok: int, **kwargs: Any
    ) -> httpx.Response:
        response = self._http.request(method, f"/{DB}{path}", **kwargs)
        if response.status_code not in ok:
            response.raise_for_status()
        return response


def _path(doc_id: str) -> str:
    return f"/{quote(doc_id, safe='')}"
