from itertools import permutations

import pytest

from deeptutor.reading import quiz


def question(**updates):
    data = dict(prompt='标准正态分布的均值是下面哪个数值？', choices=['0', '1', '-1', '2'],
                correct_choice_index=0, evidence='standard normal distribution mean is zero')
    return quiz._QuizQuestion.model_validate({**data, **updates})


def test_every_permutation_preserves_the_answer_and_source(monkeypatch):
    positions = set()
    for order in permutations(range(4)):
        monkeypatch.setattr(quiz._CHOICE_RANDOM, 'shuffle', lambda a: a.__setitem__(slice(None), order))
        for correct in range(4):
            original = question(correct_choice_index=correct)
            before = original.model_dump()
            result = quiz._shuffle_choices(original)
            assert result.choices[result.correct_choice_index] == original.choices[correct]
            assert sorted(result.choices) == sorted(original.choices)
            assert result.evidence == original.evidence and result.prompt == original.prompt
            assert original.model_dump() == before
            positions.add(result.correct_choice_index)
    assert positions == {0, 1, 2, 3}


@pytest.mark.parametrize('dependent', [
    '以上都正确', '上述两项均不成立', '前两个选项', '第 3 项', '选项Ａ与Ｂ', '答案 A',
    'All of the above', 'None of the above', 'Options A and B', 'B or D',
    'The first choice', 'The latter', 'A. zero', '（Ｂ）one',
])
def test_order_dependent_choices_retain_original_meaning(monkeypatch, dependent):
    def no_shuffle(_):
        pytest.fail('Position-dependent question was rearranged')
    monkeypatch.setattr(quiz._CHOICE_RANDOM, 'shuffle', no_shuffle)
    original = question(choices=['0', '1', '-1', dependent])
    assert quiz._shuffle_choices(original) is original
    original = question(prompt='Which is correct: '+dependent+'?')
    if not quiz._OPTION_LABEL.match(dependent):
        assert quiz._shuffle_choices(original) is original


def test_event_names_are_not_option_references(monkeypatch):
    monkeypatch.setattr(quiz._CHOICE_RANDOM, 'shuffle', lambda a: a.reverse())
    result = quiz._shuffle_choices(question(
        prompt='已知事件 A 满足 P(A)>0，条件概率 P(B|A) 等于什么？',
        choices=['P(AB)/P(A)', 'P(A)/P(AB)', 'P(A)P(B)', 'P(AB)/P(B)']))
    assert result.correct_choice_index == 3
    assert result.choices[3] == 'P(AB)/P(A)'
