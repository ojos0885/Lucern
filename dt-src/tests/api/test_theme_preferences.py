from __future__ import annotations

import asyncio
import json

from pydantic import ValidationError
import pytest

from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.api.routers.settings_domains import preferences as settings_preferences
from deeptutor.services.config.settings_spec import _THEME_CHOICES


@pytest.mark.parametrize("theme", ["light", "dark", "system"])
def test_theme_patch_preserves_other_preferences(monkeypatch, tmp_path, theme):
    settings_file = tmp_path / "interface.json"
    original = {
        "theme": "glass",
        "language": "zh",
        "response_language": "en",
        "code_block_theme": "dracula",
        "default_knowledge_base": "existing-textbook",
    }
    settings_file.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr(settings_common, "_settings_file", lambda: settings_file)

    response = asyncio.run(
        settings_preferences.update_theme(settings_preferences.ThemeUpdate(theme=theme))
    )

    assert response == {"theme": theme}
    assert json.loads(settings_file.read_text(encoding="utf-8")) == {
        **original,
        "theme": theme,
    }
    assert settings_preferences.UISettings(theme=theme).theme == theme
    assert settings_preferences.UISettingsUpdate(theme=theme).model_dump(exclude_unset=True) == {
        "theme": theme
    }


def test_both_theme_catalogs_offer_the_same_two_palettes_and_system_mode():
    themes = asyncio.run(settings_preferences.get_themes())["themes"]
    assert {theme["id"] for theme in themes} == {"system", "dark", "light"}
    assert {choice[0] for choice in _THEME_CHOICES} == {theme["id"] for theme in themes}


@pytest.mark.parametrize(
    "model",
    [
        settings_preferences.UISettings,
        settings_preferences.UISettingsUpdate,
        settings_preferences.ThemeUpdate,
    ],
)
def test_theme_contract_still_rejects_unknown_values(model):
    with pytest.raises(ValidationError):
        model(theme="unknown-glass")


def test_retired_theme_migrates_preferences_and_parked_draft(monkeypatch, tmp_path):
    from deeptutor.services.config.settings_draft import redact_draft
    from deeptutor.services.settings import interface_settings

    path = tmp_path / "interface.json"
    original = {"theme": "glass", "language": "zh", "default_knowledge_base": "math"}
    path.write_text(json.dumps(original), encoding="utf8")
    monkeypatch.setattr(settings_common, "_settings_file", lambda: path)
    monkeypatch.setattr(interface_settings, "_interface_settings_file", lambda: path)
    assert asyncio.run(settings_preferences.get_ui_settings())["theme"] == "light"
    assert interface_settings.get_ui_settings()["theme"] == "light"
    assert json.loads(path.read_text()) == original
    for model in (
        settings_preferences.UISettings,
        settings_preferences.UISettingsUpdate,
        settings_preferences.ThemeUpdate,
    ):
        assert model(theme="glass").theme == "light"
        assert model(theme="study").theme == "light"
    settings_preferences.patch_ui_settings(content_font_scale=110)
    assert json.loads(path.read_text()) == {**original, "theme": "light", "content_font_scale": 110}
    draft = {"extensions": {"ui": original, "unrelated": {"theme": "glass"}}}
    projected = redact_draft(draft)
    assert projected["extensions"]["ui"] == {**original, "theme": "light"}
    assert projected["extensions"]["unrelated"] == {"theme": "glass"}
    assert draft["extensions"]["ui"] == original
