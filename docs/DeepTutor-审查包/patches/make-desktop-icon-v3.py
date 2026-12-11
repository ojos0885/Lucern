"""Build the vivid DeepTutor desktop icon (v3).

The previous icon (v2) put the pale pastel logo on a white plate: readable, but
washed out on a dark wallpaper.  v3 switches the contrast direction: a saturated
blue→violet gradient plate with the mark knocked out in white.

Frames <= 128 px are 32-bit BGRA DIBs (what every Windows shell understands);
the 256 px frame is a PNG payload.

Usage:
    python make-desktop-icon-v3.py [source.png] [out.ico]
"""
from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
SS = 4  # supersampling for the plate

TOP = (64, 110, 235)      # indigo
BOTTOM = (132, 74, 232)   # violet
RADIUS_RATIO = 0.22
PAD_RATIO = 0.13          # breathing room inside the plate (tuned at 32 px)


def rounded_plate(size: int) -> Image.Image:
    s = size * SS
    grad = Image.new("RGB", (s, s))
    d = ImageDraw.Draw(grad)
    for y in range(s):
        t = y / max(1, s - 1)
        d.line(
            [(0, y), (s, y)],
            fill=tuple(int(TOP[i] + (BOTTOM[i] - TOP[i]) * t) for i in range(3)),
        )
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, s - 1, s - 1], radius=int(s * RADIUS_RATIO), fill=255
    )
    plate = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    plate.paste(grad, (0, 0), mask)
    rim = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(
        [0, 0, s - 1, s - 1],
        radius=int(s * RADIUS_RATIO),
        outline=(255, 255, 255, 64),
        width=max(1, SS),
    )
    plate = Image.alpha_composite(plate, Image.composite(rim, Image.new("RGBA", (s, s), (0, 0, 0, 0)), mask))
    return plate.resize((size, size), Image.LANCZOS)


def build(src: Path, out: Path) -> None:
    master = Image.open(src).convert("RGBA")
    bbox = master.getchannel("A").getbbox()
    if bbox:
        master = master.crop(bbox)

    frames: list[tuple[int, bytes]] = []
    for size in SIZES:
        canvas = rounded_plate(size)
        inner = size * (1 - 2 * PAD_RATIO)
        ratio = min(inner / master.width, inner / master.height)
        w = max(1, round(master.width * ratio))
        h = max(1, round(master.height * ratio))
        art = master.resize((w, h), Image.LANCZOS)

        white = Image.new("RGBA", (w, h), (255, 255, 255, 255))
        white.putalpha(art.getchannel("A"))

        layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        layer.alpha_composite(white, ((size - w) // 2, (size - h) // 2))
        canvas = Image.alpha_composite(canvas, layer)

        payload = _png(canvas) if size >= 256 else _dib(canvas)
        frames.append((size, payload))

    header = struct.pack("<HHH", 0, 1, len(frames))
    directory = bytearray()
    offset = 6 + 16 * len(frames)
    payloads = bytearray()
    for size, payload in frames:
        directory += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,
            size if size < 256 else 0,
            0, 0, 1, 32, len(payload), offset,
        )
        payloads += payload
        offset += len(payload)

    out.write_bytes(header + bytes(directory) + bytes(payloads))
    print(f"wrote {out} ({out.stat().st_size} bytes, {len(frames)} frames)")


def _dib(img: Image.Image) -> bytes:
    w, h = img.size
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    rgba = img.convert("RGBA")
    px = bytearray()
    for y in range(h - 1, -1, -1):
        row = rgba.crop((0, y, w, y + 1)).tobytes()
        for x in range(w):
            r, g, b, a = row[x * 4 : x * 4 + 4]
            px += bytes((b, g, r, a))
    mask_row = ((w + 31) // 32) * 4
    return header + bytes(px) + bytes(mask_row * h)


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "logo-src.png"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else here.parent / "deeptutor-v3.ico"
    build(src, out)
