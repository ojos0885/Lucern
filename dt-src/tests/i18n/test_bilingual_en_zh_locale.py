"""Strict bilingual (en / zh) convergence contract tests (R74 P1.2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_args

import pytest

from deeptutor.core.response_languages import (
    SUPPORTED_RESPONSE_LANGUAGES,
    validate_reply_language_override,
)
from deeptutor.runtime.banner import LABELS, _pick_language
from deeptutor.services.config.settings_spec import (
    _LANGUAGE_CHOICES,
    _RESPONSE_LANGUAGE_CHOICES,
)
from deeptutor.services.i18n import _MESSAGES, _parse_language
from deeptutor.services.settings.interface_settings import (
    UiLanguage,
    _normalize_language,
    _normalize_response_language,
    resolve_languages,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_LOCALES = REPO_ROOT / "web" / "locales"


def test_only_en_and_zh_locale_directories_exist() -> None:
    dirs = sorted(p.name for p in WEB_LOCALES.iterdir() if p.is_dir() and not p.name.startswith("."))
    assert dirs == ["en", "zh"]


def test_backend_enums_and_choices_strictly_bilingual() -> None:
    assert set(get_args(UiLanguage)) == {"en", "zh"}
    assert SUPPORTED_RESPONSE_LANGUAGES == ("en", "zh")
    assert [code for code, _, _ in _LANGUAGE_CHOICES] == ["en", "zh"]
    assert [code for code, _, _ in _RESPONSE_LANGUAGE_CHOICES] == ["en", "zh"]
    assert sorted(LABELS.keys()) == ["en", "zh"]
    assert sorted(_MESSAGES.keys()) == ["en", "zh"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("en", "en"),
        ("en-US", "en"),
        ("English", "en"),
        ("zh", "zh"),
        ("zh-CN", "zh"),
        ("zh-TW", "zh"),
        ("cn", "zh"),
        ("Chinese", "zh"),
        ("fr", "en"),
        ("de-DE", "en"),
        ("ja", "en"),
        ("ko", "en"),
        ("pt-BR", "en"),
        ("tr", "en"),
        ("uk", "en"),
        ("vi", "en"),
        ("pl", "en"),
    ],
)
def test_normalizers_accept_en_zh_and_fallback_safely(raw: str, expected: str) -> None:
    assert _normalize_language(raw) == expected
    assert _normalize_response_language(raw) == expected
    assert _parse_language(raw) == expected
    assert _pick_language(raw) == expected


def test_reply_language_override_rejects_retired_codes() -> None:
    assert validate_reply_language_override(None) is None
    assert validate_reply_language_override("en") == "en"
    assert validate_reply_language_override("zh") == "zh"
    with pytest.raises(ValueError):
        validate_reply_language_override("fr")


def test_legacy_saved_retired_language_recovers_to_en() -> None:
    resolved = resolve_languages({"language": "fr", "response_language": "vi"})
    assert resolved == {"language": "en", "response_language": "en"}


def test_en_and_zh_app_json_have_exact_key_parity() -> None:
    en = json.loads((WEB_LOCALES / "en" / "app.json").read_text(encoding="utf-8"))
    zh = json.loads((WEB_LOCALES / "zh" / "app.json").read_text(encoding="utf-8"))
    assert set(en.keys()) == set(zh.keys())
