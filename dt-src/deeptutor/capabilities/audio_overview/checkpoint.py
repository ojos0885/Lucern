"""Atomic per-segment disk checkpointing and power-resume recovery for AudioOverview 2.0.

Layout inside ``{workspace_output_dir}/.episode-jobs/{episode_id}/`` (excluded from backups):
- ``checkpoint.json`` (atomic JSON): job state, pause reason, completed indices, script hash
- ``segments/{index:04d}.pcm`` (canonical 24 kHz mono s16le PCM)
- ``segments/{index:04d}.meta.json`` (input SHA-256, duration_ms, engine_id)
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any
import uuid

from deeptutor.services.file_io import atomic_write_json

logger = logging.getLogger(__name__)

EPISODE_JOBS_DIRNAME = ".episode-jobs"
_REGISTRY_LOCK = threading.RLock()
_ACTIVE_JOB_ROOTS: set[Path] = set()
_RESUME_CALLBACKS: dict[str, Any] = {}
_TERMINAL = frozenset({"failed", "cancelled", "interrupted", "completed"})


@contextmanager
def _try_lease(directory: Path):
    """A process crash closes the handle. A long speech call never expires by age."""
    from deeptutor.runtime.runtime_lock import _acquire_os_lock, _release_os_lock

    with (directory / "synthesis.lock").open("a+b") as handle:
        try:
            _acquire_os_lock(handle.fileno())
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            _release_os_lock(handle.fileno())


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
        self._lease_id: str | None = None
        self._finished = False
        self.segments_dir.mkdir(parents=True, exist_ok=True)
        with _REGISTRY_LOCK:
            _ACTIVE_JOB_ROOTS.add(self.workspace_output_dir)

    @contextmanager
    def synthesis_lease(self):
        with _try_lease(self.job_dir) as acquired:
            if not acquired:
                raise RuntimeError("Audio episode synthesis is already running")
            self._lease_id = uuid.uuid4().hex
            self._finished = False
            try:
                yield
            finally:
                self._finished = True
                self._lease_id = None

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
            if not isinstance(meta, dict) or meta.get("input_sha256") != expected_hash:
                return None
            pcm = pcm_path.read_bytes()
        except (OSError, ValueError):
            return None
        if not pcm or len(pcm) % 2 or meta.get("index") != index:
            return None
        if meta.get("pcm_sha256") != hashlib.sha256(pcm).hexdigest():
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
        if not pcm_bytes or len(pcm_bytes) % 2:
            raise ValueError("Invalid episode PCM segment")
        try:
            tmp_pcm.write_bytes(pcm_bytes)
            os.replace(tmp_pcm, pcm_path)
        finally:
            tmp_pcm.unlink(missing_ok=True)
        atomic_write_json(
            self._seg_meta_path(index),
            {
                "index": index,
                "input_sha256": input_sha256,
                "pcm_sha256": hashlib.sha256(pcm_bytes).hexdigest(),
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
        if self._finished:
            return self.read_state() or {}
        if self._lease_id is None:
            prior = self.read_state()
            if prior and (prior.get("state") in _TERMINAL or prior.get("lease_id")):
                return prior
        payload: dict[str, Any] = {
            "schema_version": 2,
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
        if self._lease_id:
            payload.update(lease_id=self._lease_id, owner_pid=os.getpid())
        atomic_write_json(self.checkpoint_path, payload)
        if state in _TERMINAL:
            self._finished = True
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
            if child.is_symlink() or cp.is_symlink() or not cp.is_file():
                continue
            try:
                data = json.loads(cp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            if data.get("state") == "running":
                try:
                    with _try_lease(child) as acquired:
                        if not acquired:
                            continue
                        # A writer could have finished between the first read and the probe.
                        data = json.loads(cp.read_text(encoding="utf-8"))
                        if not isinstance(data, dict) or data.get("state") != "running":
                            continue
                        if not data.get("lease_id") and data.get("owner_pid"):
                            from deeptutor.runtime.process import probe_process_liveness

                            if probe_process_liveness(data["owner_pid"]) != "dead":
                                continue
                        data = {**data, "state": "interrupted", "pause_reason_code": "owner_lost"}
                except (OSError, ValueError):
                    continue
            if data.get("state") in {"paused", "interrupted"}:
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
