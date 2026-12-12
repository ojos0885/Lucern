"""Per-user memory recording pause/resume state (R73 P2-1).

Stored under ``<memory_root>/recording_state.json`` so every tenant in multi-user
mode owns an isolated pause switch. When paused, all 8 automatic memory write
channels (L1 trace, L1 snapshot refresh, write_memory preferences, bi-temporal
cognition, learning journal agent updates, consolidator runs, partner field notes
& chronicles, and practice cognitive transitions) become zero-write no-ops.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.memory import paths

RECORDING_STATE_FILENAME = "recording_state.json"


def recording_state_path() -> Path:
    return paths.memory_root() / RECORDING_STATE_FILENAME


def get_recording_state() -> dict[str, Any]:
    """Only an absent switch means first use. Never repair a read failure by writing."""
    try:
        path = recording_state_path()
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            # A dangling link or a race with a replacement isn't a new account.
            try:
                path.lstat()
            except FileNotFoundError:
                return {"paused": False, "updated_at": None}
            raise
        raw = json.loads(text)
        if not isinstance(raw, dict) or type(raw.get("paused")) is not bool:
            raise ValueError("Invalid recording switch")
        return {
            "paused": raw["paused"],
            "updated_at": raw.get("updated_at") if isinstance(raw.get("updated_at"), str) else None,
        }
    except Exception:  # Path resolution, decoding and validation all fail closed.
        return {
            "paused": True,
            "updated_at": None,
            "reason": "recording_state_unreadable",
            "recovery": "Restore access to recording_state.json or explicitly resume recording.",
        }


def is_memory_recording_paused() -> bool:
    try:
        return get_recording_state().get("paused") is not False
    except Exception:
        return True


def set_recording_state(*, paused: bool) -> dict[str, Any]:
    now = datetime.now(tz=timezone.utc).isoformat()
    payload = {
        "version": 1,
        "paused": bool(paused),
        "updated_at": now,
    }
    atomic_write_json(recording_state_path(), payload)
    return {"paused": bool(paused), "updated_at": now}


__all__ = [
    "RECORDING_STATE_FILENAME",
    "get_recording_state",
    "is_memory_recording_paused",
    "recording_state_path",
    "set_recording_state",
]
