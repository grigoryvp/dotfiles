# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow"]
# ///
"""Renders the glyph atlas for matrix-orbit.shader: `uv run obs/matrix_atlas.py`.

Mirrored half-width katakana and a few digits and symbols, as in "The
Matrix" code rain. White on black: the shader reads the mask from red, as
the plugin's digital-rain example does.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc"
# Must match ATLAS_GRID in matrix-orbit.shader
GRID = 8
CELL = 128
# Small kana and the long vowel mark are left out: tiny or a bare dash
SMALL = set("ｧｨｩｪｫｬｭｮｯｰ")
KANA = [c for c in map(chr, range(0xFF66, 0xFF9E)) if c not in SMALL]
GLYPHS = KANA + list("0123456789Z:=*+<>|")


def main() -> None:
    assert len(GLYPHS) == GRID * GRID, len(GLYPHS)
    font = ImageFont.truetype(FONT, int(CELL * 0.8))
    atlas = Image.new("RGB", (GRID * CELL, GRID * CELL), "black")
    for i, glyph in enumerate(GLYPHS):
        cell = Image.new("RGB", (CELL, CELL), "black")
        left, top, right, bottom = font.getbbox(glyph)
        x = (CELL - (right - left)) / 2 - left
        y = (CELL - (bottom - top)) / 2 - top
        ImageDraw.Draw(cell).text((x, y), glyph, font=font, fill="white")
        cell = cell.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        atlas.paste(cell, ((i % GRID) * CELL, (i // GRID) * CELL))
    atlas.save(Path(__file__).with_name("matrix-glyphs.png"))


if __name__ == "__main__":
    main()
