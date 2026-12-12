"""Tier 1 on-demand offline neural TTS adapter (Kokoro-82M-v1.1-zh-ONNX, Apache-2.0).

Resource & 16GB RAM governance:
- Process singleton guarded by ``asyncio.Lock`` (strictly 1 concurrent ONNX inference).
- ``intra_op_num_threads = min(4, max(1, (os.cpu_count() or 4) // 2))``, ``inter_op_num_threads = 1``.
- Auto-unloads after 120s idle OR IMMEDIATELY when ``ResourceGuard`` transitions to
  ``PRESSURE`` / ``CRITICAL`` / ``SUSPENDED``.
- Emits canonical 24,000 Hz Mono 16-bit PCM WAV (``audio/wav``) without ``ffmpeg``.
"""

from __future__ import annotations

import asyncio
import gc
import io
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import wave

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

from deeptutor.runtime.resource_guard import NORMAL, get_resource_guard
from deeptutor.services.voice.base import BaseTTSAdapter, VoiceProviderError
from deeptutor.services.voice.config import TTSConfig
from deeptutor.services.voice.local_g2p import (
    chunk_phonemes_for_kokoro,
    text_to_kokoro_phonemes,
)
from deeptutor.services.voice.probes import is_local_onnx_runtime_available
from deeptutor.services.voice.local_packs import (
    DEFAULT_VOICE_PACK_ID,
    get_pack_spec,
    is_local_voice_pack_ready,
    pack_install_dir,
)

logger = logging.getLogger(__name__)

_IDLE_UNLOAD_SECONDS = 120.0


class _LocalOnnxRuntime:
    def __init__(self) -> None:
        self._thread_lock = threading.RLock()
        self._async_lock: asyncio.Lock | None = None
        self._session = None
        self._pack_id: str | None = None
        self._pack_dir: Path | None = None
        self._vocab: dict[str, int] = {}
        self._voices: dict[str, np.ndarray] = {}
        self._last_used: float = 0.0
        self._idle_timer: threading.Timer | None = None
        self._guard_registered = False

    def _ensure_guard_callback(self) -> None:
        if self._guard_registered:
            return
        try:
            get_resource_guard().add_transition_callback(self._on_resource_level_change)
            self._guard_registered = True
        except Exception:
            pass

    def _on_resource_level_change(self, level: str) -> None:
        if level != NORMAL:
            logger.info("ResourceGuard entered %s; unloading local ONNX TTS session.", level)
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
            if self._session is None:
                return
            if (time.monotonic() - self._last_used) >= _IDLE_UNLOAD_SECONDS - 1.0:
                self.unload()

    @property
    def is_loaded(self) -> bool:
        with self._thread_lock:
            return self._session is not None

    def unload(self) -> None:
        with self._thread_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
            was_loaded = self._session is not None
            self._session = None
            self._pack_id = None
            self._pack_dir = None
            self._vocab = {}
            self._voices.clear()
        if was_loaded:
            gc.collect()

    def _ensure_loaded_sync(self, pack_id: str) -> None:
        self._ensure_guard_callback()
        if not is_local_onnx_runtime_available():
            raise VoiceProviderError(
                "local_onnx_runtime_missing",
                public_message="Install the optional local voice runtime (onnxruntime) to use offline neural voices.",
            )
        if not is_local_voice_pack_ready(pack_id):
            raise VoiceProviderError(
                "local_voice_pack_not_installed",
                public_message="Download the offline Lucern voice pack in Settings > Voice first.",
            )
        pack_dir = pack_install_dir(pack_id)
        with self._thread_lock:
            if self._session is not None and self._pack_id == pack_id and self._pack_dir == pack_dir:
                self._last_used = time.monotonic()
                return
            self.unload()
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 4) // 2))
            opts.inter_op_num_threads = 1
            model_path = pack_dir / "onnx" / "model_quantized.onnx"
            tok_path = pack_dir / "tokenizer.json"
            tok = json.loads(tok_path.read_text(encoding="utf-8"))
            self._vocab = {
                str(k): int(v)
                for k, v in (tok.get("model", {}).get("vocab") or {}).items()
                if isinstance(v, int)
            }
            self._session = ort.InferenceSession(
                str(model_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self._pack_id = pack_id
            self._pack_dir = pack_dir
            self._last_used = time.monotonic()
            self._schedule_idle_unload()

    def _load_voice_embedding_sync(self, voice_id: str, lang: str) -> np.ndarray:
        assert self._pack_dir is not None and self._pack_id is not None
        spec = get_pack_spec(self._pack_id)
        voices_meta = {v["id"]: v["file"] for v in spec.get("voices") or []}
        if voice_id not in voices_meta:
            defaults = spec.get("default_voices") or {}
            lang_key = "en" if lang.startswith("en") else "zh"
            voice_id = str((defaults.get(lang_key) or {}).get("host") or "zf_001")
        if voice_id not in self._voices:
            rel = voices_meta.get(voice_id, "voices/zf_001.bin")
            import numpy as np

            arr = np.fromfile(str(self._pack_dir / rel), dtype=np.float32).reshape(-1, 1, 256)
            self._voices[voice_id] = arr
        return self._voices[voice_id]

    def _synthesize_sync(
        self,
        *,
        pack_id: str,
        text: str,
        voice_id: str,
        speed: float,
        language: str,
    ) -> bytes:
        self._ensure_loaded_sync(pack_id)
        import numpy as np

        with self._thread_lock:
            assert self._session is not None
            phonemes = text_to_kokoro_phonemes(text, language=language)
            chunks = chunk_phonemes_for_kokoro(phonemes, self._vocab, max_tokens=440)
            if not chunks:
                raise VoiceProviderError("Nothing speakable after phonemization.")
            voice_emb = self._load_voice_embedding_sync(voice_id, language)
            speed_arr = np.array([max(0.5, min(2.0, float(speed)))], dtype=np.float32)

            pcm_parts: list[np.ndarray] = []
            for token_ids in chunks:
                ids = np.array([[0, *token_ids, 0]], dtype=np.int64)
                style_idx = min(len(token_ids), voice_emb.shape[0] - 1)
                style = voice_emb[style_idx]
                outputs = self._session.run(
                    None,
                    {"input_ids": ids, "style": style, "speed": speed_arr},
                )
                wav = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
                pcm_parts.append(wav)
            self._last_used = time.monotonic()
            self._schedule_idle_unload()

        merged = np.concatenate(pcm_parts) if len(pcm_parts) > 1 else pcm_parts[0]
        clipped = np.clip(merged, -1.0, 1.0)
        pcm16 = (clipped * 32767.0).astype("<i2").tobytes()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm16)
        return buf.getvalue()

    async def synthesize(
        self,
        *,
        pack_id: str,
        text: str,
        voice_id: str,
        speed: float,
        language: str,
    ) -> bytes:
        if self._async_lock is None:
            self._async_lock = asyncio.Lock()
        async with self._async_lock:
            return await asyncio.to_thread(
                self._synthesize_sync,
                pack_id=pack_id,
                text=text,
                voice_id=voice_id,
                speed=speed,
                language=language,
            )


_RUNTIME = _LocalOnnxRuntime()


def unload_local_onnx_runtime() -> None:
    """Immediately unload the cached ONNX TTS session to reclaim ~800 MB RAM."""
    _RUNTIME.unload()


def is_local_onnx_session_loaded() -> bool:
    return _RUNTIME.is_loaded


def _infer_lang(text: str, hint: str | None) -> str:
    h = (hint or "").strip().lower()
    if h.startswith("zh") or h == "chinese":
        return "zh"
    if h.startswith("en") or h == "english":
        return "en"
    if re.search(r"[\u3400-\u9fff]", text or ""):
        return "zh"
    return "en"


class LocalOnnxTTSAdapter(BaseTTSAdapter):
    """Tier 1 offline neural TTS adapter (Kokoro-82M-v1.1-zh-ONNX)."""

    async def synthesize(self, text: str, config: TTSConfig) -> tuple[bytes, str]:
        if not text or not text.strip():
            raise VoiceProviderError("Nothing to speak.")
        pack_id = config.model if config.model and config.model != "local_onnx" else DEFAULT_VOICE_PACK_ID
        if pack_id not in {DEFAULT_VOICE_PACK_ID}:
            pack_id = DEFAULT_VOICE_PACK_ID
        lang = _infer_lang(text, config.language)
        speed = float(config.speed) if config.speed is not None else 1.0
        wav_bytes = await _RUNTIME.synthesize(
            pack_id=pack_id,
            text=text,
            voice_id=config.voice or "",
            speed=speed,
            language=lang,
        )
        return wav_bytes, "audio/wav"
