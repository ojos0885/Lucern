"""Resumable local transcription, scoped to the existing reading material.

Only the worker imports ASR/download dependencies. Job state survives navigation
and process restarts; a dead owner is reported as interrupted, never successful.
"""
from __future__ import annotations

import atexit
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Sequence
from uuid import uuid4

import psutil

from deeptutor.reading.media_assets import (
    MODEL_BYTES,
    MODEL_REVISION,
    MediaJobError,
    dependencies_ready,
    model_ready,
)
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.services.file_io import atomic_write_json
from deeptutor.utils.subprocess_env import build_sanitized_env

ACTIVE = {"receiving", "queued", "downloading_audio", "downloading_model", "loading_model", "transcribing", "saving"}
_children: dict[int, subprocess.Popen] = {}
_RECEIVING_TIMEOUT = 30 * 60


def _digest(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _chunk_ack(row, index):
    return {
        "job_id": row["id"], "material_id": row["material_id"], "chunk_index": index,
        "received_chunks": row["received_chunks"], "total_chunks": row["total_chunks"],
        "status": row["state"], "error": row.get("error"),
    }


def _shutdown():
    for process in tuple(_children.values()):
        if process.poll() is None:
            process.terminate()


atexit.register(_shutdown)


def default_cache() -> Path:
    from deeptutor.multi_user.paths import get_admin_path_service
    return get_admin_path_service().workspace_root / "model_cache" / "video"


def _alive(pid, created) -> bool:
    try:
        return psutil.Process(int(pid)).create_time() == created
    except (psutil.Error, ValueError, TypeError):
        return False


def _spawn(root, material, cache, row):
    from deeptutor.multi_user.paths import get_account_path_service
    from deeptutor.services.network_gateway import application_http_options
    from deeptutor.services.workspace.activity import acquire_activity
    routes = {key: application_http_options(url) for key, url in {
        "audio": row["source_url"] or "https://www.youtube.com", "model": "https://huggingface.co",
    }.items()}
    env = {**os.environ, "DEEPTUTOR_VIDEO_ROUTES": json.dumps(routes),
           "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "4",
           "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    with closing(acquire_activity()):
        env["DEEPTUTOR_VIDEO_ACTIVITY"] = str(
            get_account_path_service().ensure_runtime_state_dir() / "workspace-activity.sqlite3"
        )
        command = [
            sys.executable,
            "-B",
            "-m",
            "deeptutor.reading.media_worker",
            str(root.resolve()),
            material,
            str(cache.resolve()),
            row["run_nonce"],
        ]
        child = subprocess.Popen(
            command,
            env=build_sanitized_env(env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _children[child.pid] = child
        return child


def is_local_asr_onnx_ready() -> bool:
    """Return True when onnxruntime and SenseVoice + Silero VAD weights are present."""
    if importlib.util.find_spec("onnxruntime") is None:
        return False
    try:
        from deeptutor.services.voice.local_packs import detect_local_pack_artifacts

        return bool(detect_local_pack_artifacts("sensevoice-small-int8-onnx").get("installed"))
    except Exception:
        return False


def _spawn_asr_worker(root: Path, material: str, row: dict[str, Any]) -> subprocess.Popen | None:
    """Spawn bounded ``asr_onnx_worker`` subprocess for L3 PCM16 chunk transcription."""
    if not is_local_asr_onnx_ready():
        return None
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": "4",
        "HF_HUB_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
    }
    command = [
        sys.executable,
        "-B",
        "-m",
        "deeptutor.reading.asr_onnx_worker",
        "--reading-root",
        str(root.resolve()),
        "--material-id",
        material,
        "--nonce",
        str(row["run_nonce"]),
        "--mode",
        "l3",
        "--language",
        str(row.get("language") or "auto"),
    ]
    child = subprocess.Popen(
        command,
        env=build_sanitized_env(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    _children[child.pid] = child
    return child


class MediaJobService:
    def __init__(self, store, cache: Path | None = None):
        self.store = store
        self.cache = cache or default_cache()

    def directory(self, material: str) -> Path:
        identity = self.store._validate_id(material)
        return self.store.root / ".video-jobs" / identity

    def _read(self, material):
        try:
            return json.loads((self.directory(material) / "job.json").read_bytes())
        except FileNotFoundError:
            return None

    def chunks_dir(self, material, row):
        nonce = row["run_nonce"]
        if not re.fullmatch(r"[0-9a-f]{32}", nonce):
            raise ReadingError("Invalid audio upload version")
        return self.directory(material) / "audio_chunks" / nonce

    def _receipt(self, material, upload_id):
        return self.directory(material) / "receipts" / (_digest(upload_id) + ".json")

    def _write(self, material, row):
        row = {**row, "updated_at": time.time()}
        atomic_write_json(self.directory(material) / "job.json", row)
        if row.get("mode") == "l3_pcm16" and row["state"] not in ACTIVE:
            # Keep a small replay receipt, not the lecture. Never remove a sibling run.
            if row.get("upload_id"):
                keys = ("id", "material_id", "state", "error", "received_chunks",
                        "total_chunks", "finalize_key")
                atomic_write_json(self._receipt(material, row["upload_id"]),
                                  {key: row.get(key) for key in keys})
            if row.get("chunk_version") == 2:
                shutil.rmtree(self.chunks_dir(material, row), ignore_errors=True)
        return row

    def source_url(self, material, manifest):
        from deeptutor.reading.catalog_store import ReadingCatalogStore
        record = ReadingCatalogStore(self.store.root).get_material(material)
        return (record.source_url if record else "") or manifest.source_url

    def _current(self, material):
        row = self._read(material)
        if row and row["state"] not in ACTIVE and row.get("chunk_version") == 2:
            # Retry after delayed handle release or interruption between commit and cleanup.
            leftover = self.chunks_dir(material, row)
            if leftover.is_dir():
                shutil.rmtree(leftover, ignore_errors=True)
        if row and row["state"] in ACTIVE:
            parent_alive = _alive(row.get("parent_pid"), row.get("parent_created"))
            worker_alive = not row.get("pid") or _alive(row.get("pid"), row.get("created"))
            if row.get("mode") == "l3_pcm16":
                if row["state"] == "receiving":
                    worker_alive = time.time() - row.get("updated_at", 0) < _RECEIVING_TIMEOUT
                elif not row.get("pid"):
                    code = next(iter(row.get("warnings") or []), "asr_worker_start_failed")
                    return self._write(material, {**row, "state": "failed", "error": code})
            if not parent_alive or not worker_alive:
                row = self._write(material, {**row, "state": "interrupted", "error": "video_interrupted"})
        return row

    def status(self, material):
        with self.store._locked(material):
            manifest = self.store.manifest(material)
            if manifest.render_mode not in {"video", "audio"}:
                raise ReadingError("A video or audio material is required")
            row = self._current(material)
            public = {k: v for k, v in (row or {}).items() if k not in {
                "pid", "created", "parent_pid", "parent_created", "run_nonce", "input_signature", "finalize_key", "upload_id", "chunk_version",
            }}
            return {"job": public or None, "model_ready": model_ready(self.cache),
                    "dependencies_ready": dependencies_ready(), "download_bytes": MODEL_BYTES,
                    "engine": "Whisper small · CPU INT8", "revision": manifest.revision}

    def start(self, material, *, base_revision: int, language="zh", launch=True):
        if language not in {"zh", "en", "auto"}:
            raise ReadingError("Unsupported transcription language")
        with self.store._locked(material):
            manifest = self.store.manifest(material)
            if manifest.render_mode not in {"video", "audio"}:
                raise ReadingError("A video or audio material is required")
            current = self._current(material)
            if current and current["state"] in ACTIVE:
                if current["state"] == "receiving":
                    raise ReadingUpgradeConflict("Finish or cancel the audio upload first.")
                if current["language"] != language:
                    raise ReadingUpgradeConflict("Cancel the current transcription before changing its language")
                return self.status(material)
            if manifest.revision != base_revision:
                raise ReadingUpgradeConflict("The transcript changed. Reopen it before transcribing.")
            source_url = self.source_url(material, manifest)
            signature = hashlib.sha256(json.dumps([manifest.source_hash, source_url,
                language, MODEL_REVISION, "cpu-int8-beam5-vad-v1"]).encode()).hexdigest()
            if current and current["state"] == "completed" and current["input_signature"] == signature and current.get("applied_revision") == manifest.revision:
                return self.status(material)
            directory = self.directory(material)
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "cancel").unlink(missing_ok=True)
            process = psutil.Process()
            row = {"id": uuid4().hex, "run_nonce": uuid4().hex, "material_id": material,
                   "source_url": source_url,
                   "state": "queued", "language": language, "base_revision": base_revision,
                   "input_signature": signature, "model_revision": MODEL_REVISION,
                   "parent_pid": os.getpid(), "parent_created": process.create_time(),
                   "pid": None, "created": None, "completed": 0, "total": None, "unit": "seconds",
                   "error": None, "created_at": time.time(), "warnings": []}
            self._write(material, row)
            if launch:
                if not dependencies_ready():
                    self._write(material, {**row, "state": "failed", "error": "video_components_missing"})
                    return self.status(material)
                try:
                    child = _spawn(self.store.root, material, self.cache, row)
                    self._write(material, {**row, "pid": child.pid, "created": psutil.Process(child.pid).create_time()})
                except Exception:
                    self._write(material, {**row, "state": "failed", "error": "video_worker_start_failed"})
            return self.status(material)

    def cancel(self, material, *, job_id=None):
        with self.store._locked(material):
            row = self._current(material)
            if job_id and row and row["id"] != job_id:
                raise ReadingUpgradeConflict("A different transcription is now running")
            if row and row["state"] in ACTIVE:
                (self.directory(material) / "cancel").touch()
                child = _children.get(row.get("pid"))
                if child and child.poll() is None:
                    try:
                        child.terminate()
                        # Windows may still hold the current .pcm open after terminate().
                        child.wait(timeout=1)
                    except (OSError, subprocess.TimeoutExpired):
                        # The nonce and the marker also fence any late progress/save.
                        pass
                self._write(material, {**row, "state": "cancelled"})
            return self.status(material)

    def progress(self, material, nonce, stage, completed=0, total=None, unit="seconds", **extra):
        with self.store._locked(material):
            row = self._read(material)
            if not row or row["run_nonce"] != nonce or row["state"] not in ACTIVE:
                raise MediaJobError("video_cancelled")
            return self._write(material, {**row, "state": stage, "completed": completed,
                                          "total": total, "unit": unit, **extra})

    def check_cancel(self, material, nonce):
        row = self._read(material)
        if (not row or row["run_nonce"] != nonce or row["state"] not in ACTIVE or
                (self.directory(material) / "cancel").exists() or
                not _alive(row.get("parent_pid"), row.get("parent_created"))):
            raise MediaJobError("video_cancelled")

    def import_captions(self, material, *, base_revision, text):
        from deeptutor.video_learning.service import parse_webvtt
        if len(text.encode("utf8")) > 2 * 1024 * 1024:
            raise ReadingError("The subtitle file exceeds 2 MB")
        # SRT differs only in numbering, decimal separator and the VTT header.
        source = text.lstrip("\ufeff").strip()
        if not source.startswith("WEBVTT"):
            source = "WEBVTT\n\n" + re.sub(r"(\d{2}:\d{2}:\d{2}),(\d{3})", r"\1.\2", source)
        cues = parse_webvtt(source)
        if not cues:
            raise ReadingError("No timed subtitles found. Use a VTT or SRT file.")
        with self.store._locked(material):
            row = self._current(material)
            if row and row["state"] in ACTIVE:
                raise ReadingUpgradeConflict("Cancel transcription before replacing subtitles")
            result = self.apply(material, cues, base_revision, "imported-captions")
            if row:
                self._write(material, {**row, "state": "subtitles_imported", "error": None,
                    "warnings": [], "applied_revision": result["revision"]})
            return result

    def append_audio_chunk(
        self,
        material: str,
        *,
        chunk_index: int,
        pcm16_bytes: bytes,
        sample_rate: int = 16000,
        channels: int = 1,
        chunk_start_ms: int = 0,
        duration_ms: int = 0,
        total_chunks: int | None = None,
        finalize: bool = False,
        language: str = "auto",
        upload_id: str | None = None,
        estimated_total: bool = False,
    ) -> dict[str, Any]:
        """Persist a WebCodecs PCM16 chunk (L3) and trigger ``asr_onnx_worker`` on ``finalize=True``."""
        if int(chunk_index) < 0:
            raise ReadingError("chunk_index must be >= 0")
        sr = int(sample_rate)
        if not 8000 <= sr <= 48000:
            raise ReadingError("Unsupported audio sample_rate (expected 8000..48000 Hz)")
        ch = int(channels)
        if ch not in {1, 2}:
            raise ReadingError("Unsupported audio channel count (expected 1 or 2)")
        if language not in {"zh", "en", "auto"}:
            raise ReadingError("Unsupported transcription language")
        align = 2 * ch
        if len(pcm16_bytes) % align != 0:
            raise ReadingError("PCM16 chunk byte length must be frame-aligned")
        if not pcm16_bytes and not finalize:
            raise ReadingError("Empty audio chunk is not allowed before finalize")

        if upload_id is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", upload_id):
            raise ReadingError("Invalid audio upload ID")
        if total_chunks is None or not 0 <= chunk_index < total_chunks <= 1_000_000:
            raise ReadingError("Invalid audio chunk index or total")
        if chunk_start_ms < 0 or duration_ms < 0 or (estimated_total and finalize):
            raise ReadingError("Invalid audio chunk parameters")
        entry = {
            "chunk_index": chunk_index, "sample_rate": sr, "channels": ch,
            "chunk_start_ms": chunk_start_ms, "duration_ms": duration_ms,
            "byte_length": len(pcm16_bytes), "sha256": hashlib.sha256(pcm16_bytes).hexdigest(),
        }
        final_key = _digest([entry, total_chunks, language])
        with self.store._locked(material):
            manifest = self.store.manifest(material)
            if manifest.render_mode not in {"video", "audio"}:
                raise ReadingError("A video or audio material is required")
            current = self._current(material)
            same = bool(current and current.get("mode") == "l3_pcm16"
                        and current.get("upload_id") == upload_id)
            if same and finalize and current.get("finalize_key") == final_key:
                return _chunk_ack(current, chunk_index)
            if upload_id:
                try:
                    receipt = json.loads(self._receipt(material, upload_id).read_bytes())
                except FileNotFoundError:
                    receipt = None
                if receipt:
                    if finalize and receipt.get("finalize_key") == final_key:
                        return _chunk_ack(receipt, chunk_index)
                    raise ReadingUpgradeConflict("Audio upload is closed. Start a new upload.")
            if current and current["state"] in ACTIVE:
                if not same or current["state"] != "receiving" or current.get("chunk_version") != 2:
                    raise ReadingUpgradeConflict("Cancel the current upload or transcription first.")
                row = current
                if (row["base_revision"], row["language"], row["sample_rate"], row["channels"]) != (
                    manifest.revision, language, sr, ch
                ):
                    raise ReadingUpgradeConflict("Audio upload parameters changed.")
                if not row["estimated_total"] and (estimated_total or row["total_chunks"] != total_chunks):
                    raise ReadingError("Audio chunk total changed")
            else:
                if not pcm16_bytes:
                    raise ReadingError("No audio chunks were uploaded before finalize")
                row = {
                    "id": uuid4().hex, "run_nonce": uuid4().hex, "material_id": material,
                    "upload_id": upload_id, "chunk_version": 2, "state": "receiving",
                    "mode": "l3_pcm16", "base_revision": manifest.revision,
                    "source_url": self.source_url(material, manifest),
                    "language": language, "sample_rate": sr, "channels": ch,
                    "parent_pid": os.getpid(), "parent_created": psutil.Process().create_time(),
                    "pid": None, "created": None, "error": None, "warnings": [],
                    "created_at": time.time(),
                }
                (self.directory(material) / "cancel").unlink(missing_ok=True)
            chunks = self.chunks_dir(material, row)
            chunks.mkdir(parents=True, exist_ok=True)
            meta_path = chunks / "chunks_meta.json"
            try:
                parts = json.loads(meta_path.read_bytes())["chunks"]
            except FileNotFoundError:
                parts = {}
            key = str(chunk_index)
            if pcm16_bytes:
                if key in parts and parts[key] != entry:
                    raise ReadingUpgradeConflict("Conflicting replay of an audio chunk.")
                dest = chunks / f"chunk_{chunk_index:06d}.pcm"
                tmp = dest.with_suffix(".tmp")
                try:
                    tmp.write_bytes(pcm16_bytes)
                    os.replace(tmp, dest)
                finally:
                    tmp.unlink(missing_ok=True)
                parts[key] = entry
            count = len(parts)
            if not count:
                raise ReadingError("No audio chunks were uploaded before finalize")
            atomic_write_json(meta_path, {"total_chunks": total_chunks, "chunks": parts})
            row = self._write(material, {
                **row, "total_chunks": total_chunks, "estimated_total": estimated_total,
                "received_chunks": count, "completed": count, "total": total_chunks, "unit": "chunks",
            })
            if not finalize:
                return _chunk_ack(row, chunk_index)
            if (count != total_chunks or any(str(i) not in parts for i in range(total_chunks))
                    or sum(1 for _ in chunks.glob("chunk_*.pcm")) != total_chunks):
                raise ReadingError("Incomplete audio upload. Send every missing chunk before finalize.")
            for i in range(total_chunks):
                path = chunks / f"chunk_{i:06d}.pcm"
                if not path.is_file() or path.stat().st_size != parts[str(i)]["byte_length"]:
                    raise ReadingError("Incomplete audio chunk on disk")
            row = self._write(material, {
                **row, "state": "queued", "finalize_key": final_key,
                "input_signature": _digest([manifest.source_hash, parts, language]),
                "model_revision": "sensevoice-small-int8-onnx",
                "completed": 0, "total": None, "unit": "seconds",
            })
            try:
                child = _spawn_asr_worker(self.store.root, material, row)
                if child is None:
                    code = ("onnxruntime_not_installed" if importlib.util.find_spec("onnxruntime") is None
                            else "asr_pack_not_installed")
                    row = self._write(material, {**row, "state": "failed", "error": code})
                else:
                    row = self._write(material, {
                        **row, "pid": child.pid, "created": psutil.Process(child.pid).create_time(),
                    })
            except Exception:
                row = self._write(material, {**row, "state": "failed", "error": "asr_worker_start_failed"})
            return _chunk_ack(row, chunk_index)

    def apply(self, material, cues, base_revision, engine, *, language=None):
        from deeptutor.reading.catalog_models import IngestionStatus
        from deeptutor.reading.catalog_store import ReadingCatalogStore
        from deeptutor.reading.ingestion import _clock
        from deeptutor.reading.media_transcript import normalize_cues
        from deeptutor.reading.models import OutlineEntry, UnitReference
        raw_input_cues = list(cues)
        cues = normalize_cues(raw_input_cues)
        if not cues:
            raise MediaJobError("video_no_speech")
        extras_by_key: dict[tuple[float, float, str], dict[str, Any]] = {}
        for item in raw_input_cues:
            if not isinstance(item, dict):
                continue
            s = round(float(item.get("start", item.get("start_seconds", 0))), 3)
            e = round(float(item.get("end", item.get("end_seconds", s))), 3)
            t = str(item.get("text") or "").strip()
            extra: dict[str, Any] = {}
            if "raw_text" in item and item["raw_text"] is not None:
                extra["raw_text"] = str(item["raw_text"])
            if "formula_drafts" in item and isinstance(item["formula_drafts"], list):
                extra["formula_drafts"] = list(item["formula_drafts"])
            if extra:
                extras_by_key[(s, e, t)] = extra
        with self.store._locked(material):
            old = self.store.manifest(material)
            if old.revision != base_revision:
                raise ReadingUpgradeConflict("The transcript changed. Reopen it before saving.")
            prefix = (
                "youtube-"
                if "youtube" in old.extractor
                else "bilibili-"
                if "bilibili" in old.extractor
                else ""
            )
            revision = old.revision + 1
            segments_rows: list[dict[str, Any]] = []
            for i, row in enumerate(cues, 1):
                extra = extras_by_key.get((row["start"], row["end"], row["text"]), {})
                seg_row: dict[str, Any] = {
                    **row,
                    "segment_id": i,
                    "raw_text": extra.get("raw_text", row["text"]),
                }
                if "formula_drafts" in extra:
                    seg_row["formula_drafts"] = extra["formula_drafts"]
                segments_rows.append(seg_row)
            timing = {
                "revision": revision, "engine": engine, "source_hash": old.source_hash,
                "language": language,
                "segments": segments_rows,
            }
            manifest = self.store.ingest_units(material, filename=old.filename,
                units=[row["text"] for row in cues], unit="segment", title=old.title,
                mime=old.mime, render_mode=old.render_mode, extractor=prefix + engine,
                source_type=old.source_type, source_url=self.source_url(material, old), carry_source=True,
                outline=[OutlineEntry(locator=i, title=_clock(row["start"])) for i, row in enumerate(cues, 1)],
                unit_refs=[UnitReference(locator=i, source_href=f'#t={row["start"]:.3f}', title=_clock(row["start"])) for i, row in enumerate(cues, 1)],
                subtitle_review={"revision": revision, "cues": {}, "timing": timing})
            # Older desktop clients also read the per-material transcription receipt.
            atomic_write_json(self.directory(material) / f"transcript-{manifest.revision}.json", timing)
            catalog = ReadingCatalogStore(self.store.root)
            if catalog.get_material(material):
                catalog.update_material_status(material, IngestionStatus.READY, progress=100)
            return {"revision": manifest.revision, "segments": len(cues)}


def build_lecture_wiki_ingest_payload(
    *,
    material_id: str,
    title: str = "",
    excerpt_markdown: str,
    audio_timestamp_sec: float | None = None,
    locator: int | None = None,
    idempotency_key: str | None = None,
    target_kc_id: str = "",
    formula_drafts: Sequence[dict[str, Any]] | None = None,
    reading_collection_id: str = "",
    content_workspace_id: str = "",
    reading_workspace_id: str | None = None,
) -> dict[str, Any]:
    """Build an ``ExternalWikiClipInput``-compatible payload for ``source_kind='lecture_asr'``.

    Always preserves ``mutates_verified_mastered=False`` and ``mutates_fsrs=False``.
    """
    clean_mid = str(material_id or "").strip()
    clean_excerpt = str(excerpt_markdown or "").strip()
    ts_val = float(audio_timestamp_sec) if audio_timestamp_sec is not None else None
    source_href = (
        "#t=" + f"{max(0.0, ts_val):.3f}".rstrip("0").rstrip(".")
        if ts_val is not None
        else ""
    )
    if idempotency_key and str(idempotency_key).strip():
        idem = str(idempotency_key).strip()
    else:
        digest = hashlib.sha256(
            f"{clean_mid}:{ts_val}:{locator}:{clean_excerpt}".encode("utf-8")
        ).hexdigest()[:16]
        idem = f"lecture_asr:{clean_mid}:{digest}"

    return {
        "source_kind": "lecture_asr",
        "idempotency_key": idem,
        "title": str(title or "").strip() or (f"Lecture {clean_mid}" if clean_mid else "Lecture Transcript"),
        "excerpt_markdown": clean_excerpt,
        "target_kc_id": str(target_kc_id or "").strip(),
        "material_id": clean_mid,
        "audio_timestamp_sec": ts_val,
        "locator_or_timestamp_sec": ts_val,
        "reading_collection_id": str(reading_collection_id or "").strip(),
        "content_workspace_id": str(content_workspace_id or "").strip(),
        "reading_workspace_id": reading_workspace_id,
        "fallback_quote": clean_excerpt[:200],
        "source_href": source_href,
        "mutates_verified_mastered": False,
        "mutates_fsrs": False,
        "metadata": {
            "source_href": source_href,
            "locator": locator,
            "formula_drafts": list(formula_drafts or []),
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
        },
    }
