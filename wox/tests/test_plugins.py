import ast
import re
from pathlib import Path

import bookmarks
import gm
import sm

import iterm


def test_iterm_reload(run_query):
    _, invoked = run_query(iterm, "iterm", "reload")
    assert invoked == ["iterm_reload()"]


def test_sm_commands(run_query):
    for name in sm.COMMANDS:
        _, invoked = run_query(sm, "sm", name)
        assert invoked == [f"sm_{name}()"], name


def test_no_command_lists_commands(run_query):
    for module, keyword in [(sm, "sm"), (iterm, "iterm")]:
        results, invoked = run_query(module, keyword)
        titles = [r.title for r in results]
        assert titles == [f"{keyword} {name}" for name in module.COMMANDS]
        assert invoked == [f"{keyword}_{name}()" for name in module.COMMANDS]


def test_typed_name_filters_commands(run_query):
    for module, keyword, search, name in [
        (sm, "sm", "pu", "pull"),
        (sm, "sm", "SYNC", "sync"),
        (iterm, "iterm", "rel", "reload"),
    ]:
        results, invoked = run_query(module, keyword, search=search)
        assert [r.title for r in results] == [f"{keyword} {name}"]
        assert invoked == [f"{keyword}_{name}()"]
        assert run_query(module, keyword, search="nope") == ([], [])


def test_metadata_lists_commands():
    for module in (gm, iterm, sm):
        header = Path(module.__file__).read_text()
        listed = re.findall(r'"Command": "(\w+)"', header)
        assert listed == list(module.COMMANDS), module.__name__


ITERM_SCRIPTS = Path(__file__).parents[2] / "iterm" / "Scripts" / "AutoLaunch"


# Parameter names of the RPCs that the iTerm scripts register, by name.
def registered_rpcs() -> dict[str, list[str]]:
    rpcs = {}
    for script in ITERM_SCRIPTS.glob("*.py"):
        for node in ast.walk(ast.parse(script.read_text())):
            if isinstance(node, ast.AsyncFunctionDef) and any(
                ast.unparse(d) == "iterm2.RPC" for d in node.decorator_list
            ):
                rpcs[node.name] = [a.arg for a in node.args.args]
    return rpcs


# The Wox plugins call RPCs that the iTerm scripts register by name, with
# their parameters as the named arguments.
def test_rpcs_exist(run_query):
    registered = registered_rpcs()
    # "status" reads the live observability and calls no RPC.
    gm_commands = [c for c in gm.COMMANDS if c not in ("status", "create", "fetch")]
    invoked = []
    for module, keyword, commands in [
        (bookmarks, "cdc", [""]),
        (gm, "gm", [*gm_commands, "create my-repo", "fetch github.com/a/b"]),
        (sm, "sm", sm.COMMANDS),
        (iterm, "iterm", iterm.COMMANDS),
    ]:
        for command in commands:
            name, _, search = command.partition(" ")
            invoked += run_query(module, keyword, name, search)[1]
    assert invoked
    for expression in invoked:
        name, _, args = expression.partition("(")
        assert registered.get(name) == re.findall(r"(?:^|, )(\w+):", args), expression
