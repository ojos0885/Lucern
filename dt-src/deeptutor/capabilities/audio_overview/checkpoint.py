"""Atomic per-segment disk checkpointing and power-resume recovery for AudioOverview 2.0.

Layout inside ``{workspace_output_dir}/.episode-jobs/{episode_id}/`` (excluded from backups):
- ``checkpoint.json`` (atomic JSON): job state, pause reason, completed indices, script hash
- ``segments/{index:04d}.pcm`` (canonical 24 kHz mono s16le PCM)
- ``segments/{index:04d}.meta.json`` (input SHA-256, duration_ms, engine_id)
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any

from deeptutor.services.file_io import atomic_write_json

logger = logging.getLogger(__name__)

EPISODE_JOBS_DIRNAME = ".episode-jobs"
_REGISTRY_LOCK = threading.RLock()
_ACTIVE_JOB_ROOTS: set[Path] = set()
_RESUME_CALLBACKS: dict[str, Any] = {}


def compute_segment_input_hash(
    *,
    spoken_text: str,
    voice: str,
    speed: float | None,
    instructions: str,
    engine_id: str,
) -> str:
    payload = "|".join(
        [
            spoken_text.strip(),
            (voice or "").strip(),
            "" if speed is None else f"{float(speed):.3f}",
            (instructions or "").strip(),
            (engine_id or "").strip(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_script_hash(segments_texts: list[str]) -> str:
    return hashlib.sha256("\n".join(segments_texts).encode("utf-8")).hexdigest()[:24]


class EpisodeCheckpointStore:
    """Per-episode atomic checkpoint storage supporting zero-re-synthesis resume."""

    def __init__(self, workspace_output_dir: Path, episode_id: str) -> None:
        self.workspace_output_dir = Path(workspace_output_dir)
        self.episode_id = episode_id
        self.job_dir = self.workspace_output_dir / EPISODE_JOBS_DIRNAME / episode_id
        self.segments_dir = self.job_dir / "segments"
        self.checkpoint_path = self.job_dir / "checkpoint.json"
        self.segments_dir.mkdir(parents=True, exist_ok=True)
        with _REGISTRY_LOCK:
            _ACTIVE_JOB_ROOTS.add(self.workspace_output_dir)

    def _seg_pcm_path(self, index: int) -> Path:
        return self.segments_dir / f"{index:04d}.pcm"

    def _seg_meta_path(self, index: int) -> Path:
        return self.segments_dir / f"{index:04d}.meta.json"

    def load_segment_if_valid(self, index: int, *, expected_hash: str) -> tuple[bytes, dict[str, Any]] | None:
        pcm_path = self._seg_pcm_path(index)
        meta_path = self._seg_meta_path(index)
        if not (pcm_path.is_file() and meta_path.is_file()):
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if meta.get("input_sha256") != expected_hash:
            return None
        pcm = pcm_path.read_bytes()
        if not pcm:
            return None
        return pcm, meta

    def save_segment(
        self,
        index: int,
        pcm_bytes: bytes,
        *,
        input_sha256: str,
        duration_ms: int,
        engine_id: str,
    ) -> None:
        pcm_path = self._seg_pcm_path(index)
        tmp_pcm = pcm_path.with_suffix(".pcm.tmp")
        tmp_pcm.write_bytes(pcm_bytes)
        os.replace(tmp_pcm, pcm_path)
        atomic_write_json(
            self._seg_meta_path(index),
            {
                "index": index,
                "input_sha256": input_sha256,
                "duration_ms": int(duration_ms),
                "engine_id": engine_id,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    def write_state(
        self,
        *,
        state: str,
        completed_indices: list[int],
        total_segments: int,
        script_hash: str,
        engine_id: str,
        pause_reason_code: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "episode_id": self.episode_id,
            "state": state,
            "pause_reason_code": pause_reason_code,
            "completed_indices": sorted(set(int(i) for i in completed_indices)),
            "total_segments": int(total_segments),
            "script_hash": script_hash,
            "engine_id": engine_id,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if extra:
            payload.update(extra)
        atomic_write_json(self.checkpoint_path, payload)
        return payload

    def read_state(self) -> dict[str, Any] | None:
        if not self.checkpoint_path.is_file():
            return None
        try:
            data = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None


def register_resume_callback(episode_id: str, callback: Any) -> None:
    with _REGISTRY_LOCK:
        _RESUME_CALLBACKS[episode_id] = callback


def unregister_resume_callback(episode_id: str) -> None:
    with _REGISTRY_LOCK:
        _RESUME_CALLBACKS.pop(episode_id, None)


def list_interrupted_episode_checkpoints(roots: list[Path] | None = None) -> list[dict[str, Any]]:
    """Inspect ``.episode-jobs`` directories for paused/interrupted jobs."""
    with _REGISTRY_LOCK:
        scan_roots = list(roots) if roots is not None else list(_ACTIVE_JOB_ROOTS)
    found: list[dict[str, Any]] = []
    for root in scan_roots:
        jobs_root = Path(root) / EPISODE_JOBS_DIRNAME
        if not jobs_root.is_dir():
            continue
        for child in jobs_root.iterdir():
            cp = child / "checkpoint.json"
            if not cp.is_file():
                continue
            try:
                data = json.loads(cp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict) and data.get("state") in {"paused", "interrupted"}:
                found.append(data)
    return found


async def resume_interrupted_audio_overview_jobs() -> int:
    """Called by ``runtime/power_lifecycle.py`` after OS wake to resume paused synthesis."""
    from deeptutor.runtime.resource_guard import NORMAL, get_resource_guard

    if get_resource_guard().level != NORMAL:
        return 0
    with _REGISTRY_LOCK:
        callbacks = list(_RESUME_CALLBACKS.items())
    resumed = 0
    for ep_id, cb in callbacks:
        try:
            res = cb()
            if hasattr(res, "__await__"):
                await res
            resumed += 1
        except Exception:
            logger.debug("Audio overview resume callback for %s skipped", ep_id, exc_info=True)
    return resumed
