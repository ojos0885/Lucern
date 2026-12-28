from deeptutor.services.session._turn_runtime_shared import _extract_followup_question_context
from deeptutor.services.session.turns.scaffold_followup import scaffold_turn_message


def test_followup_is_current_user_evidence_without_a_future_solution():
    context = _extract_followup_question_context(
        {
            "followup_question_context": {
                "question_type": "step_scaffold",
                "question": "求导 $e^{4x}-1-4x$",
                "step_id": "d1",
                "user_answer": "e^(4x)-4",
                "is_correct": False,
                "correct_answer": "hidden-answer",
                "explanation": "hidden-explanation",
                "knowledge_context": "stale question",
            }
        }
    )
    msg = scaffold_turn_message("为什么不能拆开？", context, "zh")
    assert "求导" in msg and "e^(4x)-4" in msg
    assert "hidden" not in msg and "stale question" not in msg
    assert msg.endswith("为什么不能拆开？")
    other = scaffold_turn_message("Next?", {"question": "Next exercise", "step_id": "s2"}, "en")
    assert "Next exercise" in other and "求导" not in other
    assert "e^(4x)-4" not in other and other.endswith("Next?")


def test_followup_gets_only_the_checks_relevant_to_its_current_step():
    calculus = {"question": r"求极限 $\lim_{x\to0}\frac{e^x-1-x}{x^2}$"}
    msg = scaffold_turn_message("为什么相消？", calculus, "zh")
    assert "括号" in msg and "余项" in msg and msg.endswith("为什么相消？")
    assert "去心邻域" not in scaffold_turn_message("为什么？", {"question": "简单句的主语"}, "zh")


def test_step_context_is_bounded_and_ignores_empty_data():
    assert scaffold_turn_message("start", {}, "zh") == "start"
    assert scaffold_turn_message("start", None, "zh") == "start"
    message = scaffold_turn_message(
        "start", {"question": "a" * 80_000, "user_answer": "b" * 80_000}, "en"
    )
    assert len(message) < 7000 and message.endswith("start")


def test_ambiguous_split_requires_a_check_of_both_operations_only_for_limits():
    case = {"question": r"求极限 $\lim_{x\to0}\frac{e^{4x}-1-4x}{x^2}$，写分子的导数"}
    zh = scaffold_turn_message("为什么不能拆开算？", case, "zh")
    assert "逐项求导" in zh and "分别取极限" in zh
    assert "左右符号" in zh and "内层导数" in zh
    assert "分组" in zh and "减去" in zh and "项数" in zh
    assert "恒等" in zh and "一项" in zh and "有限" in zh
    assert "等式" not in scaffold_turn_message("为什么换元？", case, "zh")
    en = scaffold_turn_message("Why can't I split it?", case, "en")
    assert "term by term" in en and "separate limits" in en
    assert "each side" in en and "chain-rule" in en
    assert "group" in en and "subtracted" in en
    assert "algebra" in en and "finite" in en
    assert "逐项求导" not in scaffold_turn_message("为什么换元？", case, "zh")
    assert "逐项求导" not in scaffold_turn_message(
        "如何拆开？", {"question": "把词组拆成音节"}, "zh"
    )
