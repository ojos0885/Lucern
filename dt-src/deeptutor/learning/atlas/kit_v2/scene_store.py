"""Lazy thread-safe per-subject loader for ``offline_packs/scenes_v1/{subject}.jsonl.gz``.

Pure stdlib only (``copy``, ``gzip``, ``json``, ``pathlib``, ``re``, ``threading``, ``typing``).
Performs zero I/O at import/startup time; loads and caches each subject shard on first access.
"""

from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path
import re
import threading
from typing import Any

_SCENES_DIR = Path(__file__).resolve().parents[1] / "offline_packs" / "scenes_v1"
_SAFE_SUBJECT_RE = re.compile(r"^[a-z0-9_]+$")
_SAFE_SCENE_ID_RE = re.compile(r"^[a-z0-9_.:-]{2,96}$")

_LOCK = threading.RLock()
_SUBJECT_SCENES_BY_ID: dict[str, dict[str, dict[str, Any]]] = {}
_SUBJECT_SCENES_LIST: dict[str, list[dict[str, Any]]] = {}


def _load_subject_locked(subject_id: str) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    if not _SAFE_SUBJECT_RE.fullmatch(subject_id):
        return {}, []
    if subject_id in _SUBJECT_SCENES_BY_ID:
        return _SUBJECT_SCENES_BY_ID[subject_id], _SUBJECT_SCENES_LIST[subject_id]

    path = _SCENES_DIR / f"{subject_id}.jsonl.gz"
    by_id: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    if path.is_file():
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for raw_line in fh:
                    line = raw_line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        continue
                    sid = str(obj.get("scene_id") or "").strip()
                    if not sid or sid in by_id:
                        continue
                    by_id[sid] = obj
                    ordered.append(obj)
        except (OSError, EOFError, json.JSONDecodeError, ValueError):
            by_id = {}
            ordered = []

    _SUBJECT_SCENES_BY_ID[subject_id] = by_id
    _SUBJECT_SCENES_LIST[subject_id] = ordered
    return by_id, ordered


def get_geom_scene(scene_id: str) -> dict[str, Any] | None:
    """Return a copy of the ``lucern.geom.v1`` scene for ``scene_id``, or ``None``."""
    clean = str(scene_id or "").strip()
    if not _SAFE_SCENE_ID_RE.fullmatch(clean):
        return None

    prefix = clean.split(".", 1)[0] if "." in clean else ""
    with _LOCK:
        if prefix and _SAFE_SUBJECT_RE.fullmatch(prefix):
            by_id, _ = _load_subject_locked(prefix)
            hit = by_id.get(clean)
            if hit is not None:
                return copy.deepcopy(hit)

        if _SCENES_DIR.is_dir():
            for shard in sorted(_SCENES_DIR.glob("*.jsonl.gz")):
                subj = shard.name[: -len(".jsonl.gz")]
                if subj == prefix or not _SAFE_SUBJECT_RE.fullmatch(subj):
                    continue
                by_id, _ = _load_subject_locked(subj)
                hit = by_id.get(clean)
                if hit is not None:
                    return copy.deepcopy(hit)
    return None


def list_subject_scenes(subject_id: str) -> list[dict[str, Any]]:
    """Return all scenes for ``subject_id`` (in shard order), or ``[]``."""
    clean = str(subject_id or "").strip()
    if not _SAFE_SUBJECT_RE.fullmatch(clean):
        return []
    with _LOCK:
        _, ordered = _load_subject_locked(clean)
        return copy.deepcopy(ordered)


def clear_scene_store_cache() -> None:
    """Clear the in-memory lazy subject scene cache (for tests)."""
    with _LOCK:
        _SUBJECT_SCENES_BY_ID.clear()
        _SUBJECT_SCENES_LIST.clear()


__all__ = [
    "clear_scene_store_cache",
    "get_geom_scene",
    "list_subject_scenes",
]
