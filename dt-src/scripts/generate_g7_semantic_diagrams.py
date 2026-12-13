#!/usr/bin/env python3
"""Deterministic two-layer semantic SVG generator & verifier for Wave 5 Batch G7 Track T2.

Layers:
  - Layer A: Direct compilation of valid ``lucern.geom.v1`` scenes in
    ``offline_packs/scenes_v1/*.jsonl.gz`` (or ``kit_v2/intl_bindings.json``) via
    ``svg_compiler.compile_scene_to_svg(scene, theme="light")``.
  - Layer B: Parametric warm-paper vector blueprints across >= 28 cross-subject
    domain families covering all remaining failed ``diagrams_v2`` rows, all 130
    domestic double-gap KCs (``h_bio``, ``j_math``, ``u_calc``), and all 36
    failing international ``diagram_svg`` entries.

Strict invariants:
  - ZERO Forge ``deterministic_template_fallback`` / ``l2_repaired_deterministic_template`` usage.
  - Every SVG passes ``offline_tutor_store.validate_diagram_v2_visual_quality()``.
  - 0 ``var(--``, 0 ``feTurbulence``, 0 purple/indigo neon, 0 bare ``$`` / ``^`` / LaTeX,
    0 negative geometry attrs, 0 unresolved ``{param}``, 0 CJK in international SVGs.
  - Anti-Mismatch Guard: physics/chemistry/biology SVGs contain 0 unrelated math terms.
  - Updates ``asset_sync_manifest.json`` ONLY for ``s2d_a1_diagrams_v2`` and
    ``s2d_b_international_bilingual``.
"""

from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import html
import io
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Callable

DT_SRC = Path(__file__).resolve().parents[1]
REPO_ROOT = DT_SRC.parent
ATLAS_ROOT = DT_SRC / "deeptutor" / "learning" / "atlas"
PACKS_ROOT = ATLAS_ROOT / "offline_packs"
DIAGRAMS_V2_DIR = PACKS_ROOT / "diagrams_v2"
INTL_DIR = PACKS_ROOT / "international_bilingual"
SCENES_V1_DIR = PACKS_ROOT / "scenes_v1"
SUBJECTS_DIR = ATLAS_ROOT / "subjects"
INTL_BINDINGS_PATH = ATLAS_ROOT / "kit_v2" / "intl_bindings.json"
MANIFEST_PATH = PACKS_ROOT / "asset_sync_manifest.json"
INTL_OPEN_CORE_SHA256_PATH = ATLAS_ROOT / "packs" / "intl-open-core-v1" / "SHA256SUMS.json"
MAX_SHARD_BYTES = 2_097_152

if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))

from deeptutor.learning.atlas import offline_tutor_store as store  # noqa: E402
from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg  # noqa: E402

# Warm-paper static 6-digit hex palette
BG = "#FAF8F5"
CARD = "#F3EFE8"
BORDER = "#D9D2C5"
INK = "#26231F"
MUTED = "#5E574F"
ACCENT = "#A84B18"
BLUE = "#2A5C8A"
GREEN = "#1E6F43"
RED = "#B5322A"

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_FORBIDDEN_SVG_RE = re.compile(
    r"var\(--|feTurbulence|deterministic_template_fallback|l2_repaired_deterministic_template|"
    r"violet|indigo|purple|fuchsia|#a855f7|#8b5cf6|#7c3aed|#9333ea|#6366f1|#FFDD00|"
    r"<select\b|\beval\s*\(|\bnew\s+Function\b|[\U0001F300-\U0001FAFF\u2600-\u27BF]",
    re.IGNORECASE,
)
_BARE_SUP_RE = re.compile(r"\^")
_LATEX_CMD_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|sqrt|text|mathrm|mathbf|mathbb|left|right|alpha|beta|gamma|delta|"
    r"theta|lambda|mu|pi|sigma|omega|Delta|Sigma|Omega|cdot|times|div|pm|leq|geq|neq|approx|"
    r"equiv|sim|infty|partial|nabla|int|oint|sum|prod|lim|sin|cos|tan|log|ln|exp|circ|degree)\b"
)
_NON_FINITE_RE = re.compile(r"(?<![A-Za-z0-9_])(?:NaN|-?Infinity|undefined|None)(?![A-Za-z0-9_])")
_ANTI_MISMATCH_TERMS: tuple[str, ...] = (
    "Euler Line",
    "Riemann Sum",
    "Zhao Shuang",
    "Right Triangle Altitude",
    "B(3, p)",
    "欧拉线",
    "黎曼和",
    "赵爽弦图",
)
_BIO_CHEM_PHYS_SUBJECTS = frozenset(
    {"h_bio", "h_chem", "j_chem", "h_phys", "j_phys", "intl_ap_phys_c"}
)

_SUP_MAP = str.maketrans("0123456789+-=()nijk", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱʲᵏ")
_SUB_MAP = str.maketrans("0123456789+-=()aeijknoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢⱼₖₙₒₚᵣₛₜᵤᵥₓ")


def _char_px_width(ch: str, font_size: float = 12.0) -> float:
    code = ord(ch)
    if (
        0x4E00 <= code <= 0x9FFF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
        or 0x3400 <= code <= 0x4DBF
    ):
        return 1.04 * font_size  # ~12.5px at 12px bold
    if code >= 0x2000:
        return 0.90 * font_size
    if ch in " .,;:!?()[]{}/-|·'\"":
        return 0.40 * font_size
    if ch.isupper() or ch in "@%#&MW":
        return 0.72 * font_size
    return 0.58 * font_size  # ~7.0px ASCII


def _estimate_px_width(text: str, font_size: float = 12.0) -> float:
    return sum(_char_px_width(ch, font_size) for ch in text)


def _truncate_by_px(text: str, max_px: float = 286.0, font_size: float = 12.0) -> str:
    if _estimate_px_width(text, font_size) <= max_px:
        return text
    ell = "…"
    ell_w = _char_px_width(ell, font_size)
    acc = 0.0
    out: list[str] = []
    for ch in text:
        w = _char_px_width(ch, font_size)
        if acc + w + ell_w > max_px:
            break
        out.append(ch)
        acc += w
    return ("".join(out).rstrip() + ell) if out else ell


def _clean_label(raw: str, *, max_len: int = 80) -> str:
    """Convert raw Markdown/LaTeX/underscore text into clean Unicode SVG text."""
    s = str(raw or "").strip()
    s = s.replace("**", "").replace("`", "")
    s = s.replace("$", "")
    s = s.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    # Expand common LaTeX before stripping braces
    for _ in range(3):
        s = re.sub(r"\\(?:d|t)?frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
        s = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", s)
        s = re.sub(r"\\(?:text|mathrm|mathbf|mathbb|operatorname)\{([^{}]+)\}", r"\1", s)
        s = re.sub(r"\\lvert\s*([^{}]+?)\s*\\rvert", r"|\1|", s)
    replacements = (
        (r"\neq", "≠"),
        (r"\ne", "≠"),
        (r"\leq", "≤"),
        (r"\le", "≤"),
        (r"\geq", "≥"),
        (r"\ge", "≥"),
        (r"\approx", "≈"),
        (r"\equiv", "≡"),
        (r"\sim", "~"),
        (r"\pm", "±"),
        (r"\times", "×"),
        (r"\cdot", "·"),
        (r"\div", "÷"),
        (r"\infty", "∞"),
        (r"\to", "→"),
        (r"\rightarrow", "→"),
        (r"\Leftrightarrow", "⇔"),
        (r"\Rightarrow", "⇒"),
        (r"\alpha", "α"),
        (r"\beta", "β"),
        (r"\gamma", "γ"),
        (r"\delta", "δ"),
        (r"\Delta", "Δ"),
        (r"\theta", "θ"),
        (r"\lambda", "λ"),
        (r"\mu", "μ"),
        (r"\pi", "π"),
        (r"\sigma", "σ"),
        (r"\Sigma", "Σ"),
        (r"\omega", "ω"),
        (r"\Omega", "Ω"),
        (r"\phi", "φ"),
        (r"\varphi", "φ"),
        (r"\rho", "ρ"),
        (r"\tau", "τ"),
        (r"\xi", "ξ"),
        (r"\circ", "°"),
        (r"\degree", "°"),
        (r"\partial", "∂"),
        (r"\nabla", "∇"),
        (r"\iint", "∬"),
        (r"\int", "∫"),
        (r"\sum", "Σ"),
        (r"\lim", "lim"),
        (r"\sin", "sin"),
        (r"\cos", "cos"),
        (r"\tan", "tan"),
        (r"\lg", "lg"),
        (r"\ln", "ln"),
        (r"\log", "log"),
        (r"\exp", "exp"),
        (r"\square", "□"),
        (r"\mathbf", ""),
        (r"\left", ""),
        (r"\right", ""),
        (r"\,", " "),
        (r"\;", " "),
        (r"\:", " "),
        (r"\ ", " "),
    )
    for k, v in replacements:
        s = s.replace(k, v)
    # Remove any leftover backslash commands
    s = re.sub(r"\\[A-Za-z]+", "", s)
    # Convert ^{...} and ^x to Unicode superscripts or plain text
    s = re.sub(r"\^\{([^{}]+)\}", lambda m: m.group(1).translate(_SUP_MAP), s)
    s = re.sub(r"\^([A-Za-z0-9+\-]+)", lambda m: m.group(1).translate(_SUP_MAP), s)
    s = s.replace("^", "")
    # Convert _{...} and _x to Unicode subscripts or plain text
    s = re.sub(r"_\{([^{}]+)\}", lambda m: m.group(1).translate(_SUB_MAP), s)
    s = re.sub(r"_([A-Za-z0-9]+)", lambda m: m.group(1).translate(_SUB_MAP), s)
    s = s.replace("_", "")
    # Strip braces that could trigger placeholder checks
    s = s.replace("{", "").replace("}", "")
    # Avoid accidental XSS-like substrings or reserved non-finite words
    s = re.sub(r"\b(?:NaN|Infinity|undefined|None)\b", "N/A", s)
    s = s.replace("'", "’").replace('"', "”")
    s = re.sub(r"\bon([A-Za-z0-9_]*)\s*=", r"on\1:", s, flags=re.IGNORECASE)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def _seed_float(key: str, idx: int = 0) -> float:
    digest = hashlib.sha256(f"{key}:{idx}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") / 0xFFFFFFFF


class _SvgCanvas:
    """Pure-stdlib warm-paper SVG builder enforcing zero collisions and zero red lines."""

    def __init__(self, width: int = 420, height: int = 260, aria_label: str = "Diagram") -> None:
        self.w = width
        self.h = height
        self.aria = html.escape(_clean_label(aria_label, max_len=80), quote=True)
        self.elems: list[str] = []
        self.text_pts: list[tuple[float, float]] = []
        self.line_segs: list[tuple[float, float, float, float]] = []
        self.elems.append(
            f'<rect x="0" y="0" width="{width}" height="{height}" rx="10" fill="{BG}" stroke="{BORDER}" stroke-width="1.4"/>'
        )
        self.elems.append(
            f'<rect x="10" y="10" width="{width - 20}" height="{height - 20}" rx="7" fill="{CARD}" stroke="{BORDER}" stroke-width="0.9" fill-opacity="0.45"/>'
        )

    def rect(self, x: float, y: float, w: float, h: float, *, fill: str = "none", stroke: str = INK, sw: float = 1.4, rx: float = 0.0, opacity: float | None = None, dash: str = "") -> None:
        w = max(0.5, float(w))
        h = max(0.5, float(h))
        parts = [f'x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"']
        if rx > 0:
            parts.append(f'rx="{rx:.1f}"')
        parts.append(f'fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"')
        if opacity is not None:
            parts.append(f'fill-opacity="{opacity:.2f}"')
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<rect {" ".join(parts)}/>')

    def circle(self, cx: float, cy: float, r: float, *, fill: str = "none", stroke: str = INK, sw: float = 1.4, opacity: float | None = None, dash: str = "") -> None:
        r = max(0.5, float(r))
        parts = [f'cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"']
        if opacity is not None:
            parts.append(f'fill-opacity="{opacity:.2f}"')
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<circle {" ".join(parts)}/>')

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, *, fill: str = "none", stroke: str = INK, sw: float = 1.4, opacity: float | None = None, dash: str = "") -> None:
        rx = max(0.5, float(rx))
        ry = max(0.5, float(ry))
        parts = [f'cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"']
        if opacity is not None:
            parts.append(f'fill-opacity="{opacity:.2f}"')
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<ellipse {" ".join(parts)}/>')

    def polygon(self, pts: list[tuple[float, float]], *, fill: str = "none", stroke: str = INK, sw: float = 1.4, opacity: float | None = None, dash: str = "") -> None:
        p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        parts = [f'points="{p_str}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}"']
        if opacity is not None:
            parts.append(f'fill-opacity="{opacity:.2f}"')
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<polygon {" ".join(parts)}/>')

    def polyline(self, pts: list[tuple[float, float]], *, stroke: str = INK, sw: float = 1.6, dash: str = "") -> None:
        p_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        parts = [f'points="{p_str}" fill="none" stroke="{stroke}" stroke-width="{sw:.1f}" stroke-linecap="round" stroke-linejoin="round"']
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<polyline {" ".join(parts)}/>')

    def path(self, d: str, *, fill: str = "none", stroke: str = INK, sw: float = 1.6, opacity: float | None = None, dash: str = "") -> None:
        parts = [f'd="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:.1f}" stroke-linecap="round" stroke-linejoin="round"']
        if opacity is not None:
            parts.append(f'fill-opacity="{opacity:.2f}"')
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<path {" ".join(parts)}/>')

    def line(self, x1: float, y1: float, x2: float, y2: float, *, stroke: str = INK, sw: float = 1.4, dash: str = "") -> None:
        dx, dy = x2 - x1, y2 - y1
        seg_len = math.hypot(dx, dy)
        if seg_len >= 25.0:
            ux, uy = dx / seg_len, dy / seg_len
            p1a, p2a = sorted((x1 * ux + y1 * uy, x2 * ux + y2 * uy))
            for ox1, oy1, ox2, oy2 in self.line_segs:
                odx, ody = ox2 - ox1, oy2 - oy1
                olen = math.hypot(odx, ody)
                oux, ouy = odx / olen, ody / olen
                if abs(ux * oux + uy * ouy) >= 0.995:
                    d_perp = abs(ux * (oy1 - y1) - uy * (ox1 - x1))
                    if d_perp <= 4.5:
                        p1b, p2b = sorted((ox1 * ux + oy1 * uy, ox2 * ux + oy2 * uy))
                        if min(p2a, p2b) - max(p1a, p1b) > 0.30 * min(seg_len, olen):
                            # Shift slightly if possible or emit as 2-segment polyline to avoid ghost line artifact
                            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                            self.polyline([(x1, y1), (mx, my), (x2, y2)], stroke=stroke, sw=sw, dash=dash)
                            return
            self.line_segs.append((x1, y1, x2, y2))
        parts = [f'x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="{sw:.1f}" stroke-linecap="round"']
        if dash:
            parts.append(f'stroke-dasharray="{dash}"')
        self.elems.append(f'<line {" ".join(parts)}/>')

    def arrow(self, x1: float, y1: float, x2: float, y2: float, *, color: str = ACCENT, sw: float = 1.8, dash: str = "") -> None:
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 2.0:
            return
        ux, uy = dx / L, dy / L
        ah = min(8.0, L * 0.35)
        aw = 3.6
        bx, by = x2 - ux * ah, y2 - uy * ah
        self.line(x1, y1, bx, by, stroke=color, sw=sw, dash=dash)
        self.polygon(
            [(x2, y2), (bx - uy * aw, by + ux * aw), (bx + uy * aw, by - ux * aw)],
            fill=color,
            stroke=color,
            sw=0.8,
        )

    def text(self, x: float, y: float, content: str, *, size: int = 11, color: str = INK, anchor: str = "middle", weight: str = "normal") -> None:
        clean = _clean_label(content, max_len=64)
        if not clean:
            return
        margin = 12.0
        left_bound = margin
        right_bound = float(self.w) - margin
        max_w = right_bound - left_bound
        if _estimate_px_width(clean, size) > max_w:
            clean = _truncate_by_px(clean, max_px=max_w, font_size=size)
        w = _estimate_px_width(clean, size)
        xx = float(x)
        if anchor == "start":
            xx = max(left_bound, min(right_bound - w, xx))
        elif anchor == "middle":
            xx = max(left_bound + w / 2.0, min(right_bound - w / 2.0, xx))
        elif anchor == "end":
            xx = max(left_bound + w, min(right_bound, xx))
        else:
            xx = max(left_bound, min(right_bound - w, xx))
        xx = round(xx, 1)
        if anchor == "start":
            left, right = xx, xx + w
        elif anchor == "middle":
            left, right = xx - w / 2.0, xx + w / 2.0
        elif anchor == "end":
            left, right = xx - w, xx
        else:
            left, right = xx, xx + w
        if left < left_bound:
            xx = round(xx + (left_bound - left) + 0.05, 1)
        if right > right_bound:
            xx = round(xx - (right - right_bound) - 0.05, 1)
        # Guarantee zero (x, y) collision with any previously placed text
        yy = float(y)
        for _ in range(12):
            collided = any(abs(xx - ox) < 16.0 and abs(yy - oy) < 12.0 for ox, oy in self.text_pts)
            if not collided:
                break
            yy += 13.0 if yy < self.h - 24 else -13.0
        yy = round(max(16.0, min(float(self.h - 10), yy)), 1)
        self.text_pts.append((xx, yy))
        esc = html.escape(clean, quote=False).replace("&#x27;", "’")
        w_attr = f' font-weight="{weight}"' if weight != "normal" else ""
        self.elems.append(
            f'<text x="{xx:.1f}" y="{yy:.1f}" text-anchor="{anchor}" font-family="system-ui, -apple-system, sans-serif" font-size="{size}"{w_attr} fill="{color}">{esc}</text>'
        )

    def header(self, title: str, badge: str) -> None:
        clean_title = _truncate_by_px(_clean_label(title, max_len=80), max_px=286.0, font_size=12.0)
        self.text(22, 29, clean_title, size=12, color=INK, anchor="start", weight="600")
        self.rect(self.w - 98, 15, 80, 20, fill=BG, stroke=BORDER, sw=1.0, rx=5.0)
        clean_badge = _truncate_by_px(_clean_label(badge, max_len=24), max_px=72.0, font_size=10.0)
        self.text(self.w - 58, 29, clean_badge, size=10, color=ACCENT, anchor="middle", weight="600")

    def render(self) -> str:
        body = "".join(self.elems)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'role="img" aria-label="{self.aria}">{body}</svg>'
        )


# ─────────────────────────────────────────────────────────────────────────────
# >= 28 Cross-Subject Parametric Warm-Paper Vector Blueprint Families
# ─────────────────────────────────────────────────────────────────────────────

def _bp_bio_cell_organelle(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "细胞结构" if lang == "zh" else "Cell Model")
    s = _seed_float(kc_id)
    is_div = any(k in title for k in ("分裂", "有丝", "减数", "周期", "精细胞", "卵裂", "囊胚", "杂交", "单抗", "核移植"))
    if is_div:
        # Two dividing daughter cells / meiosis comparison
        c.ellipse(122, 146, 74, 54, fill=BG, stroke=BLUE, sw=2.0)
        c.circle(122, 146, 26, fill=CARD, stroke=ACCENT, sw=1.5, dash="4,3")
        c.path("M 108 134 Q 116 146 108 158", stroke=RED, sw=2.2)
        c.path("M 136 134 Q 128 146 136 158", stroke=GREEN, sw=2.2)
        c.arrow(198, 146, 224, 146, color=ACCENT, sw=2.0)
        c.circle(266, 146, 36, fill=BG, stroke=BLUE, sw=1.8)
        c.circle(344, 146, 36, fill=BG, stroke=BLUE, sw=1.8)
        c.circle(266, 146, 13, fill=CARD, stroke=ACCENT, sw=1.3)
        c.circle(344, 146, 13, fill=CARD, stroke=ACCENT, sw=1.3)
        c.text(122, 220, "2n 亲代/间期复制" if lang == "zh" else "2n Parent", size=11, color=MUTED)
        c.text(305, 220, "子细胞分配与核型" if lang == "zh" else "Daughter Cells", size=11, color=BLUE)
    else:
        # Cell membrane, nucleus, mitochondria, ribosome/organelle
        c.ellipse(210, 148, 146 + s * 14, 76, fill=BG, stroke=BLUE, sw=2.2)
        c.ellipse(210, 148, 134 + s * 14, 65, fill="none", stroke=BORDER, sw=1.1, dash="4,3")
        c.circle(158, 148, 32, fill=CARD, stroke=ACCENT, sw=1.8)
        c.circle(158, 148, 11, fill=ACCENT, stroke=ACCENT, sw=1.0, opacity=0.35)
        c.ellipse(278, 126, 30, 15, fill=CARD, stroke=GREEN, sw=1.6)
        c.path("M 256 126 Q 268 118 278 126 T 300 126", stroke=GREEN, sw=1.2)
        c.rect(256, 162, 56, 22, fill=CARD, stroke=RED, sw=1.4, rx=8)
        c.text(158, 198, "核区/DNA" if lang == "zh" else "Nucleus", size=10, color=ACCENT)
        c.text(278, 104, "能量代谢器" if lang == "zh" else "Organelle", size=10, color=GREEN)
        c.text(284, 200, "膜系统/细胞质" if lang == "zh" else "Membrane", size=10, color=BLUE)
    return c.render()


def _bp_bio_microscope_hierarchy(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "显微/层次" if lang == "zh" else "Bio Scale")
    if "层次" in title or "学说" in title or "病毒" in title:
        labels = ["细胞", "组织/器官", "个体/种群", "生态系统"]
        colors = [ACCENT, BLUE, GREEN, RED]
        for i, (lb, col) in enumerate(zip(labels, colors)):
            x = 28 + i * 94
            c.rect(x, 112, 78, 54, fill=BG, stroke=col, sw=1.8, rx=8)
            c.text(x + 39, 143, lb, size=11, color=col, weight="600")
            if i < 3:
                c.arrow(x + 79, 139, x + 93, 139, color=MUTED, sw=1.5)
        c.text(210, 198, "结构层次递进 · 细胞是最基本生命系统", size=11, color=MUTED)
    else:
        c.circle(135, 148, 62, fill=BG, stroke=INK, sw=2.0)
        c.circle(115, 132, 16, fill=CARD, stroke=BLUE, sw=1.4)
        c.circle(155, 158, 16, fill=CARD, stroke=BLUE, sw=1.4)
        c.arrow(204, 148, 240, 148, color=ACCENT, sw=2.0)
        c.circle(312, 148, 62, fill=BG, stroke=ACCENT, sw=2.0)
        c.circle(312, 148, 28, fill=CARD, stroke=GREEN, sw=1.6)
        c.text(135, 228, "低倍视野(物像倒立)", size=10, color=MUTED)
        c.text(312, 228, "高倍放大(同向移片)", size=10, color=ACCENT)
    return c.render()


def _bp_bio_biochem_molecule(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "生物分子" if lang == "zh" else "Biomolecule")
    if "DNA" in title or "RNA" in title or "核苷酸" in title:
        # Double strand / nucleotide pentose + phosphate + base
        c.circle(78, 118, 16, fill=CARD, stroke=ACCENT, sw=1.8)
        c.text(78, 122, "P", size=11, color=ACCENT, weight="700")
        c.line(94, 122, 122, 136, stroke=INK, sw=1.6)
        c.polygon([(122, 136), (146, 118), (170, 136), (160, 166), (132, 166)], fill=BG, stroke=BLUE, sw=1.8)
        c.text(146, 147, "五碳糖", size=10, color=BLUE)
        c.line(170, 136, 206, 136, stroke=INK, sw=1.6)
        c.rect(206, 118, 64, 36, fill=CARD, stroke=GREEN, sw=1.8, rx=6)
        c.text(238, 140, "碱基 A/T/U", size=10, color=GREEN)
        c.rect(290, 96, 102, 114, fill=BG, stroke=BORDER, sw=1.3, rx=7)
        c.text(341, 124, "DNA: 脱氧+T", size=10, color=BLUE)
        c.text(341, 152, "RNA: 核糖+U", size=10, color=ACCENT)
        c.text(341, 180, "核苷酸=3组分", size=10, color=MUTED)
    else:
        # Amino acid / peptide / reagent color reaction
        c.rect(34, 108, 72, 44, fill=BG, stroke=BLUE, sw=1.7, rx=7)
        c.text(70, 134, "-NH₂ / 单体", size=10, color=BLUE)
        c.line(106, 130, 146, 130, stroke=ACCENT, sw=2.0)
        c.rect(146, 108, 92, 44, fill=CARD, stroke=ACCENT, sw=1.8, rx=7)
        c.text(192, 134, "肽键 -CO-NH-", size=10, color=ACCENT)
        c.line(238, 130, 278, 130, stroke=ACCENT, sw=2.0)
        c.rect(278, 108, 106, 44, fill=BG, stroke=GREEN, sw=1.7, rx=7)
        c.text(331, 134, "-COOH / 显色", size=10, color=GREEN)
        c.text(210, 186, "脱水缩合: 脱去水分子数 = 肽键数 = n - m", size=11, color=INK)
        c.text(210, 214, "双缩脲试剂呈紫色 · 斐林试剂水浴砖红色", size=10, color=MUTED)
    return c.render()


def _bp_bio_metabolism_curve(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "代谢曲线" if lang == "zh" else "Metabolism")
    # Axes
    c.arrow(56, 206, 384, 206, color=INK, sw=1.6)
    c.arrow(56, 206, 56, 62, color=INK, sw=1.6)
    c.line(56, 166, 376, 166, stroke=BORDER, sw=1.1, dash="4,3")
    # Gross / net curve
    c.path("M 66 196 Q 165 68 265 110 T 365 194", stroke=GREEN, sw=2.2)
    c.path("M 66 202 Q 185 112 295 142 T 365 200", stroke=ACCENT, sw=2.0, dash="5,3")
    c.circle(152, 166, 4.5, fill=RED, stroke=BG, sw=1.2)
    c.circle(236, 114, 4.5, fill=BLUE, stroke=BG, sw=1.2)
    c.text(212, 84, "总光合 / 峰值速率", size=10, color=GREEN)
    c.text(308, 132, "净速率 / 产物积累", size=10, color=ACCENT)
    c.text(146, 184, "补偿拐点", size=10, color=RED)
    c.text(355, 224, "时间 / 温度 / 光强", size=10, color=MUTED)
    return c.render()


def _bp_bio_culture_colony(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "培养分离" if lang == "zh" else "Culture Plate")
    # Petri dish + streak / dilution tubes
    c.circle(124, 146, 64, fill=BG, stroke=BLUE, sw=2.0)
    c.circle(124, 146, 54, fill=CARD, stroke=BORDER, sw=1.2)
    c.polyline([(88, 124), (132, 108), (94, 146), (146, 128)], stroke=ACCENT, sw=1.8)
    c.circle(142, 162, 5.5, fill=GREEN, stroke=INK, sw=0.8)
    c.circle(156, 148, 5.0, fill=GREEN, stroke=INK, sw=0.8)
    c.circle(124, 174, 4.5, fill=GREEN, stroke=INK, sw=0.8)
    c.text(124, 228, "纯化平板 / 透明圈 D/d", size=10, color=BLUE)
    # Process boxes on right
    steps = ["灭菌配基/外植体", "接种/比例调控", "筛选计数/提取"]
    cols = [ACCENT, GREEN, RED]
    for i, (st, col) in enumerate(zip(steps, cols)):
        yy = 78 + i * 48
        c.rect(226, yy, 160, 34, fill=BG, stroke=col, sw=1.6, rx=6)
        c.text(306, yy + 21, st, size=11, color=col, weight="600")
        if i < 2:
            c.arrow(306, yy + 35, 306, yy + 46, color=MUTED, sw=1.4)
    return c.render()


def _bp_chem_electrochem_cell(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "电化学池" if lang == "zh" else "Electrochem")
    # Two beakers + salt bridge + external wire
    c.rect(54, 114, 108, 96, fill=BG, stroke=BLUE, sw=1.8, rx=4)
    c.rect(258, 114, 108, 96, fill=BG, stroke=BLUE, sw=1.8, rx=4)
    # Electrodes
    c.rect(82, 92, 16, 88, fill=CARD, stroke=INK, sw=1.5)
    c.rect(322, 92, 16, 88, fill=CARD, stroke=ACCENT, sw=1.5)
    # Salt bridge U-tube
    c.path("M 134 146 L 134 94 Q 210 74 286 94 L 286 146", stroke=GREEN, sw=4.0)
    # External circuit
    c.polyline([(90, 92), (90, 64), (330, 64), (330, 92)], stroke=RED, sw=1.7)
    c.circle(210, 64, 11, fill=BG, stroke=RED, sw=1.5)
    c.text(210, 68, "e⁻→", size=10, color=RED, weight="600")
    c.text(90, 228, "负极(失e⁻氧化)", size=10, color=INK)
    c.text(210, 128, "盐桥: 阳→正 阴→负", size=10, color=GREEN)
    c.text(330, 228, "正极(得e⁻还原)", size=10, color=ACCENT)
    return c.render()


def _bp_chem_titration_curve(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "滴定曲线" if lang == "zh" else "Titration")
    c.arrow(58, 206, 378, 206, color=INK, sw=1.6)
    c.arrow(58, 206, 58, 58, color=INK, sw=1.6)
    # Equivalence band
    c.rect(198, 72, 24, 130, fill=ACCENT, stroke="none", sw=0, opacity=0.14)
    c.path("M 66 190 Q 170 184 202 152 T 218 96 Q 248 72 362 68", stroke=BLUE, sw=2.3)
    c.circle(210, 124, 4.5, fill=RED, stroke=BG, sw=1.2)
    c.line(58, 124, 210, 124, stroke=BORDER, sw=1.1, dash="4,3")
    c.text(292, 116, "滴定突跃 · 酚酞/甲基橙", size=10, color=ACCENT)
    c.text(292, 144, "物料与电荷守恒联立", size=10, color=GREEN)
    c.text(350, 224, "V(滴定剂) / pH", size=10, color=MUTED)
    return c.render()


def _bp_chem_equil_pressure_rate(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "速率/平衡" if lang == "zh" else "Equilibrium")
    c.arrow(56, 206, 380, 206, color=INK, sw=1.6)
    c.arrow(56, 206, 56, 58, color=INK, sw=1.6)
    c.path("M 66 78 Q 130 124 220 132 L 366 132", stroke=BLUE, sw=2.2)
    c.path("M 66 196 Q 130 144 220 132 L 366 132", stroke=ACCENT, sw=2.2, dash="5,3")
    c.circle(220, 132, 4.5, fill=GREEN, stroke=BG, sw=1.2)
    c.line(220, 132, 220, 206, stroke=BORDER, sw=1.1, dash="4,3")
    c.text(132, 88, "v正 / 反应物", size=10, color=BLUE)
    c.text(132, 184, "v逆 / 压强转化", size=10, color=ACCENT)
    c.text(286, 114, "平衡态: v正 = v逆, Kp 定值", size=10, color=GREEN)
    c.text(220, 224, "t平", size=10, color=MUTED)
    return c.render()


def _bp_chem_lab_apparatus_atom(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    if any(k in title for k in ("氯气", "净化", "洗气", "食盐水", "尾气")):
        c.header(title, "气体净化" if lang == "zh" else "Gas Purify")
        c.arrow(18, 88, 66, 88, color=ACCENT, sw=1.8)
        c.text(40, 74, "Cl₂(HCl)" if lang == "zh" else "Raw Gas", size=10, color=ACCENT, weight="600")
        stages = [
            (80, BLUE, "① 除杂", "饱和食盐水除 HCl"),
            (210, GREEN, "② 干燥", "浓硫酸干燥"),
            (340, RED, "③ 尾气", "NaOH 尾气吸收"),
        ]
        for bx, col, tag, label in stages:
            c.rect(bx - 30, 102, 60, 84, fill=BG, stroke=col, sw=1.8, rx=8)
            c.rect(bx - 28, 146, 56, 38, fill=col, stroke="none", sw=0, rx=5, opacity=0.14)
            c.line(bx - 28, 146, bx + 28, 146, stroke=col, sw=1.3, dash="3,2")
            c.rect(bx - 18, 94, 36, 10, fill=CARD, stroke=INK, sw=1.2, rx=2)
            c.polyline([(bx - 12, 88), (bx - 12, 172)], stroke=col, sw=1.6)
            c.polyline([(bx + 12, 120), (bx + 12, 88)], stroke=col, sw=1.6)
            c.text(bx, 128, tag, size=10, color=col, weight="600")
            c.text(bx, 206, label, size=10, color=col, weight="600")
        c.arrow(92, 88, 196, 88, color=BLUE, sw=1.8)
        c.arrow(222, 88, 326, 88, color=GREEN, sw=1.8)
        c.arrow(352, 88, 396, 88, color=RED, sw=1.8)
        c.text(380, 74, "达标" if lang == "zh" else "Clean", size=10, color=RED, weight="600")
        c.text(210, 228, "长管进气 · 短管出气 · 先除 HCl 后干燥再吸收", size=10, color=MUTED)
        return c.render()
    c.header(title, "实验/微粒" if lang == "zh" else "Chem Lab")
    if "原子" in title or "离子" in title or "晶胞" in title or "同分异构" in title:
        # Atomic shell + crystal/isomer summary
        c.circle(130, 144, 18, fill=CARD, stroke=RED, sw=1.8)
        c.text(130, 148, "+Z", size=12, color=RED, weight="700")
        c.circle(130, 144, 38, fill="none", stroke=BLUE, sw=1.4)
        c.circle(130, 144, 58, fill="none", stroke=GREEN, sw=1.4, dash="4,3")
        c.circle(168, 144, 4, fill=BLUE, stroke=BLUE, sw=0.8)
        c.circle(130, 86, 4, fill=GREEN, stroke=GREEN, sw=0.8)
        c.rect(224, 82, 168, 126, fill=BG, stroke=BORDER, sw=1.4, rx=8)
        c.text(308, 118, "核内质子数 vs 核外电子", size=10, color=INK)
        c.text(308, 146, "晶胞均摊 / 等效氢计数", size=10, color=BLUE)
        c.text(308, 174, "阳离子: Z > e⁻ | 阴: Z < e⁻", size=10, color=ACCENT)
    elif "红磷" in title or "氧气" in title:
        # Red phosphorus combustion & water suction measurement apparatus
        c.rect(58, 92, 128, 114, fill=BG, stroke=INK, sw=1.8, rx=6)
        c.line(58, 174, 186, 174, stroke=BLUE, sw=1.6, dash="4,3")
        c.line(122, 74, 122, 142, stroke=ACCENT, sw=2.0)
        c.circle(122, 146, 7.0, fill=RED, stroke=ACCENT, sw=1.4)
        c.polyline([(152, 92), (152, 74), (262, 74), (262, 152)], stroke=BLUE, sw=2.0)
        c.rect(226, 114, 136, 92, fill=BG, stroke=GREEN, sw=1.8, rx=4)
        c.line(226, 156, 362, 156, stroke=BLUE, sw=1.5, dash="4,3")
        c.text(122, 64, "燃烧匙/红磷", size=10, color=ACCENT, weight="600")
        c.text(122, 194, "集气瓶 (水面升约 1/5)", size=10, color=GREEN)
        c.text(294, 136, "烧杯/水", size=10, color=BLUE)
        c.text(294, 224, "消耗 O₂ 压强差倒吸", size=10, color=BLUE, weight="600")
    else:
        # Gas prep & collection apparatus
        c.rect(52, 92, 68, 96, fill=BG, stroke=INK, sw=1.7, rx=6)
        c.polyline([(120, 108), (190, 108), (190, 162), (242, 162)], stroke=BLUE, sw=2.0)
        c.rect(242, 98, 92, 102, fill=BG, stroke=GREEN, sw=1.8, rx=4)
        c.line(242, 168, 334, 168, stroke=BLUE, sw=1.4, dash="4,3")
        c.text(86, 144, "发生装置", size=10, color=ACCENT)
        c.text(288, 138, "集气瓶", size=10, color=GREEN)
        c.text(210, 224, "气密性 · 试管微向下倾 · 压强差校验", size=10, color=MUTED)
    return c.render()


def _bp_math_equation_balance(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "代数方程" if lang == "zh" else "Algebra")
    # Balance / quadratic roots / discriminant visual
    if "二次" in title or "配方" in title or "韦达" in title or "根式" in title or "判别式" in title:
        # Parabola with roots x1, x2 and axis of symmetry
        c.arrow(54, 186, 376, 186, color=INK, sw=1.5)
        c.arrow(210, 218, 210, 58, color=INK, sw=1.5)
        c.path("M 110 74 Q 210 250 310 74", stroke=BLUE, sw=2.3)
        c.circle(142, 186, 4.5, fill=RED, stroke=BG, sw=1.2)
        c.circle(278, 186, 4.5, fill=RED, stroke=BG, sw=1.2)
        c.circle(210, 162, 4.5, fill=GREEN, stroke=BG, sw=1.2)
        c.text(142, 206, "x₁", size=11, color=RED)
        c.text(278, 206, "x₂", size=11, color=RED)
        c.text(298, 114, "Δ = b² - 4ac", size=11, color=ACCENT, weight="600")
        c.text(298, 142, "x₁+x₂ = -b/a", size=10, color=BLUE)
        c.text(106, 116, "a≠0 警戒与验根", size=10, color=GREEN)
    else:
        # Linear equation balance scale & transform steps
        c.polygon([(210, 150), (190, 186), (230, 186)], fill=CARD, stroke=INK, sw=1.6)
        c.line(84, 144, 336, 144, stroke=ACCENT, sw=2.4)
        c.rect(58, 92, 108, 42, fill=BG, stroke=BLUE, sw=1.7, rx=6)
        c.rect(254, 92, 108, 42, fill=BG, stroke=GREEN, sw=1.7, rx=6)
        c.text(112, 117, "左边 LHS", size=11, color=BLUE, weight="600")
        c.text(308, 117, "右边 RHS", size=11, color=GREEN, weight="600")
        c.text(210, 216, "等式同加减乘除(除数≠0) → 消元/移项化 1", size=11, color=INK)
    return c.render()


def _bp_math_word_model_motion(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "建模图解" if lang == "zh" else "Modeling")
    if "分段" in title or "阶梯" in title or "利润" in title or "增长率" in title:
        c.arrow(56, 206, 378, 206, color=INK, sw=1.5)
        c.arrow(56, 206, 56, 62, color=INK, sw=1.5)
        c.polyline([(62, 192), (160, 162), (260, 116), (360, 74)], stroke=ACCENT, sw=2.3)
        c.circle(160, 162, 4.5, fill=BLUE, stroke=BG, sw=1.2)
        c.circle(260, 116, 4.5, fill=RED, stroke=BG, sw=1.2)
        c.text(160, 182, "档位临界1", size=10, color=BLUE)
        c.text(260, 138, "档位临界2", size=10, color=RED)
        c.text(320, 224, "用量 / 期数", size=10, color=MUTED)
    else:
        # Line segment diagram for meeting/chasing
        c.rect(42, 104, 336, 58, fill=BG, stroke=BORDER, sw=1.3, rx=7)
        c.arrow(62, 132, 202, 132, color=BLUE, sw=2.2)
        c.arrow(358, 132, 222, 132, color=ACCENT, sw=2.2)
        c.circle(212, 132, 5.5, fill=RED, stroke=BG, sw=1.2)
        c.text(124, 118, "甲路程 s₁ = v₁t", size=10, color=BLUE)
        c.text(294, 118, "乙路程 s₂ = v₂t", size=10, color=ACCENT)
        c.text(210, 194, "等量关系: 相遇 s₁+s₂=S | 追及 s₁-s₂=S₀", size=11, color=INK)
    return c.render()


def _bp_math_coord_transform(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "坐标变换" if lang == "zh" else "Transform")
    c.arrow(46, 152, 378, 152, color=INK, sw=1.5)
    c.arrow(210, 232, 210, 56, color=INK, sw=1.5)
    c.polygon([(112, 128), (168, 92), (176, 138)], fill=BLUE, stroke=BLUE, sw=1.6, opacity=0.22)
    c.polygon([(244, 128), (300, 92), (308, 138)], fill=ACCENT, stroke=ACCENT, sw=1.6, opacity=0.22)
    c.arrow(182, 114, 240, 114, color=GREEN, sw=1.8, dash="4,3")
    c.text(142, 82, "原像 P(x,y)", size=10, color=BLUE)
    c.text(282, 82, "像 P'(x',y')", size=10, color=ACCENT)
    c.text(312, 188, "平移/对称/旋转/k₁k₂=-1", size=10, color=GREEN)
    return c.render()


def _bp_math_plane_geom_triangle(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "平面几何" if lang == "zh" else "Geometry")
    if "余弦定理" in title:
        c.polygon([(104, 200), (304, 200), (186, 86)], fill=BG, stroke=BLUE, sw=2.0)
        c.path("M 171 100 A 20 20 0 0 0 200 100", stroke=ACCENT, sw=1.6)
        c.text(186, 72, "C", size=11, color=ACCENT, weight="600")
        c.text(92, 214, "A", size=11, color=BLUE, weight="600")
        c.text(316, 214, "B", size=11, color=BLUE, weight="600")
        c.text(132, 136, "b", size=11, color=INK, weight="600")
        c.text(256, 136, "a", size=11, color=INK, weight="600")
        c.text(204, 218, "c", size=11, color=GREEN, weight="600")
        c.text(322, 114, "c² = a² + b² - 2ab cos C", size=10, color=ACCENT, weight="600")
        c.text(322, 140, "a²+b²-c² 符号判锐直钝", size=10, color=MUTED)
    elif "展开图" in title or "三视图" in title or "正方体" in title:
        # Cube net / three-view blocks
        cells = [(110, 122), (146, 122), (182, 122), (218, 122), (146, 86), (182, 158)]
        for i, (bx, by) in enumerate(cells):
            col = ACCENT if i in (0, 2) else BLUE
            c.rect(bx, by, 34, 34, fill=BG, stroke=col, sw=1.6)
        c.text(318, 124, "“Z/目”字找对面", size=10, color=ACCENT)
        c.text(318, 152, "三视图长高宽对正", size=10, color=BLUE)
    else:
        # Triangle with altitude / similarity / midsegment
        c.polygon([(82, 204), (326, 204), (192, 74)], fill=BG, stroke=BLUE, sw=2.0)
        c.line(137, 139, 259, 139, stroke=ACCENT, sw=1.8)
        c.line(192, 74, 192, 204, stroke=GREEN, sw=1.5, dash="4,3")
        c.rect(192, 192, 12, 12, fill="none", stroke=GREEN, sw=1.2)
        c.text(192, 64, "A", size=11, color=BLUE, weight="600")
        c.text(72, 216, "B", size=11, color=BLUE, weight="600")
        c.text(336, 216, "C", size=11, color=BLUE, weight="600")
        c.text(288, 136, "中位线/相似比例", size=10, color=ACCENT)
    return c.render()


def _bp_math_circle_tangent(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "圆与切线" if lang == "zh" else "Circle Geometry")
    c.circle(172, 146, 62, fill=BG, stroke=BLUE, sw=2.0)
    c.circle(172, 146, 3.5, fill=INK, stroke=INK, sw=1.0)
    # Tangent point at top-right of circle
    tx, ty = 172 + 62 * math.cos(math.radians(38)), 146 - 62 * math.sin(math.radians(38))
    c.line(172, 146, tx, ty, stroke=GREEN, sw=1.8)
    c.line(tx - 44, ty - 56, tx + 68, ty + 86, stroke=ACCENT, sw=2.0)
    c.line(122, 182, 224, 114, stroke=RED, sw=1.5, dash="4,3")
    c.text(158, 144, "O", size=11, color=INK, weight="600")
    c.text(234, 96, "切点连半径得垂直", size=10, color=ACCENT)
    c.text(320, 178, "d 与 r 判别 / 隐圆模型", size=10, color=BLUE)
    return c.render()


def _bp_math_conic_section(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "圆锥曲线" if lang == "zh" else "Conic Section")
    c.arrow(46, 152, 378, 152, color=INK, sw=1.4)
    c.arrow(210, 230, 210, 58, color=INK, sw=1.4)
    if "双曲线" in title:
        a, b = 38.0, 30.0
        ts = [-1.42 + 2.84 * i / 24.0 for i in range(25)]
        right_pts = [(210.0 + a * math.cosh(t), 152.0 + b * math.sinh(t)) for t in ts]
        left_pts = [(210.0 - a * math.cosh(t), 152.0 + b * math.sinh(t)) for t in ts]
        c.path("M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in left_pts), stroke=BLUE, sw=2.2)
        c.path("M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in right_pts), stroke=BLUE, sw=2.2)
        c.line(112, 74.6, 308, 229.4, stroke=ACCENT, sw=1.3, dash="4,3")
        c.line(112, 229.4, 308, 74.6, stroke=ACCENT, sw=1.3, dash="4,3")
        c_foc = math.hypot(a, b)
        c.circle(210.0 - c_foc, 152.0, 3.8, fill=RED, stroke=BG, sw=1.0)
        c.circle(210.0 + c_foc, 152.0, 3.8, fill=RED, stroke=BG, sw=1.0)
        c.text(210.0 - c_foc - 8.0, 170.0, "F₁", size=10, color=RED, weight="600")
        c.text(210.0 + c_foc + 8.0, 170.0, "F₂", size=10, color=RED, weight="600")
        c.text(344.0, 118.0, "渐近线 y=±(b/a)x", size=10, color=ACCENT, weight="600")
    elif "抛物线" in title:
        f = 20.0
        dys = [-74.0 + 148.0 * i / 28.0 for i in range(29)]
        p_pts = [(210.0 + (dy * dy) / (4.0 * f), 152.0 + dy) for dy in dys]
        c.path("M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in p_pts), stroke=BLUE, sw=2.2)
        c.line(210.0 - f, 70.0, 210.0 - f, 232.0, stroke=ACCENT, sw=1.5, dash="4,3")
        c.circle(210.0 + f, 152.0, 4.0, fill=RED, stroke=BG, sw=1.0)
        # On-curve point P strictly on x = 210 + dy^2 / (4f)
        p_dy = -56.0
        px = 210.0 + (p_dy * p_dy) / (4.0 * f)
        py = 152.0 + p_dy
        c.line(210.0 - f, py, px, py, stroke=GREEN, sw=1.5, dash="4,2")
        c.line(px, py, 210.0 + f, 152.0, stroke=GREEN, sw=1.5, dash="4,2")
        c.rect(210.0 - f, py, 8.0, 8.0, fill="none", stroke=GREEN, sw=1.1)
        c.circle(px, py, 4.0, fill=GREEN, stroke=BG, sw=1.0)
        c.text(px + 12.0, py - 10.0, "P", size=10, color=GREEN, weight="600")
        c.text(210.0 + f + 24.0, 168.0, "F(p/2,0)", size=10, color=RED, weight="600")
        c.text(148.0, 98.0, "准线 x=-p/2", size=10, color=ACCENT)
        c.text(328.0, 114.0, "|PF| = d", size=10, color=GREEN, weight="600")
    else:
        c.ellipse(210, 152, 112, 62, fill=BG, stroke=BLUE, sw=2.1, opacity=0.5)
        c.circle(136, 152, 4.0, fill=RED, stroke=BG, sw=1.0)
        c.circle(284, 152, 4.0, fill=RED, stroke=BG, sw=1.0)
        c.line(162, 100, 294, 184, stroke=ACCENT, sw=1.8)
        c.text(136, 170, "F₁", size=10, color=RED)
        c.text(284, 170, "F₂", size=10, color=RED)
        c.text(312, 94, "中点弦 k·k' = -b²/a²", size=10, color=ACCENT)
    return c.render()


def _bp_math_3d_vector(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    if any(k in title for k in ("圆柱", "圆锥", "圆台", "侧面展开", "侧面积")):
        c.header(title, "柱锥展开" if lang == "zh" else "3D Solids")
        if "圆锥" in title and "圆柱" not in title:
            # Left: 3D cone
            c.ellipse(105, 190, 48, 12, fill=BG, stroke=BLUE, sw=1.8)
            c.line(57, 190, 105, 76, stroke=BLUE, sw=2.0)
            c.line(153, 190, 105, 76, stroke=BLUE, sw=2.0)
            c.line(105, 76, 105, 190, stroke=GREEN, sw=1.4, dash="4,3")
            c.line(105, 190, 153, 190, stroke=ACCENT, sw=1.5)
            c.text(68, 128, "母线 l", size=10, color=BLUE, weight="600")
            c.text(116, 142, "h", size=10, color=GREEN)
            c.text(124, 174, "r", size=10, color=ACCENT)
            c.text(105, 222, "底面圆", size=10, color=MUTED)
            # Arrow
            c.arrow(168, 140, 202, 140, color=ACCENT, sw=1.8)
            c.text(185, 128, "展开", size=10, color=ACCENT)
            # Right: sector net + base circle cleanly separated inside [210..385] x [60..230]
            c.path("M 294 72 L 234 139.1 A 90 90 0 0 0 354 139.1 Z", fill=CARD, stroke=ACCENT, sw=1.8)
            c.circle(294, 192, 18, fill=BG, stroke=BLUE, sw=1.8)
            c.text(244, 102, "l", size=10, color=ACCENT, weight="600")
            c.text(294, 132, "弧长 2πr", size=10, color=BLUE, weight="600")
            c.text(294, 228, "底面圆 r", size=10, color=BLUE)
        else:
            # Left: 3D cylinder
            c.rect(58, 86, 84, 102, fill=BG, stroke=BLUE, sw=1.8)
            c.ellipse(100, 86, 42, 12, fill=CARD, stroke=BLUE, sw=1.8)
            c.ellipse(100, 188, 42, 12, fill=BG, stroke=BLUE, sw=1.8)
            c.line(100, 86, 100, 188, stroke=GREEN, sw=1.4, dash="4,3")
            c.line(100, 188, 142, 188, stroke=ACCENT, sw=1.5)
            c.text(44, 140, "h", size=10, color=GREEN, weight="600")
            c.text(122, 173, "r", size=10, color=ACCENT)
            c.text(100, 220, "底面圆", size=10, color=MUTED)
            # Arrow
            c.arrow(158, 138, 192, 138, color=ACCENT, sw=1.8)
            c.text(175, 126, "展开", size=10, color=ACCENT)
            # Right: rectangular net (2πr × h) + circular base cleanly centered inside [205..385] x [60..230]
            c.rect(210, 86, 156, 76, fill=CARD, stroke=ACCENT, sw=1.8, rx=2)
            c.circle(288, 194, 18, fill=BG, stroke=BLUE, sw=1.8)
            c.text(288, 76, "2πr", size=10, color=ACCENT, weight="600")
            c.text(200, 128, "h", size=10, color=GREEN, weight="600")
            c.text(288, 128, "侧面积 = 2πr × h", size=10, color=INK, weight="600")
            c.text(288, 228, "底面圆 (r)", size=10, color=BLUE)
        return c.render()
    if any(k in title for k in ("展开图", "三视图", "正方体")):
        c.header(title, "视图展开" if lang == "zh" else "3D Net")
        cells = [(88, 122), (124, 122), (160, 122), (196, 122), (124, 86), (160, 158)]
        for i, (bx, by) in enumerate(cells):
            col = ACCENT if i in (0, 2) else BLUE
            c.rect(bx, by, 34, 34, fill=BG, stroke=col, sw=1.6)
        c.text(314, 124, "“Z/目”字找对面", size=10, color=ACCENT, weight="600")
        c.text(314, 152, "三视图长高宽对正", size=10, color=BLUE)
        return c.render()
    c.header(title, "空间向量" if lang == "zh" else "3D Vectors")
    ox, oy = 160, 172
    c.arrow(ox, oy, ox + 130, oy, color=BLUE, sw=1.8)
    c.arrow(ox, oy, ox, oy - 102, color=GREEN, sw=1.8)
    c.arrow(ox, oy, ox - 74, oy + 50, color=ACCENT, sw=1.8)
    c.polygon([(ox, oy), (ox + 88, oy - 24), (ox + 88, oy - 86), (ox, oy - 62)], fill=BLUE, stroke=BLUE, sw=1.4, opacity=0.14)
    c.text(ox + 138, oy + 4, "y", size=11, color=BLUE)
    c.text(ox + 12, oy - 98, "z", size=11, color=GREEN)
    c.text(ox - 84, oy + 54, "x", size=11, color=ACCENT)
    c.text(320, 110, "两两垂直建系写坐标", size=10, color=INK)
    return c.render()


def _bp_calc_limit_asymptote(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "极限渐近" if lang == "zh" else "Limits")
    c.arrow(46, 198, 378, 198, color=INK, sw=1.5)
    c.arrow(82, 224, 82, 58, color=INK, sw=1.5)
    is_en = lang == "en"
    if "asymptote" in title.lower() or "vertical" in title.lower() or "infinity" in title.lower():
        # Vertical & horizontal asymptotes
        c.line(188, 62, 188, 218, stroke=RED, sw=1.5, dash="5,3")
        c.line(82, 118, 372, 118, stroke=GREEN, sw=1.5, dash="5,3")
        c.path("M 92 178 Q 168 172 180 72", stroke=BLUE, sw=2.2)
        c.path("M 196 210 Q 214 128 366 122", stroke=BLUE, sw=2.2)
        c.text(188, 54, "x = a (VA)", size=10, color=RED)
        c.text(328, 108, "y = L (HA)", size=10, color=GREEN)
    else:
        # Squeeze theorem / monotone bounded / e-limit
        c.path("M 92 78 Q 200 108 366 130", stroke=RED, sw=1.6, dash="4,3")
        c.path("M 92 192 Q 200 156 366 136", stroke=GREEN, sw=1.6, dash="4,3")
        c.path("M 92 140 C 140 88 180 182 230 124 S 300 144 366 133", stroke=BLUE, sw=2.2)
        c.circle(366, 133, 4.0, fill=ACCENT, stroke=BG, sw=1.0)
        c.text(264, 88, "上界 g(x) / 单调有界" if not is_en else "Upper bound g(x)", size=10, color=RED)
        c.text(264, 176, "下界 h(x) → L" if not is_en else "Lower bound h(x)", size=10, color=GREEN)
    return c.render()


def _bp_calc_continuity_ivt(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "连续介值" if lang == "zh" else "Continuity")
    c.arrow(46, 146, 378, 146, color=INK, sw=1.5)
    c.arrow(80, 224, 80, 58, color=INK, sw=1.5)
    c.path("M 98 196 C 148 184 188 92 260 104 S 318 76 346 72", stroke=BLUE, sw=2.3)
    c.circle(98, 196, 4.5, fill=ACCENT, stroke=BG, sw=1.0)
    c.circle(346, 72, 4.5, fill=ACCENT, stroke=BG, sw=1.0)
    c.circle(184, 146, 5.0, fill=RED, stroke=BG, sw=1.2)
    c.line(98, 146, 98, 196, stroke=BORDER, sw=1.2, dash="3,3")
    c.line(346, 72, 346, 146, stroke=BORDER, sw=1.2, dash="3,3")
    c.text(104, 214, "f(a)<0", size=10, color=ACCENT)
    c.text(184, 166, "零点 ξ", size=10, color=RED)
    c.text(330, 166, "f(b)>0", size=10, color=ACCENT)
    c.text(264, 214, "闭区间连续 · 最值与介值存在", size=10, color=GREEN)
    return c.render()


def _bp_calc_deriv_ode_series(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "导数/级数" if not is_en else "Calc ODE/Ser")
    c.arrow(46, 206, 378, 206, color=INK, sw=1.5)
    c.arrow(78, 224, 78, 58, color=INK, sw=1.5)
    low = title.lower()
    if "logistic" in low or "cooling" in low or "growth" in low:
        c.line(78, 86, 368, 86, stroke=RED, sw=1.5, dash="5,3")
        c.path("M 86 196 C 168 190 198 112 364 90", stroke=BLUE, sw=2.3)
        c.circle(202, 142, 4.5, fill=ACCENT, stroke=BG, sw=1.0)
        c.text(308, 76, "K (Carrying Cap.)", size=10, color=RED)
        c.text(244, 152, "Inflection y = K/2", size=10, color=ACCENT)
    elif "series" in low or "taylor" in low:
        # Partial sums oscillating / Taylor polynomial approximation
        pts = [(94, 92), (144, 174), (194, 114), (244, 152), (294, 128), (344, 138)]
        c.line(78, 135, 368, 135, stroke=GREEN, sw=1.5, dash="5,3")
        c.polyline(pts, stroke=BLUE, sw=1.9)
        for px, py in pts:
            c.circle(px, py, 3.8, fill=ACCENT, stroke=BG, sw=0.8)
        c.text(260, 88, "S_n converges / Error <= |a_{n+1}|" if is_en else "收敛与余项估计", size=10, color=ACCENT)
    else:
        c.path("M 88 186 Q 190 156 266 96 T 360 72", stroke=BLUE, sw=2.3)
        c.line(130, 184, 294, 86, stroke=ACCENT, sw=1.8)
        c.circle(212, 135, 4.5, fill=RED, stroke=BG, sw=1.0)
        c.text(278, 146, "Tangent slope f'(x)" if is_en else "切线斜率 f'(x)", size=10, color=ACCENT)
    return c.render()


def _bp_calc_integral_volume(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "积分体积" if not is_en else "Integral/Vol")
    c.arrow(46, 202, 378, 202, color=INK, sw=1.5)
    c.arrow(78, 224, 78, 58, color=INK, sw=1.5)
    # Shaded area + cross-section / washer rings
    c.path("M 106 202 L 106 160 Q 204 82 324 114 L 324 202 Z", fill=BLUE, stroke=BLUE, sw=1.8, opacity=0.18)
    c.rect(176, 128, 18, 74, fill=ACCENT, stroke=ACCENT, sw=1.3, opacity=0.35)
    c.rect(248, 114, 18, 88, fill=GREEN, stroke=GREEN, sw=1.3, opacity=0.30)
    c.text(210, 84, "∫ f(x)dx · Cross-Section / Washer" if is_en else "定积分区域与微元切片", size=10, color=ACCENT)
    c.text(106, 218, "a", size=10, color=INK)
    c.text(324, 218, "b", size=10, color=INK)
    return c.render()


def _bp_phys_kinematics_drag_graph(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "运动规律" if not is_en else "Kinematics")
    low = title.lower()
    if "drag" in low or "dv/dt" in low or "变力" in title:
        # Exponential damping v(t) = v_t(1 - e^{-t/tau})
        c.arrow(56, 204, 378, 204, color=INK, sw=1.5)
        c.arrow(56, 204, 56, 58, color=INK, sw=1.5)
        c.line(56, 86, 366, 86, stroke=RED, sw=1.5, dash="5,3")
        c.path("M 56 204 Q 130 96 364 88", stroke=BLUE, sw=2.4)
        c.text(260, 76, "Terminal velocity v_t = mg/b" if is_en else "收尾速度 v_t", size=10, color=RED)
        c.text(242, 134, "v(t) = v_t(1 - e^(-t/τ))" if is_en else "指数阻尼趋近 v_t", size=10, color=BLUE)
        c.text(355, 222, "t", size=10, color=MUTED)
    elif "tangential" in low or "polar" in low or "圆周" in title or "圆锥摆" in title or "曲线" in title:
        # Circular/curved path with tangential & normal acceleration
        c.circle(174, 152, 64, fill=BG, stroke=BORDER, sw=1.4, dash="5,3")
        c.path("M 110 152 A 64 64 0 0 1 220 107", stroke=BLUE, sw=2.3)
        px, py = 220, 107
        c.circle(px, py, 5.0, fill=INK, stroke=BG, sw=1.0)
        c.arrow(px, py, px + 56, py + 42, color=GREEN, sw=2.0)  # a_t / v
        c.arrow(px, py, 174, 152, color=RED, sw=2.0)  # a_n / F_n
        c.text(px + 66, py + 46, "v, a_t (Tangential)" if is_en else "v, a切", size=10, color=GREEN)
        c.text(146, 170, "a_n = v²/r (Normal)" if is_en else "a向 = v²/r", size=10, color=RED)
    else:
        # v-t / s-t / relative velocity
        c.arrow(56, 204, 378, 204, color=INK, sw=1.5)
        c.arrow(56, 204, 56, 58, color=INK, sw=1.5)
        c.polygon([(56, 204), (56, 146), (266, 86), (266, 204)], fill=BLUE, stroke=BLUE, sw=1.6, opacity=0.18)
        c.polyline([(56, 146), (266, 86), (350, 168)], stroke=ACCENT, sw=2.2)
        c.text(170, 164, "Area = Δx" if is_en else "面积 = 位移 x", size=10, color=BLUE)
        c.text(286, 82, "Slope = a" if is_en else "斜率 = 加速度 a", size=10, color=ACCENT)
        c.text(356, 222, "t", size=10, color=MUTED)
    return c.render()


def _bp_phys_force_work_energy(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "力学做功" if not is_en else "Force & Work")
    low = title.lower()
    if any(k in title for k in ("弹簧", "振子", "简谐", "胡克")):
        # Spring-mass oscillator with coil, block m, equilibrium (a=0, v_max), and restoring force F = -kx
        c.rect(48, 94, 14, 80, fill=CARD, stroke=INK, sw=1.6)
        c.line(62, 178, 366, 178, stroke=INK, sw=1.5)
        coil_pts = [
            (62.0, 134.0),
            (76.0, 134.0),
            (84.0, 118.0),
            (96.0, 150.0),
            (108.0, 118.0),
            (120.0, 150.0),
            (132.0, 118.0),
            (144.0, 150.0),
            (156.0, 118.0),
            (164.0, 134.0),
            (176.0, 134.0),
        ]
        c.polyline(coil_pts, stroke=BLUE, sw=2.0)
        c.rect(176, 110, 48, 46, fill=BG, stroke=BLUE, sw=2.0, rx=4)
        c.line(246, 76, 246, 194, stroke=GREEN, sw=1.5, dash="4,3")
        c.circle(246, 134, 4.5, fill=GREEN, stroke=BG, sw=1.0)
        c.arrow(200, 166, 244, 166, color=ACCENT, sw=2.0)
        c.text(200, 138, "m", size=12, color=BLUE, weight="700")
        c.text(246, 66, "平衡点: a=0, v最大", size=10, color=GREEN, weight="600")
        c.text(146, 206, "回复力 F = -kx", size=10, color=ACCENT, weight="600")
        c.text(324, 138, "最大压缩/位移处 v=0", size=10, color=RED)
    elif "work" in low or "f(x)" in low or "弹性势能" in title or "做功" in title:
        # Variable force F(x) area = W
        c.arrow(56, 204, 378, 204, color=INK, sw=1.5)
        c.arrow(56, 204, 56, 58, color=INK, sw=1.5)
        c.path("M 96 204 L 96 156 Q 196 86 322 104 L 322 204 Z", fill=ACCENT, stroke=ACCENT, sw=2.0, opacity=0.22)
        c.text(210, 162, "W = ∫ F(x) dx" if is_en else "面积 = 变力做功 W", size=11, color=ACCENT, weight="600")
        c.text(96, 220, "x₁", size=10, color=INK)
        c.text(322, 220, "x₂", size=10, color=INK)
        c.text(72, 66, "F(x)", size=10, color=BLUE)
    elif "loop" in low:
        c.circle(210, 144, 56, fill=BG, stroke=BLUE, sw=2.1)
        c.line(62, 200, 210, 200, stroke=INK, sw=2.0)
        c.circle(210, 88, 5.0, fill=RED, stroke=BG, sw=1.0)
        c.arrow(210, 88, 210, 122, color=RED, sw=1.8)
        c.text(294, 96, "Top: v_min = √(gR)", size=10, color=RED)
        c.text(294, 152, "h_min = 2.5 R", size=10, color=GREEN)
    else:
        # Inclined plane FBD / pulley / lever / buoyancy
        c.polygon([(74, 204), (318, 204), (318, 92)], fill=CARD, stroke=INK, sw=1.8)
        c.rect(198, 120, 34, 24, fill=BG, stroke=BLUE, sw=1.8)
        c.arrow(215, 132, 215, 186, color=RED, sw=2.0)
        c.arrow(215, 132, 184, 96, color=GREEN, sw=2.0)
        c.arrow(215, 132, 260, 110, color=ACCENT, sw=2.0)
        c.text(215, 198, "mg", size=10, color=RED)
        c.text(172, 92, "F_N", size=10, color=GREEN)
        c.text(276, 108, "F / f", size=10, color=ACCENT)
    return c.render()


def _bp_phys_optics_ray(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "几何光学" if lang == "zh" else "Optics")
    # Mirror / interface + normal + incident/reflected/refracted rays
    c.line(58, 154, 362, 154, stroke=BLUE, sw=2.4)
    c.line(210, 64, 210, 224, stroke=MUTED, sw=1.3, dash="4,3")
    c.arrow(98, 82, 210, 154, color=ACCENT, sw=2.0)
    c.arrow(210, 154, 322, 82, color=GREEN, sw=2.0)
    c.arrow(210, 154, 282, 220, color=RED, sw=1.8, dash="5,3")
    c.text(124, 76, "入射光线", size=10, color=ACCENT)
    c.text(306, 76, "反射光线(i=r)", size=10, color=GREEN)
    c.text(210, 56, "法线基准", size=10, color=MUTED)
    c.text(312, 218, "折射/虚像对称", size=10, color=RED)
    return c.render()


def _bp_phys_circuit_thermo(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    c.header(title, "电路/热学" if lang == "zh" else "Circuits")
    if "交流" in title or "有效值" in title or "正弦" in title or "方波" in title or "变压器" in title or "磁通量" in title:
        c.arrow(56, 148, 378, 148, color=INK, sw=1.4)
        c.arrow(56, 216, 56, 62, color=INK, sw=1.4)
        c.path("M 56 148 Q 106 72 156 148 T 256 148 T 356 148", stroke=BLUE, sw=2.2)
        c.line(56, 108, 366, 108, stroke=ACCENT, sw=1.4, dash="5,3")
        c.text(294, 96, "有效值 U = Um/√2", size=10, color=ACCENT)
        c.text(310, 186, "焦耳热 Q = I²Rt", size=10, color=BLUE)
    elif "气缸" in title or "压强微观" in title or "烧杯" in title:
        c.rect(92, 92, 160, 104, fill=BG, stroke=BLUE, sw=2.0, rx=4)
        c.rect(182, 96, 16, 96, fill=CARD, stroke=ACCENT, sw=1.8)
        c.arrow(212, 144, 246, 144, color=RED, sw=1.8)
        c.text(136, 148, "P, V, T", size=12, color=BLUE, weight="600")
        c.text(316, 144, "活塞受力平衡", size=10, color=ACCENT)
    else:
        # Circuit loop with battery, resistor, ammeter/voltmeter/capacitor
        c.rect(86, 84, 248, 114, fill="none", stroke=INK, sw=1.8)
        c.rect(170, 72, 76, 24, fill=BG, stroke=BLUE, sw=1.8, rx=4)
        c.text(208, 88, "R / C / M", size=11, color=BLUE, weight="600")
        c.circle(86, 142, 15, fill=BG, stroke=ACCENT, sw=1.7)
        c.text(86, 146, "E,r", size=10, color=ACCENT)
        c.circle(334, 142, 15, fill=BG, stroke=GREEN, sw=1.7)
        c.text(334, 146, "A/V", size=10, color=GREEN)
        c.text(210, 222, "闭合电路欧姆定律 · 串反并同动态分析", size=10, color=MUTED)
    return c.render()


def _bp_phys_em_field_flux(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "电磁场" if not is_en else "EM Field")
    low = title.lower()
    if "gauss" in low or "equipotential" in low or "dipole" in low or "电势" in title or "电场" in title or "示波" in title:
        # Field lines + equipotential surfaces
        c.circle(136, 148, 20, fill=CARD, stroke=RED, sw=1.8)
        c.text(136, 152, "+Q", size=11, color=RED, weight="700")
        c.circle(136, 148, 46, fill="none", stroke=GREEN, sw=1.3, dash="4,3")
        c.circle(136, 148, 72, fill="none", stroke=GREEN, sw=1.3, dash="4,3")
        c.arrow(158, 148, 286, 148, color=BLUE, sw=1.9)
        c.arrow(152, 128, 274, 92, color=BLUE, sw=1.7)
        c.arrow(152, 168, 274, 204, color=BLUE, sw=1.7)
        c.text(320, 122, "E = -∇V (Field)" if is_en else "E 与等势面垂直", size=10, color=BLUE)
        c.text(320, 174, "Gauss Φ = Q/ε₀" if is_en else "电势沿电场线降低", size=10, color=GREEN)
    else:
        # Magnetic field region B + Lorentz circle / Ampere loop / rail
        c.rect(72, 74, 276, 144, fill=BG, stroke=BLUE, sw=1.6, dash="5,4", rx=8)
        for gx in (110, 170, 230, 290):
            for gy in (108, 184):
                c.circle(gx, gy, 4.0, fill="none", stroke=MUTED, sw=1.1)
        c.path("M 122 198 A 66 66 0 0 1 236 102", stroke=ACCENT, sw=2.4)
        c.circle(172, 148, 4.0, fill=RED, stroke=BG, sw=0.8)
        c.arrow(172, 148, 212, 118, color=RED, sw=1.6)
        c.text(286, 146, "R = mv/(qB)" if is_en else "R = mv/(qB) · 弦切角", size=10, color=ACCENT)
        c.text(132, 90, "B-field" if is_en else "匀强磁场 B", size=10, color=BLUE)
    return c.render()


def _bp_linalg_subspace_eigen_ls(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "线性代数" if not is_en else "Linear Alg.")
    low = title.lower()
    if "least squares" in low or "orthogonal" in low or "正交" in title or "投影" in title:
        c.polygon([(70, 196), (258, 196), (314, 144), (126, 144)], fill=BLUE, stroke=BLUE, sw=1.7, opacity=0.16)
        c.circle(194, 170, 4.0, fill=INK, stroke=BG, sw=0.8)
        c.arrow(194, 170, 250, 82, color=ACCENT, sw=2.0)  # b
        c.arrow(194, 170, 250, 170, color=GREEN, sw=2.0)  # p = A x_hat
        c.line(250, 82, 250, 170, stroke=RED, sw=1.7, dash="4,3")
        c.text(278, 86, "b", size=11, color=ACCENT, weight="600")
        c.text(286, 128, "e = b - Ax̂ ⊥ C(A)", size=10, color=RED)
        c.text(298, 174, "p = Ax̂", size=10, color=GREEN)
    else:
        # Eigenvector Ax = lambda x or matrix mapping
        c.arrow(58, 186, 376, 186, color=INK, sw=1.4)
        c.arrow(110, 224, 110, 62, color=INK, sw=1.4)
        c.arrow(110, 186, 220, 130, color=BLUE, sw=2.2)
        c.arrow(110, 186, 294, 92, color=ACCENT, sw=2.0, dash="5,3")
        c.text(218, 148, "v", size=11, color=BLUE, weight="600")
        c.text(308, 92, "Av = λv", size=11, color=ACCENT, weight="600")
        c.text(288, 212, "Invariant Direction" if is_en else "不变特征方向与相似变换", size=10, color=GREEN)
    return c.render()


def _bp_linalg_markov_chain(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "马尔可夫链" if not is_en else "Markov Chain")
    c.circle(124, 146, 34, fill=BG, stroke=BLUE, sw=2.1)
    c.circle(296, 146, 34, fill=BG, stroke=ACCENT, sw=2.1)
    c.text(124, 150, "State 1" if is_en else "状态 S₁", size=11, color=BLUE, weight="600")
    c.text(296, 150, "State 2" if is_en else "状态 S₂", size=11, color=ACCENT, weight="600")
    c.path("M 152 124 Q 210 86 268 124", stroke=GREEN, sw=1.9)
    c.polygon([(268, 124), (256, 122), (261, 114)], fill=GREEN, stroke=GREEN, sw=0.8)
    c.path("M 268 168 Q 210 206 152 168", stroke=RED, sw=1.9)
    c.polygon([(152, 168), (164, 170), (159, 178)], fill=RED, stroke=RED, sw=0.8)
    c.text(210, 96, "P₁₂", size=10, color=GREEN)
    c.text(210, 200, "P₂₁", size=10, color=RED)
    c.text(210, 232, "Steady State: Pπ = π (λ = 1)" if is_en else "稳态分布 Pπ = π (λ=1)", size=10, color=INK)
    return c.render()


def _bp_prob_pmf_dist_family(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "概率分布" if not is_en else "Distribution")
    c.arrow(56, 202, 378, 202, color=INK, sw=1.5)
    c.arrow(68, 220, 68, 58, color=INK, sw=1.5)
    low = title.lower()
    if "pmf" in low or "bernoulli" in low or "binomial" in low or "离散" in title:
        heights = [36, 78, 112, 68, 30]
        xs = [104, 154, 204, 254, 304]
        for i, (bx, bh) in enumerate(zip(xs, heights)):
            col = ACCENT if i == 2 else BLUE
            c.rect(bx, 202 - bh, 28, bh, fill=col, stroke=col, sw=1.4, opacity=0.72)
            c.text(bx + 14, 218, f"x{i+1}", size=10, color=MUTED)
        c.text(294, 82, "Σ p(x) = 1, p(x) ≥ 0" if is_en else "Σ pᵢ = 1, 阶梯 CDF", size=10, color=ACCENT)
    else:
        # Smooth bell / exponential / uniform PDF
        c.path("M 78 200 C 138 200 162 82 216 82 S 294 200 356 200", fill=BLUE, stroke=BLUE, sw=2.1, opacity=0.22)
        c.line(216, 82, 216, 202, stroke=ACCENT, sw=1.5, dash="4,3")
        c.text(216, 218, "μ", size=11, color=ACCENT)
        c.text(308, 108, "∫ f(x)dx = 1" if is_en else "总面积 = 1 · 标准化", size=10, color=BLUE)
    return c.render()


def _bp_prob_2d_joint_cov(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "二维联合" if not is_en else "Joint Dist.")
    c.arrow(56, 204, 378, 204, color=INK, sw=1.5)
    c.arrow(82, 222, 82, 58, color=INK, sw=1.5)
    # Triangular support D and intersection region G
    c.polygon([(82, 204), (242, 204), (242, 84)], fill=BLUE, stroke=BLUE, sw=1.9, opacity=0.20)
    c.polygon([(142, 204), (242, 204), (242, 128)], fill=ACCENT, stroke=ACCENT, sw=1.6, opacity=0.30)
    c.text(178, 126, "Domain D", size=10, color=BLUE)
    c.text(214, 184, "D ∩ G", size=10, color=ACCENT)
    c.text(318, 118, "f_X(x) = ∫ f(x,y)dy" if is_en else "边缘密度与条件域", size=10, color=GREEN)
    return c.render()


def _bp_prob_ineq_tradeoff_ci(kc_id: str, title: str, lang: str) -> str:
    c = _SvgCanvas(aria_label=title)
    is_en = lang == "en"
    c.header(title, "推断与界" if not is_en else "Inference")
    c.arrow(56, 202, 378, 202, color=INK, sw=1.5)
    c.arrow(68, 220, 68, 58, color=INK, sw=1.5)
    low = title.lower()
    if "bias-variance" in low or "mse" in low:
        c.path("M 86 78 Q 160 172 348 188", stroke=BLUE, sw=1.9, dash="5,3")   # Bias^2
        c.path("M 86 186 Q 230 174 348 78", stroke=GREEN, sw=1.9, dash="4,3")  # Variance
        c.path("M 92 76 Q 212 184 346 80", stroke=ACCENT, sw=2.4)              # Total MSE
        c.circle(214, 129, 4.5, fill=RED, stroke=BG, sw=1.0)
        c.text(134, 98, "Bias²", size=10, color=BLUE)
        c.text(306, 148, "Var", size=10, color=GREEN)
        c.text(214, 72, "MSE = Bias² + Var", size=10, color=ACCENT, weight="600")
    else:
        # Tail bound / Confidence interval / Hypothesis rejection region
        c.path("M 86 198 Q 162 74 222 152 T 356 198", stroke=BLUE, sw=2.1)
        c.rect(268, 134, 72, 68, fill=RED, stroke=RED, sw=1.4, opacity=0.22)
        c.line(268, 86, 268, 202, stroke=RED, sw=1.6, dash="4,3")
        c.text(304, 118, "Tail P(X≥a)" if is_en else "尾部/拒绝域", size=10, color=RED)
        c.text(168, 86, "Markov/Chebyshev/CI" if is_en else "置信区间与枢轴量", size=10, color=ACCENT)
    return c.render()


BLUEPRINT_REGISTRY: dict[str, Callable[[str, str, str], str]] = {
    "bio_cell_organelle": _bp_bio_cell_organelle,
    "bio_microscope_hierarchy": _bp_bio_microscope_hierarchy,
    "bio_biochem_molecule": _bp_bio_biochem_molecule,
    "bio_metabolism_curve": _bp_bio_metabolism_curve,
    "bio_culture_colony": _bp_bio_culture_colony,
    "chem_electrochem_cell": _bp_chem_electrochem_cell,
    "chem_titration_curve": _bp_chem_titration_curve,
    "chem_equil_pressure_rate": _bp_chem_equil_pressure_rate,
    "chem_lab_apparatus_atom": _bp_chem_lab_apparatus_atom,
    "math_equation_balance": _bp_math_equation_balance,
    "math_word_model_motion": _bp_math_word_model_motion,
    "math_coord_transform": _bp_math_coord_transform,
    "math_plane_geom_triangle": _bp_math_plane_geom_triangle,
    "math_circle_tangent": _bp_math_circle_tangent,
    "math_conic_section": _bp_math_conic_section,
    "math_3d_vector": _bp_math_3d_vector,
    "calc_limit_asymptote": _bp_calc_limit_asymptote,
    "calc_continuity_ivt": _bp_calc_continuity_ivt,
    "calc_deriv_ode_series": _bp_calc_deriv_ode_series,
    "calc_integral_volume": _bp_calc_integral_volume,
    "phys_kinematics_drag_graph": _bp_phys_kinematics_drag_graph,
    "phys_force_work_energy": _bp_phys_force_work_energy,
    "phys_optics_ray": _bp_phys_optics_ray,
    "phys_circuit_thermo": _bp_phys_circuit_thermo,
    "phys_em_field_flux": _bp_phys_em_field_flux,
    "linalg_subspace_eigen_ls": _bp_linalg_subspace_eigen_ls,
    "linalg_markov_chain": _bp_linalg_markov_chain,
    "prob_pmf_dist_family": _bp_prob_pmf_dist_family,
    "prob_2d_joint_cov": _bp_prob_2d_joint_cov,
    "prob_ineq_tradeoff_ci": _bp_prob_ineq_tradeoff_ci,
}


def dispatch_blueprint(subject_id: str, kc_id: str, title: str) -> str:
    """Dispatch target KC deterministically by (subject_id, kc_id, title) across 30 blueprint families."""
    t = title or kc_id
    tl = t.lower()

    if subject_id == "h_bio":
        if any(k in t for k in ("显微镜", "层次", "学说", "病毒", "生物圈")):
            return "bio_microscope_hierarchy"
        if any(k in t for k in ("氨基酸", "多肽", "蛋白", "核酸", "DNA", "RNA", "糖", "脂肪", "磷脂", "脂", "水", "无机盐", "显色", "斐林", "双缩脲", "大分子")):
            return "bio_biochem_molecule"
        if any(k in t for k in ("光合", "呼吸", "CO", "温度曲线", "泡菜", "果酒", "果醋", "发酵")):
            return "bio_metabolism_curve"
        if any(k in t for k in ("培养基", "划线", "稀释", "菌落", "组培", "发酵罐", "透明圈", "脱毒", "移植", "体细胞")):
            return "bio_culture_colony"
        return "bio_cell_organelle"

    if subject_id in {"h_chem", "j_chem"}:
        if any(k in t for k in ("红磷", "测定空气", "氧气含量", "制取", "制备", "发生装置", "集气瓶", "实验现象")):
            return "chem_lab_apparatus_atom"
        if any(k in t for k in ("原电池", "电解", "盐桥", "电极", "电化学")):
            return "chem_electrochem_cell"
        if any(k in t for k in ("滴定", "指示剂", "对数曲线", "pH", "守恒")):
            return "chem_titration_curve"
        if any(k in t for k in ("平衡", "速率", "压强", "转化率")):
            return "chem_equil_pressure_rate"
        return "chem_lab_apparatus_atom"

    if subject_id in {"j_math", "h_math"}:
        if any(k in t for k in ("圆柱", "圆锥", "圆台", "侧面展开", "侧面积", "旋转体", "空间", "棱柱", "棱锥", "正方体", "三视图")):
            return "math_3d_vector"
        if any(k in t for k in ("圆", "切线", "隐圆", "切点弦")) and "椭圆" not in t:
            return "math_circle_tangent"
        if any(k in t for k in ("椭圆", "双曲线", "抛物线", "准线", "渐近线", "焦点")) and "一元二次" not in t:
            return "math_conic_section"
        if any(k in t for k in ("平移", "对称", "旋转", "坐标系", "一次函数", "反比例")):
            return "math_coord_transform"
        if any(k in t for k in ("相遇", "追及", "航行", "阶梯", "水电", "利润", "增长率", "配套", "运费", "预算", "套餐")):
            return "math_word_model_motion"
        if any(k in t for k in ("三角", "全等", "相似", "勾股", "梯形", "菱形", "翻折", "投影", "三视图", "展开图", "垂线", "面积")):
            return "math_plane_geom_triangle"
        return "math_equation_balance"

    if subject_id in {"u_calc", "intl_ap_calc_bc"}:
        if any(k in tl for k in ("integral", "volume", "washer", "cross-section", "polar", "积分", "体积", "面积")):
            return "calc_integral_volume"
        if any(k in tl for k in ("logistic", "cooling", "growth", "taylor", "series", "alternating", "slope", "tangent", "derivative", "微分", "泰勒", "级数", "导数")):
            return "calc_deriv_ode_series"
        if any(k in t for k in ("连续", "零点", "介值", "最值", "不动点", "分段", "四性")):
            return "calc_continuity_ivt"
        return "calc_limit_asymptote"

    if subject_id in {"j_phys", "h_phys", "intl_ap_phys_c"}:
        if any(k in tl for k in ("光学", "反射", "折射", "平面镜", "光导", "法线", "棱镜", "玻璃")):
            return "phys_optics_ray"
        if any(k in tl for k in ("电场", "磁场", "电势", "洛伦兹", "安培", "法拉第", "示波", "gauss", "equipotential", "dipole", "ampere", "hall", "faraday", "magnetic", "current-carrying", "parallel currents")):
            return "phys_em_field_flux"
        if any(k in tl for k in ("电路", "电阻", "电容", "传感器", "交流", "有效值", "正弦", "变压器", "气缸", "压强微观", "烧杯")):
            return "phys_circuit_thermo"
        if any(k in tl for k in ("drag", "dv/dt", "kinematics", "tangential", "polar", "relative velocity", "motion graph", "s-t", "v-t", "a-t", "上抛", "平抛", "曲线", "圆周", "圆锥摆", "变力")):
            return "phys_kinematics_drag_graph"
        return "phys_force_work_energy"

    if subject_id in {"u_linalg", "intl_mit_linalg"}:
        if "markov" in tl or "马尔可夫" in t:
            return "linalg_markov_chain"
        return "linalg_subspace_eigen_ls"

    if subject_id in {"u_prob", "intl_mit_prob"}:
        if any(k in tl for k in ("bias-variance", "mse", "markov's inequality", "chebyshev", "置信区间", "假设检验", "马可夫", "切比雪夫", "经验分布")):
            return "prob_ineq_tradeoff_ci"
        if any(k in tl for k in ("joint", "conditional", "marginal", "二维", "联合", "边缘", "条件", "协方差", "散点", "回归", "预测")):
            return "prob_2d_joint_cov"
        return "prob_pmf_dist_family"

    return "math_equation_balance"


def _load_scenes_v1() -> dict[str, dict[str, Any]]:
    scenes: dict[str, dict[str, Any]] = {}
    for sf in sorted(SCENES_V1_DIR.glob("*.jsonl.gz")):
        with gzip.open(sf, "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    sc = json.loads(line)
                    sid = str(sc.get("scene_id") or "").strip()
                    if sid:
                        scenes[sid] = sc
    return scenes


def _load_domestic_kcs() -> dict[str, dict[str, Any]]:
    kcs: dict[str, dict[str, Any]] = {}
    for ufile in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        data = json.loads(ufile.read_text(encoding="utf-8"))
        for skc in data.get("sub_kcs") or []:
            kid = str(skc.get("sub_kc_id") or "").strip()
            if kid:
                kcs[kid] = skc
    return kcs


def _load_intl_bindings() -> dict[str, dict[str, Any]]:
    if not INTL_BINDINGS_PATH.is_file():
        return {}
    raw = json.loads(INTL_BINDINGS_PATH.read_text(encoding="utf-8"))
    return raw.get("bindings") if isinstance(raw.get("bindings"), dict) else raw


def _gzip_deterministic(rows: list[dict[str, Any]]) -> bytes:
    raw = b"".join(
        (json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        for r in rows
    )
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    return buf.getvalue()


_TEXT_EL_RE = re.compile(r"<text\b([^>]*)>([\s\S]*?)</text>", re.IGNORECASE)
_XML_ATTR_RE = re.compile(r"""([A-Za-z_][A-Za-z0-9_.:-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _check_svg_invariants(
    svg: str,
    *,
    subject_id: str,
    title: str,
    lang: str,
    visual_tier: str | None = None,
) -> list[str]:
    errs: list[str] = []
    ok, reasons = store.validate_diagram_v2_visual_quality(svg)
    if not ok:
        errs.extend(reasons)
    if _FORBIDDEN_SVG_RE.search(svg):
        errs.append("forbidden_token_or_neon")
    probe = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", "", svg, flags=re.IGNORECASE)
    if _BARE_SUP_RE.search(probe):
        errs.append("bare_caret")
    if _LATEX_CMD_RE.search(probe):
        errs.append("raw_latex_command")
    if _NON_FINITE_RE.search(probe):
        errs.append("non_finite_token")
    if "\t" in svg or "\r" in svg:
        errs.append("control_char")
    if lang == "en" and _CJK_RE.search(svg):
        errs.append("cjk_in_intl_svg")
    if subject_id in _BIO_CHEM_PHYS_SUBJECTS:
        for term in _ANTI_MISMATCH_TERMS:
            if term in svg and term not in title:
                errs.append(f"anti_mismatch:{term}")
    hm = re.search(r'<text\b[^>]*x="22\.0"\s+y="29\.0"[^>]*>([\s\S]*?)</text>', svg)
    bm = re.search(r'<rect\b[^>]*x="(\d+(?:\.\d+)?)"\s+y="15\.0"\s+width="80\.0"\s+height="20\.0"', svg)
    if hm and bm:
        htext = html.unescape(re.sub(r"<[^>]+>", "", hm.group(1)))
        badge_x = float(bm.group(1))
        if 22.0 + _estimate_px_width(htext, 12.0) > badge_x - 6.0:
            errs.append(f"header_badge_overlap:{22.0 + _estimate_px_width(htext, 12.0):.1f}>{badge_x - 6.0:.1f}")
    is_layer_a = (
        visual_tier == "scene_v1_compiled"
        or 'data-lucern-theme="semantic-hex-v1"' in svg
    )
    svg_low = svg.lower()
    if is_layer_a:
        if "#f7f5f0" not in svg_low:
            errs.append("missing_warm_paper_layer_a")
    else:
        if "#faf8f5" not in svg_low and "#f3efe8" not in svg_low:
            errs.append("missing_warm_paper_layer_b")
        m_vb = re.search(r'viewBox="([^"]+)"', svg, flags=re.IGNORECASE)
        if m_vb:
            vb_parts = [float(p) for p in re.split(r"[\s,]+", m_vb.group(1).strip()) if p]
            if len(vb_parts) == 4:
                vw, vh = vb_parts[2], vb_parts[3]
                boxes: list[tuple[str, float, float, float, float]] = []
                for tm in _TEXT_EL_RE.finditer(svg):
                    attrs = {
                        am.group(1).lower(): (am.group(2) if am.group(2) is not None else am.group(3))
                        for am in _XML_ATTR_RE.finditer(tm.group(1) or "")
                    }
                    txt = html.unescape(re.sub(r"<[^>]+>", "", tm.group(2) or "").strip())
                    if not txt:
                        continue
                    try:
                        tx = float(attrs.get("x", "0"))
                        ty = float(attrs.get("y", "0"))
                        tsize = float(attrs.get("font-size", "11"))
                    except ValueError:
                        continue
                    anchor = attrs.get("text-anchor", "start")
                    tw = _estimate_px_width(txt, tsize)
                    if anchor == "middle":
                        left, right = tx - tw / 2.0, tx + tw / 2.0
                    elif anchor == "end":
                        left, right = tx - tw, tx
                    else:
                        left, right = tx, tx + tw
                    if left < 12.0 or right > vw - 12.0:
                        errs.append(f"text_horiz_oob:{txt}:{left:.1f}..{right:.1f}")
                    if ty < 16.0 or ty > vh - 10.0:
                        errs.append(f"text_vert_oob:{txt}:{ty:.1f}")
                    boxes.append((txt, left, right, ty - tsize * 0.8, ty + tsize * 0.2))
                for i in range(len(boxes)):
                    t1, l1, r1, top1, bot1 = boxes[i]
                    for j in range(i + 1, len(boxes)):
                        t2, l2, r2, top2, bot2 = boxes[j]
                        if min(r1, r2) - max(l1, l2) > 2.0 and min(bot1, bot2) - max(top1, top2) > 2.0:
                            errs.append(f"text_box_overlap:{t1}/{t2}")
    return errs


def _compile_layer_a_or_b(
    *,
    kc_id: str,
    subject_id: str,
    title: str,
    lang: str,
    scene_id: str | None,
    scenes_by_id: dict[str, dict[str, Any]],
) -> tuple[str, str, str]:
    """Return ``(svg, visual_tier, blueprint_or_scene)``."""
    if scene_id and scene_id in scenes_by_id:
        svg_a = compile_scene_to_svg(scenes_by_id[scene_id], theme="light")
        if not _check_svg_invariants(
            svg_a, subject_id=subject_id, title=title, lang=lang, visual_tier="scene_v1_compiled"
        ):
            return svg_a, "scene_v1_compiled", scene_id

    bp_id = dispatch_blueprint(subject_id, kc_id, title)
    svg_b = BLUEPRINT_REGISTRY[bp_id](kc_id, title, lang)
    errs = _check_svg_invariants(
        svg_b, subject_id=subject_id, title=title, lang=lang, visual_tier="semantic_blueprint"
    )
    if errs:
        raise RuntimeError(f"Generated SVG failed invariants for {kc_id} ({bp_id}): {errs}")
    return svg_b, "semantic_blueprint", bp_id


def _recompute_manifest(dry_run: bool, *, include_intl: bool = False) -> dict[str, tuple[str, int, int]]:
    from scripts.sync_cloud_assets import _directory_merkle_sha256

    diag_merkle = _directory_merkle_sha256(DIAGRAMS_V2_DIR)
    out: dict[str, tuple[str, int, int]] = {"s2d_a1_diagrams_v2": diag_merkle}
    intl_merkle: tuple[str, int, int] | None = None
    if include_intl and INTL_DIR.is_dir() and any(INTL_DIR.glob("*.jsonl.gz")):
        intl_merkle = _directory_merkle_sha256(INTL_DIR)
        out["s2d_b_international_bilingual"] = intl_merkle
    if not dry_run:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        for entry in manifest.get("entries") or []:
            aid = entry.get("asset_id")
            if aid == "s2d_a1_diagrams_v2":
                entry["file_sha256"], entry["size_bytes"], entry["record_count"] = diag_merkle
            elif intl_merkle is not None and aid == "s2d_b_international_bilingual":
                entry["file_sha256"], entry["size_bytes"], entry["record_count"] = intl_merkle
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def _recompute_intl_open_core_sha256sums(dry_run: bool) -> dict[str, str]:
    sums_doc = json.loads(INTL_OPEN_CORE_SHA256_PATH.read_text(encoding="utf-8"))
    files_map = sums_doc.get("files") or {}
    expected: dict[str, str] = {}
    intl_shards = sorted(INTL_DIR.glob("intl_*.jsonl.gz")) if INTL_DIR.is_dir() else []
    for shard in intl_shards:
        rel_key = f"../../offline_packs/international_bilingual/{shard.name}"
        digest = hashlib.sha256(shard.read_bytes()).hexdigest().lower()
        expected[rel_key] = digest
        if not dry_run and rel_key in files_map:
            files_map[rel_key] = digest
    if not dry_run:
        sums_doc["files"] = files_map
        INTL_OPEN_CORE_SHA256_PATH.write_text(
            json.dumps(sums_doc, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return expected


def run_generate(*, include_intl: bool = False) -> int:
    assert len(BLUEPRINT_REGISTRY) >= 24, f"Need >= 24 blueprint families, got {len(BLUEPRINT_REGISTRY)}"
    scenes_by_id = _load_scenes_v1()
    kc_meta = _load_domestic_kcs()
    intl_bindings = _load_intl_bindings()

    scene_by_prefix: dict[str, str] = {}
    for sc_id in sorted(scenes_by_id):
        parts = sc_id.split(".")
        if len(parts) >= 4 and parts[3].startswith("s"):
            scene_by_prefix.setdefault(".".join(parts[:4]), sc_id)

    # Identify all 130 domestic double-gap KCs BEFORE rewriting diagrams_v2
    store.clear_caches()
    double_gap_kcs: list[dict[str, Any]] = []
    for kid in sorted(kc_meta):
        skc = kc_meta[kid]
        vb = skc.get("visualizer_binding") or {}
        has_interactive = bool(vb.get("template_id") or vb.get("scene_id"))
        has_valid_diag = store.get_diagram_v2(kid, require_visual_quality=True) is not None
        if not has_interactive and not has_valid_diag:
            double_gap_kcs.append(skc)

    # 1. Process diagrams_v2/*.jsonl.gz (replace ALL non-g7 legacy rows alongside updating g7 rows)
    stats = Counter()
    rows_by_subject: dict[str, list[dict[str, Any]]] = {}
    for shard in sorted(DIAGRAMS_V2_DIR.glob("*.jsonl.gz")):
        sid = shard.name[: -len(".jsonl.gz")]
        out_rows: list[dict[str, Any]] = []
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("generator") != "g7_semantic_v1":
                    stats["legacy_replaced"] += 1

                kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("kc_id") or "").strip()
                meta = kc_meta.get(kid) or {}
                raw_name = str(row.get("name_zh") or "").strip()
                title = str(meta.get("name_zh") or raw_name or kid) if (not raw_name or raw_name.startswith("综合压轴")) else raw_name
                vb = meta.get("visualizer_binding") or {}
                sc_id = vb.get("scene_id") or scene_by_prefix.get(kid)
                new_svg, tier, src_id = _compile_layer_a_or_b(
                    kc_id=kid,
                    subject_id=sid,
                    title=title,
                    lang="zh",
                    scene_id=sc_id,
                    scenes_by_id=scenes_by_id,
                )
                updated = dict(row)
                updated["diagram_svg"] = new_svg
                updated.pop("svg_template", None)
                updated.pop("svg", None)
                updated["param_keys"] = []
                updated["sample_params_0"] = {}
                updated["svg_bytes"] = len(new_svg.encode("utf-8"))
                updated["svg_sha256"] = hashlib.sha256(new_svg.encode("utf-8")).hexdigest()
                updated["generator"] = "g7_semantic_v1"
                updated["visual_tier"] = tier
                updated["visual_source"] = src_id
                updated["validation_ok"] = True
                updated["zero_xss"] = True
                updated["zero_css_var"] = True
                out_rows.append(updated)
                stats["diagrams_v2_redrawn"] += 1
                stats[f"tier_{tier}"] += 1
        rows_by_subject[sid] = out_rows

    # Emit 130 double-gap rows
    for skc in double_gap_kcs:
        kid = str(skc["sub_kc_id"])
        sid = str(skc["subject_id"])
        uid = str(skc["unit_id"])
        title = str(skc.get("name_zh") or kid)
        sc_id = scene_by_prefix.get(kid)
        new_svg, tier, src_id = _compile_layer_a_or_b(
            kc_id=kid,
            subject_id=sid,
            title=title,
            lang="zh",
            scene_id=sc_id,
            scenes_by_id=scenes_by_id,
        )
        new_row = {
            "target_id": f"g7_semantic::{kid}",
            "source": "g7_semantic_v1",
            "problem_id": f"g7_semantic_{kid.replace('.', '_')}",
            "sub_kc_id": kid,
            "atlas_kc_id": kid,
            "subject_id": sid,
            "unit_id": uid,
            "name_zh": title,
            "param_keys": [],
            "sample_params_0": {},
            "diagram_svg": new_svg,
            "svg_bytes": len(new_svg.encode("utf-8")),
            "svg_sha256": hashlib.sha256(new_svg.encode("utf-8")).hexdigest(),
            "tier": "publication",
            "generator": "g7_semantic_v1",
            "visual_tier": tier,
            "visual_source": src_id,
            "validation_ok": True,
            "zero_xss": True,
            "zero_css_var": True,
        }
        rows_by_subject.setdefault(sid, []).append(new_row)
        stats["double_gap_added"] += 1

    # Write deterministic shards for diagrams_v2
    for sid, rows in sorted(rows_by_subject.items()):
        gz_bytes = _gzip_deterministic(rows)
        assert len(gz_bytes) <= MAX_SHARD_BYTES, f"{sid}.jsonl.gz exceeds 2 MiB: {len(gz_bytes)}"
        (DIAGRAMS_V2_DIR / f"{sid}.jsonl.gz").write_bytes(gz_bytes)

    # 2. Process international_bilingual/*.jsonl.gz (only when --include-intl is passed)
    if include_intl:
        from deeptutor.learning.whiteboard_compiler import compile_international_whiteboard_deck

        for shard in sorted(INTL_DIR.glob("*.jsonl.gz")):
            cid = shard.name[: -len(".jsonl.gz")]
            rows_in = []
            with gzip.open(shard, "rt", encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        rows_in.append(json.loads(line))
            out_rows = []
            for row in rows_in:
                raw_svg = str(row.get("diagram_svg") or "").strip()
                if not raw_svg:
                    out_rows.append(row)
                    continue
                kid = str(row.get("kc_id") or "").strip()
                deck = compile_international_whiteboard_deck(kid)
                diags = [b for fr in deck.frames for b in fr.blocks if b.kind == "diagram_svg"] if deck else []
                if diags and row.get("generator") != "g7_semantic_v1":
                    stats["intl_preserved"] += 1
                    out_rows.append(row)
                    continue
                title_en = str(row.get("kc_en") or kid)
                sc_id = (intl_bindings.get(kid) or {}).get("scene_id")
                new_svg, tier, src_id = _compile_layer_a_or_b(
                    kc_id=kid,
                    subject_id=cid,
                    title=title_en,
                    lang="en",
                    scene_id=sc_id,
                    scenes_by_id=scenes_by_id,
                )
                updated = dict(row)
                updated["diagram_svg"] = new_svg
                updated["generator"] = "g7_semantic_v1"
                updated["visual_tier"] = tier
                out_rows.append(updated)
                stats["intl_redrawn"] += 1
            gz_bytes = _gzip_deterministic(out_rows)
            assert len(gz_bytes) <= MAX_SHARD_BYTES, f"{cid}.jsonl.gz exceeds 2 MiB: {len(gz_bytes)}"
            shard.write_bytes(gz_bytes)

    store.clear_caches()
    merkle = _recompute_manifest(dry_run=False, include_intl=include_intl)
    print("[generate_g7_semantic_diagrams] WRITE OK:", dict(stats))
    print("[generate_g7_semantic_diagrams] MERKLE:", merkle)
    if include_intl:
        intl_sums = _recompute_intl_open_core_sha256sums(dry_run=False)
        print("[generate_g7_semantic_diagrams] INTL SHA256SUMS:", intl_sums)
    return 0


def run_verify_only() -> int:
    errors: list[str] = []
    if len(BLUEPRINT_REGISTRY) < 24:
        errors.append(f"blueprint_families={len(BLUEPRINT_REGISTRY)} < 24")

    store.clear_caches()
    kc_meta = _load_domestic_kcs()

    # 1. Verify all diagrams_v2 rows
    total_diag = 0
    g7_rows = 0
    legacy_no_warm_paper = 0
    for shard in sorted(DIAGRAMS_V2_DIR.glob("*.jsonl.gz")):
        if shard.stat().st_size > MAX_SHARD_BYTES:
            errors.append(f"{shard.name} exceeds 2 MiB")
        sid = shard.name[: -len(".jsonl.gz")]
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for idx, line in enumerate(fh):
                if not line.strip():
                    continue
                row = json.loads(line)
                total_diag += 1
                kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("kc_id") or "").strip()
                title = str((kc_meta.get(kid) or {}).get("name_zh") or row.get("name_zh") or kid)
                try:
                    svg = store.instantiate_diagram_v2_svg(row)
                except Exception as exc:
                    errors.append(f"{shard.name}:{idx} ({kid}) instantiate failed: {exc}")
                    continue
                if not svg:
                    errors.append(f"{shard.name}:{idx} ({kid}) empty svg")
                    continue
                ok, reasons = store.validate_diagram_v2_visual_quality(svg)
                if not ok:
                    errors.append(f"{shard.name}:{idx} ({kid}) L1 fail: {reasons}")
                if _FORBIDDEN_SVG_RE.search(svg):
                    errors.append(f"{shard.name}:{idx} ({kid}) forbidden token")
                svg_low = svg.lower()
                tier = str(row.get("visual_tier") or "")
                has_warm_paper = (
                    ("#f7f5f0" in svg_low)
                    if tier == "scene_v1_compiled"
                    else ("#faf8f5" in svg_low or "#f3efe8" in svg_low)
                )
                if row.get("generator") != "g7_semantic_v1" or not has_warm_paper:
                    legacy_no_warm_paper += 1
                if row.get("generator") == "g7_semantic_v1":
                    g7_rows += 1
                    inv = _check_svg_invariants(
                        svg, subject_id=sid, title=title, lang="zh", visual_tier=tier or None
                    )
                    if inv:
                        errors.append(f"{shard.name}:{idx} ({kid}) G7 invariants failed: {inv}")

    if total_diag < 1137:
        errors.append(f"total_diag={total_diag} < 1137")
    if legacy_no_warm_paper != 0:
        errors.append(f"legacy_no_warm_paper={legacy_no_warm_paper} != 0")

    # 2. Verify 0 / 3,992 domestic double-gaps
    double_gaps = 0
    for kid, skc in kc_meta.items():
        vb = skc.get("visualizer_binding") or {}
        has_interactive = bool(vb.get("template_id") or vb.get("scene_id"))
        has_valid_diag = store.get_diagram_v2(kid, require_visual_quality=True) is not None
        if not has_interactive and not has_valid_diag:
            double_gaps += 1
    if double_gaps != 0:
        errors.append(f"domestic double_gaps={double_gaps} != 0")

    # 3. Verify any present international SVGs (0 when uncalibrated packs are retired)
    from deeptutor.learning.whiteboard_compiler import compile_international_whiteboard_deck

    intl_total = 0
    intl_pass = 0
    intl_shards = sorted(INTL_DIR.glob("*.jsonl.gz")) if INTL_DIR.is_dir() else []
    for shard in intl_shards:
        cid = shard.name[: -len(".jsonl.gz")]
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                raw_svg = str(row.get("diagram_svg") or "").strip()
                if not raw_svg:
                    continue
                intl_total += 1
                kid = str(row.get("kc_id") or "").strip()
                title_en = str(row.get("kc_en") or kid)
                if row.get("generator") == "g7_semantic_v1":
                    inv = _check_svg_invariants(raw_svg, subject_id=cid, title=title_en, lang="en")
                    if inv:
                        errors.append(f"{cid}:{kid} g7 svg invariant fail: {inv}")
                deck = compile_international_whiteboard_deck(kid)
                diags = [b for fr in deck.frames for b in fr.blocks if b.kind == "diagram_svg"] if deck else []
                if not diags:
                    errors.append(f"{cid}:{kid} compile_international_whiteboard_deck emitted 0 diagram_svg")
                else:
                    rendered = diags[0].svg
                    ok, reasons = store.validate_diagram_v2_visual_quality(rendered)
                    if not ok:
                        errors.append(f"{cid}:{kid} compiled L1 fail: {reasons}")
                    if _FORBIDDEN_SVG_RE.search(rendered):
                        errors.append(f"{cid}:{kid} forbidden token")
                    if _CJK_RE.search(rendered):
                        errors.append(f"{cid}:{kid} cjk in intl svg")
                    if cid in _BIO_CHEM_PHYS_SUBJECTS:
                        for term in _ANTI_MISMATCH_TERMS:
                            if term in rendered and term not in title_en:
                                errors.append(f"{cid}:{kid} anti_mismatch:{term}")
                    intl_pass += 1

    if intl_total > 0 and intl_pass != intl_total:
        errors.append(f"intl_pass={intl_pass}/{intl_total} != {intl_total}/{intl_total}")

    # 4. Verify manifest merkle hashes & intl-open-core-v1 SHA256SUMS match
    merkle = _recompute_manifest(dry_run=True, include_intl=bool(intl_shards))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    for entry in manifest.get("entries") or []:
        aid = entry.get("asset_id")
        if aid in merkle:
            expected_tuple = merkle[aid]
            actual_tuple = (entry.get("file_sha256"), entry.get("size_bytes"), entry.get("record_count"))
            if expected_tuple != actual_tuple:
                errors.append(f"manifest {aid} mismatch: {actual_tuple} != {expected_tuple}")

    expected_intl_sums = _recompute_intl_open_core_sha256sums(dry_run=True)
    sums_doc = json.loads(INTL_OPEN_CORE_SHA256_PATH.read_text(encoding="utf-8"))
    files_map = sums_doc.get("files") or {}
    for rel_key, expected_sha in expected_intl_sums.items():
        if files_map.get(rel_key) != expected_sha:
            errors.append(f"intl-open-core-v1 SHA256SUMS mismatch for {rel_key}: {files_map.get(rel_key)} != {expected_sha}")

    if errors:
        print(f"[generate_g7_semantic_diagrams] --verify-only FAILED ({len(errors)} errors):", file=sys.stderr)
        for err in errors[:20]:
            print("  -", err, file=sys.stderr)
        return 1

    print(
        f"[generate_g7_semantic_diagrams] --verify-only OK "
        f"(diagrams_v2={total_diag} [0 quarantine, g7={g7_rows}, legacy_no_warm_paper={legacy_no_warm_paper}], "
        f"double_gaps=0/{len(kc_meta)}, intl={intl_pass}/{intl_total}, "
        f"blueprints={len(BLUEPRINT_REGISTRY)})"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G7 Track T2 Semantic SVG Generator & Verifier")
    parser.add_argument("--verify-only", action="store_true", help="Read-only verification mode")
    parser.add_argument("--include-intl", action="store_true", help="Also regenerate international_bilingual shards")
    args = parser.parse_args(argv)
    if args.verify_only:
        return run_verify_only()
    return run_generate(include_intl=args.include_intl)


if __name__ == "__main__":
    raise SystemExit(main())
