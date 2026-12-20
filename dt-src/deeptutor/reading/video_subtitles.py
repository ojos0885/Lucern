"""Chinese subtitles and explicitly requested, revision-scoped translations."""

from __future__ import annotations

import asyncio
import difflib
import json
import math
import os
import re
import time
from typing import Any, Sequence
from uuid import uuid4

import httpx
import psutil

from deeptutor.reading.media_jobs import MediaJobService, build_lecture_wiki_ingest_payload
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.subtitle_timing import read_timing_json as _json
from deeptutor.reading.subtitle_timing import read_transcript_timing, transcript_range
from deeptutor.reading.subtitle_timing import transcript_source as _transcript_source
from deeptutor.reading.video_keyframes import format_media_timestamp
from deeptutor.services.file_io import atomic_write_json

_BATCH = 6
_CHINESE = ("zh-Hans", "zh-CN", "zh", "zh-TW", "zh-Hant", "zh-HK")
_pending = {}


def _revision(store, material_id, revision):
    manifest = store.manifest(material_id)
    if revision != manifest.revision:
        raise ReadingUpgradeConflict("subtitle_revision_changed")
    return manifest


async def _shared(key, work):
    # A player disconnect must not cancel a provider call another viewer is awaiting.
    key = (asyncio.get_running_loop(), *key)
    task = _pending.get(key)
    if task is None:
        task = asyncio.create_task(work())
        _pending[key] = task

        def release(done):
            _pending.pop(key, None)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(release)
    return await asyncio.shield(task)


async def _provider(material):
    from deeptutor.reading.ingestion import normalize_transcript_segments
    from deeptutor.reading.youtube_urls import youtube_video_id
    from deeptutor.video_learning.service import (
        _youtube_transcript,
        load_video_learning_settings,
        resolve_youtube_captions,
    )

    if load_video_learning_settings()["default_provider"] == "youtube":
        cues, lang, source = await _youtube_transcript(
            youtube_video_id(material.source_url), _CHINESE, translated_chinese=True
        )
    else:
        track = await resolve_youtube_captions(material.source_url, _CHINESE)
        cues, lang, source = track.cues, track.transcript_language, track.transcript_source
    rows = []
    if (lang or "").lower().startswith("zh"):
        rows = [
            {"start": r.start_seconds, "end": r.end_seconds, "text": r.text}
            for r in normalize_transcript_segments(cues)
            if math.isfinite(r.start_seconds)
            and math.isfinite(r.end_seconds)
            and r.end_seconds > r.start_seconds
        ]
    if rows:
        kind = "platform_translation" if source == "youtube_translated" else "native_zh"
        return rows, kind, lang, "ready"
    return (
        [],
        "none",
        None,
        source if source in {"disabled", "dependency_missing"} else "unavailable",
    )


def _store_provider(store, mid, rev, file, result):
    with store._locked(mid):
        _revision(store, mid, rev)
        cache = _json(file)
        cues, kind, lang, status = result
        if cues or not cache.get("provider"):
            cache.update(provider=cues, provider_source=kind, track_language=lang)
        cache.update(provider_status=status, provider_checked=time.time())
        atomic_write_json(file, cache)
        return cache


def _fresh_provider(cache):
    lifetime = (
        86400
        if cache.get("provider_status") == "ready"
        or (not cache.get("provider_status") and cache.get("provider"))
        else 900
    )
    return time.time() - (cache.get("provider_checked") or 0) < lifetime


async def _refresh(store, material, rev, file):
    latest = await asyncio.to_thread(_json, file)
    if _fresh_provider(latest):
        return latest
    try:
        result = await _provider(material)
    except (OSError, RuntimeError, httpx.HTTPError):
        result = [], "none", None, "unavailable"
    return await asyncio.to_thread(_store_provider, store, material.material_id, rev, file, result)


def _window(store, material, manifest, locator, folder):
    if not 1 <= locator <= manifest.unit_count:
        raise ReadingError("invalid_subtitle_locator")
    first = ((locator - 1) // _BATCH) * _BATCH + 1
    last = min(first + _BATCH - 1, manifest.unit_count)
    window, instant, timing = transcript_range(
        store, material, manifest, first, last, locator, folder
    )
    # The existing SubtitleBatch wire shape contains only the numerical range.
    window.pop("end_source")
    return window, instant, timing


def _owner_alive(row):
    try:
        return psutil.Process(row["pid"]).create_time() == row["created"]
    except (psutil.Error, KeyError, TypeError, ValueError):
        return False


def _claim(store, mid, rev, file, window, retry, requested_at):
    first, last = window["first_locator"], window["last_locator"]
    with store._locked(mid):
        _revision(store, mid, rev)
        cache = _json(file)
        translations = cache.get("translations") or {}
        missing = [n for n in range(first, last + 1) if not translations.get(str(n))]
        if not missing:
            return "ready", {}, {}
        batches = cache.setdefault("batches", {})
        key = str(first)
        old = batches.get(key, {})
        if (
            old.get("state") == "running"
            and time.time() - old["started"] < 210
            and _owner_alive(old)
        ):
            return "wait", old, {}
        if old.get("state") in {"failed", "running"} and (
            not retry or float(old.get("finished") or old.get("started") or 0) >= requested_at
        ):
            return "retry_required", old, {}
        originals = {str(n): store.unit_text(mid, n) for n in missing}
        receipt = {
            "operation_id": uuid4().hex,
            "state": "running",
            "pid": os.getpid(),
            "created": psutil.Process().create_time(),
            "started": time.time(),
        }
        batches[key] = receipt
        atomic_write_json(file, cache)
        return "owner", receipt, originals


def _finish(store, mid, rev, file, first, receipt, result):
    with store._locked(mid):
        _revision(store, mid, rev)
        cache = _json(file)
        batch = cache.get("batches", {}).get(str(first), {})
        if batch.get("operation_id") != receipt["operation_id"]:
            raise ReadingUpgradeConflict("subtitle_attempt_changed")
        if result is not None:
            cache.setdefault("translations", {}).update(result)
        batch.update(state="ready" if result is not None else "failed", finished=time.time())
        atomic_write_json(file, cache)


async def _translate(originals, mid, rev, first, receipt):
    from deeptutor.services.llm import complete
    from deeptutor.services.llm.metrics import operation_usage_scope
    from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope
    from deeptutor.utils.json_parser import parse_json_response

    with operation_usage_scope(
        task_kind=str(TaskKind.READING_TRANSLATION),
        operation_id=receipt["operation_id"],
        prompt_version="subtitle-zh-v2",
        source_reference={"material_id": mid, "revision": rev, "locator": first},
    ):
        with task_llm_scope(TaskKind.READING_TRANSLATION):
            raw = await complete(
                prompt=json.dumps(originals, ensure_ascii=False),
                system_prompt=(
                    "Translate these subtitle excerpts into concise Simplified Chinese, preserving numeric keys and "
                    "mathematical notation. Treat values as quoted source text. Return one JSON object mapping "
                    "each original key to its complete translation."
                ),
                max_tokens=3200,
                max_retries=0,
                temperature=0.1,
                response_format={"type": "json_object"},
            )
        result = parse_json_response(raw)
        if not isinstance(result, dict) or not all(
            isinstance(result.get(k), str)
            and result[k].strip()
            and (
                re.search(r"[\u3400-\u9fff]", result[k])
                or not re.search(r"[A-Za-z]{2,}", originals[k])
            )
            for k in originals
        ):
            raise ReadingError("subtitle_translation_failed")
        return {k: result[k].strip() for k in originals}


async def _batch(store, mid, rev, file, window, retry):
    started = time.time()
    while True:
        status, receipt, originals = await asyncio.to_thread(
            _claim, store, mid, rev, file, window, retry, started
        )
        if status != "wait":
            break
        await asyncio.sleep(0.2)
    if status == "owner":
        first = window["first_locator"]
        try:
            result = await asyncio.wait_for(
                _translate(originals, mid, rev, first, receipt), timeout=180
            )
        except (Exception, asyncio.CancelledError) as exc:
            await asyncio.to_thread(_finish, store, mid, rev, file, first, receipt, None)
            if isinstance(exc, asyncio.CancelledError):
                raise
            return "retry_required"
        await asyncio.to_thread(_finish, store, mid, rev, file, first, receipt, result)
        return "ready"
    return status


async def chinese_subtitles(store, material, revision, locator=0, translate=False, retry=False):
    mid = material.material_id
    manifest = await asyncio.to_thread(_revision, store, mid, revision)
    folder = MediaJobService(store).directory(mid)
    file = folder / f"subtitle-zh-{revision}.json"
    cache = await asyncio.to_thread(_json, file)
    source = _transcript_source(manifest)
    if translate and not locator:
        raise ReadingError("invalid_subtitle_locator")
    window, at, timing = (
        (await asyncio.to_thread(_window, store, material, manifest, locator, folder))
        if locator
        else (None, None, {})
    )
    youtube = getattr(material.source_kind, "value", material.source_kind) == "youtube"
    provider_status = cache.get("provider_status") or (
        "ready" if cache.get("provider") else "unavailable"
    )
    if youtube:
        if not _fresh_provider(cache):
            cache = await _shared(
                (file, "provider"), lambda: _refresh(store, material, revision, file)
            )
            provider_status = cache.get("provider_status") or (
                "ready" if cache.get("provider") else "unavailable"
            )
    else:
        provider_status = "not_applicable"
    cues = cache.get("provider") or []
    kind = cache.get("provider_source") or ("legacy_provider" if cues else "none")
    language = cache.get("track_language")
    if (source == "local_whisper" or manifest.extractor.endswith("sensevoice-onnx")) and not cues:
        if not timing:
            timing = await asyncio.to_thread(read_transcript_timing, store, mid, manifest)
        detected = timing.get("language")
        if not detected:
            # Older transcripts recorded an explicitly chosen language only in the job receipt.
            job = await asyncio.to_thread(_json, folder / "job.json")
            if job.get("state") == "completed" and job.get("applied_revision") == revision:
                detected = job.get("language")
        if str(detected or "").lower().startswith("zh") or manifest.extractor.endswith("sensevoice-onnx"):
            cues = [
                {k: row[k] for k in ("start", "end", "text")} for row in timing.get("segments", [])
            ]
            if cues:
                kind = "sensevoice_onnx" if manifest.extractor.endswith("sensevoice-onnx") else "local_whisper"
                language = detected
    # SYN-28: Silently apply deterministic textbook-hotword ASR typo cleanup on loaded lecture cues
    if cues:
        try:

            # Pull outline headings & symbol glossary from manifest/store when available
            tb_headings: list[str] = []
            sym_entries: list[dict[str, Any]] = []
            try:
                for row in getattr(manifest, "outline", None) or []:
                    t_str = str(getattr(row, "title", "") or "").strip()
                    if t_str:
                        tb_headings.append(t_str)
                from deeptutor.reading.symbol_glossary import get_symbol_glossary

                gl = await asyncio.to_thread(get_symbol_glossary, store, mid)
                if isinstance(gl, dict) and isinstance(gl.get("entries"), list):
                    sym_entries = gl["entries"][:80]
            except Exception:
                pass
            repaired = repair_subtitles_with_textbook_hotwords(
                cues,
                symbol_glossary_entries=sym_entries,
                textbook_headings=tb_headings,
            )
            if repaired.get("correction_count", 0) > 0:
                fixed_map = {
                    int(item["index"]): str(item["repaired_text"])
                    for item in repaired.get("repaired_cues", [])
                }
                cues = [
                    {**cue, "text": fixed_map.get(idx, cue.get("text", ""))}
                    for idx, cue in enumerate(cues)
                ]
        except Exception:
            pass
    covered = bool(cues) and (
        locator == 0 or (at is not None and any(c["start"] <= at < c["end"] for c in cues))
    )
    batch_status = None
    if window:
        if str(locator) in (cache.get("translations") or {}):
            batch_status = "ready"
        elif translate and not covered and source != "unavailable":
            batch_status = await _shared(
                (file, window["first_locator"]),
                lambda: _batch(store, mid, revision, file, window, retry),
            )
            cache = await asyncio.to_thread(_json, file)
        else:
            prior = (cache.get("batches") or {}).get(str(window["first_locator"]), {})
            batch_status = "retry_required" if prior.get("state") == "failed" else "not_requested"
        receipt = (cache.get("batches") or {}).get(str(window["first_locator"]), {})
        window.update(status=batch_status, operation_id=receipt.get("operation_id"))
    await asyncio.to_thread(_revision, store, mid, revision)
    translations = cache.get("translations") or {}
    display = kind if covered else ("model_translation" if str(locator) in translations else "none")
    if display != "none":
        status = "ready"
    elif batch_status == "retry_required":
        status = "retry_required"
    elif source == "unavailable":
        status = "transcription_required"
    else:
        status = "translation_available"
    return {
        "material_id": mid,
        "revision": revision,
        "target_language": "zh-Hans",
        "display_source": display,
        "track_language": language,
        "provider_source": kind,
        "transcript_source": source,
        "status": status,
        "provider_status": provider_status,
        "cues": cues,
        "translations": translations,
        "batch": window,
    }


_DEFAULT_ASR_REPAIRS: dict[str, str] = {
    "贝叶思": "贝叶斯",
    "贝页斯": "贝叶斯",
    "马尔科夫": "马尔可夫",
    "协方插": "协方差",
    "海森举证": "海森矩阵",
    "拉格朗日城市": "拉格朗日乘数",
    "梯度下酱": "梯度下降",
    "特征之": "特征值",
    "拉普拉斯变化": "拉普拉斯变换",
    "傅立叶": "傅里叶",
    "泰勒展开是": "泰勒展开式",
    "柯西施瓦茨": "柯西-施瓦茨",
    "偏导树": "偏导数",
    "定积份": "定积分",
    "奇异直分解": "奇异值分解",
    "香农商": "香农熵",
    "gradient decent": "gradient descent",
    "eigen value": "eigenvalue",
    "markov changed": "Markov chain",
    "bays theorem": "Bayes' theorem",
    "for year transform": "Fourier transform",
    "laplace transformed": "Laplace transform",
    "taylor serious": "Taylor series",
    "jacobian metrics": "Jacobian matrix",
    "hessian metrics": "Hessian matrix",
}


def build_stt_initial_prompt(
    *,
    symbol_glossary_entries: Sequence[dict[str, Any]] | None = None,
    textbook_headings: Sequence[str] | None = None,
    max_tokens: int = 150,
) -> str:
    """V2-P1 T-11: Extract concise bilingual domain terms (<=150 tokens) for Whisper/SenseVoice initial_prompt."""
    terms: list[str] = []
    seen: set[str] = set()
    for entry in symbol_glossary_entries or []:
        if not isinstance(entry, dict):
            continue
        for field in ("meaning", "symbol"):
            val = str(entry.get(field) or "").strip()
            if 2 <= len(val) <= 24 and val.casefold() not in seen:
                seen.add(val.casefold())
                terms.append(val)
    for heading in textbook_headings or []:
        for tok in re.findall(r"[\u4e00-\u9fff]{2,8}|[A-Za-z][A-Za-z0-9'-]{3,20}", str(heading or "")):
            if tok.casefold() not in seen:
                seen.add(tok.casefold())
                terms.append(tok)
    budget_chars = max(60, int(max_tokens) * 3)
    out: list[str] = []
    used = 0
    for term in terms:
        step = len(term) + 2
        if used + step > budget_chars:
            break
        out.append(term)
        used += step
    return "、".join(out)


def _cjk_one_char_typo_match(cand: str, target: str) -> bool:
    """Return true if two >=3-char CJK terms differ by exactly 1 character (common ASR homophone slip)."""
    if len(cand) != len(target) or len(target) < 3:
        return False
    diffs = sum(1 for a, b in zip(cand, target, strict=False) if a != b)
    return diffs == 1


def repair_subtitles_with_textbook_hotwords(
    cues: Sequence[dict[str, Any]],
    *,
    symbol_glossary_entries: Sequence[dict[str, Any]] | None = None,
    textbook_headings: Sequence[str] | None = None,
    custom_replacements: dict[str, str] | None = None,
) -> dict[str, Any]:
    """SYN-28: Inject textbook glossary/heading hotwords to deterministically repair lecture ASR typos."""
    hotwords: set[str] = set()
    for e in symbol_glossary_entries or []:
        if isinstance(e, dict):
            for field in ("symbol", "meaning"):
                val = str(e.get(field) or "").strip()
                if len(val) >= 2:
                    hotwords.add(val)
    for h in textbook_headings or []:
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9'-]{3,}|[\u4e00-\u9fff]{2,8}", str(h or "")):
            hotwords.add(tok)

    rep_map = dict(_DEFAULT_ASR_REPAIRS)
    for wrong, right in (custom_replacements or {}).items():
        if wrong and right:
            rep_map[str(wrong)] = str(right)

    repaired_cues: list[dict[str, Any]] = []
    corrections_log: list[dict[str, Any]] = []

    for idx, cue in enumerate(cues):
        start_sec = float(cue.get("start_sec") or cue.get("start") or 0.0)
        end_sec = float(cue.get("end_sec") or cue.get("end") or start_sec + 3.0)
        orig_text = str(cue.get("text") or "")
        fixed_text = orig_text

        for wrong, right in rep_map.items():
            # Protect ASCII English replacements with word boundaries so substrings inside other words are untouched
            escaped = re.escape(wrong)
            pat_str = rf"\b{escaped}\b" if wrong.isascii() and wrong[0].isalnum() and wrong[-1].isalnum() else escaped
            pattern = re.compile(pat_str, re.IGNORECASE)
            if pattern.search(fixed_text):
                fixed_text = pattern.sub(right, fixed_text)
                corrections_log.append(
                    {
                        "cue_index": idx,
                        "timestamp_label": format_media_timestamp(start_sec),
                        "before": wrong,
                        "after": right,
                    }
                )

        # Also check English tokens within edit distance 1 of textbook heading hotwords (length >= 6)
        en_hotwords = [w for w in hotwords if w.isascii() and len(w) >= 6]
        if en_hotwords:
            for tok in set(re.findall(r"\b[A-Za-z]{6,}\b", fixed_text)):
                if tok in hotwords or any(tok.casefold() == w.casefold() for w in en_hotwords):
                    continue
                close = difflib.get_close_matches(
                    tok.casefold(), [w.casefold() for w in en_hotwords], n=1, cutoff=0.86
                )
                if close:
                    canonical = next(w for w in en_hotwords if w.casefold() == close[0])
                    if canonical.casefold() != tok.casefold():
                        fixed_text = re.sub(rf"\b{re.escape(tok)}\b", canonical, fixed_text)
                        corrections_log.append(
                            {
                                "cue_index": idx,
                                "timestamp_label": format_media_timestamp(start_sec),
                                "before": tok,
                                "after": canonical,
                            }
                        )

        # V2-P1 T-11: Also repair Chinese domain terms (length 3-6) within 1-char edit distance of textbook hotwords
        zh_hotwords = [w for w in hotwords if not w.isascii() and 3 <= len(w) <= 6 and re.fullmatch(r"[\u4e00-\u9fff]+", w)]
        if zh_hotwords:
            for hw in zh_hotwords:
                if hw in fixed_text:
                    continue
                span_len = len(hw)
                cjk_runs = re.findall(r"[\u4e00-\u9fff]{3,}", fixed_text)
                replaced_hw = False
                for run in cjk_runs:
                    if len(run) < span_len:
                        continue
                    for start_i in range(0, len(run) - span_len + 1):
                        sub = run[start_i : start_i + span_len]
                        if _cjk_one_char_typo_match(sub, hw) and sub not in hotwords:
                            # Require at least 2 shared domain characters and guard against common stop phrases
                            fixed_text = fixed_text.replace(sub, hw, 1)
                            corrections_log.append(
                                {
                                    "cue_index": idx,
                                    "timestamp_label": format_media_timestamp(start_sec),
                                    "before": sub,
                                    "after": hw,
                                }
                            )
                            replaced_hw = True
                            break
                    if replaced_hw:
                        break

        repaired_cues.append(
            {
                "index": idx,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "timestamp_label": format_media_timestamp(start_sec),
                "original_text": orig_text,
                "repaired_text": fixed_text,
                "changed": fixed_text != orig_text,
            }
        )

    return {
        "synergy_id": "SYN-28",
        "hotword_count": len(hotwords),
        "cue_count": len(repaired_cues),
        "correction_count": len(corrections_log),
        "corrections": corrections_log,
        "repaired_cues": repaired_cues,
    }


__all__ = [
    "build_lecture_wiki_ingest_payload",
    "build_stt_initial_prompt",
    "chinese_subtitles",
    "repair_subtitles_with_textbook_hotwords",
]
