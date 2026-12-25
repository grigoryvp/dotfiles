"""The Lua scripts and template.py agree on names they share."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from conftest import DIR, Cli, FakeObs

OBS_STUB = """
obslua = {
  timer_add = function(poll) poll() end,
  obs_frontend_save = function() print("saved") end,
}
dofile(arg[1])
script_load()
"""


@pytest.mark.parametrize("requested", [True, False])
def test_save_request(obs: FakeObs, cli: Cli, tmp_path: Path, requested: bool) -> None:
    request: Path = cli.module.SAVE_REQUEST
    assert request.parent == obs.live.parent
    if requested:
        request.touch()
    stub = tmp_path / "stub.lua"
    stub.write_text(OBS_STUB)
    lua = ["lua", str(stub), str(DIR / "save-on-request.lua")]
    result = subprocess.run(lua, check=True, capture_output=True, text=True)
    assert result.stdout == ("saved\n" if requested else "")
    assert not request.exists()


def test_parked_sources(cli: Cli) -> None:
    lua = (DIR / "capture-on-demand.lua").read_text()
    constants = dict(re.findall(r'^local (\w+) = "(.+)"$', lua, re.MULTILINE))
    assert constants["AUDIO_ID"] == cli.module.AUDIO_CAPTURE_ID
    assert constants["PARKED_AUDIO_KEY"] == cli.module.PARKED_AUDIO_KEY
    assert constants["PARKED_DISPLAY_KEY"] == cli.module.PARKED_DISPLAY_KEY
    assert constants["SCREEN_ID"] in cli.module.DEVICE_SETTINGS

    saved = set(re.findall(r'obs_data_set_\w+\((?:data|entry), "(\w+)"', lua))
    read = {*cli.module.PARKED_ITEM_KEYS, "scene", "order", "source", "items"}
    assert saved == read - {"name", "source_uuid"}
