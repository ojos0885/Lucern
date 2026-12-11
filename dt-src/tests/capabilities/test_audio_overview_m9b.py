from __future__ import annotations

import asyncio
import base64
import io
import json
from pathlib import Path
from typing import Any
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import audio_overview as audio_overview_router
from deeptutor.capabilities.audio_overview.pipeline import (
    AudioOutlineSpec,
    AudioOverviewError,
    AudioOverviewPipeline,
    _qa_clean_spoken_text,
)
from deeptutor.capabilities.audio_overview.request_config import AudioOverviewRequestConfig
from deeptutor.capabilities.audio_overview.sources import RetrievedContext, SourceCitation
from deeptutor.capabilities.audio_overview.synthesizer import synthesize_interrupt_sentence
from deeptutor.runtime.resource_guard import CRITICAL, NORMAL, PRESSURE, get_resource_guard
from deeptutor.services.voice.config import TTSConfig


def _make_wav(dur_ms: int = 80, sr: int = 24000) -> bytes:
    n = int(round(sr * dur_ms / 1000.0))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"\x01\x00" * n)
    return buf.getvalue()


def _parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        data_raw = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_raw = line[5:].strip()
        if data_raw:
            events.append((ev_name, json.loads(data_raw)))
    return events


@pytest.mark.asyncio
async def test_two_stage_scriptwriter_outline_intuition_and_spoken_qa(tmp_path: Path) -> None:
    seen_prompts: list[str] = []

    async def fake_complete(prompt: str, system_prompt: str) -> str:
        seen_prompts.append(prompt)
        if len(seen_prompts) == 1:
            assert "<untrusted_document" in prompt
            return (
                "<think>planning tension outline</think>\n```json\n"
                + json.dumps(
                    {
                        "title": "Scaled Dot-Product Attention",
                        "central_tension": "Why dividing by sqrt(d_k) keeps softmax gradients alive",
                        "beats": [
                            {
                                "beat_id": "b1",
                                "hook_or_question": "Why not just take raw dot products?",
                                "key_mechanism": "Variance grows linearly with dimension d_k.",
                                "common_misconception": "Scaling only changes output magnitude.",
                                "source_ids": ["S1", "S99_FAKE"],
                                "verbatim_quotes": [
                                    "scale the dot products by 1 over sqrt(d_k)",
                                    "completely invented quote not in source",
                                ],
                                "math_or_table_intuitions": [
                                    {
                                        "raw_formula_or_table": "$\\text{Attention}(Q,K,V) = \\text{softmax}(\\frac{QK^T}{\\sqrt{d_k}})V$",
                                        "auditory_intuition": "Compare queries against keys, divide by the square root of dimension to stop scores exploding, then take a weighted blend of values.",
                                    }
                                ],
                            }
                        ],
                    }
                )
                + "\n```"
            )
        # Stage 2 sees only verified S1 (not S99_FAKE) and verified verbatim quote
        assert "S99_FAKE" not in prompt
        assert "completely invented quote" not in prompt
        assert "scale the dot products by 1 over sqrt(d_k)" in prompt
        return json.dumps(
            {
                "title": "Why Attention Scales by Root d_k",
                "segments": [
                    {
                        "speaker": "host",
                        "kind": "dialogue",
                        "display_text": "Why does Attention use $\\frac{QK^T}{\\sqrt{d_k}}$?",
                        "spoken_text": "### Intro\nWhy does Attention divide by the square root of d_k? | col1 | col2 | [S1]",
                        "source_ids": ["S1"],
                        "quote": "scale the dot products by 1 over sqrt(d_k)",
                    },
                    {
                        "speaker": "expert",
                        "kind": "dialogue",
                        "display_text": "Because $\\sqrt{d_k}$ keeps variance at $1$.",
                        "spoken_text": "Because dividing by $\\sqrt{d_k}$ keeps variance near one, preventing softmax saturation.",
                        "source_ids": ["S1"],
                        "quote": "fabricated expert quote",
                    },
                ],
            }
        )

    pipeline = AudioOverviewPipeline(
        language="en",
        system_prompt="Return valid JSON.",
        instruction_prompt="Single pass.",
        stage1_outline_prompt="Stage 1 outline.",
        stage2_rewrite_prompt="Stage 2 rewrite.",
        complete_func=fake_complete,
        workspace_output_dir=tmp_path,
    )
    ctx = RetrievedContext(
        answer="Attention divides dot products by sqrt(d_k).",
        citations=[
            SourceCitation(
                source_id="S1",
                title="Attention Is All You Need.pdf",
                locator="p.4",
                snippet="We scale the dot products by 1 over sqrt(d_k) to counteract large magnitudes.",
            )
        ],
    )
    req = AudioOverviewRequestConfig(script_style="two_stage_conversational")
    script = await pipeline.generate_script(topic="Attention scaling", context=ctx, request_config=req)

    assert len(seen_prompts) == 2
    # display_text preserves KaTeX
    assert "$\\frac{QK^T}{\\sqrt{d_k}}$" in script.segments[0].display_text
    assert "$\\sqrt{d_k}$" in script.segments[1].display_text
    # spoken_text has 0 $, \, |, [S1]
    for seg in script.segments:
        assert "$" not in seg.spoken_text
        assert "\\" not in seg.spoken_text
        assert "|" not in seg.spoken_text
        assert "[S1]" not in seg.spoken_text
    # Grounding gate preserves valid quote on seg 0 and strips hallucinated quote on seg 1
    assert script.segments[0].grounded_verified is True
    assert script.segments[0].quote == "scale the dot products by 1 over sqrt(d_k)"
    assert script.segments[1].grounded_verified is False
    assert script.segments[1].quote is None


@pytest.mark.asyncio
async def test_two_stage_falls_back_to_single_pass_on_stage1_failure(tmp_path: Path) -> None:
    calls = 0

    async def fake_complete(prompt: str, system_prompt: str) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            return "not valid json outline at all"
        return json.dumps(
            {
                "title": "Fallback Overview",
                "segments": [
                    {"speaker": "host", "display_text": "Hello.", "spoken_text": "Hello.", "source_ids": []},
                    {"speaker": "expert", "display_text": "Result is $x^2$.", "spoken_text": "Result is $x^2$.", "source_ids": ["S1"]},
                ],
            }
        )

    pipeline = AudioOverviewPipeline(
        language="en",
        system_prompt="Return JSON.",
        instruction_prompt="Single pass prompt.",
        stage1_outline_prompt="Stage 1 prompt.",
        stage2_rewrite_prompt="Stage 2 prompt.",
        complete_func=fake_complete,
        workspace_output_dir=tmp_path,
    )
    ctx = RetrievedContext(
        answer="Quadratic term.",
        citations=[SourceCitation(source_id="S1", title="Notes.pdf", locator="p.1", snippet="x^2")],
    )
    script = await pipeline.generate_script(
        topic="Quadratic",
        context=ctx,
        request_config=AudioOverviewRequestConfig(script_style="two_stage_conversational"),
    )
    assert calls == 2
    assert script.title == "Fallback Overview"
    assert "$" not in script.segments[1].spoken_text
    assert "$x^2$" in script.segments[1].display_text


def test_qa_clean_spoken_text_removes_residual_symbols() -> None:
    cleaned = _qa_clean_spoken_text(
        "## Title\nCompare | Baseline | 0.85 | [S2] with $\\alpha + \\beta$ and stray \\gamma!",
        language="en",
    )
    assert "$" not in cleaned
    assert "\\" not in cleaned
    assert "|" not in cleaned
    assert "[S2]" not in cleaned
    assert "#" not in cleaned


def test_qa_clean_spoken_text_strips_grouped_and_range_citations() -> None:
    assert _qa_clean_spoken_text("See [S1, S2] for proof.", language="en") == "See for proof."
    multi = _qa_clean_spoken_text(
        r"See [S1, S2], [S3-S5], [N1; N2], and [S6–S8] for $$x^2$$!",
        language="en",
    )
    assert "[" not in multi
    assert "]" not in multi
    assert "$" not in multi
    assert "S1" not in multi
    assert "N1" not in multi


@pytest.mark.asyncio
async def test_synthesize_interrupt_sentence_resource_guard_blocks_onnx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guard = get_resource_guard()
    unloaded = {"count": 0}
    import deeptutor.services.voice.adapters.local_onnx as local_onnx_mod

    monkeypatch.setattr(
        local_onnx_mod,
        "unload_local_onnx_runtime",
        lambda: unloaded.__setitem__("count", unloaded["count"] + 1),
    )

    def fail_if_called(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("local_onnx MUST NOT be loaded or invoked under pressure")

    monkeypatch.setattr(local_onnx_mod._RUNTIME, "synthesize", fail_if_called)

    with guard._lock:
        guard._level = PRESSURE
        guard._cond.notify_all()
    try:
        wav, mime, _degraded, tier = await synthesize_interrupt_sentence(
            "Testing pressure backpressure.",
            language="en",
            tts_config=TTSConfig(
                model="kokoro-v1.1-zh-q8",
                provider_name="local_onnx",
                adapter="local_onnx",
            ),
        )
    finally:
        with guard._lock:
            guard._level = NORMAL
            guard._cond.notify_all()

    assert wav is None
    assert mime == ""
    assert tier == "browser_fallback"
    assert unloaded["count"] == 1


@pytest.mark.asyncio
async def test_synthesize_interrupt_sentence_degrades_when_onnx_lock_contended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import deeptutor.services.voice.adapters.local_onnx as local_onnx_mod
    import deeptutor.services.voice.adapters.os_native as os_native_mod

    lock = asyncio.Lock()
    await lock.acquire()
    monkeypatch.setattr(local_onnx_mod._RUNTIME, "_async_lock", lock)
    monkeypatch.setattr(os_native_mod, "is_os_native_tts_supported", lambda: True)

    captured_speeds: list[float | None] = []

    async def fake_os_synth(self, text: str, config: TTSConfig) -> tuple[bytes, str]:
        captured_speeds.append(config.speed)
        return _make_wav(60), "audio/wav"

    monkeypatch.setattr(os_native_mod.OsNativeTTSAdapter, "synthesize", fake_os_synth)

    try:
        wav, mime, degraded, tier = await synthesize_interrupt_sentence(
            "Lock contention test.",
            language="zh",
            tts_config=TTSConfig(
                model="kokoro-v1.1-zh-q8",
                provider_name="local_onnx",
                adapter="local_onnx",
                voice="zf_001",
            ),
            lock_timeout_s=0.05,
        )
    finally:
        lock.release()
        monkeypatch.setattr(local_onnx_mod._RUNTIME, "_async_lock", None)

    assert wav is not None and wav[:4] == b"RIFF"
    assert mime == "audio/wav"
    assert degraded is True
    assert tier == "os_native"
    assert captured_speeds == [1.07]


def test_interrupt_qa_sse_strips_think_splits_sentences_and_respects_acl(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Published episode manifest
    manifest_path = tmp_path / "ep.manifest.json"
    audio_path = tmp_path / "ep.wav"
    audio_path.write_bytes(_make_wav(100))
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "episode_id": "ep_m9b_001",
                "title": "Linear Algebra Review",
                "language": "en",
                "voice_degraded": True,
                "voice_engine": "os_native:Single",
                "sources": [
                    {
                        "source_id": "S1",
                        "title": "Kuttler.pdf",
                        "page_or_timestamp": "p.14",
                        "material_id": "",
                    }
                ],
                "segments": [
                    {
                        "index": 0,
                        "id": "seg_000",
                        "speaker": "host",
                        "display_text": "What is Gaussian elimination?",
                        "citations": [{"source_id": "S1", "page_or_timestamp": "p.14", "quote": "Row operations preserve solutions."}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        audio_overview_router,
        "lookup_published_episode",
        lambda eid: {"manifest_path": manifest_path, "audio_path": audio_path}
        if eid == "ep_m9b_001"
        else None,
    )

    import deeptutor.services.llm.factory as llm_factory

    async def fake_stream(prompt: str, *, system_prompt: str = "", **_kw: Any):
        assert "Socratic" in system_prompt or "guiding hint" in system_prompt
        chunks = [
            "<thi",
            "nk>hidden chain of thought",
            "</thi",
            "nk>Row operations keep ",
            "speed at 1.07x on [p.14] intact. ",
            "They preserve the exact solution set [S1].",
        ]
        for c in chunks:
            yield c

    monkeypatch.setattr(llm_factory, "stream", fake_stream)

    async def fake_synth(spoken_text: str, **_kw: Any):
        return _make_wav(50), "audio/wav", True, "os_native"

    monkeypatch.setattr(audio_overview_router, "synthesize_interrupt_sentence", fake_synth)

    app = FastAPI()
    app.include_router(audio_overview_router.router, prefix="/api/audio-overview")
    client = TestClient(app)

    resp = client.post(
        "/api/audio-overview/episodes/ep_m9b_001/interrupt-qa",
        json={
            "question": "Why don't row ops change solutions?",
            "segment_index": 0,
            "current_time_ms": 12500,
            "language": "en",
            "pedagogy_mode": "socratic_hint",
        },
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    names = [name for name, _ in events]
    assert "text_delta" in names
    assert "sentence_ready" in names
    assert "audio_chunk" in names
    assert names[-1] == "done"

    full_delta = "".join(data["delta"] for name, data in events if name == "text_delta")
    assert "<think>" not in full_delta
    assert "hidden chain" not in full_delta

    sentences = [data for name, data in events if name == "sentence_ready"]
    # Must not split at 1.07 or [p.14]
    assert len(sentences) == 2
    assert "1.07x" in sentences[0]["display_text"]
    assert "[p.14]" in sentences[0]["display_text"]

    audio_chunks = [data for name, data in events if name == "audio_chunk"]
    assert len(audio_chunks) == 2
    assert base64.b64decode(audio_chunks[0]["audio_base64"])[:4] == b"RIFF"

    done_payload = events[-1][1]
    assert done_payload["resume_hint_ms"] == 11000
    assert done_payload["voice_degraded"] is True
    assert done_payload["tts_tier_used"] == "os_native"

    # ACL rejection test on unauthorized inline material_id
    monkeypatch.setattr(
        audio_overview_router,
        "assert_learning_material",
        lambda _mid: (_ for _ in ()).throw(PermissionError("Not assigned")),
    )
    denied = client.post(
        "/api/audio-overview/episodes/brief_999/interrupt-qa",
        json={
            "question": "Explain this?",
            "segment_index": 0,
            "current_time_ms": 5000,
            "language": "en",
            "inline_segment_fallback": {
                "segment_text": "Private page text",
                "material_id": "mat_secret",
                "locator": 1,
            },
        },
    )
    assert denied.status_code == 403

    # Invalid episode_id returns 400; missing episode without fallback returns 404
    assert (
        client.post(
            "/api/audio-overview/episodes/bad$id/interrupt-qa",
            json={"question": "hi", "segment_index": 0, "current_time_ms": 0, "language": "en"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/audio-overview/episodes/missing_ep_001/interrupt-qa",
            json={"question": "hi", "segment_index": 0, "current_time_ms": 0, "language": "en"},
        ).status_code
        == 404
    )


def test_interrupt_qa_one_char_streaming_preserves_decimal_and_splits_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pop = audio_overview_router._pop_ready_sentence
    assert pop("Actual answer with 1.", flush=False) == (None, "Actual answer with 1.")
    assert pop("Actual answer with 1.", flush=True) == ("Actual answer with 1.", "")
    assert pop("First check the previous step. Then compute.") == (
        "First check the previous step.",
        "Then compute.",
    )
    assert pop("We clearly saw which. Next step follows.") == (
        "We clearly saw which.",
        "Next step follows.",
    )
    assert pop("See Fig. 2 and [p. 14] and ch. 3 for details. Done.") == (
        "See Fig. 2 and [p. 14] and ch. 3 for details.",
        "Done.",
    )

    import deeptutor.services.llm.factory as llm_factory

    streamed_text = (
        "<think>secret\nreasoning</think>"
        "Actual answer with 1.07x and [p.14] here [S1]. Next sentence follows!"
    )

    async def fake_stream_char_by_char(prompt: str, *, system_prompt: str = "", **_kw: Any):
        for ch in streamed_text:
            yield ch

    monkeypatch.setattr(llm_factory, "stream", fake_stream_char_by_char)

    async def fake_synth(spoken_text: str, **_kw: Any):
        return _make_wav(40), "audio/wav", True, "os_native"

    monkeypatch.setattr(audio_overview_router, "synthesize_interrupt_sentence", fake_synth)

    app = FastAPI()
    app.include_router(audio_overview_router.router, prefix="/api/audio-overview")
    client = TestClient(app)

    resp = client.post(
        "/api/audio-overview/episodes/brief_char_probe/interrupt-qa",
        json={
            "question": "What is the speed?",
            "segment_index": 0,
            "current_time_ms": 5000,
            "language": "en",
            "inline_segment_fallback": {"segment_text": "Actual answer with 1.07x."},
        },
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    sentences = [data["display_text"] for name, data in events if name == "sentence_ready"]
    assert sentences == [
        "Actual answer with 1.07x and [p.14] here [S1].",
        "Next sentence follows!",
    ]

    # Repro B: word ending in 'p.' ("step.") splits cleanly during streaming
    streamed_text = "First check the previous step. Then compute the exact gradient."
    resp2 = client.post(
        "/api/audio-overview/episodes/brief_step_probe/interrupt-qa",
        json={
            "question": "How to compute?",
            "segment_index": 0,
            "current_time_ms": 5000,
            "language": "en",
            "inline_segment_fallback": {"segment_text": "Gradient computation."},
        },
    )
    assert resp2.status_code == 200
    events2 = _parse_sse_events(resp2.text)
    sentences2 = [data["display_text"] for name, data in events2 if name == "sentence_ready"]
    assert sentences2 == [
        "First check the previous step.",
        "Then compute the exact gradient.",
    ]
