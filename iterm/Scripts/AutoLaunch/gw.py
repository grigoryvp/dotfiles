#!/usr/bin/env python3
# Git Watch (GW): polls the remotes of the repos in watch.json and notifies
# about new commits there. See specs/gw.spec.md.
import asyncio
import json
import time
from pathlib import Path

import iterm2

# In the same AutoLaunch dir, which Python puts on sys.path.
import workflow
from workflow import (
    credential_args,
    find_cli,
    git,
    notify,
    retract,
    run_in_background,
)

# Resolved, since AutoLaunch is a symlink into dotfiles.
CONFIG_PATH = Path(__file__).resolve().parents[3] / "watch.json"
DEFAULT_INTERVAL_SEC = 60
# Failures that may pass by themselves, e.g. offline or in the middle of a
# rebase, are shown only if they last.
GRACE_SEC = 30 * 60
FAILED = "iterm.gw.failed"
# Of the checked-out branch: the remote, the ref there and the short name.
# Empty if HEAD is detached or the branch has no upstream.
UPSTREAM = (
    "%(if)%(HEAD)%(then)"
    "%(upstream:remotename) %(upstream:remoteref) %(upstream:short)%(end)"
)


# One per repo, so a failed check leaves its notification as it is.
def new_id(path: str) -> str:
    return f"iterm.gw.new.{path}"


# Returns an error that may pass by itself, raises one that waits for the user.
async def check(path: str) -> str | None:
    repo = Path(path).expanduser()
    ok, output = await git(repo, "for-each-ref", f"--format={UPSTREAM}", "refs/heads")
    if not ok:
        raise RuntimeError(output)
    if not output:
        return "HEAD has no upstream"
    remote, ref, upstream = output.split()
    auth = credential_args(find_cli("gh"))
    # Not a fetch: it could break the user's pull running meanwhile.
    ok, output = await git(repo, *auth, "ls-remote", remote, ref)
    if not ok:
        # Without git's general advice after ssh's error.
        return output.split("\nfatal: ")[0].strip()
    if not output:
        return f"no {upstream} on the remote"
    tip = output.split()[0]
    # Also fails if the commit isn't here at all.
    contained, _ = await git(repo, "merge-base", "--is-ancestor", tip, "HEAD")
    if contained:
        retract(new_id(path))
    else:
        notify(new_id(path), f"New commits in {path} ({upstream}). Run `git pull`")
    return None


# Checks all repos once and returns the pause before the next time. last_ok:
# when each repo was last checked without an error, in time.monotonic(), which
# stops while the laptop sleeps.
async def poll(last_ok: dict[str, float]) -> float:
    interval: float = DEFAULT_INTERVAL_SEC
    failed = []
    try:
        config = json.loads(CONFIG_PATH.read_text())
        # A zero would poll without a pause.
        interval = max(1, config.get("interval_sec", DEFAULT_INTERVAL_SEC))
        # A repo that isn't cloned on this computer.
        paths = [p for p in config["watch"] if Path(p).expanduser().exists()]
        for path in last_ok.keys() - paths:
            del last_ok[path]
            retract(new_id(path))
        results = await asyncio.gather(*map(check, paths), return_exceptions=True)
        now = time.monotonic()
        for path, result in zip(paths, results):
            # A repo that hasn't worked yet gets the grace too.
            lasts = now - last_ok.setdefault(path, now) >= GRACE_SEC
            if result is None:
                last_ok[path] = now
            elif lasts or isinstance(result, Exception):
                failed.append(f"{path}: {result}")
    # A broken watch.json; the loop must go on to see it fixed.
    except Exception as error:  # noqa: BLE001
        failed = [f"{CONFIG_PATH.name}: {error!r}"]
    if failed:
        notify(FAILED, f"Can't check {'; '.join(failed)}")
    else:
        retract(FAILED)
    return interval


async def watch() -> None:
    last_ok: dict[str, float] = {}
    while True:
        await asyncio.sleep(await poll(last_ok))


async def main(connection: iterm2.Connection) -> None:
    workflow.init("gw")
    # Not awaited: iTerm's exit ends the script only after main() returns.
    run_in_background(watch())


# Tests import the module.
if __name__ == "__main__":
    iterm2.run_forever(main)
