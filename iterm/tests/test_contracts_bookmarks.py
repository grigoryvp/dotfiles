# bookmarks.json and the commands that shell-cfg.sh and profile.ps1 make of
# it. Only those blocks run here: the whole files need a tty, start mise etc.
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
CONFIG = ROOT / "bookmarks.json"
BOOKMARKS = json.loads(CONFIG.read_text())


def block(name: str, pattern: str) -> str:
    text = (ROOT / name).read_text()
    [found] = re.findall(pattern, text, re.MULTILINE | re.DOTALL)
    return found


ALIASES = block("shell-cfg.sh", r"^BOOKMARKS_CFG=.*?^fi$")
FUNCTIONS = block("profile.ps1", r"^\$_bookmarks = .*?^}$")
# Without the user's rc files; bash expands no aliases in scripts by default.
SHELLS = {"bash": ["--norc", "-O", "expand_aliases"], "zsh": ["-f"]}


# Commands are Wox keywords, alias names and a part of an iTerm expression,
# none of which escapes them.
def test_config():
    for command, bookmark in BOOKMARKS.items():
        assert re.fullmatch(r"[a-z0-9]+", command)
        assert bookmark.keys() == {"tab", "path"}
        assert bookmark["tab"]
        assert bookmark["path"].startswith("~/")


# User names on Windows, the host home on WSL, may have spaces.
@pytest.fixture
def home(tmp_path) -> Path:
    path = tmp_path / "my home"
    (path / "dotfiles").mkdir(parents=True)
    shutil.copy(CONFIG, path / "dotfiles")
    return path


def make_dirs(home: Path) -> list[str]:
    dirs = [home / b["path"].removeprefix("~/") for b in BOOKMARKS.values()]
    for path in dirs:
        path.mkdir(parents=True, exist_ok=True)
    return [str(path) for path in dirs]


def run(args: list[str], env: dict[str, str]) -> str:
    result = subprocess.run(args, env=env, check=False, capture_output=True, text=True)
    return result.stdout + result.stderr


def run_aliases(shell: str, home: Path, path: str, script: str = "") -> str:
    binary = shutil.which(shell)
    assert binary, shell
    args = [binary, *SHELLS[shell], "-c", f"{ALIASES}\n{script}"]
    return run(args, {"HHOME": str(home), "PATH": path})


@pytest.mark.parametrize("shell", SHELLS)
def test_shell_aliases(shell, home):
    dirs = make_dirs(home)
    # The script is parsed before the aliases exist, hence eval.
    script = "\n".join(f"eval {command} && pwd" for command in BOOKMARKS)
    output = run_aliases(shell, home, os.environ["PATH"], script)
    assert output.splitlines() == dirs


@pytest.mark.parametrize("shell", SHELLS)
def test_shell_starts_without_yq_or_config(shell, home):
    assert run_aliases(shell, home, path="/nonexistent") == ""
    (home / "dotfiles" / CONFIG.name).unlink()
    assert run_aliases(shell, home, os.environ["PATH"]) == ""


@pytest.mark.skipif(not shutil.which("pwsh"), reason="no pwsh")
def test_powershell_functions(home):
    dirs = make_dirs(home)
    script = "\n".join(f'{command}; "$PWD"' for command in BOOKMARKS)
    args = ["pwsh", "-NoProfile", "-NonInteractive", "-Command"]
    env = {**os.environ, "HOME": str(home)}
    assert run([*args, f"{FUNCTIONS}\n{script}"], env).splitlines() == dirs
