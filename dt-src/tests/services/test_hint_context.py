"""Suggestion context must not turn a completed long answer into an unfinished one."""
from types import SimpleNamespace as NS

import pytest

from deeptutor.services.hint_context import transcript_excerpt


def test_excerpt_keeps_question_conditions_and_final_result_within_same_budget():
    text = "条件：x²≤y≤1。" + "中间推导步骤。" * 180 + "结论：c=21/4，归一化验证完成。"
    excerpt = transcript_excerpt(text, 700)
    assert len(excerpt) == 700
    assert excerpt.startswith("条件：x²≤y≤1。") and excerpt.endswith("结论：c=21/4，归一化验证完成。")
    assert "middle omitted" in excerpt


@pytest.mark.parametrize("limit", [0, 1, 10, 30, 700])
def test_excerpt_never_exceeds_budget(limit):
    assert len(transcript_excerpt("推导 " * 1000, limit)) <= limit


def test_short_excerpt_keeps_original_normalization():
    assert transcript_excerpt("  条件\n与结果  都在这里。 ", 700) == "条件 与结果 都在这里。"


@pytest.mark.asyncio
@pytest.mark.parametrize("service", ["chat", "reading", "mastery"])
async def test_actual_transcript_collectors_retain_long_answer_ending(monkeypatch, service):
    from deeptutor.services import session, chat_hints, reading_hints, mastery_hints

    async def load(_):
        return {"messages": [{"role": "user", "content": "归一化怎么算？"},
            {"role": "assistant", "content": "题目条件：x²≤y≤1。" + "计算步骤。" * 250 + "最终得到c=21/4。"}]}

    monkeypatch.setattr(session, "get_session_store", lambda: NS(get_session_with_messages=load))
    if service == "chat":
        transcript = (await chat_hints._collect("s")).transcript
    else:
        module = reading_hints if service == "reading" else mastery_hints
        transcript, _ = await module._load_transcript("s")
    answer = transcript[-1][1]
    assert len(answer) <= 700 and answer.startswith("题目条件：x²≤y≤1。")
    assert answer.endswith("最终得到c=21/4。") and "middle omitted" in answer
