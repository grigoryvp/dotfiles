from pathlib import Path

import gm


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
