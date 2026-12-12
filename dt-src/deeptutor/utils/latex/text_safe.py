"""Canonical math-safe text processing primitives for Lucern backend services.

Prevents systemic LaTeX corruption across OCR ingestion, search snippets,
active reading briefs, symbol glossaries, extractive cloze, flashcards,
and subtitle/markdown sanitization:
- Compacts MinerU OCR spaced LaTeX (`B _ { 1 }`, `\\frac { 1 } { 3 }`, `\\begin { aligned }`).
- Collapses multiline `$$\\n...\\n$$` without demoting display-only environments.
- Truncates & windows text strictly at math-span boundaries (zero unclosed `$`/`$$`).
- Splits sentences and runs prose regexes strictly outside math spans.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Callable

_DISPLAY_ONLY_ENV_RE = re.compile(
    r"\\begin\s*\{\s*(?:align|aligned|alignedat|alignat|equation|gather|multline|flalign|eqnarray|"
    r"array|matrix|pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|cases|tabular|split)\*?\s*\}|\\tag\b"
)
_FORMULA_INTRO_CONTINUATION_RE = re.compile(
    r"([知得有为即记使:,，：]|满足|使得|如下|可知|推得|写作|记为|定义为)\s*\n+\s*(\$\$|\\\[|\$)"
)
_COMPACT_CMD_RE = re.compile(
    r"\\(frac|dfrac|tfrac|binom|sqrt|mathrm|mathbf|mathbb|mathcal|mathfrak|mathscr|"
    r"boldsymbol|hat|tilde|bar|vec|overline|underline|text|mbox|operatorname)\s+\{"
)
_COMPACT_ENV_RE = re.compile(r"\\(begin|end)\s*\{\s*([A-Za-z]+\*?)\s*\}")
_MULTILINE_DISPLAY_RE = re.compile(r"\$\$\s*([\s\S]+?)\s*\$\$")

# Matches display `$$...$$`, `\[...\]`, `\(...\)`, and single-dollar `$...$`
# (consuming `\$` and `\\` atomically so `\\$` closes properly and `\$` inside math doesn't terminate early).
_MATH_SPAN_RE = re.compile(
    r"\$\$[\s\S]+?\$\$"
    r"|\\\[[\s\S]+?\\\]"
    r"|\\\([\s\S]+?\\\)"
    r"|(?<!\\)\$(?!\$)(?:\\.|[^$\\\n])+?\$"
)


def _is_currency_like(inner: str) -> bool:
    """Reject accidental currency spans like `$800 and $199` when matching loose `$...$`."""
    s = inner.strip()
    if not s:
        return True
    if not s[0].isdigit():
        return False
    if re.search(r"[\\^_{}=<>|()[\]±×÷·+\-*/]", s):
        return False
    return bool(re.search(r"[\s\u4e00-\u9fff]", s))


def _iter_math_spans(text: str) -> list[tuple[int, int, str]]:
    """Return non-overlapping `(start, end, kind)` math spans in `text`."""
    if not text or ("$" not in text and "\\" not in text):
        return []
    spans: list[tuple[int, int, str]] = []
    for m in _MATH_SPAN_RE.finditer(text):
        tok = m.group(0)
        if tok.startswith("$$") or tok.startswith("\\["):
            spans.append((m.start(), m.end(), "display"))
        elif tok.startswith("\\("):
            spans.append((m.start(), m.end(), "inline"))
        else:
            inner = tok[1:-1]
            if not _is_currency_like(inner):
                spans.append((m.start(), m.end(), "inline"))
    return spans


def compact_ocr_latex(tex: str) -> str:
    """Tighten MinerU OCR spaced scripts, braces, environments, and commands."""
    s = re.sub(r"[ \t]+", " ", (tex or "").strip())
    s = _COMPACT_ENV_RE.sub(r"\\\1{\2}", s)
    s = re.sub(r"\s*([_^])\s*\{\s*", r"\1{", s)
    s = re.sub(r"\{\s+", "{", s)
    s = re.sub(r"\s+\}", "}", s)
    s = re.sub(r"\}\s+\{", "}{", s)
    s = _COMPACT_CMD_RE.sub(r"\\\1{", s)
    s = re.sub(r"\\left\s*\\\{", r"\\left\\{", s)
    s = re.sub(r"\\right\s*\\\}", r"\\right\\}", s)
    s = re.sub(r"\s*,\s*", ", ", s)
    return s.strip()


def compact_ocr_latex_in_markdown(text: str) -> str:
    """Compact MinerU OCR spaced LaTeX inside math spans while tightening loose `$ x $` -> `$x$`."""
    if not text or ("$" not in text and "\\" not in text):
        return text or ""

    def _repl(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok.startswith("$$") and tok.endswith("$$"):
            inner = tok[2:-2]
            if "\n" in inner and _DISPLAY_ONLY_ENV_RE.search(inner):
                # Preserve line breaks inside multi-line align/equation environments
                compacted_lines = [compact_ocr_latex(ln) for ln in inner.splitlines()]
                return "$$\n" + "\n".join(ln for ln in compacted_lines if ln) + "\n$$"
            compacted = compact_ocr_latex(inner)
            return f"$${compacted}$$" if compacted else ""
        if tok.startswith("\\[") and tok.endswith("\\]"):
            compacted = compact_ocr_latex(tok[2:-2])
            return f"\\[{compacted}\\]" if compacted else ""
        if tok.startswith("\\(") and tok.endswith("\\)"):
            compacted = compact_ocr_latex(tok[2:-2])
            return f"\\({compacted}\\)" if compacted else ""
        inner = tok[1:-1]
        if _is_currency_like(inner):
            return tok
        compacted = compact_ocr_latex(inner)
        return f"${compacted}$" if compacted else ""

    return _MATH_SPAN_RE.sub(_repl, text)


def collapse_display_math(text: str, *, allow_inline_demotion: bool = True) -> str:
    """Collapse multiline `$$\\n...\\n$$` onto one line so line/sentence splitters never drop `$$`.

    Display-only environments (`align`, `equation`, `gather`, `multline`, `flalign`, `eqnarray`)
    and `\\tag{...}` ALWAYS stay wrapped in `$$...$$` so KaTeX never throws a display-mode error.
    """
    if not text:
        return ""

    def _collapse_block(m: re.Match[str]) -> str:
        inner = m.group(1)
        if _DISPLAY_ONLY_ENV_RE.search(inner):
            compacted = " ".join(compact_ocr_latex(ln) for ln in inner.splitlines() if ln.strip())
            return f"$${compacted}$$" if compacted else ""
        compacted = compact_ocr_latex(inner.replace("\n", " "))
        if not compacted:
            return ""
        return f"${compacted}$" if allow_inline_demotion else f"$${compacted}$$"

    out = _MULTILINE_DISPLAY_RE.sub(_collapse_block, text)
    return compact_ocr_latex_in_markdown(out)


def balance_math_delimiters(text: str) -> str:
    """Drop any trailing unclosed `$` or `$$` delimiter so snippets never break KaTeX."""
    if not text or "$" not in text:
        return text or ""

    single_positions: list[int] = []
    double_positions: list[int] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\":
            # Count consecutive backslashes; odd count escapes the following character.
            bs = 0
            while i + bs < n and text[i + bs] == "\\":
                bs += 1
            i += bs
            if bs % 2 == 1 and i < n:
                i += 1
            continue
        if text[i] == "$":
            if i + 1 < n and text[i + 1] == "$":
                double_positions.append(i)
                i += 2
                continue
            single_positions.append(i)
        i += 1

    cut: int | None = None
    if len(double_positions) % 2 == 1:
        cut = double_positions[-1]
    if len(single_positions) % 2 == 1:
        pos = single_positions[-1]
        if cut is None or pos < cut:
            cut = pos

    if cut is not None:
        return text[:cut].rstrip(" ,;，；、")
    return text


def truncate_math_safe(
    text: str,
    limit: int,
    *,
    suffix: str = "…",
    overflow_budget: int = 48,
) -> str:
    """Truncate `text` to `limit` chars without ever slicing inside `$...$` or `$$...$$`."""
    cleaned = text or ""
    if limit <= 0:
        return ""
    if len(cleaned) <= limit:
        return balance_math_delimiters(cleaned)

    cut = max(1, limit - len(suffix))
    for start, end, _kind in _iter_math_spans(cleaned):
        if start < cut < end:
            if end <= limit + overflow_budget:
                cut = end
            elif start > 0:
                cut = start
            else:
                # Formula starts at index 0 and exceeds overflow_budget: keep full formula
                # up to a generous hard ceiling rather than bisecting it into broken TeX.
                if end <= limit + 240:
                    cut = end
                else:
                    return ""
            break
        if start >= cut:
            break

    trimmed = cleaned[:cut].rstrip(" ,;，；、")
    trimmed = balance_math_delimiters(trimmed)
    if len(trimmed) < len(cleaned) and suffix:
        return trimmed + suffix
    return trimmed


def extract_math_safe_window(
    text: str,
    start: int,
    end: int,
    *,
    max_len: int | None = None,
) -> str:
    """Extract `text[start:end]` expanded/trimmed cleanly to math-span boundaries on BOTH edges."""
    if not text:
        return ""
    n = len(text)
    lo = max(0, min(start, n))
    hi = max(lo, min(end, n))
    if lo >= hi:
        return ""

    spans = _iter_math_spans(text)
    for s_start, s_end, _kind in spans:
        if s_start < lo < s_end:
            # Expand left to include the formula if modest, otherwise start after it
            lo = s_start if (lo - s_start) <= 64 else s_end
        if s_start < hi < s_end:
            # Expand right to include the formula if modest, otherwise stop before it
            hi = s_end if (s_end - hi) <= 64 else s_start

    snippet = text[lo:hi].strip()
    snippet = compact_ocr_latex_in_markdown(snippet)
    snippet = balance_math_delimiters(snippet)
    if max_len is not None and len(snippet) > max_len:
        snippet = truncate_math_safe(snippet, max_len)
    return snippet


def iter_math_segments(text: str) -> Iterator[tuple[bool, str]]:
    """Yield (is_math, segment) without splitting delimiters, including quantities like $5 m$.

    Feedback may contain a unit separated by a space. Keep these spans intact even
    when the looser document-processing currency heuristic would skip them.
    """
    cursor = 0
    for match in _MATH_SPAN_RE.finditer(text):
        if match.start() > cursor:
            yield False, text[cursor:match.start()]
        yield True, match[0]
        cursor = match.end()
    if cursor < len(text):
        yield False, text[cursor:]


def sub_outside_math(
    pattern: str | re.Pattern[str],
    repl: str | Callable[[re.Match[str]], str],
    text: str,
    *,
    flags: int = 0,
) -> str:
    """Run `re.sub` strictly outside `$...$`, `$$...$$`, `\\(...\\)`, and `\\[...\\]` spans."""
    if not text:
        return ""
    spans = _iter_math_spans(text)
    compiled = re.compile(pattern, flags) if isinstance(pattern, str) else pattern
    if not spans:
        return compiled.sub(repl, text)

    parts: list[str] = []
    cursor = 0
    for start, end, _kind in spans:
        if start > cursor:
            parts.append(compiled.sub(repl, text[cursor:start]))
        parts.append(text[start:end])
        cursor = end
    if cursor < len(text):
        parts.append(compiled.sub(repl, text[cursor:]))
    return "".join(parts)


def stitch_formula_continuations(text: str) -> str:
    """Keep leading prose clauses (e.g. `由中心极限定理，知\\n$$...$$`) attached to their formula."""
    if not text or "\n" not in text:
        return text or ""
    return _FORMULA_INTRO_CONTINUATION_RE.sub(r"\1 \2", text)


def has_broken_latex_env_or_braces(text: str) -> bool:
    """Return True if any math span or raw text has unmatched `{}` braces or `\\begin`/`\\end` tags."""
    s = text or ""
    if not s:
        return False
    begins = re.findall(r"\\begin\s*\{\s*([A-Za-z]+\*?)\s*\}", s)
    ends = re.findall(r"\\end\s*\{\s*([A-Za-z]+\*?)\s*\}", s)
    if len(begins) != len(ends) or sorted(begins) != sorted(ends):
        return True
    # Check brace balance inside math spans (ignoring escaped `\{` and `\}`)
    for start, end, _kind in _iter_math_spans(s):
        inner = re.sub(r"\\[{}]", "", s[start:end])
        depth = 0
        for ch in inner:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth < 0:
                    return True
        if depth != 0:
            return True
    # Also reject bare `\begin{...}` sitting completely outside `$` delimiters
    stripped = _MATH_SPAN_RE.sub("", s)
    if re.search(r"\\(?:begin|end)\s*\{|\\left\b|\\right\b", stripped):
        return True
    return False


def split_sentences_math_safe(
    text: str,
    *,
    min_len: int = 1,
    split_pattern: str = r"[\n。！？!?]+",
) -> list[str]:
    """Collapse display math and split sentences strictly outside math spans."""
    if not text:
        return []
    normalized = stitch_formula_continuations(collapse_display_math(text))
    spans = _iter_math_spans(normalized)
    if not spans:
        return [s.strip() for s in re.split(split_pattern, normalized) if len(s.strip()) >= min_len]

    # Mask math spans with collision-free sentinels before splitting
    tokens: list[str] = []
    masked_parts: list[str] = []
    cursor = 0
    for start, end, _kind in spans:
        if start > cursor:
            masked_parts.append(normalized[cursor:start])
        idx = len(tokens)
        tokens.append(normalized[start:end])
        masked_parts.append(f"@@DTMATH{idx}@@")
        cursor = end
    if cursor < len(normalized):
        masked_parts.append(normalized[cursor:])

    masked = "".join(masked_parts)
    sentinel_re = re.compile(r"@@DTMATH(\d+)@@")
    out: list[str] = []
    for piece in re.split(split_pattern, masked):
        restored = sentinel_re.sub(lambda m: tokens[int(m.group(1))], piece).strip()
        if len(restored) >= min_len:
            out.append(restored)
    return out


__all__ = [
    "balance_math_delimiters",
    "collapse_display_math",
    "compact_ocr_latex",
    "compact_ocr_latex_in_markdown",
    "extract_math_safe_window",
    "has_broken_latex_env_or_braces",
    "iter_math_segments",
    "split_sentences_math_safe",
    "stitch_formula_continuations",
    "sub_outside_math",
    "truncate_math_safe",
]
