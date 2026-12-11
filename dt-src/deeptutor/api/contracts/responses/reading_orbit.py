"""Pydantic contracts for Orbit reading micro-quizzes and in-place PDF bilingual overlays."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from . import ResponsePayload

OrbitPromptSource = Literal["atlas_bank", "variant_spec", "material_notebook", "on_demand_llm"]
OrbitAction = Literal["answered", "skipped", "revealed"]
OrbitVerdict = Literal["none", "correct", "partial", "misconception", "uncertain"]
OverlayTargetLang = Literal["zh", "en"]
OverlayLayoutSource = Literal["mineru_middle", "pdf_backend_fallback"]
OverlayBlockType = Literal[
    "text",
    "title",
    "list",
    "caption",
    "footnote",
    "interline_equation",
    "image",
    "table",
    "figure",
    "equation",
]
FormulaIntegrity = Literal["exact", "recovered"]


class OrbitPromptPayload(ResponsePayload):
    material_id: str
    locator: int = Field(ge=1)
    has_prompt: bool = False
    needs_model_config: bool = False
    prompt_source: OrbitPromptSource | None = None
    prompt_key: str = ""
    kc_id: str = ""
    kc_name_zh: str = ""
    question: str = ""
    expected_answer: str = ""
    explanation: str = ""
    source_excerpt: str = ""
    accepted_variants: list[str] = Field(default_factory=list)
    sympy_expr: str | None = None
    must_include_any: list[list[str]] = Field(default_factory=list)
    trap_patterns: list[str] = Field(default_factory=list)
    material_kind: Literal["general", "paper"] = "general"
    fsrs_polluted: Literal[False] = False
    mutates_verified_mastered: Literal[False] = False


class OrbitPromptSnapshot(BaseModel):
    prompt_source: OrbitPromptSource = "atlas_bank"
    kc_id: str = ""
    question: str = Field(default="", max_length=2000)
    expected_answer: str = Field(default="", max_length=600)
    explanation: str = Field(default="", max_length=3000)
    source_excerpt: str = Field(default="", max_length=2000)
    accepted_variants: list[str] = Field(default_factory=list)
    sympy_expr: str | None = Field(default=None, max_length=600)
    must_include_any: list[list[str]] = Field(default_factory=list)
    trap_patterns: list[str] = Field(default_factory=list)


class OrbitSubmitRequest(BaseModel):
    prompt_key: str = Field(min_length=1, max_length=200)
    action: OrbitAction
    user_answer: str = Field(default="", max_length=2000)
    opt_in_fsrs: bool = False
    language: str = Field(default="zh", max_length=16)
    prompt_snapshot: OrbitPromptSnapshot | None = None


class OrbitSubmitResponse(ResponsePayload):
    attempt_id: str
    material_id: str
    locator: int = Field(ge=1)
    action: OrbitAction
    verdict: OrbitVerdict = "none"
    tier_hit: str = ""
    feedback_zh: str = ""
    feedback_en: str = ""
    matched_misconception_code: str | None = None
    fsrs_opted_in: bool = False
    staged_card_id: str = ""
    paper_guard_suppressed: bool = False
    paper_guard_reason: str = ""
    fsrs_polluted: Literal[False] = False
    mutates_verified_mastered: Literal[False] = False


class BilingualOverlayRequest(BaseModel):
    target_lang: OverlayTargetLang = "zh"
    force: bool = False
    cache_only: bool = False


class BilingualOverlayBlock(ResponsePayload):
    block_id: str
    block_type: str
    bbox_norm_01: list[float] = Field(min_length=4, max_length=4)
    protected_zone: bool = False
    source_text: str = ""
    translated_text: str = ""
    safe_gap_below_norm: float = Field(default=0.0, ge=0.0, le=1.0)
    font_size_ratio: float = Field(default=1.0, gt=0.0)
    protected_math_count: int = Field(default=0, ge=0)
    formula_integrity: FormulaIntegrity = "exact"


class BilingualOverlayResponse(ResponsePayload):
    material_id: str
    locator: int = Field(ge=1)
    pdf_sha256: str = ""
    target_lang: OverlayTargetLang = "zh"
    layout_source: OverlayLayoutSource = "mineru_middle"
    layout_hash: str = ""
    cached: bool = False
    cache_miss: bool = False
    scan_only: bool = False
    needs_model_config: bool = False
    formula_integrity: FormulaIntegrity = "exact"
    blocks: list[BilingualOverlayBlock] = Field(default_factory=list)


__all__ = [
    "BilingualOverlayBlock",
    "BilingualOverlayRequest",
    "BilingualOverlayResponse",
    "FormulaIntegrity",
    "OrbitAction",
    "OrbitPromptPayload",
    "OrbitPromptSnapshot",
    "OrbitPromptSource",
    "OrbitSubmitRequest",
    "OrbitSubmitResponse",
    "OrbitVerdict",
    "OverlayBlockType",
    "OverlayLayoutSource",
    "OverlayTargetLang",
]
