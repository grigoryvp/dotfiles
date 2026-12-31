import contextlib
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

DIR = Path(__file__).parent.parent
sys.path.insert(0, str(DIR))


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    return path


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
