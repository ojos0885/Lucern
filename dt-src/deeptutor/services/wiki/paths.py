"""Closed-schema Wiki page_key validation and path-traversal defense."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Literal

from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

INTL_COURSE_IDS: tuple[str, ...] = (
    "intl_ap_calc_bc",
    "intl_ap_phys_c",
    "intl_mit_linalg",
    "intl_mit_prob",
)
ALLOWED_SUBJECT_IDS: frozenset[str] = frozenset(STEM_SUBJECT_IDS) | frozenset(INTL_COURSE_IDS)

WikiPageKind = Literal[
    "index",
    "log",
    "errors_index",
    "subject_kc",
    "book_root",
    "book_section",
]

_KC_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,127}$")
_BOOK_DIR_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}_([0-9a-f]{8})$")
_SECTION_PART_RE = re.compile(r"^(\d{3})_(p\d{3}-\d{3}|[a-z0-9][a-z0-9_-]{0,79})$")
_UNSAFE_SLUG_RE = re.compile(r"[^a-z0-9_-]+")


class WikiPathError(ValueError):
    """Raised when a wiki page_key violates the closed schema or escapes wiki_root."""


@dataclass(frozen=True, slots=True)
class ParsedPageKey:
    page_key: str
    page_kind: WikiPageKind
    rel_path: str
    subject_id: str = ""
    atlas_kc_id: str = ""
    book_dir: str = ""
    material_id_8: str = ""
    section_key: str = ""


def _slugify(raw: str, *, fallback: str, max_len: int = 48) -> str:
    ascii_ish = _UNSAFE_SLUG_RE.sub("-", str(raw or "").strip().lower()).strip("-_")
    if ascii_ish:
        return ascii_ish[:max_len].strip("-_") or fallback
    digest = hashlib.sha256(str(raw or fallback).encode("utf-8")).hexdigest()[:8]
    return f"{fallback}-{digest}"


def book_folder_slug(title: str, material_id: str) -> str:
    """Build deterministic ``{book_slug}_{mid8}`` directory name for a reading material."""
    raw_mid = str(material_id or "").strip() or "book"
    mid8 = hashlib.sha256(raw_mid.encode("utf-8")).hexdigest()[:8]
    slug = _slugify(title, fallback="book", max_len=48)
    return f"{slug}_{mid8}"


def section_slug(
    title: str,
    order: int,
    *,
    page_range: tuple[int, int] | None = None,
) -> str:
    """Build deterministic ``{sec_order:03d}_{sec_slug}`` or chunked ``{sec_order:03d}_p{s:03d}-{e:03d}``."""
    ord_clamped = max(1, min(999, int(order)))
    if page_range is not None:
        p_start = max(1, min(9999, int(page_range[0])))
        p_end = max(p_start, min(9999, int(page_range[1])))
        return f"{ord_clamped:03d}_p{p_start:03d}-{p_end:03d}"
    slug = _slugify(title, fallback=f"sec-{ord_clamped:03d}", max_len=48)
    return f"{ord_clamped:03d}_{slug}"


def validate_page_key(page_key: str) -> ParsedPageKey:
    """Validate *page_key* against the closed Wiki schema and return ``ParsedPageKey``."""
    if not isinstance(page_key, str) or not page_key:
        raise WikiPathError("page_key must be a non-empty string")
    if (
        "\x00" in page_key
        or "\\" in page_key
        or page_key.startswith("/")
        or page_key.endswith("/")
        or page_key != page_key.strip()
        or "//" in page_key
    ):
        raise WikiPathError(f"Invalid page_key syntax: {page_key!r}")

    parts = page_key.split("/")
    if any(part in {"", ".", ".."} or ".." in part for part in parts):
        raise WikiPathError(f"Path traversal not allowed in page_key: {page_key!r}")

    if page_key == "index":
        return ParsedPageKey(page_key="index", page_kind="index", rel_path="index.md")
    if page_key == "log":
        return ParsedPageKey(page_key="log", page_kind="log", rel_path="log.md")
    if page_key == "errors/index":
        return ParsedPageKey(
            page_key="errors/index",
            page_kind="errors_index",
            rel_path="errors/index.md",
        )

    if len(parts) == 3 and parts[0] == "subjects":
        sid, kc_id = parts[1], parts[2]
        if sid not in ALLOWED_SUBJECT_IDS:
            raise WikiPathError(f"Subject ID {sid!r} is not in the closed STEM/Intl allowlist")
        if (
            not _KC_ID_RE.fullmatch(kc_id)
            or kc_id.endswith(".")
            or kc_id.endswith(".md")
        ):
            raise WikiPathError(f"Invalid atlas_kc_id in page_key: {kc_id!r}")
        return ParsedPageKey(
            page_key=page_key,
            page_kind="subject_kc",
            rel_path=f"subjects/{sid}/{kc_id}.md",
            subject_id=sid,
            atlas_kc_id=kc_id,
        )

    if len(parts) == 3 and parts[0] == "books":
        book_dir, leaf = parts[1], parts[2]
        m_book = _BOOK_DIR_RE.fullmatch(book_dir)
        if not m_book:
            raise WikiPathError(f"Invalid book directory key: {book_dir!r}")
        mid8 = m_book.group(1)
        if leaf == "_book":
            return ParsedPageKey(
                page_key=page_key,
                page_kind="book_root",
                rel_path=f"books/{book_dir}/_book.md",
                book_dir=book_dir,
                material_id_8=mid8,
                section_key="_book",
            )
        if leaf.endswith(".md") or not _SECTION_PART_RE.fullmatch(leaf):
            raise WikiPathError(f"Invalid book section key: {leaf!r}")
        return ParsedPageKey(
            page_key=page_key,
            page_kind="book_section",
            rel_path=f"books/{book_dir}/{leaf}.md",
            book_dir=book_dir,
            material_id_8=mid8,
            section_key=leaf,
        )

    raise WikiPathError(f"page_key {page_key!r} is outside the closed Wiki schema")


def resolve_wiki_file(wiki_root: Path, page_key: str) -> Path:
    """Resolve *page_key* to a concrete Markdown file under *wiki_root*, rejecting symlinks/escapes."""
    parsed = validate_page_key(page_key)
    root = Path(wiki_root).resolve()
    candidate = root / parsed.rel_path

    # Walk ancestor segments inside wiki_root to block symlinks even if target doesn't exist yet.
    cur = root
    for seg in Path(parsed.rel_path).parts:
        cur = cur / seg
        if cur.is_symlink():
            raise WikiPathError(f"Symlink component forbidden in wiki path: {cur}")

    resolved = candidate.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise WikiPathError(f"Resolved wiki path escapes root: {resolved}")
    return resolved


__all__ = [
    "ALLOWED_SUBJECT_IDS",
    "INTL_COURSE_IDS",
    "ParsedPageKey",
    "WikiPageKind",
    "WikiPathError",
    "book_folder_slug",
    "resolve_wiki_file",
    "section_slug",
    "validate_page_key",
]
