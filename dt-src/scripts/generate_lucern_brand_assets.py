#!/usr/bin/env python3
"""Single-source-of-truth brand asset generator for Lucern (澄灯).

Canonical emblem ("Beacon over Open Folio · 澄灯照卷"):
- Warm matte obsidian squircle tile (or warm archival ivory for light mode)
- Upper focal symbol: razor-sharp 4-point champagne-amber Lucern beacon star
- Lower architectural anchor: calm horizontal open book folio + brushed-gold base rules
- Zero ambiguity, balanced negative space, crisp from 16px favicon to 512px splash.

Generates:
- Canonical vector SVGs (`lucern-mark.svg`, `lucern-mark-light.svg`, `lucern-wordmark.svg`)
- Studio-grade supersampled raster PNGs (16/32/48/128/180/192/256/512 + horizontal wordmark)
- Multi-size Windows `.ico` (16/24/32/48/64/128/256)
- Apple `.icns` container (`ic07`/`ic08`/`ic09`/`ic10`)
"""

from __future__ import annotations

import io
import math
import struct
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_PUBLIC = REPO_ROOT / "dt-src" / "web" / "public"
WEB_BRAND = WEB_PUBLIC / "brand"
DESKTOP_ASSETS = REPO_ROOT / "dt-src" / "apps" / "desktop" / "assets"
LOCAL_LAUNCHER_NATIVE = (
    REPO_ROOT / "dt-src" / "apps" / "desktop" / "platforms" / "windows-x64" / "local-launcher" / "native"
)
CLIPPER_ICONS = REPO_ROOT / "dt-src" / "apps" / "browser-clipper" / "icons"

# Canonical 64x64 Lucern (澄灯) geometry — shared 1:1 with LucernLogoMark.tsx & Desktop index.html
STAR_PATH = (
    "M32 11.5 "
    "Q33.7 21.8 43.8 23.5 "
    "Q33.7 25.2 32 35.5 "
    "Q30.3 25.2 20.2 23.5 "
    "Q30.3 21.8 32 11.5 Z"
)
LEFT_FOLIO_PATH = (
    "M13.5 39.2 "
    "C19.6 39.2 25.6 40.4 30.2 43.2 "
    "L30.2 49.4 "
    "C25.5 46.7 19.6 45.6 13.5 45.6 Z"
)
RIGHT_FOLIO_PATH = (
    "M50.5 39.2 "
    "C44.4 39.2 38.4 40.4 33.8 43.2 "
    "L33.8 49.4 "
    "C38.5 46.7 44.4 45.6 50.5 45.6 Z"
)
LEFT_BASE_PATH = (
    "M15.8 48.0 "
    "C21.0 48.2 26.0 49.3 30.2 51.5 "
    "L30.2 53.3 "
    "C25.8 51.1 20.9 50.0 15.8 49.8 Z"
)
RIGHT_BASE_PATH = (
    "M48.2 48.0 "
    "C43.0 48.2 38.0 49.3 33.8 51.5 "
    "L33.8 53.3 "
    "C38.2 51.1 43.1 50.0 48.2 49.8 Z"
)

LUCERN_DARK_SVG = f"""<svg width="512" height="512" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="lucernBg" x1="8" y1="4" x2="56" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#25211C"/>
      <stop offset="52%" stop-color="#181512"/>
      <stop offset="100%" stop-color="#100F0D"/>
    </linearGradient>
    <radialGradient id="lucernAura" cx="50%" cy="38%" r="42%">
      <stop offset="0%" stop-color="#FBE09F" stop-opacity="0.34"/>
      <stop offset="52%" stop-color="#E59A3C" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="#100F0D" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="lucernStar" x1="22" y1="12" x2="42" y2="36" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFF8E3"/>
      <stop offset="48%" stop-color="#F6C86E"/>
      <stop offset="100%" stop-color="#DF8E2B"/>
    </linearGradient>
    <linearGradient id="lucernPages" x1="14" y1="39" x2="50" y2="50" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FCF9F2"/>
      <stop offset="100%" stop-color="#E4D7C1"/>
    </linearGradient>
    <linearGradient id="lucernBase" x1="16" y1="48" x2="48" y2="53" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#C87D28"/>
      <stop offset="50%" stop-color="#E8A245"/>
      <stop offset="100%" stop-color="#C87D28"/>
    </linearGradient>
  </defs>
  <rect x="2" y="2" width="60" height="60" rx="15" fill="url(#lucernBg)" stroke="#5C4B37" stroke-opacity="0.62" stroke-width="1.25"/>
  <circle cx="32" cy="24" r="24" fill="url(#lucernAura)"/>
  <path d="{STAR_PATH}" fill="url(#lucernStar)"/>
  <path d="{LEFT_FOLIO_PATH}" fill="url(#lucernPages)"/>
  <path d="{RIGHT_FOLIO_PATH}" fill="url(#lucernPages)"/>
  <path d="{LEFT_BASE_PATH}" fill="url(#lucernBase)" fill-opacity="0.88"/>
  <path d="{RIGHT_BASE_PATH}" fill="url(#lucernBase)" fill-opacity="0.88"/>
</svg>
"""

LUCERN_LIGHT_SVG = f"""<svg width="512" height="512" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="lucernLightBg" x1="6" y1="4" x2="58" y2="60" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFDF8"/>
      <stop offset="100%" stop-color="#F3ECE0"/>
    </linearGradient>
    <linearGradient id="lucernLightStar" x1="22" y1="12" x2="42" y2="36" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#F6C86E"/>
      <stop offset="50%" stop-color="#E08F2B"/>
      <stop offset="100%" stop-color="#B86214"/>
    </linearGradient>
  </defs>
  <rect x="2" y="2" width="60" height="60" rx="15" fill="url(#lucernLightBg)" stroke="#785323" stroke-opacity="0.18" stroke-width="1.25"/>
  <path d="{STAR_PATH}" fill="url(#lucernLightStar)"/>
  <path d="{LEFT_FOLIO_PATH}" fill="#1E1B18"/>
  <path d="{RIGHT_FOLIO_PATH}" fill="#1E1B18"/>
  <path d="{LEFT_BASE_PATH}" fill="#C87D28" fill-opacity="0.78"/>
  <path d="{RIGHT_BASE_PATH}" fill="#C87D28" fill-opacity="0.78"/>
</svg>
"""

LUCERN_WORDMARK_SVG = f"""<svg width="640" height="160" viewBox="0 0 640 160" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="wmBg" x1="0" y1="0" x2="640" y2="160" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#221F1B"/>
      <stop offset="100%" stop-color="#11100E"/>
    </linearGradient>
    <linearGradient id="wmStar" x1="22" y1="12" x2="42" y2="36" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFF8E3"/>
      <stop offset="48%" stop-color="#F6C86E"/>
      <stop offset="100%" stop-color="#DF8E2B"/>
    </linearGradient>
    <linearGradient id="wmPages" x1="14" y1="39" x2="50" y2="50" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FCF9F2"/>
      <stop offset="100%" stop-color="#E4D7C1"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="632" height="152" rx="30" fill="url(#wmBg)" stroke="#E59A3C" stroke-opacity="0.28" stroke-width="2"/>
  <g transform="translate(26 22) scale(1.8125)">
    <path d="{STAR_PATH}" fill="url(#wmStar)"/>
    <path d="{LEFT_FOLIO_PATH}" fill="url(#wmPages)"/>
    <path d="{RIGHT_FOLIO_PATH}" fill="url(#wmPages)"/>
    <path d="{LEFT_BASE_PATH}" fill="#E59A3C" fill-opacity="0.88"/>
    <path d="{RIGHT_BASE_PATH}" fill="#E59A3C" fill-opacity="0.88"/>
  </g>
  <text x="168" y="96" fill="#FBF8F1" font-family="Georgia, 'Times New Roman', serif" font-size="64" font-weight="600" letter-spacing="3">Lucern</text>
  <text x="172" y="128" fill="#E9A74D" font-family="Segoe UI, system-ui, sans-serif" font-size="17" font-weight="500" letter-spacing="4">A QUIET LIGHT FOR DEEP MINDS</text>
</svg>
"""


def _quad(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    steps: int = 28,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _cubic(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 28,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def _mirror(pts: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    return [(64.0 - x, y) for x, y in pts]


def _scale(pts: Iterable[tuple[float, float]], size: int) -> list[tuple[float, float]]:
    s = size / 64.0
    return [(x * s, y * s) for x, y in pts]


def _star_pts() -> list[tuple[float, float]]:
    pts = [(32.0, 11.5)]
    pts.extend(_quad((32.0, 11.5), (33.7, 21.8), (43.8, 23.5)))
    pts.extend(_quad((43.8, 23.5), (33.7, 25.2), (32.0, 35.5)))
    pts.extend(_quad((32.0, 35.5), (30.3, 25.2), (20.2, 23.5)))
    pts.extend(_quad((20.2, 23.5), (30.3, 21.8), (32.0, 11.5)))
    return pts


def _left_folio_pts() -> list[tuple[float, float]]:
    pts = [(13.5, 39.2)]
    pts.extend(_cubic((13.5, 39.2), (19.6, 39.2), (25.6, 40.4), (30.2, 43.2)))
    pts.append((30.2, 49.4))
    pts.extend(_cubic((30.2, 49.4), (25.5, 46.7), (19.6, 45.6), (13.5, 45.6)))
    return pts


def _left_base_pts() -> list[tuple[float, float]]:
    pts = [(15.8, 48.0)]
    pts.extend(_cubic((15.8, 48.0), (21.0, 48.2), (26.0, 49.3), (30.2, 51.5)))
    pts.append((30.2, 53.3))
    pts.extend(_cubic((30.2, 53.3), (25.8, 51.1), (20.9, 50.0), (15.8, 49.8)))
    return pts


def _make_linear_gradient(
    width: int,
    height: int,
    stops: list[tuple[float, tuple[int, int, int]]],
    angle_deg: float = 135.0,
) -> Image.Image:
    gw, gh = 256, 256
    rad = math.radians(angle_deg)
    dx, dy = math.cos(rad), math.sin(rad)
    corners = [(0, 0), (gw - 1, 0), (0, gh - 1), (gw - 1, gh - 1)]
    projs = [x * dx + y * dy for x, y in corners]
    p_min, p_max = min(projs), max(projs)
    span = max(p_max - p_min, 1e-6)

    def sample_color(t: float) -> tuple[int, int, int]:
        t = max(0.0, min(1.0, t))
        for idx in range(len(stops) - 1):
            t0, c0 = stops[idx]
            t1, c1 = stops[idx + 1]
            if t <= t1:
                u = (t - t0) / max(t1 - t0, 1e-6)
                return (
                    int(round(c0[0] + (c1[0] - c0[0]) * u)),
                    int(round(c0[1] + (c1[1] - c0[1]) * u)),
                    int(round(c0[2] + (c1[2] - c0[2]) * u)),
                )
        return stops[-1][1]

    buf = bytearray(gw * gh * 3)
    pos = 0
    for y in range(gh):
        yd = y * dy - p_min
        for x in range(gw):
            t = (x * dx + yd) / span
            r, g, b = sample_color(t)
            buf[pos] = r
            buf[pos + 1] = g
            buf[pos + 2] = b
            pos += 3
    small = Image.frombytes("RGB", (gw, gh), bytes(buf))
    return small.resize((width, height), Image.Resampling.BILINEAR).convert("RGBA")


def _make_radial_glow(
    size: int,
    center: tuple[float, float],
    radius: float,
    rgb: tuple[int, int, int],
    max_alpha: int,
) -> Image.Image:
    gw = 256
    cx, cy = center[0] * gw / 64.0, center[1] * gw / 64.0
    rad = max(radius * gw / 64.0, 1.0)
    buf = bytearray(gw * gw * 4)
    pos = 0
    r, g, b = rgb
    for y in range(gw):
        dy = y - cy
        for x in range(gw):
            dist = math.hypot(x - cx, dy) / rad
            if dist >= 1.0:
                a = 0
            else:
                falloff = (1.0 - dist * dist) ** 2.1
                a = int(round(max_alpha * falloff))
            buf[pos] = r
            buf[pos + 1] = g
            buf[pos + 2] = b
            buf[pos + 3] = a
            pos += 4
    small = Image.frombytes("RGBA", (gw, gw), bytes(buf))
    return small.resize((size, size), Image.Resampling.BILINEAR)


def _apply_mask(layer: Image.Image, mask: Image.Image) -> Image.Image:
    out = layer.copy()
    alpha = ImageChops.multiply(out.getchannel("A"), mask)
    out.putalpha(alpha)
    return out


def render_lucern_icon(size: int = 1024, *, light: bool = False) -> Image.Image:
    """Render the studio-grade Lucern squircle icon (dark obsidian or light archival)."""
    ss = max(size * 2, 1024)
    s = ss / 64.0

    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    # 1. Squircle Tile
    tile_mask = Image.new("L", (ss, ss), 0)
    td = ImageDraw.Draw(tile_mask)
    pad = 2.0 * s
    radius = 15.0 * s
    td.rounded_rectangle([pad, pad, ss - pad, ss - pad], radius=radius, fill=255)

    if light:
        bg_grad = _make_linear_gradient(
            ss,
            ss,
            [(0.0, (255, 253, 248)), (1.0, (243, 236, 224))],
            angle_deg=142.0,
        )
    else:
        bg_grad = _make_linear_gradient(
            ss,
            ss,
            [(0.0, (41, 37, 32)), (0.48, (25, 22, 19)), (1.0, (15, 14, 12))],
            angle_deg=142.0,
        )
    canvas = Image.alpha_composite(canvas, _apply_mask(bg_grad, tile_mask))

    # Rim bevel
    rim_mask = Image.new("L", (ss, ss), 0)
    rd = ImageDraw.Draw(rim_mask)
    rd.rounded_rectangle(
        [pad, pad, ss - pad, ss - pad],
        radius=radius,
        outline=255,
        width=max(2, int(round(1.25 * s))),
    )
    if light:
        rim_layer = _apply_mask(Image.new("RGBA", (ss, ss), (120, 83, 35, 52)), rim_mask)
    else:
        rim_grad = _make_linear_gradient(
            ss,
            ss,
            [(0.0, (116, 97, 74)), (0.55, (64, 53, 41)), (1.0, (34, 29, 24))],
            angle_deg=155.0,
        )
        rim_layer = _apply_mask(rim_grad, rim_mask)
        rim_layer.putalpha(rim_layer.getchannel("A").point(lambda a: int(a * 0.72)))
    canvas = Image.alpha_composite(canvas, rim_layer)

    # 2. Warm Ambient Lantern Aura behind the 4-point beacon star
    if not light:
        aura = _make_radial_glow(ss, (32.0, 24.0), 25.0, (250, 204, 118), max_alpha=88)
        canvas = Image.alpha_composite(canvas, _apply_mask(aura, tile_mask))

    # 3. Horizontal Open Folio (two crisp angled pages)
    folio_mask = Image.new("L", (ss, ss), 0)
    fd = ImageDraw.Draw(folio_mask)
    left_folio = _left_folio_pts()
    right_folio = _mirror(left_folio)
    fd.polygon(_scale(left_folio, ss), fill=255)
    fd.polygon(_scale(right_folio, ss), fill=255)

    if light:
        folio_fill = Image.new("RGBA", (ss, ss), (30, 27, 24, 255))
    else:
        folio_fill = _make_linear_gradient(
            ss,
            ss,
            [(0.0, (252, 249, 242)), (1.0, (226, 213, 190))],
            angle_deg=110.0,
        )
    canvas = Image.alpha_composite(canvas, _apply_mask(folio_fill, folio_mask))

    # 4. Delicate brushed-gold hardcover accent rules beneath the open pages
    base_mask = Image.new("L", (ss, ss), 0)
    bd = ImageDraw.Draw(base_mask)
    left_base = _left_base_pts()
    right_base = _mirror(left_base)
    bd.polygon(_scale(left_base, ss), fill=255)
    bd.polygon(_scale(right_base, ss), fill=255)
    base_grad = _make_linear_gradient(
        ss,
        ss,
        [(0.0, (196, 122, 38)), (0.5, (238, 170, 74)), (1.0, (196, 122, 38))],
        angle_deg=0.0,
    )
    base_layer = _apply_mask(base_grad, base_mask)
    base_layer.putalpha(base_layer.getchannel("A").point(lambda a: int(a * (0.78 if light else 0.90))))
    canvas = Image.alpha_composite(canvas, base_layer)

    # 5. Luminous 4-Point Lucern Beacon Star
    star_mask = Image.new("L", (ss, ss), 0)
    sd = ImageDraw.Draw(star_mask)
    sd.polygon(_scale(_star_pts(), ss), fill=255)

    if not light:
        star_glow_a = star_mask.filter(ImageFilter.GaussianBlur(radius=2.2 * s)).point(lambda a: int(a * 0.62))
        star_glow = Image.new("RGBA", (ss, ss), (255, 206, 114, 255))
        star_glow.putalpha(star_glow_a)
        canvas = Image.alpha_composite(canvas, _apply_mask(star_glow, tile_mask))

    if light:
        star_grad = _make_linear_gradient(
            ss,
            ss,
            [(0.0, (246, 200, 110)), (0.5, (224, 143, 43)), (1.0, (184, 98, 20))],
            angle_deg=135.0,
        )
    else:
        star_grad = _make_linear_gradient(
            ss,
            ss,
            [(0.0, (255, 249, 228)), (0.48, (248, 204, 116)), (1.0, (222, 140, 42))],
            angle_deg=135.0,
        )
    canvas = Image.alpha_composite(canvas, _apply_mask(star_grad, star_mask))

    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for font_path in candidates:
        p = Path(font_path)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_lucern_wordmark(width: int = 640, height: int = 160) -> Image.Image:
    w2, h2 = width * 2, height * 2
    canvas = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    mask = Image.new("L", (w2, h2), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([8, 8, w2 - 8, h2 - 8], radius=56, fill=255)
    bg = _make_linear_gradient(
        w2,
        h2,
        [(0.0, (36, 33, 29)), (1.0, (17, 16, 14))],
        angle_deg=155.0,
    )
    canvas = Image.alpha_composite(canvas, _apply_mask(bg, mask))

    border = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border)
    bd.rounded_rectangle([8, 8, w2 - 8, h2 - 8], radius=56, outline=(229, 154, 60, 86), width=4)
    canvas = Image.alpha_composite(canvas, border)

    icon_img = render_lucern_icon(232)
    canvas.alpha_composite(icon_img, (48, (h2 - 232) // 2))

    title_font = _load_font(
        [
            r"C:\Windows\Fonts\georgiab.ttf",
            r"C:\Windows\Fonts\georgia.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
        ],
        122,
    )
    sub_font = _load_font(
        [
            r"C:\Windows\Fonts\seguisb.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
        ],
        34,
    )
    td = ImageDraw.Draw(canvas)
    td.text((322, 62), "Lucern", font=title_font, fill=(251, 248, 241, 255))
    td.text((328, 212), "A QUIET LIGHT FOR DEEP MINDS", font=sub_font, fill=(233, 167, 77, 235))
    return canvas.resize((width, height), Image.Resampling.LANCZOS)


def write_icns(dest: Path, master_1024: Image.Image) -> None:
    chunks: list[bytes] = []
    for tag, size in [
        (b"ic07", 128),
        (b"ic08", 256),
        (b"ic09", 512),
        (b"ic10", 1024),
    ]:
        resized = master_1024 if size == 1024 else master_1024.resize((size, size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        payload = buf.getvalue()
        chunks.append(struct.pack(">4sI", tag, 8 + len(payload)) + payload)
    body = b"".join(chunks)
    header = struct.pack(">4sI", b"icns", 8 + len(body))
    dest.write_bytes(header + body)


def main() -> None:
    WEB_BRAND.mkdir(parents=True, exist_ok=True)
    DESKTOP_ASSETS.mkdir(parents=True, exist_ok=True)
    LOCAL_LAUNCHER_NATIVE.mkdir(parents=True, exist_ok=True)
    CLIPPER_ICONS.mkdir(parents=True, exist_ok=True)

    (WEB_BRAND / "lucern-mark.svg").write_text(LUCERN_DARK_SVG, encoding="utf-8")
    (WEB_BRAND / "lucern-mark-light.svg").write_text(LUCERN_LIGHT_SVG, encoding="utf-8")
    (WEB_BRAND / "lucern-wordmark.svg").write_text(LUCERN_WORDMARK_SVG, encoding="utf-8")

    img_1024 = render_lucern_icon(1024)
    img_light_512 = render_lucern_icon(512, light=True)
    img_512 = img_1024.resize((512, 512), Image.Resampling.LANCZOS)
    img_256 = img_1024.resize((256, 256), Image.Resampling.LANCZOS)
    img_192 = img_1024.resize((192, 192), Image.Resampling.LANCZOS)
    img_180 = img_1024.resize((180, 180), Image.Resampling.LANCZOS)
    img_128 = img_1024.resize((128, 128), Image.Resampling.LANCZOS)
    img_48 = img_1024.resize((48, 48), Image.Resampling.LANCZOS)
    img_32 = img_1024.resize((32, 32), Image.Resampling.LANCZOS)
    img_16 = img_1024.resize((16, 16), Image.Resampling.LANCZOS)
    img_wordmark = render_lucern_wordmark(640, 160)

    for target, img in [
        (WEB_BRAND / "favicon-16x16.png", img_16),
        (WEB_PUBLIC / "favicon-16x16.png", img_16),
        (WEB_BRAND / "favicon-32x32.png", img_32),
        (WEB_PUBLIC / "favicon-32x32.png", img_32),
        (WEB_BRAND / "apple-touch-icon.png", img_180),
        (WEB_PUBLIC / "apple-touch-icon.png", img_180),
        (WEB_BRAND / "lucern-192.png", img_192),
        (WEB_BRAND / "lucern-512.png", img_512),
        (WEB_BRAND / "logo.png", img_512),
        (WEB_BRAND / "color-logo.png", img_512),
        (WEB_BRAND / "black-logo.png", img_light_512),
        (WEB_PUBLIC / "logo.png", img_512),
        (WEB_PUBLIC / "logo-ver2.png", img_512),
        (WEB_PUBLIC / "logo_black.png", img_light_512),
        (DESKTOP_ASSETS / "icon.png", img_512),
        (DESKTOP_ASSETS / "mark.png", img_256),
        (DESKTOP_ASSETS / "wordmark.png", img_wordmark),
        (LOCAL_LAUNCHER_NATIVE / "brand-mark.png", img_512),
        (CLIPPER_ICONS / "icon-16.png", img_16),
        (CLIPPER_ICONS / "icon-48.png", img_48),
        (CLIPPER_ICONS / "icon-128.png", img_128),
    ]:
        img.save(target, format="PNG", optimize=True)

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    for ico_target in [
        DESKTOP_ASSETS / "icon.ico",
        WEB_PUBLIC / "favicon.ico",
        WEB_BRAND / "favicon.ico",
    ]:
        img_512.save(ico_target, format="ICO", sizes=ico_sizes)

    write_icns(DESKTOP_ASSETS / "icon.icns", img_1024)
    print("Generated all redesigned Lucern (Beacon over Open Folio) brand assets successfully.")


if __name__ == "__main__":
    main()
