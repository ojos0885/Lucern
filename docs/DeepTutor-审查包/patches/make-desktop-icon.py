"""Build a clean multi-size Windows .ico (DIB frames + PNG 256).

Frames <= 128 px use uncompressed 32-bit BGRA DIBs (the layout every Windows
shell understands); the 256 px frame is a PNG payload.

The logo is placed on a rounded white plate so the pale pastel strokes stay
visible on both light and dark wallpapers.
"""
from __future__ import annotations
import io, struct, sys
from pathlib import Path
from PIL import Image, ImageDraw

SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
SS = 4  # supersampling factor for the plate

def rounded_plate(size, radius_ratio=0.22, border="#D5DAE1"):
    s = size * SS
    plate = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(plate)
    r = int(s * radius_ratio)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=r, fill=(255, 255, 255, 255))
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=r, outline=border, width=max(1, SS))
    return plate.resize((size, size), Image.LANCZOS)

def build(src, out):
    master = Image.open(src).convert("RGBA")
    bbox = master.getchannel("A").getbbox()
    if bbox:
        master = master.crop(bbox)
    frames = []
    for size in SIZES:
        plate = rounded_plate(size)
        pad = max(1, round(size * 0.12))
        inner = size - 2 * pad
        ratio = min(inner / master.width, inner / master.height)
        art = master.resize((max(1, round(master.width * ratio)), max(1, round(master.height * ratio))), Image.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(plate, (0, 0))
        canvas.paste(art, ((size - art.width) // 2, (size - art.height) // 2), art)
        payload = _png(canvas) if size >= 256 else _dib(canvas)
        frames.append((size, payload))
    header = struct.pack("<HHH", 0, 1, len(frames))
    directory = bytearray()
    offset = 6 + 16 * len(frames)
    payloads = bytearray()
    for size, payload in frames:
        directory += struct.pack("<BBBBHHII", size if size < 256 else 0, size if size < 256 else 0, 0, 0, 1, 32, len(payload), offset)
        payloads += payload
        offset += len(payload)
    Path(out).write_bytes(header + bytes(directory) + bytes(payloads))
    print(f"wrote {out} ({Path(out).stat().st_size} bytes, {len(frames)} frames)")

def _dib(img):
    w, h = img.size
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    rgba = img.convert("RGBA")
    px = bytearray()
    for y in range(h - 1, -1, -1):
        row = rgba.crop((0, y, w, y + 1)).tobytes()
        for x in range(w):
            r, g, b, a = row[x*4:x*4+4]
            px += bytes((b, g, r, a))
    mask_row = ((w + 31) // 32) * 4
    return header + bytes(px) + bytes(mask_row * h)

def _png(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "logo-src.png"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else here.parent / "deeptutor-v2.ico"
    build(src, out)
    Image.open(out).size = (256, 256)
    Image.open(out).load()
