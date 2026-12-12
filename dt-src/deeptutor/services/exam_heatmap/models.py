"""Domain models, constants, and anchor helpers for Exam Heatmap."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Literal

ExamSourceMode = Literal["official_only", "user_set_only", "blended"]
ExamTrack = Literal["M1", "M2", "M3"]
ConfidenceTier = Literal["high", "medium", "low"]
QuadrantId = Literal["Q1_goldmine", "Q2_guard", "Q3_defer", "Q4_ballast"]
QuestionType = Literal["choice", "fill", "essay", "proof", "outline_item", "unknown"]
PointsSource = Literal["explicit", "section_header", "inferred_default", "user_verified"]
MappingSource = Literal["deterministic_bm25", "llm_top8_disambig", "user_verified"]

W_HIGH: float = 0.50
DEFAULT_ALPHA_OFFICIAL: float = 0.65
DEFAULT_ALPHA_USER: float = 0.35

INFERRED_DEFAULT_POINTS: dict[str, float] = {
    "choice": 5.0,
    "fill": 5.0,
    "essay": 10.0,
    "proof": 10.0,
    "outline_item": 1.0,
    "unknown": 5.0,
}


def confidence_tier_from_score(score: float) -> ConfidenceTier:
    if score >= 0.80:
        return "high"
    if score >= 0.55:
        return "medium"
    return "low"


def heat_level_from_weight(exam_weight: float) -> int:
    w = max(0.0, min(1.0, float(exam_weight)))
    if w <= 0.0:
        return 0
    if w < 0.25:
        return 1
    if w < 0.50:
        return 2
    if w < 0.75:
        return 3
    return 4


def normalize_bbox_01(bbox: list[float] | tuple[float, ...] | None) -> list[float] | None:
    if not isinstance(bbox, (tuple, list)) or len(bbox) != 4:
        return None
    try:
        coords = [float(v) for v in bbox]
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in coords):
            return None
        x0, y0, x1, y1 = coords
    except (TypeError, ValueError):
        return None
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if round(x0 * 1000) >= round(x1 * 1000) or round(y0 * 1000) >= round(y1 * 1000):
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def bbox_01_to_grid_1000(bbox_norm: list[float] | None) -> list[int] | None:
    if not bbox_norm or len(bbox_norm) != 4:
        return None
    return [max(0, min(1000, round(float(v) * 1000.0))) for v in bbox_norm]


def build_exam_evidence_pdf_anchor(
    *,
    evidence_id: str,
    material_id: str,
    page_1based: int,
    bbox_norm: list[float] | tuple[float, ...] | None,
    quote: str,
    content_workspace_id: str = "default",
    reading_workspace_id: str | None = None,
) -> dict[str, Any]:
    norm = normalize_bbox_01(bbox_norm)
    grid = bbox_01_to_grid_1000(norm)
    ws_id = str(content_workspace_id or "").strip() or "default"
    clean_quote = " ".join(str(quote or "").split())[:200]
    return {
        "anchor_version": "1.0",
        "material_id": str(material_id),
        "content_workspace_id": ws_id,
        "reading_workspace_id": reading_workspace_id,
        "page_1based": max(0, int(page_1based or 0)),
        "bbox_norm": norm,
        "bbox_grid_1000": grid,
        "bbox_space": "normalised",
        "quote": clean_quote,
        "source_kind": "exam_evidence",
        "source_ref_id": str(evidence_id),
        "highlight_tone": "citation",
    }


@dataclass(slots=True)
class OpenQuestionBuffer:
    """Cross-page question state machine."""

    question_no: str
    question_type: QuestionType
    start_page: int
    bbox_norm: list[float] | None
    points: float
    points_source: PointsSource
    continuation_pages: list[int] = field(default_factory=list)
    text_parts: list[str] = field(default_factory=list)

    def append_text(self, page_1based: int, text: str) -> None:
        cleaned = str(text or "").strip()
        if cleaned:
            self.text_parts.append(cleaned)
        if page_1based > self.start_page and page_1based not in self.continuation_pages:
            self.continuation_pages.append(page_1based)

    def to_dict(self) -> dict[str, Any]:
        return {
            "question_no": self.question_no,
            "question_type": self.question_type,
            "start_page": self.start_page,
            "bbox_norm": self.bbox_norm,
            "points": self.points,
            "points_source": self.points_source,
            "continuation_pages": list(self.continuation_pages),
            "text_parts": list(self.text_parts),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> OpenQuestionBuffer:
        return cls(
            question_no=str(raw["question_no"]),
            question_type=raw.get("question_type", "unknown"),
            start_page=int(raw["start_page"]),
            bbox_norm=normalize_bbox_01(raw.get("bbox_norm")),
            points=float(raw["points"]),
            points_source=raw.get("points_source", "inferred_default"),
            continuation_pages=[int(p) for p in (raw.get("continuation_pages") or [])],
            text_parts=[str(t) for t in (raw.get("text_parts") or [])],
        )


@dataclass(frozen=True, slots=True)
class SegmentedQuestion:
    question_no: str
    question_type: QuestionType
    page_1based: int
    continuation_pages: list[int]
    bbox_norm: list[float] | None
    text: str
    quote_snippet: str
    points: float
    points_source: PointsSource


@dataclass(frozen=True, slots=True)
class PageSegmentOutcome:
    page_1based: int
    page_status: Literal["done", "needs_ocr", "skipped_empty", "failed"]
    ocr_reason: str | None = None
    reused_ocr_cache: bool = False
