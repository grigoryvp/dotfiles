import asyncio
import re
import subprocess
from pathlib import Path

import workflow

ROOT = Path(__file__).parents[2]
HAMMERSPOON = ROOT / "hammerspoon"

# Enough of hs for main.lua to load and observability.lua to run; test.lua
# isn't reused, since it runs all the Hammerspoon tests.
LUA_PRELUDE = """
hs = {timer = {secondsSinceEpoch = function() return 1000 end}}
package.path = "./?.lua;" .. package.path
require "observability"
require "main"
"""


def lua_value(value: str | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    # Decimal escapes keep any text intact in a Lua string.
    return '"' + "".join(f"\\{b}" for b in value.encode()) + '"'


def lua_table(body: dict) -> str:
    fields = (f"[{lua_value(k)}] = {lua_value(v)}" for k, v in body.items())
    return "{" + ", ".join(fields) + "}"


# The HTTP status of each body by Hammerspoon's observability commands.
def served_codes(bodies: list[dict]) -> list[int]:
    calls = "\n".join(
        f"local b = {lua_table(b)}\n"
        'print("code", select(2, observabilityCommands[b.command](b)))'
        for b in bodies
    )
    result = subprocess.run(
        ["lua", "-"],
        input=LUA_PRELUDE + calls,
        capture_output=True,
        text=True,
        cwd=HAMMERSPOON,
        check=True,
    )
    return [int(line.split()[1]) for line in result.stdout.splitlines()]


def run_command(coro_fn) -> None:
    async def main():
        workflow.run_command("cmd X", coro_fn())
        while workflow._background:
            await asyncio.sleep(0)

    asyncio.run(main())


def test_hammerspoon_accepts_bodies(posts):
    async def succeeding():
        workflow.progress("step")
        await workflow.finish_command("details")

    async def failing():
        workflow.fail_command("a\nb")

    run_command(succeeding)
    run_command(failing)
    workflow.notify("test.id", "text")
    workflow.retract("test.id")
    commands = {p["command"] for p in posts}
    assert {"task_start", "task_progress", "task_finish", "log"} <= commands
    assert {"notify", "retract"} <= commands
    assert any(p.get("ok") is False for p in posts)
    # Guards the check itself: Hammerspoon rejects a finish without "ok".
    broken = {"command": "task_finish", "id": "x", "source": "test"}
    assert served_codes([*posts, broken]) == [200] * len(posts) + [400]


def test_observability_commands_are_routed():
    main = (HAMMERSPOON / "main.lua").read_text()
    block = main.split("observabilityCommands = {", 1)[1].split("\n}", 1)[0]
    observability = set(re.findall(r"^  (\w+) = function", block, re.MULTILINE))
    # Another branch of the router would take a command of the same name.
    others = set(re.findall(r'json\.command == "(\w+)"', main))
    assert len(observability) >= 7 and len(others) >= 2
    assert not observability & others
