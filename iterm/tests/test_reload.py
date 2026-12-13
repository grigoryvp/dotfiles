import os
import time
from pathlib import Path

import reload


def write(path: Path, text: str, mtime: float) -> Path:
    path.write_text(text)
    os.utime(path, (mtime, mtime))
    return path


def test_local_imports(tmp_path):
    path = write(
        tmp_path / "a.py",
        "import os\nimport workflow\nfrom split import x\nfrom . import y\n",
        0,
    )
    assert reload.local_imports(path, {"a", "workflow", "split", "y"}) == {
        "workflow",
        "split",
    }


def test_code_mtimes_follow_imports(tmp_path):
    a = write(tmp_path / "a.py", "import b\n", 100)
    b = write(tmp_path / "b.py", "import c\n", 200)
    c = write(tmp_path / "c.py", "", 300)
    d = write(tmp_path / "d.py", "", 50)
    mtimes, imported = reload.code_mtimes([a, b, c, d])
    assert mtimes == {"a.py": 300, "b.py": 300, "c.py": 300, "d.py": 50}
    assert imported == {"b.py", "c.py"}


def test_parse_start_times():
    autolaunch = Path("/x/AutoLaunch")
    output = (
        "Sat Dec 12 13:29:13 2026     /bin/bash /wrapper.sh /py /x/AutoLaunch/gm.py\n"
        "Sat Dec 12 13:29:14 2026     /py /x/AutoLaunch/gm.py\n"
        "Sun Dec  6 09:01:02 2026     /py /other/gm.py\n"
        "Sun Dec 13 10:00:00 2026     /py /x/AutoLaunch/sm.py\n"
    )
    starts = reload.parse_start_times(output, autolaunch)

    def epoch(text: str) -> float:
        return time.mktime(time.strptime(text, "%a %b %d %H:%M:%S %Y"))

    # The wrapper shell starts first.
    assert starts == {
        "gm.py": epoch("Sat Dec 12 13:29:13 2026"),
        "sm.py": epoch("Sun Dec 13 10:00:00 2026"),
    }


def test_is_stale():
    mtimes = {"run.py": 100, "module.py": 100, "once.py": 100, "new.py": 100}
    imported = {"module.py"}
    started = {"run.py": 50}
    ran = {"once.py": 100}

    def stale(name: str, running: bool) -> bool:
        return reload.is_stale(name, running, mtimes, imported, started, ran)

    assert stale("run.py", True)
    assert not reload.is_stale("run.py", True, mtimes, imported, {"run.py": 100}, ran)
    assert not stale("module.py", False)
    assert not stale("once.py", False)
    # Added after reload.py started.
    assert stale("new.py", False)
