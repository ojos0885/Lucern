"""Read-only corrections for the separately installed question banks in 1.2.13."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from typing import Any


@lru_cache(maxsize=1)
def _corrections() -> dict[str, Any]:
    source = Path(__file__).with_name("published_bank_1_2_13.json")
    return json.loads(source.read_text(encoding="utf-8"))


def match_published_question(kid: str, spec: Any) -> Any:
    """Only exact released records match. Never touch newer edits or alternate banks."""
    if not isinstance(spec, dict):
        return spec
    patch = _corrections().get(kid)
    if not patch:
        return spec
    raw = json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != patch["original_sha256"]:
        return spec

    corrected = deepcopy(spec)
    for path, value in patch["replacements"]:
        parent = corrected
        for field in path[:-1]:
            parent = parent[field]
        parent[path[-1]] = deepcopy(value)
    return corrected
