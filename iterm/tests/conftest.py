# Tests live outside AutoLaunch: iTerm runs every file there.
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "Scripts" / "AutoLaunch"))

import workflow


# Git that ignores the user's config (signing, hooks, default branch), for
# tests on real repos in tmp dirs.
@pytest.fixture
def git_env(tmp_path, monkeypatch) -> None:
    config = tmp_path / "gitconfig"
    config.write_text("[init]\n\tdefaultBranch = main\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")


# Observability writes of the code under test, instead of HTTP.
@pytest.fixture
def posts(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    def post(command: str, **fields) -> None:
        sent.append({"command": command, **fields})

    monkeypatch.setattr(workflow, "post", post)
    return sent
