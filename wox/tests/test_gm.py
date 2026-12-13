import json

import gm


def test_commands_invoke_rpcs(run_query):
    for name in ["new", "go", "sync", "rm", "merge", "archive", "refresh"]:
        _, invoked = run_query(gm, "gm", name)
        assert invoked == [f"gm_{name}()"], name


def test_create(run_query):
    _, invoked = run_query(gm, "gm", "create", " my-repo ")
    assert invoked == ['gm_create(name: "my-repo")']
    results, invoked = run_query(gm, "gm", "create", "bad name")
    assert invoked == []
    assert results[0].sub_title == "Invalid name"


def test_fetch_escapes_url(run_query):
    _, invoked = run_query(gm, "gm", "fetch", 'https://x.org/a"\\b')
    assert invoked == ['gm_fetch(url: "https://x.org/a\\"\\\\b")']


def test_no_command_lists_commands(run_query):
    results, invoked = run_query(gm, "gm")
    assert [r.title for r in results] == [f"gm {name}" for name in gm.COMMANDS]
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
    monkeypatch.setattr(gm, "CACHE_PATH", tmp_path / "projects.json")
    assert gm.cache_status() == {"Cache": "missing"}
    projects = [{"host": "github.com"}, {"host": "github.com"}, {"host": "x.org"}]
    gm.CACHE_PATH.write_text(json.dumps({"projects": projects}))
    assert gm.cache_status()["Projects"] == "github.com: 2, x.org: 1"
