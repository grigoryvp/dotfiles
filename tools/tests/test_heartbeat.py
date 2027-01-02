import socket
from pathlib import Path

import httpx
import pytest
from fake_couch import FakeCouch

from heartbeat import __main__ as heartbeat


def write_conf(home: Path) -> None:
    conf = home / ".config" / "etcd" / "etcd.yml"
    conf.parent.mkdir(parents=True)
    conf.write_text("name: laptop\ndata-dir: /tmp\n")


def test_beat_keeps_one_document(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_conf(home)
    couch = FakeCouch("heartbeat")
    for leader in (True, None):
        monkeypatch.setattr(heartbeat, "is_leader", lambda leader=leader: leader)
        heartbeat.beat(couch.client())
        doc = couch.docs["host:laptop-1"]
        assert (doc["host"], doc["leader"]) == ("laptop", leader)
        assert doc["seen_at"].endswith("+00:00")
    assert len(couch.docs) == 1


@pytest.mark.parametrize(
    "error", [RuntimeError("no metric"), httpx.HTTPError("status 500")]
)
def test_beat_survives_etcd_error(
    home: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    write_conf(home)
    couch = FakeCouch("heartbeat")

    def fail() -> bool:
        raise error

    monkeypatch.setattr(heartbeat, "is_leader", fail)
    with pytest.raises(RuntimeError, match="etcd: "):
        heartbeat.beat(couch.client())
    assert couch.docs["host:laptop-1"]["leader"] is None


def test_name_outside_of_cluster(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(heartbeat, "tailnet_name", lambda: "tailnet")
    assert heartbeat.name() == "tailnet"
    monkeypatch.setattr(heartbeat, "tailnet_name", lambda: "")
    assert heartbeat.name() == socket.gethostname()
