import json
from types import SimpleNamespace

import bookmarks
import pytest

BOOKMARKS = {
    "cdc": {"tab": "config", "path": "~/dotfiles"},
    "cdg": {"tab": "git", "path": "~/git"},
}


# Keeps keywords as Wox does: unregistering the one from the header succeeds
# without an effect, registering another plugin's one fails.
class FakeWox:
    def __init__(self) -> None:
        self.runtime: list[str] = []
        self.taken: list[str] = []
        self.registered: list[str] = []
        self.notified: list[str] = []

    async def get_trigger_keywords(self, ctx, option):
        return SimpleNamespace(trigger_keywords=["bookmarks", *self.runtime])

    async def register_trigger_keyword(self, ctx, option):
        self.registered.append(option.keyword)
        if option.keyword in self.taken:
            return SimpleNamespace(success=False)
        self.runtime.append(option.keyword)
        return SimpleNamespace(success=True)

    async def unregister_trigger_keyword(self, ctx, option):
        if option.keyword in self.runtime:
            self.runtime.remove(option.keyword)
        return SimpleNamespace(success=True)

    async def notify(self, ctx, message):
        self.notified.append(message)


@pytest.fixture(autouse=True)
def wox(tmp_path, monkeypatch) -> FakeWox:
    path = tmp_path / "bookmarks.json"
    path.write_text(json.dumps(BOOKMARKS))
    monkeypatch.setattr(bookmarks, "CONFIG_PATH", path)
    api = FakeWox()
    monkeypatch.setattr(bookmarks.plugin, "api", api, raising=False)
    return api


def test_keyword_opens_its_bookmark(run_query):
    results, invoked = run_query(bookmarks, "cdg")
    assert [(r.title, r.sub_title) for r in results] == [("cdg", "git: ~/git")]
    assert invoked == ['bookmarks_go(command: "cdg")']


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


def test_list_syncs_keywords(run_query, wox):
    wox.runtime = ["cdc", "old"]
    # Wox still routes the removed command here.
    results, _ = run_query(bookmarks, "old")
    assert [r.title for r in results] == ["cdc", "cdg"]
    assert wox.runtime == ["cdc", "cdg"]
    # Wox saves every registration, so present ones aren't repeated.
    assert wox.registered == ["cdg"]
    assert wox.notified == []


def test_reports_taken_keyword(run_query, wox):
    wox.taken = ["cdc"]
    run_query(bookmarks, "bookmarks")
    assert wox.runtime == ["cdg"]
    assert wox.notified == ["bookmarks: cdc is taken by another plugin"]
