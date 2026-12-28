import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import gw
import pytest
import workflow
from fake_iterm import FakeITerm, until

NEW = "iterm.gw.new.~/work"
CURRENT = {"command": "retract", "id": NEW}
NO_FAILURES = {"command": "retract", "id": gw.FAILED}


def notice(notification_id: str, text: str) -> dict:
    return {"command": "notify", "id": notification_id, "source": "gw", "text": text}


NEWS = notice(NEW, "New commits in ~/work (origin/main). Run `git pull`")


def git(*args: str | Path) -> None:
    subprocess.run(["git", *map(str, args)], check=True, capture_output=True)


def commit(repo: Path) -> None:
    git("-C", repo, "commit", "--allow-empty", "-m", "x")


# As from another computer.
def push(home: Path, branch: str = "main") -> None:
    commit(home / "other")
    git("-C", home / "other", "push", "origin", f"HEAD:refs/heads/{branch}")


def watch(*paths: str) -> None:
    gw.CONFIG_PATH.write_text(json.dumps({"watch": paths}))


# Runs one poll and returns its posts. Not the loop: asyncio.run() may hang if
# its end cancels a git that is just starting (Python 3.12.13).
def poll(posts: list[dict], last_ok: dict[str, float]) -> list[dict]:
    posts.clear()
    asyncio.run(gw.poll(last_ok))
    return posts.copy()


@pytest.fixture
def config(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(workflow, "_source", "gw")
    monkeypatch.setattr(gw, "CONFIG_PATH", tmp_path / "watch.json")
    return gw.CONFIG_PATH


# ~/work is watched, ~/other pushes to the same remote.
@pytest.fixture
def home(tmp_path, config, git_env, monkeypatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    git("init", "--bare", tmp_path / "remote")
    git("clone", tmp_path / "remote", tmp_path / "other")
    push(tmp_path)
    git("clone", tmp_path / "remote", tmp_path / "work")
    watch("~/work")
    return tmp_path


def test_notifies_until_pulled(home, posts):
    work = home / "work"
    assert poll(posts, {}) == [CURRENT, NO_FAILURES]
    push(home)
    assert poll(posts, {}) == [NEWS, NO_FAILURES]
    assert not (work / ".git" / "FETCH_HEAD").exists()
    # The commit is here now, but not in HEAD.
    git("-C", work, "fetch")
    assert poll(posts, {}) == [NEWS, NO_FAILURES]
    git("-C", work, "pull", "--ff-only")
    # Neither unpushed commits nor other branches matter.
    commit(work)
    push(home, "side")
    assert poll(posts, {}) == [CURRENT, NO_FAILURES]


@pytest.mark.parametrize(
    ("repo", "args", "error"),
    [
        (
            "work",
            "remote set-url origin /gone",
            "fatal: '/gone' does not appear to be a git repository",
        ),
        ("work", "checkout --detach", "HEAD has no upstream"),
        ("work", "switch -c local", "HEAD has no upstream"),
        ("remote", "update-ref -d refs/heads/main", "no origin/main on the remote"),
    ],
)
def test_failure_is_shown_if_it_lasts(home, posts, repo, args, error):
    # Long ago, so only the success below can start the grace.
    last_ok = {"~/work": -gw.GRACE_SEC}
    push(home)
    assert poll(posts, last_ok) == [NEWS, NO_FAILURES]
    git("-C", home / repo, *args.split())
    # The news stays as it is.
    assert poll(posts, last_ok) == [NO_FAILURES]
    last_ok["~/work"] -= gw.GRACE_SEC
    assert poll(posts, last_ok) == [notice(gw.FAILED, f"Can't check ~/work: {error}")]
    # A new process gives the grace too: it may start before the network is up.
    assert poll(posts, {}) == [NO_FAILURES]


def test_missing_dir_is_skipped(home, posts):
    last_ok: dict[str, float] = {}
    watch("~/missing", "~/work")
    assert poll(posts, last_ok) == [CURRENT, NO_FAILURES]
    assert last_ok.keys() == {"~/work"}


def test_wrong_path_is_shown_until_removed(home, posts):
    last_ok: dict[str, float] = {}
    (home / "plain").mkdir()
    watch("~/plain", "~/work")
    # A wrong entry doesn't stop the others.
    [work, failed] = poll(posts, last_ok)
    assert work == CURRENT
    assert failed["id"] == gw.FAILED
    assert failed["text"].startswith("Can't check ~/plain: fatal: not a git repo")
    watch("~/work")
    # It may have news from before it was moved.
    removed = {"command": "retract", "id": "iterm.gw.new.~/plain"}
    assert poll(posts, last_ok) == [removed, CURRENT, NO_FAILURES]


def test_deleted_repo_news_is_retracted(home, posts):
    last_ok: dict[str, float] = {}
    push(home)
    assert poll(posts, last_ok) == [NEWS, NO_FAILURES]
    shutil.rmtree(home / "work")
    assert poll(posts, last_ok) == [CURRENT, NO_FAILURES]


@pytest.mark.parametrize(
    ("text", "interval", "command"),
    [
        ('{"watch": []}', 60, "retract"),
        ('{"interval_sec": 300, "watch": []}', 300, "retract"),
        ('{"interval_sec": 0, "watch": []}', 1, "retract"),
        # A string in asyncio.sleep() would end the loop.
        ('{"interval_sec": "300", "watch": []}', 60, "notify"),
        ("{", 60, "notify"),
    ],
)
def test_interval(config, posts, text, interval, command):
    config.write_text(text)
    assert asyncio.run(gw.poll({})) == interval
    assert [(p["command"], p["id"]) for p in posts] == [(command, gw.FAILED)]


# Without repos, see poll().
def test_loop_goes_on_after_a_broken_config(config, posts, monkeypatch):
    FakeITerm(monkeypatch)
    config.write_text('{"interval_sec": 1}')

    async def scenario():
        # Must return, or gw.py would outlive iTerm.
        await gw.main(None)
        await until(lambda: posts)
        watch()
        await until(lambda: NO_FAILURES in posts)

    asyncio.run(scenario())
    assert posts[0] == notice(gw.FAILED, "Can't check watch.json: KeyError('watch')")


def test_committed_config():
    committed = json.loads(gw.CONFIG_PATH.read_text())
    assert committed.keys() == {"interval_sec", "watch"}
    assert committed["interval_sec"] >= 1
    assert all(path.startswith("~/") for path in committed["watch"])
