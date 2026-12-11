"""Pure-Python 24 kHz mono s16le audio normalizer, zero-click stitcher & exact timestamp emitter.

Zero hard ``ffmpeg`` requirement for WAV/PCM sources (uses stdlib ``wave`` + ``numpy`` +
``scipy.signal.resample_poly`` with linear NumPy fallback):
- Canonicalizes every segment to ``24,000 Hz · Mono (1ch) · s16le`` (48 bytes / ms).
- Removes DC offset and applies an 8 ms (192-sample) Hann half-window fade-in / fade-out
  so heterogeneous segments never click or pop at boundaries.
- Injects real digital silence (220 ms same speaker, 420 ms speaker turn, 650 ms degraded
  single-voice dialogue turn, 3,500 ms active-recall exam drill pause).
- Computes exact sample-accurate cumulative ``[start_ms, end_ms]`` timestamps (< 1 ms drift).
"""

from __future__ import annotations

import io
import math
import os
from pathlib import Path
import shutil
import subprocess
from typing import TYPE_CHECKING, Any
import wave

if TYPE_CHECKING:
    import numpy as np

from deeptutor.utils.subprocess_env import build_sanitized_env

CANONICAL_SAMPLE_RATE = 24_000
CANONICAL_CHANNELS = 1
CANONICAL_SAMPLE_WIDTH = 2
BYTES_PER_MS = (CANONICAL_SAMPLE_RATE * CANONICAL_CHANNELS * CANONICAL_SAMPLE_WIDTH) / 1000.0  # 48.0

PAUSE_SAME_SPEAKER_MS = 220
PAUSE_SPEAKER_SWITCH_MS = 420
PAUSE_DEGRADED_DIALOGUE_MS = 650
PAUSE_EXAM_DRILL_MS = 3500


class AudioStitchError(ValueError):
    """Raised when an audio segment cannot be decoded or stitched."""


def _resample_float32(samples: np.ndarray, src_rate: int, dst_rate: int = CANONICAL_SAMPLE_RATE) -> np.ndarray:
    import numpy as np

    if src_rate == dst_rate or len(samples) == 0:
        return samples.astype(np.float32, copy=False)
    try:
        from scipy.signal import resample_poly

        g = math.gcd(int(src_rate), int(dst_rate))
        up = int(dst_rate) // g
        down = int(src_rate) // g
        return resample_poly(samples.astype(np.float32), up, down).astype(np.float32)
    except Exception:
        # Pure-NumPy linear fallback if scipy is absent
        n_out = max(1, int(round(len(samples) * (dst_rate / float(src_rate)))))
        x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False, dtype=np.float64)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False, dtype=np.float64)
        return np.interp(x_new, x_old, samples.astype(np.float64)).astype(np.float32)


def _raw_pcm_bytes_to_float32(
    raw: bytes, *, channels: int, sample_width: int, sample_rate: int
) -> np.ndarray:
    import numpy as np

    if sample_width == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sample_width == 1:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sample_width == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise AudioStitchError(f"Unsupported PCM sample width: {sample_width} bytes.")
    if channels > 1:
        usable = (len(arr) // channels) * channels
        arr = arr[:usable].reshape(-1, channels).mean(axis=1)
    return _resample_float32(arr, sample_rate, CANONICAL_SAMPLE_RATE)


def _decode_with_ffmpeg_to_pcm16(audio: bytes, *, input_args: list[str] | None = None) -> bytes:
    if shutil.which("ffmpeg") is None:
        raise AudioStitchError("ffmpeg is required to decode this compressed speech format.")
    try:
        proc = subprocess.run(  # nosec B607 - fixed argv, no shell
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                *(input_args or []),
                "-i",
                "pipe:0",
                "-f",
                "s16le",
                "-ar",
                str(CANONICAL_SAMPLE_RATE),
                "-ac",
                str(CANONICAL_CHANNELS),
                "pipe:1",
            ],
            input=audio,
            capture_output=True,
            check=False,
            timeout=120,
            env=build_sanitized_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioStitchError("Timed out while decoding compressed audio segment.") from exc
    except FileNotFoundError as exc:
        raise AudioStitchError("ffmpeg is required to decode this compressed speech format.") from exc
    if proc.returncode != 0 or not proc.stdout:
        raise AudioStitchError("The speech provider returned audio that could not be decoded.")
    return proc.stdout


def normalize_to_canonical_pcm(audio: bytes, content_type: str = "") -> bytes:
    """Normalize any WAV, raw PCM, or (when ffmpeg exists) MP3/Opus clip to 24 kHz mono s16le PCM."""
    if not audio:
        raise AudioStitchError("The speech provider returned empty audio.")
    import numpy as np

    from deeptutor.services.voice.audio import _parse_pcm_content_type

    pcm_info = _parse_pcm_content_type(content_type)
    if pcm_info is not None:
        sr, ch = pcm_info
        samples = _raw_pcm_bytes_to_float32(audio, channels=ch, sample_width=2, sample_rate=sr)
        return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()

    # Try pure-Python stdlib wave first (handles WAV regardless of reported content-type)
    if audio[:4] == b"RIFF" or "wav" in (content_type or "").lower():
        try:
            with wave.open(io.BytesIO(audio), "rb") as wf:
                ch = wf.getnchannels()
                sw = wf.getsampwidth()
                sr = wf.getframerate()
                raw = wf.readframes(wf.getnframes())
            if (ch, sw, sr) == (CANONICAL_CHANNELS, CANONICAL_SAMPLE_WIDTH, CANONICAL_SAMPLE_RATE):
                return raw
            samples = _raw_pcm_bytes_to_float32(raw, channels=ch, sample_width=sw, sample_rate=sr)
            return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        except (wave.Error, EOFError):
            pass

    return _decode_with_ffmpeg_to_pcm16(audio)


def declick_pcm16(pcm_bytes: bytes, *, fade_ms: float = 8.0) -> bytes:
    """Remove DC offset and apply 8 ms Hann half-window fade-in / fade-out to prevent seam clicks."""
    if not pcm_bytes:
        return b""
    usable = (len(pcm_bytes) // 2) * 2
    if usable == 0:
        return b""
    import numpy as np

    samples = np.frombuffer(pcm_bytes[:usable], dtype="<i2").astype(np.float32) / 32768.0
    if len(samples) == 0:
        return b""
    # 1. Remove DC bias
    samples = samples - float(np.mean(samples))
    # 2. Apply Hann half-window fade-in & fade-out (default 192 samples = 8 ms @ 24 kHz)
    fade_samples = min(int(round(CANONICAL_SAMPLE_RATE * max(0.0, fade_ms) / 1000.0)), len(samples) // 2)
    if fade_samples > 1:
        n = np.arange(fade_samples, dtype=np.float32)
        fade_in = 0.5 * (1.0 - np.cos(np.pi * n / float(fade_samples - 1)))
        samples[:fade_samples] *= fade_in
        samples[-fade_samples:] *= fade_in[::-1]
    return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def make_silence_pcm16(duration_ms: int) -> bytes:
    """Generate exact canonical 24 kHz mono s16le digital silence."""
    ms = max(0, int(duration_ms))
    if ms == 0:
        return b""
    num_samples = int(round(CANONICAL_SAMPLE_RATE * ms / 1000.0))
    return b"\x00\x00" * num_samples


def pcm16_duration_ms(pcm_bytes: bytes) -> int:
    return int(round(len(pcm_bytes) / BYTES_PER_MS))


def stitch_segments_to_wav(
    segments: list[tuple[bytes, int]],
    output_wav_path: Path,
    *,
    fade_ms: float = 8.0,
) -> tuple[list[tuple[int, int, int]], int]:
    """Stitch ``[(canonical_pcm16, pause_after_ms), ...]`` into one atomic 24 kHz mono WAV.

    Returns ``(timings, total_duration_ms)`` where each timing tuple is
    ``(start_ms, end_ms, pause_after_ms)`` with sample-exact (< 1 ms) cumulative accuracy.
    """
    if not segments:
        raise AudioStitchError("Cannot stitch an empty segment list.")
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_wav_path.with_suffix(".wav.tmp")

    timings: list[tuple[int, int, int]] = []
    cursor_samples = 0

    with wave.open(str(tmp_path), "wb") as wf:
        wf.setnchannels(CANONICAL_CHANNELS)
        wf.setsampwidth(CANONICAL_SAMPLE_WIDTH)
        wf.setframerate(CANONICAL_SAMPLE_RATE)
        for idx, (raw_pcm, pause_ms) in enumerate(segments):
            clean = declick_pcm16(raw_pcm, fade_ms=fade_ms) if fade_ms > 0 else raw_pcm
            if not clean:
                raise AudioStitchError(f"Segment {idx} has empty PCM frames.")
            speech_samples = len(clean) // CANONICAL_SAMPLE_WIDTH
            start_ms = int(round(cursor_samples * 1000.0 / CANONICAL_SAMPLE_RATE))
            end_samples = cursor_samples + speech_samples
            end_ms = int(round(end_samples * 1000.0 / CANONICAL_SAMPLE_RATE))
            wf.writeframes(clean)

            effective_pause_ms = max(0, int(pause_ms))
            silence = make_silence_pcm16(effective_pause_ms)
            if silence:
                wf.writeframes(silence)
            pause_samples = len(silence) // CANONICAL_SAMPLE_WIDTH
            cursor_samples = end_samples + pause_samples
            timings.append((start_ms, end_ms, effective_pause_ms))

    os.replace(tmp_path, output_wav_path)
    total_ms = int(round(cursor_samples * 1000.0 / CANONICAL_SAMPLE_RATE))
    return timings, total_ms


def _fmt_vtt_ts(ms: int) -> str:
    total = max(0, int(ms))
    hours, rem = divmod(total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _fmt_lrc_ts(ms: int) -> str:
    total = max(0, int(ms))
    minutes, rem = divmod(total, 60_000)
    seconds = rem // 1000
    centis = (rem % 1000) // 10
    return f"{minutes:02d}:{seconds:02d}.{centis:02d}"


def build_webvtt(manifest: dict[str, Any]) -> str:
    """Render WebVTT subtitles from an ``episode.manifest.json`` v1 dict."""
    speakers = manifest.get("speakers") or {}
    lines = ["WEBVTT", ""]
    for seg in manifest.get("segments") or []:
        start = _fmt_vtt_ts(int(seg.get("start_ms", 0)))
        end = _fmt_vtt_ts(int(seg.get("end_ms", 0)))
        sp_key = str(seg.get("speaker") or "host")
        sp_label = str((speakers.get(sp_key) or {}).get("label") or sp_key)
        body = " ".join(str(seg.get("display_text") or seg.get("spoken_text") or "").split())
        lines.append(f"{start} --> {end}")
        lines.append(f"<v {sp_label}>{body}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_lrc(manifest: dict[str, Any]) -> str:
    """Render ``[mm:ss.xx]`` LRC synced lyrics for mobile lock-screen / Pocket players."""
    speakers = manifest.get("speakers") or {}
    title = str(manifest.get("title") or "Lucern Audio Overview")
    lines = [f"[ti:{title}]", "[by:Lucern AudioOverview 2.0]"]
    for seg in manifest.get("segments") or []:
        ts = _fmt_lrc_ts(int(seg.get("start_ms", 0)))
        sp_key = str(seg.get("speaker") or "host")
        sp_label = str((speakers.get(sp_key) or {}).get("label") or sp_key)
        body = " ".join(str(seg.get("display_text") or seg.get("spoken_text") or "").split())
        lines.append(f"[{ts}]{sp_label}: {body}")
    return "\n".join(lines) + "\n"
