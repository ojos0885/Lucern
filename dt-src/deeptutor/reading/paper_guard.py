"""Single-source guard decoupling academic papers from implicit/auto FSRS writes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
