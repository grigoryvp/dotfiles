import os
import struct
import subprocess
import sys
import wave
from pathlib import Path

import pytest
import speaker
from conftest import DIR


def test_discovery() -> None:
    result = subprocess.run(
        [sys.executable, str(DIR / "speaker.py")],
        input=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n',
        capture_output=True,
        check=True,
        timeout=5,
    )
    assert b'"name": "play"' in result.stdout


@pytest.mark.parametrize(
    "samples", [(100, -400, 200, 0), (0, 0, 0, 0), (-32768, 0, 1, 2)]
)
def test_play(home: Path, samples: tuple[int, ...]) -> None:
    path = home / "test.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, 24000, 0, "NONE", ""))
        wav.writeframes(struct.pack("<4h", *samples))
    original = path.read_bytes()
    output = home / "output"
    (home / "sounddevice.py").write_text("""
def play(data, samplerate, *, blocking):
    from pathlib import Path
    assert samplerate == 24000 and blocking and data.shape == (2, 2)
    data.tofile(Path.home() / "output")
""")
    result = subprocess.run(
        [sys.executable, str(DIR / "speaker.py")],
        input=b'{"id":1,"method":"tools/call","params":{"name":"play","arguments":{"path":"~/test.wav"}}}\n',
        env={**os.environ, "PYTHONPATH": str(home)},
        capture_output=True,
        timeout=10,
        check=True,
    )
    assert b"Played" in result.stdout
    peak = max(map(abs, samples)) or 1
    assert struct.unpack("=4f", output.read_bytes()) == pytest.approx(
        [s / peak for s in samples]
    )
    assert path.read_bytes() == original


def test_invalid_input(home: Path) -> None:
    path = home / "bad.wav"
    path.write_bytes(b"not audio")
    for args in (
        {},
        {"path": 1},
        {"path": "bad.wav"},
        {"path": str(home)},
        {"path": str(path)},
    ):
        assert speaker.play(args)["isError"]


def test_too_long(home: Path) -> None:
    path = home / "long.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 100, 0, "NONE", ""))
        wav.writeframes(bytes(2 * (speaker.MAX_SECONDS * 100 + 1)))
    result = speaker.play({"path": str(path)})
    assert result["isError"]
    assert "longer than" in result["content"][0]["text"]
