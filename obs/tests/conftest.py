from __future__ import annotations

import copy
import importlib.util
import json
import os
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

Json = dict[str, Any]

DIR = Path(__file__).parent.parent
OBS_DIR = "Library/Application Support/obs-studio"
VERSION = 553648131

# What must never get into the template has "local" in it
LOCAL_VOLUME = 0.12345
LOCAL_COUNTER = 98765


def make_source(name: str, kind: str, settings: Json, **extra: Any) -> Json:
    return {
        "name": name,
        "uuid": f"uuid of {name}",
        "id": kind,
        "versioned_id": kind,
        "prev_ver": VERSION,
        "settings": settings,
        "hotkeys": {"hotkey": [{"key": f"local key of {name}"}]},
        "enabled": True,
        "muted": False,
        "volume": 1.0,
        **extra,
    }


def make_item(name: str, item_id: int, **extra: Any) -> Json:
    return {
        "name": name,
        "source_uuid": f"uuid of {name}",
        "id": item_id,
        "visible": True,
        "locked": False,
        "pos_rel": {"x": 0.5, "y": -1.7777777910232544},
        **extra,
    }


def make_scene(name: str, items: list[Json]) -> Json:
    settings = {"custom_size": False, "id_counter": LOCAL_COUNTER, "items": items}
    return make_source(name, "scene", settings)


def make_collection(repo: Path) -> Json:
    """What OBS has on a computer with devices selected and nothing running."""
    chroma_key = make_source("Chroma Key", "chroma_key_filter", {"similarity": 370})
    glitch = make_source("Glitch", "shader_filter", {"speed": 2.5}, enabled=False)
    gain = make_source("Gain", "gain_filter", {"db": 10.0})
    camera = {
        "device": "local camera id",
        "device_name": "local camera",
        "preset": "local preset",
        "enable_audio": False,
    }
    screen = {
        "display_uuid": "",
        "capture_on_demand_display_uuid": "local display",
        "show_cursor": False,
    }
    audio = make_source("System Audio", "sck_audio_capture", {"type": 0}, muted=True)
    parked_item = {
        "scene": "uuid of Front",
        "id": 7,
        "order": 1,
        "visible": True,
        "locked": True,
    }
    parked_audio = [{"source": audio, "items": [parked_item]}]
    return {
        "name": "main",
        "version": 2,
        "current_scene": "local current scene",
        "scaling_level": -7,
        "scene_order": [{"name": "Front"}, {"name": "Screen"}],
        "AuxAudioDevice1": make_source(
            "Mic",
            "coreaudio_input_capture",
            {"device_id": "local mic"},
            volume=LOCAL_VOLUME,
            filters=[gain],
        ),
        "sources": [
            make_source(
                "Logo", "image_source", {"file": "/local/logo.png", "unload": True}
            ),
            make_scene(
                "Front",
                [make_item("Logo", 3), make_item("Camera", 5, visible=False)],
            ),
            make_source(
                "Camera", "macos-avcapture", camera, filters=[chroma_key, glitch]
            ),
            make_scene("Screen", [make_item("Desktop", 1)]),
            make_source("Desktop", "screen_capture", screen, muted=True),
        ],
        "groups": [],
        "modules": {
            "scripts-tool": [
                {"path": str(repo / "one.lua"), "settings": {"key": "local J"}},
                {
                    "path": str(repo / "two.lua"),
                    "settings": {"parked_audio": parked_audio},
                },
            ],
            "other-module": {"value": "local module"},
        },
    }


def find(collection: Json, name: str) -> Json:
    """A source or a filter by name."""
    pending = [
        *collection["sources"],
        *(value for key, value in collection.items() if "AudioDevice" in key),
    ]
    for source in pending:
        if source["name"] == name:
            return dict(source)
        pending.extend(source.get("filters", []))
    raise KeyError(name)


class FakeObs:
    """Keeps a collection like OBS: reads it on start, writes it on exit."""

    def __init__(self, home: Path, bin_dir: Path) -> None:
        self.dir = home / OBS_DIR
        self.live = self.dir / "basic/scenes/main.json"
        self.live.parent.mkdir(parents=True)
        self.log = self.dir / "logs/2026-12-24 13-55-58.txt"
        self.log.parent.mkdir()
        self.memory = home / "obs-memory.json"
        self.quit_calls = bin_dir / "osascript.log"
        self.open_calls = bin_dir / "open.log"
        self.stopped = threading.Event()
        write_shim(bin_dir, "pgrep", f'[ -e "{self.memory}" ]')
        write_shim(bin_dir, "osascript", f'mv "{self.memory}" "{self.live}"')
        write_shim(bin_dir, "open", f'cp "{self.live}" "{self.memory}"')

    @property
    def running(self) -> bool:
        return self.memory.exists()

    def write(self, collection: Json) -> None:
        self.live.write_text(json.dumps(collection))

    def read(self) -> Json:
        return dict(json.loads(self.live.read_text()))

    def start(self) -> None:
        shutil.copy(self.live, self.memory)

    # Like moving a source in the preview: OBS doesn't write it to disk
    def edit_unsaved(self, edit: Callable[[Json], None]) -> None:
        collection = json.loads(self.memory.read_text())
        edit(collection)
        self.memory.write_text(json.dumps(collection))

    def answer_save_requests(self) -> None:
        """Does what save-on-request.lua makes OBS do."""
        request = self.live.with_name("main.json.save-request")

        def poll() -> None:
            while not self.stopped.is_set():
                if request.exists():
                    request.unlink()
                    tmp = self.live.with_name("main.json.tmp")
                    shutil.copy(self.memory, tmp)
                    tmp.replace(self.live)
                time.sleep(0.01)

        threading.Thread(target=poll, daemon=True).start()


class Cli:
    """Runs the script of a repo in this process."""

    def __init__(self, repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.repo = repo
        self.template_path = repo / "template.json"
        self.capsys = capsys
        self.module = load_script(repo / "template.py")

    def run(self, *args: str) -> str:
        argv, sys.argv = sys.argv, ["obs", *args]
        try:
            self.module.main()
        finally:
            sys.argv = argv
        return self.capsys.readouterr().out

    def fail(self, *args: str) -> str:
        with pytest.raises(SystemExit) as error:
            self.run(*args)
        return str(error.value)

    def read_template(self) -> Json:
        return dict(json.loads(self.template_path.read_text()))

    def edit_template(self, edit: Callable[[Json], None]) -> None:
        """Like "git pull" with changes from another computer."""
        template = self.read_template()
        edit(template)
        self.template_path.write_text(json.dumps(template))


def load_script(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("template", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_shim(bin_dir: Path, tool: str, script: str) -> None:
    path = bin_dir / tool
    path.write_text(f'#!/bin/sh\necho "$@" >> "$0.log"\n{script}\n')
    path.chmod(0o755)


# Keeps the code under test away from the real OBS config
@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    return path


# Stand-ins for the macOS tools that find, quit and start OBS: a test never
# touches the real one. Each call is logged to bin/<tool>.log.
@pytest.fixture(autouse=True)
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", f"{path}{os.pathsep}{os.environ['PATH']}")
    return path


@pytest.fixture
def obs(home: Path, bin_dir: Path) -> Iterator[FakeObs]:
    fake = FakeObs(home, bin_dir)
    yield fake
    fake.stopped.set()


@pytest.fixture
def cli(home: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    repo = home / "dotfiles/obs"
    repo.mkdir(parents=True)
    shutil.copy(DIR / "template.py", repo)
    for name in ("one.lua", "two.lua"):
        (repo / name).touch()
    return Cli(repo, capsys)


@pytest.fixture
def collection(cli: Cli) -> Json:
    return make_collection(cli.repo)


@pytest.fixture
def synced(obs: FakeObs, cli: Cli, collection: Json) -> Json:
    """The collection is in OBS and its template is in the repo."""
    obs.write(collection)
    cli.run("save")
    return copy.deepcopy(collection)
