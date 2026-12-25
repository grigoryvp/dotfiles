from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import (
    LOCAL_COUNTER,
    LOCAL_VOLUME,
    VERSION,
    Cli,
    FakeObs,
    Json,
    find,
    make_item,
    make_scene,
    make_source,
    write_shim,
)


def unpark_audio(collection: Json) -> None:
    """What capture-on-demand.lua and OBS do when a recording starts."""
    settings = collection["modules"]["scripts-tool"][1]["settings"]
    [entry] = settings.pop("parked_audio")
    item = make_item("System Audio", 7, locked=True, scale_filter="disable")
    find(collection, "Front")["settings"]["items"].insert(1, item)
    collection["sources"].insert(0, entry["source"])


def hide_logo(collection: Json) -> None:
    find(collection, "Front")["settings"]["items"][0]["visible"] = False


def is_logo_visible(collection: Json) -> bool:
    return bool(find(collection, "Front")["settings"]["items"][0]["visible"])


# Contents of the template


def test_template_has_scenes_sources_and_filters(cli: Cli, synced: Json) -> None:
    template = cli.read_template()
    front = find(template, "Front")["settings"]["items"]
    assert [item["name"] for item in front] == ["Logo", "System Audio", "Camera"]
    assert front[0] == find(synced, "Front")["settings"]["items"][0]
    assert template["scene_order"] == [{"name": "Front"}, {"name": "Screen"}]
    assert find(template, "Logo")["settings"] == {"unload": True}
    assert find(template, "Camera")["settings"] == {"enable_audio": False}
    assert find(template, "Desktop")["muted"] is True
    assert find(template, "Glitch")["enabled"] is False
    assert find(template, "Glitch")["settings"] == {"speed": 2.5}
    assert find(template, "Gain")["settings"] == {"db": 10.0}


@pytest.mark.usefixtures("synced")
def test_template_has_nothing_local(cli: Cli) -> None:
    text = cli.template_path.read_text()
    for value in ("local", str(LOCAL_VOLUME), str(LOCAL_COUNTER)):
        assert value not in text
    assert text.count(str(VERSION)) == 1


def update_obs(collection: Json) -> None:
    for source in collection["sources"]:
        source["prev_ver"] += 1


def select_devices(collection: Json) -> None:
    find(collection, "Camera")["settings"].update(device="other", preset="other")
    find(collection, "Desktop")["settings"].update(
        display_uuid="other", capture_on_demand_display_uuid=""
    )
    find(collection, "Mic")["settings"]["device_id"] = "other"
    find(collection, "Logo")["settings"]["file"] = "/other/logo.png"


def use_obs(collection: Json) -> None:
    collection["current_scene"] = "Screen"
    collection["scaling_level"] = 3
    collection["sources"].reverse()
    collection["AuxAudioDevice1"].update(volume=0.5, muted=True)
    find(collection, "Front")["settings"]["id_counter"] += 1
    find(collection, "Front")["hotkeys"]["hotkey"] = []


@pytest.mark.parametrize("change", [unpark_audio, update_obs, select_devices, use_obs])
def test_local_changes_do_not_change_template(
    obs: FakeObs, cli: Cli, synced: Json, change: Callable[[Json], None]
) -> None:
    before = cli.template_path.read_bytes()
    change(synced)
    obs.write(synced)
    assert cli.run("save") == "No changes to save\n"
    assert cli.template_path.read_bytes() == before


def test_save_lists_changes(obs: FakeObs, cli: Cli, synced: Json) -> None:
    hide_logo(synced)
    find(synced, "Glitch")["settings"]["speed"] = 3
    find(synced, "Mic")["filters"].clear()
    synced["sources"].append(make_scene("Pause", []))
    synced["scene_order"].append({"name": "Pause"})
    obs.write(synced)
    assert cli.run("save").splitlines() == [
        "Saved to obs/template.json:",
        "  ~ Mic",
        "  ~ Camera: Glitch",
        "  ~ Front",
        "  + Pause",
        "  - Mic: Gain",
        "  ~ scene order",
    ]
    assert not is_logo_visible(cli.read_template())


def test_save_keeps_newer_version(obs: FakeObs, cli: Cli, synced: Json) -> None:
    for source in synced["sources"]:
        source["prev_ver"] -= 1
    hide_logo(synced)
    obs.write(synced)
    cli.run("save")
    assert cli.read_template()["prev_ver"] == VERSION


def test_save_without_collection(obs: FakeObs, cli: Cli) -> None:
    assert not obs.live.exists()
    assert "obs load" in cli.fail("save")
    assert not cli.template_path.exists()


# Loading


def test_load_on_another_computer(obs: FakeObs, cli: Cli, synced: Json) -> None:
    # Another computer has its own devices and has not seen the last changes
    text = json.dumps(synced).replace("local", "remote")
    other = json.loads(text.replace(str(LOCAL_VOLUME), "0.75"))
    find(other, "Front")["settings"]["items"].pop(0)
    find(other, "Camera")["filters"].pop()
    find(other, "Gain")["settings"]["db"] = 1.0
    other["scene_order"].reverse()
    other["sources"].append(make_source("Old", "image_source", {}))
    obs.write(other)
    obs.live.with_name("main.json.last-sync").unlink()

    output = cli.run("load")

    loaded = obs.read()
    camera = find(loaded, "Camera")
    assert camera["settings"] == {
        "device": "remote camera id",
        "device_name": "remote camera",
        "preset": "remote preset",
        "enable_audio": False,
    }
    assert [item["name"] for item in camera["filters"]] == ["Chroma Key", "Glitch"]
    assert camera["hotkeys"] == find(other, "Camera")["hotkeys"]
    assert find(loaded, "Desktop")["settings"] == find(other, "Desktop")["settings"]
    assert find(loaded, "Logo")["settings"] == find(other, "Logo")["settings"]
    mic = find(loaded, "Mic")
    assert mic["settings"] == {"device_id": "remote mic"}
    assert mic["volume"] == 0.75
    assert mic["filters"][0]["settings"] == {"db": 10.0}
    items = find(loaded, "Front")["settings"]["items"]
    assert [item["name"] for item in items] == ["Logo", "System Audio", "Camera"]
    assert loaded["scene_order"] == synced["scene_order"]
    assert loaded["current_scene"] == "remote current scene"
    assert loaded["modules"]["other-module"] == {"value": "remote module"}
    with pytest.raises(KeyError):
        find(loaded, "Old")
    assert {"  ~ Front", "  + Camera: Glitch", "  - Old"} <= set(output.splitlines())
    assert "Select devices" not in output

    assert cli.run("save") == "No changes to save\n"


def test_load_changes_nothing_when_synced(obs: FakeObs, cli: Cli, synced: Json) -> None:
    assert cli.run("load") == "OBS is up to date\n"
    unpark_audio(synced)
    loaded = obs.read()
    for source in (*synced["sources"], synced["AuxAudioDevice1"]):
        expected = {**source, "settings": {**source["settings"]}}
        if source["name"] == "Front":
            # A parked item has no transform to restore
            item = source["settings"]["items"][1]
            del item["pos_rel"], item["scale_filter"]
        assert find(loaded, source["name"]) == expected
    assert loaded["modules"] == synced["modules"]


@pytest.mark.usefixtures("synced")
def test_load_creates_collection(obs: FakeObs, cli: Cli) -> None:
    for path in obs.live.parent.iterdir():
        path.unlink()
    obs.live.parent.rmdir()

    output = cli.run("load")

    loaded = obs.read()
    assert (loaded["name"], loaded["version"]) == ("main", 2)
    assert loaded["scene_order"] == [{"name": "Front"}, {"name": "Screen"}]
    assert find(loaded, "Front")["settings"]["id_counter"] == 7
    assert {source["prev_ver"] for source in loaded["sources"]} == {VERSION}
    assert [
        Path(script["path"]).name for script in loaded["modules"]["scripts-tool"]
    ] == ["one.lua", "two.lua"]
    assert output.split("Select devices in OBS for:\n")[1].splitlines() == [
        "  Mic",
        "  Camera",
        "  Desktop",
    ]
    assert cli.run("save") == "No changes to save\n"


# "git pull" with the template deletes the main file on another computer
def test_load_takes_local_state_from_backup(
    obs: FakeObs, cli: Cli, synced: Json
) -> None:
    obs.live.rename(obs.live.with_name("main.json.bak"))
    cli.run("load")
    settings = find(obs.read(), "Camera")["settings"]
    assert settings == find(synced, "Camera")["settings"]


@pytest.mark.parametrize(("local", "expected"), [(3, 40), (50, 50)])
def test_new_item_ids_do_not_repeat(
    obs: FakeObs, cli: Cli, synced: Json, local: int, expected: int
) -> None:
    find(synced, "Screen")["settings"]["id_counter"] = local
    obs.write(synced)
    cli.edit_template(
        lambda template: find(template, "Screen")["settings"]["items"].append(
            make_item("Logo", 40)
        )
    )
    cli.run("load")
    assert find(obs.read(), "Screen")["settings"]["id_counter"] == expected


def test_load_registers_scripts_of_repo(
    obs: FakeObs, cli: Cli, collection: Json
) -> None:
    foreign = {"path": "/elsewhere/missing.lua", "settings": {"a": 1}}
    collection["modules"]["scripts-tool"].append(foreign)
    obs.write(collection)
    cli.run("save")
    (cli.repo / "one.lua").rename(cli.repo / "three.lua")

    assert cli.run("load").splitlines() == [
        "Loaded into OBS:",
        "  + three.lua",
        "  - one.lua",
    ]

    assert obs.read()["modules"]["scripts-tool"] == [
        {"path": str(cli.repo / "two.lua"), "settings": {}},
        foreign,
        {"path": str(cli.repo / "three.lua"), "settings": {}},
    ]


@pytest.mark.usefixtures("obs")
def test_load_without_template(cli: Cli) -> None:
    assert "obs save" in cli.fail("load")


@pytest.mark.usefixtures("synced")
def test_load_of_template_with_merge_conflict(obs: FakeObs, cli: Cli) -> None:
    before = obs.live.read_bytes()
    cli.template_path.write_text("<<<<<<< HEAD\n{}\n=======\n")
    assert "template.json is not a valid JSON" in cli.fail("load")
    assert obs.live.read_bytes() == before


# Changes on both sides


def test_load_refuses_to_drop_changes_made_in_obs(
    obs: FakeObs, cli: Cli, synced: Json
) -> None:
    cli.edit_template(lambda template: template["scene_order"].reverse())
    hide_logo(synced)
    obs.write(synced)
    before = obs.live.read_bytes()

    error = cli.fail("load")

    assert "  ~ Front\n" in error
    assert "scene order" not in error
    assert obs.live.read_bytes() == before

    cli.run("load", "--force")
    assert is_logo_visible(obs.read())
    assert obs.live.with_name("main.json.before-load").read_bytes() == before


def test_save_refuses_to_drop_changes_from_git(
    obs: FakeObs, cli: Cli, synced: Json
) -> None:
    cli.edit_template(hide_logo)
    synced["scene_order"].reverse()
    obs.write(synced)

    error = cli.fail("save")

    assert "  ~ Front\n" in error
    assert "scene order" not in error
    assert not is_logo_visible(cli.read_template())

    cli.run("save", "--force")
    assert is_logo_visible(cli.read_template())
    assert cli.read_template()["scene_order"] == synced["scene_order"]


def test_same_changes_on_both_sides(obs: FakeObs, cli: Cli, synced: Json) -> None:
    cli.edit_template(hide_logo)
    hide_logo(synced)
    obs.write(synced)
    assert cli.run("load") == "OBS is up to date\n"
    assert cli.run("save") == "No changes to save\n"


@pytest.mark.usefixtures("synced")
def test_save_after_load(obs: FakeObs, cli: Cli) -> None:
    cli.edit_template(hide_logo)
    cli.run("load")
    edited = obs.read()
    edited["scene_order"].reverse()
    obs.write(edited)
    assert cli.run("save").splitlines()[1:] == ["  ~ scene order"]
    assert not is_logo_visible(cli.read_template())


# A new computer with its own scenes must not overwrite the template
def test_save_before_first_load(obs: FakeObs, cli: Cli, synced: Json) -> None:
    obs.live.with_name("main.json.last-sync").unlink()
    hide_logo(synced)
    obs.write(synced)
    assert "obs load" in cli.fail("save")
    assert is_logo_visible(cli.read_template())


# Running OBS


@pytest.mark.usefixtures("synced")
def test_load_restarts_obs(obs: FakeObs, cli: Cli) -> None:
    obs.start()
    cli.edit_template(hide_logo)
    cli.run("load")
    assert obs.running
    assert not is_logo_visible(obs.read())
    # In the background, the user keeps typing in the terminal
    assert obs.open_calls.read_text() == "-g -a OBS\n"


@pytest.mark.usefixtures("synced")
def test_load_checks_changes_that_obs_saves_on_exit(obs: FakeObs, cli: Cli) -> None:
    obs.start()
    obs.edit_unsaved(hide_logo)
    assert "  ~ Front\n" in cli.fail("load")
    assert obs.running
    assert not is_logo_visible(obs.read())


@pytest.mark.parametrize(
    ("events", "used"),
    [
        (["Virtual Camera Start"], "Virtual Camera"),
        (["Recording Start", "Virtual Camera Start", "Recording Stop"], "Virtual"),
        (["Recording Stop", "Recording Start"], "Recording"),
        (["Streaming Start"], "Streaming"),
        (["Virtual Camera Start", "Virtual Camera Stop"], None),
        ([], None),
    ],
)
@pytest.mark.usefixtures("synced")
def test_load_does_not_quit_used_obs(
    obs: FakeObs, cli: Cli, events: list[str], used: str | None
) -> None:
    older_log = obs.log.with_name("2026-12-23 09-00-00.txt")
    older_log.write_text("09:00:00.000: ==== Streaming Start ====\n")
    lines = [f"13:56:02.991: ==== {event} =======" for event in events]
    obs.log.write_text("\n".join(lines))
    obs.start()
    if used:
        assert used in cli.fail("load")
        assert not obs.quit_calls.exists()
    else:
        cli.run("load")
        assert obs.quit_calls.exists()
    assert obs.running


@pytest.mark.usefixtures("synced")
def test_load_when_obs_does_not_quit(
    obs: FakeObs, cli: Cli, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli.module, "QUIT_TIMEOUT_SEC", 0.1)
    write_shim(bin_dir, "osascript", "")
    obs.start()
    before = obs.live.read_bytes()
    cli.edit_template(hide_logo)
    assert "did not quit" in cli.fail("load")
    assert obs.live.read_bytes() == before


@pytest.mark.usefixtures("synced")
def test_save_gets_changes_from_running_obs(obs: FakeObs, cli: Cli) -> None:
    obs.start()
    obs.answer_save_requests()
    obs.edit_unsaved(hide_logo)
    cli.run("save")
    assert not is_logo_visible(cli.read_template())
    assert not obs.quit_calls.exists()


@pytest.mark.usefixtures("synced")
def test_save_when_obs_does_not_answer(
    obs: FakeObs, cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli.module, "SAVE_TIMEOUT_SEC", 0.1)
    obs.start()
    obs.edit_unsaved(hide_logo)
    assert "did not save" in cli.fail("save")
    assert is_logo_visible(cli.read_template())
    assert not list(obs.live.parent.glob("*save-request"))
