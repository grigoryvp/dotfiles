import os
import shutil
import signal
import socket
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from common import etcd


class Node:
    def __init__(self, name: str, client: int, peer: int) -> None:
        self.name = name
        self.url = f"http://127.0.0.1:{client}"
        self.peer = f"http://127.0.0.1:{peer}"
        self.process: subprocess.Popen[bytes] | None = None

    def start(self, cluster: str, path: Path) -> None:
        with (path / f"{self.name}.log").open("wb") as log:
            self.process = subprocess.Popen(
                ["etcd", "--name", self.name, "--data-dir", str(path / self.name)]
                + ["--listen-client-urls", self.url]
                + ["--advertise-client-urls", self.url]
                + ["--listen-peer-urls", self.peer]
                + ["--initial-advertise-peer-urls", self.peer]
                + ["--initial-cluster", cluster]
                + ["--heartbeat-interval", "50", "--election-timeout", "500"],
                stdout=log,
                stderr=log,
            )

    def signal(self, number: int) -> None:
        assert self.process
        self.process.send_signal(number)

    def is_leader(self) -> bool | None:
        return etcd.is_leader(self.url, wait=0)


def eventually(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.1)


def ctl(node: Node, *args: str, stdin: bytes = b"") -> None:
    command = ["etcdctl", f"--endpoints={node.url}", *args]
    subprocess.run(command, input=stdin, check=True, capture_output=True, timeout=20)


@pytest.fixture
def cluster(home: Path) -> Iterator[list[Node]]:
    (home / ".env").write_text("export IS_ETCD_LEADER=1\n")
    sockets = [socket.create_server(("127.0.0.1", 0)) for _ in range(6)]
    ports = [s.getsockname()[1] for s in sockets]
    for s in sockets:
        s.close()
    nodes = [Node(f"n{i}", ports[i], ports[i + 3]) for i in range(3)]
    try:
        for node in nodes:
            node.start(",".join(f"{n.name}={n.peer}" for n in nodes), home)
        eventually(lambda: all(n.is_leader() is not None for n in nodes))
        # As in etcd-sync.sh: the check must work without the password
        ctl(nodes[0], "user", "add", "root", "--interactive=false", stdin=b"secret\n")
        ctl(nodes[0], "auth", "enable")
        yield nodes
    finally:
        for node in nodes:
            if node.process:
                # Also ends a stopped process
                node.process.kill()
                node.process.wait()


@pytest.mark.skipif(os.name == "nt", reason="no SIGSTOP")
@pytest.mark.skipif(
    not shutil.which("etcd") or not shutil.which("etcdctl"),
    reason="no etcd or etcdctl, the leader check is not tested",
)
def test_only_one_leader(cluster: list[Node], home: Path) -> None:
    eventually(lambda: [n.is_leader() for n in cluster].count(True) == 1)
    old = next(n for n in cluster if n.is_leader())
    others = [n for n in cluster if n is not old]

    # Same as a laptop that falls asleep and wakes up
    old.signal(signal.SIGSTOP)
    eventually(lambda: any(n.is_leader() for n in others))
    old.signal(signal.SIGCONT)
    assert old.is_leader() is not True
    eventually(lambda: [n.is_leader() for n in cluster].count(True) == 1)

    leader = next(n for n in cluster if n.is_leader())
    (home / ".env").write_text("export IS_ETCD_LEADER=\n")
    assert leader.is_leader() is False
    (home / ".env").write_text("export IS_ETCD_LEADER=1\n")

    for node in cluster:
        if node is not leader:
            node.signal(signal.SIGKILL)
    assert leader.is_leader() is None


def test_no_etcd(home: Path) -> None:
    (home / ".env").write_text("export IS_ETCD_LEADER=1\n")
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    assert etcd.is_leader(f"http://127.0.0.1:{port}", wait=0) is None


def test_missing_metric_is_an_error() -> None:
    with pytest.raises(RuntimeError):
        etcd._metric("etcd_server_has_leader 1\n")
