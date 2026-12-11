"""Shared protocol and zero-spoiler diagnostic helpers for 9-subject STEM verifiers."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any


@dataclass(frozen=True, slots=True)
class StemVerifyResult:
    passed: bool | None
    tier: str
    earliest_error_step: int | None = None
    misconception_code: str = ""
    zero_spoiler_hint: str = ""
    bridge_zh: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def scrub_expected_spoiler(hint: str, expected_answer: str, *, zh: bool = True) -> str:
    """Ensure a deterministic hint never echoes `expected_answer`."""
    text = (hint or "").strip()
    exp = (expected_answer or "").strip().strip("$").strip()
    if not text or not exp or len(exp) < 2:
        return text
    mask = "（待你重算）" if zh else "(recompute)"
    if exp in text:
        text = text.replace(f"$${exp}$$", mask).replace(f"${exp}$", mask)
        text = re.sub(re.escape(exp), mask, text)
    return text


def make_misconception_result(
    *,
    passed: bool | None,
    tier: str,
    misconception_code: str = "",
    expected_answer: str = "",
    earliest_error_step: int | None = None,
    hint_override: str = "",
    zh: bool = True,
    details: dict[str, Any] | None = None,
) -> StemVerifyResult:
    """Construct a `StemVerifyResult` backed by `MISCONCEPTION_TAXONOMY`."""
    from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

    code = str(misconception_code or "").strip()
    meta = MISCONCEPTION_TAXONOMY.get(code) or {}
    bridge_zh = str(meta.get("bridge_zh") or "")
    raw_hint = hint_override or (
        str(meta.get("bridge_zh") or meta.get("reason_zh") or "")
        if zh
        else str(meta.get("bridge_en") or meta.get("reason_en") or "")
    )
    safe_hint = scrub_expected_spoiler(raw_hint, expected_answer, zh=zh)
    return StemVerifyResult(
        passed=passed,
        tier=tier,
        earliest_error_step=earliest_error_step,
        misconception_code=code if meta else "",
        zero_spoiler_hint=safe_hint,
        bridge_zh=bridge_zh,
        details=dict(details or {}),
    )


__all__ = [
    "StemVerifyResult",
    "make_misconception_result",
    "scrub_expected_spoiler",
]
