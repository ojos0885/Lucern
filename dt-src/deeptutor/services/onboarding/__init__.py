"""Zero-threshold 4-lane beginner & working-exam-prep first-run onboarding package."""

from __future__ import annotations

from .zero_key_onboarding import (
    BEGINNER_CLOUD_PROVIDERS,
    detect_smart_paste,
    get_zero_key_readiness,
    parse_web_ai_reply_to_cards,
    recommend_local_model_for_hardware,
    translate_connection_error,
)

__all__ = [
    "BEGINNER_CLOUD_PROVIDERS",
    "detect_smart_paste",
    "get_zero_key_readiness",
    "parse_web_ai_reply_to_cards",
    "recommend_local_model_for_hardware",
    "translate_connection_error",
]
