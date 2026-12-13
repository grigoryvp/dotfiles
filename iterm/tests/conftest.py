# Tests live outside AutoLaunch: iTerm runs every file there.
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "Scripts" / "AutoLaunch"))

import workflow


# Observability writes of the code under test, instead of HTTP.
@pytest.fixture
def posts(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    def post(command: str, **fields) -> None:
        sent.append({"command": command, **fields})

    monkeypatch.setattr(workflow, "post", post)
    return sent
