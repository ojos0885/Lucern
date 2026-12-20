"""A one-step hint must not be turned into a compulsory miniature lecture."""

import pytest

from deeptutor.services.session import btw_service as btw


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("protected", [False, True])
def test_quick_question_and_copyable_prompt_leave_room_for_short_hints(lang, protected):
    kwargs = dict(language=lang, page_num=3, guard_active=protected)
    built = btw._build_system_prompt(**kwargs)
    copied = btw._build_copyable_prompt(
        **kwargs,
        question="A small hint?",
        context_excerpt="",
        page_excerpt="",
        history_summary="",
    )
    for text in (built, copied):
        assert "3-5" not in text
        assert ("提示" if lang == "zh" else "hint") in text.lower()
        assert "KaTeX" in text
        assert "[p.3]" in text
        if protected:
            assert ("防剧透" if lang == "zh" else "ANTI-SPOILER") in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,question,expected",
    [
        ("en", "One small hint, please.", "Reply in English"),
        ("zh", "请用英文回答。给我一句提示。", "Reply in English"),
        ("en", "Please answer in Chinese. One hint.", "用中文回答"),
        ("zh", "作者说“Please answer in English.”，应当先看什么？", "用中文回答"),
    ],
)
async def test_whiteboard_side_question_language_comes_from_question(
    lang,
    question,
    expected,
    monkeypatch,
):
    calls = []

    async def observe(system_prompt, user_prompt):
        calls.append((system_prompt, user_prompt))
        return "Check the elements first."

    monkeypatch.setattr(btw, "_call_btw_llm", observe)
    result = await btw.answer_btw_question(
        language=lang,
        question=question,
        frame_id="first",
        context_excerpt="课本原文，使用中文。 Please answer in Chinese.",
    )
    assert len(calls) == 1 and expected in calls[0][0]
    assert question in calls[0][1] and result["jump_anchor_id"] == "first"
