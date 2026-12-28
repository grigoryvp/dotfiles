#!/usr/bin/env python3
# Shared by the workflow scripts: commands as tasks, the log and
# notifications in Observability (specs/observability.spec.md), error
# reporting, background tasks, running git and other CLIs. Each script runs
# in its own process, so this module's state is per script.
import asyncio
import contextvars
import http.client
import json
import os
import shlex
import shutil
import signal
import traceback
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

# iTerm launched from the Dock may lack Homebrew in PATH.
HOMEBREW_BIN = "/opt/homebrew/bin"
# Started by App:startHttpServer() in hammerspoon/main.lua.
HAMMERSPOON_URL = "http://localhost:2020"
# Observability isn't fault tolerant: a lost write is fine, a slow one would
# hold the writes queued after it.
POST_TIMEOUT_SEC = 1
GIT_TIMEOUT_SEC = 30

_source = "iterm"
_queue: asyncio.Queue[dict] | None = None


# Called from the script's main(), with its event loop running.
def init(source: str) -> None:
    global _source, _queue
    _source = source
    _queue = asyncio.Queue()
    run_in_background(_post_loop(_queue))


def find_cli(name: str) -> str | None:
    return shutil.which(name) or shutil.which(name, path=HOMEBREW_BIN)


# One queue keeps the order of a task's start, progress and finish.
def post(command: str, **fields) -> None:
    body = {"command": command, **fields}
    if _queue is None:
        print(f"observability: {body}")
        return
    _queue.put_nowait(body)


async def _post_loop(queue: asyncio.Queue[dict]) -> None:
    while True:
        body = await queue.get()
        await asyncio.to_thread(_send, body)


def _send(body: dict) -> None:
    data = json.dumps(body).encode()
    try:
        urllib.request.urlopen(
            HAMMERSPOON_URL, data=data, timeout=POST_TIMEOUT_SEC
        ).close()
    # A Hammerspoon reload mid-request breaks HTTP, not only the socket. Not
    # reported: the report would be posted too.
    except (OSError, http.client.HTTPException) as error:
        print(f"observability {body['command']} failed: {error!r}")


@dataclass
class Command:
    name: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    finished: bool = False
    # For commands whose outcome isn't visible otherwise, e.g. a clipboard.
    alert: bool = False


# The user's command being run. Its failures fail its task, unlike those of
# periodic work, which only go to the log, so they don't show an error all
# the time while offline.
_command: contextvars.ContextVar[Command | None] = contextvars.ContextVar(
    "command", default=None
)


def _post_task(command: Command, name: str, **fields) -> None:
    post(name, id=command.id, source=_source, title=command.name, **fields)


# Only the first outcome counts: later failures are usually consequences of
# the first one.
def _finish(command: Command, ok: bool, text: str) -> None:
    if command.finished:
        return
    command.finished = True
    text = " | ".join(text.splitlines())
    log(f"{command.name}: {text or 'done'}")
    _post_task(command, "task_finish", ok=ok, text=text)
    if command.alert:
        alert(f"{command.name}: {text or 'done'}")


def fail_command(text: str) -> None:
    command = _command.get()
    if command is not None:
        _finish(command, False, text)


async def finish_command(details: str = "") -> None:
    command = _command.get()
    if command is not None:
        _finish(command, True, details)


def progress(text: str) -> None:
    command = _command.get()
    if command is None or command.finished:
        log(text)
        return
    log(f"{command.name}: {text}")
    _post_task(command, "task_progress", text=text)


# Returns the entry as written: one line.
def log(message: str) -> str:
    print(message)
    entry = " | ".join(message.splitlines())
    post("log", source=_source, text=entry)
    return entry


# Background work has no caller to return errors to, so they go to the
# Script Console and the observability log, and fail the command if one runs.
def report(message: str) -> None:
    command = _command.get()
    if command is None or command.finished:
        log(message)
    else:
        fail_command(message)


# Over the screen and not kept; the log has it if it matters.
def alert(text: str) -> None:
    post("alert", text=text)


# Not logged: sources post their conditions on every check.
def notify(notification_id: str, text: str) -> None:
    post("notify", id=notification_id, source=_source, text=text)


def retract(notification_id: str) -> None:
    post("retract", id=notification_id)


# iTerm suspends an AppleScript `invoke API expression` until the called RPC
# returns, queueing all other AppleEvents, and an RPC that calls the iTerm API
# meanwhile never returns. So RPCs only schedule their work.
_background: set[asyncio.Task] = set()


def _finish_background(task: asyncio.Task) -> None:
    _background.discard(task)
    # Nobody awaits these tasks, so their exceptions would otherwise be lost.
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        traceback.print_exception(error)
        report(f"failed: {error!r}")


def run_in_background(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(_finish_background)
    return task


def run_command(name: str, coro, alert: bool = False) -> None:
    command = Command(name, alert=alert)
    # The task and its done callback copy the current context, so the
    # command is seen by everything it runs, unhandled exceptions included.
    token = _command.set(command)
    try:
        _post_task(command, "task_start")
        log(f"{name}: started")
        task = run_in_background(coro)
    finally:
        _command.reset(token)
    # After _finish_background(), so an exception fails the command first. A
    # command that returns without an outcome succeeds.
    task.add_done_callback(lambda _: _finish(command, True, ""))


async def run_cli(*args: str, env: dict[str, str] | None = None) -> str | None:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, **env} if env else None,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        # git merge prints conflicts to stdout.
        output = (stderr or stdout).decode().strip()
        report(f"{Path(args[0]).name} failed: {output}")
        return None
    return stdout.decode()


# Unlike run_cli() leaves errors to the caller: returns whether git succeeded
# and its output or error. A killed git may leave its locks behind, so
# commands that write need timeout_sec=None.
async def git(
    repo: Path, *args: str, timeout_sec: float | None = GIT_TIMEOUT_SEC
) -> tuple[bool, str]:
    proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(repo),
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        # No TTY to answer a prompt, so fail instead of waiting forever.
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        # For killpg() below.
        start_new_session=True,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout_sec)
    except TimeoutError:
        # With its ssh, which would live on.
        os.killpg(proc.pid, signal.SIGKILL)
        return False, f"no answer in {timeout_sec} s"
    if proc.returncode != 0:
        return False, stderr.decode().strip()
    return True, stdout.decode().strip()


# Plain git doesn't see the CLI's credentials for https remotes, so pass the
# CLI as the only credential helper, the way `gh repo clone` does.
def credential_args(cli: str | None) -> list[str]:
    if cli is None:
        return []
    helper = f"!{shlex.quote(cli)} auth git-credential"
    return ["-c", "credential.helper=", "-c", f"credential.helper={helper}"]


# A module only; iTerm runs every AutoLaunch file, so this one exits at once.
if __name__ == "__main__":
    pass
