"""Headless bounded-memory offline lecture ASR worker (SenseVoice INT8 + Silero VAD v5 ONNX).

Can be executed directly as ``python -m deeptutor.reading.asr_onnx_worker`` or
invoked programmatically via :func:`run_asr_streaming_job`.

Design invariants:
- Strictly headless: zero imports of ``fastapi``, ``starlette``, ``deeptutor.api``,
  or ``electron``.
- Pure ONNX Runtime CPU inference (no third-party C++ ASR wrappers).
- Zero top-level heavy imports (``onnxruntime``, ``numpy``, ``PIL``, ``torch``,
  ``sympy``, ``mpmath``, ``pypdfium2``, ``jsonschema``).
- 3-tier 120s streaming decode (NEVER whole-file ``normalize_wav``):
  - L1: stdlib ``wave`` chunked reader (120s windows)
  - L2: ``ffmpeg -i <path> -f s16le -ac 1 -ar 16000 pipe:1`` streaming pipe
  - L3: pre-decoded WebCodecs 16 kHz mono PCM16 chunk files (``audio_chunks/``)
- Acquires :class:`LocalHeavyEngineMutex` (``local_asr_sensevoice``,
  ``est_ram_mb=450``) and registers ``asr_lecture`` pack unload hook +
  ``ResourceGuard`` pressure eviction.
- Atomic ``asr_checkpoint.jsonl`` per 120s window for crash-safe resume.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Callable, Iterator, Sequence
import gc
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Protocol
import wave

from deeptutor.reading.spoken_math_normalizer import normalize_lecture_segment
from deeptutor.runtime.heavy_engine_mutex import get_heavy_engine_mutex
from deeptutor.runtime.resource_guard import NORMAL, get_resource_guard
from deeptutor.services.voice.local_packs import (
    detect_local_pack_artifacts,
    get_pack_spec,
    register_pack_unload_hook,
)
from deeptutor.utils.subprocess_env import build_sanitized_env

logger = logging.getLogger(__name__)

ASR_PACK_ID = "sensevoice-small-int8-onnx"
ASR_ENGINE_ID = "local_asr_sensevoice"
ASR_EST_RAM_MB = 450
TARGET_SAMPLE_RATE = 16000
WINDOW_SECONDS = 120
WINDOW_PCM16_BYTES = WINDOW_SECONDS * TARGET_SAMPLE_RATE * 2  # 3,840,000 bytes (~3.66 MiB)
MAX_LECTURE_SECONDS = 4 * 3600
CHECKPOINT_FILENAME = "asr_checkpoint.jsonl"

_SENSEVOICE_TAG_RE = re.compile(r"<\|[^|>]+\|>")


class AsrInferenceBackend(Protocol):
    """Mockable VAD + ASR inference backend contract for 120s streaming windows."""

    def detect_speech_spans(
        self,
        pcm_float32: Any,
        *,
        sample_rate: int = TARGET_SAMPLE_RATE,
    ) -> list[tuple[float, float]]: ...

    def transcribe_span(
        self,
        pcm_float32: Any,
        *,
        sample_rate: int = TARGET_SAMPLE_RATE,
        language: str = "auto",
    ) -> dict[str, Any]: ...

    def unload(self) -> None: ...


_RUNTIME_LOCK = threading.RLock()
_ACTIVE_BACKEND: AsrInferenceBackend | None = None
_HOOKS_REGISTERED = False


def _ensure_hooks_registered() -> None:
    global _HOOKS_REGISTERED
    with _RUNTIME_LOCK:
        if _HOOKS_REGISTERED:
            return
        try:
            get_resource_guard().add_transition_callback(_on_resource_level_change)
        except Exception:
            pass
        try:
            register_pack_unload_hook("asr_lecture", unload_asr_onnx_engine)
        except Exception:
            pass
        _HOOKS_REGISTERED = True


def _on_resource_level_change(level: str) -> None:
    if level != NORMAL:
        logger.info("ResourceGuard entered %s; unloading local ASR ONNX backend.", level)
        unload_asr_onnx_engine()


def unload_asr_onnx_engine(*_args: Any) -> None:
    """Unload any cached SenseVoice/Silero ONNX sessions to stay <= 450 MB."""
    global _ACTIVE_BACKEND
    with _RUNTIME_LOCK:
        backend = _ACTIVE_BACKEND
        _ACTIVE_BACKEND = None
    if backend is not None:
        try:
            backend.unload()
        except Exception:
            pass
        gc.collect()


def is_asr_onnx_session_loaded() -> bool:
    with _RUNTIME_LOCK:
        return _ACTIVE_BACKEND is not None


def _resample_mono_pcm16_to_float32(
    pcm_bytes: bytes,
    *,
    src_rate: int,
    channels: int,
    sampwidth: int = 2,
    target_rate: int = TARGET_SAMPLE_RATE,
) -> Any:
    """Convert a bounded PCM chunk to mono 16 kHz float32 in [-1.0, 1.0]."""
    import numpy as np

    if not pcm_bytes:
        return np.zeros((0,), dtype=np.float32)

    if sampwidth == 2:
        arr = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 1:
        arr = (np.frombuffer(pcm_bytes, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 4:
        arr = np.frombuffer(pcm_bytes, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported PCM sample width: {sampwidth}")

    if channels > 1:
        usable = (arr.size // channels) * channels
        arr = arr[:usable].reshape(-1, channels).mean(axis=1)

    if src_rate != target_rate and arr.size > 1:
        new_len = max(1, int(round(arr.size * float(target_rate) / float(src_rate))))
        x_old = np.linspace(0.0, 1.0, num=arr.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        arr = np.interp(x_new, x_old, arr).astype(np.float32)

    return np.asarray(arr, dtype=np.float32)


def stream_decode_wav_windows(
    audio_path: Path,
    *,
    window_seconds: int = WINDOW_SECONDS,
    cancel_check: Callable[[], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """L1 streaming decode: stdlib ``wave`` in bounded ``window_seconds`` slices."""
    with wave.open(str(audio_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        if channels < 1 or framerate <= 0 or sampwidth not in {1, 2, 4}:
            raise ValueError("Unsupported WAV stream parameters")
        frames_per_window = max(1, int(window_seconds * framerate))
        window_idx = 0
        offset_sec = 0.0
        while True:
            if cancel_check is not None:
                cancel_check()
            raw_frames = wf.readframes(frames_per_window)
            if not raw_frames:
                break
            frame_count = len(raw_frames) // (channels * sampwidth)
            if frame_count <= 0:
                break
            dur_sec = frame_count / float(framerate)
            if offset_sec + dur_sec > MAX_LECTURE_SECONDS + 1.0:
                raise RuntimeError("video_duration_limit")
            samples = _resample_mono_pcm16_to_float32(
                raw_frames,
                src_rate=framerate,
                channels=channels,
                sampwidth=sampwidth,
                target_rate=TARGET_SAMPLE_RATE,
            )
            yield {
                "window_index": window_idx,
                "start_sec": round(offset_sec, 3),
                "end_sec": round(offset_sec + dur_sec, 3),
                "samples": samples,
                "tier": "L1_wave",
            }
            window_idx += 1
            offset_sec += dur_sec


def stream_decode_ffmpeg_windows(
    audio_path: Path,
    *,
    window_seconds: int = WINDOW_SECONDS,
    cancel_check: Callable[[], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """L2 streaming decode: ``ffmpeg -i <path> -f s16le -ac 1 -ar 16000 pipe:1``."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg_not_found")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(audio_path),
        "-vn",
        "-f",
        "s16le",
        "-ac",
        "1",
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "pipe:1",
    ]
    window_bytes = max(32000, int(window_seconds) * TARGET_SAMPLE_RATE * 2)
    proc = subprocess.Popen(  # nosec B607 - fixed argv, no shell, sanitized env
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=build_sanitized_env(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert proc.stdout is not None
    window_idx = 0
    offset_sec = 0.0
    try:
        while True:
            if cancel_check is not None:
                cancel_check()
            buf = bytearray()
            while len(buf) < window_bytes:
                chunk = proc.stdout.read(min(262_144, window_bytes - len(buf)))
                if not chunk:
                    break
                buf.extend(chunk)
            if not buf:
                break
            even_len = (len(buf) // 2) * 2
            if even_len <= 0:
                break
            pcm_bytes = bytes(buf[:even_len])
            dur_sec = (even_len // 2) / float(TARGET_SAMPLE_RATE)
            if offset_sec + dur_sec > MAX_LECTURE_SECONDS + 1.0:
                raise RuntimeError("video_duration_limit")
            samples = _resample_mono_pcm16_to_float32(
                pcm_bytes,
                src_rate=TARGET_SAMPLE_RATE,
                channels=1,
                sampwidth=2,
                target_rate=TARGET_SAMPLE_RATE,
            )
            yield {
                "window_index": window_idx,
                "start_sec": round(offset_sec, 3),
                "end_sec": round(offset_sec + dur_sec, 3),
                "samples": samples,
                "tier": "L2_ffmpeg_pipe",
            }
            window_idx += 1
            offset_sec += dur_sec

        stderr_bytes = proc.stderr.read() if proc.stderr is not None else b""
        rc = proc.wait(timeout=30)
        if rc != 0 and window_idx == 0:
            err = stderr_bytes.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg_decode_failed:{err or rc}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


def stream_decode_pcm16_chunks(
    chunks_dir: Path,
    *,
    window_seconds: int = WINDOW_SECONDS,
    cancel_check: Callable[[], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """L3 streaming decode: uploaded WebCodecs 16 kHz mono PCM16 chunk files."""
    if not chunks_dir.is_dir():
        raise FileNotFoundError(f"audio_chunks directory not found: {chunks_dir}")

    meta_path = chunks_dir / "chunks_meta.json"
    meta_map: dict[int, dict[str, Any]] = {}
    if meta_path.is_file():
        try:
            raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for row in (raw_meta.get("chunks") or {}).values() if isinstance(raw_meta.get("chunks"), dict) else []:
                if isinstance(row, dict) and "chunk_index" in row:
                    meta_map[int(row["chunk_index"])] = row
        except (OSError, ValueError):
            meta_map = {}

    chunk_files = sorted(chunks_dir.glob("chunk_*.pcm"))
    if not chunk_files:
        return

    window_bytes = max(32000, int(window_seconds) * TARGET_SAMPLE_RATE * 2)
    window_idx = 0
    running_offset_sec = 0.0

    for cf in chunk_files:
        if cancel_check is not None:
            cancel_check()
        m = re.search(r"chunk_(\d+)\.pcm$", cf.name)
        c_idx = int(m.group(1)) if m else window_idx
        c_meta = meta_map.get(c_idx, {})
        src_rate = int(c_meta.get("sample_rate") or TARGET_SAMPLE_RATE)
        channels = int(c_meta.get("channels") or 1)
        start_ms = c_meta.get("chunk_start_ms")
        chunk_start_sec = (
            float(start_ms) / 1000.0
            if isinstance(start_ms, (int, float)) and float(start_ms) >= 0 and (c_idx > 0 or float(start_ms) > 0)
            else running_offset_sec
        )

        # Stream large chunk files in bounded <=120s sub-windows so peak RAM stays tiny.
        bytes_per_src_window = max(2 * channels, int(window_seconds) * src_rate * 2 * channels)
        sub_offset_sec = 0.0
        with cf.open("rb") as fh:
            while True:
                if cancel_check is not None:
                    cancel_check()
                raw = fh.read(bytes_per_src_window)
                if not raw:
                    break
                align = 2 * channels
                even_len = (len(raw) // align) * align
                if even_len <= 0:
                    break
                pcm_slice = raw[:even_len]
                dur_sec = (even_len // align) / float(src_rate)
                win_start = chunk_start_sec + sub_offset_sec
                win_end = win_start + dur_sec
                if win_end > MAX_LECTURE_SECONDS + 1.0:
                    raise RuntimeError("video_duration_limit")
                samples = _resample_mono_pcm16_to_float32(
                    pcm_slice,
                    src_rate=src_rate,
                    channels=channels,
                    sampwidth=2,
                    target_rate=TARGET_SAMPLE_RATE,
                )
                yield {
                    "window_index": window_idx,
                    "start_sec": round(win_start, 3),
                    "end_sec": round(win_end, 3),
                    "samples": samples,
                    "tier": "L3_webcodecs_pcm16",
                }
                window_idx += 1
                sub_offset_sec += dur_sec
                running_offset_sec = max(running_offset_sec, win_end)
                if len(pcm_slice) > window_bytes and src_rate == TARGET_SAMPLE_RATE and channels == 1:
                    break


def iter_streaming_audio_windows(
    *,
    audio_path: Path | None = None,
    chunks_dir: Path | None = None,
    mode: str = "auto",
    window_seconds: int = WINDOW_SECONDS,
    cancel_check: Callable[[], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """Select L3 (WebCodecs PCM16) -> L1 (stdlib wave) -> L2 (ffmpeg pipe) streaming decode."""
    clean_mode = str(mode or "auto").strip().lower()
    if clean_mode == "l3" or (
        clean_mode == "auto" and chunks_dir is not None and any(chunks_dir.glob("chunk_*.pcm"))
    ):
        assert chunks_dir is not None
        yield from stream_decode_pcm16_chunks(
            chunks_dir, window_seconds=window_seconds, cancel_check=cancel_check
        )
        return

    if audio_path is None:
        raise ValueError("Either audio_path or populated chunks_dir must be supplied.")

    if clean_mode == "l1" or (clean_mode == "auto" and audio_path.suffix.lower() == ".wav"):
        try:
            yield from stream_decode_wav_windows(
                audio_path, window_seconds=window_seconds, cancel_check=cancel_check
            )
            return
        except wave.Error:
            if clean_mode == "l1":
                raise

    yield from stream_decode_ffmpeg_windows(
        audio_path, window_seconds=window_seconds, cancel_check=cancel_check
    )


def load_asr_checkpoints(checkpoint_path: Path) -> dict[int, dict[str, Any]]:
    """Load valid completed 120s window records from ``asr_checkpoint.jsonl``."""
    completed: dict[int, dict[str, Any]] = {}
    if not checkpoint_path.is_file():
        return completed
    try:
        lines = checkpoint_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return completed
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError:
            # Ignore incomplete/torn trailing lines gracefully
            continue
        if isinstance(row, dict) and "window_index" in row and isinstance(row.get("cues"), list):
            completed[int(row["window_index"])] = row
    return completed


def save_asr_checkpoint_atomically(
    checkpoint_path: Path,
    records: dict[int, dict[str, Any]],
) -> None:
    """Atomically persist all completed 120s window checkpoints to ``asr_checkpoint.jsonl``."""
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = checkpoint_path.with_name(f".{checkpoint_path.name}.{os.getpid()}.tmp")
    lines = [
        json.dumps(records[idx], ensure_ascii=False, separators=(",", ":"))
        for idx in sorted(records)
    ]
    payload = ("\n".join(lines) + "\n") if lines else ""
    try:
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, checkpoint_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _compute_log_mel_fbank(pcm_float32: Any, sample_rate: int = TARGET_SAMPLE_RATE) -> Any:
    """Pure-NumPy 80-bin log-mel filterbank + LFR stacking for SenseVoice ONNX."""
    import numpy as np

    sig = np.asarray(pcm_float32, dtype=np.float32).reshape(-1)
    frame_len = int(0.025 * sample_rate)  # 400
    hop_len = int(0.010 * sample_rate)  # 160
    n_fft = 512
    n_mels = 80
    if sig.size < frame_len:
        sig = np.pad(sig, (0, frame_len - sig.size))
    # Pre-emphasis
    emph = np.append(sig[0], sig[1:] - 0.97 * sig[:-1]).astype(np.float32)
    n_frames = 1 + max(0, (emph.size - frame_len) // hop_len)
    indices = (
        np.arange(frame_len)[None, :] + np.arange(n_frames)[:, None] * hop_len
    )
    frames = emph[indices] * np.hamming(frame_len)[None, :].astype(np.float32)
    mag = np.abs(np.fft.rfft(frames, n=n_fft)) ** 2

    low_mel = 0.0
    high_mel = 2595.0 * math.log10(1.0 + (sample_rate / 2.0) / 700.0)
    mel_pts = np.linspace(low_mel, high_mel, n_mels + 2)
    hz_pts = 700.0 * (10.0 ** (mel_pts / 2595.0) - 1.0)
    bins = np.floor((n_fft + 1) * hz_pts / sample_rate).astype(int)
    fbank = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        f_m_minus, f_m, f_m_plus = bins[m - 1], bins[m], bins[m + 1]
        for k in range(f_m_minus, f_m):
            if f_m > f_m_minus:
                fbank[m - 1, k] = (k - f_m_minus) / float(f_m - f_m_minus)
        for k in range(f_m, f_m_plus):
            if f_m_plus > f_m:
                fbank[m - 1, k] = (f_m_plus - k) / float(f_m_plus - f_m)

    mel_spec = np.maximum(np.dot(mag, fbank.T), 1e-10)
    log_mel = np.log(mel_spec).astype(np.float32)

    # SenseVoice LFR: stack 7 frames with stride 6 -> 560 dims
    lfr_m, lfr_n = 7, 6
    if log_mel.shape[0] < lfr_m:
        pad_rows = lfr_m - log_mel.shape[0]
        log_mel = np.pad(log_mel, ((0, pad_rows), (0, 0)), mode="edge")
    lfr_list = []
    for i in range(0, log_mel.shape[0] - lfr_m + 1, lfr_n):
        lfr_list.append(log_mel[i : i + lfr_m].reshape(-1))
    if not lfr_list:
        lfr_list.append(log_mel[:lfr_m].reshape(-1))
    return np.stack(lfr_list, axis=0).astype(np.float32)


class OnnxSenseVoiceVadBackend:
    """Real ONNX Runtime backend for ``silero_vad_v5.onnx`` + ``sensevoice-small-int8.onnx``."""

    def __init__(
        self,
        *,
        asr_model_path: Path,
        vad_model_path: Path,
        tokens_path: Path | None = None,
    ) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 4) // 2))
        opts.inter_op_num_threads = 1
        opts.enable_mem_pattern = True
        opts.enable_cpu_mem_arena = False

        self._vad_session = ort.InferenceSession(
            str(vad_model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._asr_session = ort.InferenceSession(
            str(asr_model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._tokens: list[str] = []
        if tokens_path is not None and tokens_path.is_file():
            self._tokens = self._load_tokens(tokens_path)

    @staticmethod
    def _load_tokens(path: Path) -> list[str]:
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data]
            if isinstance(data, dict):
                vocab = data.get("model", {}).get("vocab") or data.get("vocab") or data
                if isinstance(vocab, dict):
                    max_id = max((int(v) for v in vocab.values() if isinstance(v, int)), default=-1)
                    out = [""] * (max_id + 1)
                    for k, v in vocab.items():
                        if isinstance(v, int) and 0 <= v < len(out):
                            out[v] = str(k)
                    return out
            return []
        tokens: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if parts:
                tokens.append(parts[0])
        return tokens

    def detect_speech_spans(
        self,
        pcm_float32: Any,
        *,
        sample_rate: int = TARGET_SAMPLE_RATE,
        threshold: float = 0.45,
        min_silence_ms: int = 500,
        max_span_sec: float = 30.0,
    ) -> list[tuple[float, float]]:
        import numpy as np

        sig = np.asarray(pcm_float32, dtype=np.float32).reshape(-1)
        if sig.size == 0:
            return []
        frame_size = 512 if sample_rate == 16000 else 256
        state = np.zeros((2, 1, 128), dtype=np.float32)
        sr_arr = np.array(sample_rate, dtype=np.int64)
        vad_inputs = {inp.name for inp in self._vad_session.get_inputs()}

        speech_flags: list[tuple[float, float, bool]] = []
        for pos in range(0, sig.size, frame_size):
            chunk = sig[pos : pos + frame_size]
            if chunk.size < frame_size:
                chunk = np.pad(chunk, (0, frame_size - chunk.size))
            feeds: dict[str, Any] = {"input": chunk.reshape(1, -1)}
            if "state" in vad_inputs:
                feeds["state"] = state
            if "sr" in vad_inputs:
                feeds["sr"] = sr_arr
            outputs = self._vad_session.run(None, feeds)
            prob = float(np.asarray(outputs[0]).reshape(-1)[0])
            if len(outputs) > 1:
                state = np.asarray(outputs[1], dtype=np.float32)
            t0 = pos / float(sample_rate)
            t1 = min(sig.size, pos + frame_size) / float(sample_rate)
            speech_flags.append((t0, t1, prob >= threshold))

        # Merge speech segments with min_silence_ms hysteresis and max_span_sec cap
        spans: list[tuple[float, float]] = []
        cur_start: float | None = None
        cur_end: float = 0.0
        silence_sec = min_silence_ms / 1000.0
        for t0, t1, is_speech in speech_flags:
            if is_speech:
                if cur_start is None:
                    cur_start = t0
                    cur_end = t1
                elif (t1 - cur_start) <= max_span_sec and (t0 - cur_end) <= silence_sec:
                    cur_end = t1
                else:
                    spans.append((round(cur_start, 3), round(cur_end, 3)))
                    cur_start = t0
                    cur_end = t1
            elif cur_start is not None and (t0 - cur_end) > silence_sec:
                spans.append((round(cur_start, 3), round(cur_end, 3)))
                cur_start = None
        if cur_start is not None:
            spans.append((round(cur_start, 3), round(cur_end, 3)))
        return spans

    def transcribe_span(
        self,
        pcm_float32: Any,
        *,
        sample_rate: int = TARGET_SAMPLE_RATE,
        language: str = "auto",
    ) -> dict[str, Any]:
        import numpy as np

        feats = _compute_log_mel_fbank(pcm_float32, sample_rate=sample_rate)
        speech = feats[None, :, :]
        speech_lengths = np.array([feats.shape[0]], dtype=np.int32)
        lang_map = {"auto": 0, "zh": 3, "en": 4, "yue": 7, "ja": 11, "ko": 12}
        lang_id = lang_map.get(str(language or "auto").lower(), 0)

        inp_names = [inp.name for inp in self._asr_session.get_inputs()]
        feeds: dict[str, Any] = {}
        if "speech" in inp_names:
            feeds["speech"] = speech
        elif inp_names:
            feeds[inp_names[0]] = speech
        if "speech_lengths" in inp_names:
            feeds["speech_lengths"] = speech_lengths
        if "language" in inp_names:
            feeds["language"] = np.array([lang_id], dtype=np.int32)
        if "textnorm" in inp_names:
            feeds["textnorm"] = np.array([15], dtype=np.int32)

        outputs = self._asr_session.run(None, feeds)
        logits = np.asarray(outputs[0])
        if logits.ndim == 3:
            ids = np.argmax(logits[0], axis=-1).tolist()
        else:
            ids = np.asarray(logits).reshape(-1).astype(int).tolist()

        # CTC collapse + blank(0) removal
        collapsed: list[int] = []
        prev = -1
        for tid in ids:
            if tid != prev:
                if tid != 0:
                    collapsed.append(tid)
                prev = tid

        pieces: list[str] = []
        for tid in collapsed:
            if 0 <= tid < len(self._tokens):
                pieces.append(self._tokens[tid])
        raw = "".join(pieces).replace("\u2581", " ").strip()
        cleaned = _SENSEVOICE_TAG_RE.sub("", raw).strip()
        return {"text": cleaned, "language": language}

    def unload(self) -> None:
        self._vad_session = None
        self._asr_session = None
        self._tokens = []


def create_onnx_asr_backend() -> AsrInferenceBackend:
    """Construct the local SenseVoice INT8 + Silero VAD v5 ONNX backend."""
    detected = detect_local_pack_artifacts(ASR_PACK_ID)
    if not detected.get("installed"):
        raise RuntimeError(
            f"asr_pack_not_installed:{ASR_PACK_ID}:missing={detected.get('missing')}"
        )
    artifacts = detected["artifacts"]
    asr_path = Path(artifacts["asr_model"])
    vad_path = Path(artifacts["vad_model"])
    tokens_path = Path(artifacts["tokens"]) if artifacts.get("tokens") else None
    return OnnxSenseVoiceVadBackend(
        asr_model_path=asr_path,
        vad_model_path=vad_path,
        tokens_path=tokens_path,
    )


async def transcribe_audio_streaming(
    *,
    audio_path: Path | None = None,
    chunks_dir: Path | None = None,
    checkpoint_path: Path | None = None,
    input_signature: str | None = None,
    model_revision: str | None = None,
    mode: str = "auto",
    language: str = "auto",
    hotwords: Sequence[str] | None = None,
    symbol_glossary_entries: Sequence[dict[str, Any]] | None = None,
    textbook_headings: Sequence[str] | None = None,
    backend: AsrInferenceBackend | None = None,
    cancel_check: Callable[[], None] | None = None,
    progress_callback: Callable[[float, int], None] | None = None,
) -> dict[str, Any]:
    """Run bounded 120s-window streaming ASR with heavy-engine mutex & atomic checkpointing."""
    global _ACTIVE_BACKEND
    _ensure_hooks_registered()

    def _acquire_backend() -> AsrInferenceBackend:
        global _ACTIVE_BACKEND
        if backend is not None:
            return backend
        with _RUNTIME_LOCK:
            if _ACTIVE_BACKEND is None:
                _ACTIVE_BACKEND = create_onnx_asr_backend()
            return _ACTIVE_BACKEND

    await get_heavy_engine_mutex().acquire(
        ASR_ENGINE_ID,
        est_ram_mb=ASR_EST_RAM_MB,
        on_evict=unload_asr_onnx_engine,
    )

    def _run_sync() -> dict[str, Any]:
        active_backend = _acquire_backend()
        # Decode work already happens off-loop. Scope every checkpoint to the
        # complete input and all settings that can change recognition/normalization.
        prior = load_asr_checkpoints(checkpoint_path) if checkpoint_path else {}
        records: dict[int, dict[str, Any]] = {}
        identity = hashlib.sha256(json.dumps([
            input_signature, ASR_PACK_ID, model_revision or get_pack_spec(ASR_PACK_ID).get("revision"),
            language, hotwords, symbol_glossary_entries, textbook_headings, mode, WINDOW_SECONDS,
        ], sort_keys=True, ensure_ascii=False).encode())
        if checkpoint_path and not input_signature:
            files = sorted(chunks_dir.glob("chunk_*.pcm")) if chunks_dir else []
            if chunks_dir and (chunks_dir / "chunks_meta.json").is_file():
                files.append(chunks_dir / "chunks_meta.json")
            if audio_path:
                files.append(audio_path)
            for path in files:
                if cancel_check:
                    cancel_check()
                with path.open("rb") as stream:
                    identity.update(hashlib.file_digest(stream, "sha256").digest())
        signature = identity.hexdigest()
        reused_windows = 0
        processed_windows = 0
        all_cues: list[dict[str, Any]] = []
        tiers_used: list[str] = []

        for window in iter_streaming_audio_windows(
            audio_path=audio_path,
            chunks_dir=chunks_dir,
            mode=mode,
            window_seconds=WINDOW_SECONDS,
            cancel_check=cancel_check,
        ):
            w_idx = int(window["window_index"])
            w_start = float(window["start_sec"])
            w_end = float(window["end_sec"])
            tiers_used.append(str(window["tier"]))

            previous = prior.get(w_idx)
            sample_hash = hashlib.sha256(window["samples"].tobytes()).hexdigest()
            if (previous and previous.get("signature") == signature
                    and previous.get("sample_hash") == sample_hash
                    and previous.get("start_sec") == w_start and previous.get("end_sec") == w_end
                    and previous.get("tier") == window["tier"]):
                records[w_idx] = previous
                reused_windows += 1
                all_cues.extend(records[w_idx]["cues"])
                if progress_callback is not None:
                    progress_callback(w_end, w_idx)
                continue

            samples = window["samples"]
            spans = active_backend.detect_speech_spans(samples, sample_rate=TARGET_SAMPLE_RATE)
            if not spans and samples.size > 0:
                spans = []

            window_cues: list[dict[str, Any]] = []
            for span_start, span_end in spans:
                if cancel_check is not None:
                    cancel_check()
                i0 = max(0, int(round(span_start * TARGET_SAMPLE_RATE)))
                i1 = min(int(samples.size), int(round(span_end * TARGET_SAMPLE_RATE)))
                if i1 <= i0:
                    continue
                res = active_backend.transcribe_span(
                    samples[i0:i1],
                    sample_rate=TARGET_SAMPLE_RATE,
                    language=language,
                )
                raw_text = str(res.get("text") or "").strip()
                if not raw_text:
                    continue
                norm = normalize_lecture_segment(
                    {
                        "start": round(w_start + span_start, 3),
                        "end": round(w_start + span_end, 3),
                        "raw_text": raw_text,
                        "text": raw_text,
                    },
                    hotwords=hotwords,
                    symbol_glossary_entries=symbol_glossary_entries,
                    textbook_headings=textbook_headings,
                )
                window_cues.append(
                    {
                        "start": norm["start"],
                        "end": norm["end"],
                        "text": norm["normalized_text"],
                        "raw_text": norm["raw_text"],
                        "normalized_text": norm["normalized_text"],
                        "formula_drafts": norm["formula_drafts"],
                        "corrections": norm["corrections"],
                        "language": res.get("language") or language,
                    }
                )

            records[w_idx] = {
                "signature": signature,
                "sample_hash": sample_hash,
                "window_index": w_idx,
                "start_sec": w_start,
                "end_sec": w_end,
                "tier": window["tier"],
                "cues": window_cues,
                "language": language,
                "completed_at": time.time(),
            }
            if checkpoint_path is not None:
                save_asr_checkpoint_atomically(checkpoint_path, records)
            all_cues.extend(window_cues)
            processed_windows += 1
            if progress_callback is not None:
                progress_callback(w_end, w_idx)

        all_cues.sort(key=lambda c: (float(c["start"]), float(c["end"])))
        return {
            "cues": all_cues,
            "processed_windows": processed_windows,
            "reused_windows": reused_windows,
            "total_windows": len(records),
            "tiers_used": sorted(set(tiers_used)),
            "checkpoint_path": str(checkpoint_path) if checkpoint_path is not None else None,
        }

    try:
        return await asyncio.to_thread(_run_sync)
    finally:
        if backend is None:
            unload_asr_onnx_engine()
        await get_heavy_engine_mutex().release(ASR_ENGINE_ID)


def run_asr_worker_for_material(
    *,
    reading_root: Path,
    material_id: str,
    nonce: str,
    mode: str = "auto",
    language: str = "auto",
    backend: AsrInferenceBackend | None = None,
) -> dict[str, Any]:
    """Execute bounded ASR worker for an existing ``ReadingStore`` / ``MediaJobService`` material."""
    from deeptutor.reading.media_jobs import MediaJobService
    from deeptutor.reading.store import ReadingStore

    store = ReadingStore(reading_root)
    service = MediaJobService(store)
    directory = service.directory(material_id)
    checkpoint_path = directory / CHECKPOINT_FILENAME
    row = service._read(material_id)
    if not row:
        raise RuntimeError(f"media_job_not_found:{material_id}")

    def cancel_check() -> None:
        service.check_cancel(material_id, nonce)

    last_report = [0.0]

    def on_progress(completed_sec: float, _win_idx: int) -> None:
        now = time.monotonic()
        if now - last_report[0] >= 0.4:
            service.progress(material_id, nonce, "transcribing", completed_sec, None, "seconds")
            last_report[0] = now

    try:
        cancel_check()
        service.progress(material_id, nonce, "loading_model", 0, None, "seconds")
        chunks_dir = (service.chunks_dir(material_id, row) if row.get("chunk_version") == 2
                      else directory / "audio_chunks")
        audio_path = None
        if row.get("chunk_version") == 2:
            meta = json.loads((chunks_dir / "chunks_meta.json").read_bytes())
            if len(meta["chunks"]) != row["total_chunks"]:
                raise RuntimeError("asr_incomplete_chunks")
            for index in range(row["total_chunks"]):
                cancel_check()
                part = chunks_dir / f"chunk_{index:06d}.pcm"
                with part.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != meta["chunks"][str(index)]["sha256"]:
                        raise RuntimeError("asr_chunk_mismatch")
        elif not (chunks_dir.is_dir() and any(chunks_dir.glob("chunk_*.pcm"))):
            audio_path = store.raw_path(material_id)

        result = asyncio.run(
            transcribe_audio_streaming(
                audio_path=audio_path,
                chunks_dir=chunks_dir if chunks_dir.is_dir() else None,
                checkpoint_path=checkpoint_path,
                input_signature=row.get("input_signature"),
                mode=mode,
                language=language,
                backend=backend,
                cancel_check=cancel_check,
                progress_callback=on_progress,
            )
        )
        cancel_check()
        service.progress(material_id, nonce, "saving", 0, None, "seconds")
        with store._locked(material_id):
            cancel_check()
            applied = service.apply(
                material_id,
                result["cues"],
                int(row["base_revision"]),
                "sensevoice-onnx",
                language=None if language == "auto" else language,
            )
            current = service._read(material_id) or row
            service._write(
                material_id,
                {
                    **current,
                    "state": "completed",
                    "applied_revision": applied["revision"],
                    "segments": applied["segments"],
                    "reused_windows": result["reused_windows"],
                    "error": None,
                },
            )
        return {**result, **applied}
    except Exception as exc:
        with store._locked(material_id):
            current = service._read(material_id)
            if (current and current.get("run_nonce") == nonce
                    and current.get("state") not in {"cancelled", "interrupted", "completed"}):
                code = str(exc) if "cancelled" in str(exc).lower() else f"asr_failed:{type(exc).__name__}"
                service._write(
                    material_id,
                    {
                        **current,
                        "state": "cancelled" if "cancelled" in code else "failed",
                        "error": code,
                    },
                )
        raise


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Headless SenseVoice ONNX lecture ASR worker")
    parser.add_argument("--reading-root", type=Path, default=None)
    parser.add_argument("--material-id", type=str, default=None)
    parser.add_argument("--nonce", type=str, default=None)
    parser.add_argument("--audio-path", type=Path, default=None)
    parser.add_argument("--chunks-dir", type=Path, default=None)
    parser.add_argument("--checkpoint", type=Path, default=None)
    parser.add_argument("--mode", type=str, default="auto", choices=["auto", "l1", "l2", "l3"])
    parser.add_argument("--language", type=str, default="auto")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    if args.reading_root and args.material_id and args.nonce:
        res = run_asr_worker_for_material(
            reading_root=args.reading_root,
            material_id=args.material_id,
            nonce=args.nonce,
            mode=args.mode,
            language=args.language,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if args.audio_path or args.chunks_dir:
        res = asyncio.run(
            transcribe_audio_streaming(
                audio_path=args.audio_path,
                chunks_dir=args.chunks_dir,
                checkpoint_path=args.checkpoint,
                mode=args.mode,
                language=args.language,
            )
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    raise SystemExit("Either (--reading-root, --material-id, --nonce) or (--audio-path / --chunks-dir) is required.")


if __name__ == "__main__":
    raise SystemExit(main())
