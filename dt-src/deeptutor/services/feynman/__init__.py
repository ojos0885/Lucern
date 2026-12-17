"""100-point Feynman Rubric Verification & FSRS-6 Mastery Promotion service."""

from .rubric_scorer import (
    PROMOTION_SCORE_THRESHOLD,
    RubricScoreOutcome,
    build_feynman_rubric_prompts,
    compute_tier,
    resolve_effective_locale,
    score_feynman_offline,
    score_feynman_with_llm,
    strip_internal_kc_ids,
)
from .schemas import (
    FeynmanAnalogyFeedback,
    FeynmanEntrySource,
    FeynmanPromotionResult,
    FeynmanRubricRequest,
    FeynmanRubricResponse,
    FeynmanTier,
    PromotionTarget,
    ScoringMode,
)
from .service import evaluate_feynman_rubric

__all__ = [
    "PROMOTION_SCORE_THRESHOLD",
    "FeynmanAnalogyFeedback",
    "FeynmanEntrySource",
    "FeynmanPromotionResult",
    "FeynmanRubricRequest",
    "FeynmanRubricResponse",
    "FeynmanTier",
    "PromotionTarget",
    "RubricScoreOutcome",
    "ScoringMode",
    "build_feynman_rubric_prompts",
    "compute_tier",
    "evaluate_feynman_rubric",
    "resolve_effective_locale",
    "score_feynman_offline",
    "score_feynman_with_llm",
    "strip_internal_kc_ids",
]
