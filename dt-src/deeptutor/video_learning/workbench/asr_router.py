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
import queue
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

    def __init__(
        self,
        *,
        idle_timeout_s: float = 120.0,
        ready_timeout_s: float = 15.0,
        request_timeout_s: float = 90.0,
    ) -> None:
        # Single inference slot. Shutdown only takes the short-lived state lock.
        self._slot = threading.Lock()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._generation = 0
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._idle: threading.Timer | None = None
        self._wav: Path | None = None
        self._ready_timeout_s = ready_timeout_s
        self._request_timeout_s = request_timeout_s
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
        return self._stop()

    def _stop(self, generation: int | None = None, timer: threading.Timer | None = None) -> bool:
        with self._lock:
            if generation is not None and generation != self._generation:
                return False
            if timer is not None and timer is not self._idle:
                return False
            proc = self._proc
            if proc is None:
                return False
            self._proc = None
            self._generation += 1
            if self._idle:
                self._idle.cancel()
                self._idle = None
            wav, self._wav = self._wav, None
            self._lines.put(None)
        # Never write shutdown into a potentially stalled pipe.
        try:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=1.0)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                logger.warning("Whisper worker did not exit after kill")
        finally:
            if wav is not None:
                self._discard_wav(wav)
        return True

    @staticmethod
    def _discard_wav(wav: Path) -> None:
        # A Windows reader may still be releasing its handle. Never wait under
        # the state lock or replace the request error with a cleanup failure.
        for delay in (0.01, 0.04, 0.1, 0):
            try:
                wav.unlink(missing_ok=True)
                return
            except OSError as exc:
                if not delay or not isinstance(exc, PermissionError):
                    logger.warning(
                        "Could not remove temporary Whisper audio (%s)", type(exc).__name__
                    )
                    return
            time.sleep(delay)

    @staticmethod
    def _pump(proc: subprocess.Popen[str], lines: queue.Queue[str | None]) -> None:
        stream = proc.stdout
        try:
            if stream:
                while line := stream.readline():
                    lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            lines.put(None)
            if stream and hasattr(stream, "close"):
                stream.close()
            if proc.stdin and hasattr(proc.stdin, "close"):
                proc.stdin.close()

    def _receive(
        self, generation: int, lines: queue.Queue[str | None], timeout: float
    ) -> dict[str, Any]:
        try:
            raw = lines.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError("Whisper worker response timed out") from exc
        with self._lock:
            if generation != self._generation or not raw:
                raise RuntimeError("Whisper worker stopped")
        response = json.loads(raw)
        if not isinstance(response, dict):
            raise RuntimeError("Invalid Whisper worker response")
        return response

    def _acquire(self) -> tuple[subprocess.Popen[str], int, queue.Queue[str | None], bool]:
        with self._lock:
            if self._idle:
                self._idle.cancel()
                self._idle = None
            if self._proc is not None and self._proc.poll() is None:
                return self._proc, self._generation, self._lines, False
            env = build_sanitized_env()
            env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.Popen(
                [sys.executable, "-m", "deeptutor.video_learning.workbench.whisper_sidecar_worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                env=env,
            )
            self._generation += 1
            self._proc = proc
            self._lines = queue.Queue()
            threading.Thread(
                target=self._pump,
                args=(proc, self._lines),
                name="whisper-stdout",
                daemon=True,
            ).start()
            return proc, self._generation, self._lines, True

    def _check_pressure(self) -> None:
        try:
            from deeptutor.runtime.resource_guard import (
                CRITICAL,
                SUSPENDED,
                MemoryCriticalError,
                get_resource_guard,
            )

            if get_resource_guard().level in {CRITICAL, SUSPENDED}:
                self.shutdown()
                raise MemoryCriticalError(
                    "Local Whisper sidecar paused under CRITICAL memory pressure."
                )
        except ImportError:
            pass

    def transcribe_pcm_wav_sync(
        self,
        wav_bytes: bytes,
        *,
        language: str = "zh",
        initial_prompt: str = "",
    ) -> list[dict[str, Any]]:
        self._register_guard()
        with self._slot:
            self._check_pressure()
            proc, generation, lines, started = self._acquire()
            tmp_path: Path | None = None
            try:
                if started:
                    ready = self._receive(generation, lines, self._ready_timeout_s)
                    if ready.get("ready") is not True or (
                        "pid" in ready and ready["pid"] != getattr(proc, "pid", None)
                    ):
                        raise RuntimeError("Invalid Whisper ready handshake")
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                    tmp_path = Path(tf.name)
                    tf.write(wav_bytes)
                with self._lock:
                    if generation != self._generation:
                        raise RuntimeError("Whisper worker stopped")
                    # Hand cleanup to _stop until we claim the completed request.
                    self._wav, tmp_path = tmp_path, None
                req_id = uuid.uuid4().hex
                payload = {
                    "id": req_id,
                    "wav_path": tf.name,
                    "language": language,
                    "initial_prompt": initial_prompt,
                }
                assert proc.stdin is not None
                proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                proc.stdin.flush()
                resp = self._receive(generation, lines, self._request_timeout_s)
                if resp.get("id") != req_id:
                    raise RuntimeError("Whisper worker response ID mismatch")
                if resp.get("ok") is not True or not isinstance(resp.get("segments"), list):
                    raise RuntimeError("Whisper worker failed to transcribe")
                with self._lock:
                    if generation != self._generation:
                        raise RuntimeError("Whisper worker stopped")
                    tmp_path, self._wav = self._wav, None
                    timer = threading.Timer(
                        self._idle_timeout_s, lambda: self._stop(generation, timer)
                    )
                    timer.daemon = True
                    self._idle = timer
                    timer.start()
                return resp["segments"]
            except Exception:
                self._stop(generation)
                raise
            finally:
                if tmp_path is not None:
                    self._discard_wav(tmp_path)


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
        return {
            "ok": False,
            "engine": "empty",
            "text": "",
            "segments": [],
            "message": "Empty audio.",
        }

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
            return {
                "ok": True,
                "engine": "configured_stt",
                "text": joined,
                "segments": segments,
                "message": "",
            }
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
