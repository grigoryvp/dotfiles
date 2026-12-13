import asyncio
import subprocess
from pathlib import Path

import pytest
import sm


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sm, "SKILLS_DIR", tmp_path / "skills")
    monkeypatch.setattr(sm, "AGENT_DIRS", [tmp_path / "agent"])
    return tmp_path


def skill(home: Path, source: str, name: str) -> Path:
    path = home / "skills" / source / name
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text("")
    return path


def test_sync_links_skills(home, posts):
    first = skill(home, "a-source", "review")
    skill(home, "b-source", "review")
    deploy = skill(home, "b-source", "deploy")
    # Not a skill without SKILL.md.
    (home / "skills" / "b-source" / "scripts").mkdir()
    agent = home / "agent"
    agent.mkdir()
    # Not SM's own: stays and takes the name.
    (agent / "deploy").mkdir()
    (agent / "stale").symlink_to(home / "skills" / "a-source" / "gone")

    summary = sm.sync()

    assert (agent / "review").resolve() == first
    assert (agent / "deploy").is_dir() and not (agent / "deploy").is_symlink()
    assert not (agent / "stale").is_symlink()
    assert not (agent / "scripts").exists()
    assert summary == (
        "2 skills, +1 -1, skipped review (b-source), skipped deploy (taken in ~/agent)"
    )
    assert deploy.exists()


def test_sync_is_idempotent(home, posts):
    skill(home, "a-source", "review")
    sm.sync()
    assert sm.sync() == "1 skills, +0 -0"


def test_own_remote():
    for url in [
        "https://github.com/grigoryvp/skills",
        "git@github.com:grigoryvp/skills",
        "ssh://git@github.com/grigoryvp/skills",
    ]:
        assert sm.OWN_REMOTE.fullmatch(url)
    for url in [
        "https://github.com/other/skills",
        "https://github.com/grigoryvp/skills/../x",
        "https://gitlab.com/grigoryvp/skills",
    ]:
        assert not sm.OWN_REMOTE.fullmatch(url)


def git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def test_pull_skips_non_git(tmp_path, posts):
    assert asyncio.run(sm.pull(tmp_path, None)) is None


def test_pull_refuses_foreign_remote(tmp_path, posts):
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "remote", "add", "origin", "https://github.com/other/skills")
    git(tmp_path, "config", "branch.main.remote", "origin")
    assert asyncio.run(sm.pull(tmp_path, None)) is False
    assert any("not on github.com/grigoryvp" in p["text"] for p in posts)
