"""Mastery Path prompts must not fall back to Chinese for every other language.

Only ``en.yaml`` and ``zh.yaml`` exist, and the old candidate list was
``[lang, "zh" if lang != "zh" else "en"]`` — so a Japanese learner got Chinese
prompt scaffolding while the rest of the book stayed Japanese (issue #712).
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from deeptutor.learning.prompts import (
    get_learning_prompts,
    notebook_generation_prompts,
    prompt_text,
)

_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{[A-Za-z_][A-Za-z0-9_]*\}(?!\})")


def _collect_leaf_paths(data: Any, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            out.update(_collect_leaf_paths(v, path))
    elif isinstance(data, str):
        out[prefix] = data
    return out


@pytest.mark.parametrize("code", ["ja", "ko", "fr", "de", "ru"])
def test_a_language_without_its_own_file_lands_on_english(code: str) -> None:
    assert get_learning_prompts(code) == get_learning_prompts("en")


def test_a_regional_chinese_code_still_gets_the_chinese_file() -> None:
    assert get_learning_prompts("zh-tw") == get_learning_prompts("zh")


def test_the_two_shipped_locales_are_unchanged() -> None:
    chinese = get_learning_prompts("zh")
    english = get_learning_prompts("en")

    assert chinese and english
    assert chinese != english


@pytest.mark.parametrize(
    ("code", "label"),
    [("ja", "日本語"), ("ko", "한국어"), ("fr", "Français")],
)
def test_notebook_prompts_ask_the_model_for_the_requested_language(code: str, label: str) -> None:
    """English scaffolding is fine; English *output* for a Japanese learner is not."""
    system_prompt, _user_prompt = notebook_generation_prompts(code, "[]")

    assert label in system_prompt


def test_notebook_prompts_still_carry_a_directive_for_the_shipped_locales() -> None:
    zh_system, _ = notebook_generation_prompts("zh", "[]")
    en_system, _ = notebook_generation_prompts("en", "[]")

    assert "中文（简体）" in zh_system
    assert "in English" in en_system


def test_zh_and_en_learning_prompts_have_full_key_and_placeholder_parity() -> None:
    zh_leaves = _collect_leaf_paths(get_learning_prompts("zh"))
    en_leaves = _collect_leaf_paths(get_learning_prompts("en"))

    assert set(zh_leaves.keys()) == set(en_leaves.keys())
    for key in sorted(zh_leaves.keys()):
        zh_ph = set(_PLACEHOLDER_RE.findall(zh_leaves[key]))
        en_ph = set(_PLACEHOLDER_RE.findall(en_leaves[key]))
        assert zh_ph == en_ph, f"Placeholder mismatch on {key}: zh={zh_ph} vs en={en_ph}"


def test_socratic_tutor_and_aligned_prompts_enforce_five_disciplines_without_zone_a_pollution() -> None:
    zh_socratic = prompt_text("zh", "socratic_tutor.system")
    en_socratic = prompt_text("en", "socratic_tutor.system")

    assert zh_socratic and en_socratic
    assert set(_PLACEHOLDER_RE.findall(zh_socratic)) == set()
    assert set(_PLACEHOLDER_RE.findall(en_socratic)) == set()

    # 5 anti-fake-understanding disciplines present in both locales
    for marker in ("善意脑补", "停止", "5 类高认知问法", "魔鬼代言人", "无提示回忆", "换用新角度"):
        assert marker in zh_socratic
    for marker in (
        "charitable",
        "stop immediately",
        "5 high-cognitive question types",
        "Devil's advocate",
        "unprompted recall",
        "different angle",
    ):
        assert marker in en_socratic

    # Aligned existing prompts preserve formatting & schemas
    assert '{"passed": true/false' in prompt_text("zh", "feynman.system")
    assert '{"passed": true/false' in prompt_text("en", "feynman.system")
    assert "善意脑补" in prompt_text("zh", "feynman.system")
    assert "charitable interpretation" in prompt_text("en", "feynman.system")
    assert "换用新角度" in prompt_text("zh", "explain.system")
    assert "different angle" in prompt_text("en", "explain.system")
    assert "无提示回忆" in prompt_text("zh", "review.system")
    assert "unprompted-recall" in prompt_text("en", "review.system")
