from unittest.mock import AsyncMock
import pytest
from deeptutor.services.practice.hints import HintGenerationError, generate_hint, leaks_answer


@pytest.mark.parametrize('content', [
    '答案可以写成 Φ((x₂−μ)/σ)−Φ((x₁−μ)/σ)。',
    '下一步得到 $Φ( (x₂−μ) / σ ) − Φ( (x₁−μ) / σ )$。',
])
def test_full_formula_option_is_rejected_even_without_new_numbers(content):
    entry={'question': '如何表达正态分布的区间概率？', 'correct_answer': 'A',
           'options': {'A': 'Φ((x₂−μ)/σ)−Φ((x₁−μ)/σ)', 'B': 'other'}}
    assert leaks_answer(content, entry)
    assert not leaks_answer('先考虑分布函数与区间概率之间的关系。', entry)


@pytest.mark.asyncio
async def test_overlong_first_hint_is_repaired_within_existing_bounded_budget(monkeypatch):
    complete=AsyncMock(side_effect=['先考虑分布函数。'*20, '先比较区间两端的累积概率。'])
    monkeypatch.setattr('deeptutor.services.llm.complete', complete)
    result,_=await generate_hint({'question': '求概率', 'correct_answer': '0.31'}, 1)
    assert result=='先比较区间两端的累积概率。'
    assert complete.await_count==2
    assert all(call.kwargs['max_retries']==0 for call in complete.call_args_list)


@pytest.mark.asyncio
async def test_unrepaired_long_hint_never_reaches_the_learner(monkeypatch):
    complete=AsyncMock(return_value='这是一个太长的提示。'*30)
    monkeypatch.setattr('deeptutor.services.llm.complete', complete)
    with pytest.raises(HintGenerationError):
        await generate_hint({'question': '求概率', 'correct_answer': '0.31'}, 2)
    assert complete.await_count==3
