# {
#   "Id": "cf221439-ea01-4bb3-8ef8-9b341b2a7d9a",
#   "Name": "Git Manager",
#   "Author": "Grigory Petrov",
#   "Version": "0.1.0",
#   "MinWoxVersion": "2.4.2",
#   "Runtime": "Python",
#   "Description": "One git worktree and iTerm tab per task",
#   "Icon": "emoji:🌳",
#   "TriggerKeywords": ["gm"],
#   "SupportedOS": ["Macos"],
#   "Commands": [
#     {"Command": "new", "Description": "Create a worktree and its iTerm tab"},
#     {"Command": "create", "Description": "Create a private repo and its worktree"},
#     {"Command": "fetch", "Description": "Clone a repo by URL into ~/git or update a clone"},
#     {"Command": "rm", "Description": "Remove a worktree and its iTerm tab"},
#     {"Command": "merge", "Description": "Merge a worktree into the default branch and remove it"},
#     {"Command": "mr", "Description": "Copy the URL of the active tab's merge request"},
#     {"Command": "origin", "Description": "Copy the URL of the active tab's repo"},
#     {"Command": "go", "Description": "Switch to a worktree's iTerm tab"},
#     {"Command": "sync", "Description": "Open iTerm tabs for all worktrees"},
#     {"Command": "archive", "Description": "Archive a project on GitHub or GitLab"},
#     {"Command": "refresh", "Description": "Refresh the project list"},
#     {"Command": "status", "Description": "Show debug info"}
#   ]
# }

# Wox front end of Git Manager; the logic lives in iterm/Scripts/AutoLaunch/gm.py.

import asyncio
import json
import re
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

from wox_plugin import (
    ActionContext,
    ChangeQueryParam,
    Context,
    PluginInitParams,
    Query,
    QueryResponse,
    QueryType,
    Result,
    ResultAction,
    WoxImage,
)

ICON = WoxImage.new_emoji("🌳")
COMMANDS = {
    "new": "Create a worktree and its iTerm tab",
    "create": "Create a private repo and its worktree",
    "fetch": "Clone a repo by URL into ~/git or update a clone",
    "rm": "Remove a worktree and its iTerm tab",
    "merge": "Merge a worktree into the default branch and remove it",
    "mr": "Copy the URL of the active tab's merge request",
    "origin": "Copy the URL of the active tab's repo",
    "go": "Switch to a worktree's iTerm tab",
    "sync": "Open iTerm tabs for all worktrees",
    "archive": "Archive a project on GitHub or GitLab",
    "refresh": "Refresh the project list",
    "status": "Show debug info",
}

# Written by iterm/Scripts/AutoLaunch/gm.py, read here and by
# hammerspoon/gm.lua.
CACHE_PATH = Path.home() / ".cache" / "grigoryvp-gm" / "projects.json"
# Observability: started by App:startHttpServer() in hammerspoon/main.lua.
HAMMERSPOON_URL = "http://localhost:2020"
HAMMERSPOON_TIMEOUT_SEC = 1
ERROR_ROWS = 5

# Same as in iterm/Scripts/AutoLaunch/gm.py; also keeps the name free of
# characters that would need escaping in the iTerm expression.
REPO_NAME = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*")


def cache_status() -> dict[str, str]:
    try:
        age = int(time.time() - CACHE_PATH.stat().st_mtime)
        projects = json.loads(CACHE_PATH.read_text())["projects"]
    except FileNotFoundError:
        return {"Cache": "missing"}
    counts = Counter(p["host"] for p in projects)
    return {
        "Cache": f"updated {age // 60}m {age % 60}s ago",
        "Projects": ", ".join(f"{host}: {n}" for host, n in sorted(counts.items())),
    }


# Hosts the CLIs have tokens for, as of the last refresh.
def logged_in_hosts() -> list[str]:
    try:
        return json.loads(CACHE_PATH.read_text()).get("hosts", [])
    except (FileNotFoundError, ValueError):
        return []


def observability_read() -> dict | None:
    body = json.dumps({"command": "observability_read"}).encode()
    try:
        with urllib.request.urlopen(
            HAMMERSPOON_URL, data=body, timeout=HAMMERSPOON_TIMEOUT_SEC
        ) as response:
            return json.loads(response.read())
    except (OSError, ValueError):
        return None


# Pairs rather than a dict: entries from the same second share a time. The
# failed GM tasks rather than the log, which has every step.
def observability_status(state: dict | None) -> list[tuple[str, str]]:
    if state is None:
        return [("Observability", "unavailable")]
    running = sum(1 for t in state["tasks"] if t["state"] == "running")
    notifications = len(state["notifications"])
    rows = [("Observability", f"{running} running, {notifications} notifications")]
    errors = [
        t for t in state["tasks"] if t["source"] == "gm" and t["state"] == "error"
    ]
    if not errors:
        return [*rows, ("Errors", "none")]
    # Tasks are newest first.
    for task in errors[:ERROR_ROWS]:
        clock = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(task["finish_sec"]))
        title = task.get("title") or task["id"]
        rows.append((f"Error at {clock}", f"{title}: {task.get('text', '')}"))
    return rows


async def running_status(*pgrep_args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "pgrep",
        *pgrep_args,
        stdout=asyncio.subprocess.DEVNULL,
    )
    return "running" if await proc.wait() == 0 else "not running"


# String literal for an iTerm expression, where a backslash also starts
# \(...) interpolation.
def iterm_string(value: str) -> str:
    return '"' + re.sub(r'([\\"])', r"\\\1", value) + '"'


# Returns the error text, or None on success. RPCs return before doing their
# work, so errors in it show up in Observability next to the notch.
# The expression goes in argv, so it needs no AppleScript escaping.
async def invoke_iterm(expression: str) -> str | None:
    proc = await asyncio.create_subprocess_exec(
        "osascript",
        "-e",
        "on run argv",
        "-e",
        'tell application id "com.googlecode.iterm2" to '
        "invoke API expression (item 1 of argv)",
        "-e",
        "end run",
        expression,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    return stderr.decode().strip() if proc.returncode else None


class GitManager:
    async def init(self, ctx: Context, params: PluginInitParams) -> None:
        self.api = params.api

    async def query(self, ctx: Context, query: Query) -> QueryResponse:
        if query.command == "status":
            results = await self.status(query)
        elif query.command == "new":
            results = [self.rpc_result("new", "Open the project picker")]
        elif query.command == "create":
            results = self.create_results(query.search.strip())
        elif query.command == "fetch":
            results = [self.fetch_result(query.search.strip())]
        elif query.command == "go":
            results = [self.rpc_result("go", "Open the worktree picker")]
        elif query.command == "sync":
            results = [self.rpc_result("sync", "Open tabs for worktrees without one")]
        elif query.command == "rm":
            results = [self.rpc_result("rm", "Open the worktree picker")]
        elif query.command == "merge":
            results = [self.rpc_result("merge", "Open the worktree picker")]
        elif query.command == "mr":
            results = [self.rpc_result("mr", "Copy the pull or merge request URL")]
        elif query.command == "origin":
            results = [self.rpc_result("origin", "Copy the repo's browser URL")]
        elif query.command == "archive":
            results = [self.rpc_result("archive", "Open the project picker")]
        elif query.command == "refresh":
            results = [
                self.rpc_result("refresh", "Fetch projects from GitHub and GitLab")
            ]
        else:
            results = [self.command_result(query, name) for name in COMMANDS]
        return QueryResponse(results=results)

    def command_result(self, query: Query, name: str) -> Result:
        async def complete(ctx: Context, _: ActionContext) -> None:
            await self.api.change_query(
                ctx,
                ChangeQueryParam(
                    query_type=QueryType.INPUT,
                    query_text=f"{query.trigger_keyword} {name} ",
                ),
            )

        return Result(
            title=f"gm {name}",
            sub_title=COMMANDS[name],
            icon=ICON,
            actions=[
                ResultAction(
                    name="Select",
                    action=complete,
                    prevent_hide_after_action=True,
                )
            ],
        )

    # Commands that only call gm_<name>() in iterm/Scripts/AutoLaunch/gm.py.
    def rpc_result(self, name: str, sub_title: str) -> Result:
        async def run(ctx: Context, _: ActionContext) -> None:
            error = await invoke_iterm(f"gm_{name}()")
            if error:
                await self.api.notify(ctx, f"gm {name}: {error}")

        return Result(
            title=f"gm {name}",
            sub_title=sub_title,
            icon=ICON,
            actions=[ResultAction(name="Open", action=run)],
        )

    # One result per host to create the repo on.
    def create_results(self, name: str) -> list[Result]:
        if not REPO_NAME.fullmatch(name):
            sub_title = "Invalid name" if name else "Type a name"
            return [Result(title="gm create <name>", sub_title=sub_title, icon=ICON)]
        hosts = logged_in_hosts()
        if not hosts:
            sub_title = "No hosts logged in to, try gm refresh"
            return [Result(title=f"gm create {name}", sub_title=sub_title, icon=ICON)]
        return [self.create_result(name, host) for host in hosts]

    def create_result(self, name: str, host: str) -> Result:
        expression = f'gm_create(name: "{name}", host: {iterm_string(host)})'

        async def run(ctx: Context, _: ActionContext) -> None:
            error = await invoke_iterm(expression)
            if error:
                await self.api.notify(ctx, f"gm create: {error}")

        return Result(
            title=f"gm create {name} on {host}",
            sub_title="Create a private repo with a README, branch new",
            icon=ICON,
            actions=[ResultAction(name="Create", action=run)],
        )

    # The iTerm script parses the URL and reports what it can't clone.
    def fetch_result(self, url: str) -> Result:
        if url:
            expression = f"gm_fetch(url: {iterm_string(url)})"
            title = f"gm fetch {url}"
            sub_title = "Clone into ~/git without a worktree"
        else:
            expression = "gm_fetch_pick()"
            title = "gm fetch"
            sub_title = (
                "Pick a clone in ~/git to update, or type a URL to clone into ~/git"
            )

        async def run(ctx: Context, _: ActionContext) -> None:
            error = await invoke_iterm(expression)
            if error:
                await self.api.notify(ctx, f"gm fetch: {error}")

        return Result(
            title=title,
            sub_title=sub_title,
            icon=ICON,
            actions=[ResultAction(name="Fetch", action=run)],
        )

    async def status(self, query: Query) -> list[Result]:
        rows = {
            "Query": repr(query.raw_query),
            "Search": repr(query.search),
            "Python": sys.version.split()[0],
            "iTerm2": await running_status("-x", "iTerm2"),
            "iTerm script": await running_status("-f", "AutoLaunch/gm.py"),
            "Hammerspoon": await running_status("-x", "Hammerspoon"),
            **cache_status(),
        }
        state = await asyncio.to_thread(observability_read)
        return [
            Result(title=value, sub_title=name, icon=ICON)
            for name, value in [*rows.items(), *observability_status(state)]
        ]


plugin = GitManager()
