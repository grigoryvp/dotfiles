import os
import signal
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from periodic import __main__ as periodic

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the fake uv is in sh")

# Arguments: run --project <dir> --frozen --no-dev <task>
FAKE_UV = """#!/bin/sh
echo "$6" >> "$HOME/ran"
case "$6" in
  fails) exit 3 ;;
  hangs) exec sleep 60 ;;
  stubborn)
    sh -c 'trap "" TERM; echo $$ > "$HOME/pid"; while :; do sleep 0.1; done' &
    wait
    ;;
esac
"""


@pytest.fixture(autouse=True)
def fake_uv(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uv = home / "bin" / "uv"
    uv.parent.mkdir()
    uv.write_text(FAKE_UV)
    uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{uv.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(home))


def add(home: Path, name: str, where: str, project: str = "dotfiles/tools") -> None:
    path = home / project / name / "catalog-info.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(f"metadata:\n  name: {name}\n  periodic: {where}\n")


def ran(home: Path) -> list[str]:
    path = home / "ran"
    return path.read_text().split() if path.exists() else []


@pytest.mark.parametrize(
    ("leader", "expected", "reason"),
    [
        (True, ["everywhere", "single", "single2"], "single: done"),
        (False, ["everywhere"], "single: skipped, not the leader"),
        (None, ["everywhere"], "single: skipped, no answer"),
    ],
)
def test_leader_tasks(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    leader: bool | None,
    expected: list[str],
    reason: str,
) -> None:
    asked = []
    monkeypatch.setattr(periodic, "is_leader", lambda: asked.append(1) or leader)
    add(home, "everywhere", "all")
    add(home, "single", "leader")
    add(home, "single2", "leader", "tools")
    assert periodic.main() == 0
    assert ran(home) == expected
    assert reason in capsys.readouterr().out
    # An unknown leader is waited for only once
    assert len(asked) == (1 if leader is None else 2)


def test_broken_tasks_do_not_stop_others(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(periodic, "TIMEOUT_SEC", 0.5)
    add(home, "fails", "all")
    add(home, "hangs", "all")
    add(home, "mistyped", "leaders")
    add(home, "broken", "[")
    add(home, "works", "all", "tools")
    assert periodic.main() == 1
    assert ran(home) == ["fails", "hangs", "works"]
    out = capsys.readouterr().out
    assert "fails: exit code 3" in out
    assert "hangs: stopped after" in out
    assert "mistyped: metadata.periodic is 'leaders'" in out
    assert "broken: " in out


def wait_for(home: Path) -> int:
    deadline = time.monotonic() + 10
    while not (text := (home / "pid").read_text() if (home / "pid").exists() else ""):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return int(text)


def assert_gone(pid: int) -> None:
    deadline = time.monotonic() + 10
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_timeout_stops_child_that_ignores_sigterm(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(periodic, "TIMEOUT_SEC", 1)
    monkeypatch.setattr(periodic, "STOP_SEC", 0.5)
    add(home, "stubborn", "all")
    assert periodic.main() == 1
    assert_gone(wait_for(home))


def test_stopped_dispatcher_stops_its_task(home: Path) -> None:
    add(home, "stubborn", "all")
    dispatcher = subprocess.Popen([sys.executable, "-m", "periodic"])
    pid = wait_for(home)
    dispatcher.send_signal(signal.SIGTERM)
    assert dispatcher.wait(20) == 1
    assert_gone(pid)


def test_other_directories_are_not_tasks(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = home / "dotfiles" / "tools" / "plain"
    plain.mkdir(parents=True)
    assert periodic.main() == 0
    (plain / "catalog-info.yaml").write_text("metadata:\n  name: plain\n")
    assert periodic.main() == 0
    assert ran(home) == []
    assert f"no {home / 'tools'}" in capsys.readouterr().out


def test_tasks_of_this_project_have_commands() -> None:
    root = Path(__file__).parents[1]
    scripts = tomllib.loads((root / "pyproject.toml").read_text())["project"]["scripts"]
    tasks = [periodic.load(path) for path in root.glob("*/catalog-info.yaml")]
    assert {t.name: t.leader_only for t in tasks if t} == {
        "heartbeat": False,
        "report": True,
    }
    assert all(t.name in scripts for t in tasks if t)
