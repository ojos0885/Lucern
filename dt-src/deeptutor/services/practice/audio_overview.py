"""3-Minute Pimsleur Active-Pause Audio Brief Engine (R83-B1).

Generates structured ``[Prompt -> 3.5s Active Recall Pause -> Reveal & Pitfall]``
3-minute audio review scripts for BOTH:
1. ``daily_mistakes``: top high-risk / due mistakes from ``notebook_entries`` + FSRS state.
2. ``paper``: active-recall paper briefing grounded in real Abstract, OpenReview weaknesses,
   Figures/Tables, and cached 5-C (0 LLM tokens!).

3-Tier Voice Synthesis with Graceful Fallback + Disk Cache:
- Tier 1: Configured ``services/voice.synthesize_speech`` provider (OpenAI / Volcengine / etc.).
- Tier 2: Free ``edge-tts`` (catches 403 / timeout / offline cleanly without crashing).
- Tier 3: ``browser_web_speech`` — always returns structured timed Pimsleur segments so the
  browser & Pocket PWA can play immediately via Web Speech API + visual 3.5s countdown pause.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path
import re
from typing import Any, Awaitable, Callable, Literal

from deeptutor.services.practice.exporter import load_export_rows

logger = logging.getLogger(__name__)

AudioBriefMode = Literal["daily_mistakes", "paper"]
_SAFE_BRIEF_ID_RE = re.compile(r"^[0-9a-f]{16,32}$")
_MAX_AUDIO_ITEMS = 4
_DEFAULT_PAUSE_SECONDS = 3.5

TtsSynthesizer = Callable[[str, str | None], Awaitable[tuple[bytes, str]]]


def _audio_cache_dir() -> Path:
    from deeptutor.multi_user.paths import get_owner_path_service
    from deeptutor.services.workspace.context import current_workspace_id

    workspace = hashlib.sha256(current_workspace_id().encode()).hexdigest()[:24]
    out = get_owner_path_service().get_user_root() / "audio_brief_cache" / workspace
    out.mkdir(parents=True, exist_ok=True)
    return out


def _strip_markdown_for_speech(text: str, *, max_chars: int = 240, language: str = "auto") -> str:
    from deeptutor.services.voice.base import strip_markdown_for_speech

    s = strip_markdown_for_speech(str(text or ""), language=language)
    if len(s) > max_chars:
        s = s[: max_chars - 1].rstrip() + "…"
    return s


def build_daily_mistakes_pimsleur_script(
    db_path: Path,
    *,
    language: str = "zh",
    max_items: int = _MAX_AUDIO_ITEMS,
    material_id: str = "",
    entry_ids: list[int] | None = None,
    exam_date: str = "",
    cram_only: bool = False,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """0-Token deterministic Pimsleur Active-Pause script from user's real due/mistake or exam-risk cards.

    Strictly read-only: NEVER mutates FSRS-6 stability or review state.
    """
    zh = (language or "zh").lower().startswith("zh")
    cap = max(1, min(int(max_items), 6))
    clean_entry_ids = [int(eid) for eid in (entry_ids or []) if int(eid) > 0][:20]
    clean_exam_date = str(exam_date or "").strip()[:10]
    is_cram = bool(cram_only or clean_exam_date)

    rows: list[dict[str, Any]] = []
    if clean_entry_ids:
        rows = load_export_rows(
            db_path,
            scope="all",
            entry_ids=clean_entry_ids,
            material_id=material_id,
            limit=cap,
            allowed_material_ids=allowed_material_ids,
        )
    if not rows:
        rows = load_export_rows(
            db_path,
            scope="mistakes",
            material_id=material_id,
            limit=cap,
            allowed_material_ids=allowed_material_ids,
        )
    if not rows:
        rows = load_export_rows(
            db_path,
            scope="due",
            material_id=material_id,
            limit=cap,
            allowed_material_ids=allowed_material_ids,
        )
    if not rows:
        rows = load_export_rows(
            db_path,
            scope="all",
            material_id=material_id,
            limit=cap,
            allowed_material_ids=allowed_material_ids,
        )

    if is_cram:
        title = (
            f"考前 3 分钟高危冲刺音频（{clean_exam_date}）"
            if zh and clean_exam_date
            else ("考前 3 分钟高危冲刺音频" if zh else f"3-Min Exam-Day Cram Audio{f' ({clean_exam_date})' if clean_exam_date else ''}")
        )
    else:
        title = "3 分钟错题主动回忆音频简报" if zh else "3-Minute Active-Pause Mistake Brief"
    segments: list[dict[str, Any]] = []

    if not rows:
        segments.append(
            {
                "id": "empty_0",
                "kind": "intro",
                "text": (
                    "目前暂无匹配的高危复习卡片。先去阅读或刷题中收藏几道易错题，再回来开启听觉冲刺吧！"
                    if zh
                    else "No matching review cards are queued yet. Stage a few tricky questions from Chat or Reading, then start your hands-free audio recall!"
                ),
                "pause_seconds": 0.0,
            }
        )
        return {
            "title": title,
            "mode": "daily_mistakes",
            "language": "zh" if zh else "en",
            "item_count": 0,
            "cram_only": is_cram,
            "exam_date": clean_exam_date,
            "targeted_entry_ids": [],
            "segments": segments,
            "estimated_seconds": 12,
        }

    intro_text = (
        (
            f"考前冲刺听觉自测开始（目标日期 {clean_exam_date or '考前'}，纯冲刺模式不扰动 FSRS 记忆调度）。本次精准锁定 {len(rows)} 道最易遗忘的高危卡片，每题读完停顿 3.5 秒，请先在脑中主动回忆。"
            if is_cram
            else f"欢迎来到 3 分钟主动回忆时间。本次共精选 {len(rows)} 道高频易错题。每道题读完后将留出 3.5 秒思考停顿，请先在脑中作答。"
        )
        if zh
        else (
            f"Starting your 3-minute exam-day cram audio ({clean_exam_date or 'exam prep'}, cram-only mode — zero FSRS schedule distortion). We targeted {len(rows)} highest-risk cards with a 3.5-second recall pause after each prompt."
            if is_cram
            else f"Welcome to your 3-minute active-pause recall session. We have {len(rows)} priority questions. After each prompt, take 3.5 seconds to recall the answer before the reveal."
        )
    )
    segments.append(
        {
            "id": "intro",
            "kind": "intro",
            "text": intro_text,
            "pause_seconds": 1.0,
        }
    )

    for idx, row in enumerate(rows, start=1):
        q_clean = _strip_markdown_for_speech(
            row.get("question", ""), language=language, max_chars=220
        )
        ans_clean = _strip_markdown_for_speech(
            row.get("correct_answer", ""), language=language, max_chars=180
        )
        exp_clean = _strip_markdown_for_speech(
            row.get("explanation", ""), language=language, max_chars=220
        )
        cite = str(row.get("citation") or "").strip()

        prompt_text = (
            f"第 {idx} 题：{q_clean}"
            if zh
            else f"Question {idx}: {q_clean}"
        )
        segments.append(
            {
                "id": f"q_{idx}",
                "kind": "prompt",
                "entry_id": row.get("id"),
                "citation": cite,
                "text": prompt_text,
                "pause_seconds": _DEFAULT_PAUSE_SECONDS,
            }
        )
        reveal_body = f"{ans_clean}" + (f"。关键解析：{exp_clean}" if (zh and exp_clean) else (f". Key takeaway: {exp_clean}" if exp_clean else ""))
        reveal_text = (
            f"揭晓第 {idx} 题答案：{reveal_body}"
            if zh
            else f"Answer {idx}: {reveal_body}"
        )
        segments.append(
            {
                "id": f"a_{idx}",
                "kind": "reveal",
                "entry_id": row.get("id"),
                "citation": cite,
                "text": reveal_text,
                "pause_seconds": 1.2,
            }
        )

    segments.append(
        {
            "id": "outro",
            "kind": "outro",
            "text": (
                "本次 3 分钟主动回忆结束。答错的题目可以在练习本中继续巩固。"
                if zh
                else "That wraps up your 3-minute active recall brief. Any card you missed is ready in your Practice deck."
            ),
            "pause_seconds": 0.0,
        }
    )

    total_chars = sum(len(s["text"]) for s in segments)
    total_pauses = sum(float(s.get("pause_seconds") or 0.0) for s in segments)
    chars_per_sec = 4.2 if zh else 13.5
    est_sec = max(20, int(round(total_chars / chars_per_sec + total_pauses)))
    return {
        "title": title,
        "mode": "daily_mistakes",
        "language": "zh" if zh else "en",
        "item_count": len(rows),
        "cram_only": is_cram,
        "exam_date": clean_exam_date,
        "targeted_entry_ids": [int(r["id"]) for r in rows if r.get("id") is not None],
        "segments": segments,
        "estimated_seconds": est_sec,
    }


def _script_to_tts_text(segments: list[dict[str, Any]]) -> str:
    """Plain concatenated script text for cache key fingerprinting (real pauses are digital silence)."""
    parts: list[str] = []
    for seg in segments:
        txt = str(seg.get("text") or "").strip()
        if txt:
            parts.append(txt)
    return "\n\n".join(parts)


async def _synthesize_via_unified_engine(
    *,
    segments: list[dict[str, Any]],
    language: str,
    voice: str | None,
    directory: Path,
    brief_id: str,
    tts_caller: TtsSynthesizer | None,
) -> None:
    """Delegate audio brief synthesis to the unified AudioOverview 2.0 synthesizer & stitcher."""
    from deeptutor.capabilities.audio_overview.audio_stitch import (
        PAUSE_EXAM_DRILL_MS,
        stitch_segments_to_wav,
    )
    from deeptutor.capabilities.audio_overview.synthesizer import (
        SynthSegmentInput,
        synthesize_episode_segments,
    )
    from deeptutor.services.media_budget import publish_audio

    synth_inputs: list[SynthSegmentInput] = []
    for idx, seg in enumerate(segments):
        txt = str(seg.get("text") or "").strip()
        if not txt:
            continue
        raw_pause_s = float(seg.get("pause_seconds") or 0.0)
        kind = str(seg.get("kind") or "monologue")
        pause_ms = (
            PAUSE_EXAM_DRILL_MS
            if (kind == "prompt" or raw_pause_s >= 2.5)
            else int(round(max(0.0, raw_pause_s) * 1000))
        )
        synth_inputs.append(
            SynthSegmentInput(
                index=len(synth_inputs),
                speaker="host" if kind != "reveal" else "expert",
                display_text=txt,
                spoken_text=txt,
                kind="drill_prompt" if kind == "prompt" else ("drill_answer" if kind == "reveal" else "monologue"),
                pause_after_ms=pause_ms,
            )
        )
    if not synth_inputs:
        raise ValueError("No speakable segments in audio brief.")

    custom_speech = None
    if tts_caller is not None:

        async def custom_speech(text: str, **kwargs: Any) -> tuple[bytes, str]:
            return await tts_caller(text, kwargs.get("voice") or voice)

    res = await synthesize_episode_segments(
        segments=synth_inputs,
        language=language,
        pedagogy_mode="exam_drill",
        workspace_output_dir=directory,
        episode_id=f"brief_{brief_id}",
        speech_func=custom_speech,
        host_voice_override=voice,
        expert_voice_override=voice,
    )
    tmp_wav = directory / f".{brief_id}.stitched.wav"
    await asyncio.to_thread(stitch_segments_to_wav, res.segments_pcm, tmp_wav)
    try:
        wav_bytes = tmp_wav.read_bytes()
    finally:
        tmp_wav.unlink(missing_ok=True)
    await asyncio.to_thread(publish_audio, directory / f"{brief_id}.wav", wav_bytes)


async def generate_active_pause_audio_brief(
    *,
    mode: AudioBriefMode,
    db_path: Path,
    reading_store: Any | None = None,
    material_id: str = "",
    language: str = "zh",
    voice: str | None = None,
    synthesize_audio: bool = True,
    synthesis_timeout_seconds: float = 15.0,
    cache_dir: Path | None = None,
    tts_caller: TtsSynthesizer | None = None,
    entry_ids: list[int] | None = None,
    exam_date: str = "",
    cram_only: bool = False,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Generate structured Pimsleur audio brief + cached MP3/WAV with automatic 3-tier fallback."""
    if mode == "paper":
        raise ValueError("Paper audio brief has been retired; use daily_mistakes mode.")
    script = await asyncio.to_thread(
            build_daily_mistakes_pimsleur_script,
            db_path,
            language=language,
            material_id=material_id,
            entry_ids=entry_ids,
            exam_date=exam_date,
            cram_only=cram_only,
            allowed_material_ids=allowed_material_ids,
        )

    from deeptutor.services.media_budget import audio_cache_prune
    from deeptutor.services.model_router.budget import BudgetExceeded

    full_speech = _script_to_tts_text(script["segments"])
    if len(full_speech) > 40_000:
        raise ValueError("Audio overview exceeds 40,000 characters")
    brief_id = hashlib.sha256(
        f"v2:{mode}:{material_id}:{script['language']}:{voice or ''}:{exam_date}:{int(bool(cram_only))}:{entry_ids or []}:{full_speech}".encode(
            "utf-8"
        )
    ).hexdigest()[:24]

    cdir = Path(cache_dir) if cache_dir is not None else _audio_cache_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(audio_cache_prune, cdir)
    mp3_path = cdir / f"{brief_id}.mp3"
    wav_path = cdir / f"{brief_id}.wav"

    audio_available = False
    voice_tier = "browser_web_speech"
    fallback_reason = ""
    cached_hit = False

    if script["item_count"] > 0 and (mp3_path.is_file() or wav_path.is_file()):
        audio_available = True
        voice_tier = "cached_audio"
        cached_hit = True
    elif synthesize_audio and script["item_count"] > 0:
        try:
            coro = _synthesize_via_unified_engine(
                segments=script["segments"],
                language=script["language"],
                voice=voice,
                directory=cdir,
                brief_id=brief_id,
                tts_caller=tts_caller,
            )
            if synthesis_timeout_seconds and synthesis_timeout_seconds > 0:
                await asyncio.wait_for(coro, timeout=float(synthesis_timeout_seconds))
            else:
                await coro
            audio_available = True
            voice_tier = "configured_tts"
        except BudgetExceeded:
            raise
        except TimeoutError:
            fallback_reason = (
                "Server TTS timed out; using browser Web Speech."
            )
        except Exception as exc_t1:
            fallback_reason = (
                f"Server TTS unavailable ({type(exc_t1).__name__}); using browser Web Speech."
            )

    return {
        **script,
        "brief_id": brief_id,
        "audio_available": audio_available,
        "audio_url": f"/api/question-notebook/practice/audio-brief/{brief_id}/audio" if audio_available else "",
        "voice_tier": voice_tier,
        "cached": cached_hit,
        "fallback_reason": fallback_reason,
    }


def resolve_cached_audio_brief_file(
    brief_id: str,
    *,
    cache_dir: Path | None = None,
) -> tuple[Path, str] | None:
    """Safely look up a cached audio brief file by hex brief_id (zero path traversal)."""
    if not _SAFE_BRIEF_ID_RE.fullmatch(brief_id or ""):
        return None
    cdir = (Path(cache_dir) if cache_dir is not None else _audio_cache_dir()).resolve()
    if not cdir.exists():
        return None
    from deeptutor.services.media_budget import audio_cache_prune

    audio_cache_prune(cdir)
    for ext, mime in ((".mp3", "audio/mpeg"), (".wav", "audio/wav")):
        cand = (cdir / f"{brief_id}{ext}").resolve()
        if cand.is_relative_to(cdir) and cand.is_file():
            import os

            try:
                os.utime(cand)
            except FileNotFoundError:
                continue
            return cand, mime
    return None
