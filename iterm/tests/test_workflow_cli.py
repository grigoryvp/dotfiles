import asyncio
import subprocess

import workflow
from fake_iterm import until


def test_credential_args():
    assert workflow.credential_args(None) == []
    assert workflow.credential_args("/opt/homebrew/bin/gh") == [
        "-c",
        "credential.helper=",
        "-c",
        "credential.helper=!/opt/homebrew/bin/gh auth git-credential",
    ]
    # Git runs the helper with the shell.
    args = workflow.credential_args("/x y/glab")
    assert args[-1] == "credential.helper=!'/x y/glab' auth git-credential"


def run_cli(*args: str, env: dict[str, str] | None = None) -> str | None:
    return asyncio.run(workflow.run_cli(*args, env=env))


def logged(posts: list[dict]) -> list[str]:
    return [p["text"] for p in posts if p["command"] == "log"]


def test_run_cli_output():
    assert run_cli("/bin/sh", "-c", "echo a; echo b >&2") == "a\n"


def test_run_cli_failure_is_one_log_line(posts):
    script = "echo e1 >&2; echo e2 >&2; echo out; exit 2"
    assert run_cli("/bin/sh", "-c", script) is None
    assert logged(posts) == ["sh failed: e1 | e2"]


# git merge prints conflicts to stdout.
def test_run_cli_failure_without_stderr(posts):
    assert run_cli("/bin/sh", "-c", "echo o1; echo o2; exit 1") is None
    assert logged(posts) == ["sh failed: o1 | o2"]


def test_run_cli_env_extends_the_environment(monkeypatch):
    monkeypatch.setenv("GM_Y", "2")
    script = 'printf %s "$GM_X$GM_Y"'
    assert run_cli("/bin/sh", "-c", script, env={"GM_X": "1"}) == "12"


def test_git_never_prompts(tmp_path, monkeypatch, git_env):
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    alias = "alias.envp=!printenv GIT_TERMINAL_PROMPT"
    assert asyncio.run(workflow.git(tmp_path, "-c", alias, "envp")) == (True, "0")
    ok, error = asyncio.run(workflow.git(tmp_path, "no-such-command"))
    assert not ok and "no-such-command" in error


# Killing only git would leave its ssh running.
def test_git_timeout_kills_ssh(tmp_path, monkeypatch, git_env):
    pid = tmp_path / "pid"
    # "#" hides the arguments that git adds.
    monkeypatch.setenv("GIT_SSH_COMMAND", f"echo $$ >'{pid}'; exec sleep 60 #")
    monkeypatch.setenv("GIT_SSH_VARIANT", "simple")

    def ssh_is_gone() -> bool:
        ps = ["ps", "-p", pid.read_text().strip()]
        return subprocess.run(ps, check=False, capture_output=True).returncode != 0

    async def main():
        url = "git@github.com:x/y"
        result = await workflow.git(tmp_path, "ls-remote", url, timeout_sec=1)
        assert result == (False, "no answer in 1 s")
        await until(ssh_is_gone)

    asyncio.run(main())
