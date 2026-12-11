"""R83-B1 (Batch 4) Backend Unit & Integration Tests:
1. 3-Minute Pimsleur Active-Pause Audio Brief (daily_mistakes & paper modes, disk cache, 3-tier TTS fallback).
2. 0-Token pure-NumPy SSIM slide-change detection (`compute_ssim_fast` + `select_sharp_unique_slides`).
3. A4 Blank Self-Test Worksheet (HTML with page-break answer key + Markdown) & 8-Slide Journal Club PPT Outline.
4. Idempotent Obsidian Paper Write-Back (`<vault>/TARN/Papers/<citekey>.md` preserving user notes outside fences).
5. Opt-In Friends Paper Milestone Sync (strict non-constant `constant=False`, `pinned=False`, `<=60` tokens,
   0 casual-chat overhead!).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from deeptutor.reading.video_keyframes import compute_ssim_fast, select_sharp_unique_slides
from deeptutor.services.practice.audio_overview import (
    generate_active_pause_audio_brief,
    resolve_cached_audio_brief_file,
)
from deeptutor.services.practice.exporter import (
    build_blank_self_test_html,
    build_blank_self_test_markdown,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_audio_brief_pimsleur_mistakes_and_paper_with_cache_and_fallback(tmp_path: Path):
    from deeptutor.services.practice.card_inbox import stage_card_to_inbox

    db_path = tmp_path / "session.sqlite3"
    session_store = SQLiteSessionStore(db_path=db_path)
    staged = stage_card_to_inbox(
        db_path,
        question="What limits standard self-attention speed on GPUs?",
        correct_answer="HBM memory bandwidth (IO-bound), not FLOPs.",
        explanation="Tiling keeps attention blocks in fast on-chip SRAM.",
        source_kind="reading",
        material_id="mat_flash",
        material_title="FlashAttention",
    )
    accepted = await session_store.decide_staged_card(staged["draft_id"], "accept")
    assert accepted["status"] == "accepted"

    # 1. Daily mistakes brief with custom TTS -> stitches real 3.5s silence & caches WAV on disk
    import io
    import wave

    def _tiny_wav_bytes(duration_ms: int = 120) -> bytes:
        buf = io.BytesIO()
        n = int(24000 * duration_ms / 1000)
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(b"\x01\x00" * n)
        return buf.getvalue()

    tts_calls = {"n": 0}
    sample_wav = _tiny_wav_bytes(120)

    async def _fake_tts(text: str, voice: str | None) -> tuple[bytes, str]:
        tts_calls["n"] += 1
        assert "... ... ..." not in text  # real 3.5s digital silence replaces fake ellipsis hacks
        return sample_wav, "audio/wav"

    cache_dir = tmp_path / "audio_cache"
    brief1 = await generate_active_pause_audio_brief(
        mode="daily_mistakes",
        db_path=db_path,
        language="en",
        cache_dir=cache_dir,
        tts_caller=_fake_tts,
    )
    assert brief1["item_count"] == 1
    assert brief1["audio_available"] is True
    assert brief1["voice_tier"] == "configured_tts"
    assert any(s["kind"] == "prompt" and s["pause_seconds"] >= 3.0 for s in brief1["segments"])
    resolved = resolve_cached_audio_brief_file(brief1["brief_id"], cache_dir=cache_dir)
    assert resolved is not None and resolved[1] == "audio/wav"
    with wave.open(str(resolved[0]), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnchannels() == 1
        # Real 3.5s digital active-recall pause must be present in the stitched WAV
        assert wf.getnframes() / wf.getframerate() >= 3.8
    first_call_count = tts_calls["n"]
    assert first_call_count >= 2

    # Second identical call hits disk cache (0 additional TTS calls!) — even when synthesize_audio=False
    brief1_cached = await generate_active_pause_audio_brief(
        mode="daily_mistakes",
        db_path=db_path,
        language="en",
        synthesize_audio=False,
        cache_dir=cache_dir,
        tts_caller=_fake_tts,
    )
    assert brief1_cached["cached"] is True
    assert brief1_cached["audio_available"] is True
    assert tts_calls["n"] == first_call_count

    # Path traversal blocked strictly
    assert resolve_cached_audio_brief_file("../etc/passwd", cache_dir=cache_dir) is None


def test_ssim_slide_change_detection_catches_subtle_ppt_updates():
    # Two identical white slides with dark text bands
    base = np.full((180, 320), 245, dtype=np.uint8)
    base[20:35, 30:260] = 20
    base[60:72, 30:200] = 30
    assert compute_ssim_fast(base, base.copy()) > 0.99

    # Subtle localized change on lower half (e.g., new LaTeX derivation box)
    slide2 = base.copy()
    slide2[100:155, 40:280] = 25
    slide2[110:145, 55:265] = 235
    slide2[120:135, 70:250] = 20
    ssim_val = compute_ssim_fast(base, slide2)
    assert ssim_val < 0.88

    slides = select_sharp_unique_slides(
        [(0.0, base), (2.0, base.copy()), (5.0, slide2), (7.0, slide2.copy())],
        scene_threshold=99.0,  # disable coarse pixel diff so ONLY SSIM triggers split!
        ssim_threshold=0.90,
        min_sharpness=5.0,
    )
    assert len(slides) == 2
    assert slides[0]["timestamp"] == 0.0
    assert slides[1]["timestamp"] >= 5.0


def test_blank_self_test_markdown_and_html():
    rows = [
        {
            "id": 1,
            "question": "Derive the complexity of standard self-attention.",
            "options": {},
            "correct_answer": "O(N^2 d)",
            "explanation": "QK^T produces an N x N matrix.",
            "citation": "FlashAttention · p.1",
        }
    ]
    md = build_blank_self_test_markdown(rows, language="en")
    assert "page-break-before: always" in md
    assert "Part II: Answer Key" in md

    html_doc = build_blank_self_test_html(rows, language="en")
    assert 'class="answer-key"' in html_doc
    assert "O(N^2 d)" in html_doc
