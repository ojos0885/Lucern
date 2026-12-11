"""Graded live ASR router + ResourceGuard-managed Whisper sidecar supervisor (ADR-VID-200 §2.3).

- Tier 1: Configured Cloud STT (`transcribe_audio_cues`, zero ffmpeg when receiving 16kHz PCM WAV).
- Tier 2: Isolated `whisper_sidecar_worker` subprocess (MIT `faster_whisper + ctranslate2`, pure
  `wave` + `numpy float32` zero `av`/zero `ffmpeg`, auto-exits after 120s idle, immediately
  terminated/killed on `ResourceGuard` CRITICAL/SUSPENDED).
- Injects workspace textbook outline + `symbol_glossary` hotwords (<=150 tokens) as `initial_prompt`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import uuid

from deeptutor.reading.media_assets import live_whisper_ready
from deeptutor.reading.video_subtitles import build_stt_initial_prompt
from deeptutor.utils.subprocess_env import build_sanitized_env

logger = logging.getLogger(__name__)


def _format_clock(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def build_workspace_hotword_prompt(
    *,
    reading_store: Any | None = None,
    catalog: Any | None = None,
    workspace_id: str = "",
    max_tokens: int = 150,
) -> str:
    """Collect textbook headings & symbol glossary entries from the linked workspace for STT prompting."""
    if not workspace_id or reading_store is None or catalog is None:
        return ""
    headings: list[str] = []
    glossary: list[dict[str, Any]] = []
    try:
        ws = catalog.get_workspace(workspace_id)
        mat_ids = list(getattr(ws, "material_ids", []) or []) if ws is not None else []
        for mid in mat_ids[:6]:
            try:
                manifest = reading_store.manifest(mid)
                if manifest.render_mode in {"video", "audio"}:
                    continue
                for item in reading_store.outline(mid)[:24]:
                    title = str(getattr(item, "title", "") or "").strip()
                    if title:
                        headings.append(title)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return build_stt_initial_prompt(
        symbol_glossary_entries=glossary,
        textbook_headings=headings,
        max_tokens=max_tokens,
    )


class WhisperSidecarSupervisor:
    """Lifecycle supervisor for the isolated `whisper_sidecar_worker` OS subprocess."""

    def __init__(self, *, idle_timeout_s: float = 120.0) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._last_used = 0.0
        self._idle_timeout_s = idle_timeout_s
        self._guard_registered = False

    def _register_guard(self) -> None:
        if self._guard_registered:
            return
        self._guard_registered = True
        try:
            from deeptutor.runtime.resource_guard import CRITICAL, SUSPENDED, get_resource_guard

            guard = get_resource_guard()
            add_cb = getattr(guard, "add_transition_callback", None) or getattr(
                guard, "register_callback", None
            )
            if callable(add_cb):
                add_cb(lambda level: self.shutdown() if level in {CRITICAL, SUSPENDED} else None)
        except Exception:  # noqa: BLE001
            pass

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def shutdown(self) -> bool:
        """Terminate (2s timeout -> kill) the worker subprocess to return 100% RAM to OS."""
        with self._lock:
            proc = self._proc
            self._proc = None
            self._last_used = 0.0
        if proc is None:
            return False
        if proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.write(json.dumps({"cmd": "shutdown"}) + "\n")
                    proc.stdin.flush()
            except Exception:  # noqa: BLE001
                pass
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:  # noqa: BLE001
                    pass
        return True

    def _ensure_started_locked(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        env = build_sanitized_env()
        env["PYTHONUTF8"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.Popen(
            [sys.executable, "-m", "deeptutor.video_learning.workbench.whisper_sidecar_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=env,
        )
        # Wait for ready handshake
        ready_line = proc.stdout.readline() if proc.stdout else ""
        if not ready_line:
            proc.kill()
            raise RuntimeError("whisper_sidecar_worker failed to start")
        self._proc = proc
        self._last_used = time.monotonic()
        return proc

    def transcribe_pcm_wav_sync(
        self,
        wav_bytes: bytes,
        *,
        language: str = "zh",
        initial_prompt: str = "",
    ) -> list[dict[str, Any]]:
        self._register_guard()
        try:
            from deeptutor.runtime.resource_guard import (
                CRITICAL,
                MemoryCriticalError,
                get_resource_guard,
            )

            if get_resource_guard().level == CRITICAL:
                self.shutdown()
                raise MemoryCriticalError("Local Whisper sidecar paused under CRITICAL memory pressure.")
        except ImportError:
            pass

        with self._lock:
            proc = self._ensure_started_locked()
            tmp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                    tmp_path = Path(tf.name)
                    tf.write(wav_bytes)
                req_id = uuid.uuid4().hex[:12]
                payload = {
                    "id": req_id,
                    "wav_path": str(tmp_path),
                    "language": language,
                    "initial_prompt": initial_prompt,
                }
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                proc.stdin.flush()
                raw = proc.stdout.readline()
                if not raw:
                    self._proc = None
                    raise RuntimeError("whisper_sidecar_worker exited unexpectedly")
                resp = json.loads(raw)
                self._last_used = time.monotonic()
                if not resp.get("ok"):
                    raise RuntimeError(str(resp.get("error") or "whisper_worker_error"))
                return list(resp.get("segments") or [])
            finally:
                if tmp_path is not None:
                    tmp_path.unlink(missing_ok=True)


_WHISPER_SIDECAR = WhisperSidecarSupervisor()


def get_whisper_sidecar() -> WhisperSidecarSupervisor:
    return _WHISPER_SIDECAR


async def transcribe_wav_bytes(
    audio_bytes: bytes,
    *,
    filename: str = "lecture_chunk.wav",
    content_type: str = "audio/wav",
    start_seconds: float = 0.0,
    language: str = "zh",
    initial_prompt: str = "",
) -> dict[str, Any]:
    """Route binary PCM WAV (or compatible audio) through Cloud STT -> isolated Whisper sidecar."""
    zh = (language or "zh").lower().startswith("zh")
    if not audio_bytes:
        return {"ok": False, "engine": "empty", "text": "", "segments": [], "message": "Empty audio."}

    base_offset = max(0.0, float(start_seconds or 0.0))
    stt_lang = "zh" if zh else "en"

    # Tier 1: Cloud STT (remains available even under CRITICAL local RAM pressure)
    try:
        from deeptutor.services.voice import transcribe_audio_cues

        cues = await asyncio.wait_for(
            transcribe_audio_cues(
                audio_bytes,
                filename=filename,
                content_type=content_type,
                language=stt_lang,
            ),
            timeout=25.0,
        )
        segments: list[dict[str, Any]] = []
        for cue in cues or []:
            txt = str(getattr(cue, "text", "") or "").strip()
            if not txt:
                continue
            s_val = base_offset + float(getattr(cue, "start_seconds", 0.0) or 0.0)
            e_raw = getattr(cue, "end_seconds", None)
            e_val = base_offset + float(e_raw) if e_raw is not None else s_val + 4.0
            segments.append(
                {
                    "start": round(s_val, 2),
                    "end": round(max(s_val + 0.5, e_val), 2),
                    "start_ms": int(round(s_val * 1000)),
                    "end_ms": int(round(max(s_val + 0.5, e_val) * 1000)),
                    "clock": _format_clock(s_val),
                    "text": txt,
                    "source": "live_asr",
                }
            )
        joined = " ".join(s["text"] for s in segments).strip()
        if joined:
            return {"ok": True, "engine": "configured_stt", "text": joined, "segments": segments, "message": ""}
    except Exception as exc:  # noqa: BLE001
        logger.debug("Cloud STT unavailable for binary WAV chunk: %s", exc)

    # Tier 2: Isolated whisper_sidecar_worker subprocess (zero av/ffmpeg, ResourceGuard gated)
    if live_whisper_ready():
        try:
            raw_segs = await asyncio.to_thread(
                _WHISPER_SIDECAR.transcribe_pcm_wav_sync,
                audio_bytes,
                language=stt_lang,
                initial_prompt=initial_prompt,
            )
            segments = []
            for seg in raw_segs:
                txt = str(seg.get("text") or "").strip()
                if not txt:
                    continue
                s_val = base_offset + float(seg.get("start") or 0.0)
                e_val = base_offset + float(seg.get("end") or (s_val - base_offset + 3.0))
                segments.append(
                    {
                        "start": round(s_val, 2),
                        "end": round(max(s_val + 0.5, e_val), 2),
                        "start_ms": int(round(s_val * 1000)),
                        "end_ms": int(round(max(s_val + 0.5, e_val) * 1000)),
                        "clock": _format_clock(s_val),
                        "text": txt,
                        "source": "local_whisper",
                    }
                )
            joined = " ".join(s["text"] for s in segments).strip()
            return {
                "ok": bool(joined),
                "engine": "whisper_sidecar_worker",
                "text": joined,
                "segments": segments,
                "message": "",
            }
        except Exception as exc:  # noqa: BLE001
            if getattr(exc, "code", "") == "memory_critical":
                raise
            logger.debug("Isolated whisper_sidecar_worker failed: %s", exc)

    return {
        "ok": False,
        "engine": "unconfigured",
        "text": "",
        "segments": [],
        "message": (
            "未配置语音转写服务（STT）或本地离线 Whisper 组件，请前往「设置 → 语音」配置，或直接导入 SRT/VTT 字幕。"
            if zh
            else "No STT service or local Whisper runtime configured. Configure Speech-to-Text in Settings -> Voice or import SRT/VTT subtitles."
        ),
    }
