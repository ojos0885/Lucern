"""Pydantic schemas for 100-point Feynman Rubric Verification & FSRS-6 Promotion."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ScoringMode = Literal["llm_rubric", "offline_heuristic"]
FeynmanTier = Literal["retry", "patch", "promoted"]
FeynmanEntrySource = Literal[
    "mastery_kc",
    "drill_tree",
    "reading_checkpoint",
    "mistake_review",
    "feynman_defuse",
    "manual",
]
PromotionTarget = Literal["mastery_path", "practice_entry", "cognitive_kc", "none"]


class FeynmanRubricRequest(BaseModel):
    """Input payload for evaluating a learner's Feynman teach-back explanation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    concept_title: str = Field(..., min_length=1, max_length=300)
    explanation: str = Field(..., min_length=1, max_length=8000)
    concept_summary: str = Field(default="", max_length=3000)
    key_points: list[str] = Field(default_factory=list, max_length=12)
    source_context: str = Field(default="", max_length=2000)
    previous_explanation: str = Field(default="", max_length=8000)
    previous_missing_points: list[str] = Field(default_factory=list, max_length=12)
    attempt_number: int = Field(default=1, ge=1, le=20)
    familiar_domain: str = Field(default="", max_length=160)
    locale: Literal["zh", "en", "auto"] = "auto"
    entry_source: FeynmanEntrySource = "manual"
    path_id: str | None = Field(default=None, max_length=200)
    kc_id: str | None = Field(default=None, max_length=200)
    entry_id: int | None = Field(default=None, ge=1)
    material_id: str | None = Field(default=None, max_length=200)
    workspace_id: str | None = Field(default=None, max_length=120)
    session_id: str | None = Field(default=None, max_length=120)


class FeynmanAnalogyFeedback(BaseModel):
    """Evaluation of any learner-supplied analogy plus anti-distortion caution."""

    model_config = ConfigDict(extra="forbid")

    detected: bool = False
    domain_label: str = Field(default="", max_length=120)
    is_valid: bool = False
    summary: str = Field(default="", max_length=500)
    distortion_warning: str = Field(default="", max_length=400)


class FeynmanPromotionResult(BaseModel):
    """Strict FSRS-6 mastery promotion audit record."""

    model_config = ConfigDict(extra="forbid")

    promoted: bool = False
    eligible: bool = False
    target: PromotionTarget = "none"
    scheduler_engine: str = ""
    reason: str = ""
    next_due_at: float | None = None
    stability_days: float | None = None
    mastery_level: float | None = None


class FeynmanRubricResponse(BaseModel):
    """Structured 100-point Feynman rubric verdict returned by `/api/feynman/evaluate`."""

    model_config = ConfigDict(extra="forbid")

    score: int = Field(..., ge=0, le=100)
    tier: FeynmanTier
    covered_points: list[str] = Field(default_factory=list)
    missing_or_wrong_points: list[str] = Field(default_factory=list)
    analogy_feedback: FeynmanAnalogyFeedback = Field(default_factory=FeynmanAnalogyFeedback)
    followup_prompt: str = Field(default="", max_length=600)
    scoring_mode: ScoringMode
    promoted: bool = False
    promotion: FeynmanPromotionResult = Field(default_factory=FeynmanPromotionResult)
    locale: Literal["zh", "en"] = "zh"
    attempt_number: int = Field(default=1, ge=1, le=20)
    latency_ms: float = Field(default=0.0, ge=0.0)
    degraded_reason: str = Field(default="", max_length=120)


__all__ = [
    "FeynmanAnalogyFeedback",
    "FeynmanEntrySource",
    "FeynmanPromotionResult",
    "FeynmanRubricRequest",
    "FeynmanRubricResponse",
    "FeynmanTier",
    "PromotionTarget",
    "ScoringMode",
]
