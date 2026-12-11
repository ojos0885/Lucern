from __future__ import annotations

import ast
from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from deeptutor.services.practice import tutor_guard
from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.settings import starter_settings


def test_chat_learning_costs_are_opt_in(tmp_path, monkeypatch):
    monkeypatch.setattr(starter_settings, "_settings_file", lambda: tmp_path / "starters.json")
    assert starter_settings.DEFAULT_ASK_HINT_ENABLED is False
    assert starter_settings.get_starter_settings()["chat_followup_auto_enqueue_fsrs"] is False
    # Both the ready-at-DONE and deferred-reference finalizers must avoid a judge call.
    executor = Path(tutor_guard.__file__).parents[1] / "session/turns/executor.py"
    calls = [
        node
        for node in ast.walk(ast.parse(executor.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "finalize_turn_tutor_guard"
    ]
    assert calls
    assert all(
        any(
            k.arg == "allow_llm_judge"
            and isinstance(k.value, ast.Constant)
            and k.value.value is False
            for k in call.keywords
        )
        for call in calls
    )


@pytest.mark.parametrize(
    ("question", "verified"),
    [
        ("计算行列式 [[1,2],[3,4]]", True),
        ("矩阵 A = [[1,2],[3,4]]，求 A^2 的行列式", False),
        ("求 [[1,2],[3,4]] 的逆矩阵的行列式", False),
        (r"求 $\frac{d}{dx} x^3$", True),
        (r"Evaluate $\frac{d}{dx} x^3$ at x=2", False),
        ("求函数 f(x)=x^3 的导数", True),
        ("求函数 f(x)=x^3 在 x=2 处的切线", False),
        ("求 f(x,y)=x^2+y，对x的偏导数", True),
        ("求 f(x,y)=x^2+y，对x的偏导数在 x=2 处的值", False),
        ("求解微分方程 dy/dx = 3y", True),
        ("求解微分方程 dy/dx = 3y, y(0)=1", False),
        ("证明 dy/dx = 3y 的解满足 y(0)=1", False),
    ],
)
def test_symbolic_verification_requires_the_whole_task(question, verified):
    solution = tutor_guard._offline_sympy_reference_solution(question)
    assert solution["verified"] is verified
    if verified:
        assert solution["final_answer"]


@pytest.mark.parametrize(
    ("message", "leaks"),
    [
        ("你认为答案是 42 吗？", False),
        ("答案是……", False),
        ("先令 f'(x) = 42，再求解。", False),
        ("If the answer is 42, what follows?", False),
        ("Let f'(x) = 42.", False),
        ("The answer is 42.", True),
        ("答案是？再算一次。最终答案是 42。", True),
        ("由此 f'(x) = 42。", True),
    ],
)
def test_spoiler_gate_waits_for_a_claim(message, leaks):
    gate = tutor_guard.StreamingSpoilerGate()
    displayed = "".join(gate.feed(c, expected_answer="42") for c in message)
    displayed += gate.flush(expected_answer="42")
    assert gate.tripped is leaks
    assert gate.full_text == message
    if not leaks:
        assert displayed == message


@pytest.mark.parametrize("ending,leaks", [(".", True), ("?", False)])
def test_a_math_candidate_is_held_until_its_sentence_is_resolved(ending, leaks):
    message = (
        "This gives $42$ after combining all the like terms and collecting "
        "the other factors in the original expression" + ending
    )
    gate = tutor_guard.StreamingSpoilerGate(hold_chars=16)
    live = "".join(gate.feed(c, expected_answer="42") for c in message)
    visible = live + gate.flush(expected_answer="42")
    assert gate.tripped is leaks
    if leaks:
        assert "$42$" not in visible
    else:
        assert visible == message


def test_small_deltas_scan_linear_total_text(monkeypatch):
    scanned = []
    original = tutor_guard.detect_runtime_answer_leakage

    def record(text, **kwargs):
        scanned.append(len(text))
        return original(text, **kwargs)

    monkeypatch.setattr(tutor_guard, "detect_runtime_answer_leakage", record)
    message = (
        "First apply the product rule. " * 60
        + "<think>"
        + "The answer is 42. " * 12
        + "</think>What is the next step?"
    )
    gate = tutor_guard.StreamingSpoilerGate()
    displayed = "".join(gate.feed(c, expected_answer="42") for c in message)
    assert displayed + gate.flush(expected_answer="42") == message
    assert sum(scanned) <= 3 * len(message)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("opt_in", "answer"), [(False, "2"), (False, "3"), (True, "2"), (True, "3")]
)
async def test_chat_followup_writes_only_consented_learning_records(
    tmp_path, monkeypatch, opt_in, answer
):
    monkeypatch.setattr(starter_settings, "_settings_file", lambda: tmp_path / "settings.json")
    if opt_in:
        starter_settings.save_starter_settings({"chat_followup_auto_enqueue_fsrs": True})
    store = SQLiteSessionStore(tmp_path / "chat.db")
    session_id = "chat"
    await store.create_session(session_id=session_id)
    prompt = await store.add_message(session_id, "user", "1+1=?")
    tutor = await store.add_message(
        session_id, "assistant", "Try adding the units.", parent_message_id=prompt
    )
    await tutor_guard.finalize_turn_tutor_guard(
        store.db_path,
        turn_id="exercise",
        session_id=session_id,
        assistant_message_id=tutor,
        user_prompt="1+1=?",
        assistant_answer="Try adding the units.",
        pedagogy_mode="coach",
        is_first_turn=True,
        ref_sol={"canonical_question": "1+1=?", "final_answer": "2"},
        allow_llm_judge=False,
        material_id="source-material",
    )
    msg = await store.add_message(
        session_id,
        "user",
        answer,
        parent_message_id=tutor,
        metadata={"reading_material_id": "different-book"},
    )
    for _ in range(2):
        result = await tutor_guard.evaluate_student_followup_attempt(
            store,
            session_id=session_id,
            user_message_id=msg,
            student_text=answer,
            turn_id="followup",
        )
        assert result["correct"] is (answer == "2")
    with closing(sqlite3.connect(store.db_path)) as db:
        initialize_practice(db)
        ensure_closed_loop_tables(db)
        for table in ("notebook_entries", "practice_review_events", "practice_review_state"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == int(opt_in)
        drafts = db.execute(
            "SELECT status, material_id, correct_answer FROM practice_staged_cards"
        ).fetchall()
        assert drafts == (
            [("pending", "source-material", "2")] if not opt_in and answer == "3" else []
        )
        if opt_in:
            assert db.execute("SELECT material_id FROM notebook_entries").fetchone() == (
                "source-material",
            )
            assert db.execute(
                "SELECT review_count, is_mistake FROM practice_review_state"
            ).fetchone() == (1, int(answer != "2"))
        assert (
            db.execute(
                "SELECT student_attempt_graded FROM practice_turn_reference_solutions"
            ).fetchone()[0]
            == 1
        )

    # A revoked source or a legacy reference without a source must not be
    # submitted to the grader, including when the reply is in a different book.
    def unexpected_grade(**kwargs):
        pytest.fail("The original question is unavailable for grading")

    monkeypatch.setattr(tutor_guard, "grade_recall", unexpected_grade)
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.learning_material_allowed", lambda mid: False
    )
    assert (
        await tutor_guard.evaluate_student_followup_attempt(
            store, session_id=session_id, user_message_id=msg, student_text=answer
        )
        is None
    )
    with closing(sqlite3.connect(store.db_path)) as db, db:
        db.execute("ALTER TABLE practice_turn_reference_solutions DROP COLUMN material_id")
    assert (
        await tutor_guard.evaluate_student_followup_attempt(
            store, session_id=session_id, user_message_id=msg, student_text=answer
        )
        is None
    )
