from __future__ import annotations

from unittest.mock import AsyncMock

from fastapi import HTTPException
import httpx
from pydantic import ValidationError
import pytest

from deeptutor.api.routers import voice


@pytest.mark.asyncio
async def test_voice_limits_input_before_contacting_provider(monkeypatch):
    upload = AsyncMock()
    upload.read.return_value = b"a" * 4
    monkeypatch.setattr(voice, "_MAX_AUDIO_BYTES", 3)
    with pytest.raises(HTTPException) as over:
        await voice.speech_to_text(upload, None)
    assert over.value.status_code == 413
    upload.read.assert_awaited_once_with(4)
    with pytest.raises(ValidationError):
        voice.TTSRequest(text="x" * 16001)
    assert len(voice.TTSRequest(text="x" * 16000).text) == 16000


@pytest.mark.asyncio
async def test_voice_timeout_has_same_http_contract_for_both_directions(monkeypatch):
    for name in ("transcribe_audio", "synthesize_speech"):
        monkeypatch.setattr(voice, name, AsyncMock(side_effect=voice.VoiceProviderTimeout()))
    upload = AsyncMock(filename="clip.wav", content_type="audio/wav")
    upload.read.return_value = b"clip"
    for call, args in [
        (voice.speech_to_text, (upload, None)),
        (voice.text_to_speech, (voice.TTSRequest(text="hello"),)),
    ]:
        with pytest.raises(HTTPException) as timeout:
            await call(*args)
        assert timeout.value.status_code == 504
