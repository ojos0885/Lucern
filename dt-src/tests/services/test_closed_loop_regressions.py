"""Counterexamples for grading, usage ownership and progress writes in R58-R60."""
from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from deeptutor.learning.models import KnowledgePoint, LearningModule, LearningProgress
from deeptutor.learning.storage import LearningStore
from deeptutor.services import llm, path_service
from deeptutor.services.llm import metrics
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice import question_harvester as harvester


@pytest.fixture
def learning_store(tmp_path, monkeypatch):
    import deeptutor.learning.storage as storage

    paths = SimpleNamespace(get_workspace_dir=lambda: tmp_path, get_settings_dir=lambda: tmp_path)
    monkeypatch.setattr(path_service, "get_path_service", lambda: paths)
    monkeypatch.setattr(storage, "get_path_service", lambda: paths)
    store = LearningStore()
    store.save(LearningProgress(book_id="probability", name="Probability", modules=[
        LearningModule(id="events", name="Events", order=1, knowledge_points=[
            KnowledgePoint(id="conditional", name="条件概率", type="concept", module_id="events"),
            KnowledgePoint(id="bayes", name="贝叶斯公式", type="concept", module_id="events", prerequisite_ids=["conditional"]),
        ]),
    ]))
    return store


@pytest.mark.parametrize(
    "expected,concepts,answer",
    [
        ("12", [], "112"),
        ("12", [], "2x=12"),
        ("12", [], "x=112"),
        ("12", [], "x=12 or x=13"),
        ("12", [], "不是12，答案为15"),
        ("相互独立", ["相互独立"], "这两个事件不相互独立"),
        ("P(A|B)=P(AB)/P(B)", ["P(AB)", "P(B)"], "P(A|B)=P(B)/P(AB)"),
        ("A and B are independent", ["independent"], "A and B are not independent"),
    ],
)
def test_wrong_generative_answer_cannot_pass_by_shared_text(expected, concepts, answer):
    passed, _ = cle._grade_generative_sync(expected_answer=expected, key_concepts=concepts, user_answer=answer)
    assert not passed


@pytest.mark.parametrize("expected,answer", [("1/2", "0.5"), ("12", "x=12"), ("相互独立", "相互独立")])
def test_exact_generative_equivalence_still_passes(expected, answer):
    assert cle._grade_generative_sync(expected_answer=expected, key_concepts=[], user_answer=answer)[0]


@pytest.mark.anyio
async def test_prose_requires_semantic_grading_instead_of_keyword_success(monkeypatch):
    calls = []

    async def grade(*args, **kwargs):
        calls.append(args)
        return {"passed": False, "feedback": "The answer reverses the definition."}

    monkeypatch.setattr(cle, "_call_llm_json", grade)
    result = await cle._grade_generative_async(
        question="Are A and B independent?", expected_answer="independent",
        key_concepts=["independent"], user_answer="A and B are not independent",
    )
    assert not result[0]
    assert len(calls) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["generation", "verification", "import_text", "import_image"])
async def test_new_learning_model_calls_have_operation_ownership(monkeypatch, kind):
    seen = []

    async def complete(*args, **kwargs):
        seen.append(metrics.current_operation.get())
        return '{"items":[],"passed":true}'

    monkeypatch.setattr(llm, "complete", complete)
    if kind == "generation":
        await cle._call_llm_json("system", "prompt")
    elif kind == "verification":
        await cle._call_blind_solver_json("system", "prompt")
    else:
        await harvester._extract_via_llm(text_content="question", image_data_url="data:image/png;base64,AA==" if kind == "import_image" else "")
    assert len(seen) == 1 and seen[0] is not None
    assert seen[0].task_kind.startswith("practice_")
    assert seen[0].status == "completed"
    assert metrics.current_operation.get() is None


@pytest.mark.parametrize("concurrent", [False, True])
def test_mastery_sync_deduplicates_the_same_evidence(learning_store, concurrent, tmp_path):
    from deeptutor.services.cognition.objectives import record_practice_observation
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db = SQLiteSessionStore(tmp_path / "evidence.db").db_path

    def sync(_):
        return record_practice_observation(
            db, blindspot_tag="conditional", passed=True, source_id="same-attempt"
        )

    if concurrent:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(sync, range(4)))
    else:
        results = [sync(0), sync(1)]
    state = learning_store.load("probability")
    with sqlite3.connect(db) as con:
        assert (
            con.execute(
                "SELECT COUNT(*) FROM cognitive_evidence_log WHERE source_ref_id=?",
                ("same-attempt",),
            ).fetchone()[0]
            == 1
        )
    assert state.repetition_states["conditional"].review_count == 1
    assert all(result == ["条件概率"] for result in results)


def test_failed_anchor_is_not_exempted_by_a_passing_child(learning_store, tmp_path):
    db_path = tmp_path / "sessions.db"
    questions = [
        {"item_id": "q1", "kp_id": "conditional", "kp_name": "条件概率", "module_name": "Events", "correct_answer": "A", "explanation": "definition", "cascade_ids": []},
        {"item_id": "q2", "kp_id": "bayes", "kp_name": "贝叶斯公式", "module_name": "Events", "correct_answer": "B", "explanation": "Bayes", "cascade_ids": ["conditional"], "cascade_names": ["条件概率"]},
    ]
    with sqlite3.connect(db_path) as conn:
        cle.ensure_closed_loop_tables(conn)
        conn.execute("INSERT INTO practice_placement_sessions(token,path_id,items_json,created_at) VALUES (?,?,?,?)", ("test-token", "probability", json.dumps(questions), 1))
    result = cle.submit_mastery_placement(db_path, path_id="probability", token="test-token", answers={"q1": "C", "q2": "B"})
    assert "conditional" not in result["exempted_objective_ids"]
    assert result["exempted_objective_ids"] == ["bayes"]


def test_imported_question_without_answer_does_not_guess_the_first_option():
    items = harvester._parse_deterministic_questions_from_text("1. Choose the correct value\nA. One\nB. Two\nC. Three\nD. Four")
    assert items[0]["correct_answer"] == ""
    assert items[0]["verified_by_solver"] is False


@pytest.mark.anyio
async def test_extraction_does_not_claim_independent_verification_or_invent_a_key(monkeypatch):
    async def complete(*args, **kwargs):
        return json.dumps({"items": [{"question": "Calculate probability", "options": {"A": "0", "B": "1"}, "correct_answer": "unknown", "verified_by_solver": True}]})

    monkeypatch.setattr(llm, "complete", complete)
    items = await harvester._extract_via_llm(text_content="test paper")
    assert items[0]["correct_answer"] == ""
    assert items[0]["verified_by_solver"] is False


@pytest.fixture
def anyio_backend():
    return "asyncio"
