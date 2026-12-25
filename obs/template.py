#!/usr/bin/env python3
"""Moves scenes, sources and filters between OBS and obs/template.json.

OBS keeps them in one file with the state of the computer, like the selected
camera. "save" extracts the template from that file, "load" merges the
template into it. Decisions are in specs/obs-template.spec.md.

configure_macos.sh runs it with the Python 3.9 of macOS on a new machine.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import json
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

Json = dict[str, Any]

DIR = Path(__file__).absolute().parent
TEMPLATE = DIR / "template.json"
OBS_DIR = Path.home() / "Library/Application Support/obs-studio"
LIVE = OBS_DIR / "basic/scenes/main.json"
# The previous save, OBS itself falls back to it
BACKUP = LIVE.with_name("main.json.bak")
# OBS lists every "*.json" of this dir as a scene collection
BEFORE_LOAD = LIVE.with_name("main.json.before-load")
LAST_SYNC = LIVE.with_name("main.json.last-sync")
SAVE_REQUEST = LIVE.with_name("main.json.save-request")

QUIT_TIMEOUT_SEC = 20.0
SAVE_TIMEOUT_SEC = 10.0

GLOBAL_AUDIO_RE = re.compile(r"(Desktop|Aux)AudioDevice\d")
OUTPUT_RE = re.compile(
    r"==== (Streaming|Recording|Replay Buffer|Virtual Camera) (Start|Stop) "
)

# From capture-on-demand.lua
AUDIO_CAPTURE_ID = "sck_audio_capture"
PARKED_AUDIO_KEY = "parked_audio"
PARKED_DISPLAY_KEY = "capture_on_demand_display_uuid"

# Settings that select a device or a mode of the selected one
CAMERA_SETTINGS = {
    "device",
    "device_name",
    "use_preset",
    "preset",
    "frame_rate",
    "supported_format",
    "input_format",
    "color_space",
    "video_range",
}
DEVICE_SETTINGS = {
    "av_capture_input": CAMERA_SETTINGS,
    "macos-avcapture": CAMERA_SETTINGS,
    "screen_capture": {"display_uuid", PARKED_DISPLAY_KEY, "window"},
}
# Pictures are not in git, so each computer has its own
LOCAL_SETTINGS = {**DEVICE_SETTINGS, "image_source": {"file"}}
# The level of a microphone depends on the microphone
AUDIO_DEVICE_PREFIX = "coreaudio_"
AUDIO_DEVICE_SHARED_KEYS = {"name", "uuid", "id", "versioned_id", "filters"}
LOCAL_KEYS = {"hotkeys", "prev_ver"}
# All that is left of a parked scene item
PARKED_ITEM_KEYS = ("name", "source_uuid", "id", "visible", "locked")


class Failure(Exception):
    """An expected failure, the text is for the user."""


def is_source_key(key: str) -> bool:
    return key in ("sources", "groups") or bool(GLOBAL_AUDIO_RE.fullmatch(key))


def map_sources(collection: Json, fn: Callable[[Json], Json]) -> Json:
    """The part of a collection with sources, OBS doesn't rely on their order."""
    return {
        key: sorted(map(fn, value), key=lambda source: str(source["name"]))
        if isinstance(value, list)
        else fn(value)
        for key, value in collection.items()
        if is_source_key(key)
    }


def walk(collection: Json) -> Iterator[tuple[str, Json]]:
    """Sources and their filters, with names to show."""
    for key, value in collection.items():
        if not is_source_key(key):
            continue
        for source in value if isinstance(value, list) else [value]:
            yield source["name"], source
            for item in source.get("filters", []):
                yield f"{source['name']}: {item['name']}", item


def is_shared(source: Json, key: str) -> bool:
    if source["id"].startswith(AUDIO_DEVICE_PREFIX):
        return key in AUDIO_DEVICE_SHARED_KEYS
    return key not in LOCAL_KEYS


def is_shared_setting(source: Json, key: str) -> bool:
    return key != "id_counter" and key not in LOCAL_SETTINGS.get(source["id"], ())


def unpark(collection: Json) -> Json:
    """Returns audio sources that capture-on-demand.lua keeps out of scenes."""
    collection = copy.deepcopy(collection)
    for script in collection.get("modules", {}).get("scripts-tool", []):
        for entry in script.get("settings", {}).pop(PARKED_AUDIO_KEY, []):
            source = entry["source"]
            collection["sources"].append(source)
            scenes = {s["uuid"]: s for s in collection["sources"]}
            for parked in entry["items"]:
                if parked["scene"] not in scenes:
                    continue
                item = {"name": source["name"], "source_uuid": source["uuid"], **parked}
                scenes[parked["scene"]]["settings"]["items"].insert(
                    parked["order"], {key: item[key] for key in PARKED_ITEM_KEYS}
                )
    return collection


def extract(collection: Json) -> Json:
    """The template of a collection."""
    collection = unpark(collection)
    sources = [source for _, source in walk(collection)]
    parkable = {s["uuid"] for s in sources if s["id"] == AUDIO_CAPTURE_ID}

    def shared_item(item: Json) -> Json:
        if item["source_uuid"] in parkable:
            return {key: item[key] for key in PARKED_ITEM_KEYS}
        return item

    def shared(source: Json) -> Json:
        result = {k: v for k, v in source.items() if is_shared(source, k)}
        if "settings" in result:
            result["settings"] = {
                key: [shared_item(item) for item in value] if key == "items" else value
                for key, value in result["settings"].items()
                if is_shared_setting(source, key)
            }
        if "filters" in result:
            result["filters"] = [shared(item) for item in result["filters"]]
        return result

    return {
        **map_sources(collection, shared),
        "scene_order": collection["scene_order"],
        # The same in all sources. OBS migrates settings of older versions by it
        "prev_ver": max((s["prev_ver"] for s in sources), default=0),
    }


def merge(template: Json, live: Json) -> Json:
    """A collection with the template and everything local from the live one."""
    live = unpark(live)
    local = {source["uuid"]: source for _, source in walk(live)}

    def merged(source: Json) -> Json:
        old = local.get(source["uuid"], {})
        result = {
            **source,
            **{k: v for k, v in old.items() if not is_shared(source, k)},
            "prev_ver": template["prev_ver"],
        }
        if "settings" in source:
            settings = {
                **source["settings"],
                **{
                    key: value
                    for key, value in old.get("settings", {}).items()
                    if not is_shared_setting(source, key)
                },
            }
            if "items" in settings:
                # The last used id: with a lower one OBS would repeat ids
                ids = [item["id"] for item in settings["items"]]
                settings["id_counter"] = max([settings.get("id_counter", 0), *ids])
            result["settings"] = settings
        if "filters" in source:
            result["filters"] = [merged(item) for item in source["filters"]]
        return result

    return {
        **{key: value for key, value in live.items() if not is_source_key(key)},
        **map_sources(template, merged),
        "scene_order": template["scene_order"],
    }


def register_scripts(collection: Json) -> list[str]:
    """Makes the registered scripts of the repo match its files."""
    modules = collection.setdefault("modules", {})
    old = modules.get("scripts-tool", [])
    files = {str(path) for path in DIR.glob("*.lua")}
    # OBS shows an error window on each start for a missing script
    scripts = [
        script
        for script in old
        if script["path"] in files or Path(script["path"]).parent != DIR
    ]
    added = sorted(files - {script["path"] for script in scripts})
    scripts += [{"path": path, "settings": {}} for path in added]
    modules["scripts-tool"] = scripts
    return [
        *(f"+ {Path(path).name}" for path in added),
        *(f"- {Path(s['path']).name}" for s in old if s not in scripts),
    ]


def is_same(old: Json, new: Json) -> bool:
    return {**old, "prev_ver": 0} == {**new, "prev_ver": 0}


def list_changes(old: Json, new: Json) -> list[str]:
    def own(source: Json) -> Json:
        return {**source, "filters": [f["uuid"] for f in source.get("filters", [])]}

    before = {source["uuid"]: (name, own(source)) for name, source in walk(old)}
    after = {source["uuid"]: (name, own(source)) for name, source in walk(new)}
    changes = [
        f"{'~' if uuid in before else '+'} {name}"
        for uuid, (name, source) in after.items()
        if uuid not in before or before[uuid][1] != source
    ]
    changes += [f"- {name}" for uuid, (name, _) in before.items() if uuid not in after]
    if old.get("scene_order") != new.get("scene_order"):
        changes.append("~ scene order")
    return changes


def read_json(path: Path) -> Json:
    try:
        return dict(json.loads(path.read_bytes()))
    except ValueError as error:
        raise Failure(f"{path} is not a valid JSON: {error}") from error


def write_json(path: Path, data: Json) -> None:
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.new")
    tmp.write_bytes(f"{text}\n".encode())
    tmp.replace(path)


def read_live() -> Json | None:
    for path in (LIVE, BACKUP):
        with contextlib.suppress(FileNotFoundError, Failure):
            return read_json(path)
    return None


def wait_for(condition: Callable[[], bool], timeout_sec: float) -> bool:
    deadline = time.monotonic() + timeout_sec
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def is_running() -> bool:
    return subprocess.run(["pgrep", "-qx", "OBS"], check=False).returncode == 0


def active_outputs() -> list[str]:
    logs = sorted((OBS_DIR / "logs").glob("*.txt"))
    if not logs:
        return []
    last_events = dict(OUTPUT_RE.findall(logs[-1].read_text(errors="replace")))
    return [output for output, event in last_events.items() if event == "Start"]


@contextlib.contextmanager
def obs_closed() -> Iterator[None]:
    """OBS reads the collection only on start and overwrites it on exit."""
    if not is_running():
        yield
        return
    if outputs := active_outputs():
        raise Failure(f"OBS is in use, stop it first: {', '.join(outputs)}")
    quit_script = 'ignoring application responses\ntell app "OBS" to quit\nend'
    subprocess.run(["osascript", "-e", quit_script], check=False)
    if not wait_for(lambda: not is_running(), QUIT_TIMEOUT_SEC):
        raise Failure("OBS did not quit, close its dialogs and try again")
    try:
        yield
    finally:
        # Without focus: in OBS a Backspace typed for the terminal removes a scene
        subprocess.run(["open", "-g", "-a", "OBS"], check=False)


def request_save() -> None:
    """Makes a running OBS save the collection, see save-on-request.lua."""

    def modified() -> int | None:
        try:
            return LIVE.stat().st_mtime_ns
        except FileNotFoundError:
            return None

    before = modified()
    SAVE_REQUEST.touch()
    try:
        if not wait_for(lambda: modified() not in (None, before), SAVE_TIMEOUT_SEC):
            raise Failure("OBS did not save its scenes, close it and try again")
    finally:
        SAVE_REQUEST.unlink(missing_ok=True)


def show(title: str, changes: list[str]) -> str:
    return "\n".join([title, *(f"  {change}" for change in changes)])


def load(force: bool) -> None:
    if not TEMPLATE.exists():
        raise Failure('No obs/template.json, create it with "obs save"')
    template = read_json(TEMPLATE)
    with obs_closed():
        live = read_live()
        # Before version 2 coordinates were absolute
        current = live or {"name": "main", "version": 2, "scene_order": []}
        old = extract(current)
        if live and not force and LAST_SYNC.exists() and not is_same(old, template):
            unsaved = list_changes(read_json(LAST_SYNC), old)
            if unsaved:
                title = "OBS has changes that are not in obs/template.json:"
                raise Failure(
                    f"{show(title, unsaved)}\n"
                    'Keep them with "obs save" or drop with "obs load --force"'
                )
        collection = merge(template, current)
        scripts = register_scripts(collection)
        if LIVE.exists():
            shutil.copy2(LIVE, BEFORE_LOAD)
        write_json(LIVE, collection)
        write_json(LAST_SYNC, template)

    changes = [*list_changes(old, template), *scripts]
    print(show("Loaded into OBS:", changes) if changes else "OBS is up to date")
    known = {source["uuid"] for _, source in walk(old)}
    new_devices = [
        name
        for name, source in walk(template)
        if source["uuid"] not in known
        and (
            source["id"] in DEVICE_SETTINGS
            or source["id"].startswith(AUDIO_DEVICE_PREFIX)
        )
    ]
    if new_devices:
        print(show("Select devices in OBS for:", new_devices))


def save(force: bool) -> None:
    if is_running():
        request_save()
    live = read_live()
    if not live:
        raise Failure('OBS has no "main" scene collection, create it with "obs load"')
    template = extract(live)
    old = read_json(TEMPLATE) if TEMPLATE.exists() else {}
    # Laptops with different OBS versions would otherwise flip it on each save
    template["prev_ver"] = max(template["prev_ver"], old.get("prev_ver", 0))
    if old and is_same(old, template):
        write_json(LAST_SYNC, old)
        print("No changes to save")
        return
    if old and not force:
        synced = read_json(LAST_SYNC) if LAST_SYNC.exists() else template
        if not is_same(synced, old):
            title = "obs/template.json has changes that are not in OBS:"
            raise Failure(
                f"{show(title, list_changes(synced, old))}\n"
                'Get them with "obs load" or drop with "obs save --force"'
            )
    write_json(TEMPLATE, template)
    write_json(LAST_SYNC, template)
    print(show("Saved to obs/template.json:", list_changes(old, template)))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="obs", description="Scenes, sources and filters of OBS under git."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, about, force_about in (
        ("load", "obs/template.json -> OBS", "drop unsaved changes made in OBS"),
        ("save", "OBS -> obs/template.json", "drop changes that were not loaded"),
    ):
        command = commands.add_parser(name, help=about, description=about)
        command.add_argument("--force", action="store_true", help=force_about)
    args = parser.parse_args()
    try:
        {"load": load, "save": save}[args.command](args.force)
    except Failure as error:
        sys.exit(f"❌ {error}")


if __name__ == "__main__":
    main()
