import json
from typing import Any
from urllib.parse import unquote

import httpx


class FakeCouch:
    """One database, which has to be created first."""

    def __init__(self, db: str) -> None:
        self.docs: dict[str, dict[str, Any]] = {}
        self.down = False
        self._db = db
        self._created = False

    def client(self) -> httpx.Client:
        transport = httpx.MockTransport(self.handle)
        return httpx.Client(base_url="http://couch", transport=transport)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        path = unquote(request.url.raw_path.decode())
        if path == "/":
            return httpx.Response(200, json={"uuid": "laptop-1"})
        if path == f"/{self._db}" and request.method == "PUT":
            status = 412 if self._created else 201
            self._created = True
            return httpx.Response(status)
        if not self._created or not path.startswith(f"/{self._db}/"):
            return httpx.Response(404)
        doc_id = path.removeprefix(f"/{self._db}/")
        old = self.docs.get(doc_id)
        if request.method == "GET":
            return httpx.Response(200, json=old) if old else httpx.Response(404)
        doc = json.loads(request.content)
        if old and doc.get("_rev") != old["_rev"]:
            return httpx.Response(409)
        rev = str(int(old["_rev"]) + 1) if old else "1"
        self.docs[doc_id] = doc | {"_rev": rev}
        return httpx.Response(201, json={"rev": rev})

    def events(self) -> list[dict[str, Any]]:
        return [d for i, d in sorted(self.docs.items()) if i.startswith("event:")]
