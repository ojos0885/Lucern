"""Pure-stdlib SVG/HTML security & hygiene sanitization helpers.

Shared by ``quality_gate.py`` and ``step_scaffold_runtime.py`` so that
``deeptutor.learning.atlas`` does not eagerly import ``deeptutor.agents.visualize``.
(Do NOT import this module from ``offline_tutor_store.py`` — that module
enforces a strict single-file stdlib AST allowlist.)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import html
import re

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)

_SVG_XSS_RE = re.compile(
    r"<script\b|<foreignObject\b|\bon\w+\s*=|javascript:|vbscript:|data:image/svg\+xml|https?://",
    re.IGNORECASE,
)

_SVG_ANIMATE_TAG_RE = re.compile(r"<(?:set|animate\w*)\b([^>]*)>", re.IGNORECASE)
_SVG_BAD_ANIM_ATTR_RE = re.compile(
    r"""\battributeName\s*=\s*(?:['"])?\s*(?:on\w+|(?:xlink:)?href)\b""",
    re.IGNORECASE,
)

_HTML_UNSAFE_RE = re.compile(
    r"<foreignObject\b|\beval\s*\(|\bnew\s+Function\b|https?://",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FallbackAuditReport:
    """Lightweight stdlib audit report compatible with ``VisualizationAuditReport``."""

    ok: bool
    normalized_payload: str
    error: str = ""
    hard_errors: list[str] = field(default_factory=list)
    soft_warnings: list[str] = field(default_factory=list)


def sanitize_diagram_svg(raw_svg: str) -> str:
    """Return ``raw_svg`` stripped if it passes XSS/URL checks, else ``""``."""
    s = str(raw_svg or "").strip()
    if not s:
        return ""
    if not re.match(r"^<svg\b[\s\S]*</svg>$", s, re.IGNORECASE):
        return ""
    decoded = html.unescape(s)
    for probe in (s, decoded):
        url_probe = _W3C_SVG_XMLNS_RE.sub("", probe)
        if _SVG_XSS_RE.search(url_probe):
            return ""
        for m in _SVG_ANIMATE_TAG_RE.finditer(probe):
            if _SVG_BAD_ANIM_ATTR_RE.search(m.group(1)):
                return ""
    return s


def audit_html_or_svg_fallback(
    visualizer_id: str,
    raw: str,
    *,
    attempt: int = 1,
) -> FallbackAuditReport:
    """Stdlib fallback for ``validate_and_audit_visualization`` in headless runs."""
    del attempt
    vid = (visualizer_id or "").strip().lower()
    text = str(raw or "").strip()
    if not text:
        return FallbackAuditReport(
            ok=False,
            normalized_payload=text,
            error="Generated code is empty.",
            hard_errors=["Generated code is empty."],
        )

    hard_errors: list[str] = []
    if vid == "svg":
        if not sanitize_diagram_svg(text):
            hard_errors.append("SVG failed sanitization check.")
        elif "viewBox" not in text:
            hard_errors.append("SVG root is missing a viewBox attribute.")
    elif vid == "html":
        lowered = text.lower()
        if not any(tok in lowered for tok in ("<html", "<!doctype", "<body", "<div")):
            hard_errors.append("Output does not look like a renderable HTML document.")
        url_probe = _W3C_SVG_XMLNS_RE.sub("", text)
        if _HTML_UNSAFE_RE.search(url_probe):
            hard_errors.append("HTML payload contains forbidden external URL or dynamic eval.")
    return FallbackAuditReport(
        ok=not hard_errors,
        normalized_payload=text,
        error="; ".join(hard_errors[:5]),
        hard_errors=hard_errors,
    )


__all__ = [
    "FallbackAuditReport",
    "audit_html_or_svg_fallback",
    "sanitize_diagram_svg",
]
