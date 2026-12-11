"""ADR-AUDIO-2.0 Phase 1 zero-mock hardware probes & unit tests for Tier 0/1 local TTS."""

from __future__ import annotations

import io
import os
from pathlib import Path
import sys
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from deeptutor.api.routers import voice as voice_router
from deeptutor.runtime.resource_guard import CRITICAL, NORMAL, PRESSURE, get_resource_guard
from deeptutor.services.config.provider_runtime import (
    TTS_PROVIDERS,
    resolve_tts_runtime_config,
)
from deeptutor.services.llm.billing_identity import transport_identity
from deeptutor.services.voice.adapters.local_onnx import (
    LocalOnnxTTSAdapter,
    is_local_onnx_runtime_available,
    is_local_onnx_session_loaded,
    unload_local_onnx_runtime,
)
from deeptutor.services.voice.adapters.os_native import (
    BatchSynthItem,
    OsNativeTTSAdapter,
    _speed_to_sapi_rate,
    is_os_native_tts_supported,
    list_os_native_voices,
)
from deeptutor.services.voice.config import TTSConfig
from deeptutor.services.voice.local_g2p import (
    clean_en_g2p,
    number_to_english_words,
    text_to_kokoro_phonemes,
)
from deeptutor.services.voice.local_packs import (
    DEFAULT_VOICE_PACK_ID,
    verify_local_voice_pack,
)

ISOLATED_KOKORO_CACHE = Path(
    os.environ.get("LUCERN_KOKORO_TEST_CACHE", str(Path.home() / ".cache" / "lucern-kokoro-test"))
)


def _decode_wav_pcm(wav_bytes: bytes) -> tuple[int, int, int, np.ndarray]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    return sr, ch, sw, pcm


def test_clean_room_g2p_numbers_and_stem_terms() -> None:
    assert number_to_english_words("2048") == "two thousand forty eight"
    assert number_to_english_words("-3.14") == "negative three point one four"
    ipa = clean_en_g2p("Eigen Cauchy ReLU LaTeX 42%")
    assert "ˈIɡən" in ipa
    assert "kOʃˈi" in ipa
    assert "ɹˈɛlu" in ipa
    assert "lˈAtɛk" in ipa
    zh_ph = text_to_kokoro_phonemes("你好，Eigen 特征值等于 2", language="zh")
    assert zh_ph and len(zh_ph) > 4


def test_sapi_rate_preserves_single_voice_dialogue_contrast() -> None:
    assert _speed_to_sapi_rate(1.0) == 0
    assert _speed_to_sapi_rate(1.07) >= 1
    assert _speed_to_sapi_rate(0.9) <= -1


def test_billing_identity_marks_local_tts_as_local_channel() -> None:
    for prov in ("local_onnx", "os_native"):
        cfg = TTSConfig(model="m", provider_name=prov, adapter=prov, base_url="", api_key="")
        ident = transport_identity(cfg)
        assert ident["channel"] == "local"
        assert ident["credential_revision"] is None


def test_retired_edge_catalog_silently_migrates_to_local_offline_tts() -> None:
    assert "local_onnx" in TTS_PROVIDERS and "os_native" in TTS_PROVIDERS
    legacy_edge = {
        "version": 1,
        "connections": [{"id": "speech", "provider": "edge"}],
        "services": {
            "tts": {
                "active_profile_id": "p",
                "active_model_id": "m",
                "profiles": [
                    {
                        "id": "p",
                        "provider_ref": {"connection_id": "speech", "binding": "edge"},
                        "models": [{"id": "m", "model": "edge-tts"}],
                    }
                ],
            }
        },
    }
    if is_os_native_tts_supported():
        cfg = resolve_tts_runtime_config(legacy_edge, text_hint="微积分基础")
        assert cfg.provider_name in {"local_onnx", "os_native"}
        assert cfg.adapter in {"local_onnx", "os_native"}


def test_local_tts_is_exempt_from_daily_cloud_quota(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quota_called = False

    def fail_if_quota_called() -> None:
        nonlocal quota_called
        quota_called = True
        raise AssertionError("Local offline TTS must NEVER deduct daily cloud quota!")

    async def fake_synth(*_a, **_kw):
        return b"RIFF\x00\x00\x00\x00WAVE", "audio/wav"

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", fail_if_quota_called)
    monkeypatch.setattr(voice_router, "_active_tts_is_local", lambda _hint="": True)
    monkeypatch.setattr(voice_router, "synthesize_speech", fake_synth)

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)
    resp = client.post("/api/voice/tts", json={"text": "你好", "language": "zh"})
    assert resp.status_code == 200
    assert quota_called is False


def test_capabilities_and_local_packs_endpoints() -> None:
    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)

    caps = client.get("/api/voice/capabilities")
    assert caps.status_code == 200
    body = caps.json()
    assert {"offline_mode", "local_pack_ready", "os_native_available", "active_tier"}.issubset(
        set(body.keys())
    )

    packs_resp = client.get("/api/voice/local-packs")
    assert packs_resp.status_code == 200
    packs_json = packs_resp.json()
    assert len(packs_json["packs"]) >= 1
    assert packs_json["packs"][0]["pack_id"] == DEFAULT_VOICE_PACK_ID
    assert packs_json["packs"][0]["license_spdx"] == "Apache-2.0"
    assert packs_json["packs"][0]["gpl_free_verified"] is True


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform != "win32", reason="Windows real SAPI5 zero-mock probe")
async def test_zero_mock_tier0_windows_os_native_single_process_batch() -> None:
    voices = await list_os_native_voices()
    assert len(voices) >= 1

    adapter = OsNativeTTSAdapter()
    wavs = await adapter.synthesize_batch(
        [
            BatchSynthItem(item_id="zh1", text="今天我们来复习定积分与特征值。", speed=1.0, language="zh"),
            BatchSynthItem(item_id="en1", text="Eigenvalues reveal invariant directions.", speed=1.07, language="en"),
        ]
    )
    assert len(wavs) == 2
    for wav_bytes in wavs:
        sr, ch, sw, pcm = _decode_wav_pcm(wav_bytes)
        assert (sr, ch, sw) == (24000, 1, 2)
        assert len(pcm) > 4000
        assert float(np.max(np.abs(pcm))) > 0.01


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (is_local_onnx_runtime_available() and ISOLATED_KOKORO_CACHE.is_dir()),
    reason="Requires real isolated Kokoro ONNX cache (D-L1-4)",
)
async def test_zero_mock_tier1_kokoro_onnx_synthesis_and_resource_guard_unload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(ISOLATED_KOKORO_CACHE))
    ok, err = verify_local_voice_pack(DEFAULT_VOICE_PACK_ID)
    assert ok is True, f"SHA-256 verification failed: {err}"

    adapter = LocalOnnxTTSAdapter()
    cfg = TTSConfig(
        model=DEFAULT_VOICE_PACK_ID,
        provider_name="local_onnx",
        adapter="local_onnx",
        voice="zf_001",
        response_format="wav",
        language="zh",
    )
    wav_bytes, ctype = await adapter.synthesize("今天学习 Eigen 特征值公式。", cfg)
    assert ctype == "audio/wav"
    sr, ch, sw, pcm = _decode_wav_pcm(wav_bytes)
    assert (sr, ch, sw) == (24000, 1, 2)
    assert len(pcm) > 8000
    assert float(np.max(np.abs(pcm))) > 0.01
    assert is_local_onnx_session_loaded() is True

    # Real ResourceGuard PRESSURE callback must immediately unload ONNX session to reclaim RAM!
    guard = get_resource_guard()
    for cb in list(guard._critical_callbacks):
        cb(PRESSURE)
    assert is_local_onnx_session_loaded() is False

    # Confirm CRITICAL also unloads cleanly and leaves runtime reusable after NORMAL
    wav2, _ = await adapter.synthesize("Hello world, Cauchy theorem.", cfg)
    assert len(wav2) > 1000 and is_local_onnx_session_loaded() is True
    for cb in list(guard._critical_callbacks):
        cb(CRITICAL)
    assert is_local_onnx_session_loaded() is False
    for cb in list(guard._critical_callbacks):
        cb(NORMAL)
    unload_local_onnx_runtime()
