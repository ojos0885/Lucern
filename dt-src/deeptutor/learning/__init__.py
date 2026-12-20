"""Mastery Path — structured mastery-based learning engine.

Modules:
    models      — Pydantic data models
    storage     — transactional SQLite persistence and legacy JSON migration
    scheduler   — Spaced repetition
    mastery     — Mastery scoring policy (swappable)
    grading     — Deterministic answer grading
    service     — Business logic
    prompts     — LLM prompt templates
"""

from importlib import import_module
from typing import TYPE_CHECKING

# Lazy desktop routers may import this package and its model submodule on
# different threads. Do not wait on a sibling while holding the package's
# import lock. Preserve the public imports for callers and type checkers.
if TYPE_CHECKING:
    from deeptutor.learning.models import (
        DiagnosticResult,
        ErrorRecord,
        ErrorType,
        InteractionStatus,
        KnowledgePoint,
        KnowledgeType,
        LearningEvidence,
        LearningModule,
        LearningProgress,
        LearningStage,
        MasteryEvent,
        MasteryInteraction,
        MasteryPathLease,
        PendingQuestion,
        QuizAttempt,
        ReadingActivityRecord,
        ReadingLearningRecords,
        ReadingProgressRecord,
        RepetitionState,
        RetryAttempt,
        ReviewTask,
    )

__all__ = [
    "DiagnosticResult",
    "ErrorRecord",
    "ErrorType",
    "InteractionStatus",
    "KnowledgePoint",
    "KnowledgeType",
    "LearningEvidence",
    "LearningModule",
    "LearningProgress",
    "LearningStage",
    "MasteryEvent",
    "MasteryInteraction",
    "MasteryPathLease",
    "PendingQuestion",
    "ReadingActivityRecord",
    "ReadingLearningRecords",
    "ReadingProgressRecord",
    "QuizAttempt",
    "RepetitionState",
    "RetryAttempt",
    "ReviewTask",
]


def __getattr__(name: str):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = "models"
    value = getattr(import_module(f"{__name__}.{module}"), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
