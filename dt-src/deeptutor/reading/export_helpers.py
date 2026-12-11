"""Minimal shared export audit helpers (OMML math check + non-math region masking)."""

from __future__ import annotations

import re

from deeptutor.utils.latex.omml import latex_to_omml_xml, latex_to_omml_xml_checked
from deeptutor.utils.latex.scanner import scan_spans

_VERBATIM_ENV_RE = re.compile(
    r"\\begin\{(verbatim|lstlisting|minted)\*?\}.*?\\end\{\1\*?\}",
    re.DOTALL,
)
_LATEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_MD_COMMENT_RE = re.compile(r"(?m)(?:^[ \t]*|(?<=[\s{,;]))(?<!\\)%[^\n]*")


def mask_non_math_regions(text: str, *, source_kind: str = "markdown_plain") -> str:
    """Mask code blocks, inline code, verbatim envs, and LaTeX `%` comments preserving line/char offsets."""
    if not text:
        return ""

    mask_ranges: list[tuple[int, int]] = []
    if "`" in text or "~~~" in text or "\\verb" in text:
        for span in scan_spans(text):
            if span.kind == "code":
                mask_ranges.append((span.start, span.end))

    has_verbatim = (
        "\\begin{verbatim" in text
        or "\\begin{lstlisting" in text
        or "\\begin{minted" in text
    )
    has_comment = "%" in text

    if not mask_ranges and not has_verbatim and not has_comment:
        return text

    chars = list(text)

    def _mask_span(start: int, end: int) -> None:
        for idx in range(start, min(end, len(chars))):
            if chars[idx] != "\n":
                chars[idx] = " "

    for start, end in mask_ranges:
        _mask_span(start, end)

    if has_verbatim:
        current = "".join(chars)
        for m in _VERBATIM_ENV_RE.finditer(current):
            _mask_span(m.start(), m.end())

    if has_comment:
        current = "".join(chars)
        comment_re = _LATEX_COMMENT_RE if source_kind == "latex" else _MD_COMMENT_RE
        for m in comment_re.finditer(current):
            _mask_span(m.start(), m.end())

    return "".join(chars)


__all__ = [
    "latex_to_omml_xml",
    "latex_to_omml_xml_checked",
    "mask_non_math_regions",
]
