#!/usr/bin/env python
"""Build the approved DeepTutor "E" icon into every production size.

Source of truth: ``source/deeptutor-E-approved.png`` from the handoff package
(1254x1254 RGB: charcoal rounded card, blue-to-apricot line art).  This script
never invents artwork — it crops the light page margin, rebuilds clean alpha
around the card, derives a transparent "mark only" layer for dark surfaces, and
exports the sizes Windows and the browser actually ask for.

Large sizes use the original artwork.  16–32 px are re-composed from a flat card
plus the same strokes thickened by a few tenths of a pixel, because the real
gradient lines turn into a pale smear at taskbar size.

    python tools/dt-icon-build.py
    python tools/dt-icon-build.py --source <png> --out <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "tmp-icon-E" / "DeepTutor-icon-E-handoff-20261027" / "source" / "deeptutor-E-approved.png"
DEFAULT_OUT = ROOT / "brand"

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
# Up to this size the mark is re-composed with thickened strokes and no
# photographic gradient; above it the original artwork scales cleanly.
OPTICAL_MAX = 32
CARD_RGB = (41, 37, 34)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_source(path: Path) -> tuple[np.ndarray, tuple[int, int, int, int], int]:
    image = Image.open(path).convert("RGB")
    array = np.asarray(image).astype(np.int16)
    page = array[3, 3]
    differs = np.abs(array - page).sum(axis=2) > 24
    ys, xs = np.where(differs)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    radius = 0
    for y in range(box[1], box[1] + 400):
        if differs[y, box[0] + 6]:
            radius = y - box[1]
            break
    return array, box, radius


def rounded_alpha(size: tuple[int, int], radius: float, inset: float = 0.0, supersample: int = 4) -> Image.Image:
    width, height = size
    mask = Image.new("L", (width * supersample, height * supersample), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (inset * supersample, inset * supersample, width * supersample - inset * supersample, height * supersample - inset * supersample),
        radius=max(1.0, radius) * supersample,
        fill=255,
    )
    return mask.resize(size, Image.LANCZOS)


def card_layer(array: np.ndarray, box: tuple[int, int, int, int], radius: int) -> Image.Image:
    """Card crop with a fresh rounded alpha (removes the light page fringe)."""
    crop = Image.fromarray(array[box[1] : box[3], box[0] : box[2]].astype(np.uint8), "RGB").convert("RGBA")
    crop.putalpha(rounded_alpha(crop.size, radius, inset=1.0))
    return crop


def _page_region(luminance: np.ndarray, iterations: int = 96) -> np.ndarray:
    """Page-coloured pixels reachable from the crop border (4-connected grow)."""
    candidate = luminance > 200.0
    region = np.zeros_like(candidate)
    region[0, :] = candidate[0, :]
    region[-1, :] = candidate[-1, :]
    region[:, 0] = candidate[:, 0]
    region[:, -1] = candidate[:, -1]
    for _ in range(iterations):
        grown = region.copy()
        grown[1:, :] |= region[:-1, :]
        grown[:-1, :] |= region[1:, :]
        grown[:, 1:] |= region[:, :-1]
        grown[:, :-1] |= region[:, 1:]
        grown &= candidate
        if np.array_equal(grown, region):
            break
        region = grown
    return region


def mark_layer(array: np.ndarray, box: tuple[int, int, int, int], radius: int) -> Image.Image:
    """Transparent line art, card and card edge removed."""
    crop = array[box[1] : box[3], box[0] : box[2]].astype(np.float32)
    luminance = crop.mean(axis=2)
    alpha = np.clip((luminance - 100.0) / (142.0 - 100.0), 0.0, 1.0)
    card = np.array(CARD_RGB, dtype=np.float32)
    safe = np.maximum(alpha, 1e-3)[..., None]
    colour = np.clip((crop - card * (1.0 - alpha[..., None])) / safe, 0.0, 255.0)
    rgba = np.dstack([colour, alpha * 255.0]).astype(np.uint8)
    mark = Image.fromarray(rgba, "RGBA")
    # The card sits on a near-white page and carries a bright 1-2 px rim, so drop
    # everything reachable from the border through page-coloured pixels (a fitted
    # rounded rect was off by a few px along the arcs and left a white halo).
    inner = np.where(_page_region(luminance), 0, 255).astype(np.uint8)
    inner_img = ImageOps.expand(Image.fromarray(inner, "L"), border=4, fill=0)
    inner_img = inner_img.filter(ImageFilter.MinFilter(9)).crop((4, 4, 4 + mark.width, 4 + mark.height))
    alpha_px = np.asarray(mark.getchannel("A")).astype(np.float32) * (np.asarray(inner_img).astype(np.float32) / 255.0)
    alpha_px[alpha_px < 26.0] = 0.0
    mark.putalpha(Image.fromarray(alpha_px.astype(np.uint8), "L"))
    return mark


def square_canvas(layer: Image.Image, fraction: float, size: int) -> Image.Image:
    side = max(layer.size)
    canvas_side = int(round(side / fraction))
    canvas = Image.new("RGBA", (canvas_side, canvas_side), (0, 0, 0, 0))
    canvas.paste(layer, ((canvas_side - layer.width) // 2, (canvas_side - layer.height) // 2))
    return canvas.resize((size, size), Image.LANCZOS)


def dilate(alpha: Image.Image, radius: float) -> Image.Image:
    if radius <= 0:
        return alpha
    blurred = alpha.filter(ImageFilter.GaussianBlur(max(0.35, radius * 0.5)))
    lookup = [min(255, int(min(1.0, (value / 255.0) ** 0.5) * 1.16 * 255)) for value in range(256)]
    return blurred.point(lookup)


def card_tile(size: int, radius_frac: float = 0.168) -> Image.Image:
    """Flat charcoal rounded card (same colour as the approved artwork)."""
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tile.paste(Image.new("RGBA", (size, size), CARD_RGB + (255,)), (0, 0))
    mask = rounded_alpha((size, size), radius_frac * size, supersample=4)
    return Image.composite(tile, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask)


def compose_frame(mark: Image.Image, size: int, mark_fraction: float, thicken: float = 0.0) -> Image.Image:
    work = size * 6
    frame = card_tile(work)
    layer = square_canvas(mark, mark_fraction, work)
    if thicken > 0:
        # Two-stage: drop hairlines first, then thicken what survives, so 16 px
        # does not turn into a pale smear.
        half = layer.resize((work // 2, work // 2), Image.LANCZOS)
        half.putalpha(dilate(half.getchannel("A"), thicken * 0.5))
        layer = half.resize((work, work), Image.LANCZOS)
    frame.alpha_composite(layer)
    return frame.resize((size, size), Image.LANCZOS)


def small_frame(mark: Image.Image, size: int) -> Image.Image:
    """Optical frame: bigger art and almost no thickening, so 16 px keeps the gap."""
    if size <= 20:
        return compose_frame(mark, size, 0.98, 0.03)
    return compose_frame(mark, size, 0.94, 0.05)


def large_frame(mark: Image.Image, size: int) -> Image.Image:
    return compose_frame(mark, size, 0.92)


def ico_container(frames: Iterable[Image.Image]) -> bytes:
    """32-bit ICO: DIB payload for <=128 px, PNG above (best shell compatibility)."""
    payloads: list[tuple[int, bytes]] = []
    for frame in sorted(frames, key=lambda f: f.width):
        size = frame.size[0]
        if size >= 256:
            import io

            buffer = io.BytesIO()
            frame.save(buffer, format="PNG", optimize=True)
            payloads.append((size, buffer.getvalue()))
            continue
        rgba = frame.convert("RGBA")
        pixels = np.asarray(rgba)
        height = width = size
        xor = np.zeros((height, width, 4), dtype=np.uint8)
        xor[..., 0] = pixels[..., 2]  # B
        xor[..., 1] = pixels[..., 1]  # G
        xor[..., 2] = pixels[..., 0]  # R
        xor[..., 3] = pixels[..., 3]  # A
        xor = xor[::-1]  # bottom-up
        and_mask = np.zeros((height, (width + 31) // 32 * 4), dtype=np.uint8)
        header = struct.pack("<IiiHHIIiiII", 40, width, height * 2, 1, 32, 0, len(xor) + len(and_mask), 0, 0, 0, 0)
        payloads.append((size, header + xor.tobytes() + and_mask.tobytes()))

    out = bytearray(struct.pack("<HHH", 0, 1, len(payloads)))
    offset = 6 + 16 * len(payloads)
    for size, payload in payloads:
        out += struct.pack("<BBBBHHII", 0 if size >= 256 else size, 0 if size >= 256 else size, 0, 0, 1, 32, len(payload), offset)
        offset += len(payload)
    for _size, payload in payloads:
        out += payload
    return bytes(out)


def write_ico(frames: Iterable[Image.Image], path: Path) -> None:
    path.write_bytes(ico_container(frames))


def contact_sheet(frames: dict[int, Image.Image], path: Path) -> None:
    sizes = (16, 20, 24, 32, 40, 48)
    pad = 14
    cell = max(sizes) + pad * 2
    width = cell * len(sizes)
    sheet = Image.new("RGB", (width, cell * 2), (255, 255, 255))
    sheet.paste(Image.new("RGB", (width, cell), (32, 32, 32)), (0, cell))
    for index, size in enumerate(sizes):
        frame = frames[size]
        x = index * cell + (cell - size) // 2
        sheet.paste(frame, (x, (cell - size) // 2), frame)
        sheet.paste(frame, (x, cell + (cell - size) // 2), frame)
    sheet.save(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    if not args.source.exists():
        raise SystemExit(f"source not found: {args.source}")
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    array, box, radius = load_source(args.source)
    card = card_layer(array, box, radius)
    mark = mark_layer(array, box, radius)
    print(f"source {args.source.name}  card {box[2]-box[0]}x{box[3]-box[1]}  radius~{radius}")

    written: list[Path] = []
    frames = {size: (small_frame(mark, size) if size <= OPTICAL_MAX else large_frame(mark, size)) for size in ICO_SIZES}

    def emit(image: Image.Image, name: str) -> None:
        image.save(out / name)
        written.append(out / name)

    emit(compose_frame(mark, 1024, 0.94), "deeptutor-E-master-1024.png")
    for size in (512, 256):
        emit(compose_frame(mark, size, 0.94), f"deeptutor-E-{size}.png")
    emit(square_canvas(mark, 0.94, 1024), "deeptutor-E-mark-1024.png")

    write_ico(frames.values(), out / "deeptutor-e-v1.ico")
    written.append(out / "deeptutor-e-v1.ico")

    for size in (16, 32):
        emit(frames[size], f"favicon-{size}x{size}.png")
    write_ico([frames[16], frames[32], frames[48]], out / "favicon.ico")
    written.append(out / "favicon.ico")

    apple = Image.new("RGB", (180, 180), CARD_RGB)
    tile = compose_frame(mark, 180, 0.99)
    apple.paste(tile, (0, 0), tile)
    emit(apple, "apple-touch-icon.png")

    for size in (192, 512):
        emit(compose_frame(mark, size, 0.94), f"icon-{size}.png")

    # In-app 20–22 px slot next to the wordmark, and the splash mark.
    emit(compose_frame(mark, 256, 0.96), "logo.png")
    emit(square_canvas(mark, 0.92, 256), "splash-mark.png")
    emit(compose_frame(mark, 256, 0.96), "splash-tile.png")

    contact_sheet(frames, out / "taskbar-size-preview.png")
    written.append(out / "taskbar-size-preview.png")

    manifest = {
        "source": str(args.source),
        "source_sha256": sha256(args.source),
        "card_box": list(box),
        "corner_radius": radius,
        "card_rgb": list(CARD_RGB),
        "ico_sizes": list(ICO_SIZES),
        "files": [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)} for p in written],
    }
    (out / "build-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for entry in manifest["files"]:
        print(f"  {entry['bytes']:>8}  {entry['sha256'][:16]}  {entry['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
