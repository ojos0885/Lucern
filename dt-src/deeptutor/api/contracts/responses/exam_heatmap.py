"""Typed Pydantic response contracts for Exam Heatmap & M0 Micro-Patch Pack."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from . import ResponsePayload


class ExamEvidencePdfAnchor(ResponsePayload):
    anchor_version: Literal["1.0"] = "1.0"
    material_id: str
    content_workspace_id: str = "default"
    reading_workspace_id: str | None = None
    page_1based: int = Field(ge=1)
    bbox_norm: list[float] | None = None
    bbox_grid_1000: list[int] | None = None
    bbox_space: Literal["normalised"] = "normalised"
    quote: str = Field(default="", max_length=200)
    source_kind: Literal["exam_evidence"] = "exam_evidence"
    source_ref_id: str
    highlight_tone: Literal["citation"] = "citation"


class ExamPaperSetSummary(ResponsePayload):
    set_id: str
    name: str
    target_scope_kind: Literal["atlas_subject", "custom_path"]
    target_scope_id: str
    kaoyan_track: Literal["M1", "M2", "M3"] | None = None
    member_count: int = 0
    member_material_ids: list[str] = Field(default_factory=list)
    parsed_evidence_count: int = 0
    unmapped_inbox_count: int = 0
    latest_job_id: str | None = None
    created_at: float
    updated_at: float


class ExamPaperSetListResponse(ResponsePayload):
    sets: list[ExamPaperSetSummary] = Field(default_factory=list)


class StartExamSetParseResponse(ResponsePayload):
    job_id: str
    set_id: str
    status: str
    total_pages: int = 0
    processed_pages: int = 0
    ocr_needed_pages: int = 0
    extracted_questions: int = 0
    resumed_from_checkpoint: bool = False


class ConfidenceBreakdown(ResponsePayload):
    high: int = 0
    medium: int = 0
    low: int = 0


class ExamParseJobStatusResponse(ResponsePayload):
    job_id: str
    set_id: str
    status: str
    resource_guard_level: str = "NORMAL"
    total_pages: int = 0
    processed_pages: int = 0
    ocr_needed_pages: int = 0
    extracted_questions: int = 0
    confidence_breakdown: ConfidenceBreakdown = Field(default_factory=ConfidenceBreakdown)
    last_error: str | None = None
    can_resume: bool = False
    started_at: float | None = None
    updated_at: float


class ExamInboxOcrPage(ResponsePayload):
    material_id: str
    filename: str
    page_1based: int
    reason: str


class ExamInboxCandidate(ResponsePayload):
    kc_id: str
    name_zh: str
    score: float


class ExamInboxItem(ResponsePayload):
    evidence_id: str
    source_doc_id: str
    filename: str
    exam_year: int
    question_no: str
    question_type: str
    page_1based: int
    continuation_pages: list[int] = Field(default_factory=list)
    quote_snippet: str = ""
    points: float
    points_source: str
    mapped_kc_id: str | None = None
    mapping_confidence: float
    confidence_tier: Literal["high", "medium", "low"]
    top_candidates: list[ExamInboxCandidate] = Field(default_factory=list)
    pdf_anchor: ExamEvidencePdfAnchor


class ExamSetInboxResponse(ResponsePayload):
    set_id: str
    total_pending: int = 0
    ocr_needed_pages: list[ExamInboxOcrPage] = Field(default_factory=list)
    items: list[ExamInboxItem] = Field(default_factory=list)


class PatchExamEvidenceResponse(ResponsePayload):
    evidence_id: str
    mapped_kc_id: str | None = None
    secondary_kc_ids: list[str] = Field(default_factory=list)
    points: float
    points_source: str
    mapping_confidence: float
    confidence_tier: Literal["high", "medium", "low"]
    mapping_source: str
    verified_by_user: bool = True
    updated_at: float


class OfficialPackMeta(ResponsePayload):
    pack_id: str
    year_window: list[int] = Field(default_factory=list)
    paper_count: int = 5


class UserSetMeta(ResponsePayload):
    set_id: str
    name: str
    inferred_default_points_notice: bool = False
    unmapped_inbox_count: int = 0


class QuadrantSummary(ResponsePayload):
    Q1_goldmine: int = 0
    Q2_guard: int = 0
    Q3_defer: int = 0
    Q4_ballast: int = 0
    weighted_readiness: float = 0.0


class UnitHeatItem(ResponsePayload):
    unit_name_zh: str = ""
    exam_weight: float
    heat_level: int = Field(ge=0, le=4)
    total_score_5yr: float = 0.0
    q1_count: int = 0


class OfficialEvidenceItem(ResponsePayload):
    pack_id: str
    evidence_id: str
    exam_year: int
    question_no: str
    question_type: str
    points: float
    mapping_confidence: float = 1.0


class UserEvidenceItem(ResponsePayload):
    evidence_id: str
    source_doc_id: str
    filename: str
    exam_year: int
    question_no: str
    question_type: str
    page_1based: int
    points: float
    points_source: str
    mapping_confidence: float
    confidence_tier: Literal["high", "medium", "low"]
    verified_by_user: bool = False
    ocr_review_required: bool = False
    pdf_anchor: ExamEvidencePdfAnchor


class KcHeatItem(ResponsePayload):
    kc_id: str
    kc_name: str = ""
    unit_id: str = ""
    exam_weight: float
    heat_level: int = Field(ge=0, le=4)
    honest_mastery: float
    honest_mastery_source_tier: str
    fsrs_retrievability: float
    is_overconfident_cbm: bool = False
    roi: float
    quadrant: Literal["Q1_goldmine", "Q2_guard", "Q3_defer", "Q4_ballast"]
    official_evidence: list[OfficialEvidenceItem] = Field(default_factory=list)
    user_evidence: list[UserEvidenceItem] = Field(default_factory=list)


class ExamHeatmapGuardrails(ResponsePayload):
    paper_count: int = 0
    distinct_years: list[int] = Field(default_factory=list)
    year_count: int = 0
    small_sample_warning: bool = False
    small_sample_message: str = ""
    ocr_review_required: bool = False
    ocr_question_count: int = 0
    ocr_needed_pages: int = 0
    ocr_review_message: str = ""
    study_mode: Literal["standard", "kaoyan_competition"] = "standard"
    preserve_derivations: bool = False
    derivation_guardrail_message: str = ""


class ExamHeatmapOverlayResponse(ResponsePayload):
    scope_kind: Literal["atlas_subject", "custom_path"]
    scope_id: str
    track: Literal["M1", "M2", "M3"]
    mode: Literal["official_only", "user_set_only", "blended"]
    weights: dict[str, float] = Field(default_factory=dict)
    official_pack_meta: OfficialPackMeta | None = None
    user_set_meta: UserSetMeta | None = None
    guardrails: ExamHeatmapGuardrails | None = None
    quadrant_summary: QuadrantSummary
    unit_heat: dict[str, UnitHeatItem] = Field(default_factory=dict)
    kc_heat: dict[str, KcHeatItem] = Field(default_factory=dict)


class M0MicroPatchItem(ResponsePayload):
    m0_pack_id: str
    order: int
    title_zh: str
    est_minutes: int
    anchor_atlas_kc_id: str | None = None
    in_u_calc_external_prereqs: bool = False
    related_atlas_kc_ids: list[str] = Field(default_factory=list)
    consumer_u_calc_kc_ids: list[str] = Field(default_factory=list)
    detour_strategy: str
    formula_sheet_latex: list[str] = Field(default_factory=list)
    pitfall_zh: str
    micro_drill_generator_id: str
    micro_drill_level_no: int


class M0MicroPatchPackResponse(ResponsePayload):
    schema_version: str = "1.0.0"
    subject_id: str
    max_items: int = 6
    total_est_minutes: int = 0
    items: list[M0MicroPatchItem] = Field(default_factory=list)
