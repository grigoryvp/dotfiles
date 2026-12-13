#!/usr/bin/env -S uv run --script --no-config
# /// script
# dependencies = ["tree-sitter", "tree-sitter-bash"]
# ///
#
# Debug via:
# jq -n --arg cmd "$(pbpaste)" \
#   '{"hook_event_name":"debug","tool_input":{"command":$cmd}}' \
# | uv run ~/dotfiles/.claude/hooks/bash.py

import os
import sys
import json
import builtins
import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent

import tree_sitter_bash as tsbash
from tree_sitter import Language, Parser


class NotAllowed:

    def __init__(self, reason):
        self._reason = reason

    def __str__(self):
        return f"Not allowed: {self._reason}"

    def __bool__(self):
        return False

    @staticmethod
    def find(decisions):
        return next(iter(
            [v for v in decisions if isinstance(v, NotAllowed)]), None)


class AskPermission:

    def __init__(self, reason, state):
        self._reason = reason
        self._state = state

    def __str__(self):
        return dedent(f"""
          Ask permission:
            cmd: {self._reason}
            cwd: {self._state.cwd}
        """.strip("\n"))

    def __bool__(self):
        return False

    @staticmethod
    def find(decisions):
        return next(iter(
            [v for v in decisions if isinstance(v, AskPermission)]), None)


class AskAlways(AskPermission):
    """AskPermission leaves the call to the permission rules, which allow
    e.g. any "Bash(sed:*)"; this one asks regardless."""

    @staticmethod
    def find(decisions):
        return next(iter(
            [v for v in decisions if isinstance(v, AskAlways)]), None)


SENSITIVE_DIRS = [".ssh"]


WORD_SEPARATORS = re.compile(r"[\s/'\"=:;|&()<>`]+")
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")


def mentions_sensitive_dir(source: str) -> bool:
    # The whole text is checked, so a path in a variable or a "for" list is
    # caught too
    if any(w in SENSITIVE_DIRS for w in WORD_SEPARATORS.split(source)):
        return True
    # Quoted globs, like ".*" of a grep regex, don't expand. A wildcard can't
    # match a leading dot.
    for word in WORD_SEPARATORS.split(QUOTED.sub(" ", source)):
        if (word.startswith(".") and any(c in word for c in "*?[")
                and any(fnmatch.fnmatchcase(n, word) for n in SENSITIVE_DIRS)):
            return True
    return False


INTERPRETER = re.compile(r"python[\d.]*|sh|bash|zsh|dash|node|ruby|perl|osascript")
# Options of "uv run" followed by a separate value, to find the program
UV_RUN_VALUE_OPTIONS = {
    "--with", "--with-editable", "--with-requirements", "-p", "--python",
    "--project", "--directory", "--package", "--extra", "--group",
    "--only-group", "--no-group", "--env-file", "--index", "--index-url",
    "--extra-index-url", "--default-index", "-f", "--find-links",
    "--config-file", "--cache-dir", "--from",
}
FIND_ACTIONS = {
    "-exec", "-execdir", "-ok", "-okdir", "-delete",
    "-fprint", "-fprint0", "-fprintf", "-fls",
}
# system(), pipes to and from commands, output redirection
AWK_DANGER = re.compile(
    r"\bsystem\s*\(|(?<!\|)\|(?!\|)|\bprintf?\b[^;{}]*>")
# "w file" command or s///w flag, GNU "e" command or s///e flag
SED_DANGER = re.compile(r"(?:^|[;{}\n\d$/!])[gpIiMm0-9]*\s*[wWe](?:\s|$)")


def unquote(arg: str) -> str:
    return arg.strip("'\"")


def uv_danger(args: list[str]) -> str | None:
    args = [unquote(v) for v in args]
    # "uv python ..." manages interpreters
    if args[:1] == ["python"]:
        args = args[1:]
    if any(INTERPRETER.fullmatch(Path(v).name) for v in args):
        return "uv with an interpreter"
    if "run" not in args:
        return None
    rest = args[args.index("run") + 1:]
    while rest and rest[0].startswith("-"):
        opt = rest.pop(0)
        if opt in ("-m", "--module", "-s", "--script"):
            return f"uv run {opt}"
        if opt in UV_RUN_VALUE_OPTIONS and rest:
            rest.pop(0)
    if rest and rest[0].endswith((".py", ".pyw", ".sh")):
        return f"uv run of the {rest[0]} script"
    return None


def git_subcommand_danger(sub: str, args: list[str]) -> str | None:
    args = [unquote(v) for v in args]
    if sub == "bisect" and "run" in args:
        return "git bisect run"
    # Runs the given command instead of git-upload-pack for a local remote
    if sub == "fetch" and any(v.startswith("--upload-pack") for v in args):
        return "git fetch --upload-pack"
    if sub == "grep":
        for arg in args:
            # "-O" runs its value as a pager over the matched files
            if (re.match(r"-[a-zA-Z]*O", arg)
                    or arg.startswith("--open-files-in-pager")):
                return f"git grep {arg}"
    return None


def glab_hosts() -> set[str]:
    """Hosts glab has credentials for: the keys under "hosts:" in its
    config, read without a YAML parser."""
    path = Path.home() / ".config" / "glab-cli" / "config.yml"
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return set()
    hosts = set()
    in_hosts = False
    indent = None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            in_hosts = line.rstrip() == "hosts:"
            continue
        if in_hosts:
            cur = len(line) - len(line.lstrip())
            indent = indent or cur
            if cur == indent and (m := re.fullmatch(r"\s*([\w.-]+):\s*", line)):
                hosts.add(m.group(1))
    return hosts


GLAB_API_VALUE_OPTIONS = {
    "-X", "--method", "-f", "--raw-field", "-F", "--field", "--input",
    "--hostname",
}


def glab_api_danger(args: list[str]) -> str | None:
    # glab switches from GET to POST once any field is given
    method = None
    fields = False
    args = [unquote(v) for v in args]
    while args:
        name, _, value = args.pop(0).partition("=")
        if name.startswith("-X") and name != "-X":
            name, value = "-X", name.removeprefix("-X")
        if name in GLAB_API_VALUE_OPTIONS and not value and args:
            value = args.pop(0)
        match name:
            case "-X" | "--method":
                method = value
            case "-f" | "--raw-field":
                fields = True
            case "-F" | "--field":
                # "key=@file" sends the file
                if "=@" in value:
                    return f"glab api {name} {value}"
                fields = True
            case "--input":
                return f"glab api --input {value}"
            # The URL with its query would go to an arbitrary host
            case "--hostname" if value not in glab_hosts():
                return f"glab api --hostname {value}"
    if (method or ("POST" if fields else "GET")).upper() != "GET":
        return f"glab api {method or 'POST'}"
    return None


def dangerous_args(cmd: str, args: list[str]) -> str | None:
    """Arguments that turn an allowed reader into a writer or a runner."""
    if cmd == "uv":
        return uv_danger(args)
    if cmd == "find" and (found := FIND_ACTIONS.intersection(args)):
        return f"find {" ".join(sorted(found))}"
    if cmd == "awk":
        for arg in args:
            if arg in ("-f", "--file") or AWK_DANGER.search(unquote(arg)):
                return f"awk {arg}"
    if cmd == "sed":
        for arg in args:
            if (re.match(r"-[a-zA-Z]*[iIf]", arg)
                    or arg.startswith(("--in-place", "--file"))
                    or SED_DANGER.search(unquote(arg))):
                return f"sed {arg}"
    if cmd == "sort":
        for arg in args:
            if (re.match(r"-[a-zA-Z]*o", arg)
                    or arg.startswith(("--output", "--compress-program"))):
                return f"sort {arg}"
    return None


@dataclass
class State:
    cwd: str | None = None


def json_from_stdin():
    decoder = json.JSONDecoder()
    buffer = b""
    while True:
        chunk = os.read(sys.stdin.fileno(), 1024)
        if not chunk:
            return None
        buffer += chunk
        try:
            obj, _ = decoder.raw_decode(buffer.decode("utf-8"))
            return obj
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue


def is_git_command_allowed(args: list[str], state: State):
    args = args[:]
    OPTIONS = ["-C"]
    FLAGS = ["--no-pager"]
    ALLOWED = {
        "bisect": [...],
        "diff": [...],
        "grep": [...],
        "log": [...],
        "show": [...],
        "status": [...],
        "fetch": [...],
        "ls-files": [...],
        "remove": ["-v"],
        "branch": [None, "-a", "-r", "--show-current"],
        "tag": ["-l", "--list"],
        "config": ["--get-all"],
        "rev-list": [...],
    }
    src_args = args[::]
    try:
        while args:
            arg = args.pop(0)
            if arg in FLAGS:
                continue
            if arg in OPTIONS:
                args.pop(0)
                continue
            # Config can name commands to run: core.fsmonitor, core.pager...
            if arg == "-c" or arg.startswith("--config-env"):
                return AskAlways(" ".join(["git", *src_args]), state)
            if reason := git_subcommand_danger(arg, args):
                return AskAlways(reason, state)
            remaining_args = args
            if allowed_params := ALLOWED.get(arg, None):
                for param in allowed_params:
                    match param:
                        case builtins.Ellipsis:  # any args?
                            return True  # allowed
                        case None:  # no args?
                            if len(remaining_args) == 0:
                                return True  # allowed
                        case str(param_name):
                            if param_name in remaining_args:
                                return True  # allowed
                        case _:
                            assert False, "Unexpected"
            return AskPermission(" ".join(["git", arg, *args]), state)
    except IndexError:
        return NotAllowed(f"Incorrect git args: {" ".join(src_args)}")

def is_command_allowed(sequence: list[str], state: State):
    ALLOWED = [
        "ls",
        "echo",
        "cat",
        "head",
        "tail",
        "which",
        "awk",
        "sed",
        "mktemp",
        "unzip",
        "uv",
        "poetry",
        "yarn",
        "find",
        "grep",
        "sort",
        "wc",
        "base64",
        "tr",
        "xxd",  # hex dump
        "javap",  # java disassembler
    ]
    LOCAL_ALLOWED = [
        "gradlew",  # java build tool
    ]
    NEED_ARGS = [
        "cd",
        "xargs",
        "sh",
        "npx",
        "node",
        "glab",
        "java",
    ]

    if not sequence:
        return
    cmd, *args = sequence
    if cmd in ALLOWED:
        if reason := dangerous_args(cmd, args):
            return AskAlways(reason, state)
        return True
    # Claude can run either 'gradlew' or './gradlew'
    if cmd in LOCAL_ALLOWED or cmd.lstrip("./") in LOCAL_ALLOWED:
        return True
    if cmd in NEED_ARGS and len(args) < 1:
        return NotAllowed(f"{cmd} without args")

    if cmd == "cd":
        if args[0] in ("\"$(mktemp -d)\"", "$(mktemp -d)"):
            state.cwd = "/tmp/__mktemp__"
            return True
        if (args[0].startswith("$")):
            return AskPermission(f"cd {args[0]}", state)
        # Save to validate commands like 'rm' in the future
        path = Path(args[0])
        if path.is_absolute():
            state.cwd = str(path)
        else:
            state.cwd = str(Path(state.cwd or ".") / path)
        return True
    if cmd == "timeout":
        if len(args) <= 1:
            return True
        args.pop(0)  # timeout value
        return is_command_allowed(args, state)
    if cmd == "rm":
        while len(args):
            if args[0] in ("-r", "-f", "-rf"):
                args.pop(0)
                continue
            if args[0].startswith("-"):
                return AskPermission(f"rm {args[0]}", state)
            break
        for arg in args:
            path = Path(arg)
            if not path.is_absolute():
                path = Path(state.cwd or ".") / path
            if "$" not in str(path) and "`" not in str(path):
                if path.resolve().is_relative_to(Path("/tmp").resolve()):
                    continue
            return AskPermission(f"rm {path}", state)
        return True
    if cmd == "mkdir":
        for arg in args:
            path = Path(arg)
            if not path.is_absolute():
                path = Path(state.cwd or ".") / path
            if "$" not in str(path) and "`" not in str(path):
                if path.resolve().is_relative_to(Path("/tmp").resolve()):
                    continue
            return AskPermission(f"mkdir {path}", state)
        return True
    if cmd == "xargs":
        while len(args):
            subarg = args[0]
            if subarg.startswith("-I") or subarg in ("-0", "-i"):
                args.pop(0)
            else:
                break
        return is_command_allowed(args, state)
    if cmd == "sh":
        if args.pop(0) == "-c" and len(args) == 1:
            subcmd = args[0].strip("'")
            source = subcmd.encode("utf-8")
            tree = parser.parse(source)
            state = State(cwd=state.cwd)
            decisions = []
            walk_ast(tree.root_node, source, state, decisions)
            if all(decisions):
                return True
            else:
                if (decision := NotAllowed.find(decisions)) is not None:
                    return decision
                if (decision := AskPermission.find(decisions)) is not None:
                    return decision
                assert False, "Unexpected"
    if cmd == "npx":
        subcmd = args.pop(0)
        if subcmd == "prettier":
            return True
    if cmd == "node":
        subcmd = args.pop(0)
        if subcmd.endswith(("tsc", "/tsc", "\\tsc")):
            return True
    if cmd == "java":
        subcmd = args.pop(0)
        if subcmd in ["-version"]:
            return True
    if cmd == "glab":
        if args[:1] == ["--version"]:
            return True
        if args[:1] == ["api"]:
            if reason := glab_api_danger(args[1:]):
                return AskAlways(reason, state)
            return True
        if args[:2] == ["mr", "view"]:
            return True
        if args[:2] == ["mr", "diff"]:
            return True
        if args[:3] == ["mr", "note", "list"]:
            return True
        if args[:2] == ["ci", "help"]:
            return True
        if args[:2] == ["ci", "status"]:
            return True
        if args[:2] == ["ci", "trace"]:
            return True
        if args[:2] == ["ci", "get"]:
            return True
        if args[:2] == ["ci", "list"]:
            return True
        if args[:3] == ["ci", "job", "trace"]:
            return True
        if args[:2] == ["auth", "status"]:
            return True
    if cmd == "git":
        return is_git_command_allowed(args, state)
    if cmd == "unzip":
        while len(args):
            if args[0] in ("-o", "-q", "-l"):
                args.pop(0)
                continue
            if args[0].startswith("-"):
                return AskPermission(f"unzip {args[0]}", state)
            break
        cwd = Path(state.cwd or ".")
        if "$" not in str(cwd) and "`" not in str(cwd):
            if cwd.resolve().is_relative_to(Path("/tmp").resolve()):
                return True
    if cmd == "docker":
        if args[:1] == ["info"]:
            return True
    if cmd == "uvx":
        if args[:1] == ["mypy"]:
            return True
        if args[:2] == ["ruff", "check"]:
            return True
        if args[:2] == ["ruff@latest", "check"]:
            return True
    if cmd == "tee":
        # TODO: refactor places like this into "safe input" / "safe output"
        if len(args) > 0:
            path = Path(args[0])
            if not path.is_absolute():
                path = Path(state.cwd or ".") / path
            if "$" not in str(path) and "`" not in str(path):
                if path.resolve().is_relative_to(Path("/tmp").resolve()):
                    return True
    if cmd == "comm":
        for arg in args:
            if re.fullmatch(r"-\d+", arg):
                continue
            path = Path(arg)
            if not path.is_absolute():
                path = Path(state.cwd or ".") / path
            if "$" not in str(path) and "`" not in str(path):
                if path.resolve().is_relative_to(Path("/tmp").resolve()):
                    continue
            return AskPermission(f"comm {path}", state)
        return True
    if cmd == "brew":
        if args[:1] == ["list"]:
            return True

    return AskPermission(" ".join(sequence), state)


def is_redirect_allowed(args: list[str], state: State):
    args = args[:]
    command = " ".join(args)
    if len(args) < 2:
        return AskPermission(command, state)

    dir_or_descr = args.pop(0)
    if re.fullmatch(r"[0-9]+", dir_or_descr):
        direction = args.pop(0)
    else:
        direction = dir_or_descr

    if direction not in ("<", ">", ">>", "&>", "&>>", ">|", ">&"):
        return AskPermission(command, state)

    if len(args) < 1:
        return AskPermission(command, state)
    target = args.pop(0)
    if re.fullmatch(r"^([\"']).*\1$", target):
        target = target[1:-1]
    if re.fullmatch(r"[0-9]+", target) and direction == ">&":
        # redirect to a descriptor, ex 2 >& 1
        return True
    if target in ("/dev/null", "/dev/stdout", "/dev/stderr"):
        return True
    path = Path(target or ".")
    if "$" not in str(path) and "`" not in str(path):
        if path.resolve().is_relative_to(Path("/tmp").resolve()):
            return True

    return AskPermission(command, state)


def node_text(node, source) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8")


def walk_ast(node, source, state, decisions):
    if node.type in ("command", "simple_command"):
        # first child is of type "command_name"
        sequence = list(map(lambda v: node_text(v, source), node.children))
        decision = is_command_allowed(sequence, state)
        decisions.append(decision)
    elif node.type == "file_redirect":
        sequence = list(map(lambda v: node_text(v, source), node.children))
        decision = is_redirect_allowed(sequence, state)
        decisions.append(decision)
    for child in node.children:
        walk_ast(child, source, state, decisions)


request = json_from_stdin()
if not request:
    sys.exit(0)

parser = Parser(Language(tsbash.language()))
source = request["tool_input"]["command"].encode("utf-8")
tree = parser.parse(source)
state = State()
decisions = []
walk_ast(tree.root_node, source, state, decisions)
if mentions_sensitive_dir(source.decode("utf-8")):
    decisions.append(AskAlways("access to a sensitive dir", state))

if all(decisions):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": request["hook_event_name"],
            "permissionDecision": "allow"
        }
    }))
    sys.exit(0)


if (decision := NotAllowed.find(decisions)) is not None:
    sys.stderr.write(str(decision))
    sys.exit(2)

if (decision := AskAlways.find(decisions)) is not None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": request["hook_event_name"],
            "permissionDecision": "ask",
            "permissionDecisionReason": str(decision),
        }
    }))
    sys.exit(0)

if (decision := AskPermission.find(decisions)) is not None:
    sys.stderr.write(str(decision))
    sys.exit(0)

assert False, "Unexpected"
