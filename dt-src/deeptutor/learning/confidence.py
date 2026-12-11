"""Continuous 4D knowledge-component confidence scoring with zero deadzone."""

from __future__ import annotations

import math
from typing import Any

from deeptutor.learning.models import ConfidenceTier
from deeptutor.services.practice.scheduler import compute_retrievability

_WEIGHT_MASTERY = 0.35
_WEIGHT_FRESH = 0.25
_WEIGHT_EVIDENCE = 0.25
_WEIGHT_CALIB = 0.15

_HIGH_CONFIDENCE_THRESHOLD = 0.78
_MEDIUM_CONFIDENCE_THRESHOLD = 0.45
_LOW_CONFIDENCE_THRESHOLD = 0.20


def confidence_tier_from_score(score: float) -> ConfidenceTier:
    """Map continuous confidence score in [0, 1] onto ConfidenceTier."""
    val = float(score)
    if val >= _HIGH_CONFIDENCE_THRESHOLD:
        return "high"
    if val >= _MEDIUM_CONFIDENCE_THRESHOLD:
        return "medium"
    if val >= _LOW_CONFIDENCE_THRESHOLD:
        return "low"
    return "unverified"


def compute_kc_confidence(
    *,
    p_known: float = 0.0,
    elapsed_days: float | None = None,
    stability_days: float | None = None,
    verified_attempts: int = 0,
    assisted_attempts: int = 0,
    delayed_verified: bool = False,
    pending_confirmation: bool = False,
    cbm_brier: float | None = None,
    overconfident_rate: float = 0.0,
    recent_lapses: int = 0,
) -> dict[str, Any]:
    """Compute continuous 4D KC confidence score in [0.0, 1.0] without deadzones.

    Strictly monotonic across all 4 dimensions:
    - ``f_mastery``: increasing in ``p_known``
    - ``f_fresh``: ``compute_retrievability(elapsed_days, stability_days)`` when FSRS
      state exists, smooth exponential fallback otherwise
    - ``f_evidence``: increasing in unhinted ``verified_attempts`` & ``delayed_verified``,
      penalized by ``hint_ratio`` and ``pending_confirmation``
    - ``f_calib``: decreasing in ``cbm_brier``, ``overconfident_rate``, and ``recent_lapses``
    """
    f_mastery = min(1.0, max(0.0, float(p_known)))

    if stability_days is not None and float(stability_days) > 0.0:
        eff_elapsed = max(0.0, float(elapsed_days)) if elapsed_days is not None else 0.0
        f_fresh = float(compute_retrievability(eff_elapsed, float(stability_days)))
    elif elapsed_days is not None:
        eff_elapsed = max(0.0, float(elapsed_days))
        f_fresh = math.exp(-eff_elapsed / 7.0)
    else:
        f_fresh = 0.5

    v = max(0, int(verified_attempts))
    a = max(0, int(assisted_attempts))
    total = v + a
    hint_ratio = (a / total) if total > 0 else 0.0
    eff_verified = float(v) + (1.5 if (delayed_verified and v > 0) else (0.5 if delayed_verified else 0.0))
    base_evidence = 1.0 - math.exp(-0.45 * eff_verified)
    hint_factor = 1.0 - 0.55 * hint_ratio
    confirm_factor = 0.65 if pending_confirmation else 1.0
    f_evidence = min(1.0, max(0.0, base_evidence * hint_factor * confirm_factor))

    if cbm_brier is None:
        brier_term = 0.85
    else:
        brier_clamped = min(1.0, max(0.0, float(cbm_brier)))
        brier_term = 1.0 - 0.65 * brier_clamped
    oc_clamped = min(1.0, max(0.0, float(overconfident_rate)))
    oc_term = 1.0 - 0.50 * oc_clamped
    lapse_term = math.exp(-0.35 * max(0, int(recent_lapses)))
    f_calib = min(1.0, max(0.0, brier_term * oc_term * lapse_term))

    score = min(
        1.0,
        max(
            0.0,
            _WEIGHT_MASTERY * f_mastery
            + _WEIGHT_FRESH * f_fresh
            + _WEIGHT_EVIDENCE * f_evidence
            + _WEIGHT_CALIB * f_calib,
        ),
    )

    return {
        "confidence": score,
        "confidence_tier": confidence_tier_from_score(score),
        "factors": {
            "f_mastery": f_mastery,
            "f_fresh": f_fresh,
            "f_evidence": f_evidence,
            "f_calib": f_calib,
        },
    }


__all__ = [
    "confidence_tier_from_score",
    "compute_kc_confidence",
]
