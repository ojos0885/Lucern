"""Boost #6A backend tests — cue-level measured audio timing, reconciliation, and voice routes."""

from __future__ import annotations

import asyncio
import io
import struct
from types import SimpleNamespace
from typing import Any
import wave

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import voice as voice_router
from deeptutor.capabilities.audio_overview.audio_stitch import (
    CANONICAL_SAMPLE_RATE,
    make_silence_pcm16,
    pcm16_duration_ms,
)
from deeptutor.services.config import provider_runtime
from deeptutor.services.voice.base import (
    VoiceProviderError,
    VoiceProviderHTTPError,
    VoiceProviderTimeout,
)
from deeptutor.services.voice.cue_timeline import (
    measure_audio_duration_ms,
    reconcile_cue_timings,
    synthesize_cue_audio,
    synthesize_cue_timeline,
)


def _make_wav_bytes(duration_ms: int, *, sample_rate: int = CANONICAL_SAMPLE_RATE, channels: int = 1) -> bytes:
    """Build a real PCM16 WAV clip with exact sample-accurate duration."""
    n_frames = int(round(sample_rate * duration_ms / 1000.0))
    pcm = (b"\x01\x00" * channels) * n_frames
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _make_mpeg1_layer3_bytes(frame_count: int = 50) -> bytes:
    """Build valid MPEG-1 Layer III 128 kbps 44.1 kHz CBR frames (each 26.122 ms)."""
    # Header: sync=0xFFE, version=11(MPEG1), layer=01(L3), prot=1 -> 0xFF 0xFB
    # bitrate_idx=9 (128kbps), sr_idx=0 (44100Hz), pad=0, priv=0 -> 0x90
    # channel=0, ext=0, copy=0, orig=0, emph=0 -> 0x00
    # Frame length = floor(144 * 128000 / 44100) + 0 = 417 bytes
    frame = b"\xff\xfb\x90\x00" + (b"\x00" * (417 - 4))
    return frame * frame_count


def _make_minimal_ogg_opus_bytes(duration_ms: int, *, pre_skip: int = 312) -> bytes:
    """Build a minimal 2-page Ogg/Opus container with OpusHead + final granule position."""
    granule = pre_skip + int(round(duration_ms * 48_000 / 1000.0))
    opus_head = b"OpusHead" + struct.pack("<BBHIhB", 1, 1, pre_skip, 48000, 0, 0)
    page0 = b"OggS" + struct.pack("<BBqIIIB", 0, 2, 0, 1, 0, 0, 1) + bytes([len(opus_head)]) + opus_head
    payload = b"\x00\x01\x02\x03"
    page1 = b"OggS" + struct.pack("<BBqIIIB", 0, 4, granule, 1, 1, 0, 1) + bytes([len(payload)]) + payload
    return page0 + page1


@pytest.fixture()
def client() -> TestClient:
    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    return TestClient(app)


# ---------------------------------------------------------------------------
# 1. Exact audio duration measurement (PCM16, WAV, MP3, Ogg/Opus)
# ---------------------------------------------------------------------------


def test_measure_audio_duration_ms_reuses_pcm16_wav_mp3_and_opus(monkeypatch: pytest.MonkeyPatch) -> None:
    # 24 kHz mono PCM16 directly matches audio_stitch.pcm16_duration_ms
    pcm_24k = make_silence_pcm16(2750)
    assert pcm16_duration_ms(pcm_24k) == 2750
    ms_pcm, src_pcm = measure_audio_duration_ms(pcm_24k, "audio/pcm;rate=24000;channels=1")
    assert ms_pcm == 2750
    assert src_pcm == "pcm16"

    # Non-canonical 16 kHz stereo PCM16 (1.5s = 24000 frames * 2ch * 2bytes)
    pcm_16k_stereo = b"\x00\x00" * (16_000 * 2 * 3 // 2)
    ms_stereo, src_stereo = measure_audio_duration_ms(pcm_16k_stereo, "audio/pcm;rate=16000;channels=2")
    assert ms_stereo == 1500
    assert src_stereo == "pcm16"

    # Canonical 24 kHz mono WAV & 44.1 kHz WAV
    wav_24k = _make_wav_bytes(5600, sample_rate=24_000)
    ms_wav, src_wav = measure_audio_duration_ms(wav_24k, "audio/wav")
    assert ms_wav == 5600
    assert src_wav == "wav"

    wav_44k = _make_wav_bytes(1850, sample_rate=44_100, channels=2)
    ms_wav44, src_wav44 = measure_audio_duration_ms(wav_44k, "audio/wav")
    assert abs(ms_wav44 - 1850) <= 1
    assert src_wav44 == "wav"

    # Force ffmpeg path unavailable to verify pure-Python MP3 & Ogg/Opus frame parsers
    from deeptutor.capabilities.audio_overview import audio_stitch

    monkeypatch.setattr(
        audio_stitch,
        "normalize_to_canonical_pcm",
        lambda *_a, **_kw: (_ for _ in ()).throw(audio_stitch.AudioStitchError("no ffmpeg")),
    )

    mp3 = _make_mpeg1_layer3_bytes(50)  # 50 * 1152 / 44100 = 1306.12 ms
    ms_mp3, src_mp3 = measure_audio_duration_ms(mp3, "audio/mpeg")
    assert src_mp3 == "mp3_frames"
    assert abs(ms_mp3 - 1306) <= 1

    opus = _make_minimal_ogg_opus_bytes(3420)
    ms_opus, src_opus = measure_audio_duration_ms(opus, "audio/ogg")
    assert src_opus == "ogg_opus"
    assert abs(ms_opus - 3420) <= 1

    with pytest.raises(ValueError, match="empty"):
        measure_audio_duration_ms(b"", "audio/wav")


# ---------------------------------------------------------------------------
# 2. Pure zero-drift reconciliation under 2.8x slow formula reading
# ---------------------------------------------------------------------------


def test_reconcile_cue_timings_slow_formula_2_8x_keeps_max_drift_under_20ms() -> None:
    # Naive 4.2 chars/s estimates 2000 ms for Cue 0 (complex integral formula),
    # while real neural TTS reads the formula slowly at 2.8x = 5600 ms.
    cues = [
        {"cue_id": "c0", "block_id": "b_formula", "start_ms": 0, "end_ms": 2000, "text": "导数公式"},
        {"cue_id": "c1", "block_id": "b_step1", "start_ms": 2000, "end_ms": 4000, "text": "第一步代入"},
        {"cue_id": "c2", "block_id": "b_step2", "start_ms": 4000, "end_ms": 6000, "text": "第二步化简"},
        {"cue_id": "c3", "block_id": "b_summary", "start_ms": 6000, "end_ms": 8000, "text": "总结结论"},
    ]
    measured = {
        "c0": 5600.4,  # 2.8x slower than estimated 2000 ms!
        "c1": 2150.3,
        "c2": 1849.7,
        "c3": 2400.2,
    }
    result = reconcile_cue_timings(cues, measured)

    assert result.pre_reconcile_drift_ms >= 3600.0
    assert result.max_drift_ms < 20.0
    assert result.max_drift_ms <= 0.5
    assert result.total_duration_ms == 12001

    assert [(c.cue_id, c.actual_start_ms, c.actual_end_ms, c.measured) for c in result.cues] == [
        ("c0", 0, 5600, True),
        ("c1", 5600, 7751, True),
        ("c2", 7751, 9600, True),
        ("c3", 9600, 12001, True),
    ]

    # Partial backfill (only Cue 0 measured): Cue 1..3 shift continuously with zero overlap
    partial = reconcile_cue_timings(cues, {"c0": 5600})
    assert partial.max_drift_ms < 20.0
    assert partial.cues[0].actual_end_ms == 5600
    assert partial.cues[1].actual_start_ms == 5600
    assert partial.cues[1].actual_end_ms == 7600
    assert partial.cues[1].measured is False
    assert partial.cues[3].actual_end_ms == 11600

    # Positional list + Socratic 800ms reflective pause between cues (0 after last cue)
    socratic = reconcile_cue_timings(cues[:2], [5600, 2100], inter_cue_pause_ms=800, pace_mode="socratic")
    assert socratic.max_drift_ms < 1.0
    assert socratic.cues[0].actual_start_ms == 0
    assert socratic.cues[0].actual_end_ms == 5600
    assert socratic.cues[0].pause_after_ms == 800
    assert socratic.cues[1].actual_start_ms == 6400
    assert socratic.cues[1].actual_end_ms == 8500
    assert socratic.cues[1].pause_after_ms == 0
    assert socratic.total_duration_ms == 8500

    # Empty cues edge case
    empty = reconcile_cue_timings([], {})
    assert empty.cues == []
    assert empty.total_duration_ms == 0
    assert empty.max_drift_ms == 0.0


# ---------------------------------------------------------------------------
# 3. Cue 0 priority prefetch + bounded concurrency + data_saver_mode
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cue0_priority_prefetch_and_data_saver_cap() -> None:
    events: list[tuple[str, str]] = []
    active = 0
    peak_concurrency = 0

    async def fake_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        nonlocal active, peak_concurrency
        events.append(("start", text))
        active += 1
        peak_concurrency = max(peak_concurrency, active)
        try:
            await asyncio.sleep(0.015)
            dur = 5600 if text == "cue0" else 1800
            return _make_wav_bytes(dur), "audio/wav"
        finally:
            active -= 1
            events.append(("end", text))

    cues = [
        {"cue_id": f"c{i}", "block_id": f"b{i}", "start_ms": i * 2000, "end_ms": (i + 1) * 2000, "text": f"cue{i}"}
        for i in range(5)
    ]

    batch = await synthesize_cue_timeline(
        cues,
        pace_mode="standard",
        max_concurrency=2,
        synthesizer=fake_synth,
        provider_resolver=lambda _t: "local_onnx",
    )

    # Cue 0 MUST start AND complete before any tail cue (c1..c4) starts
    assert events[0] == ("start", "cue0")
    assert events[1] == ("end", "cue0")
    assert peak_concurrency <= 2
    assert batch.max_drift_ms < 20.0
    assert batch.pre_reconcile_drift_ms >= 3600.0
    assert all(item.timing.measured for item in batch.items)
    assert batch.items[0].timing.actual_duration_ms == 5600
    assert batch.items[1].timing.actual_start_ms == 5600

    # data_saver_mode=True must synthesize ONLY Cue 0 and Cue 1 (never Cue 2..4)
    saver_calls: list[str] = []

    async def saver_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        saver_calls.append(text)
        return _make_wav_bytes(2200), "audio/wav"

    saver_batch = await synthesize_cue_timeline(
        cues,
        data_saver_mode=True,
        synthesizer=saver_synth,
        provider_resolver=lambda _t: "local_onnx",
    )
    assert saver_calls == ["cue0", "cue1"]
    assert [item.timing.measured for item in saver_batch.items] == [True, True, False, False, False]
    assert saver_batch.items[2].timing.actual_start_ms == 4400
    assert saver_batch.max_drift_ms < 20.0


# ---------------------------------------------------------------------------
# 4. HTTP POST /api/voice/tts/cue + quota exemption & error semantics
# ---------------------------------------------------------------------------


def test_tts_cue_endpoint_headers_pcm_wrap_and_local_quota_exemption(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quota_calls: list[str] = []

    def _record_quota() -> None:
        quota_calls.append("called")

    pcm_24k = make_silence_pcm16(3125)

    async def fake_synth(text: str, *, voice=None, response_format=None, language=None):
        return pcm_24k, "audio/pcm;rate=24000;channels=1"

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", _record_quota)
    monkeypatch.setattr(voice_router, "synthesize_speech", fake_synth)

    # Local free offline TTS (local_onnx / os_native) must be EXEMPT from learner daily quota
    for local_provider in ("local_onnx", "os_native", "local_openai_tts"):
        quota_calls.clear()
        monkeypatch.setattr(
            provider_runtime,
            "resolve_tts_runtime_config",
            lambda p=local_provider, **_: SimpleNamespace(
                provider_name=p,
                base_url="http://127.0.0.1:8080/v1" if p == "local_openai_tts" else "",
            ),
        )
        resp = client.post(
            "/api/voice/tts/cue",
            json={
                "cue_id": "f1_cue_0\r\nInjected: bad",
                "text": "观察函数在区间内的平均变化率。",
                "language": "zh",
                "pace_mode": "socratic",
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "audio/wav"
        assert resp.content.startswith(b"RIFF")
        assert resp.headers["X-Lucern-Cue-Duration-Ms"] == "3125"
        assert resp.headers["X-Lucern-Cue-Id"] == "f1_cue_0Injected: bad"
        assert resp.headers["X-Lucern-Provider"] == local_provider
        assert resp.headers["X-Lucern-Pace-Mode"] == "socratic"
        assert quota_calls == []

    # Cloud TTS MUST enforce _reserve_learner_voice_call() and surface 429 on quota exhaustion
    def _reject_quota() -> None:
        quota_calls.append("cloud_rejected")
        raise HTTPException(status_code=429, detail="Daily voice allowance reached")

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", _reject_quota)
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="siliconflow", base_url="https://api.siliconflow.cn/v1"),
    )
    resp_429 = client.post(
        "/api/voice/tts/cue",
        json={"cue_id": "f1_cue_0", "text": "云端配额校验"},
    )
    assert resp_429.status_code == 429
    assert quota_calls == ["cloud_rejected"]

    # Upstream provider 429 and timeout map cleanly to 429 and 504
    monkeypatch.setattr(voice_router, "_active_tts_is_local", lambda _h="": True)

    async def upstream_429(*_a: Any, **_kw: Any):
        raise VoiceProviderHTTPError("Too many requests", status_code=429)

    monkeypatch.setattr(voice_router, "synthesize_speech", upstream_429)
    assert client.post("/api/voice/tts/cue", json={"cue_id": "c0", "text": "hi"}).status_code == 429

    async def upstream_timeout(*_a: Any, **_kw: Any):
        raise VoiceProviderTimeout()

    monkeypatch.setattr(voice_router, "synthesize_speech", upstream_timeout)
    assert client.post("/api/voice/tts/cue", json={"cue_id": "c0", "text": "hi"}).status_code == 504

    async def upstream_502(*_a: Any, **_kw: Any):
        raise VoiceProviderError("upstream broke")

    monkeypatch.setattr(voice_router, "synthesize_speech", upstream_502)
    assert client.post("/api/voice/tts/cue", json={"cue_id": "c0", "text": "hi"}).status_code == 502


# ---------------------------------------------------------------------------
# 5. HTTP POST /api/voice/tts/cues/timeline — 429 & timeout graceful degradation
# ---------------------------------------------------------------------------


def test_tts_cues_timeline_graceful_degradation_on_429_and_timeout(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="siliconflow", base_url="https://api.siliconflow.cn/v1"),
    )

    # Case A: Quota 429 triggers on Cue 1 -> Cue 0 preserved, Cue 1..2 degrade cleanly,
    # and Cue 2 is NOT hammered against the rate-limited provider.
    calls: list[str] = []
    quota_hits = 0

    def _limited_quota() -> None:
        nonlocal quota_hits
        quota_hits += 1
        if quota_hits >= 2:
            raise HTTPException(status_code=429, detail="Daily voice allowance reached")

    async def wav_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        calls.append(text)
        return _make_wav_bytes(5600 if "公式" in text else 1900), "audio/wav"

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", _limited_quota)
    monkeypatch.setattr(voice_router, "synthesize_speech", wav_synth)

    resp_429 = client.post(
        "/api/voice/tts/cues/timeline",
        json={
            "cues": [
                {"cue_id": "c0", "block_id": "b0", "text": "慢读公式推导", "start_ms": 0, "end_ms": 2000},
                {"cue_id": "c1", "block_id": "b1", "text": "第二句受限", "start_ms": 2000, "end_ms": 4000},
                {"cue_id": "c2", "block_id": "b2", "text": "第三句不重试", "start_ms": 4000, "end_ms": 6000},
            ],
            "pace_mode": "standard",
            "max_concurrency": 1,
        },
    )
    assert resp_429.status_code == 200, resp_429.text
    body_429 = resp_429.json()
    assert body_429["degraded"] is True
    assert body_429["degraded_reason"] == "rate_limited"
    assert body_429["max_drift_ms"] < 20.0
    assert calls == ["慢读公式推导"]
    assert body_429["cues"][0]["measured"] is True
    assert body_429["cues"][0]["actual_duration_ms"] == 5600
    assert body_429["cues"][1]["degraded"] is True
    assert body_429["cues"][1]["error_code"] == "rate_limited"
    assert body_429["cues"][1]["actual_start_ms"] == 5600
    assert body_429["cues"][2]["degraded"] is True
    assert body_429["cues"][2]["error_code"] == "rate_limited"
    assert body_429["cues"][2]["actual_start_ms"] == 7600

    # Case B: Timeout on Cue 1 degrades only Cue 1 while Cue 0 and Cue 2 keep measured durations
    monkeypatch.setattr(voice_router, "_active_tts_is_local", lambda _h="": True)

    async def timeout_on_c1(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        if "超时" in text:
            raise VoiceProviderTimeout()
        return _make_wav_bytes(2400), "audio/wav"

    monkeypatch.setattr(voice_router, "synthesize_speech", timeout_on_c1)
    resp_timeout = client.post(
        "/api/voice/tts/cues/timeline",
        json={
            "cues": [
                {"cue_id": "c0", "block_id": "b0", "text": "第一句正常", "start_ms": 0, "end_ms": 1500},
                {"cue_id": "c1", "block_id": "b1", "text": "第二句超时", "start_ms": 1500, "end_ms": 3000},
                {"cue_id": "c2", "block_id": "b2", "text": "第三句正常", "start_ms": 3000, "end_ms": 4500},
            ],
            "pace_mode": "fast_45s",
        },
    )
    assert resp_timeout.status_code == 200, resp_timeout.text
    body_to = resp_timeout.json()
    assert body_to["degraded"] is True
    assert body_to["degraded_reason"] == "timeout"
    assert body_to["max_drift_ms"] < 20.0
    assert body_to["cues"][0]["measured"] is True
    assert body_to["cues"][1]["measured"] is False
    assert body_to["cues"][1]["error_code"] == "timeout"
    assert body_to["cues"][2]["measured"] is True
    assert body_to["cues"][2]["actual_start_ms"] == 2400 + 1500

    # Case C: synthesize_missing=False reconciles client-supplied measured durations with 0 TTS calls
    synth_should_not_run = False

    async def forbidden_synth(*_a: Any, **_kw: Any):
        nonlocal synth_should_not_run
        synth_should_not_run = True
        raise AssertionError("Should not synthesize when synthesize_missing=False")

    monkeypatch.setattr(voice_router, "synthesize_speech", forbidden_synth)
    resp_verify = client.post(
        "/api/voice/tts/cues/timeline",
        json={
            "synthesize_missing": False,
            "cues": [
                {"cue_id": "c0", "block_id": "b0", "text": "a", "start_ms": 0, "end_ms": 1000, "measured_duration_ms": 2800},
                {"cue_id": "c1", "block_id": "b1", "text": "b", "start_ms": 1000, "end_ms": 2000, "measured_duration_ms": 1600},
            ],
        },
    )
    assert resp_verify.status_code == 200
    assert synth_should_not_run is False
    vbody = resp_verify.json()
    assert vbody["total_duration_ms"] == 4400
    assert vbody["max_drift_ms"] < 20.0
    assert vbody["pre_reconcile_drift_ms"] == 2400.0
    assert vbody["cues"][0]["duration_source"] == "provided"
    assert vbody["cues"][1]["actual_start_ms"] == 2800
    assert vbody["cues"][1]["actual_end_ms"] == 4400


def test_mp3_xing_lame_id3v1_and_false_sync_keep_drift_under_2ms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.capabilities.audio_overview import audio_stitch

    monkeypatch.setattr(
        audio_stitch,
        "normalize_to_canonical_pcm",
        lambda *_a, **_kw: (_ for _ in ()).throw(audio_stitch.AudioStitchError("no ffmpeg")),
    )

    # MPEG-2 Layer III 24 kHz mono 64 kbps -> 192 bytes/frame, 576 samples/frame = 24.0 ms/frame
    hdr = bytes([0xFF, 0xF3, 0x84, 0xC0])
    xing_payload = bytearray(192 - 4)
    # Mono MPEG-2 side info = 9 bytes -> Xing starts at payload offset 9
    xing_payload[9:13] = b"Xing"
    struct.pack_into(">II", xing_payload, 13, 0x01, 100)  # flags=FRAMES_FLAG, 100 audio frames
    xing_frame = hdr + bytes(xing_payload)
    audio_frame = hdr + bytes(192 - 4)

    # 1. Xing frame + 100 audio frames + trailing 128-byte ID3v1 tag -> exact 2400 ms (NOT 2424 ms!)
    id3v1 = b"TAG" + (b"\x00" * 125)
    mp3_xing = xing_frame + (audio_frame * 100) + id3v1
    ms_xing, src_xing = measure_audio_duration_ms(mp3_xing, "audio/mpeg")
    assert src_xing == "mp3_frames"
    assert ms_xing == 2400

    # 2. Same with LAME encoder delay=576 and padding=1152 (total trim = 1728 samples = 72 ms) -> 2328 ms
    lame_payload = bytearray(192 - 4)
    lame_payload[9:13] = b"Info"
    struct.pack_into(">II", lame_payload, 13, 0x01, 100)
    # flags=0x01 => LAME tag starts at 9 + 8 + 4 = 21 inside payload (offset 25 in frame)
    lame_off = 9 + 8 + 4
    lame_payload[lame_off : lame_off + 4] = b"LAME"
    delay, pad = 576, 1152
    lame_payload[lame_off + 21] = (delay >> 4) & 0xFF
    lame_payload[lame_off + 22] = ((delay & 0x0F) << 4) | ((pad >> 8) & 0x0F)
    lame_payload[lame_off + 23] = pad & 0xFF
    mp3_lame = (hdr + bytes(lame_payload)) + (audio_frame * 100)
    ms_lame, src_lame = measure_audio_duration_ms(mp3_lame, "audio/mpeg")
    assert src_lame == "mp3_frames"
    assert ms_lame == 2328

    # 3. Garbage prefix containing a false sync word before valid MPEG-1 Layer III frames
    garbage_prefix = b"\x00\x11\xff\xfb\x90\x00\xde\xad\xbe\xef"
    real_frames = _make_mpeg1_layer3_bytes(40)  # 40 * 1152 / 44100 = 1044.9 ms
    ms_prefixed, src_prefixed = measure_audio_duration_ms(garbage_prefix + real_frames, "audio/mpeg")
    assert src_prefixed == "mp3_frames"
    assert abs(ms_prefixed - 1045) <= 1


@pytest.mark.asyncio
async def test_duplicate_cue_ids_stay_isolated_and_blank_inputs_do_not_burn_quota(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_texts: list[str] = []

    async def distinct_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        seen_texts.append(text)
        dur = 1200 if "first" in text else 3400
        return _make_wav_bytes(dur), "audio/wav"

    batch = await synthesize_cue_timeline(
        [
            {"cue_id": "dup", "block_id": "b0", "text": "first cue", "start_ms": 0, "end_ms": 1000},
            {"cue_id": "dup", "block_id": "b1", "text": "second cue", "start_ms": 1000, "end_ms": 2000},
        ],
        synthesizer=distinct_synth,
        provider_resolver=lambda _t: "local_onnx",
    )
    assert seen_texts == ["first cue", "second cue"]
    assert [item.timing.actual_duration_ms for item in batch.items] == [1200, 3400]
    assert [
        (item.timing.actual_start_ms, item.timing.actual_end_ms) for item in batch.items
    ] == [(0, 1200), (1200, 4600)]
    assert batch.max_drift_ms < 1.0

    # Whitespace-only or control-only cue_id/text MUST fail 400 BEFORE calling _reserve_learner_voice_call
    quota_hits: list[str] = []
    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", lambda: quota_hits.append("hit"))
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="siliconflow", base_url="https://api.siliconflow.cn/v1"),
    )

    resp_ws = client.post("/api/voice/tts/cue", json={"cue_id": "   ", "text": "hello"})
    assert resp_ws.status_code == 400
    resp_ctrl = client.post("/api/voice/tts/cue", json={"cue_id": "\r\n", "text": "hello"})
    assert resp_ctrl.status_code == 400
    resp_blank_txt = client.post("/api/voice/tts/cue", json={"cue_id": "c0", "text": "   "})
    assert resp_blank_txt.status_code == 400
    assert quota_hits == []

    # Blank cue inside /tts/cues/timeline also must not burn learner quota
    resp_tl_blank = client.post(
        "/api/voice/tts/cues/timeline",
        json={"cues": [{"cue_id": "c0", "text": "   "}]},
    )
    assert resp_tl_blank.status_code == 200
    assert resp_tl_blank.json()["degraded"] is True
    assert quota_hits == []


@pytest.mark.asyncio
async def test_synthesize_cue_audio_include_base64_and_validation() -> None:
    wav = _make_wav_bytes(1250)

    async def ok_synth(*_a: Any, **_kw: Any):
        return wav, "audio/wav"

    res = await synthesize_cue_audio(
        "cue_b64",
        "验证 base64 返回。",
        language="zh",
        pace_mode="fast_45s",
        include_base64=True,
        synthesizer=ok_synth,
        provider_resolver=lambda _t: "local_onnx",
    )
    assert res.actual_duration_ms == 1250
    assert res.duration_source == "wav"
    assert res.provider == "local_onnx"
    assert res.pace_mode == "fast_45s"
    assert res.audio_base64 is not None

    with pytest.raises(ValueError, match="cue_id"):
        await synthesize_cue_audio("   ", "hello", synthesizer=ok_synth)

    with pytest.raises(ValueError, match="text"):
        await synthesize_cue_audio("c0", "   ", synthesizer=ok_synth)


@pytest.mark.asyncio
async def test_tts_cues_timeline_cue0_429_degrades_intended_tail_consistently(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Cue 0 hits 429, every unmeasured cue in the intended tail must be marked
    ``degraded=True, error_code="rate_limited"`` without invoking quota_guard or synthesizer."""
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="siliconflow", base_url="https://api.siliconflow.cn/v1"),
    )

    quota_calls = 0
    synth_calls: list[str] = []

    def _always_429_quota() -> None:
        nonlocal quota_calls
        quota_calls += 1
        raise HTTPException(status_code=429, detail="Daily voice allowance reached")

    async def _recording_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        synth_calls.append(text)
        return _make_wav_bytes(2000), "audio/wav"

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", _always_429_quota)
    monkeypatch.setattr(voice_router, "synthesize_speech", _recording_synth)

    # 1. Normal mode: Cue 0..2 all marked rate_limited; quota checked only for Cue 0, synthesizer never called
    resp = client.post(
        "/api/voice/tts/cues/timeline",
        json={
            "cues": [
                {"cue_id": "c0", "block_id": "b0", "text": "第一句", "start_ms": 0, "end_ms": 2000},
                {"cue_id": "c1", "block_id": "b1", "text": "第二句", "start_ms": 2000, "end_ms": 4000},
                {"cue_id": "c2", "block_id": "b2", "text": "第三句", "start_ms": 4000, "end_ms": 6000},
            ],
            "pace_mode": "standard",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["degraded"] is True
    assert body["degraded_reason"] == "rate_limited"
    assert quota_calls == 1
    assert synth_calls == []
    assert [(c["degraded"], c["error_code"]) for c in body["cues"]] == [
        (True, "rate_limited"),
        (True, "rate_limited"),
        (True, "rate_limited"),
    ]

    # 2. data_saver_mode=True: intended tail is only Cue 1 (Cue 2..3 are outside data_saver tail)
    quota_calls = 0
    resp_saver = client.post(
        "/api/voice/tts/cues/timeline",
        json={
            "cues": [
                {"cue_id": "c0", "block_id": "b0", "text": "第一句", "start_ms": 0, "end_ms": 2000},
                {"cue_id": "c1", "block_id": "b1", "text": "第二句", "start_ms": 2000, "end_ms": 4000},
                {"cue_id": "c2", "block_id": "b2", "text": "第三句", "start_ms": 4000, "end_ms": 6000},
                {"cue_id": "c3", "block_id": "b3", "text": "第四句", "start_ms": 6000, "end_ms": 8000},
            ],
            "data_saver_mode": True,
        },
    )
    assert resp_saver.status_code == 200, resp_saver.text
    saver_body = resp_saver.json()
    assert saver_body["degraded"] is True
    assert saver_body["degraded_reason"] == "rate_limited"
    assert quota_calls == 1
    assert synth_calls == []
    assert [(c["degraded"], c["error_code"]) for c in saver_body["cues"]] == [
        (True, "rate_limited"),
        (True, "rate_limited"),
        (False, None),
        (False, None),
    ]

    # 3. Pre-measured cue in tail stays non-degraded while unmeasured tail cues are marked rate_limited
    direct_quota_calls: list[str] = []
    direct_synth_calls: list[str] = []

    async def _direct_quota(txt: str) -> None:
        direct_quota_calls.append(txt)

    async def _upstream_429_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        direct_synth_calls.append(text)
        raise VoiceProviderHTTPError("Too many requests", status_code=429)

    batch = await synthesize_cue_timeline(
        [
            {"cue_id": "c0", "block_id": "b0", "text": "cue0", "start_ms": 0, "end_ms": 1500},
            {
                "cue_id": "c1",
                "block_id": "b1",
                "text": "cue1",
                "start_ms": 1500,
                "end_ms": 3000,
                "measured_duration_ms": 2500,
            },
            {"cue_id": "c2", "block_id": "b2", "text": "cue2", "start_ms": 3000, "end_ms": 4500},
        ],
        synthesizer=_upstream_429_synth,
        quota_guard=_direct_quota,
        provider_resolver=lambda _t: "siliconflow",
    )
    assert direct_quota_calls == ["cue0"]
    assert direct_synth_calls == ["cue0"]
    assert batch.degraded is True
    assert batch.degraded_reason == "rate_limited"
    assert [(it.degraded, it.error_code, it.timing.measured) for it in batch.items] == [
        (True, "rate_limited", False),
        (False, None, True),
        (True, "rate_limited", False),
    ]
    assert batch.items[1].timing.actual_duration_ms == 2500


@pytest.mark.asyncio
async def test_concurrent_tail_timeout_and_429_reports_rate_limited_and_propagates_base_exceptions() -> None:
    """Under max_concurrency > 1, a concurrent timeout finishing before a 429 must still report
    ``degraded_reason == 'rate_limited'`` deterministically, and BaseException signals must propagate."""
    synth_calls: list[str] = []
    cue1_timed_out = asyncio.Event()
    cue2_rate_limited = asyncio.Event()

    async def mixed_tail_synth(text: str, **_kwargs: Any) -> tuple[bytes, str]:
        synth_calls.append(text)
        if text == "cue0":
            return _make_wav_bytes(2000), "audio/wav"
        if text == "cue1":
            cue1_timed_out.set()
            raise VoiceProviderTimeout()
        if text == "cue2":
            await cue1_timed_out.wait()
            await asyncio.sleep(0.01)
            cue2_rate_limited.set()
            raise VoiceProviderHTTPError("Too many requests", status_code=429)
        if text == "cue3":
            # Holds semaphore slot until cue2 hits 429 so cue4 is deterministically halted.
            await cue2_rate_limited.wait()
            return _make_wav_bytes(1800), "audio/wav"
        return _make_wav_bytes(1800), "audio/wav"

    cues = [
        {"cue_id": f"c{i}", "block_id": f"b{i}", "text": f"cue{i}", "start_ms": i * 1500, "end_ms": (i + 1) * 1500}
        for i in range(5)
    ]
    batch = await synthesize_cue_timeline(
        cues,
        max_concurrency=2,
        synthesizer=mixed_tail_synth,
        provider_resolver=lambda _t: "siliconflow",
    )
    assert batch.degraded is True
    assert batch.degraded_reason == "rate_limited"
    assert batch.items[0].timing.measured is True
    assert (batch.items[1].degraded, batch.items[1].error_code) == (True, "timeout")
    assert (batch.items[2].degraded, batch.items[2].error_code) == (True, "rate_limited")
    assert batch.items[3].timing.measured is True
    assert (batch.items[4].degraded, batch.items[4].error_code) == (True, "rate_limited")
    assert "cue4" not in synth_calls

    # BaseException subclasses (KeyboardInterrupt / CancelledError) must NEVER be swallowed as provider_error.
    async def keyboard_interrupt_synth(_text: str, **_kwargs: Any) -> tuple[bytes, str]:
        raise KeyboardInterrupt("stop now")

    with pytest.raises(KeyboardInterrupt):
        await synthesize_cue_timeline(
            cues[:1],
            synthesizer=keyboard_interrupt_synth,
            provider_resolver=lambda _t: "local_onnx",
        )
