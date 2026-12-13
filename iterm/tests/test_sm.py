import asyncio
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
import sm
import workflow
from fake_iterm import FakeITerm, until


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


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def test_pull_skips_non_git(tmp_path, posts, git_env):
    assert asyncio.run(sm.pull(tmp_path, None)) is None


def test_pull_refuses_foreign_remote(tmp_path, posts, git_env):
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "remote", "add", "origin", "https://github.com/other/skills")
    git(tmp_path, "config", "branch.main.remote", "origin")
    assert asyncio.run(sm.pull(tmp_path, None)) is False
    assert any("not on github.com/grigoryvp" in p["text"] for p in posts)


def logged(posts: list[dict]) -> list[str]:
    return [p["text"] for p in posts if p["command"] == "log"]


def test_sync_repoints_link_to_winning_source(home, posts):
    first = skill(home, "a-source", "review")
    skill(home, "b-source", "review")
    agent = home / "agent"
    agent.mkdir()
    (agent / "review").symlink_to(home / "skills" / "b-source" / "review")

    assert sm.sync() == "1 skills, +1 -1, skipped review (b-source)"
    assert os.readlink(agent / "review") == str(first)
    assert sm.sync() == "1 skills, +0 -0, skipped review (b-source)"
    assert "sm sync: skipped review (b-source)" in logged(posts)


def test_sync_repoints_dangling_link(home, posts):
    second = skill(home, "b-source", "review")
    agent = home / "agent"
    agent.mkdir()
    (agent / "review").symlink_to(home / "skills" / "a-source" / "review")

    assert sm.sync() == "1 skills, +1 -1"
    assert (agent / "review").resolve() == second
    assert sm.sync() == "1 skills, +0 -0"


def test_sync_keeps_foreign_entries(home, posts):
    skill(home, "a-source", "deploy")
    agent = home / "agent"
    agent.mkdir()
    links = {
        "synced": str(home / "elsewhere"),
        # Shares the prefix, not the directory.
        "x": str(home / "skillsold" / "x"),
        "y": "../skills/../elsewhere/y",
        # Dangling, with the name of a skill.
        "review": str(home / "missing"),
    }
    for name, target in links.items():
        (agent / name).symlink_to(target)
    (agent / ".system").mkdir()
    (agent / "notes.txt").write_text("")
    skill(home, "a-source", "review")

    assert sm.sync() == "2 skills, +1 -0, skipped review (taken in ~/agent)"
    assert {name: os.readlink(agent / name) for name in links} == links
    assert (agent / ".system").is_dir()
    assert (agent / "notes.txt").is_file()


# Its links stay SM's own, though they resolve outside ~/skills.
def test_sync_symlinked_source(home, tmp_path, posts):
    repo = tmp_path / "elsewhere"
    (repo / "review").mkdir(parents=True)
    (repo / "review" / "SKILL.md").write_text("")
    (home / "skills").mkdir()
    (home / "skills" / "linked").symlink_to(repo)

    assert sm.sync() == "1 skills, +1 -0"
    assert sm.sync() == "1 skills, +0 -0"


def test_own_target(home):
    agent = home / "agent"
    agent.mkdir()
    (agent / "r").symlink_to("../skills/a/review")
    (agent / "d").mkdir()
    assert sm.own_target(agent / "r") == home / "skills" / "a" / "review"
    assert sm.own_target(agent / "d") is None


# ~/.claude is a symlink into dotfiles.
def test_sync_links_work_through_symlinked_agent_dir(home, monkeypatch, posts):
    (home / "dotfiles" / "claude").mkdir(parents=True)
    (home / ".claude").symlink_to(home / "dotfiles" / "claude")
    monkeypatch.setattr(sm, "AGENT_DIRS", [home / ".claude" / "skills"])
    skill(home, "a-source", "review")

    assert sm.sync() == "1 skills, +1 -0"
    assert os.path.isabs(os.readlink(home / ".claude" / "skills" / "review"))
    assert (home / "dotfiles" / "claude" / "skills" / "review" / "SKILL.md").is_file()
    assert sm.sync() == "1 skills, +0 -0"


def test_sync_skips_hidden_and_non_skills(home, posts):
    skill(home, ".cache", "x")
    skill(home, "src", ".hidden")
    (home / "skills" / "src" / "odd" / "SKILL.md").mkdir(parents=True)
    (home / "skills" / "README.md").write_text("")

    assert sm.sync() == "0 skills, +0 -0"
    assert list((home / "agent").iterdir()) == []


def test_sync_without_skills_dir_removes_links(home, posts):
    skill(home, "a-source", "review")
    sm.sync()
    shutil.rmtree(home / "skills")

    assert sm.sync() == "0 skills, +0 -1"
    assert list((home / "agent").iterdir()) == []


def test_sync_links_into_every_agent_dir(home, monkeypatch, posts):
    deep = home / "a" / "deep" / "skills"
    other = home / "b"
    monkeypatch.setattr(sm, "AGENT_DIRS", [deep, other])
    first = skill(home, "a-source", "review")

    assert sm.sync() == "1 skills, +1 -0"
    assert (deep / "review").resolve() == first
    assert (other / "review").resolve() == first


def test_sync_warns_per_agent_dir(home, monkeypatch, posts):
    deep = home / "a" / "deep" / "skills"
    other = home / "b"
    (other / "review").mkdir(parents=True)
    monkeypatch.setattr(sm, "AGENT_DIRS", [deep, other])
    skill(home, "a-source", "review")

    assert sm.sync() == "1 skills, +1 -0, skipped review (taken in ~/b)"
    assert (deep / "review").is_symlink()
    assert "sm sync: skipped review (taken in ~/b)" in logged(posts)


def commit(work: Path, name: str) -> None:
    (work / name).parent.mkdir(parents=True, exist_ok=True)
    (work / name).write_text(name)
    git(work, "add", ".")
    git(work, "commit", "-m", name)
    git(work, "push", "origin", "HEAD")


# A bare repo stands in for github.com/grigoryvp/skills, served by a fake
# ssh; "upstream" pushes to it.
class GitHub:
    def __init__(self, tmp_path: Path):
        self.bare = tmp_path / "github.git"
        subprocess.run(
            ["git", "init", "--bare", "-b", "main", str(self.bare)],
            check=True,
            capture_output=True,
        )
        self.upstream = tmp_path / "upstream"
        self.clone(self.upstream, "file://" + str(self.bare))
        commit(self.upstream, "first")

    def clone(self, path: Path, url: str = "git@github.com:grigoryvp/skills.git"):
        subprocess.run(
            ["git", "clone", str(self.bare), str(path)], check=True, capture_output=True
        )
        git(path, "remote", "set-url", "origin", url)

    def head(self) -> str:
        return git(self.bare, "rev-parse", "HEAD")


@pytest.fixture
def github(tmp_path, monkeypatch, git_env) -> GitHub:
    hub = GitHub(tmp_path)
    ssh = tmp_path / "ssh"
    ssh.write_text(f"#!/bin/sh\nexec git-upload-pack {shlex.quote(str(hub.bare))}\n")
    ssh.chmod(0o755)
    monkeypatch.setenv("GIT_SSH_COMMAND", str(ssh))
    monkeypatch.setenv("GIT_SSH_VARIANT", "simple")
    return hub


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:grigoryvp/skills.git",
        "ssh://git@github.com/grigoryvp/skills",
        # Rewritten by insteadOf below.
        "gh:grigoryvp/skills.git",
    ],
)
def test_pull_own_repo(tmp_path, posts, github, url):
    src = tmp_path / "src"
    github.clone(src, url)
    git(src, "config", "url.git@github.com:.insteadOf", "gh:")
    commit(github.upstream, "second")

    assert asyncio.run(sm.pull(src, None)) is True
    assert git(src, "rev-parse", "HEAD") == github.head()
    assert "git pull src" in logged(posts)


def test_pull_checks_url_after_insteadof(tmp_path, posts, git_env):
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "remote", "add", "origin", "https://github.com/grigoryvp/skills")
    git(tmp_path, "config", "branch.main.remote", "origin")
    git(
        tmp_path,
        "config",
        "url.https://github.com/other/.insteadOf",
        "https://github.com/grigoryvp/",
    )
    assert asyncio.run(sm.pull(tmp_path, None)) is False
    assert any(
        "https://github.com/other/skills is not on github.com/grigoryvp" in text
        for text in logged(posts)
    )


def test_pull_refuses_detached_head(tmp_path, posts, github):
    src = tmp_path / "src"
    github.clone(src)
    git(src, "checkout", "--detach")
    assert asyncio.run(sm.pull(src, None)) is False
    assert logged(posts) == ["src: detached HEAD"]


def test_pull_refuses_branch_without_upstream(tmp_path, posts, git_env):
    src = tmp_path / "src"
    src.mkdir()
    git(src, "init", "-b", "main")
    git(src, "remote", "add", "origin", "https://github.com/grigoryvp/skills")
    assert asyncio.run(sm.pull(src, None)) is False
    assert logged(posts) == ["src: main has no upstream"]


def test_pull_refuses_missing_remote(tmp_path, posts, git_env):
    src = tmp_path / "src"
    src.mkdir()
    git(src, "init", "-b", "main")
    git(src, "config", "branch.main.remote", "gone")
    assert asyncio.run(sm.pull(src, None)) is False
    [text] = logged(posts)
    assert text.startswith("src: ") and "gone" in text
    assert "not on github.com" not in text


def test_pull_only_fast_forwards(tmp_path, posts, github):
    src = tmp_path / "src"
    github.clone(src)
    (src / "local").write_text("")
    git(src, "add", ".")
    git(src, "commit", "-m", "local")
    local = git(src, "rev-parse", "HEAD")
    # Would merge without --ff-only.
    git(src, "config", "pull.rebase", "false")
    commit(github.upstream, "second")

    assert asyncio.run(sm.pull(src, None)) is False
    assert logged(posts)[-1].startswith("src: git pull failed: ")
    assert git(src, "rev-parse", "HEAD") == local


def test_pull_skips_dir_inside_repo(tmp_path, posts, git_env):
    git(tmp_path, "init", "-b", "main")
    plain = tmp_path / "plain"
    plain.mkdir()
    assert asyncio.run(sm.pull(plain, None)) is None
    assert posts == []


def foreign_repo(path: Path) -> None:
    path.mkdir(parents=True)
    git(path, "init", "-b", "main")
    git(path, "remote", "add", "origin", "https://github.com/other/x")
    git(path, "config", "branch.main.remote", "origin")


# Refused for its remote, so seen as a repo.
def test_pull_resolves_symlinked_source(tmp_path, posts, git_env):
    foreign_repo(tmp_path / "repo")
    (tmp_path / "link").symlink_to(tmp_path / "repo")
    assert asyncio.run(sm.pull(tmp_path / "link", None)) is False


def test_pull_all_continues_after_failure(home, posts, github):
    own = home / "skills" / "a-own"
    github.clone(own)
    commit(github.upstream, "second")
    foreign_repo(home / "skills" / "b-foreign")
    (home / "skills" / "c-plain").mkdir()

    assert asyncio.run(sm.pull_all(None)) == "1 pulled, not git repos: c-plain"
    assert git(own, "rev-parse", "HEAD") == github.head()
    assert (
        "b-foreign: https://github.com/other/x is not on github.com/grigoryvp"
        in logged(posts)
    )


def test_pull_all_names_non_git_sources(home, posts, git_env):
    (home / "skills" / "b").mkdir(parents=True)
    (home / "skills" / "a").mkdir()
    assert asyncio.run(sm.pull_all(None)) == "0 pulled, not git repos: a, b"


def test_pull_all_without_skills_dir(home, posts):
    assert asyncio.run(sm.pull_all(None)) == "0 pulled"


def test_git_never_prompts(tmp_path, monkeypatch, git_env):
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    git(tmp_path, "init", "-b", "main")
    alias = "alias.envp=!printenv GIT_TERMINAL_PROMPT"
    assert asyncio.run(sm.git(tmp_path, "-c", alias, "envp")) == (True, "0")
    ok, error = asyncio.run(sm.git(tmp_path, "no-such-command"))
    assert not ok and "no-such-command" in error


# Runs the RPC registered by sm.py's main() until its work is done and
# returns its task's finish.
def run_rpc(monkeypatch, posts: list[dict], name: str) -> dict:
    iterm = FakeITerm(monkeypatch)
    monkeypatch.setattr(sm, "find_cli", lambda name: None)

    async def main():
        await sm.main(None)
        await iterm.rpcs[name]()
        await until(lambda: not workflow._background)

    asyncio.run(main())
    [finish] = [p for p in posts if p["command"] == "task_finish"]
    return finish


def test_sm_sync_rpc(home, monkeypatch, posts):
    skill(home, "a-source", "review")
    result = run_rpc(monkeypatch, posts, "sm_sync")
    assert [p["title"] for p in posts if p["command"] == "task_start"] == ["sm SYNC"]
    assert (result["title"], result["ok"]) == ("sm SYNC", True)
    assert result["text"] == "1 skills, +1 -0"


def test_sm_pull_rpc_syncs_after_pull(home, monkeypatch, posts, github):
    github.clone(home / "skills" / "a-own")
    commit(github.upstream, "deploy/SKILL.md")
    result = run_rpc(monkeypatch, posts, "sm_pull")
    assert (result["title"], result["ok"]) == ("sm PULL", True)
    assert result["text"] == "1 pulled; 1 skills, +1 -0"
    assert (home / "agent" / "deploy" / "SKILL.md").is_file()
    progress = [p["text"] for p in posts if p["command"] == "task_progress"]
    assert progress == ["git pull a-own"]


def test_sm_pull_rpc_syncs_after_failure(home, monkeypatch, posts, git_env):
    foreign_repo(home / "skills" / "a-foreign")
    skill(home, "plain", "deploy")
    result = run_rpc(monkeypatch, posts, "sm_pull")
    assert (result["title"], result["ok"]) == ("sm PULL", False)
    assert "not on github.com/grigoryvp" in result["text"]
    assert (home / "agent" / "deploy").is_symlink()


def test_sm_pull_rpc_text(home, monkeypatch, posts, git_env):
    skill(home, "plain", "deploy")
    result = run_rpc(monkeypatch, posts, "sm_pull")
    assert result["ok"]
    assert result["text"] == "0 pulled, not git repos: plain; 1 skills, +1 -0"
