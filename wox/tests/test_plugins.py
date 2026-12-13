import re
from pathlib import Path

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


def test_metadata_lists_commands():
    for module in (gm, iterm, sm):
        header = Path(module.__file__).read_text()
        listed = re.findall(r'"Command": "(\w+)"', header)
        assert listed == list(module.COMMANDS), module.__name__


ITERM_SCRIPTS = Path(__file__).parents[2] / "iterm" / "Scripts" / "AutoLaunch"


# The Wox plugins call RPCs that the iTerm scripts register by name.
def test_rpcs_exist(run_query):
    registered = set()
    for script in ITERM_SCRIPTS.glob("*.py"):
        registered.update(
            re.findall(r"@iterm2\.RPC\n\s+async def (\w+)\(", script.read_text())
        )
    # "status" reads the live observability and calls no RPC.
    gm_commands = [c for c in gm.COMMANDS if c not in ("status", "create", "fetch")]
    invoked = []
    for module, keyword, commands in [
        (gm, "gm", [*gm_commands, "create my-repo", "fetch github.com/a/b"]),
        (sm, "sm", sm.COMMANDS),
        (iterm, "iterm", iterm.COMMANDS),
    ]:
        for command in commands:
            name, _, search = command.partition(" ")
            invoked += run_query(module, keyword, name, search)[1]
    assert invoked
    for expression in invoked:
        assert expression.partition("(")[0] in registered, expression
