import io
from dataclasses import dataclass
from typing import Literal

import mss
from PIL import Image

Format = Literal["jpeg", "png"]
# 1mcp rejects results over 4 MiB, and base64 adds a third
MAX_BYTES = 3_000_000


class CaptureError(Exception):
    pass


@dataclass
class Shot:
    data: bytes
    format: Format
    summary: str


def grab(display: int) -> Image.Image:
    with mss.MSS() as screen:
        # The first item of monitors is all of them together
        count = len(screen.monitors) - 1
        if display > count:
            raise CaptureError(f"No display {display}, there are {count}")
        monitor = screen.monitors[display] if display else screen.primary_monitor
        raw = screen.grab(monitor)
    return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


def render(
    image: Image.Image,
    region: tuple[int, int, int, int] | None,
    max_side: int,
    format: Format,
    quality: int,
) -> Shot:
    full = image.size
    if region:
        x, y, width, height = region
        box = (max(x, 0), max(y, 0), min(x + width, full[0]), min(y + height, full[1]))
        if box[0] >= box[2] or box[1] >= box[3]:
            raise CaptureError(
                f"The region is outside of the {full[0]}x{full[1]} screen"
            )
        image = image.crop(box)
    area = image.size
    if max_side:
        image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    if format == "jpeg":
        image.save(out, "JPEG", quality=quality)
    else:
        image.save(out, "PNG")
    data = out.getvalue()
    if len(data) > MAX_BYTES:
        raise CaptureError(
            f"The image takes {len(data)} bytes of {MAX_BYTES} allowed: use jpeg, "
            "a lower quality, a smaller max_side or a region"
        )
    summary = (
        f"Screen {full[0]}x{full[1]}, captured area {area[0]}x{area[1]}, "
        f"image {image.width}x{image.height}, {len(data)} bytes"
    )
    if image.getbbox() is None:
        summary += (
            ". The image is all black: the game may be in exclusive fullscreen, "
            "which can't be captured, unlike borderless windowed"
        )
    return Shot(data, format, summary)
