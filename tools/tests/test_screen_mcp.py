import base64
import io
import json
from typing import Any
from urllib.parse import unquote

import httpx
import pytest
from PIL import Image
from starlette.testclient import TestClient

from screen_mcp import __main__ as cli
from screen_mcp import capture
from screen_mcp.capture import CaptureError, render
from screen_mcp.journal import Journal
from screen_mcp.server import build


class FakeCouch:
    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}
        self.down = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        path = unquote(request.url.raw_path.decode())
        if path == "/":
            return httpx.Response(200, json={"uuid": "laptop-1"})
        doc_id = path.removeprefix("/screen-mcp").removeprefix("/")
        if not doc_id:
            return httpx.Response(412)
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


@pytest.fixture
def couch() -> FakeCouch:
    return FakeCouch()


@pytest.fixture
def journal(couch: FakeCouch) -> Journal:
    transport = httpx.MockTransport(couch.handle)
    return Journal(httpx.Client(base_url="http://couch", transport=transport))


def gradient(width: int, height: int) -> Image.Image:
    return Image.linear_gradient("L").resize((width, height)).convert("RGB")


def test_render_downscales_and_keeps_aspect() -> None:
    shot = render(gradient(3840, 2160), None, 1568, "jpeg", 80)
    image = Image.open(io.BytesIO(shot.data))
    assert (image.format, image.size) == ("JPEG", (1568, 882))
    assert "3840x2160" in shot.summary


def test_render_region_is_not_downscaled() -> None:
    source = gradient(400, 200)
    shot = render(source, (300, 100, 500, 50), 0, "png", 80)
    image = Image.open(io.BytesIO(shot.data))
    assert image.size == (100, 50)
    assert image.getpixel((0, 0)) == source.getpixel((300, 100))


def test_render_rejects_region_outside() -> None:
    with pytest.raises(CaptureError, match="400x200"):
        render(gradient(400, 200), (400, 0, 10, 10), 0, "png", 80)


def test_render_rejects_large_result() -> None:
    noise = Image.effect_noise((3000, 2000), 100).convert("RGB")
    with pytest.raises(CaptureError, match="use jpeg"):
        render(noise, None, 0, "png", 80)


def test_render_tells_about_black_screen() -> None:
    assert "all black" in render(Image.new("RGB", (9, 9)), None, 0, "png", 80).summary


def test_journal_survives_couchdb_outage(couch: FakeCouch, journal: Journal) -> None:
    couch.down = True
    journal.event("start")
    with pytest.raises(httpx.HTTPError):
        journal.flush()
    couch.down = False
    journal.flush()
    journal.flush()
    assert [e["event"] for e in couch.events()] == ["start"]
    host = couch.docs["host:laptop-1"]
    assert host["running"] and host["_rev"] == "2"


def test_journal_marks_host_stopped(couch: FakeCouch, journal: Journal) -> None:
    journal.start()
    journal.stop()
    assert [e["event"] for e in couch.events()] == ["start", "stop"]
    assert couch.docs["host:laptop-1"]["running"] is False


def call(client: TestClient, token: str, arguments: dict[str, Any]) -> Any:
    return client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Host": "gaming:3051",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "get_screenshot", "arguments": arguments},
        },
    )


def test_screenshot_over_http(
    couch: FakeCouch, journal: Journal, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(capture, "grab", lambda display: gradient(400, 200))
    with TestClient(build("secret", journal)) as client:
        reply = call(client, "secret", {"region": [0, 0, 100, 50], "format": "png"})
        text, image = reply.json()["result"]["content"]
        assert "400x200" in text["text"]
        assert image["mimeType"] == "image/png"
        data = base64.b64decode(image["data"])
        assert Image.open(io.BytesIO(data)).size == (100, 50)
        failed = call(client, "secret", {"region": [900, 0, 1, 1]})
        assert failed.json()["result"]["isError"]
        assert "outside" in failed.json()["result"]["content"][0]["text"]
    journal.flush()
    done, error = couch.events()
    assert (done["event"], done["params"]["format"]) == ("screenshot", "png")
    assert (error["event"], error["error"][:12]) == ("error", "CaptureError")


def test_wrong_token_is_denied(couch: FakeCouch, journal: Journal) -> None:
    with TestClient(build("secret", journal)) as client:
        assert call(client, "wrong", {}).status_code == 401
        assert client.get("/mcp").status_code == 401
    journal.flush()
    assert [e["event"] for e in couch.events()] == ["denied"]


def test_secret_comes_from_env_file(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli.Path, "home", lambda: tmp_path)
    monkeypatch.delenv("SCREEN_MCP_TOKEN", raising=False)
    (tmp_path / ".env").write_text("export A=\nexport SCREEN_MCP_TOKEN=abc\n")
    assert cli.secret("SCREEN_MCP_TOKEN") == "abc"
    with pytest.raises(SystemExit):
        cli.secret("MISSING")
    with pytest.raises(SystemExit):
        cli.secret("A")
