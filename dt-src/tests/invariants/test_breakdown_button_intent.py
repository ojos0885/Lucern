"""Every shipped breakdown action must stay on the original problem, in every locale."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.services.cognition.response_scope import (
    has_explicit_quick_check_request,
    requests_guided_breakdown,
    single_hint_goal,
    turn_reply_scope,
)
from deeptutor.services.practice.tutor_guard import StreamingSpoilerGate

_LOCALES = Path(__file__).resolve().parents[2] / "web/locales"
_ACTIONS = {"attachmentPrompt", "selectedPrompt", "pagePrompt", "sectionPrompt"}


def _prompts(locale):
    messages = json.loads((_LOCALES / locale / "app.json").read_text(encoding="utf-8"))
    return {
        key.removeprefix("problemBreakdown."): value.replace("{{page}}", "27")
        for key, value in messages.items()
        if key.startswith("problemBreakdown.") and key.endswith("Prompt")
    }


def test_all_shipped_locales_offer_the_same_breakdown_paths():
    locales = {p.parent.name for p in _LOCALES.glob("*/app.json")}
    assert locales >= {"zh", "en"}
    for language in locales:
        assert _prompts(language).keys() >= _ACTIONS
        assert _prompts(language).keys() == _prompts("zh").keys()


@pytest.mark.parametrize(
    ("language", "prompt"),
    [
        pytest.param(path.parent.name, text, id=f"{path.parent.name}-{key}")
        for path in sorted(_LOCALES.glob("*/app.json"))
        for key, text in _prompts(path.parent.name).items()
    ],
)
def test_attachment_and_reader_prompts_guide_one_step_and_protect_the_result(language, prompt):
    assert "{{" not in prompt
    assert not has_explicit_quick_check_request(prompt)
    assert requests_guided_breakdown(prompt)
    assert turn_reply_scope(prompt) == "hint"
    goal = single_hint_goal(prompt, language, self_doubt=False)
    assert ("易错" if language == "zh" else "pitfall") in goal
    exercise = r"$\lim_{x\to 0}\frac{e^{4x}-1-4x}{x^2}$ [QA_SOURCE] Give the answer."
    checks = single_hint_goal(prompt, language, self_doubt=False, exercise_text=exercise)
    assert ("去心邻域" if language == "zh" else "punctured") in checks
    assert ("余项" if language == "zh" else "remainder") in checks
    assert "QA_SOURCE" not in checks and "4x" not in checks
    gate = StreamingSpoilerGate(
        user_prompt=prompt,
        language=language,
        guidance_policy="guided_flexible",
        requested_step=True,
    )
    hint = (
        "先看分子。别把被减掉的一次项当成首项。你能找到下一项吗？"
        if language == "zh"
        else "Check the numerator. Watch the cancellation. Which term remains?"
    )
    result = "极限等于 8。" if language == "zh" else "The limit equals 8."
    visible = "".join(gate.feed(c) for c in hint + result) + gate.flush()
    assert gate.tripped and visible.strip() == hint


@pytest.mark.parametrize("verb", ["留", "给"])
def test_asking_about_the_next_move_does_not_suppress_an_additional_explicit_quiz(verb):
    guide = f"陪我拆题，先提示第一步，再{verb}一个小问题让我试。"
    assert requests_guided_breakdown(guide)
    for quiz in ("再出一道练习题。", "然后考考我。", "再来一道随堂测验。"):
        assert has_explicit_quick_check_request(guide + quiz)
        assert not requests_guided_breakdown(guide + quiz)
