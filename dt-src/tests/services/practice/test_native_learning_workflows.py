from contextlib import closing
import sqlite3

import pytest

from deeptutor.services.practice import closed_book
from deeptutor.services.practice import isomorphic_variant_service as variants
from deeptutor.services.practice import leech_splitter_service as splitter
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests.cognition_assertions import persisted_kc


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "workspace.db"
    SQLiteSessionStore(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""INSERT INTO notebook_entries(id,question,correct_answer,material_id,material_title,
            knowledge_point_id,origin_ref,question_id,created_at,updated_at)
            VALUES(1,'Differentiate x^2.','2*x','calculus','Calculus','kc','source','q1',1,1)""")
        initialize_practice(conn)
    return path


@pytest.mark.asyncio
async def test_variants_retry_counterexample_and_grade_the_exact_served_card(db, monkeypatch):
    calls = []

    async def provider(system, prompt, **kwargs):
        calls.append(prompt)
        expr = "x^2" if len(calls) == 1 else "3*x^2"
        answer = "2*x" if len(calls) == 1 else "6*x"
        return {
            "original_solution": "power rule",
            "question": f"Find the derivative of {expr} with respect to x.",
            "expression": expr,
            "operation": "derivative",
            "answer": answer,
            "explanation": "Apply the power rule.",
        }

    monkeypatch.setattr(variants, "_call_llm_json", provider)
    with pytest.raises(PermissionError):
        await variants.generate_variant(db, 1, allowed=set(), language="en")
    assert calls == []
    response = await variants.generate_variant(db, 1, allowed={"calculus"}, language="en")
    assert len(calls) == 2 and "verification_feedback" in calls[1]
    assert response["verification_badge"] == "sympy" and "answer" not in response
    assert variants.grade_variant(db, 1, response["variant_id"], "6*x", {"calculus"})["graded"][
        "correct"
    ]
    with pytest.raises(PermissionError):
        variants.grade_variant(db, 1, response["variant_id"], "6*x", set())


@pytest.mark.asyncio
async def test_variant_missing_model_and_blind_independent_mcq(db, monkeypatch):
    async def offline(*args, **kwargs):
        return None

    monkeypatch.setattr(variants, "_call_llm_json", offline)
    assert (await variants.generate_variant(db, 1, allowed=None, language="en"))[
        "status"
    ] == "model_required"

    async def solver(system, prompt, **kwargs):
        assert '"answer"' not in prompt and kwargs["temperature"] == 0
        return {"answer": "B"}

    monkeypatch.setattr(variants, "_call_llm_json", solver)
    candidate = {
        "question": "Which device ordinarily measures atmospheric pressure?",
        "answer": "B",
        "options": {"A": "Calorimeter", "B": "Barometer", "C": "Hydrometer", "D": "Galvanometer"},
    }
    assert await variants.verify_candidate(candidate, {"question": "Another question."}, "en") == (
        "B",
        "blind_solver_saquet",
    )


@pytest.mark.asyncio
async def test_split_preview_is_readonly_and_commit_rechecks_acl_and_is_idempotent(db, monkeypatch):
    from deeptutor.multi_user import identity

    monkeypatch.setattr(identity, "load_or_create_auth_secret", lambda: "local-test-key")

    async def provider(*args, **kwargs):
        return {
            "cards": [
                {
                    "question": "What is the derivative of 4*x^2 with respect to x?",
                    "answer": "8*x",
                    "expression": "4*x^2",
                    "operation": "derivative",
                },
                {
                    "question": "Which operation measures instantaneous rate of change?",
                    "answer": "Differentiation",
                },
            ]
        }

    monkeypatch.setattr(splitter, "_call_llm_json", provider)
    before = db.read_bytes()
    preview = await splitter.preview_leech_split(db, 1, allowed={"calculus"}, language="en")
    assert before == db.read_bytes()
    args = dict(preview_token=preview["preview_token"], confirmed=True, suspend_original=True)
    with pytest.raises(PermissionError):
        splitter.commit_leech_split(db, 1, allowed=set(), **args)
    with pytest.raises(ValueError):
        splitter.commit_leech_split(db, 1, allowed=None, **{**args, "confirmed": False})
    result = splitter.commit_leech_split(db, 1, allowed=None, **args)
    assert len(result["staged_children"]) == 2
    assert splitter.commit_leech_split(db, 1, allowed=None, **args) == result
    with closing(sqlite3.connect(db)) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM practice_staged_cards WHERE material_id='calculus'"
            ).fetchone()[0]
            == 2
        )
        assert (
            conn.execute("SELECT suspended FROM practice_review_state WHERE entry_id=1").fetchone()[
                0
            ]
            == 1
        )


def test_closed_book_materialized_gate_waits_for_due_time_and_independent_answer(db):
    response = closed_book.register_hint_assisted_solve(
        db,
        entry_id=1,
        kc_id="kc",
        material_id="calculus",
        question="What is 2+2?",
        expected_answer="4",
        hints_used=2,
        now_ts=100,
    )
    args = dict(retest_id=response["retest_id"], user_answer="4")
    assert closed_book.submit_closed_book_retest(db, now_ts=1000, **args)[
        "early_submission_blocked"
    ]
    with closing(sqlite3.connect(db)) as conn:
        assert (
            conn.execute(
                "SELECT closed_book_pending FROM learner_kc_state WHERE kc_id=?",
                (persisted_kc(db, "kc"),),
            ).fetchone()[0]
            == 1
        )
    assert closed_book.submit_closed_book_retest(db, now_ts=86501, **args)["mastery_unlocked"]
    with closing(sqlite3.connect(db)) as conn:
        assert (
            conn.execute(
                "SELECT closed_book_pending FROM learner_kc_state WHERE kc_id=?",
                (persisted_kc(db, "kc"),),
            ).fetchone()[0]
            == 0
        )


@pytest.mark.asyncio
async def test_linear_variant_and_partial_steps_verify_the_displayed_calculation(db, monkeypatch):
    from deeptutor.multi_user import identity

    monkeypatch.setattr(identity, "load_or_create_auth_secret", lambda: "test-identity")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            "UPDATE notebook_entries SET question='解方程 4x+7=27，求 x。',correct_answer='5'"
        )

    async def author(*args, **kwargs):
        return {
            "question": "解方程 7x + 4 = 25，求未知数 x 的值。",
            "answer": "x=3",
            "original_solution": "x=5",
            "expression": "7*x+4=25",
            "operation": "solve",
        }

    monkeypatch.setattr(variants, "_call_llm_json", author)
    result = await variants.generate_variant(db, 1, allowed=None, language="zh")
    assert result["verification_badge"] == "sympy"
    assert variants.grade_variant(db, 1, result["variant_id"], "x=3", None)["graded"]["correct"]
    assert not variants.grade_variant(db, 1, result["variant_id"], "5", None)["graded"]["correct"]

    prompts = []

    async def propose(system, prompt, **kwargs):
        prompts.append(prompt)
        return {
            "cards": [
                {
                    "question": "移项后，需要计算 27 - 7。这个差是多少？",
                    "answer": "20",
                    "expression": "27-7",
                },
                {
                    "question": "求方程 4x = 20 中未知数 x 的值。",
                    "answer": "5",
                    "expression": "4*x=20",
                    "operation": "solve" if len(prompts) > 1 else "evaluate",
                },
            ]
        }

    monkeypatch.setattr(splitter, "_call_llm_json", propose)
    preview = await splitter.preview_leech_split(db, 1, allowed=None, language="zh")
    assert len(prompts) == 2 and "verification_feedback" in prompts[1]
    assert preview["status"] == "preview"
    assert [card["answer"] for card in preview["cards"]] == ["20", "5"]
    assert (
        len(
            splitter.commit_leech_split(
                db,
                1,
                preview_token=preview["preview_token"],
                confirmed=True,
                suspend_original=False,
                allowed=None,
            )["staged_children"]
        )
        == 2
    )


@pytest.mark.parametrize("expression", ["x+", "x=x", "1/x=1", "x+y=1", "x*x=4", "x=3=4"])
def test_unsupported_equations_are_rejected(expression):
    with pytest.raises(ValueError):
        variants.solve_expression(expression, "solve")


@pytest.mark.asyncio
async def test_provider_errors_have_distinct_statuses_and_invalid_split_does_not_write(
    db, monkeypatch
):
    from deeptutor.services import llm
    from deeptutor.services.llm.exceptions import LLMConfigError
    from deeptutor.services.practice.closed_loop_engine import llm_helpers

    for failure, expected in [
        (TimeoutError(), "model_timeout"),
        (LLMConfigError("missing"), "model_required"),
        (RuntimeError("transport"), "provider_error"),
    ]:

        async def complete(*args, **kwargs):
            raise failure

        monkeypatch.setattr(llm, "complete", complete)
        assert (await variants.generate_variant(db, 1, allowed=None, language="zh"))[
            "status"
        ] == expected
        assert (await splitter.preview_leech_split(db, 1, allowed=None, language="zh"))[
            "status"
        ] == expected
        assert await llm_helpers._call_llm_json("", "") is None

    calls = []

    async def malformed(*args, **kwargs):
        calls.append(1)
        return "incomplete"

    monkeypatch.setattr(llm, "complete", malformed)
    before = db.read_bytes()
    assert (await splitter.preview_leech_split(db, 1, allowed=None, language="zh"))[
        "status"
    ] == "invalid_model_output"
    assert len(calls) == 2 and before == db.read_bytes()
