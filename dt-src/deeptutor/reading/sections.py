"""Which section a page sits in, read from the document's own running header.

A PDF may ship without usable bookmarks — the MIT Strang calculus book does: its
outline carries two cover entries, so the reading workspace cannot name the
section a learner is inside and 「仅本节」 has no honest page span. Inventing a
span around the page would be silent widening, which is exactly what the
retrieval scope exists to prevent.

The book itself answers the question. Its pages alternate two running headers:
the section title on one side of the spread and the chapter title on the other,
each with the printed page number::

    22 | 0.2 The Changing Slope of y D x2 and y D xn            9
    23 | 10                     0  Highlights of Calculus
    24 | 0.2 The Changing Slope of y D x2 and y D xn           11
    ...
    28 | 0.3 The Exponential y D ex                            15

So a span runs from the nearest page that *declares* this section to the page
before the next page that declares a different one. Chapter-only pages inside
that run belong to it; a page that declares a different section is the boundary.

Every answer is bounded by ``MAX_SPAN_PAGES`` so a section whose next heading
never arrives (or a document with a single header style) cannot turn into half
the book. When the document says nothing we return None and the caller keeps its
own narrower fallback: a narrower span answers fewer pages, a guessed wider one
answers pages the learner never chose.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

MAX_SPAN_PAGES = 24
"""Upper bound on a derived span; the workspace uses the same limit."""

_HEADER_LINES = 4
"""How many leading and trailing lines to inspect for a running header."""

_TRAILING_PAGE = re.compile(r"\s+\d{1,4}\s*$")
_LEADING_PAGE = re.compile(r"^\d{1,4}\s+")
_SECTION = re.compile(r"^(\d{1,3}(?:\.\d{1,3})+)\s+(\S.{2,90})$")
_CHAPTER = re.compile(r"^(\d{1,3})\s+(\S.{2,90})$")
_WORDY = re.compile(r"[A-Za-z]{2,}")


class SectionSpanError(RuntimeError):
    """The document could not be read well enough to answer."""


def _strip_page_numbers(line: str) -> str:
    """Drop the printed page number that flanks a running header."""
    cleaned = _TRAILING_PAGE.sub("", line).strip()
    # A leading run of digits is the page number only when a label follows it;
    # "3.1 Linear Approximation" has a dot and must survive untouched.
    leading = _LEADING_PAGE.match(cleaned)
    if leading:
        rest = cleaned[leading.end():].strip()
        if rest and (rest[0].isdigit() or rest[:1].isupper()):
            cleaned = rest
    return cleaned


def _plausible_title(title: str) -> bool:
    if not _WORDY.search(title):
        return False
    if title.count("(") != title.count(")"):
        return False
    return len(title.split()) <= 14


def _header_key(text: str) -> tuple[str | None, str | None]:
    """``(chapter, section)`` from the page's running header, either may be None."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return (None, None)
    window = lines[:_HEADER_LINES] + lines[-_HEADER_LINES:]
    chapter: str | None = None
    for raw in window:
        line = _strip_page_numbers(raw)
        section = _SECTION.match(line)
        if section and _plausible_title(section.group(2)):
            number = section.group(1)
            return (number.split(".")[0], number)
        bare = _CHAPTER.match(line)
        if bare and chapter is None and _plausible_title(bare.group(2)):
            chapter = bare.group(1)
    return (chapter, None)


def _section_pages(pdf: Any, total: int, start: int, end: int) -> dict[int, tuple[str | None, str | None]]:
    """Header keys for ``start..end`` (1-based, inclusive), bounded to the book."""
    keys: dict[int, tuple[str | None, str | None]] = {}
    first = max(1, start)
    last = min(total, end)
    for page in range(first, last + 1):
        keys[page] = _header_key(pdf[page - 1].extract_text(sort=True))
    return keys


def derive_section_span(
    path: Path | None,
    locator: int,
    *,
    max_span: int = MAX_SPAN_PAGES,
) -> dict[str, Any] | None:
    """Cached entry point; see :func:`_derive` for the rules."""
    if path is None:
        return None
    candidate = Path(path)
    try:
        stat = candidate.stat()
    except OSError:
        return None
    return dict(_derive_cached(str(candidate), stat.st_mtime_ns, int(locator), int(max_span)) or {}) or None


@lru_cache(maxsize=512)
def _derive_cached(path_str: str, _mtime: int, locator: int, max_span: int) -> tuple[tuple[str, Any], ...] | None:
    """Cache by path+mtime so a page turn does not re-parse the same window."""
    span = _derive(Path(path_str), locator, max_span=max_span)
    return tuple(sorted(span.items())) if span else None


def _derive(
    path: Path | None,
    locator: int,
    *,
    max_span: int = MAX_SPAN_PAGES,
) -> dict[str, Any] | None:
    """Return ``{"start", "end", "label", "method"}`` for the page, or None.

    None means "the document did not say", never "the section is one page":
    callers keep their own narrower fallback in that case.
    """
    if path is None or not Path(path).is_file():
        return None
    from deeptutor.services.pdf_backend import open_pdf

    try:
        with open_pdf(path) as pdf:
            total = pdf.page_count
            if total <= 0 or locator < 1 or locator > total:
                return None
            # Look one page further than the allowed span: the boundary page is
            # what proves where the section ends.
            window_start = locator - max_span
            window_end = locator + max_span
            keys = _section_pages(pdf, total, window_start, window_end)

            def explicit_section(page: int) -> str | None:
                key = keys.get(page)
                return key[1] if key else None

            def chapter_of(page: int) -> str | None:
                key = keys.get(page)
                return key[0] if key else None

            # Name the section from the page itself, or from the nearest page at
            # or before it that declares one (spreads alternate the headers).
            anchor: str | None = None
            for page in range(locator, max(1, window_start) - 1, -1):
                anchor = explicit_section(page)
                if anchor:
                    break
            if anchor is None:
                return None
            anchor_chapter = anchor.split(".")[0]

            start = locator
            for page in range(locator, max(1, window_start) - 1, -1):
                section = explicit_section(page)
                if section == anchor:
                    start = page
                    continue
                if section is not None:
                    break
                chapter = chapter_of(page)
                if chapter is not None and chapter != anchor_chapter:
                    break
            end = locator
            for page in range(locator + 1, min(total, window_end) + 1):
                section = explicit_section(page)
                if section is not None and section != anchor:
                    break
                chapter = chapter_of(page)
                if chapter is not None and chapter != anchor_chapter:
                    break
                end = page
            if end < start:
                start, end = locator, locator
            if end - start + 1 > max_span:
                return None
            # A real section repeats its header across the spread; a single
            # sighting is usually a contents page or a cross-reference in the
            # running text, and building a span from it would answer pages the
            # learner never chose.
            explicit = sum(1 for page in range(start, end + 1) if explicit_section(page) == anchor)
            if explicit < 2:
                return None
            label = next(
                (
                    _header_key(pdf[page - 1].extract_text(sort=True))[1]
                    for page in (start, locator, end)
                ),
                None,
            )
            return {
                "start": start,
                "end": end,
                "label": anchor,
                "section": anchor,
                "chapter": anchor_chapter,
                "sample": label,
                "method": "running_header",
            }
    except Exception as exc:  # pragma: no cover - corrupt or encrypted files
        raise SectionSpanError(str(exc)) from exc
