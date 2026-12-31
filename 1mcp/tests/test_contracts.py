# configure_macos.sh is only read here: sourcing it runs the configuration.
import ast
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from app_bridge import read_env_file
from conftest import DIR

REPO = DIR.parent
SERVERS = json.loads((DIR / "mcp.json").read_text())["mcpServers"]
CONFIGURE = (REPO / "configure_macos.sh").read_text()
STDIO = {name: s for name, s in SERVERS.items() if "command" in s}
BRIDGES = [s["args"] for s in STDIO.values() if s["command"] == "app_bridge.py"]


def shell_function(name: str) -> str:
    m = re.search(rf"^{name}\(\) {{\n(.*?)^}}$", CONFIGURE, re.MULTILINE | re.DOTALL)
    assert m, name
    return m.group(1)


# Flags of `1mcp serve` in the launch agent that take no value.
SWITCHES = ("--enable-auth", "--enable-async-loading")


def flag_values(args: list[str], switches: tuple[str, ...] = ()) -> dict[str, str]:
    flags = {}
    for i, arg in enumerate(args):
        if arg.startswith("--") and arg not in switches:
            assert i + 1 < len(args) and not args[i + 1].startswith("--"), arg
            flags[arg] = args[i + 1]
    return flags


def bridge_options() -> dict[str, bool]:
    """Option of app_bridge.py argparse -> whether it is required."""
    tree = ast.parse((DIR / "app_bridge.py").read_text())
    options = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            arg = node.args[0]
            assert isinstance(arg, ast.Constant) and isinstance(arg.value, str)
            options[arg.value] = any(
                kw.arg == "required"
                and isinstance(kw.value, ast.Constant)
                and kw.value.value
                for kw in node.keywords
            )
    return options


def command_path(name: str) -> Path:
    agent, home = launch_agent()
    path = agent["EnvironmentVariables"]["PATH"].replace(f"{home}/dotfiles", str(REPO))
    command = SERVERS[name]["command"]
    found = shutil.which(command, path=path)
    assert found, command
    return Path(found)


@pytest.mark.parametrize("name", STDIO)
def test_launch_agent_finds_command(name: str) -> None:
    directory = REPO / "agents/mcp" if name in {"image", "mic", "speaker"} else DIR
    path = command_path(name)
    assert path == directory / SERVERS[name]["command"]
    assert path.read_text().startswith("#!")


@pytest.mark.parametrize("name", ["mic", "speaker"])
def test_audio_backend(name: str) -> None:
    assert SERVERS[name]["command"] == f"{name}.py"
    assert SERVERS[name]["tags"] == [name]


def test_bridge_args_match_argparse() -> None:
    options = bridge_options()
    required = {name for name, is_required in options.items() if is_required}
    assert required == {"--app", "--url"}
    assert BRIDGES
    for args in BRIDGES:
        flags = flag_values(args)
        assert set(flags) <= set(options)
        assert required <= set(flags)


# A renamed server key or tool no longer matches the rule, and every call asks
def test_image_preview_tool_is_allowed() -> None:
    (key,) = [k for k, s in STDIO.items() if s["command"] == "image_preview.py"]
    reply = subprocess.run(
        [sys.executable, str(command_path(key))],
        input=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n',
        capture_output=True,
        check=True,
        timeout=5,
    )
    (tool,) = json.loads(reply.stdout)["result"]["tools"]
    settings = json.loads((REPO / ".claude" / "settings.json").read_text())
    rule = f"mcp__1mcp__{key}_1mcp_{tool['name']}"
    assert rule in settings["permissions"]["allow"]


# The cache and state files are named by the bundle id
def test_bridged_apps_are_unique() -> None:
    apps = [flag_values(args)["--app"] for args in BRIDGES]
    assert len(apps) == len(set(apps))


def env_format(name: str) -> str:
    """printf format with which configure_macos.sh writes name to ~/.env."""
    m = re.search(rf"printf '([^']*export {name}=%s[^']*)'", CONFIGURE)
    assert m, name
    return m.group(1)


def printf(fmt: str, *args: str) -> str:
    return subprocess.run(
        ["printf", fmt, *args], check=True, capture_output=True, text=True
    ).stdout


def test_token_env_is_written_by_configure(home: Path) -> None:
    names = [flag_values(a)["--token-env"] for a in BRIDGES if "--token-env" in a]
    assert names
    for name in names:
        (home / ".env").write_text(printf(env_format(name), "abc"))
        assert read_env_file(name) == "abc"


def test_screen_backends_match_tool() -> None:
    main = (REPO / "tools/screen_mcp/__main__.py").read_text()
    port = re.search(r"^PORT = (\d+)$", main, re.MULTILINE)
    assert port
    backends = [s for k, s in SERVERS.items() if k.endswith("-screen")]
    assert backends
    for server in backends:
        assert re.fullmatch(rf"http://[\w-]+:{port.group(1)}/mcp", server["url"])
        assert server["tags"] == ["screen"]
        assert server["headers"] == {"Authorization": "Bearer ${SCREEN_MCP_TOKEN}"}
    assert "_write_env_password SCREEN_MCP_TOKEN screen-mcp" in CONFIGURE
    assert "ln -fs ~/.env ~/.config/1mcp/.env" in CONFIGURE


# The AnkiMCP add-on gets the key that the bridge sends
def test_anki_addon_gets_same_key(home: Path) -> None:
    m = re.search(r"key=\$\(sed -n '([^']*ANKIMCP_API_KEY[^']*)' ~/.env\)", CONFIGURE)
    assert m
    env = printf(env_format("ANKIMCP_API_KEY"), "abc")
    key = subprocess.run(
        ["sed", "-n", m.group(1)], input=env, check=True, capture_output=True, text=True
    ).stdout
    assert key == "abc\n"


# launchd does not load ~/.env, mcp-tg.sh does
def test_mcp_tg_gets_telegram_credentials(tmp_path: Path, home: Path) -> None:
    fmt = env_format("TELEGRAM_APP_ID")
    names = re.findall(r"export (\w+)=%s", fmt)
    assert names == ["TELEGRAM_APP_ID", "TELEGRAM_APP_HASH"]
    (home / ".env").write_text(printf(fmt, "42", "h"))
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake = fake_bin / "mcp-tg"
    fake.write_text(
        '#!/bin/sh\nprintf \'{"id":"%s","hash":"%s"}\\n\' '
        '"$TELEGRAM_APP_ID" "$TELEGRAM_APP_HASH"\n'
    )
    fake.chmod(0o755)
    # Python of the test first: mise shims fail with a tmp HOME
    path = [
        os.path.dirname(sys.executable),
        str(fake_bin),
        str(DIR),
        "/usr/bin",
        "/bin",
    ]
    proc = subprocess.run(
        ["sh", str(DIR / "mcp-tg.sh")],
        check=False,
        env={"HOME": str(home), "PATH": os.pathsep.join(path)},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"id": "42", "hash": "h"}
    assert re.search(
        r"^exec answer_pings\.py mcp-tg$", (DIR / "mcp-tg.sh").read_text(), re.MULTILINE
    )


def launch_agent() -> tuple[dict, str]:
    body = shell_function("_configure_1mcp")
    home = "/Users/test"
    values = {"HOME": home}
    for name, value in re.findall(r'^\s*(label|path)="([^"]*)"$', body, re.MULTILINE):
        values[name] = re.sub(r"\$(\w+)", lambda m: values[m.group(1)], value)
    plist = re.search(
        r'cat > "\$plist" <<EOF\n(.*?)^EOF$', body, re.MULTILINE | re.DOTALL
    )
    assert plist
    text = re.sub(r"\$(\w+)", lambda m: values[m.group(1)], plist.group(1))
    return plistlib.loads(text.encode()), home


def test_launch_agent() -> None:
    agent, home = launch_agent()
    assert agent["Label"] == "app.1mcp.agent"
    args = agent["ProgramArguments"]
    assert args[1] == "serve"
    flags = flag_values(args[2:], switches=SWITCHES)
    assert flags["--transport"] == "http"
    assert flags["--host"] == "127.0.0.1"
    assert flags["--external-url"] == f"http://127.0.0.1:{flags['--port']}"
    assert set(SWITCHES) <= set(args)
    assert (
        agent["EnvironmentVariables"]["PATH"].split(":")[0] == f"{home}/dotfiles/1mcp"
    )
    assert "ln -fs ~/dotfiles/1mcp/mcp.json ~/.config/1mcp/mcp.json" in CONFIGURE


def test_clients_use_launch_agent_port() -> None:
    agent, _ = launch_agent()
    args = agent["ProgramArguments"][2:]
    port = flag_values(args, switches=SWITCHES)["--port"]
    readme = (REPO / "README.md").read_text()
    urls = re.findall(r"mcp add .*1mcp.*?(http://\S+)", readme)
    assert len(urls) == 2
    codex = tomllib.loads((REPO / ".codex" / "user-config.toml").read_text())
    urls.append(codex["mcp_servers"]["1mcp"]["url"])
    assert set(urls) == {f"http://127.0.0.1:{port}/mcp"}
