"""Response fields serialized by the unified books API."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from . import ResponsePayload

DocReadinessState = Literal[
    "full_text_ready",
    "smart_toc_ready",
    "scan_unindexed",
    "indexing",
    "error",
]
TocSource = Literal["pdf_bookmarks", "parse_cache", "vision_smart_toc", "none"]


class SmartTocEntryPayload(ResponsePayload):
    node_id: str
    parent_id: str | None = None
    level: Literal[1, 2, 3]
    title: str
    printed_page: int | None = None
    start_page: int
    end_page: int


class UnifiedBookIngestResponse(ResponsePayload):
    doc_id: str
    sha256: str
    material_id: str
    kb_id: str
    deduplicated: bool
    parse_cache_reused: bool
    parse_cache_engine: Literal["mineru", "docling", "vision_ocr", "rapidocr"] | None = None
    readiness_state: DocReadinessState
    searchable_text_ratio: float
    toc_source: TocSource
    printed_page_offset: int | None = None
    outline_count: int
    outline_preview: list[SmartTocEntryPayload]


class SmartTocExtractRequest(ResponsePayload):
    kb_name: str | None = None
    material_id: str | None = None
    doc_id: str | None = None
    force: bool = False


class SmartTocExtractResponse(ResponsePayload):
    ok: bool
    doc_id: str = ""
    material_id: str | None = None
    kb_id: str | None = None
    readiness_state: DocReadinessState = "scan_unindexed"
    toc_source: TocSource = "none"
    printed_page_offset: int | None = None
    outline_count: int = 0
    outline_preview: list[SmartTocEntryPayload] = Field(default_factory=list)
    vision_required: bool = False
    message: str = ""


__all__ = [
    "DocReadinessState",
    "SmartTocEntryPayload",
    "SmartTocExtractRequest",
    "SmartTocExtractResponse",
    "TocSource",
    "UnifiedBookIngestResponse",
]
