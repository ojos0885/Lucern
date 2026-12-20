"""Single-source guard decoupling academic papers from implicit/auto FSRS writes."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

# Require publication metadata *and* an abstract on page one. A bare
# arXiv citation/DOI in course notes is not a reason to disable practice.
_ABSTRACT_HEADER = re.compile(
    r"(?im)^[ \t]*(?:abstract\b|摘[ \t]*要)(?:[ \t]*[:：.−–—-]|[ \t]*$|[ \t]+)"
)
_ARXIV_STAMP = re.compile(
    r"(?im)^[ \t]*arxiv\s*:\s*(\d{2}(?:0[1-9]|1[0-2])\.\d{4,5})(?:v[1-9]\d*)?(?=\s|$)"
)
_DOI_STAMP = re.compile(r"(?im)^[ \t]*doi\s*[:：]\s*(10\.\d{4,9}/[-._;()/a-z0-9]{2,150})(?=\s|$)")
_REFERENCES_HEADER = re.compile(
    r"(?im)^[ \t]*(?:references|bibliography|参考文献)[ \t]*[:：]?[ \t]*$"
)


def paper_front_matter(first_page: str) -> dict[str, str]:
    """Read strong identifiers from local text without contacting the publisher."""
    text = first_page[:12000].replace("\r\n", "\n").replace("\r", "\n")
    text = _REFERENCES_HEADER.split(text, maxsplit=1)[0]
    abstract = _ABSTRACT_HEADER.search(text)
    if not abstract or abstract.start() > 5000:
        return {}
    ids = set(_ARXIV_STAMP.findall(text))
    if len(ids) == 1:
        return {"arxiv_id": ids.pop()}
    # Journal DOI lines are usually in the front matter above the abstract.
    dois = set(_DOI_STAMP.findall(text[: abstract.start()]))
    if not ids and len(dois) == 1:
        return {"doi": dois.pop().rstrip(".")}
    return {}


_PAPER_KIND_ALIASES = frozenset(
    {
        "paper",
        "research_paper",
        "research-paper",
        "research paper",
        "arxiv",
        "journal_article",
        "journal-article",
        "journal article",
        "preprint",
    }
)


def _normalize_material_kind(raw: str | None) -> str | None:
    cleaned = str(raw or "").strip().lower()
    if not cleaned:
        return None
    if cleaned in _PAPER_KIND_ALIASES:
        return "paper"
    if cleaned == "general":
        return "general"
    return None


@dataclass(frozen=True, slots=True)
class PaperFsrsGuardDecision:
    allowed: bool
    material_id: str
    material_kind: str
    suppressed_reason: str = ""

    def __bool__(self) -> bool:
        return self.allowed


def resolve_material_kind(
    material_id: str = "",
    *,
    reading_store: Any | None = None,
    material_kind: str | None = None,
) -> str:
    """Resolve whether `material_id` is `'paper'` or `'general'` without eager store imports."""
    explicit = _normalize_material_kind(material_kind)
    if explicit is not None:
        return explicit

    mat_id = str(material_id or "").strip()
    if not mat_id:
        return "general"

    try:
        store = reading_store
        if store is None:
            from .store import ReadingStore

            store = ReadingStore()
        if hasattr(store, "exists") and store.exists(mat_id):
            manifest = store.manifest(mat_id)
            kind = _normalize_material_kind(getattr(manifest, "material_kind", ""))
            if kind is not None:
                return kind
    except Exception:  # noqa: BLE001
        pass

    return "general"


def enforce_paper_fsrs_guard(
    material_id: str = "",
    *,
    material_kind: str | None = None,
    explicit_opt_in: bool = False,
    reading_store: Any | None = None,
    source: str = "",
) -> PaperFsrsGuardDecision:
    """Suppress implicit/auto FSRS writes for `material_kind == 'paper'` unless `explicit_opt_in=True`."""
    mat_id = str(material_id or "").strip()
    kind = resolve_material_kind(
        mat_id,
        reading_store=reading_store,
        material_kind=material_kind,
    )
    if kind == "paper" and not explicit_opt_in:
        reason = f"paper_track_fsrs_suppressed:{source}" if source else "paper_track_fsrs_suppressed"
        return PaperFsrsGuardDecision(
            allowed=False,
            material_id=mat_id,
            material_kind="paper",
            suppressed_reason=reason,
        )
    return PaperFsrsGuardDecision(
        allowed=True,
        material_id=mat_id,
        material_kind=kind,
        suppressed_reason="",
    )
