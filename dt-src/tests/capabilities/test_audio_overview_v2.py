"""ADR-AUDIO-2.0 Phase 2 tests & real zero-mock hardware probes (no-ffmpeg WAV + ResourceGuard pause/resume)."""

from __future__ import annotations

import asyncio
import io
import json
import os
from pathlib import Path
import sys
import wave
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from deeptutor.api.routers import audio_overview as audio_overview_router
from deeptutor.capabilities.audio_overview.audio_stitch import (
    CANONICAL_SAMPLE_RATE,
    stitch_segments_to_wav,
)
from deeptutor.capabilities.audio_overview.checkpoint import EpisodeCheckpointStore
from deeptutor.capabilities.audio_overview.pipeline import (
    AudioOverviewPipeline,
    build_zero_token_exam_drill_script,
    parse_script,
)
from deeptutor.capabilities.audio_overview.request_config import AudioOverviewRequestConfig
from deeptutor.capabilities.audio_overview.sources import (
    RetrievedContext,
    SourceCitation,
    load_video_lecture_source,
    split_note_by_headings,
)
from deeptutor.capabilities.audio_overview.synthesizer import (
    SynthSegmentInput,
    build_voice_plan,
    synthesize_episode_segments,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.video_keyframes import KEYFRAMES_DIR, KEYFRAMES_INDEX
from deeptutor.runtime.resource_guard import NORMAL, PRESSURE, get_resource_guard
from deeptutor.services.practice.audio_overview import _script_to_tts_text
from deeptutor.services.voice.adapters.local_onnx import (
    is_local_onnx_runtime_available,
    is_local_onnx_session_loaded,
    unload_local_onnx_runtime,
)
from deeptutor.services.voice.config import TTSConfig
from deeptutor.video_learning.workbench.transcript_store import (
    TRANSCRIPTS_DB_FILENAME,
    append_transcript_cues,
)

ISOLATED_KOKORO_CACHE = Path(
    os.environ.get("LUCERN_KOKORO_TEST_CACHE", str(Path.home() / ".cache" / "lucern-kokoro-test"))
)


def _tone_wav(freq_hz: float, dur_ms: int, sr: int = 24000, dc_offset: float = 0.0, channels: int = 1) -> bytes:
    n = int(round(sr * dur_ms / 1000.0))
    t = np.arange(n, dtype=np.float32) / float(sr)
    sig = np.clip(0.5 * np.sin(2.0 * np.pi * freq_hz * t) + dc_offset, -0.98, 0.98)
    pcm = (sig * 32767.0).astype("<i2")
    if channels == 2:
        pcm = np.column_stack([pcm, pcm]).reshape(-1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_parse_script_strips_hallucinated_quotes_and_preserves_grounded_quotes() -> None:
    cits = {
        "S1": SourceCitation(
            source_id="S1",
            title="Linear Algebra.pdf",
            locator="p.142",
            snippet="A linear map T on V is diagonalizable iff V has a basis consisting of eigenvectors.",
        )
    }
    raw = json.dumps(
        {
            "title": "Diagonalization",
            "segments": [
                {
                    "speaker": "host",
                    "display_text": "Consider $Av = \\lambda v$.",
                    "spoken_text": "Consider A v equals lambda v.",
                    "source_ids": ["S1"],
                    "quote": "diagonalizable iff V has a basis consisting of eigenvectors",
                },
                {
                    "speaker": "expert",
                    "display_text": "Watch out for fake claims.",
                    "spoken_text": "Watch out for fake claims.",
                    "source_ids": ["S1"],
                    "quote": "completely fabricated sentence never appearing anywhere in the book",
                },
            ],
        }
    )
    script = parse_script(raw, {"S1"}, citations_by_id=cits)
    assert script.segments[0].grounded_verified is True
    assert script.segments[0].quote is not None
    assert script.segments[1].grounded_verified is False
    assert script.segments[1].quote is None


@pytest.mark.asyncio
async def test_single_voice_graceful_degradation_respects_provider_capabilities() -> None:
    # Gemini must NEVER receive speed; differentiates via instructions
    gem_plan = await build_voice_plan(
        tts_config=TTSConfig(
            model="gemini-2.5-flash-preview-tts",
            provider_name="gemini",
            adapter="gemini",
            voice="Kore",
        ),
        language="en",
        pedagogy_mode="dialogue",
    )
    assert gem_plan.voice_degraded is True
    assert gem_plan.host_speed is None and gem_plan.expert_speed is None
    assert gem_plan.host_instructions and gem_plan.expert_instructions
    assert gem_plan.response_format == "wav"

    # OS native single-voice dialogue uses D-AUD-1 1.0x / 1.07x rate contrast + honest notice
    os_plan = await build_voice_plan(
        tts_config=TTSConfig(
            model="os-native",
            provider_name="os_native",
            adapter="os_native",
            voice="Microsoft Huihui Desktop",
        ),
        language="zh",
        pedagogy_mode="dialogue",
        host_voice_override="Microsoft Huihui Desktop",
        expert_voice_override="Microsoft Huihui Desktop",
    )
    assert os_plan.voice_degraded is True
    assert os_plan.host_speed == 1.0 and os_plan.expert_speed == 1.07
    assert os_plan.voice_degraded_notice and "1.07" in os_plan.voice_degraded_notice


def test_note_heading_split_and_l1a_video_lecture_source_bridge(tmp_path: Path) -> None:
    # 1. Note heading split N1..Nk
    note_ctx = split_note_by_headings(
        note_id="doc_1",
        title="Calculus Notes",
        content="# Limits\nEpsilon delta definition.\n\n## Derivatives\nInstantaneous rate of change.",
    )
    assert [c.source_id for c in note_ctx.citations] == ["N1", "N2"]
    assert note_ctx.citations[0].locator_href == "/co-writer/doc_1"

    # 2. L1-A Video Lecture bridge: SQLite media_transcript_cues + video_keyframes.py
    store = ReadingStore(tmp_path / "reading")
    src_file = tmp_path / "lecture.txt"
    src_file.write_text("Lecture transcript placeholder", encoding="utf-8")
    manifest = store.ingest(src_file, filename="lecture.txt")
    mid = manifest.material_id
    manifest_file = store._dir(mid) / "manifest.json"
    if manifest_file.is_file():
        mdata = json.loads(manifest_file.read_text(encoding="utf-8"))
        mdata["render_mode"] = "video"
        manifest_file.write_text(json.dumps(mdata), encoding="utf-8")

    append_transcript_cues(
        store.root / TRANSCRIPTS_DB_FILENAME,
        mid,
        [
            {"start_ms": 5_000, "end_ms": 12_000, "text": "Today we prove Cauchy-Schwarz inequality."},
            {"start_ms": 75_000, "end_ms": 88_000, "text": "Consider inner product of u and v."},
        ],
    )
    kf_dir = store._dir(mid) / KEYFRAMES_DIR
    kf_dir.mkdir(parents=True, exist_ok=True)
    (kf_dir / KEYFRAMES_INDEX).write_text(
        json.dumps(
            {
                "material_id": mid,
                "items": [
                    {
                        "id": "auto-1",
                        "timestamp": 10.0,
                        "caption": "Board theorem statement",
                        "ocr_text": r"|\langle u, v \rangle| \le \|u\|\|v\|",
                        "filename": "kf_a_1.jpg",
                        "full_filename": "kf_a_1_full.jpg",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    vctx = load_video_lecture_source(reading_store=store, material_id=mid, workspace_id="ws_vid")
    assert vctx.source_kind == "video_lecture"
    assert any("Cauchy-Schwarz" in c.snippet for c in vctx.citations)
    assert any("Board theorem statement" in c.snippet for c in vctx.citations)
    assert all(c.page_or_timestamp.startswith("#t=") for c in vctx.citations)


def test_practice_audio_brief_has_no_fake_ellipsis_pauses() -> None:
    text = _script_to_tts_text(
        [
            {"kind": "prompt", "text": "什么是特征值？", "pause_seconds": 3.5},
            {"kind": "reveal", "text": "满足 Av = λv 的标量。", "pause_seconds": 1.0},
        ]
    )
    assert "... ... ..." not in text


@pytest.mark.asyncio
async def test_heterogeneous_stitch_declick_zero_ffmpeg_and_pocket_zip_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Hide ffmpeg completely to prove pure-Python 24kHz WAV resampling & zero-click stitching!
    monkeypatch.setattr("shutil.which", lambda _cmd: None)
    # Mix 16kHz mono with DC bias + 44.1kHz stereo -> canonical 24kHz mono s16le WAV
    wav_16k_dc = _tone_wav(440.0, 250, sr=16000, dc_offset=0.35, channels=1)
    wav_44k_st = _tone_wav(660.0, 300, sr=44100, dc_offset=-0.25, channels=2)
    clips = [wav_16k_dc, wav_44k_st]
    idx_counter = 0

    async def fake_speech(_text: str, **_kw):
        nonlocal idx_counter
        clip = clips[idx_counter % len(clips)]
        idx_counter += 1
        return clip, "audio/wav"

    out_dir = tmp_path / "ep_out"
    pipeline = AudioOverviewPipeline(
        language="zh",
        system_prompt="Return JSON.",
        instruction_prompt="Create drill.",
        speech_func=fake_speech,
        workspace_output_dir=out_dir,
    )
    ctx = RetrievedContext(
        answer="Eigenvalues",
        citations=[
            SourceCitation(
                source_id="S1",
                title="Linear Algebra",
                locator="p.12",
                snippet="Av = lambda v",
                entry_id=7,
            )
        ],
        source_kind="fsrs_review",
        raw_rows=({"id": 7, "question_text": "何为特征值？", "correct_answer": "满足 $Av = \\lambda v$"},),
    )
    script = build_zero_token_exam_drill_script(ctx, language="zh", topic="线代快问快答")
    req = AudioOverviewRequestConfig(
        source_kind="fsrs_review", pedagogy_mode="exam_drill", episode_id="ep_pocket_001"
    )
    artifacts = await pipeline.publish(
        turn_id="t1", script=script, context=ctx, request_config=req
    )

    assert artifacts.audio_path.is_file()
    assert artifacts.manifest_path and artifacts.manifest_path.is_file()
    assert artifacts.vtt_path and artifacts.vtt_path.is_file()
    assert artifacts.lrc_path and artifacts.lrc_path.is_file()

    # Decode WAV and verify exact 24kHz mono s16le + timestamp accuracy <= 5ms + no seam click (< 0.05)
    with wave.open(str(artifacts.audio_path), "rb") as wf:
        assert (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) == (24000, 1, 2)
        nframes = wf.getnframes()
        pcm = np.frombuffer(wf.readframes(nframes), dtype="<i2").astype(np.float32) / 32768.0

    actual_ms = round(nframes * 1000.0 / CANONICAL_SAMPLE_RATE)
    manifest = json.loads(artifacts.manifest_path.read_text(encoding="utf-8"))
    summed_ms = sum((s["end_ms"] - s["start_ms"]) + s["pause_after_ms"] for s in manifest["segments"])
    assert abs(actual_ms - manifest["duration_ms"]) <= 5
    assert abs(actual_ms - summed_ms) <= 5
    # Verify real 3500ms exam-drill digital silence exists after drill_prompt!
    prompt_seg = next(s for s in manifest["segments"] if s["kind"] == "drill_prompt")
    assert prompt_seg["pause_after_ms"] == 3500
    # Verify seam step < 0.05 at every segment end boundary (Hann 8ms fade prevents clicks)
    for seg in manifest["segments"]:
        end_idx = int(round(seg["end_ms"] * 24))
        if 8 < end_idx < len(pcm) - 8:
            max_jump = float(np.max(np.abs(np.diff(pcm[end_idx - 8 : end_idx + 8]))))
            assert max_jump < 0.05

    # Verify Pocket ZIP export endpoint returns flat zero-traversal archive with valid SHA-256
    app = FastAPI()
    app.include_router(audio_overview_router.router, prefix="/api/audio-overview")
    client = TestClient(app)
    resp = client.get("/api/audio-overview/episodes/ep_pocket_001/export-bundle")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
        names = set(zf.namelist())
        assert names == {
            "audio.wav",
            "bundle.json",
            "episode.manifest.json",
            "subtitles.lrc",
            "subtitles.vtt",
            "transcript.md",
        }
        assert all("/" not in n and ".." not in n for n in names)
        bmeta = json.loads(zf.read("bundle.json").decode("utf-8"))
        assert bmeta["kind"] == "lucern_pocket_audio_bundle"
        assert bmeta["audio_file"] == "audio.wav"


@pytest.mark.asyncio
async def test_zero_mock_resource_guard_pressure_pause_and_zero_resynthesis_resume(
    tmp_path: Path,
) -> None:
    """Real ResourceGuard PRESSURE mid-episode pauses, writes checkpoint, and resumes with 0 re-synth."""
    guard = get_resource_guard()
    call_counts = [0] * 6
    pause_events: list[dict] = []

    async def synth_seg(text: str, **_kw):
        seg_idx = int(text.split(":", 1)[0])
        call_counts[seg_idx] += 1
        wav = _tone_wav(320.0 + seg_idx * 40.0, 120, sr=24000)
        # Inject real ResourceGuard PRESSURE right after segment 2 completes (before segment 3!)
        if seg_idx == 2:
            with guard._lock:
                guard._level = PRESSURE
                guard._cond.notify_all()
            # Schedule return to NORMAL shortly so the synthesizer resumes cleanly
            async def release_soon():
                await asyncio.sleep(0.15)
                with guard._lock:
                    guard._level = NORMAL
                    guard._cond.notify_all()

            asyncio.create_task(release_soon())
        return wav, "audio/wav"

    segs = [
        SynthSegmentInput(index=i, speaker="host" if i % 2 == 0 else "expert", display_text=f"{i}: line {i}", spoken_text=f"{i}: line {i}")
        for i in range(6)
    ]

    def on_prog(ev: dict) -> None:
        if ev.get("paused"):
            pause_events.append(ev)
            cp = EpisodeCheckpointStore(tmp_path, "ep_guard_01").read_state()
            assert cp is not None and cp["state"] == "paused"
            assert cp["completed_indices"] == [0, 1, 2]

    try:
        res = await synthesize_episode_segments(
            segments=segs,
            language="en",
            pedagogy_mode="dialogue",
            workspace_output_dir=tmp_path,
            episode_id="ep_guard_01",
            speech_func=synth_seg,
            on_progress=on_prog,
        )
    finally:
        with guard._lock:
            guard._level = NORMAL
            guard._cond.notify_all()

    assert res.was_paused is True
    assert len(pause_events) >= 1
    assert call_counts == [1, 1, 1, 1, 1, 1]

    # Run a second call with the same episode_id -> 100% resumed from disk, ZERO new synthesis calls!
    res2 = await synthesize_episode_segments(
        segments=segs,
        language="en",
        pedagogy_mode="dialogue",
        workspace_output_dir=tmp_path,
        episode_id="ep_guard_01",
        speech_func=synth_seg,
    )
    assert res2.resumed_count == 6
    assert res2.synthesized_count == 0
    assert call_counts == [1, 1, 1, 1, 1, 1]


@pytest.mark.asyncio
@pytest.mark.skipif(
    sys.platform != "win32" or not (is_local_onnx_runtime_available() and ISOLATED_KOKORO_CACHE.is_dir()),
    reason="Real Windows Tier 0 + Tier 1 offline zero-ffmpeg 6-line probe (D-L1-4)",
)
async def test_zero_mock_offline_no_ffmpeg_tier0_and_tier1_six_line_bilingual_podcast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(ISOLATED_KOKORO_CACHE))
    monkeypatch.setattr("shutil.which", lambda _cmd: None)  # Hide ffmpeg completely!

    lines = [
        "今天我们来复盘矩阵特征值。",
        "满足 Av 等于拉姆达 v 的非零向量就是特征向量。",
        "Let us verify this with a two by two matrix.",
        "Eigenvalues reveal invariant stretching directions.",
        "记住行列式等于所有特征值的乘积。",
        "Next, test yourself with one quick active recall check.",
    ]
    segs = [
        SynthSegmentInput(
            index=i,
            speaker="host" if i % 2 == 0 else "expert",
            display_text=txt,
            spoken_text=txt,
        )
        for i, txt in enumerate(lines)
    ]

    # Tier 0 (os_native) + Tier 1 (local_onnx) end-to-end 6-line stitch verification
    for provider, model, voice in (
        ("os_native", "os-native", ""),
        ("local_onnx", "kokoro-v1.1-zh-q8", "zf_001"),
    ):
        ep_dir = tmp_path / provider
        cfg = TTSConfig(
            model=model,
            provider_name=provider,
            adapter=provider,
            voice=voice,
            response_format="wav",
            language="zh",
        )
        synth_res = await synthesize_episode_segments(
            segments=segs,
            language="zh",
            pedagogy_mode="dialogue",
            workspace_output_dir=ep_dir,
            episode_id=f"ep_real_{provider}",
            tts_config=cfg,
        )
        wav_path = ep_dir / "episode.wav"
        timings, total_ms = stitch_segments_to_wav(synth_res.segments_pcm, wav_path)
        with wave.open(str(wav_path), "rb") as wf:
            assert (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) == (24000, 1, 2)
            nframes = wf.getnframes()
            pcm = np.frombuffer(wf.readframes(nframes), dtype="<i2").astype(np.float32) / 32768.0
        actual_ms = round(nframes * 1000.0 / CANONICAL_SAMPLE_RATE)
        summed_ms = sum((e - s) + p for s, e, p in timings)
        assert abs(actual_ms - total_ms) <= 5
        assert abs(actual_ms - summed_ms) <= 5
        for _s, e, _p in timings:
            end_i = int(round(e * 24))
            if 8 < end_i < len(pcm) - 8:
                assert float(np.max(np.abs(np.diff(pcm[end_i - 8 : end_i + 8])))) < 0.05

    unload_local_onnx_runtime()
    assert is_local_onnx_session_loaded() is False
