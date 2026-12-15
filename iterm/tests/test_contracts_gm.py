# Contracts between the GM parts: the iTerm script, hammerspoon/gm.lua with
# hammerspoon/main.lua, and the Wox plugin.
import ast
import asyncio
import json
import re
import subprocess
from pathlib import Path

import gm

ROOT = Path(__file__).parents[2]
GM_PY = ROOT / "iterm" / "Scripts" / "AutoLaunch" / "gm.py"
GM_LUA = (ROOT / "hammerspoon" / "gm.lua").read_text()
MAIN_LUA = (ROOT / "hammerspoon" / "main.lua").read_text()
WOX_GM = ROOT / "wox" / "plugins" / "single-file" / "gm.py"


def rpc_params() -> dict[str, set[str]]:
    rpcs = {}
    for node in ast.walk(ast.parse(GM_PY.read_text())):
        if isinstance(node, ast.AsyncFunctionDef) and any(
            ast.unparse(d) == "iterm2.RPC" for d in node.decorator_list
        ):
            rpcs[node.name] = {arg.arg for arg in node.args.args}
    return rpcs


# Expressions gm.lua builds: name(key: <string>, ...), up to the closing ")".
def lua_calls() -> list[tuple[str, set[str]]]:
    calls = []
    for block in re.findall(r'self:_invokeIterm\((.*?)"\)"\s*\)', GM_LUA, re.DOTALL):
        name = re.search(r'"(gm_\w+)\(', block)[1]
        calls.append((name, set(re.findall(r'(\w+): "', block))))
    return calls


def test_lua_calls_registered_rpcs():
    calls = lua_calls()
    rpcs = rpc_params()
    # Guards the parsing itself.
    assert ("gm_new_done", {"project", "branch"}) in calls
    assert len({name for name, _ in calls}) == 7
    for name, params in calls:
        assert rpcs.get(name) == params, name


# Fields of each gm_* command as gm.py sends it; show_worktrees() adds the
# worktrees, and ** keywords are optional fields.
def sent_fields() -> dict[str, set[str]]:
    sent: dict[str, set[str]] = {}
    for node in ast.walk(ast.parse(GM_PY.read_text())):
        if not isinstance(node, ast.Call):
            continue
        func, args = ast.unparse(node.func), node.args
        if func == "asyncio.to_thread" and args:
            func, args = ast.unparse(args[0]), args[1:]
        if func not in ("call_hammerspoon", "show_worktrees") or not args:
            continue
        command = args[0]
        if not (isinstance(command, ast.Constant) and isinstance(command.value, str)):
            continue
        fields = {k.arg for k in node.keywords if k.arg is not None}
        if func == "show_worktrees":
            fields.add("worktrees")
        sent.setdefault(command.value, set()).update(fields)
    return sent


# Fields main.lua type-checks in each gm_* branch of its dispatch.
def required_fields() -> dict[str, set[str]]:
    branches = re.split(r"\n    (?=elseif|else\n)", MAIN_LUA)
    required = {}
    for branch in branches:
        if match := re.match(r'elseif json\.command == "(gm_\w+)"', branch):
            required[match[1]] = set(re.findall(r"type\(json\.(\w+)\)", branch))
    return required


def test_hammerspoon_gets_required_fields():
    sent = sent_fields()
    required = required_fields()
    assert required["gm_rm_confirm"] == {"worktree", "reasons"}
    assert sent["gm_merge_failed"] == {"worktree", "reason"}
    assert set(required) == set(sent)
    for command, fields in required.items():
        assert fields <= sent[command], command


def git(*args: str | Path) -> None:
    subprocess.run(["git", *map(str, args)], check=True, capture_output=True)


# Keys gm.lua reads from a worktree are ones collect_worktrees() writes.
def test_worktree_fields(tmp_path, git_env, monkeypatch):
    clones = tmp_path.resolve() / "git"
    clone = clones / "h.org" / "o" / "r"
    git("init", "-q", clone)
    git("-C", clone, "commit", "-q", "--allow-empty", "-m", "init")
    git("-C", clone, "worktree", "add", "-q", "-b", "b", tmp_path / "wt")
    monkeypatch.setattr(gm, "CLONES_DIR", clones)
    [worktree] = asyncio.run(gm.collect_worktrees())
    read = set(re.findall(r"\bworktree\.(\w+)", GM_LUA))
    assert {"path", "project", "branch"} <= read <= set(worktree)


def wox_assignment(name: str) -> ast.expr:
    for node in ast.parse(WOX_GM.read_text()).body:
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name:
            return node.value
    raise AssertionError(f"no {name} in {WOX_GM}")


def test_cache_path():
    relative = gm.CACHE_PATH.relative_to(Path.home())
    assert relative == Path(".cache/grigoryvp-gm/projects.json")
    lua = re.search(r'gm\.CACHE_PATH = os\.getenv\("HOME"\) \.\. "(/[^"]+)"', GM_LUA)
    assert lua is not None and lua[1] == f"/{relative}"
    wox = ast.unparse(wox_assignment("CACHE_PATH"))
    parts = " / ".join(f"'{part}'" for part in relative.parts)
    assert wox == f"Path.home() / {parts}"


def test_repo_name():
    wox = wox_assignment("REPO_NAME")
    assert isinstance(wox, ast.Call) and ast.unparse(wox.func) == "re.compile"
    assert ast.literal_eval(wox.args[0]) == gm.REPO_NAME.pattern


def test_lua_default_branch():
    lua = re.search(r'gm\.DEFAULT_BRANCH = "(\w+)"', GM_LUA)
    assert lua is not None and lua[1] == gm.CREATE_BRANCH


# Keys gm.lua reads from a cached project are ones a fetch writes.
def test_project_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(gm, "CACHE_PATH", tmp_path / "projects.json")

    async def run_cli(*args: str, env=None) -> str:
        if args[4] == "user":
            return "me\n"
        return '{"path": "me/a", "private": true, "owner": "me"}\n'

    monkeypatch.setattr(gm, "run_cli", run_cli)
    asyncio.run(gm.fetch_github("gh", "github.com"))
    [project] = json.loads(gm.CACHE_PATH.read_text())["projects"]
    read = set(re.findall(r"\bproject\.(\w+)", GM_LUA))
    assert {"host", "path", "private"} <= read <= set(project)
