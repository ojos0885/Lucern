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


__all__ = [
    "DocReadinessState",
    "SmartTocEntryPayload",
    "SmartTocExtractRequest",
    "SmartTocExtractResponse",
    "TocSource",
    "UnifiedBookIngestResponse",
]
