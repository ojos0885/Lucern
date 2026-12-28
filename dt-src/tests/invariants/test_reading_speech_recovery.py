"""An unavailable voice must never block reading or start another paid attempt."""

import asyncio
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from deeptutor.api.routers import reading_extensions as reader


@pytest.mark.asyncio
async def test_voice_timeout_cancels_work_and_returns_browser_fallback(monkeypatch) -> None:
    attempts = []
    cancelled = asyncio.Event()

    async def blocked(text):
        attempts.append(text)
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(reader, "assert_learning_material", lambda _: None)
    monkeypatch.setattr(reader, "allowed_reading_extensions", lambda: {"read_aloud"})
    monkeypatch.setattr(reader, "get_reading_extension_registry", lambda: {"read_aloud": object()})
    monkeypatch.setattr(
        reader, "ReadingStore", lambda: SimpleNamespace(unit_text=lambda *_: "verified")
    )
    monkeypatch.setattr(reader, "synthesize_speech", blocked)
    monkeypatch.setattr(reader, "READ_ALOUD_TIMEOUT_S", 0.03)

    with pytest.raises(HTTPException) as caught:
        await asyncio.wait_for(
            reader.read_material_aloud("lesson", reader.ReadAloudAudioPayload(locator=1)), timeout=1
        )
    assert caught.value.status_code == 504
    assert "browser" in str(caught.value.detail).lower()
    assert cancelled.is_set()
    assert attempts == ["verified"]
