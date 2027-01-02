from typing import Any
from urllib.parse import quote

import httpx

from common.env import secret

Doc = dict[str, Any]

URL = "http://127.0.0.1:5984"


def connect(retries: int = 0) -> httpx.Client:
    return httpx.Client(
        base_url=URL,
        auth=httpx.BasicAuth("admin", secret("COUCHDB_PASSWORD")),
        timeout=5,
        trust_env=False,
        transport=httpx.HTTPTransport(retries=retries),
    )


def request(
    http: httpx.Client, db: str, method: str, doc_id: str, *ok: int, **kwargs: Any
) -> httpx.Response:
    """Raises on an error status, except for the ones in ok."""
    path = f"/{db}/{quote(doc_id, safe='')}" if doc_id else f"/{db}"
    response = http.request(method, path, **kwargs)
    if response.status_code not in ok:
        response.raise_for_status()
    return response


def create_db(http: httpx.Client, db: str) -> None:
    request(http, db, "PUT", "", 412)


def host_id(http: httpx.Client) -> str:
    """Id of this computer: stable, unlike a hostname that depends on the network."""
    root = http.get("/")
    root.raise_for_status()
    return f"host:{root.json()['uuid']}"


def replace(http: httpx.Client, db: str, doc: Doc) -> None:
    old = request(http, db, "GET", doc["_id"], 404)
    if old.status_code != 404:
        doc = doc | {"_rev": old.json()["_rev"]}
    request(http, db, "PUT", doc["_id"], json=doc)
