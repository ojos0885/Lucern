"""Pure-stdlib lazy-loaded counterexample preset bank for 24 verified STEM misconceptions.

Layering & Startup Contract:
- Uses pure Python stdlib only (``copy``, ``json``, ``pathlib``, ``threading``, ``typing``).
- Zero DB/API imports and zero I/O at module import time; ``counterexample_presets.json``
  is parsed lazily on first lookup and cached thread-safely.
- Every preset enforces ``mutates_mastery: False`` (counterexample inspection never
  mutates mastery, BKT, or FSRS state).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import threading
from typing import Any

_PRESETS_PATH = Path(__file__).resolve().parent / "counterexample_presets.json"
_LOCK = threading.RLock()
_PRESETS_LIST: list[dict[str, Any]] | None = None
_PRESETS_BY_CODE: dict[str, dict[str, Any]] | None = None


def _ensure_loaded_locked() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    global _PRESETS_LIST, _PRESETS_BY_CODE
    if _PRESETS_LIST is not None and _PRESETS_BY_CODE is not None:
        return _PRESETS_LIST, _PRESETS_BY_CODE

    ordered: list[dict[str, Any]] = []
    by_code: dict[str, dict[str, Any]] = {}
    if _PRESETS_PATH.is_file():
        raw = json.loads(_PRESETS_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            for entry in raw:
                if not isinstance(entry, dict):
                    continue
                code = str(entry.get("misconception_code") or "").strip()
                if not code or code in by_code:
                    continue
                normalized = dict(entry)
                normalized["misconception_code"] = code
                normalized["mutates_mastery"] = False
                ordered.append(normalized)
                by_code[code] = normalized

    _PRESETS_LIST = ordered
    _PRESETS_BY_CODE = by_code
    return _PRESETS_LIST, _PRESETS_BY_CODE


def get_counterexample_preset(misconception_code: str) -> dict[str, Any] | None:
    """Return a defensive copy of the counterexample preset for ``misconception_code``."""
    code = str(misconception_code or "").strip()
    if not code:
        return None
    with _LOCK:
        _, by_code = _ensure_loaded_locked()
        hit = by_code.get(code)
        return copy.deepcopy(hit) if hit is not None else None


def list_counterexample_presets() -> list[dict[str, Any]]:
    """Return defensive copies of all 24 verified counterexample presets."""
    with _LOCK:
        ordered, _ = _ensure_loaded_locked()
        return copy.deepcopy(ordered)


def clear_counterexample_cache() -> None:
    """Clear the in-memory lazy preset cache (for tests)."""
    global _PRESETS_LIST, _PRESETS_BY_CODE
    with _LOCK:
        _PRESETS_LIST = None
        _PRESETS_BY_CODE = None


__all__ = [
    "clear_counterexample_cache",
    "get_counterexample_preset",
    "list_counterexample_presets",
]
