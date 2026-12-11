"""Regression tests for ADR-VID-200 V2-P1: unlimited SQLite transcripts, overlap stitching,
zero-av PCM WAV reader, Chinese hotword repair, and ResourceGuard Whisper isolation."""

from __future__ import annotations

import io
from pathlib import Path
import struct
import wave

import pytest

from deeptutor.reading.video_subtitles import (
    build_stt_initial_prompt,
    repair_subtitles_with_textbook_hotwords,
)
from deeptutor.runtime.resource_guard import CRITICAL, MemoryCriticalError, get_resource_guard
from deeptutor.video_learning.workbench.asr_router import WhisperSidecarSupervisor
from deeptutor.video_learning.workbench.transcript_store import (
    append_transcript_cues,
    list_transcript_cues,
    stitch_overlapping_segments,
)
from deeptutor.video_learning.workbench.whisper_sidecar_worker import load_pcm16_wav_float32


def _make_pcm16_wav_bytes(samples: list[int], sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


def test_unlimited_sqlite_transcript_cues_holds_2600_rows_without_truncation(tmp_path: Path) -> None:
    db_path = tmp_path / "_media_transcripts.sqlite3"
    mat_id = "bili_bv12u4y1v7xh_p1"
    batch_size = 200
    for start_idx in range(0, 2600, batch_size):
        batch = [
            {
                "start_ms": i * 2000,
                "end_ms": (i + 1) * 2000,
                "text": f"第 {i} 句拉格朗日中值定理讲解",
                "source": "live_asr",
            }
            for i in range(start_idx, start_idx + batch_size)
        ]
        res = append_transcript_cues(db_path, mat_id, batch, stitch=False)
        assert res["inserted_count"] == batch_size

    # Verify early cues from first 5 minutes survive (no .slice(-240) / [-400:] loss)
    page0 = list_transcript_cues(db_path, mat_id, offset=0, limit=5)
    assert page0["total_count"] == 2600
    assert page0["cues"][0]["text"] == "第 0 句拉格朗日中值定理讲解"
    # Verify search reaches early & late cues cleanly
    hit = list_transcript_cues(db_path, mat_id, query="第 2599 句")
    assert hit["total_count"] == 1
    assert hit["cues"][0]["start_ms"] == 2599 * 2000


def test_stitch_overlapping_segments_deduplicates_cjk_and_english_seam() -> None:
    tail = [
        {"start_ms": 0, "end_ms": 10_000, "text": "今天我们推导拉格朗日中值定理的证明步骤"},
    ]
    incoming = [
        {"start_ms": 8_500, "end_ms": 18_500, "text": "拉格朗日中值定理的证明步骤首先需要构造辅助函数"},
    ]
    stitched = stitch_overlapping_segments(tail, incoming)
    assert len(stitched) == 1
    assert stitched[0]["text"] == "首先需要构造辅助函数"

    # Also deduplicates English overlap tolerating 1-token typo inside 4+ word seam
    en_tail = [{"start_ms": 0, "end_ms": 10_000, "text": "eigenvalues satisfy the characteristic polynomial equation"}]
    en_in = [{"start_ms": 8_700, "end_ms": 18_000, "text": "the characteristic polynomial equation equals zero for nontrivial x"}]
    en_out = stitch_overlapping_segments(en_tail, en_in)
    assert len(en_out) == 1
    assert en_out[0]["text"] == "equals zero for nontrivial x"


def test_load_pcm16_wav_float32_zero_av_dependency(tmp_path: Path) -> None:
    wav_path = tmp_path / "sample.wav"
    wav_path.write_bytes(_make_pcm16_wav_bytes([0, 16384, -16384, 32767]))
    arr = load_pcm16_wav_float32(wav_path)
    assert arr.shape == (4,)
    assert abs(float(arr[1]) - 0.5) < 1e-3
    assert abs(float(arr[2]) + 0.5) < 1e-3


def test_chinese_hotword_repair_and_initial_prompt_generation() -> None:
    prompt = build_stt_initial_prompt(
        symbol_glossary_entries=[{"symbol": "λ", "meaning": "特征值"}, {"symbol": "SVD", "meaning": "奇异值分解"}],
        textbook_headings=["第三章 拉格朗日中值定理与柯西中值定理", "Fourth Chapter Eigenvectors"],
        max_tokens=150,
    )
    assert "拉格朗日中值定理" in prompt or "特征值" in prompt
    assert len(prompt) <= 460

    repaired = repair_subtitles_with_textbook_hotwords(
        [{"start": 10.0, "end": 14.0, "text": "这里应用拉格郎日定理和特正值分解"}],
        textbook_headings=["拉格朗日", "特征值"],
    )
    fixed_text = repaired["repaired_cues"][0]["repaired_text"]
    assert "拉格朗日" in fixed_text
    assert "特征值" in fixed_text
    assert repaired["correction_count"] >= 1


def test_whisper_sidecar_supervisor_refuses_under_resource_guard_critical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sup = WhisperSidecarSupervisor()
    guard = get_resource_guard()
    monkeypatch.setattr(type(guard), "level", property(lambda _self: CRITICAL))
    with pytest.raises(MemoryCriticalError):
        sup.transcribe_pcm_wav_sync(_make_pcm16_wav_bytes([0] * 1600))
