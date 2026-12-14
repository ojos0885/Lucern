"""Page briefs must distinguish a supplied bitmap from a successful visual read."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from deeptutor.services.practice import closed_loop_engine as engine


@pytest.mark.parametrize("text,image", [("--- Page 33 ---\n(empty)", ""), ("", "data:image/png;base64,AA==")])
def test_no_claims_or_question_from_empty_page(tmp_path, monkeypatch, text, image):
    call = AsyncMock(return_value=None)
    monkeypatch.setattr(engine, "_call_llm_json", call)
    monkeypatch.setattr(engine, "_load_reading_excerpt_with_vision", lambda *a, **kw: (text, image, True))
    database = tmp_path / "study.db"
    with pytest.raises(ValueError, match="No readable text"):
        asyncio.run(engine.generate_reading_active_brief(database, material_id="slides", locator=33, language="en"))
    assert call.await_count == int(bool(image))
    assert not database.exists()


def test_discard_partial_vision_data_when_extracting_text(tmp_path, monkeypatch):
    source = "--- Page 33 ---\nAliasing\nThe effect of aliasing is to wrap frequencies."
    monkeypatch.setattr(engine, "_load_reading_excerpt_with_vision", lambda *a, **kw: (source, "image", True))
    monkeypatch.setattr(engine, "_call_llm_json", AsyncMock(return_value={
        "skeleton": ["Fabricated 9 Hz", "Fabricated 8 Hz"], "core_formula_and_boundary": "Fabricated values",
    }))
    brief = asyncio.run(engine.generate_reading_active_brief(tmp_path / "study.db", material_id="slides", locator=33))
    assert brief["locator"] == 33
    assert brief["is_offline_fallback"] and not brief["vision_used"]
    assert "Fabricated" not in str(brief)
    assert "wrap frequencies" in str(brief)
