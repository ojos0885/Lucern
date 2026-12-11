"""TARN Core — Pedagogy Guardrails, Closed-Loop Micro-Checks, Encoding Ladders & Policy facade."""

from deeptutor.services.cognition import pedagogy_policy, topic_mastery
from deeptutor.services.cognition import pedagogy_policy as interaction_policy
from deeptutor.services.cognition.pedagogy_policy import (
    CognitiveBand,
    CognitiveProfile,
    CognitiveSubBand,
    ContextOverrideSignal,
    ContextTrack,
    InteractionPolicy,
    PaceAction,
    PedagogyPolicyBlock,
    TopicMasteryLevel,
    TopicMasterySignal,
    UiSurfacePreset,
    WorkspaceCognitiveOverride,
    compile_interaction_policy,
    compile_snapshot_base,
    compile_tail_anchor_compact,
    compile_turn_delta,
)
from deeptutor.services.cognition.topic_mastery import estimate_topic_mastery
from deeptutor.services.practice import (
    closed_loop_engine,
    encoding_ladder,
    feedback_engine,
    hints,
    tutor_guard,
)

__all__ = [
    "CognitiveBand",
    "CognitiveProfile",
    "CognitiveSubBand",
    "ContextOverrideSignal",
    "ContextTrack",
    "InteractionPolicy",
    "PaceAction",
    "PedagogyPolicyBlock",
    "TopicMasteryLevel",
    "TopicMasterySignal",
    "UiSurfacePreset",
    "WorkspaceCognitiveOverride",
    "closed_loop_engine",
    "compile_interaction_policy",
    "compile_snapshot_base",
    "compile_tail_anchor_compact",
    "compile_turn_delta",
    "encoding_ladder",
    "estimate_topic_mastery",
    "feedback_engine",
    "hints",
    "interaction_policy",
    "pedagogy_policy",
    "topic_mastery",
    "tutor_guard",
]
