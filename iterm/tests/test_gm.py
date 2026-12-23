import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import gm
import pytest


def test_parse_repo_url():
    cases = {
        "git@github.com:Owner/repo.git": (
            "github.com",
            "Owner/repo",
            "git@github.com:Owner/repo.git",
        ),
        "https://github.com/owner/repo/tree/main/src?x=1": (
            "github.com",
            "owner/repo",
            "https://github.com/owner/repo",
        ),
        "gitlab.example.org/group/sub/repo/-/merge_requests/1": (
            "gitlab.example.org",
            "group/sub/repo",
            "https://gitlab.example.org/group/sub/repo",
        ),
        "ssh://git@gitlab.com/group/repo.git": (
            "gitlab.com",
            "group/repo",
            "ssh://git@gitlab.com/group/repo.git",
        ),
    }
    for url, expected in cases.items():
        assert gm.parse_repo_url(url) == expected, url
    for url in [
        "https://github.com/owner",
        "https://localhost/owner/repo",
        "https://github.com/owner/..",
        "ftp://github.com/owner/repo",
        "not a url",
    ]:
        assert gm.parse_repo_url(url) is None, url


GH_HOSTS = """\
github.com:
    user: someone
    git_protocol: https
'ghe.example.org:8443':
    user: someone
"""

GLAB_CONFIG = """\
# comment
git_protocol: ssh
hosts:
  gitlab.com:
    token: x
  gitlab.example.org:
    api_protocol: https
editor: vim
"""


def test_yaml_hosts():
    assert gm.yaml_mapping_keys(GH_HOSTS.splitlines()) == [
        "github.com",
        "ghe.example.org:8443",
    ]
    hosts = gm.yaml_section(GLAB_CONFIG.splitlines(), "hosts")
    assert gm.yaml_mapping_keys(hosts) == ["gitlab.com", "gitlab.example.org"]


def test_yaml_value():
    lines = [
        "name: plain # comment",
        "quoted: 'a # b'",
        'double: "x"',
        "empty:",
        "  nested: no",
    ]
    assert gm.yaml_value(lines, "name") == "plain"
    assert gm.yaml_value(lines, "quoted") == "a # b"
    assert gm.yaml_value(lines, "double") == "x"
    assert gm.yaml_value(lines, "empty") is None
    assert gm.yaml_value(lines, "nested") is None


def test_tab_title(tmp_path):
    assert gm.tab_title("repo", tmp_path) == "repo"
    (tmp_path / gm.CATALOG_INFO).write_text(
        "kind: Component\nmetadata:\n  name: repo\n  tab: <a\\b>\nspec: {}\n"
    )
    # HTML titles, and a backslash would start interpolation.
    assert gm.tab_title("repo", tmp_path) == "&lt;a\\\\b&gt;"


def test_tab_branch():
    worktree = Path("/w/repo--feature-x")
    assert gm.tab_branch("repo", "feature/x", worktree) == "feature/x"
    assert gm.tab_branch("repo", None, worktree) == "feature-x"


def test_install_command(tmp_path):
    assert gm.install_command(tmp_path) is None
    (tmp_path / "uv.lock").touch()
    (tmp_path / "pnpm-lock.yaml").touch()
    assert gm.install_command(tmp_path) == "uv sync && pnpm i"


def test_project_order():
    projects = [
        {"host": "gitlab.com", "path": "a", "own": True, "private": True},
        {"host": "example.org", "path": "b", "own": True, "private": True},
        {"host": "github.com", "path": "c", "own": True, "private": False},
        {"host": "github.com", "path": "d", "own": False, "private": True},
        {"host": "github.com", "path": "e", "own": True, "private": True},
    ]
    paths = [p["path"] for p in sorted(projects, key=gm.project_order)]
    assert paths == ["e", "a", "b", "c", "d"]


# Real git on repos in tmp dirs; see the git_env fixture.
def git(*args: str | Path) -> str:
    return subprocess.run(
        ["git", *map(str, args)], check=True, capture_output=True, text=True
    ).stdout.strip()


def git_ok(*args: str | Path) -> bool:
    result = subprocess.run(["git", *map(str, args)], check=False, capture_output=True)
    return result.returncode == 0


def commit(repo: Path, name: str, text: str = "x\n") -> str:
    (repo / name).write_text(text)
    git("-C", repo, "add", name)
    git("-C", repo, "commit", "-qm", name)
    return git("-C", repo, "rev-parse", "HEAD")


def logged(posts: list[dict]) -> list[str]:
    return [p["text"] for p in posts if p["command"] == "log"]


# A bare origin with main, a seed clone to push to it as someone else, and
# the clone GM made in CLONES_DIR; worktrees go to WORKTREES_DIR.
@pytest.fixture
def remote(tmp_path, git_env, monkeypatch) -> SimpleNamespace:
    tmp = tmp_path.resolve()
    origin = tmp / "origin.git"
    git("init", "-q", "--bare", origin)
    seed = tmp / "seed"
    git("clone", "-q", origin, seed)
    commit(seed, ".gitignore", "node_modules/\n")
    commit(seed, "README", "line\n")
    git("-C", seed, "push", "-q", "origin", "main")
    clones = tmp / "git"
    monkeypatch.setattr(gm, "CLONES_DIR", clones)
    docs = tmp / "docs"
    docs.mkdir()
    monkeypatch.setattr(gm, "WORKTREES_DIR", docs)
    clone = clones / "github.com" / "o" / "r"
    git("clone", "-q", origin, clone)
    return SimpleNamespace(origin=origin, seed=seed, clone=clone, docs=docs)


def add_worktree(remote: SimpleNamespace, name: str, branch: str | None) -> Path:
    path = remote.docs / name
    # Detached at the remote branch.
    git("-C", remote.clone, "worktree", "add", "-q", path, "origin/main")
    if branch is not None:
        git("-C", path, "switch", "-q", "--no-track", "-c", branch)
    return path


# Autouse: the background refresh of main() writes the cache too.
@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "sub" / "projects.json"
    monkeypatch.setattr(gm, "CACHE_PATH", path)
    return path


def cached(cache: Path) -> list[dict]:
    return json.loads(cache.read_text())["projects"]


def test_update_cache_creates_the_file_atomically(cache):
    gm.update_cache("github.com", [{"path": "o/a", "private": True, "own": True}])
    assert json.loads(cache.read_text()) == {
        "projects": [
            {"host": "github.com", "path": "o/a", "private": True, "own": True}
        ]
    }
    assert list(cache.parent.iterdir()) == [cache]


def test_update_cache_replaces_only_its_host(cache):
    cache.parent.mkdir()
    old = [
        {"host": "github.com", "path": "o/a", "private": True, "own": True},
        {"host": "gitlab.com", "path": "g/b", "private": True, "own": True},
        # An entry of an old cache, without the flags.
        {"host": "x.org", "path": "p"},
    ]
    cache.write_text(json.dumps({"projects": old}))
    gm.update_cache("github.com", [{"path": "o/c", "private": False, "own": True}])
    assert cached(cache) == [
        old[1],
        {"host": "github.com", "path": "o/c", "private": False, "own": True},
        old[2],
    ]
    gm.update_cache("gitlab.com", [])
    assert [p["host"] for p in cached(cache)] == ["github.com", "x.org"]


def test_update_hosts_keeps_projects(cache):
    gm.update_hosts(["x.org", "gitlab.com", "a.org", "github.com", "gitlab.com"])
    hosts = ["github.com", "gitlab.com", "a.org", "x.org"]
    assert json.loads(cache.read_text()) == {"projects": [], "hosts": hosts}
    gm.update_cache("github.com", [{"path": "o/a", "private": True, "own": True}])
    gm.update_hosts([])
    cache_data = json.loads(cache.read_text())
    assert cache_data["hosts"] == []
    assert [p["path"] for p in cache_data["projects"]] == ["o/a"]


# Answers `<cli> api --hostname <host> <endpoint> ...` for one host; None,
# a CLI failure, for anything else.
def stub_api(monkeypatch, host: str, answers: dict[str, str | None]) -> None:
    async def run_cli(*args: str, env=None) -> str | None:
        if args[1:4] != ("api", "--hostname", host):
            return None
        return answers.get(args[4].partition("?")[0])

    monkeypatch.setattr(gm, "run_cli", run_cli)


def test_fetch_github(cache, monkeypatch):
    repos = (
        '{"path":"me/a","private":true,"owner":"me"}\n'
        '{"path":"org/b","private":false,"owner":"org"}\n'
    )
    stub_api(monkeypatch, "github.com", {"user": "me\n", "user/repos": repos})
    assert asyncio.run(gm.fetch_github("gh", "github.com")) == 2
    assert cached(cache) == [
        {"host": "github.com", "path": "me/a", "private": True, "own": True},
        {"host": "github.com", "path": "org/b", "private": False, "own": False},
    ]


def test_fetch_github_failure_keeps_the_cache(cache, monkeypatch):
    gm.update_cache("github.com", [{"path": "o/a", "private": True, "own": True}])
    before = cache.read_text()
    for answers in [{"user": "me\n"}, {"user/repos": "{}\n"}]:
        stub_api(monkeypatch, "github.com", answers)
        assert asyncio.run(gm.fetch_github("gh", "github.com")) is None
        assert cache.read_text() == before
    gm.update_cache("x.org", [{"path": "o/x", "private": True, "own": True}])
    stub_api(monkeypatch, "github.com", {"user": "me\n", "user/repos": ""})
    assert asyncio.run(gm.fetch_github("gh", "github.com")) == 0
    assert [p["host"] for p in cached(cache)] == ["x.org"]


def test_fetch_gitlab(cache, monkeypatch):
    lines = [
        {
            "path_with_namespace": f"{ns}/{v}",
            "visibility": v,
            "namespace": {"full_path": ns},
        }
        for ns, v in [("me", "public"), ("group", "internal"), ("me", "private")]
    ]
    projects = "".join(json.dumps(line) + "\n" for line in lines)
    gm.update_cache("gitlab.com", [{"path": "g/old", "private": True, "own": True}])
    stub_api(
        monkeypatch,
        "gitlab.example.org",
        {"user": '{"username": "me"}', "projects": projects},
    )
    assert asyncio.run(gm.fetch_gitlab("glab", "gitlab.example.org")) == 3
    flags = {p["path"]: (p["private"], p["own"]) for p in cached(cache)}
    assert flags == {
        "g/old": (True, True),
        "me/public": (False, True),
        "group/internal": (True, False),
        "me/private": (True, True),
    }
    before = cache.read_text()
    stub_api(monkeypatch, "gitlab.example.org", {"projects": projects})
    assert asyncio.run(gm.fetch_gitlab("glab", "gitlab.example.org")) is None
    assert cache.read_text() == before


def test_create_github_repo(monkeypatch):
    calls = []

    async def run_cli(*args: str, env=None) -> str | None:
        calls.append((args, env))
        return "https://ghe.example.org/me/r\n"

    monkeypatch.setattr(gm, "run_cli", run_cli)
    assert asyncio.run(gm.create_github_repo("gh", "ghe.example.org", "r")) == "me/r"
    [(args, env)] = calls
    assert args == ("gh", "repo", "create", "r", "--private", "--add-readme")
    assert env == {"GH_HOST": "ghe.example.org"}


def test_create_gitlab_repo(monkeypatch):
    calls = []

    async def run_cli(*args: str, env=None) -> str | None:
        calls.append(args)
        return '{"path_with_namespace": "me/r", "visibility": "private"}'

    monkeypatch.setattr(gm, "run_cli", run_cli)
    path = asyncio.run(gm.create_gitlab_repo("glab", "gitlab.example.org", "r"))
    assert path == "me/r"
    assert calls == [
        (
            "glab",
            "api",
            "--hostname",
            "gitlab.example.org",
            "projects",
            "--method",
            "POST",
            "--raw-field",
            "path=r",
            "--raw-field",
            "visibility=private",
            "--field",
            "initialize_with_readme=true",
        )
    ]


def test_cli_config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "a"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "x"))
    assert gm.cli_config_dir("GH_CONFIG_DIR", "gh") == tmp_path / "a"
    monkeypatch.delenv("GH_CONFIG_DIR")
    monkeypatch.delenv("GLAB_CONFIG_DIR", raising=False)
    assert gm.cli_config_dir("GH_CONFIG_DIR", "gh") == tmp_path / "x" / "gh"
    assert gm.cli_config_dir("GLAB_CONFIG_DIR", "glab-cli") == (
        tmp_path / "x" / "glab-cli"
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert gm.cli_config_dir("GH_CONFIG_DIR", "gh") == tmp_path / ".config" / "gh"


@pytest.fixture
def cli_configs(tmp_path, monkeypatch) -> SimpleNamespace:
    dirs = SimpleNamespace(gh=tmp_path / "gh", glab=tmp_path / "glab")
    for env_var, path in [("GH_CONFIG_DIR", dirs.gh), ("GLAB_CONFIG_DIR", dirs.glab)]:
        path.mkdir()
        monkeypatch.setenv(env_var, str(path))
    return dirs


def test_cli_hosts(cli_configs):
    assert gm.gh_hosts() == []
    assert gm.glab_hosts() == []
    (cli_configs.gh / "hosts.yml").write_text(GH_HOSTS)
    (cli_configs.glab / "config.yml").write_text(GLAB_CONFIG)
    assert gm.gh_hosts() == ["github.com", "ghe.example.org:8443"]
    assert gm.glab_hosts() == ["gitlab.com", "gitlab.example.org"]


def test_has_token():
    assert asyncio.run(gm.has_token("/bin/sh", "-c", "echo tok"))
    # glab prints nothing and succeeds without a token.
    assert not asyncio.run(gm.has_token("/bin/sh", "-c", "true"))
    assert not asyncio.run(gm.has_token("/bin/sh", "-c", "echo tok; exit 1"))


def test_fetch_host():
    async def unreachable(cli: str, host: str) -> int | None:
        raise AssertionError("fetched without a token")

    def fetch_host(cli: str | None, script: str, fetch) -> tuple[str, bool]:
        return asyncio.run(gm.fetch_host("h", cli, ["-c", script], fetch))

    async def three(cli: str, host: str) -> int | None:
        return 3

    async def failed(cli: str, host: str) -> int | None:
        return None

    assert fetch_host(None, "echo t", unreachable) == ("h no CLI", False)
    assert fetch_host("/bin/sh", "true", unreachable) == ("h not authenticated", False)
    assert fetch_host("/bin/sh", "echo t", three) == ("h 3 projects", True)
    # A failed fetch, e.g. offline, doesn't mean the host has no token.
    assert fetch_host("/bin/sh", "echo t", failed) == ("h failed", True)


def test_fetch_projects(cache, cli_configs, monkeypatch, posts):
    assert asyncio.run(gm.fetch_projects(None, None)) == "no hosts logged in to"
    (cli_configs.gh / "hosts.yml").write_text("github.com:\n")
    (cli_configs.glab / "config.yml").write_text("hosts:\n  gitlab.com:\n")
    outcome = asyncio.run(gm.fetch_projects(None, None))
    assert outcome == "github.com no CLI, gitlab.com no CLI"
    assert json.loads(cache.read_text())["hosts"] == []

    async def none(cli: str, host: str) -> int | None:
        return 0

    monkeypatch.setattr(gm, "fetch_gitlab", none)
    # echo prints its arguments, so the token check passes.
    assert asyncio.run(gm.fetch_projects(None, "/bin/echo")) == (
        "github.com no CLI, gitlab.com 0 projects"
    )
    assert json.loads(cache.read_text())["hosts"] == ["gitlab.com"]

    async def broken(cli: str, host: str) -> int | None:
        raise RuntimeError("x")

    monkeypatch.setattr(gm, "fetch_github", broken)
    assert asyncio.run(gm.fetch_projects("/bin/echo", None)) == "gitlab.com no CLI"
    assert json.loads(cache.read_text())["hosts"] == []
    assert logged(posts) == ["fetch failed: RuntimeError('x')"]


def test_find_clones(tmp_path, monkeypatch):
    root = tmp_path / "git"
    # Enough names for the file system to list them out of order.
    names = ["z", "a", "m", "c", "b"]
    for clone in [*(f"github.com/o/{name}" for name in names), "gitlab.com/g/sub/r"]:
        (root / clone / ".git").mkdir(parents=True)
    (root / "github.com/o/a/nested/.git").mkdir(parents=True)
    (root / "github.com/plain/dir").mkdir(parents=True)
    expected = [root / "github.com/o" / name for name in sorted(names)]
    expected.append(root / "gitlab.com/g/sub/r")
    assert gm.find_clones(root) == expected
    assert gm.find_clones(tmp_path / "missing") == []
    # The default root is read when called, so tests can replace it.
    monkeypatch.setattr(gm, "CLONES_DIR", root / "github.com" / "plain")
    assert gm.find_clones() == []


def test_list_worktrees(remote, posts):
    feat = add_worktree(remote, "wt1", "feat/x")
    detached = add_worktree(remote, "my wt", None)
    assert sorted(asyncio.run(gm.list_worktrees(remote.clone))) == [
        (detached, None),
        (feat, "feat/x"),
    ]
    assert asyncio.run(gm.find_worktree(remote.clone, "feat/x")) == feat
    # The clone itself holds main, but it isn't a worktree to reuse.
    assert asyncio.run(gm.find_worktree(remote.clone, "main")) is None
    shutil.rmtree(feat)
    assert asyncio.run(gm.list_worktrees(remote.clone)) == [(detached, None)]
    # The prune freed the branch.
    git("-C", remote.clone, "worktree", "add", "-q", remote.docs / "other", "feat/x")
    assert asyncio.run(gm.list_worktrees(remote.docs)) == []
    assert logged(posts)[0].startswith("git failed: ")


def test_collect_and_locate_worktrees(remote, tmp_path):
    feat = add_worktree(remote, "r--feat", "feat")
    old = add_worktree(remote, "r--old", None)
    worktrees = asyncio.run(gm.collect_worktrees())
    assert sorted(worktrees, key=lambda w: w["path"]) == [
        {"path": str(feat), "project": "github.com/o/r", "branch": "feat"},
        {"path": str(old), "project": "github.com/o/r"},
    ]
    assert asyncio.run(gm.locate_worktree(feat)) == (remote.clone, "feat")
    assert asyncio.run(gm.locate_worktree(old)) == (remote.clone, None)
    assert asyncio.run(gm.locate_worktree(remote.clone)) is None
    assert asyncio.run(gm.locate_worktree(tmp_path / "r--feat")) is None
    outside = remote.docs / "seed--x"
    git("-C", remote.seed, "worktree", "add", "-q", "-b", "x", outside)
    assert asyncio.run(gm.locate_worktree(outside)) is None


def test_create_worktree_new_branch(remote):
    pushed = commit(remote.seed, "late")
    git("-C", remote.seed, "push", "-q", "origin", "main")
    worktree = asyncio.run(gm.create_worktree(remote.clone, "feat/x", None))
    assert worktree == remote.docs / "r--feat-x"
    # Fetched first, and not tracking main, which `git push` would target.
    assert git("-C", worktree, "rev-parse", "HEAD") == pushed
    assert not git_ok("-C", remote.clone, "config", "branch.feat/x.merge")
    assert git("-C", worktree, "branch", "--show-current") == "feat/x"
    assert not git_ok("-C", remote.clone, "symbolic-ref", "-q", "HEAD")


def test_create_worktree_existing_branches(remote):
    git("-C", remote.seed, "push", "-q", "origin", "main:remote-b")
    git("-C", remote.clone, "switch", "-q", "-c", "local-b")
    local = commit(remote.clone, "local")
    git("-C", remote.clone, "switch", "-q", "main")
    tracking = asyncio.run(gm.create_worktree(remote.clone, "remote-b", None))
    assert tracking is not None
    assert git("-C", tracking, "branch", "--show-current") == "remote-b"
    merge = git("-C", remote.clone, "config", "branch.remote-b.merge")
    assert merge == "refs/heads/remote-b"
    worktree = asyncio.run(gm.create_worktree(remote.clone, "local-b", None))
    assert worktree is not None
    assert git("-C", worktree, "rev-parse", "HEAD") == local
    assert git("-C", worktree, "branch", "--show-current") == "local-b"


def test_create_worktree_refuses(remote, posts):
    for branch in ["-x", "a..b"]:
        assert asyncio.run(gm.create_worktree(remote.clone, branch, None)) is None
        assert f"invalid branch name: {branch}" in logged(posts)
    assert list(remote.docs.iterdir()) == []
    taken = remote.docs / "r--b"
    taken.mkdir()
    (taken / "file").touch()
    assert asyncio.run(gm.create_worktree(remote.clone, "b", None)) is None
    assert "already exists" in logged(posts)[-1]


def test_create_worktree_resolves_the_path(remote, tmp_path, monkeypatch):
    real = tmp_path.resolve() / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    monkeypatch.setattr(gm, "WORKTREES_DIR", tmp_path / "link")
    worktree = asyncio.run(gm.create_worktree(remote.clone, "b", None))
    assert worktree == real / "r--b"
    assert asyncio.run(gm.list_worktrees(remote.clone)) == [(worktree, "b")]


def unsaved(remote: SimpleNamespace, worktree: Path, branch: str | None, cli=None):
    return asyncio.run(gm.unsaved_work(remote.clone, worktree, branch, cli))


def test_unsaved_work(remote, posts):
    worktree = add_worktree(remote, "wt", "feat")
    assert unsaved(remote, worktree, "feat") is None
    (worktree / "node_modules").mkdir()
    (worktree / "node_modules" / "x").touch()
    assert unsaved(remote, worktree, "feat") is None
    (worktree / "untracked").touch()
    (worktree / "README").write_text("changed\n")
    assert unsaved(remote, worktree, "feat") == "2 uncommitted changes"
    git("-C", worktree, "checkout", "README")
    commit(worktree, "local")
    assert unsaved(remote, worktree, "feat") == (
        "1 uncommitted changes, 1 unpushed commits"
    )
    (worktree / "untracked").unlink()
    assert unsaved(remote, worktree, "feat") == "1 unpushed commits"
    git("-C", worktree, "push", "-q", "origin", "feat")
    assert unsaved(remote, worktree, "feat") is None
    shutil.rmtree(worktree)
    assert unsaved(remote, worktree, "feat") == "unknown state, git failed"


# Merged requests looked up by host: only the right one knows HEAD.
def stub_merged(monkeypatch, host: str, path: str, merged: set[str] | None) -> None:
    def lookup(for_host: str):
        async def merged_commits(cli, host, path_, branch) -> set[str] | None:
            return merged if (host, path_) == (for_host, path) else set()

        return merged_commits

    monkeypatch.setattr(gm, "github_merged_commits", lookup("github.com"))
    monkeypatch.setattr(gm, "gitlab_merged_commits", lookup("gitlab.com"))


def test_unsaved_work_merged_request(remote, cli_configs, monkeypatch):
    (cli_configs.gh / "hosts.yml").write_text("github.com:\n")
    worktree = add_worktree(remote, "wt", "feat")
    head = commit(worktree, "local")
    stub_merged(monkeypatch, "github.com", "o/r", {head})
    assert unsaved(remote, worktree, "feat", "gh") is None
    # Not looked up without a branch or a CLI.
    assert unsaved(remote, worktree, None, "gh") == "1 unpushed commits"
    assert unsaved(remote, worktree, "feat", None) == "1 unpushed commits"
    stub_merged(monkeypatch, "github.com", "o/r", {"other"})
    assert unsaved(remote, worktree, "feat", "gh") == "1 unpushed commits"
    stub_merged(monkeypatch, "github.com", "o/r", None)
    assert unsaved(remote, worktree, "feat", "gh") == "1 unpushed commits"
    # A host gh isn't logged in to is GitLab's.
    gitlab = gm.CLONES_DIR / "gitlab.com" / "g" / "r"
    git("clone", "-q", remote.origin, gitlab)
    gitlab_worktree = remote.docs / "glwt"
    git("-C", gitlab, "worktree", "add", "-q", "-b", "feat", gitlab_worktree)
    head = commit(gitlab_worktree, "local")
    stub_merged(monkeypatch, "gitlab.com", "g/r", {head})
    result = asyncio.run(gm.unsaved_work(gitlab, gitlab_worktree, "feat", "glab"))
    assert result is None


def test_gitlab_merged_commits(monkeypatch):
    project = "projects/group%2Fsub%2Fr/merge_requests"
    answers: dict[str, str | None] = {
        f"{project}?state=merged&source_branch=feat%2Fx&per_page=100": (
            '[{"iid": 1}, {"iid": 2}]'
        ),
        f"{project}/1/commits?per_page=100": '{"id": "a"}\n',
        f"{project}/2/commits?per_page=100": '{"id": "b"}\n{"id": "c"}\n',
    }

    async def run_cli(*args: str, env=None) -> str | None:
        if args[1:4] != ("api", "--hostname", "gl.org"):
            return None
        return answers.get(args[4])

    monkeypatch.setattr(gm, "run_cli", run_cli)

    def merged() -> set[str] | None:
        return asyncio.run(
            gm.gitlab_merged_commits("glab", "gl.org", "group/sub/r", "feat/x")
        )

    assert merged() == {"a", "b", "c"}
    answers[f"{project}/2/commits?per_page=100"] = None
    assert merged() is None
    answers[f"{project}?state=merged&source_branch=feat%2Fx&per_page=100"] = "[]"
    assert merged() == set()


def origin_main(remote: SimpleNamespace) -> str:
    return git("-C", remote.origin, "rev-parse", "main")


def merge(remote: SimpleNamespace, worktree: Path, branch: str | None) -> str | None:
    return asyncio.run(gm.merge_to_default(remote.clone, worktree, branch, None))


def test_merge_to_default_refuses(remote, posts):
    worktree = add_worktree(remote, "wt", "feat")
    before = origin_main(remote)
    assert merge(remote, worktree, None) == "detached HEAD, no branch to merge"
    commit(worktree, "own")
    (worktree / "untracked").touch()
    assert merge(remote, worktree, "feat") == "1 uncommitted changes"
    (worktree / "untracked").unlink()
    # Already in the default branch: nothing to merge.
    assert merge(remote, add_worktree(remote, "wt2", "done"), "done") is None
    assert origin_main(remote) == before
    git("-C", remote.clone, "remote", "set-head", "origin", "-d")
    # Otherwise fetch recreates origin/HEAD.
    git("-C", remote.clone, "config", "remote.origin.followRemoteHEAD", "never")
    assert merge(remote, worktree, "feat") == "no default branch, see gm status"
    git("-C", remote.clone, "remote", "set-url", "origin", remote.docs / "missing")
    assert merge(remote, worktree, "feat") == "fetch failed, see gm status"
    assert origin_main(remote) == before


def test_merge_to_default_fast_forward(remote):
    worktree = add_worktree(remote, "wt", "feat")
    own = commit(worktree, "own")
    assert merge(remote, worktree, "feat") is None
    assert origin_main(remote) == own


def test_merge_to_default_merges(remote):
    worktree = add_worktree(remote, "wt", "feat")
    own = commit(worktree, "own")
    commit(remote.seed, "other")
    git("-C", remote.seed, "push", "-q", "origin", "main")
    local_main = git("-C", remote.clone, "rev-parse", "main")
    assert merge(remote, worktree, "feat") is None
    parents, subject = git(
        "-C", remote.origin, "log", "-1", "--format=%P%n%s", "main"
    ).splitlines()
    assert len(parents.split()) == 2
    assert subject == "Merge branch 'feat'"
    assert git_ok("-C", remote.origin, "merge-base", "--is-ancestor", own, "main")
    assert git("-C", remote.clone, "rev-parse", "main") == local_main
    # So gm merge removes it without a confirmation.
    assert unsaved(remote, worktree, "feat") is None


def test_merge_to_default_conflict(remote, posts):
    worktree = add_worktree(remote, "wt", "feat")
    commit(worktree, "README", "ours\n")
    theirs = commit(remote.seed, "README", "theirs\n")
    git("-C", remote.seed, "push", "-q", "origin", "main")
    assert merge(remote, worktree, "feat") == (
        "merge into origin/main failed, see gm status"
    )
    assert not git_ok("-C", remote.clone, "rev-parse", "-q", "--verify", "MERGE_HEAD")
    assert origin_main(remote) == theirs
    # git merge prints conflicts to stdout.
    assert "CONFLICT" in logged(posts)[-1]


def test_ensure_clone(remote, posts):
    existing = gm.CLONES_DIR / "h.org" / "o" / "r"
    existing.mkdir(parents=True)
    assert asyncio.run(gm.ensure_clone("h.org", "o/r", None)) == existing
    assert list(existing.iterdir()) == []
    url = str(remote.origin)
    clone = asyncio.run(gm.ensure_clone("example.org", "o/r", None, url))
    assert clone == gm.CLONES_DIR / "example.org" / "o" / "r"
    assert git("-C", clone, "rev-parse", "HEAD") == origin_main(remote)
    assert asyncio.run(gm.ensure_clone("example.org", "o/x", None)) is None
    assert logged(posts)[-1] == "no CLI to clone from example.org"


# `repo clone` has no --hostname, so the host goes in the environment.
def test_ensure_clone_with_cli(tmp_path, monkeypatch, posts):
    monkeypatch.setattr(gm, "CLONES_DIR", tmp_path / "git")
    monkeypatch.delenv("GH_HOST", raising=False)
    monkeypatch.delenv("GITLAB_HOST", raising=False)
    cli = tmp_path / "cli"
    cli.write_text(
        "#!/bin/sh\n"
        'mkdir -p "$4" && printf "%s %s %s %s" "$1$2" "$3" "$GH_HOST" "$GITLAB_HOST"'
        ' > "$4/args"\n'
    )
    cli.chmod(0o755)
    clone = asyncio.run(gm.ensure_clone("ghe.example.org", "o/r", str(cli)))
    assert clone == tmp_path / "git" / "ghe.example.org" / "o" / "r"
    assert (clone / "args").read_text() == (
        "repoclone o/r ghe.example.org ghe.example.org"
    )
    cli.write_text("#!/bin/sh\necho nope >&2\nexit 1\n")
    assert asyncio.run(gm.ensure_clone("ghe.example.org", "o/x", str(cli))) is None
    assert logged(posts)[-1] == "cli failed: nope"


def test_update_clone(remote, posts):
    (remote.clone / "untracked").touch()
    assert asyncio.run(gm.update_clone(remote.clone, None)) is False
    assert logged(posts)[-1] == f"1 uncommitted changes in {remote.clone}"
    (remote.clone / "untracked").unlink()
    pushed = commit(remote.seed, "late")
    git("-C", remote.seed, "push", "-q", "origin", "main")
    assert asyncio.run(gm.update_clone(remote.clone, None)) is True
    assert git("-C", remote.clone, "rev-parse", "HEAD") == pushed
    assert not git_ok("-C", remote.clone, "symbolic-ref", "-q", "HEAD")


# gm create writes the template, the tab title reads it back.
def test_catalog_info_template(tmp_path):
    for name in ["my.repo_1", "_x", "1-2", "a.b-c"]:
        assert gm.REPO_NAME.fullmatch(name)
        text = gm.CATALOG_INFO_TEMPLATE.format(name=name)
        (tmp_path / gm.CATALOG_INFO).write_text(text)
        assert gm.tab_title("other", tmp_path) == name
        metadata = gm.yaml_section(text.splitlines(), "metadata")
        assert gm.yaml_value(metadata, "name") == name


def test_parse_repo_url_edge_cases():
    cases = {
        "git@GitHub.com:o/r.git": ("github.com", "o/r", "git@GitHub.com:o/r.git"),
        "http://gitlab.example.org/g/r/": (
            "gitlab.example.org",
            "g/r",
            "http://gitlab.example.org/g/r",
        ),
        "https://gitlab.com/g/sub/r.git": (
            "gitlab.com",
            "g/sub/r",
            "https://gitlab.com/g/sub/r",
        ),
        "git://example.org/o/r.git": (
            "example.org",
            "o/r",
            "git://example.org/o/r.git",
        ),
    }
    for url, expected in cases.items():
        assert gm.parse_repo_url(url) == expected, url
    for url in ["https://github.com/o/.", "https://github.com/-o/r"]:
        assert gm.parse_repo_url(url) is None, url


# Stand-ins for the iTerm API objects GM reads and changes.
class FakeSession:
    def __init__(self, path: str):
        self.path = path
        self.typed: list[str] = []
        self.active = False

    async def async_get_variable(self, name: str) -> str | None:
        return self.path if name == "path" else None

    async def async_send_text(self, text: str) -> None:
        self.typed.append(text)

    async def async_activate(self) -> None:
        self.active = True


class FakeTab:
    def __init__(self, title: str | None, paths: list[str], worktree=None):
        self.variables = {"titleOverride": title, "user.worktree": worktree}
        self.sessions = [FakeSession(path) for path in paths]
        self.current_session = self.sessions[0] if self.sessions else None
        self.active = False

    async def async_get_variable(self, name: str) -> str | None:
        return self.variables.get(name)

    async def async_set_variable(self, name: str, value: str) -> None:
        self.variables[name] = value

    async def async_set_title(self, title: str) -> None:
        self.variables["titleOverride"] = title

    async def async_activate(self) -> None:
        self.active = True


def restored_tab(windows: list, worktree: Path, repo: str = "repo"):
    return asyncio.run(gm.find_restored_tab(windows, worktree, repo))


def test_find_restored_tab(tmp_path):
    worktree = tmp_path / "repo--x"
    path = str(worktree)
    linked = FakeTab("repo", [path], worktree="/elsewhere")
    other_title = FakeTab("other", [path])
    untitled = FakeTab(None, [path])
    other_dir = FakeTab("repo", ["/elsewhere"])
    restored = FakeTab("repo", ["/elsewhere", path])
    second = FakeTab("repo", [path])
    windows = [
        SimpleNamespace(tabs=[linked, other_title]),
        SimpleNamespace(tabs=[untitled, other_dir, restored, second]),
    ]
    assert restored_tab(windows, worktree) is restored
    assert restored_tab(windows[:1], worktree) is None
    assert restored_tab([SimpleNamespace(tabs=[untitled, other_dir])], worktree) is None


def test_find_restored_tab_with_catalog_title(tmp_path):
    (tmp_path / gm.CATALOG_INFO).write_text("metadata:\n  tab: <x>\n")
    raw = FakeTab("<x>", [str(tmp_path)])
    escaped = FakeTab("&lt;x&gt;", [str(tmp_path)])
    assert restored_tab([SimpleNamespace(tabs=[raw, escaped])], tmp_path) is escaped


class FakeWindow:
    def __init__(self, tabs: list[FakeTab]):
        self.tabs = tabs
        self.current_tab = tabs[0] if tabs else None

    async def async_create_tab(self, profile_customizations=None) -> FakeTab:
        directory = profile_customizations.values["Custom Directory"]
        tab = FakeTab(None, [directory])
        self.tabs.append(tab)
        return tab


# Runs main() against fake iTerm objects, calls one RPC and returns the
# finished command's task_finish.
def run_rpc(
    monkeypatch,
    posts,
    windows: list[FakeWindow],
    rpc: str,
    clis: dict[str, str] | None = None,
    **kwargs,
):
    rpcs = {}

    class Registered:
        def __init__(self, fn):
            rpcs[fn.__name__] = fn

        async def async_register(self, connection) -> None:
            pass

    app = SimpleNamespace(windows=windows, current_window=windows[0])

    async def activate(**kwargs) -> None:
        pass

    app.async_activate = activate

    async def get_app(connection):
        return app

    async def split(window, tab, session, profile_customizations=None):
        pane = FakeSession(session.path)
        tab.sessions.append(pane)
        return pane

    monkeypatch.setattr(gm.iterm2, "RPC", Registered)
    monkeypatch.setattr(gm.iterm2, "async_get_app", get_app)
    monkeypatch.setattr(gm, "split_with_bottom_pane", split)
    monkeypatch.setattr(gm, "split_with_right_pane", split)
    monkeypatch.setattr(gm, "find_cli", lambda name: (clis or {}).get(name))
    # main() sets them; restored for the other tests.
    monkeypatch.setattr(gm.workflow, "_queue", None)
    monkeypatch.setattr(gm.workflow, "_source", "iterm")

    async def main() -> dict:
        await gm.main(None)
        await rpcs[rpc](**kwargs)
        while not (done := [p for p in posts if p["command"] == "task_finish"]):
            await asyncio.sleep(0.01)
        return done[0]

    return asyncio.run(asyncio.wait_for(main(), 30))


@pytest.fixture
def worktrees(remote, cli_configs) -> SimpleNamespace:
    return SimpleNamespace(
        linked=add_worktree(remote, "r--linked", "linked"),
        restored=add_worktree(remote, "r--restored", "restored"),
        missing=add_worktree(remote, "r--missing", None),
    )


def iterm_tabs(worktrees: SimpleNamespace) -> list[FakeTab]:
    return [
        FakeTab("r", [str(worktrees.linked)], worktree=str(worktrees.linked)),
        # As iTerm restores it after a restart.
        FakeTab("r", [str(worktrees.restored)]),
    ]


def test_sync_skips_restored_tabs(worktrees, monkeypatch, posts):
    window = FakeWindow(iterm_tabs(worktrees))
    finish = run_rpc(monkeypatch, posts, [window], "gm_sync")
    assert (finish["ok"], finish["text"]) == (True, "1 tabs opened")
    opened = window.tabs[2:]
    assert [t.variables["user.worktree"] for t in opened] == [str(worktrees.missing)]
    assert opened[0].variables["titleOverride"] == "r"
    assert opened[0].variables["user.branch"] == "missing"
    # Bottom and right panes, nothing typed: sync isn't gm new.
    assert len(opened[0].sessions) == 3
    assert not any(s.typed for s in opened[0].sessions)


def test_go_activates_restored_tab(worktrees, monkeypatch, posts):
    window = FakeWindow(iterm_tabs(worktrees))
    restored = window.tabs[1]
    path = str(worktrees.restored)
    finish = run_rpc(monkeypatch, posts, [window], "gm_go_done", worktree=path)
    assert finish["ok"] is True
    assert restored.active
    assert len(window.tabs) == 2


def test_clone_projects(remote):
    (gm.CLONES_DIR / "x.org" / "g" / "s" / "r" / ".git").mkdir(parents=True)
    assert gm.clone_projects() == ["github.com/o/r", "x.org/g/s/r"]


@pytest.fixture
def clipboard(monkeypatch) -> list[str]:
    copied: list[str] = []

    async def copy(text: str) -> None:
        copied.append(text)

    monkeypatch.setattr(gm, "copy_to_clipboard", copy)
    return copied


def test_fetch_done_updates_the_clone(
    remote, cli_configs, clipboard, monkeypatch, posts
):
    pushed = commit(remote.seed, "late")
    git("-C", remote.seed, "push", "-q", "origin", "main")
    window = FakeWindow([])
    finish = run_rpc(
        monkeypatch, posts, [window], "gm_fetch_done", clone="github.com/o/r"
    )
    text = f"updated, copied {remote.clone}"
    assert (finish["ok"], finish["text"]) == (True, text)
    assert git("-C", remote.clone, "rev-parse", "HEAD") == pushed
    assert clipboard == [str(remote.clone)]
    alerts = [p["text"] for p in posts if p["command"] == "alert"]
    assert alerts == [f"gm FETCH o/r: {text}"]


def test_fetch_done_copies_before_update(
    remote, cli_configs, clipboard, monkeypatch, posts
):
    (remote.clone / "dirty").write_text("x")
    window = FakeWindow([])
    finish = run_rpc(
        monkeypatch, posts, [window], "gm_fetch_done", clone="github.com/o/r"
    )
    assert finish["ok"] is False
    assert clipboard == [str(remote.clone)]


def test_fetch_done_refuses_other_paths(
    remote, cli_configs, clipboard, monkeypatch, posts
):
    window = FakeWindow([])
    for clone in ["github.com/o", "github.com/o/r/../r", str(remote.clone)]:
        posts.clear()
        finish = run_rpc(monkeypatch, posts, [window], "gm_fetch_done", clone=clone)
        assert finish["ok"] is False, clone
        assert logged(posts)[-1].endswith(f": not a clone: {clone}")
        alerts = [p["text"] for p in posts if p["command"] == "alert"]
        assert alerts == [f"gm FETCH {clone.split('/', 1)[-1]}: not a clone: {clone}"]
    assert clipboard == []


def test_pick_request():
    requests = [
        {"state": "MERGED", "url": "u1"},
        {"state": "OPEN", "url": "u2"},
        {"state": "OPEN", "url": "u3"},
    ]
    assert gm.pick_request(requests, "OPEN", "url") == "u2"
    assert gm.pick_request(requests[:1], "OPEN", "url") == "u1"
    assert gm.pick_request([], "OPEN", "url") is None


def test_gitlab_request_url(monkeypatch):
    endpoint = "projects/g%2Fsub%2Fr/merge_requests?source_branch=feat%2Fx&per_page=100"
    answers: dict[str, str | None] = {
        endpoint: '[{"state": "closed", "web_url": "u1"},'
        ' {"state": "opened", "web_url": "u2"}]'
    }

    async def run_cli(*args: str, env=None) -> str | None:
        assert args[:4] == ("glab", "api", "--hostname", "gl.org")
        return answers[args[4]]

    monkeypatch.setattr(gm, "run_cli", run_cli)

    def url() -> str | None:
        return asyncio.run(gm.gitlab_request_url("glab", "gl.org", "g/sub/r", "feat/x"))

    assert url() == "u2"
    answers[endpoint] = "[]"
    assert url() is None
    answers[endpoint] = None
    assert url() is None


# GM worktrees and any other checkout alike, with gh's requests stubbed.
@pytest.fixture
def requests(remote, cli_configs, monkeypatch) -> dict[str, str]:
    (cli_configs.gh / "hosts.yml").write_text("github.com:\n")
    git("-C", remote.clone, "remote", "set-url", "origin", "git@github.com:o/r.git")
    urls: dict[str, str] = {}

    async def lookup(gh: str, host: str, path: str, branch: str) -> str | None:
        assert (gh, host, path) == ("/gh", "github.com", "o/r")
        return urls.get(branch)

    monkeypatch.setattr(gm, "github_request_url", lookup)
    return urls


def copy_mr(monkeypatch, posts, tab: FakeTab) -> dict:
    window = FakeWindow([tab])
    return run_rpc(monkeypatch, posts, [window], "gm_mr", clis={"gh": "/gh"})


def test_mr_copies_the_url(remote, requests, clipboard, monkeypatch, posts):
    feat = add_worktree(remote, "r--feat", "feat")
    other = add_worktree(remote, "r--other", "other")
    requests.update(feat="https://github.com/o/r/pull/1", other="unexpected")
    # The tab's worktree wins over where its shell went.
    tab = FakeTab("r", [str(other)], worktree=str(feat))
    finish = copy_mr(monkeypatch, posts, tab)
    url = "https://github.com/o/r/pull/1"
    assert (finish["ok"], finish["text"]) == (True, f"copied {url}")
    assert clipboard == [url]
    alerts = [p["text"] for p in posts if p["command"] == "alert"]
    assert alerts == [f"gm MR: copied {url}"]
    # A tab GM didn't open, in a repo that isn't a worktree.
    posts.clear()
    requests["main"] = "https://github.com/o/r/pull/2"
    finish = copy_mr(monkeypatch, posts, FakeTab(None, [str(remote.clone)]))
    assert finish["ok"] is True
    assert clipboard[-1] == "https://github.com/o/r/pull/2"


def test_mr_failures(remote, requests, clipboard, monkeypatch, posts):
    def failure(tab: FakeTab) -> str:
        posts.clear()
        finish = copy_mr(monkeypatch, posts, tab)
        assert finish["ok"] is False
        alerts = [p["text"] for p in posts if p["command"] == "alert"]
        assert alerts == [f"gm MR: {finish['text']}"]
        return finish["text"]

    feat = add_worktree(remote, "r--feat", "feat")
    assert failure(FakeTab("r", [str(feat)])) == "no merge request for feat"
    detached = add_worktree(remote, "r--old", None)
    assert failure(FakeTab("r", [str(detached)])) == f"detached HEAD in {detached}"
    assert failure(FakeTab("r", [str(remote.docs)])).startswith("git failed: ")
    assert failure(FakeTab("r", [])) == "no directory in the active tab"
    git("-C", remote.clone, "remote", "set-url", "origin", "git@gl.org:g/r.git")
    assert failure(FakeTab("r", [str(feat)])) == "no CLI for gl.org"
    assert clipboard == []


def copy_origin(monkeypatch, posts, tab: FakeTab) -> dict:
    return run_rpc(monkeypatch, posts, [FakeWindow([tab])], "gm_origin")


def test_origin_copies_the_url(remote, clipboard, monkeypatch, posts):
    detached = add_worktree(remote, "r--old", None)
    for origin in ["git@gl.org:g/sub/r.git", "https://user:token@gl.org/g/sub/r"]:
        git("-C", remote.clone, "remote", "set-url", "origin", origin)
        posts.clear()
        finish = copy_origin(monkeypatch, posts, FakeTab("r", [str(detached)]))
        url = "https://gl.org/g/sub/r"
        assert (finish["ok"], finish["text"]) == (True, f"copied {url}")
        assert clipboard[-1] == url
        alerts = [p["text"] for p in posts if p["command"] == "alert"]
        assert alerts == [f"gm ORIGIN: copied {url}"]


def test_origin_failures(remote, clipboard, monkeypatch, posts):
    def failure(tab: FakeTab) -> str:
        posts.clear()
        finish = copy_origin(monkeypatch, posts, tab)
        assert finish["ok"] is False
        return finish["text"]

    assert failure(FakeTab("r", [])) == "no directory in the active tab"
    assert failure(FakeTab("r", [str(remote.docs)])).startswith("git failed: ")
    git("-C", remote.clone, "remote", "set-url", "origin", "/local/r")
    assert failure(FakeTab("r", [str(remote.clone)])) == "not a repo URL: /local/r"
    assert clipboard == []
