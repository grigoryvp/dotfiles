#!/usr/bin/env python3
# Git Manager (GM): one git worktree and iTerm tab per task.
#
# Parts:
# - Project list: periodically and on `gm refresh` fetches repos from the
#   hosts gh and glab are logged in to into a JSON cache that the Hammerspoon
#   UI reads.
# - RPC entry points: called via AppleScript `invoke API expression` by the
#   Wox plugin (wox/plugins/single-file/gm.py) to show UI through the
#   Hammerspoon HTTP server, and by hammerspoon/gm.lua with the user's pick.
# - Worktrees: clones into ~/git on first use, creates worktrees in
#   ~/Documents, merges them into the default branch, removes them after
#   checking for unpushed work.
# - New projects: creates private GitHub or GitLab repos and their first
#   worktree.
# - Fetch: clones a repo by URL into ~/git only, to read its code, or
#   updates a clone picked in the UI.
# - Archive: archives projects on GitHub and GitLab.
# - Merge requests: copies the URL of the active tab's branch request.
# - Origin: copies the browser URL of the active tab's repo.
# - Tabs: opens a named tab per worktree, types `claude` and the stack's
#   dependency install there, and closes it when the worktree is removed.
# - Status: progress and outcome of the user's commands go to Observability
#   through workflow.py.
import asyncio
import html
import json
import os
import re
import urllib.request
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import quote, urlsplit

import iterm2

# split.py and workflow.py are in the same AutoLaunch dir, which Python puts
# on sys.path.
import workflow
from split import split_with_bottom_pane, split_with_right_pane
from workflow import (
    HAMMERSPOON_URL,
    credential_args,
    fail_command,
    find_cli,
    finish_command,
    progress,
    report,
    run_cli,
    run_command,
    run_in_background,
)

# Written here, read by hammerspoon/gm.lua and wox/plugins/single-file/gm.py.
CACHE_PATH = Path.home() / ".cache" / "grigoryvp-gm" / "projects.json"


# Hosts not listed here go after them, by name.
HOST_ORDER = ["github.com", "gitlab.com"]


# Own private, own public, others' private, others' public; GitHub first
# within each. Entries of other hosts in an old cache may lack the flags.
def project_order(project: dict) -> tuple:
    host = project["host"]
    rank = HOST_ORDER.index(host) if host in HOST_ORDER else len(HOST_ORDER)
    own, private = project.get("own"), project.get("private")
    return (not own, not private, rank, host, project["path"])


def read_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text())
    except FileNotFoundError:
        return {"projects": []}


def write_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Readers must never see a partially written file.
    tmp_path = CACHE_PATH.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(cache, indent=2))
    os.replace(tmp_path, CACHE_PATH)


# Synchronous so that concurrent fetches can't interleave read and write.
# Each fetched project is {"path": str, "private": bool, "own": bool}, own
# meaning it's in the user's namespace.
def update_cache(host: str, fetched: list[dict]) -> None:
    cache = read_cache()
    projects = [p for p in cache["projects"] if p["host"] != host]
    projects += [{"host": host, **p} for p in fetched]
    projects.sort(key=project_order)
    write_cache({**cache, "projects": projects})
    print(f"{host}: {len(fetched)} projects")


# Hosts with a token, which `gm create` offers.
def update_hosts(hosts: list[str]) -> None:
    rank = {host: i for i, host in enumerate(HOST_ORDER)}
    hosts = sorted(set(hosts), key=lambda h: (rank.get(h, len(HOST_ORDER)), h))
    write_cache({**read_cache(), "hosts": hosts})


# Returns the project count, None on failure.
async def fetch_github(gh: str, host: str) -> int | None:
    output = await run_cli(gh, "api", "--hostname", host, "user", "--jq", ".login")
    if output is None:
        return None
    login = output.strip()
    # --jq flattens pages: plain --paginate prints one JSON array per page.
    # The endpoint has no filter for archived repos.
    output = await run_cli(
        gh,
        "api",
        "--hostname",
        host,
        "user/repos?affiliation=owner,collaborator,organization_member&per_page=100",
        "--paginate",
        "--jq",
        ".[] | select(.archived | not)"
        " | {path: .full_name, private, owner: .owner.login}",
    )
    if output is None:
        return None
    fetched = [
        {"path": p["path"], "private": p["private"], "own": p["owner"] == login}
        for p in map(json.loads, output.splitlines())
    ]
    update_cache(host, fetched)
    return len(fetched)


async def fetch_gitlab(glab: str, host: str) -> int | None:
    user = await run_cli(glab, "api", "--hostname", host, "user")
    if user is None:
        return None
    login = json.loads(user)["username"]
    # Plain --paginate prints one JSON array per page, despite what
    # `glab api --help` says.
    output = await run_cli(
        glab,
        "api",
        "--hostname",
        host,
        "projects?membership=true&archived=false&simple=true&per_page=100",
        "--paginate",
        "--output",
        "ndjson",
    )
    if output is None:
        return None
    # "internal" projects are visible only to the instance's users.
    fetched = [
        {
            "path": p["path_with_namespace"],
            "private": p["visibility"] != "public",
            "own": p["namespace"]["full_path"] == login,
        }
        for p in map(json.loads, output.splitlines())
    ]
    update_cache(host, fetched)
    return len(fetched)


# YAML is parsed by hand to avoid installing a YAML parser into iTerm's
# Python runtime. Returns the stripped lines of the outermost mapping.
def yaml_top_lines(lines: list[str]) -> list[str]:
    entries = [
        (len(line) - len(line.lstrip()), line.strip())
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not entries:
        return []
    indent = min(i for i, _ in entries)
    return [text for i, text in entries if i == indent]


# Hosts map to their settings, so a host line ends with the colon, while a
# port may add another colon before it.
def yaml_mapping_keys(lines: list[str]) -> list[str]:
    return [
        text[:-1].strip("'\"") for text in yaml_top_lines(lines) if text.endswith(":")
    ]


# Only one-line values.
def yaml_value(lines: list[str], key: str) -> str | None:
    for text in yaml_top_lines(lines):
        name, colon, value = text.partition(":")
        if not colon or name.strip("'\" ") != key:
            continue
        value = value.strip()
        if value[:1] in ("'", '"'):
            return value[1:].partition(value[0])[0]
        return value.partition(" #")[0].strip() or None
    return None


# The nested lines of a top-level key.
def yaml_section(lines: list[str], key: str) -> list[str]:
    starts = [i + 1 for i, line in enumerate(lines) if line.rstrip() == f"{key}:"]
    if not starts:
        return []
    section = []
    for line in lines[starts[0] :]:
        # The next top-level key ends the section.
        if line[:1] not in ("", " ", "#"):
            break
        section.append(line)
    return section


def cli_config_dir(env_var: str, name: str) -> Path:
    if env_var in os.environ:
        return Path(os.environ[env_var])
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else Path.home() / ".config") / name


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text().splitlines()
    except FileNotFoundError:
        return []


# Hosts the CLIs were logged in to; the token check tells if they still are.
def gh_hosts() -> list[str]:
    path = cli_config_dir("GH_CONFIG_DIR", "gh") / "hosts.yml"
    return yaml_mapping_keys(read_lines(path))


def glab_hosts() -> list[str]:
    lines = read_lines(cli_config_dir("GLAB_CONFIG_DIR", "glab-cli") / "config.yml")
    return yaml_mapping_keys(yaml_section(lines, "hosts"))


REFRESH_INTERVAL_SEC = 10 * 60


# Checks only for a token locally: `auth status` calls the API, and offline
# reports a valid token as invalid.
async def has_token(*args: str) -> bool:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    stdout, _ = await proc.communicate()
    # glab prints nothing and succeeds without a token.
    return proc.returncode == 0 and bool(stdout.strip())


# Returns the outcome for the command's result and whether the host has a
# token. A CLI that isn't logged in isn't an error, so it's skipped without
# reporting.
async def fetch_host(
    host: str,
    cli: str | None,
    token_args: list[str],
    fetch: Callable[[str, str], Awaitable[int | None]],
) -> tuple[str, bool]:
    if cli is None:
        return f"{host} no CLI", False
    if not await has_token(cli, *token_args):
        print(f"{host}: not authenticated")
        return f"{host} not authenticated", False
    count = await fetch(cli, host)
    return f"{host} failed" if count is None else f"{host} {count} projects", True


# Hosts are read on every refresh, so a new login needs no restart.
async def fetch_projects(gh: str | None, glab: str | None) -> str:
    github, gitlab = gh_hosts(), glab_hosts()
    fetches = [
        fetch_host(host, gh, ["auth", "token", "--hostname", host], fetch_github)
        for host in github
    ] + [
        fetch_host(host, glab, ["config", "get", "token", "--host", host], fetch_gitlab)
        for host in gitlab
    ]
    # An exception in one fetch must not stop the refresh loop.
    results = await asyncio.gather(*fetches, return_exceptions=True)
    outcomes = []
    logged_in = []
    for host, result in zip(github + gitlab, results):
        if isinstance(result, BaseException):
            report(f"fetch failed: {result!r}")
            continue
        outcome, has_token = result
        outcomes.append(outcome)
        if has_token:
            logged_in.append(host)
    update_hosts(logged_in)
    return ", ".join(outcomes) or "no hosts logged in to"


async def refresh_projects(gh: str | None, glab: str | None) -> None:
    while True:
        await fetch_projects(gh, glab)
        await asyncio.sleep(REFRESH_INTERVAL_SEC)


CLONES_DIR = Path.home() / "git"

# Characters GitHub keeps in repo names; no leading "-", which gh would take
# for an option. Same as in wox/plugins/single-file/gm.py.
REPO_NAME = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*")
# Branch of the first worktree of a project made by gm create.
CREATE_BRANCH = "new"

# Backstage descriptor; `.metadata.tab` also overrides the tab title.
CATALOG_INFO = "catalog-info.yaml"
CATALOG_INFO_TEMPLATE = """\
apiVersion: backstage.io/v1alpha1
kind: Component
metadata:
  name: {name}
  tab: {name}
"""


# Private, with a README for a default branch to start from, in the user's
# namespace. Returns "<owner>/<name>", None on failure.
async def create_github_repo(gh: str, host: str, name: str) -> str | None:
    # `repo create` has no --hostname.
    output = await run_cli(
        gh, "repo", "create", name, "--private", "--add-readme", env={"GH_HOST": host}
    )
    if output is None:
        return None
    # Without a TTY gh prints only the URL: https://<host>/<owner>/<name>.
    return "/".join(output.strip().split("/")[-2:])


# `glab repo create` also inits or clones a local repo in the current dir.
async def create_gitlab_repo(glab: str, host: str, name: str) -> str | None:
    output = await run_cli(
        glab,
        "api",
        "--hostname",
        host,
        "projects",
        "--method",
        "POST",
        "--raw-field",
        f"path={name}",
        "--raw-field",
        "visibility=private",
        "--field",
        "initialize_with_readme=true",
    )
    if output is None:
        return None
    return json.loads(output)["path_with_namespace"]


# The CLIs clone with the protocol and credentials from their own config;
# `url` is cloned by plain git if there is no CLI for the host.
async def ensure_clone(
    host: str, path: str, cli: str | None, url: str | None = None
) -> Path | None:
    repo = CLONES_DIR / host / path
    if repo.exists():
        return repo
    env = None
    if cli is not None:
        args = [cli, "repo", "clone", path, str(repo)]
        # `repo clone` has no --hostname; each CLI reads only its own variable.
        env = {"GH_HOST": host, "GITLAB_HOST": host}
    elif url is not None:
        args = ["git", "clone", "--", url, str(repo)]
    else:
        report(f"no CLI to clone from {host}")
        return None
    repo.parent.mkdir(parents=True, exist_ok=True)
    progress(f"cloning {path}")
    if await run_cli(*args, env=env) is None:
        return None
    return repo


# scp-like syntax: git@github.com:owner/repo.git
SCP_URL = re.compile(r"[^@/:]+@([^/:]+):(.+)")
HOST_NAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


# Returns the host, the path and a URL for plain git, or None if `url` isn't
# a repo URL. Accepts git URLs and browser links to a repo or its files.
def parse_repo_url(url: str) -> tuple[str, str, str] | None:
    url = url.strip()
    if match := SCP_URL.fullmatch(url):
        host, rest = match[1].lower(), match[2]
        scheme = None
    else:
        parsed = urlsplit(url if "://" in url else f"https://{url}")
        if parsed.scheme not in ("https", "http", "ssh", "git"):
            return None
        host, rest, scheme = parsed.hostname or "", parsed.path, parsed.scheme
    # GitLab puts the views of a repo after "/-/"; GitHub ones go after
    # owner/repo.
    parts = [part for part in rest.split("/-/")[0].split("/") if part]
    if host == "github.com":
        parts = parts[:2]
    if parts:
        parts[-1] = parts[-1].removesuffix(".git")
    # The path becomes directories under ~/git, so no "." or "..".
    if (
        not HOST_NAME.fullmatch(host)
        or len(parts) < 2
        or any(not REPO_NAME.fullmatch(part) or set(part) == {"."} for part in parts)
    ):
        return None
    path = "/".join(parts)
    if scheme in ("https", "http"):
        # Without the browser link's views and query.
        url = f"{scheme}://{parsed.netloc}/{path}"
    return host, path, url


async def git_succeeds(*args: str) -> bool:
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    return await proc.wait() == 0


WORKTREES_DIR = Path.home() / "Documents"


# Clones are the dirs with .git under ~/git; their worktrees live elsewhere.
def find_clones(root: Path | None = None) -> list[Path]:
    root = CLONES_DIR if root is None else root
    if (root / ".git").exists():
        return [root]
    if not root.is_dir():
        return []
    return [clone for child in sorted(root.iterdir()) for clone in find_clones(child)]


# "<host>/<path>" of each clone, for hammerspoon/gm.lua.
def clone_projects() -> list[str]:
    return [str(clone.relative_to(CLONES_DIR)) for clone in find_clones()]


# (path, branch) pairs of linked worktrees; branch is None when detached.
# Git lists the clone itself first, but clones are only a cache to make
# worktrees from.
async def list_worktrees(repo: Path) -> list[tuple[Path, str | None]]:
    # A worktree whose directory was deleted by hand still holds its branch
    # until pruned.
    if await run_cli("git", "-C", str(repo), "worktree", "prune") is None:
        return []
    output = await run_cli("git", "-C", str(repo), "worktree", "list", "--porcelain")
    if output is None:
        return []
    worktrees = []
    for entry in output.strip().split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in entry.splitlines())
        branch = fields.get("branch", "").removeprefix("refs/heads/") or None
        worktrees.append((Path(fields["worktree"]), branch))
    return worktrees[1:]


# For hammerspoon/gm.lua.
async def collect_worktrees() -> list[dict[str, str]]:
    clones = find_clones()
    worktrees = []
    for clone, entries in zip(
        clones, await asyncio.gather(*map(list_worktrees, clones))
    ):
        project = str(clone.relative_to(CLONES_DIR))
        for path, branch in entries:
            # Lua can't tell a JSON null from a missing key anyway.
            worktree = {"path": str(path), "project": project}
            if branch is not None:
                worktree["branch"] = branch
            worktrees.append(worktree)
    return worktrees


# The clone and branch of a worktree picked in the UI. The path comes over
# RPC, so only worktrees of clones in ~/git qualify.
async def locate_worktree(worktree: Path) -> tuple[Path, str | None] | None:
    clones = find_clones()
    for clone, entries in zip(
        clones, await asyncio.gather(*map(list_worktrees, clones))
    ):
        for path, branch in entries:
            if path == worktree:
                return clone, branch
    return None


async def count_uncommitted(worktree: Path) -> int | None:
    output = await run_cli("git", "-C", str(worktree), "status", "--porcelain")
    return None if output is None else len(output.splitlines())


# Commits of merged pull requests from the branch, None on failure.
async def github_merged_commits(
    gh: str, host: str, path: str, branch: str
) -> set[str] | None:
    output = await run_cli(
        gh,
        "pr",
        "list",
        "--repo",
        f"{host}/{path}",
        "--head",
        branch,
        "--state",
        "merged",
        "--json",
        "commits",
        "--jq",
        ".[].commits[].oid",
    )
    return None if output is None else set(output.split())


async def gitlab_merged_commits(
    glab: str, host: str, path: str, branch: str
) -> set[str] | None:
    project = f"projects/{quote(path, safe='')}"
    output = await run_cli(
        glab,
        "api",
        "--hostname",
        host,
        f"{project}/merge_requests?state=merged"
        f"&source_branch={quote(branch, safe='')}&per_page=100",
    )
    if output is None:
        return None
    commits: set[str] = set()
    for request in json.loads(output):
        output = await run_cli(
            glab,
            "api",
            "--hostname",
            host,
            f"{project}/merge_requests/{request['iid']}/commits?per_page=100",
            "--paginate",
            "--output",
            "ndjson",
        )
        if output is None:
            return None
        commits.update(json.loads(line)["id"] for line in output.splitlines())
    return commits


# An open request wins over the newest closed or merged one.
def pick_request(requests: list[dict], open_state: str, url_key: str) -> str | None:
    ranked = sorted(requests, key=lambda request: request["state"] != open_state)
    return ranked[0][url_key] if ranked else None


# Requests come newest first; None if there is none or the lookup failed.
async def github_request_url(gh: str, host: str, path: str, branch: str) -> str | None:
    output = await run_cli(
        gh,
        "pr",
        "list",
        "--repo",
        f"{host}/{path}",
        "--head",
        branch,
        "--state",
        "all",
        "--json",
        "url,state",
    )
    return None if output is None else pick_request(json.loads(output), "OPEN", "url")


async def gitlab_request_url(
    glab: str, host: str, path: str, branch: str
) -> str | None:
    output = await run_cli(
        glab,
        "api",
        "--hostname",
        host,
        f"projects/{quote(path, safe='')}/merge_requests"
        f"?source_branch={quote(branch, safe='')}&per_page=100",
    )
    if output is None:
        return None
    return pick_request(json.loads(output), "opened", "web_url")


# Host and project path of any checkout, not only of GM's worktrees.
async def checkout_origin(directory: Path) -> tuple[str, str] | None:
    remote = await run_cli("git", "-C", str(directory), "remote", "get-url", "origin")
    if remote is None:
        return None
    parsed = parse_repo_url(remote)
    if parsed is None:
        report(f"not a repo URL: {remote.strip()}")
        return None
    return parsed[0], parsed[1]


async def checkout_branch(directory: Path) -> tuple[str, str, str] | None:
    origin = await checkout_origin(directory)
    if origin is None:
        return None
    branch = await run_cli("git", "-C", str(directory), "branch", "--show-current")
    if branch is None:
        return None
    if not branch.strip():
        report(f"detached HEAD in {directory}")
        return None
    return origin[0], origin[1], branch.strip()


# A description of what removal would lose, or None if nothing.
async def unsaved_work(
    clone: Path, worktree: Path, branch: str | None, cli: str | None
) -> str | None:
    git = ["git", "-C", str(worktree)]
    changes = await count_uncommitted(worktree)
    # Commits that no remote-tracking branch has, as of the last fetch.
    count = await run_cli(*git, "rev-list", "--count", "HEAD", "--not", "--remotes")
    head = await run_cli(*git, "rev-parse", "HEAD")
    if changes is None or count is None or head is None:
        return "unknown state, git failed"
    unpushed = int(count)
    # Squash and rebase merges keep the branch's commits out of the default
    # branch, and the remote branch is often deleted after the merge, so
    # only the merge request knows them.
    if unpushed and branch is not None and cli is not None:
        host, *path = clone.relative_to(CLONES_DIR).parts
        merged_commits = (
            github_merged_commits if host in gh_hosts() else gitlab_merged_commits
        )
        progress(f"checking merged requests of {branch}")
        merged = await merged_commits(cli, host, "/".join(path), branch)
        if merged is not None and head.strip() in merged:
            unpushed = 0
    reasons = []
    if changes:
        reasons.append(f"{changes} uncommitted changes")
    if unpushed:
        reasons.append(f"{unpushed} unpushed commits")
    return ", ".join(reasons) or None


async def find_worktree(repo: Path, branch: str) -> Path | None:
    for path, worktree_branch in await list_worktrees(repo):
        if worktree_branch == branch:
            return path
    return None


async def create_worktree(repo: Path, branch: str, cli: str | None) -> Path | None:
    # Also rejects names starting with "-" that git would take for options.
    if not await git_succeeds("check-ref-format", "--branch", branch):
        report(f"invalid branch name: {branch}")
        return None
    git = ["git", "-C", str(repo)]
    progress(f"fetching {repo.name}")
    if await run_cli(*git, *credential_args(cli), "fetch") is None:
        return None
    # A fresh clone holds the default branch, and git checks out a branch in
    # one worktree only.
    if await run_cli(*git, "switch", "--detach") is None:
        return None
    worktree = WORKTREES_DIR / f"{repo.name}--{branch.replace('/', '-')}"
    if await git_succeeds("-C", str(repo), "show-ref", "-q", f"refs/heads/{branch}"):
        args = [str(worktree), branch]
    elif await git_succeeds(
        "-C", str(repo), "show-ref", "-q", f"refs/remotes/origin/{branch}"
    ):
        args = ["--track", "-b", branch, str(worktree), f"origin/{branch}"]
    else:
        default = await run_cli(
            *git, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"
        )
        if default is None:
            return None
        # Otherwise the new branch would track the default one, and `git push`
        # would target it.
        args = ["--no-track", "-b", branch, str(worktree), default.strip()]
    if await run_cli(*git, "worktree", "add", *args) is None:
        return None
    # Same form as `git worktree list` gives, since tabs are matched by it.
    return worktree.resolve()


# Moves the clone's files to the fresh default branch, for reading the code.
async def update_clone(repo: Path, cli: str | None) -> bool:
    changes = await count_uncommitted(repo)
    if changes is None:
        return False
    if changes:
        report(f"{changes} uncommitted changes in {repo}")
        return False
    git = ["git", "-C", str(repo)]
    progress(f"fetching {repo.name}")
    if await run_cli(*git, *credential_args(cli), "fetch") is None:
        return False
    # Detached, since git checks out a branch in one worktree only.
    return await run_cli(*git, "switch", "--detach", "origin/HEAD") is not None


async def copy_to_clipboard(text: str) -> None:
    proc = await asyncio.create_subprocess_exec("pbcopy", stdin=asyncio.subprocess.PIPE)
    await proc.communicate(text.encode())


def tab_branch(repo: str, branch: str | None, worktree: Path) -> str:
    # A detached worktree's directory still names the branch it was made for.
    return branch or worktree.name.removeprefix(f"{repo}--")


# Needs "HTML titles", enabled by settings.py.
def tab_title(repo: str, worktree: Path) -> str:
    metadata = yaml_section(read_lines(worktree / CATALOG_INFO), "metadata")
    name = html.escape(yaml_value(metadata, "tab") or repo, quote=False)
    # The title is an interpolated string, where a backslash starts
    # interpolation; repo names can't contain it, `.metadata.tab` can.
    return name.replace("\\", "\\\\")


# Returns why the worktree's branch isn't in the remote default one, or None.
async def merge_to_default(
    clone: Path, worktree: Path, branch: str | None, cli: str | None
) -> str | None:
    if branch is None:
        return "detached HEAD, no branch to merge"
    changes = await count_uncommitted(worktree)
    if changes is None:
        return "unknown state, git failed"
    if changes:
        return f"{changes} uncommitted changes"
    git = ["git", "-C", str(clone)]
    auth = credential_args(cli)
    progress(f"fetching {clone.name}")
    if await run_cli(*git, *auth, "fetch") is None:
        return "fetch failed, see gm status"
    default = await run_cli(*git, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if default is None:
        return "no default branch, see gm status"
    default = default.strip()
    # E.g. merged by a pull request: removal is all that's left.
    if await git_succeeds(
        "-C", str(clone), "merge-base", "--is-ancestor", branch, default
    ):
        return None
    # The merge runs in the clone: it is detached and otherwise unused, while
    # the local default branch may be checked out in some worktree.
    if await run_cli(*git, "switch", "--detach", default) is None:
        return f"switch to {default} failed, see gm status"
    # Detached HEAD would make git say "into HEAD" in the default message.
    message = f"Merge branch '{branch}'"
    if await run_cli(*git, "merge", "-m", message, branch) is None:
        await git_succeeds("-C", str(clone), "merge", "--abort")
        return f"merge into {default} failed, see gm status"
    default_name = default.removeprefix("origin/")
    progress(f"pushing {branch} to {default_name}")
    target = f"HEAD:refs/heads/{default_name}"
    if await run_cli(*git, *auth, "push", "origin", target) is None:
        return "push failed, see gm status"
    return None


# All matches run, e.g. for a Python backend with a JS frontend.
INSTALL_COMMANDS = [
    ("uv.lock", "uv sync"),
    ("poetry.lock", "poetry install"),
    ("pnpm-lock.yaml", "pnpm i"),
    ("package-lock.json", "npm ci"),
    ("yarn.lock", "yarn install"),
    ("bun.lock", "bun install"),
]


def install_command(worktree: Path) -> str | None:
    commands = [cmd for name, cmd in INSTALL_COMMANDS if (worktree / name).exists()]
    return " && ".join(commands) or None


# iTerm restores tabs after a restart without `user.worktree`, but with
# their title and directory.
async def find_restored_tab(
    windows: list[iterm2.Window], worktree: Path, repo: str
) -> iterm2.Tab | None:
    wanted = tab_title(repo, worktree)
    for window in windows:
        for tab in window.tabs:
            if await tab.async_get_variable("user.worktree") is not None:
                continue
            title = await tab.async_get_variable("titleOverride") or ""
            if title != wanted:
                continue
            for session in tab.sessions:
                if await session.async_get_variable("path") == str(worktree):
                    return tab
    return None


def call_hammerspoon(command: str, **params) -> None:
    body = json.dumps({"command": command, **params}).encode()
    urllib.request.urlopen(HAMMERSPOON_URL, data=body, timeout=5).close()


async def main(connection):
    workflow.init("gm")
    app = await iterm2.async_get_app(connection)
    gh = find_cli("gh")
    glab = find_cli("glab")
    print(f"gh: {gh}, glab: {glab}")
    run_in_background(refresh_projects(gh, glab))

    def host_cli(host: str) -> str | None:
        if host in gh_hosts():
            return gh
        if host in glab_hosts():
            return glab
        return None

    async def find_tabs(worktree: Path) -> list[iterm2.Tab]:
        tabs = []
        for window in app.windows:
            for tab in window.tabs:
                if await tab.async_get_variable("user.worktree") == str(worktree):
                    tabs.append(tab)
        return tabs

    # Returns the top left session and the top right one; the splits are
    # shift-cmd-d and then cmd-d of the top session.
    async def create_tab(
        worktree: Path, repo: str, branch: str | None
    ) -> tuple[iterm2.Session, iterm2.Session] | None:
        profile = iterm2.LocalWriteOnlyProfile()
        profile.set_initial_directory_mode(
            iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_CUSTOM
        )
        profile.set_custom_directory(str(worktree))
        window = app.current_window
        if window is None:
            window = await iterm2.Window.async_create(
                connection, profile_customizations=profile
            )
            tab = window.current_tab if window else None
        else:
            tab = await window.async_create_tab(profile_customizations=profile)
        session = tab.current_session if tab else None
        if window is None or tab is None or session is None:
            return None
        await split_with_bottom_pane(
            window, tab, session, profile_customizations=profile
        )
        right = await split_with_right_pane(
            window, tab, session, profile_customizations=profile
        )
        await tab.async_set_title(tab_title(repo, worktree))
        # A tab variable rather than a session one, so splits share it.
        await tab.async_set_variable("user.worktree", str(worktree))
        # Shown as the tab subtitle; see "Subtitle" in settings.py.
        await tab.async_set_variable("user.branch", tab_branch(repo, branch, worktree))
        return session, right

    # GM never types into a tab it didn't just create: something may be
    # running there.
    async def open_tab(
        worktree: Path, repo: str, branch: str | None, command: str | None
    ):
        tabs = await find_tabs(worktree)
        if tabs:
            await tabs[0].async_activate()
        else:
            sessions = await create_tab(worktree, repo, branch)
            if sessions is None:
                report(f"failed to open a tab for {worktree}")
                return
            top, right = sessions
            # The shell reads it once started; no newline, so the user
            # reviews it and presses Enter.
            await top.async_send_text("claude")
            focused = top
            if command is not None:
                await right.async_send_text(command)
                focused = right
            # Selects the tab too; focus goes where the command to run first is.
            await focused.async_activate()
        # The launcher or Hammerspoon is frontmost at this point.
        await app.async_activate(ignoring_other_apps=True)

    # `prepare` runs in a just created worktree before its tab opens.
    async def new_worktree(
        project: str, branch: str, prepare: Callable[[Path], object] | None = None
    ):
        host, path = project.split("/", 1)
        cli = host_cli(host)
        repo = await ensure_clone(host, path, cli)
        if repo is None:
            return
        # Git allows one worktree per branch, so an existing one is reused
        # without a fetch, and its dependencies are presumably installed.
        worktree = await find_worktree(repo, branch)
        if worktree is not None:
            await open_tab(worktree, repo.name, branch, None)
        else:
            worktree = await create_worktree(repo, branch, cli)
            if worktree is None:
                return
            if prepare is not None:
                prepare(worktree)
            await open_tab(worktree, repo.name, branch, install_command(worktree))
        await finish_command()

    async def create_project(name: str, host: str):
        if not REPO_NAME.fullmatch(name):
            report(f"invalid repo name: {name}")
            return
        cli = host_cli(host)
        if cli is None:
            report(f"no CLI to create a repo on {host}")
            return
        progress(f"creating {name} on {host}")
        fetch: Callable[[str, str], Awaitable[int | None]]
        if cli == gh:
            path = await create_github_repo(cli, host, name)
            fetch = fetch_github
        else:
            path = await create_gitlab_repo(cli, host, name)
            fetch = fetch_gitlab
        if path is None:
            return
        # So that gm new lists it before the periodic refresh.
        run_in_background(fetch(cli, host))
        catalog_info = CATALOG_INFO_TEMPLATE.format(name=name)
        await new_worktree(
            f"{host}/{path}",
            CREATE_BRANCH,
            lambda worktree: (worktree / CATALOG_INFO).write_text(catalog_info),
        )

    async def fetch_project(url: str):
        parsed = parse_repo_url(url)
        if parsed is None:
            report(f"not a repo URL: {url}")
            return
        host, path, url = parsed
        existed = (CLONES_DIR / host / path).exists()
        cli = host_cli(host)
        repo = await ensure_clone(host, path, cli, url)
        if repo is None or existed and not await update_clone(repo, cli):
            return
        await copy_to_clipboard(str(repo))
        await finish_command(f"{'updated' if existed else 'cloned'}, copied {repo}")

    async def fetch_clone(project: str):
        # The path comes over RPC, so only clones in ~/git qualify.
        if project not in clone_projects():
            report(f"not a clone: {project}")
            return
        repo = CLONES_DIR / project
        # Before the update, so the path is at hand while it runs or fails.
        await copy_to_clipboard(str(repo))
        if not await update_clone(repo, host_cli(project.split("/", 1)[0])):
            return
        await finish_command(f"updated, copied {repo}")

    async def archive_project(project: str):
        host, path = project.split("/", 1)
        cli = host_cli(host)
        if cli is None:
            report(f"no CLI to archive on {host}")
            return
        progress(f"archiving {path}")
        fetch: Callable[[str, str], Awaitable[int | None]]
        if cli == gh:
            # Without --yes gh waits for a confirmation it can't read.
            args = [cli, "repo", "archive", f"{host}/{path}", "--yes"]
            fetch = fetch_github
        else:
            # `glab repo archive` downloads a tarball instead.
            endpoint = f"projects/{quote(path, safe='')}/archive"
            args = [cli, "api", "--hostname", host, "--method", "POST", endpoint]
            fetch = fetch_gitlab
        if await run_cli(*args) is None:
            return
        # So that the pickers stop listing it before the periodic refresh.
        run_in_background(fetch(cli, host))
        await finish_command()

    # urlopen() blocks and would stall the API connection.
    async def show_worktrees(command: str, **params):
        worktrees = await collect_worktrees()
        await asyncio.to_thread(
            call_hammerspoon, command, worktrees=worktrees, **params
        )

    async def show_merge():
        window = app.current_window
        tab = window.current_tab if window else None
        active = await tab.async_get_variable("user.worktree") if tab else None
        # Lua can't tell a JSON null from a missing key anyway.
        await show_worktrees("gm_merge", **({"active": active} if active else {}))

    async def remove_worktree(worktree: Path, force: bool):
        found = await locate_worktree(worktree)
        if found is None:
            report(f"not a removable worktree: {worktree}")
            return
        clone, branch = found
        if not force:
            host = clone.relative_to(CLONES_DIR).parts[0]
            reasons = await unsaved_work(clone, worktree, branch, host_cli(host))
            if reasons is not None:
                await asyncio.to_thread(
                    call_hammerspoon,
                    "gm_rm_confirm",
                    worktree=str(worktree),
                    reasons=reasons,
                )
                await finish_command("waiting for confirmation")
                return
        progress(f"removing {worktree.name}")
        # Before removal, while shells still report the directory as theirs.
        tabs = await find_tabs(worktree)
        if not tabs:
            restored = await find_restored_tab(app.windows, worktree, clone.name)
            tabs = [restored] if restored else []
        args = ["--force"] if force else []
        git = ["git", "-C", str(clone), "worktree", "remove", *args, str(worktree)]
        if await run_cli(*git) is None:
            return
        for tab in tabs:
            # Without force iTerm still asks if something runs there.
            await tab.async_close()
        await finish_command()

    @iterm2.RPC
    async def gm_new():
        # urlopen() blocks and would stall the API connection.
        run_in_background(asyncio.to_thread(call_hammerspoon, "gm_new"))

    # Called by hammerspoon/gm.lua with "<host>/<path>" of the picked project.
    @iterm2.RPC
    async def gm_new_done(project: str, branch: str):
        # Same name as the worktree directory.
        name = f"{Path(project).name}--{branch.replace('/', '-')}"
        run_command(f"gm NEW {name}", new_worktree(project, branch))

    # Called by wox/plugins/single-file/gm.py with the new repo's name and
    # one of the hosts from the cache.
    @iterm2.RPC
    async def gm_create(name: str, host: str):
        run_command(f"gm CREATE {name} on {host}", create_project(name, host))

    # Called by wox/plugins/single-file/gm.py with the URL as typed.
    @iterm2.RPC
    async def gm_fetch(url: str):
        parsed = parse_repo_url(url)
        run_command(
            f"gm FETCH {parsed[1] if parsed else url}", fetch_project(url), alert=True
        )

    async def show_clones():
        # Walking ~/git and urlopen() block the API connection.
        clones = await asyncio.to_thread(clone_projects)
        await asyncio.to_thread(call_hammerspoon, "gm_fetch", clones=clones)

    # Called by wox/plugins/single-file/gm.py for gm fetch without a URL.
    @iterm2.RPC
    async def gm_fetch_pick():
        run_in_background(show_clones())

    # Called by hammerspoon/gm.lua with "<host>/<path>" of the picked clone.
    @iterm2.RPC
    async def gm_fetch_done(clone: str):
        run_command(
            f"gm FETCH {clone.split('/', 1)[-1]}", fetch_clone(clone), alert=True
        )

    async def refresh_now():
        progress("refreshing projects")
        await finish_command(await fetch_projects(gh, glab))

    # Called by wox/plugins/single-file/gm.py; no UI, results land in the cache.
    @iterm2.RPC
    async def gm_refresh():
        run_command("gm REFRESH", refresh_now())

    @iterm2.RPC
    async def gm_archive():
        run_in_background(asyncio.to_thread(call_hammerspoon, "gm_archive"))

    # Called by hammerspoon/gm.lua with "<host>/<path>" of the picked project,
    # public ones after a confirmation.
    @iterm2.RPC
    async def gm_archive_done(project: str):
        run_command(f"gm ARCHIVE {project.split('/', 1)[1]}", archive_project(project))

    @iterm2.RPC
    async def gm_go():
        run_in_background(show_worktrees("gm_go"))

    async def go_worktree(worktree: Path):
        found = await locate_worktree(worktree)
        if found is None:
            report(f"not a worktree: {worktree}")
            return
        clone, branch = found
        restored = None
        if not await find_tabs(worktree):
            restored = await find_restored_tab(app.windows, worktree, clone.name)
        if restored is not None:
            await restored.async_activate()
            await app.async_activate(ignoring_other_apps=True)
        else:
            await open_tab(worktree, clone.name, branch, None)
        await finish_command()

    # Called by hammerspoon/gm.lua with the path of the picked worktree.
    @iterm2.RPC
    async def gm_go_done(worktree: str):
        run_command(f"gm GO {Path(worktree).name}", go_worktree(Path(worktree)))

    # Opens tabs as gm go does, without focusing each one in turn.
    async def sync_tabs():
        opened = 0
        for worktree in await collect_worktrees():
            path = Path(worktree["path"])
            repo = Path(worktree["project"]).name
            if await find_tabs(path) or await find_restored_tab(
                app.windows, path, repo
            ):
                continue
            if await create_tab(path, repo, worktree.get("branch")) is None:
                report(f"failed to open a tab for {path}")
                continue
            opened += 1
        if opened:
            await app.async_activate(ignoring_other_apps=True)
        await finish_command(f"{opened} tabs opened")

    # Called by wox/plugins/single-file/gm.py; no UI.
    @iterm2.RPC
    async def gm_sync():
        run_command("gm SYNC", sync_tabs())

    async def merge_worktree(worktree: Path):
        found = await locate_worktree(worktree)
        if found is None:
            report(f"not a mergeable worktree: {worktree}")
            return
        clone, branch = found
        host = clone.relative_to(CLONES_DIR).parts[0]
        reason = await merge_to_default(clone, worktree, branch, host_cli(host))
        if reason is not None:
            # A no-op if a reported git failure is the reason.
            fail_command(reason)
            await asyncio.to_thread(
                call_hammerspoon,
                "gm_merge_failed",
                worktree=str(worktree),
                reason=reason,
            )
            return
        # On the remote, so nothing is unsaved and no confirmation shows up. Removal
        # also logs the command's success.
        await remove_worktree(worktree, force=False)

    @iterm2.RPC
    async def gm_merge():
        run_in_background(show_merge())

    # Called by hammerspoon/gm.lua with the path of the picked worktree.
    @iterm2.RPC
    async def gm_merge_done(worktree: str):
        run_command(f"gm MERGE {Path(worktree).name}", merge_worktree(Path(worktree)))

    async def active_directory() -> Path | None:
        window = app.current_window
        tab = window.current_tab if window else None
        if tab is None:
            report("no active iTerm tab")
            return None
        # The shell of a GM tab may have left the worktree.
        directory = await tab.async_get_variable("user.worktree")
        if directory is None and tab.current_session is not None:
            directory = await tab.current_session.async_get_variable("path")
        if not directory:
            report("no directory in the active tab")
            return None
        return Path(directory)

    async def copy_request_url():
        directory = await active_directory()
        if directory is None:
            return
        found = await checkout_branch(directory)
        if found is None:
            return
        host, path, branch = found
        cli = host_cli(host)
        if cli is None:
            report(f"no CLI for {host}")
            return
        lookup = github_request_url if cli == gh else gitlab_request_url
        progress(f"looking up the request of {branch}")
        url = await lookup(cli, host, path, branch)
        if url is None:
            report(f"no merge request for {branch}")
            return
        await copy_to_clipboard(url)
        await finish_command(f"copied {url}")

    # Called by wox/plugins/single-file/gm.py; no UI.
    @iterm2.RPC
    async def gm_mr():
        run_command("gm MR", copy_request_url(), alert=True)

    async def copy_origin_url():
        directory = await active_directory()
        if directory is None:
            return
        origin = await checkout_origin(directory)
        if origin is None:
            return
        # Not the remote URL itself: it may be SSH or carry credentials.
        url = f"https://{origin[0]}/{origin[1]}"
        await copy_to_clipboard(url)
        await finish_command(f"copied {url}")

    # Called by wox/plugins/single-file/gm.py; no UI.
    @iterm2.RPC
    async def gm_origin():
        run_command("gm ORIGIN", copy_origin_url(), alert=True)

    @iterm2.RPC
    async def gm_rm():
        run_in_background(show_worktrees("gm_rm"))

    # Called by hammerspoon/gm.lua with the path of the picked worktree.
    @iterm2.RPC
    async def gm_rm_done(worktree: str):
        run_command(
            f"gm RM {Path(worktree).name}", remove_worktree(Path(worktree), force=False)
        )

    # Called by hammerspoon/gm.lua once removal with unsaved work is confirmed.
    @iterm2.RPC
    async def gm_rm_force(worktree: str):
        run_command(
            f"gm RM {Path(worktree).name}", remove_worktree(Path(worktree), force=True)
        )

    await gm_new.async_register(connection)
    await gm_new_done.async_register(connection)
    await gm_create.async_register(connection)
    await gm_fetch.async_register(connection)
    await gm_fetch_pick.async_register(connection)
    await gm_fetch_done.async_register(connection)
    await gm_refresh.async_register(connection)
    await gm_archive.async_register(connection)
    await gm_archive_done.async_register(connection)
    await gm_go.async_register(connection)
    await gm_go_done.async_register(connection)
    await gm_sync.async_register(connection)
    await gm_merge.async_register(connection)
    await gm_merge_done.async_register(connection)
    await gm_mr.async_register(connection)
    await gm_origin.async_register(connection)
    await gm_rm.async_register(connection)
    await gm_rm_done.async_register(connection)
    await gm_rm_force.async_register(connection)


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_forever(main)
