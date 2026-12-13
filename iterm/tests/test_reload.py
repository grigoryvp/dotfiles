import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import reload
from fake_iterm import FakeITerm, until


def write(path: Path, text: str, mtime: float) -> Path:
    path.write_text(text)
    os.utime(path, (mtime, mtime))
    return path


def test_local_imports(tmp_path):
    path = write(
        tmp_path / "a.py",
        "import os\nimport workflow\nfrom split import x\nfrom . import y\n",
        0,
    )
    assert reload.local_imports(path, {"a", "workflow", "split", "y"}) == {
        "workflow",
        "split",
    }


def test_code_mtimes_follow_imports(tmp_path):
    a = write(tmp_path / "a.py", "import b\n", 100)
    b = write(tmp_path / "b.py", "import c\n", 200)
    c = write(tmp_path / "c.py", "", 300)
    d = write(tmp_path / "d.py", "", 50)
    mtimes, imported = reload.code_mtimes([a, b, c, d])
    assert mtimes == {"a.py": 300, "b.py": 300, "c.py": 300, "d.py": 50}
    assert imported == {"b.py", "c.py"}


def test_parse_start_times():
    autolaunch = Path("/x/AutoLaunch")
    output = (
        "Sat Dec 12 13:29:13 2026     /bin/bash /wrapper.sh /py /x/AutoLaunch/gm.py\n"
        "Sat Dec 12 13:29:14 2026     /py /x/AutoLaunch/gm.py\n"
        "Sun Dec  6 09:01:02 2026     /py /other/gm.py\n"
        "Sun Dec 13 10:00:00 2026     /py /x/AutoLaunch/sm.py\n"
    )
    starts = reload.parse_start_times(output, autolaunch)

    def epoch(text: str) -> float:
        return time.mktime(time.strptime(text, "%a %b %d %H:%M:%S %Y"))

    # The wrapper shell starts first.
    assert starts == {
        "gm.py": epoch("Sat Dec 12 13:29:13 2026"),
        "sm.py": epoch("Sun Dec 13 10:00:00 2026"),
    }


def test_parse_start_times_with_spaces():
    autolaunch = Path("/u/Library/Application Support/iTerm2/Scripts/AutoLaunch")
    output = (
        f"Sat Dec 12 13:29:13 2026  /bin/bash /w.sh /py {autolaunch}/gm.py\n"
        f"Sat Dec 12 13:29:13 2026  /py {autolaunch}/full/full.py\n"
        f"Sat Dec 12 13:29:13 2026  /py {autolaunch}X/sm.py\n"
        f"Sat Dec 12 13:29:13 2026  less {autolaunch}/notes.txt\n"
    )
    assert list(reload.parse_start_times(output, autolaunch)) == ["gm.py"]


def test_is_stale():
    mtimes = {"run.py": 100, "module.py": 100, "once.py": 100, "new.py": 100}
    imported = {"module.py"}
    started = {"run.py": 50}
    ran = {"once.py": 100}

    def stale(name: str, running: bool) -> bool:
        return reload.is_stale(name, running, mtimes, imported, started, ran)

    assert stale("run.py", True)
    assert not reload.is_stale("run.py", True, mtimes, imported, {"run.py": 100}, ran)
    assert not stale("module.py", False)
    assert not stale("once.py", False)
    # Added after reload.py started.
    assert stale("new.py", False)


def test_code_mtimes_survive_import_cycles(tmp_path):
    a = write(tmp_path / "a.py", "import b\n", 300)
    # A cycle that a.py only leads to.
    b = write(tmp_path / "b.py", "import c\n", 100)
    c = write(tmp_path / "c.py", "import b\n", 200)
    assert reload.code_mtimes([a, b, c]) == (
        {"a.py": 300, "b.py": 200, "c.py": 200},
        {"b.py", "c.py"},
    )


def test_code_mtimes_of_unparsable_script(tmp_path):
    a = write(tmp_path / "a.py", "import b\ndef (", 100)
    b = write(tmp_path / "b.py", "", 300)
    assert reload.code_mtimes([a, b]) == ({"a.py": 100, "b.py": 300}, set())


def test_code_mtimes_see_nested_imports(tmp_path):
    a = write(tmp_path / "a.py", "def f():\n    import c\n", 100)
    c = write(tmp_path / "c.py", "", 300)
    assert reload.code_mtimes([a, c])[0]["a.py"] == 300


def test_scripts_skip_hidden(tmp_path, monkeypatch):
    for name in ("b.py", "a.py", ".tmp.py", "notes.txt"):
        (tmp_path / name).write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.py").write_text("")
    monkeypatch.setattr(reload, "AUTOLAUNCH", tmp_path)
    assert reload.scripts() == [tmp_path / "a.py", tmp_path / "b.py"]


# The real `ps`, in a locale whose dates the C-locale parser can't read.
def test_start_times_find_running_script(tmp_path, monkeypatch):
    autolaunch = tmp_path
    # ps doesn't truncate long args without a tty.
    for _ in range(5):
        autolaunch /= "x" * 50
    autolaunch /= "AutoLaunch"
    autolaunch.mkdir(parents=True)
    script = autolaunch / "x.py"
    script.write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setattr(reload, "AUTOLAUNCH", autolaunch)
    monkeypatch.setenv("LC_ALL", "ru_RU.UTF-8")
    started = time.time()
    proc = subprocess.Popen([sys.executable, str(script)])
    try:
        starts = asyncio.run(reload.start_times())
    finally:
        proc.kill()
        proc.wait()
    assert starts is not None
    assert started - 2 <= starts["x.py"] <= started + 2


# Code written long ago, scripts started after it, edits after the starts.
NOW = int(time.time())
WRITTEN = NOW - 3000
STARTED = NOW - 2000
EDITED = NOW - 1000


def edit(path: Path, mtime: float = EDITED) -> None:
    os.utime(path, (mtime, mtime))


# AutoLaunch with reload.py, gm.py and sm.py running, workflow.py imported by
# them and the one-shot settings.py; nothing changed.
@pytest.fixture
def iterm(tmp_path, monkeypatch, posts) -> FakeITerm:
    autolaunch = tmp_path / "AutoLaunch"
    autolaunch.mkdir()
    watched = tmp_path / "Scripts"
    watched.mkdir()
    fake = FakeITerm(monkeypatch, autolaunch)
    fake.watch(watched)
    for name, text, running in [
        ("reload.py", "import workflow\n", True),
        ("gm.py", "import workflow\n", True),
        ("sm.py", "from workflow import log\n", True),
        ("workflow.py", "", False),
        ("settings.py", "", False),
    ]:
        write(autolaunch / name, text, WRITTEN)
        fake.add(name, STARTED if running else None)
    fake.one_shot.add("settings.py")

    async def run_cli(*args: str, env: dict[str, str] | None = None) -> str:
        assert args[0] == "ps"
        return fake.ps_output()

    monkeypatch.setattr(reload, "run_cli", run_cli)
    monkeypatch.setattr(reload, "AUTOLAUNCH", autolaunch)
    monkeypatch.setattr(reload, "SELF", autolaunch / "reload.py")
    monkeypatch.setattr(reload, "WATCHED_DIR", watched)
    monkeypatch.setattr(reload, "POLL_SEC", 0.01)
    monkeypatch.setattr(reload, "CHECK_INTERVAL_SEC", 3600)
    monkeypatch.setattr(reload, "STOP_TIMEOUT_SEC", 1)
    monkeypatch.setattr(reload, "MENU_TIMEOUT_SEC", 1)
    return fake


def checks(posts: list[dict]) -> list[dict]:
    return [p for p in posts if p.get("id") == reload.NOTIFICATION]


def notified(posts: list[dict]) -> list[str]:
    return [p["text"] for p in checks(posts) if p["command"] == "notify"]


RETRACT = {"command": "retract", "id": reload.NOTIFICATION}


# Runs reload.py's main(), then the scenario, after the first check.
def run(posts: list[dict], scenario=None) -> None:
    async def main():
        await reload.main(None)
        await until(lambda: checks(posts))
        if scenario is not None:
            await scenario()

    asyncio.run(main())


# Runs `iterm reload` and returns its finish post and the check right after.
async def reload_now(iterm: FakeITerm, posts: list[dict]) -> tuple[dict, dict]:
    start = len(posts)
    await iterm.rpcs["iterm_reload"]()

    def after_finish() -> tuple[dict, dict] | None:
        new = posts[start:]
        finish = [i for i, p in enumerate(new) if p["command"] == "task_finish"]
        if not finish:
            return None
        rest = checks(new[finish[0] + 1 :])
        return (new[finish[0]], rest[0]) if rest else None

    await until(after_finish)
    result = after_finish()
    assert result is not None
    return result


def test_reload_restarts_running_and_launches_stopped(iterm, posts):
    autolaunch = iterm.autolaunch
    edit(autolaunch / "gm.py")
    edit(autolaunch / "reload.py")
    write(autolaunch / "idle.py", "", WRITTEN)
    iterm.add("idle.py")
    outcome = {}

    async def scenario():
        # Changed after reload.py started, so not what ran with it.
        edit(autolaunch / "settings.py", NOW)
        outcome["finish"], outcome["check"] = await reload_now(iterm, posts)

    run(posts, scenario)
    assert iterm.stopped == ["gm.py"]
    assert iterm.launched == ["gm.py", "settings.py"]
    assert iterm.checked["gm.py"]
    assert outcome["finish"]["title"] == "iterm RELOAD"
    assert outcome["finish"]["ok"]
    assert outcome["finish"]["text"] == "gm.py, settings.py; restart by hand: reload.py"
    assert outcome["check"]["text"] == (
        "iTerm scripts changed: reload.py. Run `iterm reload`, "
        "then restart reload.py by hand"
    )


def test_reload_without_changes(iterm, posts):
    outcome = {}

    async def scenario():
        outcome["finish"], outcome["check"] = await reload_now(iterm, posts)

    run(posts, scenario)
    assert iterm.launched == [] and iterm.stopped == []
    assert outcome["finish"]["text"] == "nothing changed"
    assert outcome["check"] == RETRACT


def test_reload_restarts_importers_of_changed_module(iterm, posts):
    outcome = {}

    async def scenario():
        edit(iterm.autolaunch / "workflow.py", NOW)
        outcome["finish"], _ = await reload_now(iterm, posts)

    run(posts, scenario)
    # reload.py imports it too.
    assert outcome["finish"]["text"] == "gm.py, sm.py; restart by hand: reload.py"
    assert iterm.launched == ["gm.py", "sm.py"]


# The new processes aren't in `ps` yet, but run the code they were started
# with.
@pytest.mark.parametrize("running", [True, False])
def test_no_stale_right_after_reload(iterm, posts, monkeypatch, running):
    name = "gm.py" if running else "watcher.py"
    path = iterm.autolaunch / name
    if not running:
        write(path, "", WRITTEN)
        iterm.add(name)
    iterm.ps_lag.add(name)
    monkeypatch.setattr(reload, "CHECK_INTERVAL_SEC", 0.01)
    changed = f"iTerm scripts changed: {name}. Run `iterm reload`"
    outcome = {}

    async def scenario():
        edit(path, NOW - 100)
        outcome["finish"], outcome["check"] = await reload_now(iterm, posts)
        done = len(checks(posts))
        await until(lambda: len(checks(posts)) > done + 2)
        outcome["later"] = checks(posts)[done:]
        # Stale again once the code changes after the reload.
        edit(path, NOW)
        await until(lambda: notified(posts)[-1:] == [changed])

    run(posts, scenario)
    assert outcome["finish"]["text"] == name
    assert iterm.checked[name]
    assert outcome["check"] == RETRACT
    assert all(check == RETRACT for check in outcome["later"])


ALL_STALE = (
    "iTerm scripts changed: gm.py, reload.py, sm.py. Run `iterm reload`, "
    "then restart reload.py by hand"
)


@pytest.mark.parametrize(
    ("changed", "text"),
    [
        (["gm.py", "sm.py"], "iTerm scripts changed: gm.py, sm.py. Run `iterm reload`"),
        (["gm.py", "reload.py", "sm.py"], ALL_STALE),
        # Not running itself, but imported by all of them.
        (["workflow.py"], ALL_STALE),
    ],
)
def test_stale_notification(iterm, posts, changed, text):
    for name in changed:
        edit(iterm.autolaunch / name)
    run(posts)
    assert checks(posts)[0] == {
        "command": "notify",
        "id": reload.NOTIFICATION,
        "source": "reload",
        "text": text,
    }


def test_no_stale_retracts(iterm, posts):
    run(posts)
    assert checks(posts)[0] == RETRACT
    # All scripts have menu items, so no rebuild.
    assert reload.WATCHED_DIR.stat().st_mtime_ns == 0


def test_new_script_waits_for_menu_rebuild(iterm, posts):
    outcome = {}

    async def scenario():
        write(iterm.autolaunch / "new.py", "", NOW)
        iterm.pending.add("new.py")
        outcome["finish"], _ = await reload_now(iterm, posts)

    run(posts, scenario)
    assert outcome["finish"]["ok"]
    assert outcome["finish"]["text"] == "new.py"
    assert iterm.launched == ["new.py"]
    assert reload.WATCHED_DIR.stat().st_mtime_ns != 0
    assert list(reload.WATCHED_DIR.iterdir()) == []


def test_script_without_menu_item_doesnt_stop_check(iterm, posts, monkeypatch):
    monkeypatch.setattr(reload, "MENU_TIMEOUT_SEC", 0.1)
    write(iterm.autolaunch / "new.py", "", WRITTEN)
    edit(iterm.autolaunch / "gm.py")
    run(posts)
    assert any(p["text"].startswith("new.py: ") for p in posts if p["command"] == "log")
    assert notified(posts) == ["iTerm scripts changed: gm.py. Run `iterm reload`"]


def test_reload_fails_when_script_doesnt_stop(iterm, posts, monkeypatch):
    monkeypatch.setattr(reload, "STOP_TIMEOUT_SEC", 0.1)
    iterm.stuck.add("gm.py")
    edit(iterm.autolaunch / "gm.py")
    outcome = {}

    async def scenario():
        outcome["finish"], _ = await reload_now(iterm, posts)

    run(posts, scenario)
    assert not outcome["finish"]["ok"]
    assert outcome["finish"]["text"] == "gm.py didn't stop"
    assert iterm.stopped == ["gm.py"]
    assert iterm.launched == []


def test_check_loop_survives_failed_check(iterm, posts, monkeypatch):
    monkeypatch.setattr(reload, "CHECK_INTERVAL_SEC", 0.01)

    def failures() -> list[dict]:
        return [
            p
            for p in posts
            if p["command"] == "log"
            and p["text"].startswith("stale check failed: RuntimeError")
        ]

    async def scenario():
        real = reload.start_times
        calls = 0

        async def flaky() -> dict[str, float] | None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("boom")
            return await real()

        monkeypatch.setattr(reload, "start_times", flaky)
        await until(failures)
        failed = posts.index(failures()[-1])
        await until(lambda: checks(posts[failed:]))

    run(posts, scenario)


# Half-written, when reload.py starts and while it runs.
def test_unparsable_script_is_checked_by_its_mtime(iterm, posts):
    gm = iterm.autolaunch / "gm.py"
    write(gm, "def (", EDITED)
    outcome = {}

    async def scenario():
        write(gm, "import (", NOW)
        outcome["finish"], _ = await reload_now(iterm, posts)

    run(posts, scenario)
    assert notified(posts)[0].startswith("iTerm scripts changed: gm.py.")
    assert outcome["finish"]["text"] == "gm.py"
