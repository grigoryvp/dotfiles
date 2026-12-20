import ast
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
AUTOLAUNCH = ROOT / "iterm" / "Scripts" / "AutoLaunch"


def literal(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def name_of(node: ast.expr) -> str | None:
    return node.id if isinstance(node, ast.Name) else None


# Commands the scripts send to Hammerspoon: the first argument of these
# functions, also when passed through asyncio.to_thread().
SENDERS = {"post": 0, "_post_task": 1, "call_hammerspoon": 0, "show_worktrees": 0}


def sent_commands() -> set[str]:
    commands = set()
    for script in AUTOLAUNCH.glob("*.py"):
        for node in ast.walk(ast.parse(script.read_text())):
            if not isinstance(node, ast.Call):
                continue
            args = node.args
            sender = name_of(node.func)
            if sender == "to_thread" or (
                isinstance(node.func, ast.Attribute) and node.func.attr == "to_thread"
            ):
                sender, args = name_of(args[0]) if args else None, args[1:]
            index = SENDERS.get(sender or "")
            arg = args[index] if index is not None and len(args) > index else None
            if arg is not None and (command := literal(arg)):
                commands.add(command)
    return commands


def served_commands() -> set[str]:
    main = (ROOT / "hammerspoon" / "main.lua").read_text()
    served = set(re.findall(r'json\.command == "(\w+)"', main))
    block = main.split("observabilityCommands = {", 1)[1].split("\n}", 1)[0]
    served.update(re.findall(r"^  (\w+) = function", block, re.MULTILINE))
    return served


def test_hammerspoon_serves_sent_commands():
    sent = sent_commands()
    # Guards the parsing itself.
    guard = {"log", "task_start", "task_finish", "notify", "alert", "gm_rm_confirm"}
    assert guard <= sent
    assert sent <= served_commands()
