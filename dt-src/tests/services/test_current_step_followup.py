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
    other = scaffold_turn_message(
        "Next?", {"question": "Next exercise", "step_id": "s2"}, "en"
    )
    assert "Next exercise" in other and "求导" not in other
    assert "e^(4x)-4" not in other and other.endswith("Next?")


def test_step_context_is_bounded_and_ignores_empty_data():
    assert scaffold_turn_message("start", {}, "zh") == "start"
    assert scaffold_turn_message("start", None, "zh") == "start"
    message = scaffold_turn_message(
        "start", {"question": "a" * 80_000, "user_answer": "b" * 80_000}, "en"
    )
    assert len(message) < 7000 and message.endswith("start")
