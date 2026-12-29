import json
import subprocess
import sys

import bash
import pytest


def verdict(command: str) -> str:
    """ "rules" leaves the call to Claude Code permission rules."""
    match bash.decide(command):
        case True:
            return "allow"
        case bash.NotAllowed():
            return "deny"
        case bash.AskAlways():
            return "ask"
        case bash.AskPermission():
            return "rules"
    raise AssertionError(command)


ALLOW = [
    "ls -la",
    "cat ~/.zshrc",
    "head -5 file",
    "grep -rn 'foo.*bar' src",
    "grep -rn '.*' .",
    "timeout 10 ls",
    "cd /tmp && ls",
    "echo hi > /dev/null",
    "echo hi > /tmp/out",
    "rm -rf /tmp/foo",
    "mkdir /tmp/foo",
    "sh -c 'ls -la'",
    # sed, awk, find, sort as readers
    "sed -n '1,10p' file",
    "sed 's/a/b/' file",
    "sed -e 's/a/b/g' file",
    "sed -E 's/(w)ord/\\1/' file",
    "awk '{print $1}' file",
    "awk '$1 > 5' file",
    "awk 'a || b' file",
    "find . -name '*.py'",
    "sort -u file",
    "sort -n -k2 file",
    # uv
    "uv run ruff check .",
    "uv run --with x pytest tests/test_x.py",
    "uv run --quiet mypy .",
    "uv run ls",
    "uv sync",
    "uv python list",
    # git
    "git status",
    "git log --oneline",
    "git -C dir status",
    "git --no-pager diff",
    "git grep -n foo",
    "git bisect start",
    "git bisect good",
    "git bisect log",
    "git fetch",
    "git fetch origin",
    # glab api reads
    "glab api projects/1/merge_requests",
    "glab api --method GET projects/1",
    "glab api -X GET -F per_page=100 projects/1/jobs",
    "glab api --hostname gitlab.example.org projects/1",
    "glab api --hostname=gitlab.com projects/1",
    "glab mr view 1",
    # glab api comments
    "glab api -X POST projects/1/merge_requests/2/notes -f body=x",
    "glab api -f body=x projects/1/merge_requests/2/discussions/3/notes",
    'glab api -X POST "$P/notes" -f body="$BODY"',
    "glab api -X PUT projects/1/merge_requests/2/notes/3 -f body=x",
    "glab api --input $S/note.json projects/1/merge_requests/2/notes",
    'glab api -X PUT --input "$S/note.json" projects/1/merge_requests/2/notes/3',
    "glab api -X PUT 'projects/mobiledev%2Fearn/merge_requests/565/discussions/be6be2f0e301ccf57c6f94410f12cd58d450e6b7/notes/677121' -f body=x",
    "glab api -H 'Accept: x' -f body=x projects/1/issues/2/notes?a=b",
    # glab api thread resolution
    'glab api -X PUT "projects/platform-dev%2Fpush-gateway/merge_requests/112/discussions/$D?resolved=true"',
    'glab api -X PUT "$P/discussions/${D}?resolved=true"',
    "glab api -X PUT projects/1/merge_requests/2/discussions/bc06a6a9259f72c84eec30de68b9a73bda9f45f7?resolved=true",
    # glab api manual job start
    """glab api -X POST "projects/244/jobs/12062631/play" | yq -p json '.name + " " + .status'""",
    'glab api -X POST "$P/jobs/$J/play"',
    'glab api -X POST "projects/platform-dev%2Firis/jobs/$j/retry"',
    # glab api pipeline creation
    """glab api -X POST "projects/wallet%2Fstands/pipeline" -H 'Content-Type: application/json' --input - <<EOF | yq -p json '[.id, .status, .web_url]'
{"ref": "master"}
EOF""",
    "echo '{}' | glab api projects/1/pipeline --input -",
    "yq -o=json '.a' x.yaml",
    # the ssh config, unlike the keys next to it
    "cat ~/.ssh/config",
    'grep -i host "$HOME/.ssh/config" 2>/dev/null | head -5',
    "sed -n '1,10p' ~/.ssh/config; git status",
]

ASK = [
    "find . -delete",
    "uv run find . -name '*.pyc' -delete",
    # sensitive dirs, also via variables and globs
    "cat ~/.ssh/id_ed25519",
    "ls ~/.ssh",
    "ls ~/.s*",
    "ls ~/.ss?",
    "d=.ssh; cat ~/$d/id",
    "cat ~/.ssh/config ~/.ssh/id_ed25519",
    "cat ~/.ssh/config*",
    "cat ~/.ssh/config/../id_ed25519",
    "cat ~/.ssh/config.d/x",
    "cd ~/.ssh && cat config",
    "p=~/.ssh/config; cat ${p%config}id_ed25519",
    "for p in ~/.ssh/config; do cat ${p%config}id_ed25519; done",
    # the ssh config can name commands to run
    "echo x > ~/.ssh/config",
    "cat x >> ~/.ssh/config",
    "sed -i '' s/a/b/ ~/.ssh/config",
    "cp x ~/.ssh/config",
    "rm ~/.ssh/config",
    # glab api writes or uploads
    "glab api -X POST projects/1/jobs/2/retry/x",
    "glab api -X POST projects/1/jobs/2/play/x",
    "glab api -X POST projects/1/jobs/2/cancel?x=/play",
    "glab api -X DELETE projects/1/jobs/2/play",
    "glab api -XPOST projects/1",
    "glab api --method=DELETE projects/1",
    "glab api -f a=b projects/1",
    "glab api -F a=1 projects/1",
    "glab api -X GET -F 'f=@/etc/passwd' projects/1",
    "glab api --input body.json projects/1",
    "glab api --input body.json projects/1/pipeline",
    "glab api --input - projects/1",
    "glab api -X POST projects/1/pipeline/x",
    "glab api --hostname evil.example projects/1",
    "glab api -X PUT projects/1/merge_requests/2/notes -f body=x",
    "glab api -X PUT projects/1/merge_requests/2/notes/3/award_emoji -f a=b",
    "glab api -X PUT projects/1/merge_requests/2/discussions/abc/notes -f body=x",
    "glab api -X DELETE projects/1/merge_requests/2/discussions/abc",
    'glab api -X PUT "projects/1/merge_requests/2/discussions/$D/notes/$N"',
    'glab api -X PUT "projects/1/merge_requests/2/discussions/$(cat id)"',
    "glab api -X PUT --input note.json projects/1/merge_requests/2/discussions/abc",
    "glab api -X POST projects/1/merge_requests/2/notes/3 -f body=x",
    "glab api -X DELETE projects/1/merge_requests/2/notes/3",
    "glab api -X DELETE projects/1/merge_requests/2/notes",
    "glab api -H x/notes -X POST projects/1/jobs/2/cancel",
    "glab api -X POST projects/1/notes -F 'body=@/etc/passwd'",
    "glab api -X DELETE --input note.json projects/1/merge_requests/2/notes/3",
    "glab api -X PUT --input note.json projects/1/merge_requests/2/notes",
    "glab api --input note.json projects/1/jobs/2/play",
    "glab api --hostname evil.example -X POST projects/1/notes",
    # sh -c keeps the strictest decision
    "sh -c 'find . -delete'",
    "sh -c 'make; find . -delete'",
]

# Running code and writing files are up to the harness
RULES = [
    # uv
    "uv run python -c 'print(1)'",
    "uv run --with reportlab python -I script.py",
    "uv run -m http.server",
    "uv run script.py",
    "uv run --with x tool.sh",
    "uv tool run bash",
    "uv --directory x run python",
    "uv run rm -rf ~",
    "uv run sed -i s/a/b/ file",
    "uv run",
    # find actions
    "find . -exec rm {} ;",
    "find . -fprint /etc/x",
    # awk running commands or writing files
    "awk 'BEGIN{system(\"id\")}'",
    "awk '{print > \"out\"}' file",
    "awk '{print | \"sh\"}' file",
    "awk -f prog.awk file",
    # sed writing files or running commands
    "sed -i '' 's/a/b/' file",
    "sed -i.bak 's/a/b/' file",
    "sed -Ei 's/a/b/' file",
    "sed --in-place=.bak 's/a/b/' file",
    "sed -f script.sed file",
    "sed 's/a/b/w out' file",
    "sed '1e id' file",
    "sed 'w out' file",
    "xargs sed -i 's/a/b/'",
    "sh -c 'make; sed -i s/a/b/ file'",
    # sort writing files or running commands
    "sort -o out file",
    "sort -uo out file",
    "sort --output=out file",
    "sort --compress-program=sh file",
    # yq writing files
    "yq -i '.a = 1' x.yaml",
    "yq --inplace '.a = 1' x.yaml",
    "yq -Pi '.a = 1' x.yaml",
    "yq -s '.a' x.yaml",
    "yq --split-exp '.a' x.yaml",
    # git running commands from config or args
    "git -c core.fsmonitor=x status",
    "git --config-env=core.pager=X log",
    "git bisect run make",
    "git grep -O vim foo",
    "git grep -nO less foo",
    "git grep --open-files-in-pager=vim foo",
    "git fetch --upload-pack='sh -c id' .",
    # other commands
    "curl https://example.com",
    "python3 script.py",
    "git push",
    "cat ~/.ssh/config; ssh-add -l",
    "glab mr create",
    "glab api --input - projects/1/pipeline < body.json",
    "rm ~/file",
    "mkdir ~/dir",
    "echo hi > ~/file",
    "cd $HOME",
]

DENY = [
    "cd",
    "glab",
    "git -C",
]


@pytest.mark.parametrize("command", ALLOW)
def test_allow(command: str) -> None:
    assert verdict(command) == "allow"


@pytest.mark.parametrize("command", ASK)
def test_ask(command: str) -> None:
    assert verdict(command) == "ask"


@pytest.mark.parametrize("command", RULES)
def test_rules(command: str) -> None:
    assert verdict(command) == "rules"


@pytest.mark.parametrize("command", DENY)
def test_deny(command: str) -> None:
    assert verdict(command) == "deny"


def test_glab_hosts() -> None:
    assert bash.glab_hosts() == {"gitlab.com", "gitlab.example.org"}


def run_hook(stdin: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, bash.__file__, *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def run_command(command: str, *args: str) -> subprocess.CompletedProcess[str]:
    request = {"hook_event_name": "PreToolUse", "tool_input": {"command": command}}
    return run_hook(json.dumps(request), *args)


def decision_of(result: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(result.stdout)["hookSpecificOutput"]


def test_hook_allows() -> None:
    result = run_command("ls")
    assert result.returncode == 0
    assert decision_of(result) == {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
    }


def test_hook_asks() -> None:
    result = run_command("find . -delete")
    assert result.returncode == 0
    output = decision_of(result)
    assert output["permissionDecision"] == "ask"
    assert "find -delete" in output["permissionDecisionReason"]


def test_hook_leaves_to_rules() -> None:
    result = run_command("curl https://example.com")
    assert (result.returncode, result.stdout) == (0, "")
    assert "curl" in result.stderr


def test_hook_denies() -> None:
    result = run_command("cd")
    assert (result.returncode, result.stdout) == (2, "")
    assert "Not allowed" in result.stderr


def test_hook_ignores_empty_input() -> None:
    result = run_hook("")
    assert (result.returncode, result.stdout) == (0, "")


@pytest.mark.parametrize("command", ["ls", "curl https://example.com"])
def test_codex_defers_to_client(command: str) -> None:
    result = run_command(command, "--codex")
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_codex_blocks_when_confirmation_is_required() -> None:
    result = run_command("echo .ssh", "--codex")
    assert (result.returncode, result.stdout) == (2, "")
    assert "Codex cannot request confirmation" in result.stderr
    assert "sensitive dir" in result.stderr


def test_codex_denies() -> None:
    result = run_command("cd", "--codex")
    assert (result.returncode, result.stdout) == (2, "")
    assert "Not allowed" in result.stderr
