import contextlib
import os
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import yaml

from common.etcd import is_leader

# The public one first, a hung private task does not delay its tasks
PROJECTS = ("dotfiles/tools", "tools")
# A hung task would block all the next runs
TIMEOUT_SEC = 600
STOP_SEC = 10


class Task(NamedTuple):
    name: str
    leader_only: bool


def log(message: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", flush=True)


def load(path: Path) -> Task | None:
    """Read catalog-info.yaml, None if it is not of a periodic task."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    metadata = data.get("metadata") if isinstance(data, dict) else None
    if not isinstance(metadata, dict):
        raise TypeError("no metadata")
    if "periodic" not in metadata:
        return None
    name, where = metadata.get("name"), metadata["periodic"]
    if not isinstance(name, str) or not name:
        raise ValueError("no metadata.name")
    if where not in ("all", "leader"):
        raise ValueError(f"metadata.periodic is {where!r}, not 'all' or 'leader'")
    return Task(name, where == "leader")


def run(project: Path, name: str) -> None:
    """Raise if the task fails or hangs."""
    command = ["uv", "run", "--project", str(project), "--frozen", "--no-dev", name]
    # Not from the project: uv would run the directory with the name of the task
    process = subprocess.Popen(
        command, cwd=Path.home(), stdin=subprocess.DEVNULL, process_group=0
    )
    try:
        code = process.wait(TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        stop(process)
        raise RuntimeError(f"stopped after {TIMEOUT_SEC} seconds") from None
    except BaseException:
        # Its own group does not get the signals that stop the dispatcher
        stop(process)
        raise
    if code:
        raise RuntimeError(f"exit code {code}")


def stop(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        # Without uv its child would go on and lock the environment
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
    else:
        signal_group(process, signal.SIGTERM)
    try:
        process.wait(STOP_SEC)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    if os.name != "nt":
        # The task may ignore SIGTERM or outlive uv
        signal_group(process, signal.SIGKILL)


def signal_group(process: subprocess.Popen[bytes], number: int) -> None:
    # macOS denies signals to a group of exited processes
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, number)


def main() -> int:
    failed = False
    unknown = False
    for project in (Path.home() / name for name in PROJECTS):
        if not project.is_dir():
            log(f"no {project}")
            continue
        for path in sorted(project.glob("*/catalog-info.yaml")):
            title = str(path.parent)
            try:
                task = load(path)
                if not task:
                    continue
                title = task.name
                if task.leader_only:
                    # Asked before each task, the previous ones take time. An
                    # unknown leader is not waited for again.
                    leader = None if unknown else is_leader()
                    if leader is None:
                        unknown = True
                        log(f"{title}: skipped, no answer from etcd or no quorum")
                        continue
                    if not leader:
                        log(f"{title}: skipped, not the leader")
                        continue
                run(project, task.name)
                log(f"{title}: done")
            except Exception as e:  # noqa: BLE001
                failed = True
                log(f"❌ {title}: {e}")
    return int(failed)


if __name__ == "__main__":
    # The default action would leave the running task without cleanup
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    sys.exit(main())
