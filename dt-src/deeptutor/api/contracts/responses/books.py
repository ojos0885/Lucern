"""Response fields serialized by the unified books API."""

from __future__ import annotations

from deeptutor.core.book_contracts import (
    DocReadinessState,
    SmartTocEntryPayload,
    SmartTocExtractResponse,
    TocSource,
    UnifiedBookIngestResponse,
)

from . import ResponsePayload


class SmartTocExtractRequest(ResponsePayload):
    kb_name: str | None = None
    material_id: str | None = None
    doc_id: str | None = None
    force: bool = False
    reextract_toc: bool = False
    refresh_text_toc: bool = False
    body_page_one_physical_page: int | None = None
    manual_printed_page_offset: int | None = None


__all__ = [
    "DocReadinessState",
    "SmartTocEntryPayload",
    "SmartTocExtractRequest",
    "SmartTocExtractResponse",
    "TocSource",
    "UnifiedBookIngestResponse",
]
