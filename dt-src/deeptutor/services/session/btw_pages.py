"""Read a small, attributable set of pages for a reader side question.

FTS supplies candidate numbers only. Resolve access and the current revision
before reading any text, even when the index or a saved locator is stale.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any

from deeptutor.reading.store import (
    _CONTENT_ID_RE,
    _MATERIAL_ID_RE,
    MANIFEST_NAME,
    UNITS_DIR,
    MaterialManifest,
)
from deeptutor.services.hint_context import transcript_excerpt
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.utils.reading_pages import extract_mentioned_pages

logger = logging.getLogger(__name__)
_MAX_PAGES = 4
_MAX_CHARS = 3200
_SOURCE_ONLY = re.compile(
    r"不要猜|只据文献|只看原文|不要推断|\b(?:do not guess|without guessing|no speculation)\b",
    re.I,
)
_MISSING_OBSERVATION = re.compile(
    r"(?:未(?:曾|能)?|没有|未予|并未|不曾)(?:明确)?(?:记录|测量|提供|给出|报告|测得|列出|观察)|"
    r"\b(?:not|never)\s+(?:been\s+)?(?:recorded|measured|observed|provided|reported|listed)\b|"
    r"\bno\s+(?:data|measurement|observation|record)s?\b",
    re.I,
)
_CURRENT_ONLY = re.compile(
    r"(?:本页|当前页|这一?页|这[段句行]|划线处|\b(?:this|current) (?:page|passage|sentence)\b)",
    re.I,
)


@dataclass(frozen=True)
class PageSet:
    text: str
    locator: int | None
    references: tuple[int, ...] = ()
    clarify: bool = False


@dataclass(frozen=True)
class _Source:
    units: Path
    count: int | None
    is_page: bool


def _source(root: Path, mid: str) -> _Source | None:
    from deeptutor.multi_user.learning_access import learning_material_allowed

    if not _MATERIAL_ID_RE.fullmatch(mid) or not learning_material_allowed(mid):
        return None
    content_id = mid
    catalog = root / "_catalog.sqlite3"
    if catalog.is_file():
        with closing(
            connect_sqlite(
                catalog.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=0.5,
            )
        ) as conn:
            row = conn.execute(
                "SELECT content_id FROM reading_materials WHERE material_id = ?",
                (mid,),
            ).fetchone()
            if row and row[0]:
                content_id = str(row[0]).strip().lower()
    if not _CONTENT_ID_RE.fullmatch(content_id) and not (
        content_id.startswith(("bili_", "lec_")) and _MATERIAL_ID_RE.fullmatch(content_id)
    ):
        return None
    folder = root / content_id
    if not folder.is_dir() or not folder.resolve().is_relative_to(root.resolve()):
        return None
    manifest_path = folder / MANIFEST_NAME
    unit_root = folder
    count = None
    pages = True
    if manifest_path.is_file():
        manifest = MaterialManifest.from_dict(json.loads(manifest_path.read_text(encoding="utf-8")))
        count, pages = manifest.unit_count or None, manifest.unit == "page"
        if manifest.text_revision:
            if manifest.text_revision != manifest.revision or not re.fullmatch(
                r"[0-9a-f]{32}", manifest.page_repair_id
            ):
                return None
            unit_root = (
                folder
                / ".page-revisions"
                / f"{manifest.text_revision:06d}-{manifest.page_repair_id}"
            )
    units = unit_root / UNITS_DIR
    if not units.is_dir() or not units.resolve().is_relative_to(folder.resolve()):
        return None
    return _Source(units, count, pages)


def _indexed(root: Path, mid: str, question: str) -> list[int]:
    if not any((root / f).is_file() for f in ("doc_fts.sqlite3", "reading_fts.sqlite3")):
        return []
    try:
        from deeptutor.services.rag.doc_fts import DocumentFtsIndex

        index = DocumentFtsIndex(root / "doc_fts.sqlite3", read_only=True)
        hits = index.search_units_fts(query=question, allowed_material_ids={mid}, limit=12)
        return [int(h["locator"]) for h in hits if h.get("material_id") == mid and h.get("locator")]
    except (ImportError, OSError, sqlite3.Error, ValueError, TypeError):
        logger.debug("Page search unavailable, using bounded local excerpts", exc_info=True)
        return []


def _terms(text: str) -> set[str]:
    """Bilingual tie-break for short handouts and freshly ingested pages."""
    tokens = set(re.findall(r"[a-z0-9]{2,}", text.casefold()))
    for run in re.findall(r"[\u3400-\u9fff]{2,}", text):
        tokens.update(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def source_only_lookup(question: str) -> bool:
    return bool(_SOURCE_ONLY.search(question))


def _matching_gap(text: str, terms: set[str]) -> bool:
    # A limitation on a different subject, even on the same page, is not evidence.
    return any(
        _MISSING_OBSERVATION.search(sentence) and bool(_terms(sentence) & terms)
        for sentence in re.split(r"[。！？!?\n]|[.](?=\s|$)", text)
    )


def _read(source: _Source, page: int) -> str:
    file = source.units / f"{page:04d}.txt"
    if not file.is_file() or not file.resolve().is_relative_to(source.units.resolve()):
        return ""
    with file.open("r", encoding="utf-8", errors="replace") as fp:
        return fp.read(8192).strip()


def read_pages(
    root: Path,
    material_id: str | None,
    current: int | None,
    question: str,
    scope: dict[str, Any] | None = None,
    *,
    anchored: bool = False,
) -> PageSet:
    """Explicit locators win inside the chosen scope. Never silently widen a section."""
    mid = str(material_id or "").strip().lower()
    kind = (scope or {}).get("scope")
    requested = extract_mentioned_pages(question, max_unit_count=99999, limit=_MAX_PAGES)
    first = requested[0] if requested else current
    empty = PageSet("", first)
    if kind not in (None, "book", "section"):
        return PageSet("", None, clarify=True)
    lo, hi = 1, 99999
    if kind == "section":
        lo, hi = scope.get("page_from"), scope.get("page_to")
        if type(lo) is not int or type(hi) is not int or not 1 <= lo <= hi <= 99999:
            return PageSet("", None, clarify=True)
        if any(not lo <= p <= hi for p in requested):
            return PageSet("", None, clarify=True)
        if current and not lo <= current <= hi:
            return PageSet("", None, clarify=True)
    if not mid:
        return empty
    try:
        source = _source(root, mid)
        if not source:
            return empty
        if source.count is not None:
            hi = min(hi, source.count)
        if kind == "section" and (not source.is_page or lo > hi):
            return PageSet("", None, clarify=True)
        if requested:
            candidates = [i for i in requested if lo <= i <= hi]
        elif not kind or not source.is_page or anchored or _CURRENT_ONLY.search(question):
            candidates = [current] if current and lo <= current <= hi else []
        else:
            # Do not walk the directory of a long book on every turn. FTS
            # supplies distant candidates. A short handout needs no index.
            numbers = list(range(lo, hi + 1)) if hi - lo < 12 else _indexed(root, mid, question)
            # A follow-up like "these two observations" carries no names.
            # Re-read cited locations from THIS material, never answer text.
            # Explicit pages, selections and current-page questions took the
            # narrower branches above. A section can never inherit book scope.
            previous = (scope or {}).get("recent_pages") if kind == "book" else None
            recent = [p for p in (previous or [])[:_MAX_PAGES] if type(p) is int and lo <= p <= hi]
            numbers.extend(recent)
            if current and lo <= current <= hi:
                numbers.append(current)
            snippets = {i: _read(source, i) for i in dict.fromkeys(numbers) if lo <= i <= hi}
            terms = _terms(question)
            weights = {i: len(_terms(s) & terms) for i, s in snippets.items() if s}
            # For source-only lookups, keep explicit data gaps ahead of equally
            # relevant passing mentions. Never override a stronger match or the open page.
            lookup = source_only_lookup(question)
            topic = terms - {"the", "is", "of", "in", "at", "on", "to", "was", "no", "not", "do"}
            candidates = sorted(
                (i for i in weights if weights[i] > 0),
                key=lambda i: (
                    -weights[i],
                    i != current,
                    lookup and not _matching_gap(snippets[i], topic),
                    i,
                ),
            )
            if recent:
                # Reserve a slot for the best new match, within the existing
                # four-page / 3200-character cap.
                candidates = list(dict.fromkeys([*candidates[:1], *recent, *candidates[1:]]))
            if not candidates and current:
                candidates = [current] if lo <= current <= hi else []
            return _combine(candidates, snippets, empty)
        snippets = {i: _read(source, i) for i in candidates}
        return _combine(candidates, snippets, empty)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, RuntimeError):
        logger.debug("Read-only page lookup failed", exc_info=True)
        return empty


def _combine(candidates: list[int], texts: dict[int, str], empty: PageSet) -> PageSet:
    pages = tuple(p for p in candidates if texts.get(p))[:_MAX_PAGES]
    if not pages:
        return empty
    budget = min(1500, _MAX_CHARS // len(pages))
    # The first label comes from the shared side-question prompt renderer.
    chunks = [
        (f"\n\n[p.{p}]\n" if idx else "") + transcript_excerpt(texts[p], budget)
        for idx, p in enumerate(pages)
    ]
    return PageSet("".join(chunks), pages[0], pages)
