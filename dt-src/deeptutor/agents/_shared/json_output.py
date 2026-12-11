"""Parsing helpers shared by agents that consume structured model output."""

from __future__ import annotations

import json
from typing import Any

from deeptutor.utils.json_parser import parse_json_response


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first usable JSON object from raw model output."""
    raw = (text or "").strip()
    if not raw:
        return {}
    parsed = parse_json_response(raw, fallback=None)
    if isinstance(parsed, dict):
        return parsed
    raise json.JSONDecodeError("No JSON object found", raw, 0)


__all__ = ["extract_json_object"]
