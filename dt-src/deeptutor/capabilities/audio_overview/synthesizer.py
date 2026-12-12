"""Unified AudioOverview 2.0 controlled-concurrency synthesizer with checkpoints & backpressure.

Shared by BOTH ``AudioOverviewPipeline`` and ``services/practice/audio_overview.py``:
- Capability-aware format negotiation (prefers lossless WAV/PCM to avoid ffmpeg on lean builds).
- Auto-splits segments exceeding ``config.max_input_chars`` (e.g., Groq Orpheus 200-char limit).
- Capability-aware single-voice graceful degradation (never crashes on single-voice providers;
  on Windows single-voice SAPI5 dialogue applies subtle 1.0x / 1.07x rate contrast + 650 ms pause
  and sets ``voice_degraded = True`` with an honest notice per D-AUD-1).
- Per-segment disk checkpoints (0 re-synthesis on resume), ``Semaphore(1)`` for local engines /
  ``Semaphore(3)`` for cloud HTTP (auto-throttling to 1 on HTTP 429), deterministic ordering,
  cancellation check before & after every segment, and ``ResourceGuard`` backpressure pause
  with instant local ONNX unload.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import io
import logging
from pathlib import Path
from typing import Any
import wave

from deeptutor.capabilities.audio_overview.audio_stitch import (
    CANONICAL_CHANNELS,
    CANONICAL_SAMPLE_RATE,
    CANONICAL_SAMPLE_WIDTH,
    PAUSE_DEGRADED_DIALOGUE_MS,
    PAUSE_EXAM_DRILL_MS,
    PAUSE_SAME_SPEAKER_MS,
    PAUSE_SPEAKER_SWITCH_MS,
    normalize_to_canonical_pcm,
    pcm16_duration_ms,
)
from deeptutor.capabilities.audio_overview.checkpoint import (
    EpisodeCheckpointStore,
    compute_script_hash,
    compute_segment_input_hash,
)
from deeptutor.runtime.resource_guard import (
    CRITICAL,
    NORMAL,
    PRESSURE,
    SUSPENDED,
    get_resource_guard,
)
from deeptutor.services.voice.base import (
    VoiceProviderError,
    VoiceProviderHTTPError,
    strip_markdown_for_speech,
    synthesize_with_timeout,
)
from deeptutor.services.voice.config import TTSConfig
from deeptutor.services.voice.options import voice_model_options

logger = logging.getLogger(__name__)

SpeechFunc = Callable[..., Awaitable[tuple[bytes, str]]]
ProgressCallback = Callable[[dict[str, Any]], Awaitable[None] | None]

_NO_SPEED_PROVIDERS = frozenset({"gemini", "xiaomi_mimo", "mistral"})
_PREFERRED_FORMAT_ORDER = ("wav", "pcm", "mp3", "opus", "flac", "aac")


@dataclass(frozen=True, slots=True)
class SynthSegmentInput:
    index: int
    speaker: str  # "host" | "expert"
    display_text: str
    spoken_text: str
    kind: str = "dialogue"  # "dialogue" | "monologue" | "drill_prompt" | "drill_answer"
    pause_after_ms: int | None = None


@dataclass(frozen=True, slots=True)
class VoicePlan:
    engine_id: str
    provider_name: str
    adapter_name: str
    response_format: str
    host_voice: str
    expert_voice: str
    host_speed: float | None
    expert_speed: float | None
    host_instructions: str
    expert_instructions: str
    voice_degraded: bool
    voice_degraded_notice: str | None
    is_local: bool
    max_input_chars: int


@dataclass(frozen=True, slots=True)
class SynthesizedEpisodeAudio:
    segments_pcm: list[tuple[bytes, int]]  # (canonical 24kHz mono s16le PCM, pause_after_ms)
    voice_plan: VoicePlan
    resumed_count: int
    synthesized_count: int
    was_paused: bool


def split_text_for_limit(text: str, max_chars: int) -> list[str]:
    """Split text cleanly at bilingual sentence boundaries when exceeding provider char caps."""
    clean = (text or "").strip()
    if not clean:
        return []
    cap = max(40, int(max_chars or 4096))
    if len(clean) <= cap:
        return [clean]
    chunks: list[str] = []
    rest = clean
    while len(rest) > cap:
        window = rest[:cap]
        cut = max(window.rfind(ch) for ch in ("。", "！", "？", "；", ".", "!", "?", ";", "\n", " "))
        if cut < cap // 3:
            cut = cap - 1
        head = rest[: cut + 1].strip()
        if head:
            chunks.append(head)
        rest = rest[cut + 1 :].strip()
    if rest:
        chunks.append(rest)
    return chunks


def negotiate_response_format(provider: str, model: str, fallback: str = "wav") -> str:
    opts = voice_model_options(provider, "tts", model)
    supported = [str(f).lower() for f in (opts.get("formats") or [])]
    for fmt in _PREFERRED_FORMAT_ORDER:
        if fmt in supported:
            return fmt
    return supported[0] if supported else fallback


def _speed_supported(provider: str, model: str) -> bool:
    if provider in _NO_SPEED_PROVIDERS:
        return False
    if (model or "").startswith("qwen3-tts-"):
        return False
    opts = voice_model_options(provider, "tts", model)
    return bool(opts.get("speed"))


def _instructions_supported(provider: str, model: str) -> bool:
    opts = voice_model_options(provider, "tts", model)
    return bool(opts.get("instructions"))


async def build_voice_plan(
    *,
    tts_config: TTSConfig | None,
    language: str,
    pedagogy_mode: str,
    host_voice_override: str | None = None,
    expert_voice_override: str | None = None,
) -> VoicePlan:
    """Resolve host/expert voices, negotiated format, and graceful single-voice contrast."""
    if tts_config is None:
        return VoicePlan(
            engine_id="custom",
            provider_name="custom",
            adapter_name="custom",
            response_format="wav",
            host_voice=host_voice_override or "host",
            expert_voice=expert_voice_override or "expert",
            host_speed=None,
            expert_speed=None,
            host_instructions="",
            expert_instructions="",
            voice_degraded=False,
            voice_degraded_notice=None,
            is_local=False,
            max_input_chars=4096,
        )

    provider = tts_config.provider_name or "custom"
    model = tts_config.model or ""
    fmt = negotiate_response_format(provider, model, fallback=tts_config.response_format or "wav")
    opts = voice_model_options(provider, "tts", model)
    is_zh = language.lower().startswith("zh")
    is_local = provider in {"local_onnx", "os_native"}
    engine_id = f"{provider}:{model}" if model else provider
    max_chars = int(opts.get("max_input_chars") or tts_config.max_input_chars or 4096)

    # Candidate voice list
    candidate_ids: list[str] = [
        str(v["id"]) for v in (opts.get("voices") or []) if isinstance(v, dict) and v.get("id")
    ]
    if provider == "local_onnx":
        from deeptutor.services.voice.local_packs import DEFAULT_VOICE_PACK_ID, get_pack_spec

        spec = get_pack_spec(DEFAULT_VOICE_PACK_ID)
        defaults = (spec.get("default_voices") or {}).get("zh" if is_zh else "en") or {}
        host_v = host_voice_override or tts_config.voice or str(defaults.get("host") or "zf_001")
        expert_v = expert_voice_override or str(defaults.get("expert") or "zm_010")
    elif provider == "os_native":
        from deeptutor.services.voice.adapters.os_native import list_os_native_voices

        os_voices = await list_os_native_voices()
        lang_prefix = "zh" if is_zh else "en"
        matching = [v["id"] for v in os_voices if v.get("lang", "").lower().startswith(lang_prefix)]
        pool = matching or [v["id"] for v in os_voices]
        host_v = host_voice_override or tts_config.voice or (pool[0] if pool else "")
        expert_v = expert_voice_override or (
            next((vid for vid in pool if vid != host_v), host_v)
        )
    else:
        host_v = host_voice_override or tts_config.voice or (candidate_ids[0] if candidate_ids else "")
        expert_v = expert_voice_override or next(
            (vid for vid in candidate_ids if vid != host_v), host_v
        )

    voice_degraded = bool(pedagogy_mode == "dialogue" and (not expert_v or expert_v == host_v))
    host_speed = tts_config.speed
    expert_speed = tts_config.speed
    host_instr = tts_config.instructions or ""
    expert_instr = tts_config.instructions or ""
    notice: str | None = None

    if voice_degraded:
        if _instructions_supported(provider, model):
            host_instr = "Speak as a warm, curious host introducing questions clearly."
            expert_instr = "Speak as a calm, authoritative academic mentor explaining step by step."
            notice = (
                "当前语音模型仅配置了单个音色，已通过语气指令区分主持人与导师角色。"
                if is_zh
                else "Single voice configured; differentiated host and mentor via vocal instructions."
            )
        elif _speed_supported(provider, model):
            if provider == "os_native":
                # D-AUD-1: subtle 1.0x vs 1.07x rate contrast + 650ms turn pause on single-voice Windows
                host_speed = 1.0
                expert_speed = 1.07
                notice = (
                    "当前系统仅检测到单个离线音色，已采用轻微语速差（1.0× / 1.07×）与 650ms 停顿区分角色；可在设置中按需下载离线双语神经语音包升级双人声线。"
                    if is_zh
                    else "Only one system voice was detected; host and mentor are distinguished using subtle pace contrast (1.0x / 1.07x) and a 650ms turn pause."
                )
            else:
                host_speed = 1.0
                expert_speed = 0.95
                notice = (
                    "当前语音模型仅配置了单个音色，已通过轻微语速差与停顿区分角色。"
                    if is_zh
                    else "Single voice configured; distinguished host and mentor with subtle pace contrast."
                )
        else:
            notice = (
                "当前语音模型仅配置了单个音色，已通过轮换停顿区分角色。"
                if is_zh
                else "Single voice configured; speaker turns are separated by natural pauses."
            )

    return VoicePlan(
        engine_id=engine_id,
        provider_name=provider,
        adapter_name=tts_config.adapter or provider,
        response_format=fmt,
        host_voice=host_v,
        expert_voice=expert_v or host_v,
        host_speed=host_speed,
        expert_speed=expert_speed,
        host_instructions=host_instr,
        expert_instructions=expert_instr,
        voice_degraded=voice_degraded,
        voice_degraded_notice=notice,
        is_local=is_local,
        max_input_chars=max_chars,
    )


def default_pause_after_ms(
    seg: SynthSegmentInput,
    next_seg: SynthSegmentInput | None,
    *,
    voice_plan: VoicePlan,
    zero_pause: bool = False,
) -> int:
    if seg.pause_after_ms is not None:
        return max(0, int(seg.pause_after_ms))
    if zero_pause:
        return 0
    if seg.kind == "drill_prompt":
        return PAUSE_EXAM_DRILL_MS
    if next_seg is None:
        return 0
    if seg.speaker != next_seg.speaker:
        if voice_plan.voice_degraded and voice_plan.provider_name == "os_native":
            return PAUSE_DEGRADED_DIALOGUE_MS
        return PAUSE_SPEAKER_SWITCH_MS
    return PAUSE_SAME_SPEAKER_MS


def _pause_reason_for_guard(level: str) -> str:
    if level == SUSPENDED:
        return "power_suspended"
    if level == CRITICAL:
        return "memory_critical"
    if level == PRESSURE:
        return "memory_pressure"
    return "resource_pressure"


async def _wait_guard_or_cancel(
    guard: Any, cancel_event: asyncio.Event | None
) -> bool:
    """Wait until ResourceGuard returns to NORMAL or cancel_event triggers. Returns True if cancelled."""
    while guard.level != NORMAL:
        if cancel_event is not None and cancel_event.is_set():
            return True
        await guard.wait_background_slot(timeout=0.5, poll_interval=0.05)
    return bool(cancel_event is not None and cancel_event.is_set())


async def synthesize_episode_segments(
    *,
    segments: list[SynthSegmentInput],
    language: str,
    pedagogy_mode: str,
    workspace_output_dir: Path,
    episode_id: str,
    tts_config: TTSConfig | None = None,
    speech_func: SpeechFunc | None = None,
    host_voice_override: str | None = None,
    expert_voice_override: str | None = None,
    cancel_event: asyncio.Event | None = None,
    on_progress: ProgressCallback | None = None,
    zero_pause: bool = False,
) -> SynthesizedEpisodeAudio:
    """Synthesize all segments with disk checkpointing, controlled concurrency & ResourceGuard pause."""
    from deeptutor.services.config.provider_runtime import (
        _resolve_offline_fallback_tts_config,
        resolve_tts_runtime_config,
    )
    from deeptutor.services.voice import get_tts_adapter
    from deeptutor.services.voice.adapters.local_onnx import unload_local_onnx_runtime

    active_cfg = tts_config
    if active_cfg is None and speech_func is None:
        sample_hint = " ".join(s.spoken_text for s in segments[:2])
        active_cfg = resolve_tts_runtime_config(allow_offline_fallback=True, text_hint=sample_hint)

    voice_plan = await build_voice_plan(
        tts_config=active_cfg,
        language=language,
        pedagogy_mode=pedagogy_mode,
        host_voice_override=host_voice_override,
        expert_voice_override=expert_voice_override,
    )

    checkpoint = EpisodeCheckpointStore(workspace_output_dir, episode_id)
    script_hash = compute_script_hash([s.spoken_text for s in segments])
    total = len(segments)
    results: list[bytes | None] = [None] * total
    completed_indices: set[int] = set()
    resumed_count = 0
    synthesized_count = 0
    was_paused = False
    rate_limited_lock = asyncio.Lock()
    rate_limited = False

    # Prepare spoken text + input hash for every segment
    prepared_items: list[tuple[SynthSegmentInput, str, str, float | None, str, str]] = []
    for seg in segments:
        spoken = strip_markdown_for_speech(
            seg.spoken_text or seg.display_text,
            math_speak=True,
            language=language,
        ) or seg.spoken_text.strip()
        is_host = seg.speaker == "host"
        voice = voice_plan.host_voice if is_host else voice_plan.expert_voice
        speed = voice_plan.host_speed if is_host else voice_plan.expert_speed
        instr = voice_plan.host_instructions if is_host else voice_plan.expert_instructions
        in_hash = compute_segment_input_hash(
            spoken_text=spoken,
            voice=voice,
            speed=speed,
            instructions=instr,
            engine_id=voice_plan.engine_id,
        )
        prepared_items.append((seg, spoken, voice, speed, instr, in_hash))

    def _save(state: str, reason: str | None = None) -> None:
        checkpoint.write_state(
            state=state,
            completed_indices=list(completed_indices),
            total_segments=total,
            script_hash=script_hash,
            engine_id=voice_plan.engine_id,
            pause_reason_code=reason,
        )

    async def _emit(payload: dict[str, Any]) -> None:
        if on_progress is None:
            return
        res = on_progress(payload)
        if hasattr(res, "__await__"):
            await res

    async def _call_single_text(
        chunk_text: str,
        *,
        voice: str,
        speed: float | None,
        instructions: str,
    ) -> tuple[bytes, str]:
        nonlocal rate_limited
        if speech_func is not None:
            return await speech_func(
                chunk_text,
                voice=voice,
                response_format=voice_plan.response_format,
            )
        assert active_cfg is not None
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                call_cfg = TTSConfig(
                    model=active_cfg.model,
                    provider_name=active_cfg.provider_name,
                    adapter=active_cfg.adapter,
                    auth_style=active_cfg.auth_style,
                    api_key=active_cfg.api_key,
                    app_id=active_cfg.app_id,
                    resource_id=active_cfg.resource_id,
                    base_url=active_cfg.base_url,
                    api_version=active_cfg.api_version,
                    extra_headers=dict(active_cfg.extra_headers),
                    voice=voice,
                    response_format=voice_plan.response_format,
                    speed=speed,
                    language=language,
                    sample_rate=active_cfg.sample_rate,
                    instructions=instructions,
                    max_input_chars=voice_plan.max_input_chars,
                    request_timeout=active_cfg.request_timeout,
                )
                adapter = get_tts_adapter(call_cfg.adapter)
                return await synthesize_with_timeout(adapter, chunk_text, call_cfg)
            except VoiceProviderHTTPError as exc:
                last_exc = exc
                if exc.status_code == 429:
                    rate_limited = True
                if exc.status_code in {401, 403, 404}:
                    break
                if attempt < 2:
                    await asyncio.sleep(0.6 * (2**attempt))
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(0.5 * (2**attempt))

        # Automatic cloud-exhausted downgrade Tier 2 -> Tier 1 (local_onnx) -> Tier 0 (os_native)
        if not voice_plan.is_local:
            fallback_cfg = _resolve_offline_fallback_tts_config(chunk_text)
            if fallback_cfg is not None:
                logger.warning(
                    "Cloud TTS exhausted retries (%s); degrading seamlessly to %s",
                    last_exc,
                    fallback_cfg.provider_name,
                )
                fb_adapter = get_tts_adapter(fallback_cfg.adapter)
                return await synthesize_with_timeout(fb_adapter, chunk_text, fallback_cfg)
        raise VoiceProviderError(f"Audio segment synthesis failed: {last_exc}") from last_exc

    concurrency = 1 if (voice_plan.is_local or speech_func is not None) else 3
    sem = asyncio.Semaphore(concurrency)
    guard = get_resource_guard()

    async def _process_one(item: tuple[SynthSegmentInput, str, str, float | None, str, str]) -> None:
        nonlocal synthesized_count, was_paused
        seg, spoken, voice, speed, instr, in_hash = item

        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError

        # 3. ResourceGuard backpressure gate BEFORE synthesis
        if guard.level != NORMAL:
            was_paused = True
            reason_code = _pause_reason_for_guard(guard.level)
            unload_local_onnx_runtime()
            _save("paused", reason_code)
            await _emit(
                {
                    "status": "paused",
                    "paused": True,
                    "pause_reason_code": reason_code,
                    "checkpoint_saved": True,
                    "completed": len(completed_indices),
                    "total": total,
                }
            )
            cancelled = await _wait_guard_or_cancel(guard, cancel_event)
            if cancelled:
                raise asyncio.CancelledError
            _save("running")

        # 4. Controlled-concurrency synthesis (with automatic 429 serialization)
        async with sem:
            if rate_limited:
                async with rate_limited_lock:
                    raw_parts = [
                        await _call_single_text(
                            piece, voice=voice, speed=speed, instructions=instr
                        )
                        for piece in split_text_for_limit(spoken, voice_plan.max_input_chars)
                    ]
            else:
                raw_parts = [
                    await _call_single_text(piece, voice=voice, speed=speed, instructions=instr)
                    for piece in split_text_for_limit(spoken, voice_plan.max_input_chars)
                ]

        # 5. Canonicalize to 24 kHz mono s16le PCM and checkpoint atomically
        pcm_parts = [
            await asyncio.to_thread(normalize_to_canonical_pcm, audio_b, ctype)
            for audio_b, ctype in raw_parts
        ]
        pcm_joined = b"".join(pcm_parts)
        checkpoint.save_segment(
            seg.index,
            pcm_joined,
            input_sha256=in_hash,
            duration_ms=pcm16_duration_ms(pcm_joined),
            engine_id=voice_plan.engine_id,
        )
        results[seg.index] = pcm_joined
        completed_indices.add(seg.index)
        synthesized_count += 1
        _save("running")
        await _emit(
            {
                "status": "in_progress",
                "completed": len(completed_indices),
                "total": total,
                "resumed": False,
            }
        )

    # Only the coordinator can write a terminal state. A bounded worker pool
    # stops scheduling new speech as soon as a worker fails or the turn exits.
    def _verified_segments() -> dict[int, bytes]:
        # Discover all reusable segments before scheduling work. If a retry
        # fails on an early segment, later verified segments remain visible.
        verified = {}
        for seg, *_, in_hash in prepared_items:
            cached = checkpoint.load_segment_if_valid(seg.index, expected_hash=in_hash)
            if cached is not None:
                verified[seg.index] = cached[0]
        return verified

    items = (item for item in prepared_items if item[0].index not in completed_indices)
    stopping = False

    async def _worker() -> None:
        nonlocal stopping
        try:
            for item in items:
                if stopping:
                    return
                await _process_one(item)
        except BaseException:
            stopping = True
            raise

    with checkpoint.synthesis_lease():
        terminal = "interrupted"
        tasks: list[asyncio.Task] = []
        try:
            verified = await asyncio.to_thread(_verified_segments)
            for index, pcm in verified.items():
                results[index] = pcm
            completed_indices.update(verified)
            resumed_count = len(verified)
            _save("running")
            if cancel_event is not None and cancel_event.is_set():
                raise asyncio.CancelledError
            if resumed_count:
                await _emit(
                    {
                        "status": "in_progress",
                        "completed": resumed_count,
                        "total": total,
                        "resumed": True,
                    }
                )
            workers = min(concurrency, total - resumed_count)
            tasks.extend(asyncio.create_task(_worker()) for _ in range(workers))
            pending = set(tasks)
            cancel_task = None
            if cancel_event is not None:
                cancel_task = asyncio.create_task(cancel_event.wait())
                tasks.append(cancel_task)
            while pending:
                watched = pending | {cancel_task} if cancel_task is not None else pending
                done, _ = await asyncio.wait(watched, return_when=asyncio.FIRST_COMPLETED)
                if cancel_event is not None and cancel_event.is_set():
                    raise asyncio.CancelledError
                for task in done:
                    task.result()
                    pending.remove(task)

            ordered_pcm: list[tuple[bytes, int]] = []
            for idx, seg in enumerate(segments):
                pcm = results[idx]
                if not pcm:
                    raise VoiceProviderError(f"Missing synthesized audio for segment {idx}.")
                nxt = segments[idx + 1] if idx + 1 < len(segments) else None
                pause_ms = default_pause_after_ms(
                    seg, nxt, voice_plan=voice_plan, zero_pause=zero_pause
                )
                ordered_pcm.append((pcm, pause_ms))

            terminal = "completed"
            return SynthesizedEpisodeAudio(
                segments_pcm=ordered_pcm,
                voice_plan=voice_plan,
                resumed_count=resumed_count,
                synthesized_count=synthesized_count,
                was_paused=was_paused,
            )
        except asyncio.CancelledError:
            terminal = "cancelled"
            raise
        except Exception:
            terminal = "failed"
            raise
        finally:
            stopping = True
            for task in tasks:
                if not task.done():
                    task.cancel()
            try:
                await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                _save(terminal)


def _audio_to_wav_bytes(audio_bytes: bytes, content_type: str) -> tuple[bytes, str]:
    try:
        pcm = normalize_to_canonical_pcm(audio_bytes, content_type)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(CANONICAL_CHANNELS)
            wf.setsampwidth(CANONICAL_SAMPLE_WIDTH)
            wf.setframerate(CANONICAL_SAMPLE_RATE)
            wf.writeframes(pcm)
        return buf.getvalue(), "audio/wav"
    except Exception:  # noqa: BLE001
        return audio_bytes, content_type or "audio/wav"


async def _wait_lock_available(lock: asyncio.Lock, timeout_s: float) -> bool:
    async def _probe() -> None:
        async with lock:
            return

    try:
        await asyncio.wait_for(_probe(), timeout=max(0.05, float(timeout_s)))
        return True
    except (TimeoutError, asyncio.TimeoutError):
        return False


async def synthesize_interrupt_sentence(
    spoken_text: str,
    *,
    language: str,
    voice_plan: VoicePlan | None = None,
    tts_config: TTSConfig | None = None,
    lock_timeout_s: float = 1.5,
    speech_func: SpeechFunc | None = None,
) -> tuple[bytes | None, str, bool, str]:
    """Synthesize a single interrupt Q&A sentence with ResourceGuard & 1.5s ONNX lock-wait guard.

    Returns ``(wav_bytes, mime_type, voice_degraded, tts_tier_used)``.
    """
    from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config
    from deeptutor.services.voice import get_tts_adapter
    from deeptutor.services.voice.adapters.local_onnx import (
        _RUNTIME,
        unload_local_onnx_runtime,
    )
    from deeptutor.services.voice.adapters.os_native import (
        OsNativeTTSAdapter,
        is_os_native_tts_supported,
    )

    clean = (spoken_text or "").strip()
    if not clean:
        return None, "", bool(voice_plan.voice_degraded) if voice_plan else False, "browser_fallback"

    guard = get_resource_guard()
    if guard.level != NORMAL:
        unload_local_onnx_runtime()
        return None, "", bool(voice_plan.voice_degraded) if voice_plan else True, "browser_fallback"

    if speech_func is not None:
        plan = voice_plan or await build_voice_plan(
            tts_config=tts_config,
            language=language,
            pedagogy_mode="dialogue",
        )
        try:
            raw_bytes, ctype = await speech_func(
                clean,
                voice=plan.expert_voice,
                response_format=plan.response_format,
            )
            if not raw_bytes:
                return None, "", True, "browser_fallback"
            wav_bytes, mime = _audio_to_wav_bytes(raw_bytes, ctype)
            return wav_bytes, mime, plan.voice_degraded, plan.provider_name
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            return None, "", True, "browser_fallback"

    active_cfg = tts_config or resolve_tts_runtime_config(
        allow_offline_fallback=True,
        text_hint=clean,
    )
    if active_cfg is None:
        return None, "", True, "browser_fallback"

    plan = voice_plan or await build_voice_plan(
        tts_config=active_cfg,
        language=language,
        pedagogy_mode="dialogue",
    )

    async def _degrade_to_os_native() -> tuple[bytes | None, str, bool, str]:
        if not is_os_native_tts_supported():
            return None, "", True, "browser_fallback"
        try:
            os_cfg = TTSConfig(
                model="os-native",
                provider_name="os_native",
                adapter="os_native",
                voice="",
                response_format="wav",
                speed=1.07,
                language=language,
            )
            os_plan = await build_voice_plan(
                tts_config=os_cfg,
                language=language,
                pedagogy_mode="dialogue",
            )
            call_os_cfg = TTSConfig(
                model="os-native",
                provider_name="os_native",
                adapter="os_native",
                voice=os_plan.expert_voice,
                response_format="wav",
                speed=os_plan.expert_speed if os_plan.expert_speed is not None else 1.07,
                language=language,
                instructions=os_plan.expert_instructions,
            )
            raw_b, ctype = await synthesize_with_timeout(
                OsNativeTTSAdapter(),
                clean,
                call_os_cfg,
            )
            if not raw_b:
                return None, "", True, "browser_fallback"
            wav_b, mime = _audio_to_wav_bytes(raw_b, ctype)
            return wav_b, mime, True, "os_native"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.debug("OS native fallback failed for interrupt sentence: %s", exc)
            return None, "", True, "browser_fallback"

    if active_cfg.provider_name == "local_onnx":
        onnx_lock = getattr(_RUNTIME, "_async_lock", None)
        if isinstance(onnx_lock, asyncio.Lock) and onnx_lock.locked():
            acquired = await _wait_lock_available(onnx_lock, lock_timeout_s)
            if not acquired:
                logger.info(
                    "local_onnx busy > %.2fs during voice interrupt; degrading immediately.",
                    lock_timeout_s,
                )
                return await _degrade_to_os_native()

    call_cfg = TTSConfig(
        model=active_cfg.model,
        provider_name=active_cfg.provider_name,
        adapter=active_cfg.adapter,
        auth_style=active_cfg.auth_style,
        api_key=active_cfg.api_key,
        app_id=active_cfg.app_id,
        resource_id=active_cfg.resource_id,
        base_url=active_cfg.base_url,
        api_version=active_cfg.api_version,
        extra_headers=dict(active_cfg.extra_headers),
        voice=plan.expert_voice,
        response_format=plan.response_format,
        speed=plan.expert_speed,
        language=language,
        sample_rate=active_cfg.sample_rate,
        instructions=plan.expert_instructions,
        max_input_chars=plan.max_input_chars,
        request_timeout=active_cfg.request_timeout,
    )
    try:
        adapter = get_tts_adapter(call_cfg.adapter)
        raw_bytes, ctype = await synthesize_with_timeout(adapter, clean, call_cfg)
        if not raw_bytes:
            raise VoiceProviderError("Empty interrupt TTS output.")
        wav_bytes, mime = _audio_to_wav_bytes(raw_bytes, ctype)
        return wav_bytes, mime, plan.voice_degraded, active_cfg.provider_name
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Interrupt TTS via %s failed (%s); degrading cleanly.",
            active_cfg.provider_name,
            exc,
        )
        if active_cfg.provider_name != "os_native":
            return await _degrade_to_os_native()
        return None, "", True, "browser_fallback"
