"""Voice router tests — /tts and /stt request/response contracts."""

from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace
from typing import Any
import wave

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import voice as voice_router
from deeptutor.services.config import provider_runtime
from deeptutor.services.voice import VoiceProviderError
from deeptutor.services.voice.base import VoiceProviderTimeout


@pytest.fixture()
def client() -> TestClient:
    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    return TestClient(app)


def test_tts_returns_audio_bytes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    async def fake_synth(text: str, *, voice=None, response_format=None, **_: Any):
        captured["text"] = text
        captured["voice"] = voice
        captured["format"] = response_format
        return b"audio-bytes", "audio/mpeg"

    monkeypatch.setattr(voice_router, "synthesize_speech", fake_synth)
    resp = client.post("/api/voice/tts", json={"text": "hello", "voice": "nova"})
    assert resp.status_code == 200
    assert resp.content == b"audio-bytes"
    assert resp.headers["content-type"] == "audio/mpeg"
    assert captured == {"text": "hello", "voice": "nova", "format": None}


def test_tts_wraps_pcm_bytes_as_browser_playable_wav(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pcm = b"\x00\x00\x01\x00" * 12

    async def fake_synth(text: str, *, voice=None, response_format=None, **_: Any):
        return pcm, "audio/pcm;rate=24000;channels=1"

    monkeypatch.setattr(voice_router, "synthesize_speech", fake_synth)
    resp = client.post("/api/voice/tts", json={"text": "hello"})

    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/wav"
    assert resp.content.startswith(b"RIFF")
    with wave.open(io.BytesIO(resp.content), "rb") as wav:
        assert wav.getframerate() == 24000
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.readframes(wav.getnframes()) == pcm


def test_tts_rejects_empty_text(client: TestClient) -> None:
    resp = client.post("/api/voice/tts", json={"text": ""})
    assert resp.status_code == 422  # pydantic min_length


def test_tts_provider_error_is_502(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*_: Any, **__: Any):
        raise VoiceProviderError("upstream down")

    monkeypatch.setattr(voice_router, "synthesize_speech", boom)
    resp = client.post("/api/voice/tts", json={"text": "hi"})
    assert resp.status_code == 502
    assert "upstream down" in resp.json()["detail"]


def test_tts_missing_config_is_400(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_config(*_: Any, **__: Any):
        raise ValueError("No active TTS model is configured.")

    monkeypatch.setattr(voice_router, "synthesize_speech", no_config)
    resp = client.post("/api/voice/tts", json={"text": "hi"})
    assert resp.status_code == 400


def test_tts_timeout_is_504_with_an_actionable_setting(client, monkeypatch) -> None:
    async def timeout(*args, **kwargs):
        raise VoiceProviderTimeout()

    monkeypatch.setattr(voice_router, "synthesize_speech", timeout)
    resp = client.post("/api/voice/tts", json={"text": "hello"})
    assert resp.status_code == 504
    assert "Request timeout (seconds)" in resp.json()["detail"]


def test_stt_returns_text(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    async def fake_transcribe(audio: bytes, *, filename: str, content_type: str, language=None):
        captured["bytes"] = len(audio)
        captured["filename"] = filename
        captured["content_type"] = content_type
        return "hello world"

    monkeypatch.setattr(voice_router, "transcribe_audio", fake_transcribe)
    resp = client.post(
        "/api/voice/stt",
        files={"file": ("clip.webm", b"audiobytes", "audio/webm")},
    )
    assert resp.status_code == 200
    assert resp.json() == {"text": "hello world"}
    assert captured["filename"] == "clip.webm"
    assert captured["bytes"] == 10
    assert captured["content_type"] == "audio/webm"


def test_stt_forwards_the_browser_reported_mime_verbatim(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The route reports what the client sent; the adapter owns wire shaping.

    Stripping the codec parameter happens once, at the boundary that puts the
    value on the wire (``OpenAICompatSTTAdapter._post_multipart``), so the route
    must not normalize it a second time.
    """
    captured: dict[str, Any] = {}

    async def fake_transcribe(audio: bytes, *, filename: str, content_type: str, language=None):
        captured["content_type"] = content_type
        return "hello"

    monkeypatch.setattr(voice_router, "transcribe_audio", fake_transcribe)
    resp = client.post(
        "/api/voice/stt",
        files={"file": ("recording.webm", b"audiobytes", "audio/webm;codecs=opus")},
    )
    assert resp.status_code == 200
    assert captured["content_type"] == "audio/webm;codecs=opus"


def test_stt_rejects_empty_upload(client: TestClient) -> None:
    resp = client.post(
        "/api/voice/stt",
        files={"file": ("empty.webm", b"", "audio/webm")},
    )
    assert resp.status_code == 400


def test_voice_capabilities_reports_local_and_cloud_stt_tiers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(provider_runtime, "_is_offline_mode_enabled", lambda: False)
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="openai"),
    )

    # Local vLLM STT
    monkeypatch.setattr(
        provider_runtime,
        "resolve_stt_runtime_config",
        lambda: SimpleNamespace(provider_name="vllm", base_url="http://localhost:8000/v1"),
    )
    local_resp = client.get("/api/voice/capabilities")
    assert local_resp.status_code == 200
    local_data = local_resp.json()
    assert local_data["stt_configured"] is True
    assert local_data["stt_tier"] == "local_endpoint"
    assert local_data["stt_is_local"] is True
    assert local_data["stt_provider_label"] == "vLLM / Local"

    # Custom loopback URL even with openai/custom binding is also treated as local_endpoint
    monkeypatch.setattr(
        provider_runtime,
        "resolve_stt_runtime_config",
        lambda: SimpleNamespace(provider_name="custom", base_url="http://127.0.0.1:9000/v1"),
    )
    loopback_resp = client.get("/api/voice/capabilities")
    assert loopback_resp.status_code == 200
    assert loopback_resp.json()["stt_tier"] == "local_endpoint"
    assert loopback_resp.json()["stt_is_local"] is True

    # Cloud OpenAI STT
    monkeypatch.setattr(
        provider_runtime,
        "resolve_stt_runtime_config",
        lambda: SimpleNamespace(provider_name="openai", base_url="https://api.openai.com/v1"),
    )
    cloud_resp = client.get("/api/voice/capabilities")
    assert cloud_resp.status_code == 200
    cloud_data = cloud_resp.json()
    assert cloud_data["stt_tier"] == "cloud"
    assert cloud_data["stt_is_local"] is False
    assert cloud_data["stt_provider_label"] == "OpenAI"


def test_stt_exempts_local_endpoint_from_learner_quota(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    quota_calls: list[str] = []

    def _record_quota() -> None:
        quota_calls.append("called")

    async def fake_transcribe(*_args: Any, **_kwargs: Any) -> str:
        return "local transcript"

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", _record_quota)
    monkeypatch.setattr(voice_router, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(
        provider_runtime,
        "resolve_stt_runtime_config",
        lambda: SimpleNamespace(provider_name="vllm", base_url="http://127.0.0.1:8000/v1"),
    )

    resp = client.post(
        "/api/voice/stt",
        files={"file": ("clip.webm", b"audiobytes", "audio/webm")},
    )
    assert resp.status_code == 200
    assert resp.json() == {"text": "local transcript"}
    assert quota_calls == []


def test_stt_enforces_learner_quota_for_cloud_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    quota_calls: list[str] = []

    def _reject_quota() -> None:
        quota_calls.append("called")
        raise HTTPException(status_code=429, detail="Daily voice allowance reached")

    async def fake_transcribe(*_args: Any, **_kwargs: Any) -> str:
        return "should not run"

    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", _reject_quota)
    monkeypatch.setattr(voice_router, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(
        provider_runtime,
        "resolve_stt_runtime_config",
        lambda: SimpleNamespace(provider_name="openai", base_url="https://api.openai.com/v1"),
    )

    resp = client.post(
        "/api/voice/stt",
        files={"file": ("clip.webm", b"audiobytes", "audio/webm")},
    )
    assert resp.status_code == 429
    assert quota_calls == ["called"]


def test_structure_question_uses_0_token_fallback_when_offline_or_unconfigured(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.onboarding import readiness

    monkeypatch.setattr(provider_runtime, "_is_offline_mode_enabled", lambda: False)
    monkeypatch.setattr(readiness, "is_llm_configured", lambda: False)

    zh_resp = client.post(
        "/api/voice/structure-question",
        json={
            "transcript": "我已知条件概率是缩小样本空间，但是为什么独立和互斥不能同时成立，请问怎么判断？",
            "language": "zh",
        },
    )
    assert zh_resp.status_code == 200, zh_resp.text
    zh_body = zh_resp.json()
    assert zh_body["used_llm"] is False
    assert zh_body["known"]
    assert zh_body["stuck_point"]
    assert zh_body["goal"]
    assert "【已知】" in zh_body["formatted_prompt"]
    assert "【卡点】" in zh_body["formatted_prompt"]
    assert "【目标】" in zh_body["formatted_prompt"]

    # Explicit offline mode also guarantees 0-token fallback
    monkeypatch.setattr(provider_runtime, "_is_offline_mode_enabled", lambda: True)
    en_resp = client.post(
        "/api/voice/structure-question",
        json={
            "transcript": "I already know the chain rule, but I am confused about the Jacobian determinant, how do I verify it?",
            "language": "en",
        },
    )
    assert en_resp.status_code == 200, en_resp.text
    en_body = en_resp.json()
    assert en_body["used_llm"] is False
    assert "chain rule" in en_body["known"].lower()
    assert "jacobian" in en_body["stuck_point"].lower()
    assert en_body["goal"]
    assert "Known:" in en_body["formatted_prompt"]


def test_structure_question_falls_back_on_timeout_and_parses_llm_json(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(provider_runtime, "_is_offline_mode_enabled", lambda: False)

    # 1. Timeout fallback
    monkeypatch.setattr(voice_router, "_STRUCTURE_LLM_TIMEOUT_SECONDS", 0.02)

    async def slow_llm(_prompt: str, _system: str) -> str:
        await asyncio.sleep(0.2)
        return '{"known": "x", "stuck_point": "y", "goal": "z"}'

    monkeypatch.setattr(voice_router, "_complete_structure_question", slow_llm)
    timeout_resp = client.post(
        "/api/voice/structure-question",
        json={"transcript": "我学过微积分但卡在换元积分上限怎么变，帮我梳理一下"},
    )
    assert timeout_resp.status_code == 200
    assert timeout_resp.json()["used_llm"] is False

    # 2. Fast valid LLM JSON response
    monkeypatch.setattr(voice_router, "_STRUCTURE_LLM_TIMEOUT_SECONDS", 4.0)

    async def fast_llm(_prompt: str, _system: str) -> str:
        return (
            '```json\n'
            '{"known": "u-substitution formula", "stuck_point": "updating bounds", "goal": "check endpoint change"}\n'
            '```'
        )

    monkeypatch.setattr(voice_router, "_complete_structure_question", fast_llm)
    ok_resp = client.post(
        "/api/voice/structure-question",
        json={
            "transcript": "I know u-substitution but keep forgetting to update the limits, can you help?",
            "language": "en",
        },
    )
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["used_llm"] is True
    assert ok_data["known"] == "u-substitution formula"
    assert ok_data["stuck_point"] == "updating bounds"
    assert ok_data["goal"] == "check endpoint change"
    assert "Known: u-substitution formula" in ok_data["formatted_prompt"]
