import ast
import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace

import gm
import pytest


# Written by the iTerm script; `gm create` reads the hosts from it.
@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "projects.json"
    path.write_text(json.dumps({"projects": [], "hosts": ["github.com"]}))
    monkeypatch.setattr(gm, "CACHE_PATH", path)
    return path


def test_commands_invoke_rpcs(run_query):
    names = ["new", "go", "sync", "rm", "merge", "mr", "origin", "archive"]
    for name in [*names, "refresh"]:
        _, invoked = run_query(gm, "gm", name)
        assert invoked == [f"gm_{name}()"], name


def test_create(run_query, cache):
    _, invoked = run_query(gm, "gm", "create", " my-repo ")
    assert invoked == ['gm_create(name: "my-repo", host: "github.com")']
    results, invoked = run_query(gm, "gm", "create", "bad name")
    assert invoked == []
    assert results[0].sub_title == "Invalid name"


def test_create_offers_each_host(run_query, cache):
    cache.write_text(json.dumps({"projects": [], "hosts": ["github.com", "x.org"]}))
    results, invoked = run_query(gm, "gm", "create", "r")
    assert [r.title for r in results] == [
        "gm create r on github.com",
        "gm create r on x.org",
    ]
    assert invoked == [
        'gm_create(name: "r", host: "github.com")',
        'gm_create(name: "r", host: "x.org")',
    ]


def test_create_without_hosts(run_query, cache):
    # A cache of an older iTerm script has no hosts.
    for text in [json.dumps({"projects": []}), json.dumps({"hosts": []})]:
        cache.write_text(text)
        results, invoked = run_query(gm, "gm", "create", "r")
        assert invoked == []
        assert [r.sub_title for r in results] == [
            "No hosts logged in to, try gm refresh"
        ]
    cache.unlink()
    results, invoked = run_query(gm, "gm", "create", "r")
    assert invoked == []


def test_fetch_escapes_url(run_query):
    _, invoked = run_query(gm, "gm", "fetch", 'https://x.org/a"\\b')
    assert invoked == ['gm_fetch(url: "https://x.org/a\\"\\\\b")']


def test_no_command_lists_commands(run_query):
    results, invoked = run_query(gm, "gm")
    assert [r.title for r in results] == [f"gm {name}" for name in gm.COMMANDS]
    selects = [r.title for r in results if r.actions[0].name == "Select"]
    assert selects == ["gm create", "gm status"]
    assert len(invoked) == len(results) - len(selects)


def test_typed_name_filters_commands(run_query):
    # Enter runs the first one, with no space after the name.
    results, invoked = run_query(gm, "gm", search="m")
    assert [r.title for r in results] == ["gm merge", "gm mr"]
    assert invoked == ["gm_merge()", "gm_mr()"]
    for search in ["fe", "fetch"]:
        results, invoked = run_query(gm, "gm", search=search)
        assert [r.title for r in results] == ["gm fetch"]
        assert invoked == ["gm_fetch_pick()"]
    assert run_query(gm, "gm", search="nope") == ([], [])


def test_create_and_status_complete_first(run_query):
    for search in ["cr", "create", "st", "status"]:
        results, invoked = run_query(gm, "gm", search=search)
        assert [r.actions[0].name for r in results] == ["Select"], search
        assert invoked == []


def test_observability_status():
    assert gm.observability_status(None) == [("Observability", "unavailable")]
    state = {
        "tasks": [
            {"id": "1", "source": "gm", "state": "running", "title": "gm GO a"},
            {"id": "2", "source": "sm", "state": "error", "finish_sec": 0},
            {"id": "3", "source": "gm", "state": "success", "finish_sec": 0},
        ],
        "notifications": [{"id": "n"}],
    }
    assert gm.observability_status(state) == [
        ("Observability", "1 running, 1 notifications"),
        ("Errors", "none"),
    ]
    # Tasks come newest first; one created by a late update has no title.
    state["tasks"] = [
        {"id": str(i), "source": "gm", "state": "error", "finish_sec": i, "text": "x"}
        for i in range(7, 0, -1)
    ]
    state["tasks"][0]["title"] = "gm MERGE a"
    rows = gm.observability_status(state)
    assert len(rows) == 1 + gm.ERROR_ROWS
    assert rows[1][1] == "gm MERGE a: x"
    assert rows[2][1] == "6: x"


def test_cache_status(tmp_path, monkeypatch):
    monkeypatch.setattr(gm, "CACHE_PATH", tmp_path / "missing.json")
    assert gm.cache_status() == {"Cache": "missing"}
    projects = [{"host": "github.com"}, {"host": "github.com"}, {"host": "x.org"}]
    gm.CACHE_PATH.write_text(json.dumps({"projects": projects}))
    assert gm.cache_status()["Projects"] == "github.com: 2, x.org: 1"


def test_create_needs_a_valid_name(run_query):
    results, invoked = run_query(gm, "gm", "create", "-x")
    assert invoked == []
    assert results[0].sub_title == "Invalid name"
    results, invoked = run_query(gm, "gm", "create", "")
    assert invoked == []
    assert results[0].sub_title == "Type a name"
    assert not results[0].actions


def test_fetch_without_url_picks_a_clone(run_query):
    results, invoked = run_query(gm, "gm", "fetch", "  ")
    assert invoked == ["gm_fetch_pick()"]
    assert results[0].title == "gm fetch"


def test_select_command_changes_query(run_query, monkeypatch):
    changed = []

    async def change_query(ctx, param) -> None:
        changed.append(param.query_text)

    monkeypatch.setattr(
        gm.plugin, "api", SimpleNamespace(change_query=change_query), raising=False
    )
    results, _ = run_query(gm, "gm")
    [create] = [r for r in results if r.title == "gm create"]
    asyncio.run(create.actions[0].action(None, None))
    assert changed == ["gm create "]


ITERM_GM = Path(__file__).parents[2] / "iterm" / "Scripts" / "AutoLaunch" / "gm.py"


# The expressions the plugin invokes pass the parameters the RPCs take.
def test_rpc_parameters(run_query):
    rpcs = {}
    for node in ast.walk(ast.parse(ITERM_GM.read_text())):
        if isinstance(node, ast.AsyncFunctionDef) and any(
            ast.unparse(d) == "iterm2.RPC" for d in node.decorator_list
        ):
            rpcs[node.name] = {arg.arg for arg in node.args.args}
    searches = {"create": "my-repo", "fetch": "github.com/a/b"}
    invoked = []
    for name in gm.COMMANDS:
        if name != "status":
            invoked += run_query(gm, "gm", name, searches.get(name, ""))[1]
    assert len(invoked) == len(gm.COMMANDS) - 1
    invoked += run_query(gm, "gm", "fetch")[1]
    for expression in invoked:
        name, _, args = expression.partition("(")
        assert rpcs[name] == set(re.findall(r'(\w+): "', args)), expression
