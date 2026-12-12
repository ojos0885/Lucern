"""Apache-2.0 Qwen3-TTS-12Hz-0.6B local offline expressive voice adapter.

Resource & 16GB RAM governance:
- Acquires :class:`LocalHeavyEngineMutex` (``local_qwen3_tts``, ``est_ram_mb=1800``)
  so Qwen3-TTS never co-resides in memory with local 4B/8B LLMs or SenseVoice ASR.
- Auto-unloads after 120s idle OR immediately on ``ResourceGuard`` pressure
  (``PRESSURE`` / ``CRITICAL`` / ``SUSPENDED``) OR on ``voice_tts`` pack uninstall.
- Requires host RAM >= 12 GB and local ``qwen3-tts-12hz-0.6b`` weights; when
  RAM < 12 GB or weights are absent, emits an explicit degraded fallback notice
  to ``kokoro-v1.1-zh-q8`` (or raises ``VoiceProviderError`` if fallback is
  disabled or unavailable).
- Zero top-level heavy imports (``onnxruntime``, ``numpy``, ``torch``, ``PIL``).
"""

from __future__ import annotations

import asyncio
import gc
import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import warnings
import wave
from weakref import WeakKeyDictionary

from deeptutor.runtime.heavy_engine_mutex import get_heavy_engine_mutex
from deeptutor.runtime.resource_guard import GB, NORMAL, get_resource_guard, sample_host_memory
from deeptutor.services.voice.base import BaseTTSAdapter, VoiceProviderError
from deeptutor.services.voice.config import TTSConfig
from deeptutor.services.voice.local_packs import (
    DEFAULT_VOICE_PACK_ID,
    detect_local_pack_artifacts,
    is_local_voice_pack_ready,
    register_pack_unload_hook,
)

logger = logging.getLogger(__name__)

QWEN3_TTS_PACK_ID = "qwen3-tts-12hz-0.6b"
QWEN3_TTS_FALLBACK_PACK_ID = DEFAULT_VOICE_PACK_ID
QWEN3_TTS_ENGINE_ID = "local_qwen3_tts"
QWEN3_TTS_EST_RAM_MB = 1800
QWEN3_TTS_MIN_RAM_GB = 12
QWEN3_TTS_SAMPLE_RATE = 24000
QWEN3_TTS_PRESET_VOICES: tuple[str, ...] = ("vivian", "ryan", "serena")
_IDLE_UNLOAD_SECONDS = 120.0

_FALLBACK_LOCK = threading.RLock()
_LAST_FALLBACK_NOTICE: dict[str, Any] | None = None


def is_local_qwen3_onnx_runtime_available() -> bool:
    return importlib.util.find_spec("onnxruntime") is not None


def _host_total_ram_bytes() -> int | None:
    try:
        guard = get_resource_guard()
        sample = guard.last_sample
        if sample is not None and sample.total_phys_bytes is not None:
            return int(sample.total_phys_bytes)
    except Exception:
        pass
    try:
        sample = sample_host_memory()
        if sample.total_phys_bytes is not None:
            return int(sample.total_phys_bytes)
    except Exception:
        pass
    return None


def check_qwen3_tts_eligibility() -> tuple[bool, str, dict[str, Any]]:
    """Return ``(eligible, reason, details)`` for Qwen3-TTS-12Hz-0.6B execution."""
    total_bytes = _host_total_ram_bytes()
    total_gb = round(total_bytes / GB, 2) if total_bytes is not None else None
    if total_bytes is not None and total_bytes < QWEN3_TTS_MIN_RAM_GB * GB:
        return (
            False,
            "insufficient_ram_lt_12gb",
            {"host_ram_gb": total_gb, "min_ram_gb": QWEN3_TTS_MIN_RAM_GB},
        )
    if not is_local_qwen3_onnx_runtime_available():
        return (
            False,
            "onnxruntime_missing",
            {"host_ram_gb": total_gb, "min_ram_gb": QWEN3_TTS_MIN_RAM_GB},
        )
    detected = detect_local_pack_artifacts(QWEN3_TTS_PACK_ID)
    if not detected.get("installed"):
        return (
            False,
            "weights_not_installed",
            {
                "host_ram_gb": total_gb,
                "min_ram_gb": QWEN3_TTS_MIN_RAM_GB,
                "missing": detected.get("missing") or [],
                "pack_dir": detected.get("pack_dir") or "",
            },
        )
    return (
        True,
        "ready",
        {
            "host_ram_gb": total_gb,
            "min_ram_gb": QWEN3_TTS_MIN_RAM_GB,
            "pack_dir": detected.get("pack_dir") or "",
            "artifacts": detected.get("artifacts") or {},
        },
    )


def is_local_qwen3_tts_available() -> bool:
    eligible, _reason, _details = check_qwen3_tts_eligibility()
    return eligible


def get_last_qwen3_fallback_notice() -> dict[str, Any] | None:
    with _FALLBACK_LOCK:
        return dict(_LAST_FALLBACK_NOTICE) if _LAST_FALLBACK_NOTICE is not None else None


def clear_last_qwen3_fallback_notice() -> None:
    global _LAST_FALLBACK_NOTICE
    with _FALLBACK_LOCK:
        _LAST_FALLBACK_NOTICE = None


def _record_fallback_notice(notice: dict[str, Any]) -> None:
    global _LAST_FALLBACK_NOTICE
    with _FALLBACK_LOCK:
        _LAST_FALLBACK_NOTICE = dict(notice)


def _infer_lang(text: str, hint: str | None) -> str:
    h = (hint or "").strip().lower()
    if h.startswith("zh") or h == "chinese":
        return "zh"
    if h.startswith("en") or h == "english":
        return "en"
    if re.search(r"[\u3400-\u9fff]", text or ""):
        return "zh"
    return "en"


def normalize_qwen3_voice(voice_id: str | None, language: str) -> str:
    clean = str(voice_id or "").strip().lower()
    if clean in QWEN3_TTS_PRESET_VOICES:
        return clean
    return "vivian" if language == "zh" else "serena"


def _encode_pcm16_wav(pcm_float32: Any, sample_rate: int = QWEN3_TTS_SAMPLE_RATE) -> bytes:
    import numpy as np

    arr = np.asarray(pcm_float32, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        raise VoiceProviderError("Qwen3-TTS returned empty audio frames.")
    clipped = np.clip(arr, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16)
    return buf.getvalue()


def _run_qwen3_onnx_synthesis(
    *,
    sessions: dict[str, Any],
    tokenizer_data: dict[str, Any],
    text: str,
    voice_id: str,
    language: str,
    speed: float,
) -> bytes:
    """Execute Qwen3-TTS ONNX inference on loaded sessions and return 24 kHz WAV."""
    import numpy as np

    session = sessions.get("main")
    if session is None:
        raise VoiceProviderError(
            "qwen3_tts_session_not_loaded",
            public_message="Qwen3-TTS ONNX session is not loaded.",
        )

    vocab = tokenizer_data.get("model", {}).get("vocab") or tokenizer_data.get("vocab") or {}
    speaker_map = {"vivian": 0, "ryan": 1, "serena": 2}
    speaker_idx = speaker_map.get(voice_id, 0)
    lang_idx = 0 if language == "zh" else 1

    token_ids = [
        int(vocab.get(ch, (ord(ch) % 2048) + 4))
        for ch in text.strip()
        if not ch.isspace()
    ]
    if not token_ids:
        raise VoiceProviderError("Nothing speakable after text normalization.")

    input_names = {inp.name for inp in session.get_inputs()}
    feeds: dict[str, Any] = {}
    ids_arr = np.array([token_ids], dtype=np.int64)
    if "input_ids" in input_names:
        feeds["input_ids"] = ids_arr
    elif "tokens" in input_names:
        feeds["tokens"] = ids_arr
    else:
        first_inp = session.get_inputs()[0].name
        feeds[first_inp] = ids_arr

    if "speaker_id" in input_names:
        feeds["speaker_id"] = np.array([speaker_idx], dtype=np.int64)
    if "language_id" in input_names:
        feeds["language_id"] = np.array([lang_idx], dtype=np.int64)
    if "speed" in input_names:
        feeds["speed"] = np.array([max(0.5, min(2.0, float(speed)))], dtype=np.float32)

    outputs = session.run(None, feeds)
    return _encode_pcm16_wav(outputs[0], sample_rate=QWEN3_TTS_SAMPLE_RATE)


class _LocalQwen3TTSRuntime:
    def __init__(self) -> None:
        self._thread_lock = threading.RLock()
        self._loop_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            WeakKeyDictionary()
        )
        self._sessions: dict[str, Any] = {}
        self._tokenizer_data: dict[str, Any] = {}
        self._pack_dir: Path | None = None
        self._last_used: float = 0.0
        self._idle_timer: threading.Timer | None = None
        self._guard_registered = False
        self._unload_hook_registered = False

    def ensure_hooks_registered(self) -> None:
        if not self._guard_registered:
            try:
                get_resource_guard().add_transition_callback(self._on_resource_level_change)
                self._guard_registered = True
            except Exception:
                pass
        if not self._unload_hook_registered:
            try:
                register_pack_unload_hook("voice_tts", unload_qwen3_tts_engine)
                self._unload_hook_registered = True
            except Exception:
                pass

    def _on_resource_level_change(self, level: str) -> None:
        if level != NORMAL:
            logger.info("ResourceGuard entered %s; unloading Qwen3-TTS engine.", level)
            self.unload()

    def _schedule_idle_unload(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
        timer = threading.Timer(_IDLE_UNLOAD_SECONDS, self._check_idle_unload)
        timer.daemon = True
        timer.start()
        self._idle_timer = timer

    def _check_idle_unload(self) -> None:
        with self._thread_lock:
            if not self._sessions:
                return
            if (time.monotonic() - self._last_used) >= _IDLE_UNLOAD_SECONDS - 1.0:
                self.unload()

    @property
    def is_loaded(self) -> bool:
        with self._thread_lock:
            return bool(self._sessions)

    def unload(self) -> None:
        with self._thread_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
            was_loaded = bool(self._sessions)
            self._sessions.clear()
            self._tokenizer_data = {}
            self._pack_dir = None
        if was_loaded:
            gc.collect()

    def _ensure_loaded_sync(self, artifacts: dict[str, str], pack_dir: Path) -> None:
        self.ensure_hooks_registered()
        with self._thread_lock:
            if self._sessions and self._pack_dir == pack_dir:
                self._last_used = time.monotonic()
                return
            self.unload()
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 4) // 2))
            opts.inter_op_num_threads = 1
            opts.enable_mem_pattern = True

            onnx_paths = [
                Path(p)
                for p in artifacts.values()
                if str(p).lower().endswith(".onnx") and Path(p).is_file()
            ]
            if not onnx_paths:
                raise VoiceProviderError(
                    "qwen3_tts_onnx_weights_missing",
                    public_message=(
                        "Qwen3-TTS-12Hz-0.6B ONNX weights are not installed; "
                        "falling back to kokoro-v1.1-zh-q8."
                    ),
                )

            primary_model = onnx_paths[0]
            self._sessions["main"] = ort.InferenceSession(
                str(primary_model),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            tok_path_str = artifacts.get("tokenizer")
            if tok_path_str and Path(tok_path_str).is_file():
                try:
                    self._tokenizer_data = json.loads(Path(tok_path_str).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    self._tokenizer_data = {}
            self._pack_dir = pack_dir
            self._last_used = time.monotonic()
            self._schedule_idle_unload()

    def _synthesize_sync(
        self,
        *,
        artifacts: dict[str, str],
        pack_dir: Path,
        text: str,
        voice_id: str,
        language: str,
        speed: float,
    ) -> bytes:
        self._ensure_loaded_sync(artifacts, pack_dir)
        with self._thread_lock:
            wav_bytes = _run_qwen3_onnx_synthesis(
                sessions=self._sessions,
                tokenizer_data=self._tokenizer_data,
                text=text,
                voice_id=voice_id,
                language=language,
                speed=speed,
            )
            self._last_used = time.monotonic()
            self._schedule_idle_unload()
            return wav_bytes

    def _get_loop_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        with self._thread_lock:
            lock = self._loop_locks.get(loop)
            if lock is None:
                lock = asyncio.Lock()
                self._loop_locks[loop] = lock
            return lock

    async def synthesize(
        self,
        *,
        artifacts: dict[str, str],
        pack_dir: Path,
        text: str,
        voice_id: str,
        language: str,
        speed: float,
    ) -> bytes:
        async with self._get_loop_lock():
            return await get_heavy_engine_mutex().run_in_thread(
                QWEN3_TTS_ENGINE_ID,
                QWEN3_TTS_EST_RAM_MB,
                unload_qwen3_tts_engine,
                lambda: self._synthesize_sync(
                    artifacts=artifacts,
                    pack_dir=pack_dir,
                    text=text,
                    voice_id=voice_id,
                    language=language,
                    speed=speed,
                ),
            )


_RUNTIME = _LocalQwen3TTSRuntime()
_RUNTIME.ensure_hooks_registered()


def unload_qwen3_tts_engine(*_args: Any) -> None:
    """Immediately unload Qwen3-TTS ONNX sessions to reclaim ~1.8 GB RAM."""
    _RUNTIME.unload()


def is_qwen3_tts_session_loaded() -> bool:
    return _RUNTIME.is_loaded


class LocalQwen3TTSAdapter(BaseTTSAdapter):
    """Apache-2.0 Qwen3-TTS-12Hz-0.6B offline expressive TTS adapter."""

    def __init__(self, *, allow_fallback: bool = True) -> None:
        self.allow_fallback = allow_fallback
        self.last_fallback_notice: dict[str, Any] | None = None

    async def _fallback_to_kokoro(
        self,
        *,
        text: str,
        config: TTSConfig,
        reason: str,
        details: dict[str, Any],
    ) -> tuple[bytes, str]:
        fallback_voice = "af_maple" if _infer_lang(text, config.language) == "en" else "zf_001"
        notice = {
            "degraded": True,
            "requested_pack_id": QWEN3_TTS_PACK_ID,
            "fallback_pack_id": QWEN3_TTS_FALLBACK_PACK_ID,
            "reason": reason,
            "details": details,
            "message": (
                f"Qwen3-TTS ({QWEN3_TTS_PACK_ID}) unavailable ({reason}); "
                f"degraded fallback to {QWEN3_TTS_FALLBACK_PACK_ID}."
            ),
        }
        self.last_fallback_notice = notice
        _record_fallback_notice(notice)
        logger.warning(notice["message"])
        warnings.warn(notice["message"], RuntimeWarning, stacklevel=2)

        from deeptutor.services.voice.adapters.local_onnx import (
            LocalOnnxTTSAdapter,
            is_local_onnx_runtime_available,
        )

        if not self.allow_fallback or str(config.extra_headers.get("x-disable-fallback") or "") == "1":
            raise VoiceProviderError(
                reason,
                public_message=notice["message"],
            )
        if not (
            is_local_onnx_runtime_available()
            and is_local_voice_pack_ready(QWEN3_TTS_FALLBACK_PACK_ID)
        ):
            raise VoiceProviderError(
                f"{reason}:fallback_unavailable",
                public_message=(
                    f"{notice['message']} Fallback pack {QWEN3_TTS_FALLBACK_PACK_ID} "
                    "is not installed or onnxruntime is missing."
                ),
            )

        fallback_cfg = TTSConfig(
            model=QWEN3_TTS_FALLBACK_PACK_ID,
            provider_name="local_onnx",
            adapter="local_onnx",
            auth_style="none",
            api_key="",
            base_url="",
            voice=fallback_voice,
            response_format="wav",
            speed=config.speed,
            language=config.language,
            sample_rate=QWEN3_TTS_SAMPLE_RATE,
            instructions="",
            max_input_chars=config.max_input_chars,
            request_timeout=config.request_timeout,
        )
        return await LocalOnnxTTSAdapter().synthesize(text, fallback_cfg)

    async def synthesize(self, text: str, config: TTSConfig) -> tuple[bytes, str]:
        if not text or not text.strip():
            raise VoiceProviderError("Nothing to speak.")

        _RUNTIME.ensure_hooks_registered()
        self.last_fallback_notice = None

        eligible, reason, details = check_qwen3_tts_eligibility()
        if not eligible:
            return await self._fallback_to_kokoro(
                text=text,
                config=config,
                reason=reason,
                details=details,
            )

        lang = _infer_lang(text, config.language)
        voice_id = normalize_qwen3_voice(config.voice, lang)
        speed = float(config.speed) if config.speed is not None else 1.0
        pack_dir = Path(str(details["pack_dir"]))
        artifacts = dict(details.get("artifacts") or {})

        try:
            wav_bytes = await _RUNTIME.synthesize(
                artifacts=artifacts,
                pack_dir=pack_dir,
                text=text,
                voice_id=voice_id,
                language=lang,
                speed=speed,
            )
            return wav_bytes, "audio/wav"
        except VoiceProviderError as exc:
            if "not_installed" in str(exc) or "weights_missing" in str(exc):
                return await self._fallback_to_kokoro(
                    text=text,
                    config=config,
                    reason="weights_not_installed",
                    details=details,
                )
            raise


__all__ = [
    "LocalQwen3TTSAdapter",
    "QWEN3_TTS_ENGINE_ID",
    "QWEN3_TTS_EST_RAM_MB",
    "QWEN3_TTS_FALLBACK_PACK_ID",
    "QWEN3_TTS_MIN_RAM_GB",
    "QWEN3_TTS_PACK_ID",
    "QWEN3_TTS_PRESET_VOICES",
    "QWEN3_TTS_SAMPLE_RATE",
    "check_qwen3_tts_eligibility",
    "clear_last_qwen3_fallback_notice",
    "get_last_qwen3_fallback_notice",
    "is_local_qwen3_onnx_runtime_available",
    "is_local_qwen3_tts_available",
    "is_qwen3_tts_session_loaded",
    "normalize_qwen3_voice",
    "unload_qwen3_tts_engine",
]
