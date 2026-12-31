#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2", "soundfile==0.13.1", "sounddevice==0.5.3"]
# ///
"""Play peak-normalized local audio through the default output device."""

from pathlib import Path

from stdio_tool import Message, Server, tool_error

# Leaves room for startup and decoding within requestTimeout of 1mcp/mcp.json.
MAX_SECONDS = 240
# Fits 48 kHz stereo of the maximum length, about 88 MiB as float32.
MAX_SAMPLES = MAX_SECONDS * 48000 * 2
TOOL = {
    "name": "play",
    "description": (
        "Play a local audio file (WAV, FLAC, MP3) on the default output device "
        f"and wait for completion, up to {MAX_SECONDS} seconds. Peak-normalizes to full scale in memory. "
        "Does not change the file or system volume."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Absolute file path or ~/…"}
        },
        "required": ["path"],
        "additionalProperties": False,
    },
}


def play(arguments: Message) -> Message:
    if set(arguments) != {"path"} or not isinstance(arguments["path"], str):
        return tool_error("Expected a single string argument: path")
    try:
        path = Path(arguments["path"]).expanduser()
        if not path.is_absolute() or not path.is_file():
            return tool_error("Expected an absolute path to a regular file")

        import numpy as np
        import soundfile as sf  # type: ignore[import-not-found,import-untyped]

        with sf.SoundFile(path) as source:
            rate = source.samplerate
            if len(source) > MAX_SECONDS * rate:
                return tool_error(f"Audio is longer than {MAX_SECONDS} seconds")
            limit = MAX_SAMPLES // source.channels
            samples = source.read(
                min(len(source), limit + 1), dtype="float32", always_2d=True
            )
        if len(samples) > limit:
            return tool_error(f"Decoded audio exceeds {MAX_SAMPLES} samples")
        if not samples.size or not np.isfinite(samples).all():
            return tool_error("Empty or invalid audio")
        # A single gain preserves the balance between channels.
        peak = max(abs(samples.min()), abs(samples.max()))
        if peak:
            samples /= peak

    except (OSError, ValueError, RuntimeError) as exc:
        return tool_error(str(exc))

    import sounddevice as sd  # type: ignore[import-not-found,import-untyped]

    try:
        sd.play(samples, rate, blocking=True)
    except (sd.PortAudioError, ValueError, OSError) as exc:
        return tool_error(str(exc))
    return {"content": [{"type": "text", "text": f"Played {path}"}]}


if __name__ == "__main__":
    Server("speaker", TOOL, play).main()
