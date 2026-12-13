#!/usr/bin/env python3
"""Stdio MCP server in front of the HTTP MCP endpoint of a macOS app.

1mcp starts every backend when it starts, so initialize and list results are
served from a cache and the app is launched only by the first call that
needs it. After an idle time the app is quit, but only if a bridge
launched it and the user has not brought it to front since.

For clients that support roots or elicitation 1mcp runs each call in a
separate short-lived backend process, so app ownership and activity are
kept in a file shared by all bridge processes of the app, and only the
idle check quits the app, not a bridge exit.
"""

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

Message = dict[str, Any]

LIST_METHODS = {
    "tools/list": "tools",
    "prompts/list": "prompts",
    "resources/list": "resources",
    "resources/templates/list": "resources",
}
# Anything else, like the "server/discover" probe 1mcp sends on start, is
# answered without launching the app
APP_METHODS = {
    "tools/call",
    "prompts/get",
    "resources/read",
    "resources/subscribe",
    "resources/unsubscribe",
    "completion/complete",
    *LIST_METHODS,
}
NOT_FOUND = {"error": {"code": -32601, "message": "Method not found"}}
INIT_PARAMS = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "app_bridge", "version": "1"},
}
ASN_RE = re.compile(r"ASN:0x[0-9a-f]+-0x[0-9a-f]+")
POLL_SEC = 5
# An app may activate itself while starting, which is not the user's doing
LAUNCH_GRACE_SEC = 30
CALL_TIMEOUT_SEC = 300
# NSRunningApplication.terminate is a regular quit, like the Dock menu one,
# and unlike an AppleScript "quit" needs no Automation consent
QUIT_JS = """
ObjC.import("AppKit");
function run(argv) {
  const apps = $.NSRunningApplication
    .runningApplicationsWithBundleIdentifier(argv[0]);
  for (let i = 0; i < apps.count; i++) apps.objectAtIndex(i).terminate;
}
"""


def log(text: str) -> None:
    print(f"app_bridge: {text}", file=sys.stderr, flush=True)


def load_json(path: Path) -> Message:
    try:
        return dict(json.loads(path.read_text()))
    except (OSError, ValueError):
        return {}


def save_json(path: Path, data: Message) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Bridge processes of one app write the same files
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def read_env_file(name: str) -> str | None:
    """Value of "export NAME=..." from ~/.env, which launchd does not load."""
    try:
        lines = (Path.home() / ".env").read_text().splitlines()
    except OSError:
        return None
    pattern = re.compile(rf"\s*(?:export\s+)?{re.escape(name)}=(.*)")
    for line in lines:
        if m := pattern.fullmatch(line):
            return m.group(1).strip().strip("'\"")
    return None


class App:
    def __init__(self, bundle_id: str) -> None:
        self.bundle_id = bundle_id

    def _asn(self, *cmd: str) -> str | None:
        out = subprocess.run(
            ["lsappinfo", *cmd], check=False, capture_output=True, text=True
        ).stdout
        m = ASN_RE.search(out)
        return m.group(0) if m else None

    def running_asn(self) -> str | None:
        return self._asn("find", f"bundleid={self.bundle_id}")

    def is_front(self) -> bool:
        asn = self.running_asn()
        return asn is not None and asn == self._asn("front")

    def launch(self) -> None:
        # Hidden and in background: the user did not ask for a window
        subprocess.run(["open", "-g", "-j", "-b", self.bundle_id], check=True)

    def quit(self) -> None:
        subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", QUIT_JS, self.bundle_id],
            check=False,
            capture_output=True,
        )


class Upstream:
    def __init__(self, url: str, token: str | None) -> None:
        self.url = url
        self.token = token
        self.session_id: str | None = None
        self.protocol_version: str | None = None

    def reset(self) -> None:
        self.session_id = None
        self.protocol_version = None

    def post(
        self, msg: Message, timeout: float, on_notify: Callable[[Message], None]
    ) -> Message | None:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        req = urllib.request.Request(
            self.url, data=json.dumps(msg).encode(), headers=headers
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if sid := resp.headers.get("Mcp-Session-Id"):
                self.session_id = sid
            if "id" not in msg:
                return None
            if resp.headers.get_content_type() == "text/event-stream":
                return self._read_sse(resp, msg["id"], on_notify)
            body = resp.read()
            return json.loads(body) if body else None

    @staticmethod
    def _read_sse(
        resp: Any, msg_id: Any, on_notify: Callable[[Message], None]
    ) -> Message | None:
        data: list[str] = []
        for raw in resp:
            line = raw.decode().rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
                continue
            if line or not data:
                continue
            event = json.loads("\n".join(data))
            data = []
            if event.get("id") == msg_id and "method" not in event:
                return dict(event)
            # Progress and logging; requests to the client are not supported
            if "method" in event and "id" not in event:
                on_notify(event)
        return None


class Bridge:
    def __init__(self, args: argparse.Namespace) -> None:
        token = None
        if args.token_env:
            token = read_env_file(args.token_env)
        self.app = App(args.app)
        self.upstream = Upstream(args.url, token)
        self.idle_sec: float = args.idle_sec
        self.start_timeout_sec: float = args.start_timeout_sec
        cache_dir = Path.home() / ".cache" / "1mcp"
        self.cache_path = cache_dir / f"{args.app}.json"
        self.cache = load_json(self.cache_path)
        # Keys: "launched" by a bridge, "launched_at" and last "activity"
        self.state_path = cache_dir / f"{args.app}.state.json"
        self.connected = False
        self.in_flight = 0
        self.lock = threading.RLock()
        self.out_lock = threading.Lock()

    def _update_state(self, **values: Any) -> None:
        save_json(self.state_path, load_json(self.state_path) | values)

    def _save_cache(self) -> None:
        save_json(self.cache_path, self.cache)

    def send(self, msg: Message) -> None:
        with self.out_lock:
            sys.stdout.write(json.dumps(msg) + "\n")
            sys.stdout.flush()

    def handle(self, msg: Message) -> None:
        method = msg.get("method")
        if method is None or "id" not in msg:
            return
        try:
            reply = self._dispatch(method, msg)
        except Exception as e:  # noqa: BLE001
            log(f"{method} failed: {e!r}")
            reply = {"error": {"code": -32603, "message": str(e)}}
        self.send({"jsonrpc": "2.0", "id": msg["id"], **reply})

    def _dispatch(self, method: str, msg: Message) -> Message:
        if method == "initialize":
            if "initialize" not in self.cache:
                self.call_app(None)
            return {"result": self.cache["initialize"]}
        if method == "ping":
            return {"result": {}}
        if method not in APP_METHODS:
            return NOT_FOUND
        params = msg.get("params") or {}
        if method in LIST_METHODS and "cursor" not in params:
            if "initialize" not in self.cache:
                self.call_app(None)
            caps = self.cache["initialize"].get("capabilities", {})
            if LIST_METHODS[method] not in caps:
                return NOT_FOUND
            if method in self.cache.get("lists", {}):
                return {"result": self.cache["lists"][method]}
        reply = self.call_app(msg)
        assert reply is not None
        return {k: reply[k] for k in ("result", "error") if k in reply}

    @contextlib.contextmanager
    def _activity(self) -> Iterator[None]:
        with self.lock:
            self.in_flight += 1
            self._update_state(activity=time.time())
        try:
            yield
        finally:
            with self.lock:
                self.in_flight -= 1
                self._update_state(activity=time.time())

    def call_app(self, msg: Message | None) -> Message | None:
        """Forwards msg to the app, launching it first if needed."""
        with self._activity():
            for attempt in range(2):
                self._ensure_connected()
                if msg is None:
                    return None
                try:
                    reply = self.upstream.post(msg, CALL_TIMEOUT_SEC, self.send)
                except urllib.error.HTTPError as e:
                    # 404 is an expired session; the call never ran
                    if e.code != 404 or attempt:
                        raise
                except urllib.error.URLError as e:
                    # Refused is an app quit since; the call never ran
                    if not isinstance(e.reason, ConnectionRefusedError) or attempt:
                        raise
                else:
                    if reply is None:
                        raise RuntimeError("no reply from the app")
                    return reply
                with self.lock:
                    self.connected = False
        return None

    def _ensure_connected(self) -> None:
        with self.lock:
            if self.connected:
                return
            if self.app.running_asn() is None:
                log(f"launching {self.app.bundle_id}")
                self.app.launch()
                self._update_state(launched=True, launched_at=time.time())
            self._initialize()
            self.connected = True
            self._refresh_lists()

    def _initialize(self) -> None:
        self.upstream.reset()
        msg = {"jsonrpc": "2.0", "id": 0, "method": "initialize"}
        msg["params"] = INIT_PARAMS
        deadline = time.monotonic() + self.start_timeout_sec
        while True:
            try:
                reply = self.upstream.post(msg, 10, lambda _: None)
                break
            except urllib.error.HTTPError:
                raise
            except OSError:
                # The app is still starting
                if time.monotonic() > deadline:
                    raise RuntimeError(f"{self.app.bundle_id} MCP did not start")
                time.sleep(1)
        if reply is None or "result" not in reply:
            raise RuntimeError(f"initialize failed: {reply}")
        result = reply["result"]
        self.upstream.protocol_version = result.get("protocolVersion")
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        self.upstream.post(note, 10, lambda _: None)
        self.cache["initialize"] = result

    def _fetch_list(self, method: str) -> Message:
        merged: Message = {}
        params: Message = {}
        while True:
            msg = {"jsonrpc": "2.0", "id": 0, "method": method, "params": params}
            reply = self.upstream.post(msg, 30, lambda _: None)
            if reply is None or "result" not in reply:
                raise RuntimeError(f"{method} failed: {reply}")
            for key, value in reply["result"].items():
                if isinstance(value, list):
                    merged.setdefault(key, []).extend(value)
            cursor = reply["result"].get("nextCursor")
            if not cursor:
                return merged
            params = {"cursor": cursor}

    def _refresh_lists(self) -> None:
        caps = self.cache["initialize"].get("capabilities", {})
        lists: Message = {}
        for method, cap in LIST_METHODS.items():
            if cap in caps:
                try:
                    lists[method] = self._fetch_list(method)
                except (OSError, RuntimeError) as e:
                    log(f"{method} failed: {e!r}")
        old = self.cache.get("lists")
        self.cache["lists"] = lists
        self._save_cache()
        if old is None:
            return
        changed = {
            cap
            for method, cap in LIST_METHODS.items()
            if old.get(method) != lists.get(method)
        }
        for cap in sorted(changed):
            self.send({"jsonrpc": "2.0", "method": f"notifications/{cap}/list_changed"})

    def watch(self) -> None:
        while True:
            time.sleep(POLL_SEC)
            with self.lock:
                self._watch_step()

    def _watch_step(self) -> None:
        now = time.time()
        state = load_json(self.state_path)
        launched = bool(state.get("launched"))
        if self.app.running_asn() is None:
            self.connected = False
            if launched:
                self._update_state(launched=False)
            return
        if self.in_flight:
            self._update_state(activity=now)
            return
        since_launch = now - state.get("launched_at", 0)
        if launched and since_launch > LAUNCH_GRACE_SEC and self.app.is_front():
            log("the user switched to the app, it is theirs now")
            self._update_state(launched=False)
            launched = False
        if now - state.get("activity", 0) > self.idle_sec:
            self.connected = False
            if launched:
                log(f"idle, quitting {self.app.bundle_id}")
                self.app.quit()
                self._update_state(launched=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, help="bundle id")
    parser.add_argument("--url", required=True, help="app MCP endpoint")
    parser.add_argument("--token-env", help="~/.env variable with bearer token")
    parser.add_argument("--idle-sec", type=float, default=600)
    parser.add_argument("--start-timeout-sec", type=float, default=90)
    bridge = Bridge(parser.parse_args())
    threading.Thread(target=bridge.watch, daemon=True).start()
    pool = ThreadPoolExecutor()
    try:
        for line in sys.stdin:
            if line.strip():
                pool.submit(bridge.handle, json.loads(line))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        # Without a client nobody waits for the calls still in progress
        os._exit(0)


if __name__ == "__main__":
    main()
