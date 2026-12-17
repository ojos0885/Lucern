"""Cue-level measured audio synthesis and zero-drift timeline reconciliation.

Replaces naive character-rate estimation (e.g. 4.2 chars/s) with exact
audio-measured millisecond durations per semantic narration cue:

- Reuses :func:`deeptutor.capabilities.audio_overview.audio_stitch.pcm16_duration_ms`
  and :func:`deeptutor.capabilities.audio_overview.audio_stitch.normalize_to_canonical_pcm`
  for PCM16 / WAV / compressed audio probing, plus lightweight pure-Python MP3
  and Ogg/Opus frame parsers when ``ffmpeg`` is absent.
- Provides :func:`reconcile_cue_timings` to back-fill contiguous
  ``[actual_start_ms, actual_end_ms]`` intervals with sub-millisecond cumulative
  rounding precision (``max_drift_ms < 1 ms << 20 ms``).
- Provides :func:`synthesize_cue_audio` and :func:`synthesize_cue_timeline`
  with Cue-0 fast-start priority, bounded concurrency prefetch,
  ``data_saver_mode`` capping, and graceful degradation on HTTP 429 / timeouts.

Heavy numerical / ONNX dependencies are never imported at module import time so
cold voice capability probes remain lightweight.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
import io
import logging
import math
import re
import struct
from typing import Any, Literal
import wave

from deeptutor.services.voice import VoiceProviderError, synthesize_speech
from deeptutor.services.voice.audio import _parse_pcm_content_type, _pcm16_to_wav
from deeptutor.services.voice.base import VoiceProviderHTTPError, VoiceProviderTimeout

logger = logging.getLogger(__name__)

PaceMode = Literal["fast_45s", "standard", "socratic"]
DurationSource = Literal["pcm16", "wav", "ffmpeg_pcm", "mp3_frames", "ogg_opus", "estimated"]

VALID_PACE_MODES: frozenset[str] = frozenset({"fast_45s", "standard", "socratic"})


@dataclass(frozen=True, slots=True)
class PaceProfile:
    """Pacing parameters for each whiteboard narration mode."""

    mode: PaceMode
    inter_cue_pause_ms: int
    rate_multiplier: float
    fallback_chars_per_sec: float
    target_frame_budget_ms: int | None = None


PACE_MODE_PROFILES: dict[PaceMode, PaceProfile] = {
    "fast_45s": PaceProfile(
        mode="fast_45s",
        inter_cue_pause_ms=0,
        rate_multiplier=1.15,
        fallback_chars_per_sec=5.5,
        target_frame_budget_ms=45_000,
    ),
    "standard": PaceProfile(
        mode="standard",
        inter_cue_pause_ms=0,
        rate_multiplier=1.0,
        fallback_chars_per_sec=4.2,
        target_frame_budget_ms=None,
    ),
    "socratic": PaceProfile(
        mode="socratic",
        inter_cue_pause_ms=800,
        rate_multiplier=0.95,
        fallback_chars_per_sec=3.6,
        target_frame_budget_ms=None,
    ),
}

_HEADER_UNSAFE_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")


def sanitize_header_value(raw: str, *, max_len: int = 128) -> str:
    """Strip CR/LF/control bytes before emitting custom HTTP response headers."""
    cleaned = _HEADER_UNSAFE_RE.sub("", str(raw or "")).strip()
    return cleaned[:max_len]


def normalize_pace_mode(raw: str | None) -> PaceMode:
    """Normalize arbitrary pace mode strings to one of the 3 supported modes."""
    candidate = str(raw or "standard").strip().lower()
    if candidate == "fast_45s":
        return "fast_45s"
    if candidate == "socratic":
        return "socratic"
    return "standard"


def get_pace_profile(pace_mode: str | None = None) -> PaceProfile:
    """Return the :class:`PaceProfile` for ``pace_mode`` (defaults to ``standard``)."""
    return PACE_MODE_PROFILES[normalize_pace_mode(pace_mode)]


def estimate_cue_duration_ms(text: str, *, pace_mode: PaceMode = "standard") -> int:
    """Fallback duration estimate used only before measured audio arrives or on degradation."""
    profile = get_pace_profile(pace_mode)
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return 400
    est = int(round((len(cleaned) / profile.fallback_chars_per_sec) * 1000.0))
    return max(400, est)


# ---------------------------------------------------------------------------
# Pure-Python MP3 & Ogg/Opus duration fallbacks (used when ffmpeg is absent)
# ---------------------------------------------------------------------------

_MP3_BITRATES_V1_L1 = (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448, 0)
_MP3_BITRATES_V1_L2 = (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384, 0)
_MP3_BITRATES_V1_L3 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_MP3_BITRATES_V2_L1 = (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256, 0)
_MP3_BITRATES_V2_L23 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)

_MP3_SAMPLE_RATES = {
    3: (44100, 48000, 32000),  # MPEG 1
    2: (22050, 24000, 16000),  # MPEG 2
    0: (11025, 12000, 8000),  # MPEG 2.5
}


def _measure_mp3_duration_ms(data: bytes) -> int | None:
    """Measure exact MP3 duration in ms by scanning MPEG frame headers."""
    n = len(data)
    if n < 4:
        return None
    pos = 0
    if data[:3] == b"ID3" and n >= 10:
        tag_size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        pos = 10 + tag_size + (10 if (data[5] & 0x10) else 0)
        if pos >= n:
            return None

    total_seconds = 0.0
    frames_found = 0
    while pos + 4 <= n:
        if data[pos] != 0xFF or (data[pos + 1] & 0xE0) != 0xE0:
            pos += 1
            continue
        b1, b2 = data[pos + 1], data[pos + 2]
        version_id = (b1 >> 3) & 0x03
        layer_id = (b1 >> 1) & 0x03
        bitrate_idx = (b2 >> 4) & 0x0F
        sr_idx = (b2 >> 2) & 0x03
        padding = (b2 >> 1) & 0x01

        if version_id == 1 or layer_id == 0 or bitrate_idx in (0, 15) or sr_idx == 3:
            pos += 1
            continue

        sample_rate = _MP3_SAMPLE_RATES[version_id][sr_idx]
        if version_id == 3:  # MPEG 1
            if layer_id == 3:
                bitrate = _MP3_BITRATES_V1_L1[bitrate_idx] * 1000
                samples_per_frame = 384
                frame_len = ((12 * bitrate) // sample_rate + padding) * 4
            elif layer_id == 2:
                bitrate = _MP3_BITRATES_V1_L2[bitrate_idx] * 1000
                samples_per_frame = 1152
                frame_len = (144 * bitrate) // sample_rate + padding
            else:
                bitrate = _MP3_BITRATES_V1_L3[bitrate_idx] * 1000
                samples_per_frame = 1152
                frame_len = (144 * bitrate) // sample_rate + padding
        else:  # MPEG 2 / 2.5
            if layer_id == 3:
                bitrate = _MP3_BITRATES_V2_L1[bitrate_idx] * 1000
                samples_per_frame = 384
                frame_len = ((12 * bitrate) // sample_rate + padding) * 4
            elif layer_id == 2:
                bitrate = _MP3_BITRATES_V2_L23[bitrate_idx] * 1000
                samples_per_frame = 1152
                frame_len = (144 * bitrate) // sample_rate + padding
            else:
                bitrate = _MP3_BITRATES_V2_L23[bitrate_idx] * 1000
                samples_per_frame = 576
                frame_len = (72 * bitrate) // sample_rate + padding

        if frame_len < 4 or pos + frame_len > n:
            if frames_found > 0:
                break
            pos += 1
            continue

        total_seconds += samples_per_frame / float(sample_rate)
        frames_found += 1
        pos += frame_len

    if frames_found == 0 or total_seconds <= 0.0:
        return None
    return max(1, int(round(total_seconds * 1000.0)))


def _measure_ogg_opus_duration_ms(data: bytes) -> int | None:
    """Measure exact Ogg/Opus duration from OpusHead pre-skip and last OggS granule."""
    if len(data) < 36 or data[:4] != b"OggS":
        return None
    head_idx = data.find(b"OpusHead")
    if head_idx < 0 or head_idx + 12 > len(data):
        return None
    pre_skip = struct.unpack_from("<H", data, head_idx + 10)[0]

    last_granule = -1
    search_end = len(data)
    while search_end >= 27:
        idx = data.rfind(b"OggS", 0, search_end)
        if idx < 0:
            break
        if idx + 14 <= len(data):
            granule = struct.unpack_from("<q", data, idx + 6)[0]
            if granule > 0:
                last_granule = granule
                break
        search_end = idx

    if last_granule <= pre_skip:
        return None
    return max(1, int(round((last_granule - pre_skip) * 1000.0 / 48_000.0)))


def measure_audio_duration_ms(
    audio_bytes: bytes,
    content_type: str = "",
    *,
    fallback_text: str = "",
    pace_mode: PaceMode = "standard",
) -> tuple[int, DurationSource]:
    """Measure exact millisecond duration of synthesized audio bytes.

    Reuses ``audio_stitch.pcm16_duration_ms`` and ``audio_stitch.normalize_to_canonical_pcm``
    whenever possible, falling back to stdlib WAV / pure-Python MP3 / Ogg-Opus
    header inspection and finally text-rate estimation for opaque synthetic blobs.
    """
    if not audio_bytes:
        raise ValueError("Cannot measure duration of empty audio bytes.")

    from deeptutor.capabilities.audio_overview.audio_stitch import (
        AudioStitchError,
        CANONICAL_CHANNELS,
        CANONICAL_SAMPLE_RATE,
        CANONICAL_SAMPLE_WIDTH,
        normalize_to_canonical_pcm,
        pcm16_duration_ms,
    )

    # 1. Raw PCM16 payload
    pcm_info = _parse_pcm_content_type(content_type)
    if pcm_info is not None:
        sample_rate, channels = pcm_info
        if sample_rate == CANONICAL_SAMPLE_RATE and channels == CANONICAL_CHANNELS:
            return max(1, pcm16_duration_ms(audio_bytes)), "pcm16"
        bytes_per_ms = (sample_rate * channels * CANONICAL_SAMPLE_WIDTH) / 1000.0
        if bytes_per_ms > 0:
            return max(1, int(round(len(audio_bytes) / bytes_per_ms))), "pcm16"

    # 2. WAV container (pure stdlib + pcm16_duration_ms for canonical 24 kHz mono)
    lower_ct = (content_type or "").lower()
    if audio_bytes[:4] == b"RIFF" or "wav" in lower_ct:
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                ch = wf.getnchannels()
                sw = wf.getsampwidth()
                sr = wf.getframerate()
                nframes = wf.getnframes()
                if sr > 0 and ch > 0 and sw > 0:
                    max_plausible = len(audio_bytes) // max(1, ch * sw)
                    if 0 < nframes <= max_plausible:
                        if (ch, sw, sr) == (
                            CANONICAL_CHANNELS,
                            CANONICAL_SAMPLE_WIDTH,
                            CANONICAL_SAMPLE_RATE,
                        ):
                            raw_pcm = wf.readframes(nframes)
                            if raw_pcm:
                                return max(1, pcm16_duration_ms(raw_pcm)), "wav"
                        return max(1, int(round(nframes * 1000.0 / float(sr)))), "wav"
                    # Streaming WAV header with 0 / sentinel length: count actual frames.
                    raw_frames = wf.readframes(max_plausible)
                    if raw_frames:
                        actual_frames = len(raw_frames) // (ch * sw)
                        if actual_frames > 0:
                            return max(1, int(round(actual_frames * 1000.0 / float(sr)))), "wav"
        except (wave.Error, EOFError):
            pass

    # 3. Compressed audio via audio_stitch canonical normalizer (ffmpeg when available)
    try:
        canonical_pcm = normalize_to_canonical_pcm(audio_bytes, content_type)
        if canonical_pcm:
            return max(1, pcm16_duration_ms(canonical_pcm)), "ffmpeg_pcm"
    except AudioStitchError:
        pass
    except Exception:
        logger.debug("audio_stitch normalization skipped during cue duration probe", exc_info=True)

    # 4. Pure-Python MP3 frame header duration probe
    if "mpeg" in lower_ct or "mp3" in lower_ct or audio_bytes[:3] == b"ID3" or (
        len(audio_bytes) >= 2 and audio_bytes[0] == 0xFF and (audio_bytes[1] & 0xE0) == 0xE0
    ):
        mp3_ms = _measure_mp3_duration_ms(audio_bytes)
        if mp3_ms is not None:
            return mp3_ms, "mp3_frames"

    # 5. Pure-Python Ogg/Opus granule duration probe
    if "ogg" in lower_ct or "opus" in lower_ct or audio_bytes[:4] == b"OggS":
        opus_ms = _measure_ogg_opus_duration_ms(audio_bytes)
        if opus_ms is not None:
            return opus_ms, "ogg_opus"

    # 6. Safe fallback for synthetic / unrecognized blobs
    return estimate_cue_duration_ms(fallback_text, pace_mode=pace_mode), "estimated"


# ---------------------------------------------------------------------------
# Pure zero-drift timeline reconciliation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReconciledCueTiming:
    """One cue's original estimated window and measured zero-drift window."""

    cue_id: str
    block_id: str
    text: str
    estimated_start_ms: int
    estimated_end_ms: int
    actual_start_ms: int
    actual_end_ms: int
    actual_duration_ms: int
    pause_after_ms: int
    measured: bool
    drift_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "cue_id": self.cue_id,
            "block_id": self.block_id,
            "text": self.text,
            "estimated_start_ms": self.estimated_start_ms,
            "estimated_end_ms": self.estimated_end_ms,
            "actual_start_ms": self.actual_start_ms,
            "actual_end_ms": self.actual_end_ms,
            "actual_duration_ms": self.actual_duration_ms,
            "pause_after_ms": self.pause_after_ms,
            "measured": self.measured,
            "drift_ms": self.drift_ms,
        }


@dataclass(frozen=True, slots=True)
class CueTimelineReconciliation:
    """Reconciled cue timeline with residual drift and pre-reconcile drift metrics."""

    cues: list[ReconciledCueTiming]
    total_duration_ms: int
    max_drift_ms: float
    pre_reconcile_drift_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "cues": [c.to_dict() for c in self.cues],
            "total_duration_ms": self.total_duration_ms,
            "max_drift_ms": self.max_drift_ms,
            "pre_reconcile_drift_ms": self.pre_reconcile_drift_ms,
        }


def _read_cue_field(cue: Any, name: str, default: Any = "") -> Any:
    if isinstance(cue, Mapping):
        return cue.get(name, default)
    return getattr(cue, name, default)


def reconcile_cue_timings(
    cues: Sequence[Any],
    measured_durations_ms: Mapping[str, int | float] | Sequence[int | float | None],
    *,
    inter_cue_pause_ms: int = 0,
    pace_mode: PaceMode = "standard",
) -> CueTimelineReconciliation:
    """Back-fill contiguous ``[actual_start_ms, actual_end_ms]`` from measured durations.

    ``measured_durations_ms`` may be either a ``{cue_id: duration_ms}`` mapping
    or a positional sequence aligned with ``cues``. Unmeasured cues preserve
    their original span (or text fallback) and shift cleanly behind measured
    predecessors.

    Accumulates timestamps in floating-point milliseconds before rounding each
    boundary so quantization drift never compounds across long cue lists
    (``max_drift_ms <= 0.5 ms << 20 ms``).
    """
    cue_list = list(cues or [])
    if not cue_list:
        return CueTimelineReconciliation(
            cues=[],
            total_duration_ms=0,
            max_drift_ms=0.0,
            pre_reconcile_drift_ms=0.0,
        )

    is_mapping = isinstance(measured_durations_ms, Mapping)
    seq_durations = [] if is_mapping else list(measured_durations_ms or [])
    pause_gap = max(0, int(inter_cue_pause_ms))

    reconciled: list[ReconciledCueTiming] = []
    cursor_exact = 0.0
    max_drift_ms = 0.0
    pre_reconcile_drift_ms = 0.0

    for idx, raw_cue in enumerate(cue_list):
        cue_id = str(_read_cue_field(raw_cue, "cue_id", f"cue_{idx}") or f"cue_{idx}")
        block_id = str(_read_cue_field(raw_cue, "block_id", "") or "")
        text = str(_read_cue_field(raw_cue, "text", "") or "")
        est_start = max(0, int(_read_cue_field(raw_cue, "start_ms", 0) or 0))
        est_end = max(est_start, int(_read_cue_field(raw_cue, "end_ms", est_start) or est_start))

        raw_measured: int | float | None
        if is_mapping:
            raw_measured = measured_durations_ms.get(cue_id)
        else:
            raw_measured = seq_durations[idx] if idx < len(seq_durations) else None

        measured = (
            raw_measured is not None
            and isinstance(raw_measured, (int, float))
            and not isinstance(raw_measured, bool)
            and math.isfinite(float(raw_measured))
            and float(raw_measured) > 0.0
        )
        if measured:
            exact_dur = float(raw_measured)  # type: ignore[arg-type]
        elif est_end > est_start:
            exact_dur = float(est_end - est_start)
        else:
            exact_dur = float(estimate_cue_duration_ms(text, pace_mode=pace_mode))

        exact_start = cursor_exact
        exact_end = exact_start + exact_dur
        actual_start_ms = int(round(exact_start))
        actual_end_ms = max(actual_start_ms + 1, int(round(exact_end)))
        actual_duration_ms = actual_end_ms - actual_start_ms

        pause_after = pause_gap if idx < len(cue_list) - 1 else 0
        drift_ms = round(
            max(abs(actual_start_ms - exact_start), abs(actual_end_ms - exact_end)),
            3,
        )
        pre_drift = float(max(abs(est_start - actual_start_ms), abs(est_end - actual_end_ms)))
        if drift_ms > max_drift_ms:
            max_drift_ms = drift_ms
        if pre_drift > pre_reconcile_drift_ms:
            pre_reconcile_drift_ms = pre_drift

        reconciled.append(
            ReconciledCueTiming(
                cue_id=cue_id,
                block_id=block_id,
                text=text,
                estimated_start_ms=est_start,
                estimated_end_ms=est_end,
                actual_start_ms=actual_start_ms,
                actual_end_ms=actual_end_ms,
                actual_duration_ms=actual_duration_ms,
                pause_after_ms=pause_after,
                measured=measured,
                drift_ms=drift_ms,
            )
        )
        cursor_exact = exact_end + float(pause_after)

    total_duration_ms = max(
        reconciled[-1].actual_end_ms,
        int(round(cursor_exact)),
    )
    return CueTimelineReconciliation(
        cues=reconciled,
        total_duration_ms=total_duration_ms,
        max_drift_ms=round(max_drift_ms, 3),
        pre_reconcile_drift_ms=round(pre_reconcile_drift_ms, 3),
    )


# ---------------------------------------------------------------------------
# Cue-level audio synthesis & Cue-0-first bounded prefetch
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CueAudioResult:
    """Result of synthesizing and measuring a single narration cue."""

    cue_id: str
    audio_bytes: bytes
    content_type: str
    actual_duration_ms: int
    duration_source: DurationSource
    provider: str
    pace_mode: PaceMode
    audio_base64: str | None = None


def _default_resolve_provider_name(text_hint: str = "") -> str:
    try:
        from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config

        cfg = resolve_tts_runtime_config(allow_offline_fallback=True, text_hint=text_hint)
        name = str(getattr(cfg, "provider_name", "") or "").strip()
        if name:
            return name
    except Exception:
        pass
    return "unknown"


async def synthesize_cue_audio(
    cue_id: str,
    text: str,
    language: str | None = None,
    pace_mode: PaceMode = "standard",
    *,
    voice: str | None = None,
    response_format: str | None = None,
    include_base64: bool = False,
    synthesizer: Callable[..., Awaitable[tuple[bytes, str]]] | None = None,
    provider_resolver: Callable[[str], str] | None = None,
) -> CueAudioResult:
    """Synthesize a single semantic narration cue and measure its exact duration."""
    clean_cue_id = sanitize_header_value(cue_id)
    if not clean_cue_id:
        raise ValueError("cue_id must not be empty.")
    clean_text = str(text or "").strip()
    if not clean_text:
        raise ValueError("Cue text must not be empty.")

    norm_pace = normalize_pace_mode(pace_mode)
    synth_fn = synthesizer or synthesize_speech
    resolve_provider = provider_resolver or _default_resolve_provider_name
    provider = sanitize_header_value(await asyncio.to_thread(resolve_provider, clean_text)) or "unknown"

    audio_bytes, content_type = await synth_fn(
        clean_text,
        voice=voice,
        response_format=response_format,
        language=language,
    )
    if not audio_bytes:
        raise VoiceProviderError("TTS provider returned empty audio for cue.")

    pcm_info = _parse_pcm_content_type(content_type)
    if pcm_info is not None:
        sample_rate, channels = pcm_info
        actual_duration_ms, duration_source = measure_audio_duration_ms(
            audio_bytes,
            content_type,
            fallback_text=clean_text,
            pace_mode=norm_pace,
        )
        audio_bytes = _pcm16_to_wav(audio_bytes, sample_rate=sample_rate, channels=channels)
        content_type = "audio/wav"
    else:
        actual_duration_ms, duration_source = measure_audio_duration_ms(
            audio_bytes,
            content_type,
            fallback_text=clean_text,
            pace_mode=norm_pace,
        )

    encoded = base64.b64encode(audio_bytes).decode("ascii") if include_base64 else None
    return CueAudioResult(
        cue_id=clean_cue_id,
        audio_bytes=audio_bytes,
        content_type=content_type,
        actual_duration_ms=actual_duration_ms,
        duration_source=duration_source,
        provider=provider,
        pace_mode=norm_pace,
        audio_base64=encoded,
    )


@dataclass(frozen=True, slots=True)
class CueTimelineSynthesizedItem:
    """Reconciled cue timing paired with optional audio payload & degradation metadata."""

    timing: ReconciledCueTiming
    duration_source: DurationSource
    provider: str | None = None
    audio_base64: str | None = None
    content_type: str | None = None
    degraded: bool = False
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class CueTimelineBatchResult:
    """Output of :func:`synthesize_cue_timeline`."""

    pace_mode: PaceMode
    items: list[CueTimelineSynthesizedItem]
    total_duration_ms: int
    max_drift_ms: float
    pre_reconcile_drift_ms: float
    degraded: bool = False
    degraded_reason: str | None = None


def _is_rate_limit_error(exc: BaseException) -> bool:
    status_code = getattr(exc, "status_code", None)
    if status_code == 429:
        return True
    return isinstance(exc, VoiceProviderHTTPError) and exc.status_code == 429


async def synthesize_cue_timeline(
    cues: Sequence[Any],
    *,
    language: str | None = None,
    pace_mode: PaceMode = "standard",
    voice: str | None = None,
    response_format: str | None = None,
    synthesize_missing: bool = True,
    include_audio_base64: bool = False,
    data_saver_mode: bool = False,
    max_concurrency: int = 3,
    synthesizer: Callable[..., Awaitable[tuple[bytes, str]]] | None = None,
    quota_guard: Callable[[str], Awaitable[None]] | None = None,
    provider_resolver: Callable[[str], str] | None = None,
) -> CueTimelineBatchResult:
    """Synthesize missing cues with Cue-0 fast-start priority and reconcile all timings.

    - Cue 0 is always synthesized and resolved *before* scheduling background
      prefetch for Cue 1..N so first-audio latency is never starved by tail cues.
    - When ``data_saver_mode`` is enabled, only Cue 0 and Cue 1 are synthesized
      on demand instead of prefetching the full frame.
    - HTTP 429, timeouts, and transient provider errors degrade gracefully per
      cue (and stop further batch synthesis on 429) without dropping any cues.
    """
    cue_list = list(cues or [])
    norm_pace = normalize_pace_mode(pace_mode)
    profile = get_pace_profile(norm_pace)
    if not cue_list:
        return CueTimelineBatchResult(
            pace_mode=norm_pace,
            items=[],
            total_duration_ms=0,
            max_drift_ms=0.0,
            pre_reconcile_drift_ms=0.0,
        )

    measured_durations: dict[str, int | float] = {}
    duration_sources: dict[str, DurationSource] = {}
    providers: dict[str, str | None] = {}
    audio_b64_map: dict[str, str | None] = {}
    content_type_map: dict[str, str | None] = {}
    degraded_map: dict[str, bool] = {}
    error_code_map: dict[str, str | None] = {}

    normalized_cues: list[dict[str, Any]] = []
    for idx, raw in enumerate(cue_list):
        cid = str(_read_cue_field(raw, "cue_id", f"cue_{idx}") or f"cue_{idx}")
        bid = str(_read_cue_field(raw, "block_id", "") or "")
        txt = str(_read_cue_field(raw, "text", "") or "")
        s_ms = max(0, int(_read_cue_field(raw, "start_ms", 0) or 0))
        e_ms = max(s_ms, int(_read_cue_field(raw, "end_ms", s_ms) or s_ms))
        pre_measured = _read_cue_field(raw, "measured_duration_ms", None)
        normalized_cues.append(
            {
                "cue_id": cid,
                "block_id": bid,
                "text": txt,
                "start_ms": s_ms,
                "end_ms": e_ms,
            }
        )
        if (
            pre_measured is not None
            and isinstance(pre_measured, (int, float))
            and not isinstance(pre_measured, bool)
            and math.isfinite(float(pre_measured))
            and float(pre_measured) > 0
        ):
            measured_durations[cid] = int(round(float(pre_measured)))
            duration_sources[cid] = "pcm16"
        else:
            duration_sources[cid] = "estimated"

    rate_limited_halt = False
    batch_degraded_reason: str | None = None

    async def _run_one(entry: dict[str, Any]) -> None:
        nonlocal rate_limited_halt, batch_degraded_reason
        cid = entry["cue_id"]
        txt = entry["text"]
        if cid in measured_durations:
            return
        if rate_limited_halt:
            degraded_map[cid] = True
            error_code_map[cid] = "rate_limited"
            return
        try:
            if quota_guard is not None:
                await quota_guard(txt)
            res = await synthesize_cue_audio(
                cid,
                txt,
                language=language,
                pace_mode=norm_pace,
                voice=voice,
                response_format=response_format,
                include_base64=include_audio_base64,
                synthesizer=synthesizer,
                provider_resolver=provider_resolver,
            )
            measured_durations[cid] = res.actual_duration_ms
            duration_sources[cid] = res.duration_source
            providers[cid] = res.provider
            audio_b64_map[cid] = res.audio_base64
            content_type_map[cid] = res.content_type
        except BaseException as exc:
            if isinstance(exc, asyncio.CancelledError):
                raise
            degraded_map[cid] = True
            if _is_rate_limit_error(exc):
                rate_limited_halt = True
                error_code_map[cid] = "rate_limited"
                batch_degraded_reason = batch_degraded_reason or "rate_limited"
            elif isinstance(exc, (VoiceProviderTimeout, TimeoutError)):
                error_code_map[cid] = "timeout"
                batch_degraded_reason = batch_degraded_reason or "timeout"
            elif isinstance(exc, (VoiceProviderError, ValueError)):
                error_code_map[cid] = "provider_error"
                batch_degraded_reason = batch_degraded_reason or "provider_error"
            else:
                logger.warning("Unexpected error synthesizing cue %s: %s", cid, exc)
                error_code_map[cid] = "provider_error"
                batch_degraded_reason = batch_degraded_reason or "provider_error"

    if synthesize_missing:
        # Step 1: Prioritize Cue 0 so playback can start immediately without tail contention.
        await _run_one(normalized_cues[0])

        # Step 2: Prefetch remaining cues with bounded concurrency (capped to Cue 1 in data_saver_mode).
        if not rate_limited_halt and len(normalized_cues) > 1:
            tail = normalized_cues[1:2] if data_saver_mode else normalized_cues[1:]
            concurrency = max(1, min(6, int(max_concurrency)))
            sem = asyncio.Semaphore(concurrency)

            async def _bounded_run(item: dict[str, Any]) -> None:
                async with sem:
                    await _run_one(item)

            await asyncio.gather(*(_bounded_run(item) for item in tail))

    reconciliation = reconcile_cue_timings(
        normalized_cues,
        measured_durations,
        inter_cue_pause_ms=profile.inter_cue_pause_ms,
        pace_mode=norm_pace,
    )

    items = [
        CueTimelineSynthesizedItem(
            timing=t,
            duration_source=duration_sources.get(t.cue_id, "estimated"),
            provider=providers.get(t.cue_id),
            audio_base64=audio_b64_map.get(t.cue_id),
            content_type=content_type_map.get(t.cue_id),
            degraded=degraded_map.get(t.cue_id, False),
            error_code=error_code_map.get(t.cue_id),
        )
        for t in reconciliation.cues
    ]
    any_degraded = any(item.degraded for item in items)
    return CueTimelineBatchResult(
        pace_mode=norm_pace,
        items=items,
        total_duration_ms=reconciliation.total_duration_ms,
        max_drift_ms=reconciliation.max_drift_ms,
        pre_reconcile_drift_ms=reconciliation.pre_reconcile_drift_ms,
        degraded=any_degraded,
        degraded_reason=batch_degraded_reason if any_degraded else None,
    )


__all__ = [
    "CueAudioResult",
    "CueTimelineBatchResult",
    "CueTimelineReconciliation",
    "CueTimelineSynthesizedItem",
    "DurationSource",
    "PACE_MODE_PROFILES",
    "PaceMode",
    "PaceProfile",
    "ReconciledCueTiming",
    "VALID_PACE_MODES",
    "estimate_cue_duration_ms",
    "get_pace_profile",
    "measure_audio_duration_ms",
    "normalize_pace_mode",
    "reconcile_cue_timings",
    "sanitize_header_value",
    "synthesize_cue_audio",
    "synthesize_cue_timeline",
]
