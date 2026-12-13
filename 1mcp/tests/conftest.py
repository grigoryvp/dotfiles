# Tests live outside 1mcp/: its dir is on the PATH of the 1mcp agent.
import contextlib
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

DIR = Path(__file__).parent.parent
sys.path.insert(0, str(DIR))


# Keeps the code under test away from the real ~/.cache/1mcp and ~/.env
@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    return path


# A proxy from the developer's env would capture the loopback test servers
@pytest.fixture(autouse=True)
def no_proxy(monkeypatch) -> None:
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)


# Stand-ins for the macOS tools that launch, find and quit apps: a test never
# touches a real app. Each call is logged to bin/<tool>.log.
@pytest.fixture(autouse=True)
def shims(tmp_path, monkeypatch) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("lsappinfo", "open", "osascript"):
        write_shim(bin_dir, tool, "")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return bin_dir


def write_shim(bin_dir: Path, tool: str, script: str) -> None:
    path = bin_dir / tool
    path.write_text(f'#!/bin/sh\necho "$@" >> "$0.log"\n{script}\n')
    path.chmod(0o755)


# Blocking reads from a hung process fail the test instead of hanging it
@contextlib.contextmanager
def killed_after(proc: subprocess.Popen[bytes], sec: float = 10) -> Iterator[None]:
    timer = threading.Timer(sec, proc.kill)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        proc.kill()
