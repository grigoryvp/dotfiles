# The SQL of hammerspoon/observability.lua, run in Python's sqlite3: plain
# Lua in hammerspoon/test.lua has no SQLite, so the SQL isn't run there.
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SOURCE = (ROOT / "hammerspoon" / "observability.lua").read_text()
HTML = (ROOT / "hammerspoon" / "observability.html").read_text()


def lua_string(name: str) -> str:
    match = re.search(
        rf'^local {name} = (?:\[\[(.*?)\]\]|"(.*?)")$', SOURCE, re.MULTILINE | re.DOTALL
    )
    assert match, name
    return match[1] if match[1] is not None else match[2]


SCHEMA = lua_string("schema")
STATEMENTS = {
    name: long or short
    for name, long, short in re.findall(
        r'^  (\w+) = (?:\[\[(.*?)\]\]|"(.*?)"),$',
        SOURCE.split("local statements = {", 1)[1].split("\n}", 1)[0],
        re.MULTILINE | re.DOTALL,
    )
}
LOG_TAIL_LEN = int(re.search(r"^local logTailLen = (\d+)$", SOURCE, re.MULTILINE)[1])
LOG_TAIL_QUERY = re.search(r'local query = "(.*?)"', SOURCE)[1] + str(LOG_TAIL_LEN)


@pytest.fixture
def db(tmp_path):
    connection = sqlite3.connect(tmp_path / "observability.db")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    yield connection
    connection.close()


def run(db: sqlite3.Connection, name: str, *values) -> None:
    db.execute(STATEMENTS[name], values)


def test_parsing():
    assert set(STATEMENTS) == {
        "log",
        "task",
        "deleteTask",
        "clearTasks",
        "notification",
        "deleteNotification",
        "clearNotifications",
        "clearLog",
    }


def test_schema_is_reapplied_with_wal(db):
    db.executescript(SCHEMA)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_task_upsert_keeps_start(db):
    run(db, "task", "t", 1, "s", "T", "running", None, 10, 10, None)
    run(db, "task", "t", 99, "s2", "T2", "success", "ok", 50, 60, 60)
    [task] = db.execute("SELECT * FROM tasks").fetchall()
    assert dict(task) == {
        "id": "t",
        "seq": 1,
        "source": "s2",
        "title": "T2",
        "state": "success",
        "text": "ok",
        "start_sec": 10,
        "update_sec": 60,
        "finish_sec": 60,
    }


def test_notification_upsert_keeps_create_time(db):
    run(db, "notification", "n", "s", "a", 10, 10)
    run(db, "notification", "n", "s2", "b", 50, 50)
    [item] = db.execute("SELECT * FROM notifications").fetchall()
    assert dict(item) == {
        "id": "n",
        "source": "s2",
        "text": "b",
        "create_sec": 10,
        "update_sec": 50,
    }
    run(db, "notification", "m", "s", "c", 60, 60)
    run(db, "deleteNotification", "n")
    assert [r["id"] for r in db.execute("SELECT id FROM notifications")] == ["m"]
    run(db, "clearNotifications")
    assert db.execute("SELECT * FROM notifications").fetchall() == []


def test_deletes_keep_running_tasks(db):
    for id, state in [("r", "running"), ("ok", "success"), ("e", "error")]:
        run(db, "task", id, 1, "s", id, state, None, 1, 1, None)
    run(db, "clearTasks")
    assert [r["id"] for r in db.execute("SELECT id FROM tasks")] == ["r"]
    run(db, "deleteTask", "r")
    assert db.execute("SELECT * FROM tasks").fetchall() == []


def test_log_tail_is_newest_first(db):
    for i in range(LOG_TAIL_LEN + 3):
        run(db, "log", i, "s", str(i))
    tail = db.execute(LOG_TAIL_QUERY).fetchall()
    assert len(tail) == LOG_TAIL_LEN
    assert [tail[0]["text"], tail[-1]["text"]] == [str(LOG_TAIL_LEN + 2), "3"]
    run(db, "clearLog")
    assert db.execute(LOG_TAIL_QUERY).fetchall() == []


# start() puts the rows into memory as they are, so after a restart the
# window gets the columns instead of the fields it reads.
def test_rows_have_fields_read_by_window(db):
    def read(name: str) -> set[str]:
        fields = set(re.findall(rf"\b{name}\.(\w+)", HTML))
        assert len(fields) >= 3, name
        return fields

    def columns(query: str) -> set[str]:
        return {c[0] for c in db.execute(query).description}

    assert read("task") <= columns("SELECT * FROM tasks")
    assert read("item") <= columns("SELECT * FROM notifications")
    assert read("line") <= columns(LOG_TAIL_QUERY)
