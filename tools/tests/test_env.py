import os
import subprocess
from pathlib import Path

import pytest

from common.env import from_file, secret


def test_secret_comes_from_env_file(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SCREEN_MCP_TOKEN", raising=False)
    (home / ".env").write_text("export A=\nexport SCREEN_MCP_TOKEN=abc\n")
    assert secret("SCREEN_MCP_TOKEN") == "abc"
    with pytest.raises(SystemExit):
        secret("MISSING")
    with pytest.raises(SystemExit):
        secret("A")


def test_last_line_wins(home: Path) -> None:
    assert from_file("A") == ""
    (home / ".env").write_text('export A=1\nexport A="" # not here\r\n')
    assert from_file("A") == ""


@pytest.mark.skipif(os.name == "nt", reason="no sh in PATH")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ""),
        ("export IS_ETCD_LEADER=\n", ""),
        ("export IS_ETCD_LEADER=1\r\n", "1"),
        ('export IS_ETCD_LEADER="" # not here\n', ""),
        ("export IS_ETCD_LEADER='1' # here\n", "1"),
        ("IS_ETCD_LEADER=1\n", "1"),
        ("# export IS_ETCD_LEADER=1\n", ""),
        ("export IS_ETCD_LEADER=1\nexport IS_ETCD_LEADER=\n", ""),
    ],
)
def test_same_leader_flag_in_etcd_sync(home: Path, text: str, expected: str) -> None:
    (home / ".env").write_text(text, newline="")
    script = (Path(__file__).parents[2] / "etcd-sync.sh").read_text()
    start = script.index("_want_leader() {")
    function = script[start : script.index("\n}\n", start) + 3]
    out = subprocess.run(
        ["sh", "-c", function + "_want_leader"],
        env=os.environ | {"HOME": str(home)},
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert out.strip("\n") == expected
    assert from_file("IS_ETCD_LEADER") == expected
