"""Stage 0.5 Round 2 tests: pedagogical formatting prompt and conservative answer equivalence."""

from __future__ import annotations

from deeptutor.services.practice.answers import check_answer
from deeptutor.services.session.turns.executor import _format_answer_bands


def test_format_answer_bands_guides_general_qa_without_material():
    zh_prompt = _format_answer_bands(has_material=False, user_text="什么是梯度下降？", language="zh")
    assert "<details>" in zh_prompt
    assert "不要编造 `[原文]`" in zh_prompt

    en_prompt = _format_answer_bands(
        has_material=False, user_text="Explain gradient descent intuitively", language="en"
    )
    assert "<details>" in en_prompt
    assert "Never fabricate" in en_prompt


def test_check_answer_numeric_fraction_and_true_false_equivalence():
    numeric_entry = {"question_type": "numeric", "correct_answer": "0.5", "options": {}}
    assert check_answer(numeric_entry, "1/2") is True
    assert check_answer(numeric_entry, "$\\frac{1}{2}$") is True
    assert check_answer(numeric_entry, "50%") is True
    assert check_answer(numeric_entry, "x = 0.50") is True
    assert check_answer(numeric_entry, "0.25") is False

    tf_entry = {"question_type": "true_false", "correct_answer": "正确", "options": {}}
    assert check_answer(tf_entry, "true") is True
    assert check_answer(tf_entry, "√") is True
    assert check_answer(tf_entry, "false") is False

    # Prose / short_answer must stay conservative (None -> self assessment)
    prose_entry = {"question_type": "short_answer", "correct_answer": "0.5", "options": {}}
    assert check_answer(prose_entry, "1/2") is None

    # Fullwidth MCQ key normalization
    mcq_entry = {
        "question_type": "single_choice",
        "options": {"A": "Linear", "B": "Quadratic"},
        "correct_answer": "A",
    }
    assert check_answer(mcq_entry, "ａ") is True
    assert check_answer(mcq_entry, "B") is False


def test_numeric_grading_preserves_ordered_values_and_bounds_exact_parsing():
    entry = {"question_type": "numeric", "options": {}}
    assert check_answer({**entry, "correct_answer": "1200"}, "1,200") is True
    assert check_answer({**entry, "correct_answer": "0.001"}, "1e-3") is True
    assert check_answer({**entry, "correct_answer": "0.5"}, "1e-1001") is None
    assert check_answer({**entry, "correct_answer": "12"}, "1,2") is None
    assert check_answer({**entry, "correct_answer": "1,2"}, "1,2") is True
    assert check_answer({**entry, "correct_answer": "0.00001"}, "1e-5") is True
    assert check_answer({**entry, "correct_answer": "e - 5"}, "1e-5") is False
    assert check_answer({**entry, "correct_answer": "0"}, "1e-400") is False
