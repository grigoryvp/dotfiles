#!/usr/bin/env -S uv run --script --no-config
# /// script
# dependencies = ["tree-sitter", "tree-sitter-bash"]
# ///
#
# Debug via:
# cmd="$(pbpaste)" yq -no=json '{"hook_event_name":"debug","tool_input":{"command":strenv(cmd)}}' \
# | uv run ~/dotfiles/agents/hooks/bash.py

import builtins
import fnmatch
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent
from types import EllipsisType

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
        return next(iter([v for v in decisions if isinstance(v, NotAllowed)]), None)


class AskPermission:
    def __init__(self, reason, state):
        self._reason = reason
        self._state = state

    def __str__(self):
        return dedent(
            f"""
          Ask permission:
            cmd: {self._reason}
            cwd: {self._state.cwd}
        """.strip("\n")
        )

    def __bool__(self):
        return False

    @staticmethod
    def find(decisions):
        return next(iter([v for v in decisions if isinstance(v, AskPermission)]), None)


class AskAlways(AskPermission):
    """For destructive or leaking commands. AskPermission leaves the call to
    the harness, so a permission rule like "Bash(sed:*)" allows it; this one
    requires confirmation or a denial if the client cannot ask."""

    @staticmethod
    def find(decisions):
        return next(iter([v for v in decisions if isinstance(v, AskAlways)]), None)


# True allows, None (an empty command) decides nothing
Decision = bool | None | NotAllowed | AskPermission

SENSITIVE_DIRS = [".ssh"]
TMP = Path("/tmp").resolve()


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
        if (
            word.startswith(".")
            and any(c in word for c in "*?[")
            and any(fnmatch.fnmatchcase(n, word) for n in SENSITIVE_DIRS)
        ):
            return True
    return False


# Holds no secrets, unlike the rest of the dir. Only the exact path: a glob or
# a variable could reach the keys.
SSH_CONFIG = re.compile(
    rf"([\"']?)(?:~|\$HOME|\$\{{HOME\}}|{re.escape(str(Path.home()))})/\.ssh/config\1"
)
SSH_CONFIG_READERS = {"awk", "cat", "grep", "head", "ls", "sed", "tail", "wc"}


INTERPRETER = re.compile(r"python[\d.]*|sh|bash|zsh|dash|node|ruby|perl|osascript")
# Options of "uv run" followed by a separate value, to find the program
UV_RUN_VALUE_OPTIONS = {
    "--with",
    "--with-editable",
    "--with-requirements",
    "-p",
    "--python",
    "--project",
    "--directory",
    "--package",
    "--extra",
    "--group",
    "--only-group",
    "--no-group",
    "--env-file",
    "--index",
    "--index-url",
    "--extra-index-url",
    "--default-index",
    "-f",
    "--find-links",
    "--config-file",
    "--cache-dir",
    "--from",
}
# Dev tools "uv run" starts without asking; other programs are decided as is
UV_RUN_ALLOWED = {"ruff", "mypy", "pytest"}
FIND_ACTIONS = {
    "-exec",
    "-execdir",
    "-ok",
    "-okdir",
    "-fprint",
    "-fprint0",
    "-fprintf",
    "-fls",
}
# system(), pipes to and from commands, output redirection
AWK_WRITES_OR_RUNS = re.compile(r"\bsystem\s*\(|(?<!\|)\|(?!\|)|\bprintf?\b[^;{}]*>")
# "w file" command or s///w flag, GNU "e" command or s///e flag
SED_WRITES_OR_RUNS = re.compile(r"(?:^|[;{}\n\d$/!])[gpIiMm0-9]*\s*[wWe](?:\s|$)")


def unquote(arg: str) -> str:
    return arg.strip("'\"")


def git_subcommand_runs(sub: str, args: list[str]) -> str | None:
    args = [unquote(v) for v in args]
    if sub == "bisect" and "run" in args:
        return "git bisect run"
    # Runs the given command instead of git-upload-pack for a local remote
    if sub == "fetch" and any(v.startswith("--upload-pack") for v in args):
        return "git fetch --upload-pack"
    if sub == "grep":
        for arg in args:
            # "-O" runs its value as a pager over the matched files
            if re.match(r"-[a-zA-Z]*O", arg) or arg.startswith("--open-files-in-pager"):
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
    "-X",
    "--method",
    "-f",
    "--raw-field",
    "-F",
    "--field",
    "--input",
    "--hostname",
    "-H",
    "--header",
}

GLAB_API_ALLOWED = {
    "POST": re.compile(r"/notes$|(?:^|/)jobs/[^/]+/(?:play|retry)$|(?:^|/)pipeline$"),
    "PUT": re.compile(r"/notes/\d+$|/discussions/(?:[0-9a-f]+|\$\w+|\$\{\w+\})$"),
}
# Comments only: a file's text can already get there via -f body="$(cat file)"
GLAB_API_INPUT_FILE_ALLOWED = {
    "POST": re.compile(r"/notes$"),
    "PUT": re.compile(r"/notes/\d+$"),
}


def glab_api_danger(args: list[str]) -> str | None:
    # glab switches from GET to POST once any field is given
    method = None
    fields = False
    endpoint = None
    input_file = None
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
            # Stdin carries a heredoc or a piped command's output, not a file.
            # tree-sitter-bash drops "-" right before "<<EOF".
            case "--input" if value in ("-", ""):
                fields = True
            case "--input":
                input_file = value
                fields = True
            # The URL with its query would go to an arbitrary host
            case "--hostname" if value not in glab_hosts():
                return f"glab api --hostname {value}"
            case _ if endpoint is None and not name.startswith("-"):
                endpoint = name + ("=" + value if value else "")
    method = (method or ("POST" if fields else "GET")).upper()
    path = endpoint.partition("?")[0] if endpoint else None
    if input_file is not None:
        allowed = GLAB_API_INPUT_FILE_ALLOWED.get(method)
        if not (allowed and path and allowed.search(path)):
            return f"glab api --input {input_file}"
    # Posting or editing comments, starting or retrying jobs and
    # creating pipelines is always fine
    allowed = GLAB_API_ALLOWED.get(method)
    if allowed and path and allowed.search(path):
        return None
    if method != "GET":
        return f"glab api {method} {endpoint or ''}".rstrip()
    return None


def writes_or_runs(cmd: str, args: list[str]) -> str | None:
    """Arguments that turn an allowed reader into a writer or a runner."""
    if cmd == "find" and (found := FIND_ACTIONS.intersection(args)):
        return f"find {' '.join(sorted(found))}"
    if cmd == "awk":
        for arg in args:
            if arg in ("-f", "--file") or AWK_WRITES_OR_RUNS.search(unquote(arg)):
                return f"awk {arg}"
    if cmd == "sed":
        for arg in args:
            if (
                re.match(r"-[a-zA-Z]*[iIf]", arg)
                or arg.startswith(("--in-place", "--file"))
                or SED_WRITES_OR_RUNS.search(unquote(arg))
            ):
                return f"sed {arg}"
    if cmd == "sort":
        for arg in args:
            if re.match(r"-[a-zA-Z]*o", arg) or arg.startswith(
                ("--output", "--compress-program")
            ):
                return f"sort {arg}"
    if cmd == "yq":
        for arg in args:
            if re.match(r"-[a-zA-Z]*[is]", arg) or arg.startswith(
                ("--inplace", "--split-exp")
            ):
                return f"yq {arg}"
    return None


@dataclass
class State:
    cwd: str | None = None


def in_cwd(arg: str, state: State) -> Path:
    path = Path(arg)
    return path if path.is_absolute() else Path(state.cwd or ".") / path


def is_literal_tmp(path: Path) -> bool:
    # "$" and "`" expand to an arbitrary path
    text = str(path)
    return "$" not in text and "`" not in text and path.resolve().is_relative_to(TMP)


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
    ALLOWED: dict[str, list[EllipsisType | str | None]] = {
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
                return AskPermission(" ".join(["git", *src_args]), state)
            if reason := git_subcommand_runs(arg, args):
                return AskPermission(reason, state)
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
        return NotAllowed(f"Incorrect git args: {' '.join(src_args)}")


def is_uv_allowed(args: list[str], state: State):
    plain = [unquote(v) for v in args]
    if "run" not in plain:
        # "uv python ..." manages interpreters
        if plain[:1] != ["python"] and any(
            INTERPRETER.fullmatch(Path(v).name) for v in plain
        ):
            return AskPermission(" ".join(["uv", *args]), state)
        return True
    i = plain.index("run") + 1
    while i < len(plain) and plain[i].startswith("-"):
        i += 2 if plain[i] in UV_RUN_VALUE_OPTIONS else 1
    if i >= len(plain):
        return AskPermission(" ".join(["uv", *args]), state)
    if plain[i] in UV_RUN_ALLOWED:
        return True
    return is_command_allowed(args[i:], state)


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
        "poetry",
        "yarn",
        "find",
        "grep",
        "sort",
        "yq",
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
        if cmd == "find" and "-delete" in args:
            return AskAlways("find -delete", state)
        if reason := writes_or_runs(cmd, args):
            return AskPermission(reason, state)
        return True
    # Claude can run either 'gradlew' or './gradlew'
    if cmd in LOCAL_ALLOWED or cmd.lstrip("./") in LOCAL_ALLOWED:
        return True
    if cmd in NEED_ARGS and len(args) < 1:
        return NotAllowed(f"{cmd} without args")

    if cmd == "cd":
        if args[0] in ('"$(mktemp -d)"', "$(mktemp -d)"):
            state.cwd = "/tmp/__mktemp__"
            return True
        if args[0].startswith("$"):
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
            if not is_literal_tmp(path := in_cwd(arg, state)):
                return AskPermission(f"rm {path}", state)
        return True
    if cmd == "mkdir":
        for arg in args:
            if not is_literal_tmp(path := in_cwd(arg, state)):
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
    if cmd == "sh" and args.pop(0) == "-c" and len(args) == 1:
        return decide(args[0].strip("'"), State(cwd=state.cwd))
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
    if cmd == "uv":
        return is_uv_allowed(args, state)
    if cmd == "unzip":
        while len(args):
            if args[0] in ("-o", "-q", "-l"):
                args.pop(0)
                continue
            if args[0].startswith("-"):
                return AskPermission(f"unzip {args[0]}", state)
            break
        if is_literal_tmp(Path(state.cwd or ".")):
            return True
    if cmd == "docker" and args[:1] == ["info"]:
        return True
    if cmd == "uvx":
        if args[:1] == ["mypy"]:
            return True
        if args[:2] == ["ruff", "check"]:
            return True
        if args[:2] == ["ruff@latest", "check"]:
            return True
    # TODO: refactor places like this into "safe input" / "safe output"
    if cmd == "tee" and args and is_literal_tmp(in_cwd(args[0], state)):
        return True
    if cmd == "comm":
        for arg in args:
            if re.fullmatch(r"-\d+", arg):
                continue
            if not is_literal_tmp(path := in_cwd(arg, state)):
                return AskPermission(f"comm {path}", state)
        return True
    if cmd == "brew" and args[:1] == ["list"]:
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
    if is_literal_tmp(Path(target or ".")):
        return True

    return AskPermission(command, state)


def node_text(node, source) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8")


def walk_ast(node, source: bytes, state: State, decisions: list[Decision]):
    sequence = [node_text(v, source) for v in node.children]
    if node.type in ("command", "simple_command"):
        # first child is of type "command_name"
        decisions.append(is_command_allowed(sequence, state))
    elif node.type == "file_redirect":
        decisions.append(is_redirect_allowed(sequence, state))
    for child in node.children:
        walk_ast(child, source, state, decisions)


def hide_ssh_config_reads(node, source: bytes, state: State) -> bytes:
    """The source with the config's path blanked where a reader takes it."""
    if node.type == "command":
        cmd, *args = [node_text(v, source) for v in node.children]
        if (
            cmd in SSH_CONFIG_READERS
            and is_command_allowed([cmd, *args], state) is True
        ):
            for child in node.children[1:]:
                if SSH_CONFIG.fullmatch(node_text(child, source)):
                    blank = b" " * (child.end_byte - child.start_byte)
                    source = (
                        source[: child.start_byte] + blank + source[child.end_byte :]
                    )
    for child in node.children:
        source = hide_ssh_config_reads(child, source, state)
    return source


parser = Parser(Language(tsbash.language()))


def decide(command: str, state: State | None = None) -> Decision:
    """The strictest decision over all commands and redirects."""
    state = state or State()
    source = command.encode("utf-8")
    decisions: list[Decision] = []
    root = parser.parse(source).root_node
    walk_ast(root, source, state, decisions)
    if mentions_sensitive_dir(hide_ssh_config_reads(root, source, state).decode()):
        decisions.append(AskAlways("access to a sensitive dir", state))
    if all(decisions):
        return True
    # AskAlways before its base class AskPermission
    for kind in (NotAllowed, AskAlways, AskPermission):
        if (decision := kind.find(decisions)) is not None:
            return decision
    assert False, "Unexpected"


def main() -> None:
    request = json_from_stdin()
    if not request:
        sys.exit(0)

    decision = decide(request["tool_input"]["command"], State(cwd=request.get("cwd")))
    event = request["hook_event_name"]
    if "--codex" in sys.argv[1:]:
        # Codex continues the call on unsupported "ask" responses.
        if isinstance(decision, AskAlways):
            print(
                f"Blocked: Codex cannot request confirmation here.\n{decision}",
                file=sys.stderr,
            )
            sys.exit(2)
        if not isinstance(decision, NotAllowed):
            return
    if decision is True:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": event,
                        "permissionDecision": "allow",
                    }
                }
            )
        )
    elif isinstance(decision, NotAllowed):
        sys.stderr.write(str(decision))
        sys.exit(2)
    elif isinstance(decision, AskAlways):
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": event,
                        "permissionDecision": "ask",
                        "permissionDecisionReason": str(decision),
                    }
                }
            )
        )
    else:
        sys.stderr.write(str(decision))


if __name__ == "__main__":
    main()
