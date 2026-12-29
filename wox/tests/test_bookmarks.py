import asyncio
import json
from types import SimpleNamespace

import bookmarks
import pytest

BOOKMARKS = {
    "cdc": {"tab": "config", "path": "~/dotfiles"},
    "cdg": {"tab": "git", "path": "~/git"},
}


# Keeps keywords as Wox does: unregistering one from the header succeeds
# without an effect.
class FakeWox:
    def __init__(self) -> None:
        self.runtime: list[str] = []

    async def get_trigger_keywords(self, ctx, option):
        return SimpleNamespace(trigger_keywords=["bookmarks", "*", *self.runtime])

    async def unregister_trigger_keyword(self, ctx, option):
        if option.keyword in self.runtime:
            self.runtime.remove(option.keyword)
        return SimpleNamespace(success=True)


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch) -> None:
    path = tmp_path / "bookmarks.json"
    path.write_text(json.dumps(BOOKMARKS))
    monkeypatch.setattr(bookmarks, "CONFIG_PATH", path)


def test_command_opens_its_bookmark(run_query):
    # Wox sends a query without a known keyword with an empty one.
    for search in ["cdg", "cdg ", "CDG"]:
        results, invoked = run_query(bookmarks, "", search=search)
        assert [(r.title, r.sub_title) for r in results] == [("cdg", "git: ~/git")]
        assert invoked == ['bookmarks_go(command: "cdg")']


def test_other_queries_have_no_results(run_query):
    for search in ["", " ", "cd", "cdgo", "cdg x", "safari"]:
        assert run_query(bookmarks, "", search=search) == ([], []), search


def test_bookmarks_lists_all(run_query):
    results, _ = run_query(bookmarks, "bookmarks")
    assert [r.title for r in results] == ["cdc", "cdg"]
    # Wox keeps the space after the text.
    results, _ = run_query(bookmarks, "bookmarks", search="cdg ")
    assert [r.title for r in results] == ["cdg"]


def test_exact_name_hides_longer_ones(run_query):
    config = BOOKMARKS | {"cdgo": {"tab": "go", "path": "~/go"}}
    bookmarks.CONFIG_PATH.write_text(json.dumps(config))
    results, _ = run_query(bookmarks, "bookmarks", search="cdg")
    assert [r.title for r in results] == ["cdg"]


def test_init_drops_registered_keywords(monkeypatch):
    wox = FakeWox()
    wox.runtime = ["cdc", "old"]
    monkeypatch.setattr(bookmarks.plugin, "api", wox, raising=False)
    asyncio.run(bookmarks.plugin.init(None, SimpleNamespace(api=wox)))
    assert wox.runtime == []
