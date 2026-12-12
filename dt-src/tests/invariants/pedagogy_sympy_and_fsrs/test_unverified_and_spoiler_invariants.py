"""Evidence boundaries across ProcessBench, rubric grading, scratchpad diagnosis and Lab."""

from __future__ import annotations

import asyncio
from contextlib import closing
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.practice import closed_loop_routes as routes
from deeptutor.services.practice import closed_loop_engine as engine, misconceptions, step_verifier as sv

PROSE = "先假设命题为真\n再用结论证明前提"
ENTRY = {"id": 17, "question": "解 x+1=3", "correct_answer": "2"}
INVALID = [
    {}, {"earliest_error_step": None}, {"error_category": "complete"},
    {"earliest_error_step": 2}, {"earliest_error_step": None, "error_category": "algebra_slip"},
    {"earliest_error_step": 1, "error_category": "complete"},
    {"earliest_error_step": 2, "error_category": "other"},
    {"earliest_error_step": 2, "error_category": []},
    {"earliest_error_step": None, "error_category": "complete", "all_valid": False},
    {"earliest_error_step": None, "error_category": "complete", "earliest_error_text": "wrong"},
    {"earliest_error_step": None, "error_category": "complete", "confidence": "high"},
    {"earliest_error_step": None, "error_category": "complete", "status": "unverified"},
    {"earliest_error_step": 2, "error_category": "algebra_slip", "status": "complete"},
    {"earliest_error_step": 1, "error_category": "premise_misuse", "confidence": 0},
    {"earliest_error_step": None, "error_category": "complete", "bug_tag": []},
    *({"earliest_error_step": n, "error_category": "algebra_slip"} for n in (0, -1, 3, "2", True, False, 2.0)),
]


@pytest.fixture
def writes(monkeypatch):
    calls = SimpleNamespace(observation=Mock(), transition=Mock(), misconception=Mock(return_value=True))
    monkeypatch.setattr(engine, "record_practice_observation", calls.observation)
    monkeypatch.setattr(engine, "record_practice_cognitive_transition", calls.transition)
    monkeypatch.setattr(misconceptions, "record_step_k_misconception", calls.misconception)
    return calls


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "_entry", AsyncMock(return_value=ENTRY))
    monkeypatch.setattr(routes, "get_sqlite_session_store", lambda: SimpleNamespace(db_path=tmp_path / "practice.db"))
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


@pytest.mark.parametrize("payload", INVALID)
def test_invalid_diagnostic_never_certifies_steps_or_records_a_mistake(client, writes, monkeypatch, payload):
    monkeypatch.setattr(engine, "_call_llm_json", AsyncMock(return_value=payload))
    response = client.post("/step-check", json={"steps_text": PROSE, "entry_id": 17})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["error_category"] == "unverified" and data["earliest_error_step"] is None
    assert data["all_valid"] is False and data["misconception_persisted"] is False
    assert data["detected_misconception"] is None
    assert [(s["status"], s["confidence"]) for s in data["steps"]] == [("unverified", 0.0)] * 2
    writes.misconception.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", INVALID)
async def test_malformed_rubric_diagnosis_cannot_issue_grades(tmp_path, monkeypatch, payload):
    grade = {"rubric_items": [{"criterion": "逻辑", "points": 10, "earned": 10}], **payload}
    monkeypatch.setattr(engine, "_call_llm_json", AsyncMock(return_value=grade))
    db = tmp_path / "practice.db"
    with pytest.raises(engine.RubricUnavailableError):
        await engine.grade_subjective_submission(db, entry={"id": 1, "question": "证明"}, user_answer=PROSE, exam_mode=True)
    assert not db.exists()


@pytest.mark.asyncio
async def test_empty_vision_dict_cannot_turn_an_archived_draft_into_a_first_error(tmp_path, monkeypatch):
    from deeptutor.services.practice import attempt_artifacts

    archive = Mock(return_value={"url": "draft"})
    grade = Mock()
    monkeypatch.setattr(attempt_artifacts, "save_scratchpad_image", archive)
    monkeypatch.setattr(attempt_artifacts, "persist_attempt_artifact", grade)
    monkeypatch.setattr(engine, "resolve_active_vision_tier", lambda: ("vision", False))
    monkeypatch.setattr(engine, "_call_llm_json", AsyncMock(return_value={}))
    with pytest.raises(engine.RubricUnavailableError):
        await engine.grade_subjective_submission(
            tmp_path / "practice.db", entry={"id": 1, "question": "证明"}, image_base64="draft", exam_mode=True
        )
    archive.assert_called_once()
    grade.assert_not_called()


@pytest.mark.parametrize("result", [
    {}, {"all_valid": False, "earliest_error_step": "1"},
    {"all_valid": False, "earliest_error_step": True},
    {"all_valid": False, "earliest_error_step": 2, "earliest_error_index": 0},
    {"all_valid": False, "earliest_error_index": False},
])
def test_plugin_indices_cannot_fabricate_a_first_error_or_pass(result):
    data = sv._normalize_stem_step_result(result, ["a", "b"])
    assert data["earliest_error_step"] is None and not data["all_valid"]
    assert data["error_category"] == "unverified"
    assert all(step["status"] == "unverified" and step["confidence"] == 0.0 for step in data["steps"])


def test_explicit_success_and_grounded_error_are_distinct(client, writes, monkeypatch):
    model = AsyncMock(side_effect=[
        {"earliest_error_step": None, "error_category": "complete"},
        {"earliest_error_step": 2, "error_category": "premise_misuse",
         "step_hint": "请检查第 15 行，结果为 $x = 5$", "socratic_followup": r"可得 \[x=\frac{10}{2}\]"},
    ])
    monkeypatch.setattr(engine, "_call_llm_json", model)
    request = {"steps_text": PROSE + "\n最后整理", "entry_id": 17, "expected_answer": "5"}
    passed = client.post("/step-check", json=request).json()
    assert passed["all_valid"] and passed["error_category"] == "complete"
    assert all(step["status"] == "valid" for step in passed["steps"])
    writes.misconception.assert_not_called()
    failed = client.post("/step-check", json=request).json()
    assert [step["status"] for step in failed["steps"]] == ["valid", "error", "unverified"]
    assert failed["earliest_error_step"] == 2 and failed["misconception_persisted"]
    assert "第 15 行" in failed["steps"][1]["hint"]
    assert "$" not in failed["steps"][1]["hint"] and "10" not in failed["socratic_followup"]
    writes.misconception.assert_called_once()


REPORT = {
    "broken_step_number": 2, "broken_step_text": "x=4", "bug_tag": "移项错误",
    "diagnosis": "移项时没有变号。", "fix_guide": "回代检查。答案是 $x=2$",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("draft", [
    "x+1=3 -> x=2", "先展开\n再合并", "x+1=3\n2x+2=6\nx=2", "x+1=3\nx=4",
])
@pytest.mark.parametrize("model", [
    TimeoutError(), None, {}, {**REPORT, "bug_tag": ""}, {**REPORT, "broken_step_number": 4},
    {**REPORT, "broken_step_number": True}, {**REPORT, "broken_step_number": "2"},
    {**REPORT, "status": "unverified"}, {**REPORT, "diagnosis": []}, {**REPORT, "broken_step_text": "not in draft"},
    {**REPORT, "confidence": 0.0}, {**REPORT, "error_category": "complete"},
    {k: v for k, v in REPORT.items() if k != "bug_tag"},
])
async def test_failure_never_invents_a_diagnosis(draft, model, monkeypatch, tmp_path, writes):
    mock = AsyncMock(side_effect=model) if isinstance(model, Exception) else AsyncMock(return_value=model)
    monkeypatch.setattr(engine, "_call_llm_json", mock)
    db = tmp_path / "practice.db"
    result = await engine.diagnose_derivation_steps(db, entry=ENTRY, steps_text=draft)
    assert result["status"] == "unverified" and result["retryable"] and not result["confidence"]
    assert result["broken_step_number"] is None and not result["bug_tag"] and not result["diag_id"]
    assert "2" not in result["diagnosis"] + result["fix_guide"]
    assert not result["misconception_persisted"] and not result["detected_misconception"]
    assert not db.exists()
    for writer in vars(writes).values():
        writer.assert_not_called()


def test_retryable_response_is_not_a_success_with_a_fake_step(client, tmp_path, monkeypatch, writes):
    replay_report = {**REPORT, "broken_step_number": 1, "broken_step_text": "x+1=3"}
    monkeypatch.setattr(engine, "_call_llm_json", AsyncMock(side_effect=[{}, REPORT, replay_report]))
    draft = {"steps_text": "x+1=3\nx=4"}
    response = client.post("/17/diagnose-steps", json=draft)
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["error_code"] == "unverified" and detail["retryable"] and "2" not in detail["message"]
    assert not (tmp_path / "practice.db").exists()
    success, replay = [client.post("/17/diagnose-steps", json=draft) for _ in range(2)]
    assert success.status_code == replay.status_code == 200
    assert success.json()["broken_step_number"] == 2 and "2" not in success.json()["fix_guide"]
    assert success.json()["diag_id"] == replay.json()["diag_id"]
    assert replay.json()["broken_step_number"] == 2
    with closing(sqlite3.connect(tmp_path / "practice.db")) as db:
        assert db.execute("SELECT broken_step_text FROM practice_step_diagnoses").fetchall() == [("x=4",)]
    for writer in vars(writes).values():
        writer.assert_called_once()


@pytest.mark.asyncio
async def test_proven_substitution_error_only_and_concurrent_retries(tmp_path, monkeypatch, writes):
    db = tmp_path / "practice.db"
    entry = {"id": 1, "question": "计算定积分 ∫_0^2 2x dx", "correct_answer": "4"}
    prefix = "令 u = x^2, du = 2x dx\n原式 = ∫_0^"
    model = AsyncMock(return_value=None)
    monkeypatch.setattr(engine, "_call_llm_json", model)
    correct = await engine.diagnose_derivation_steps(db, entry=entry, steps_text=prefix + "4 du")
    assert correct["status"] == "unverified" and not db.exists()
    results = await asyncio.gather(*(
        engine.diagnose_derivation_steps(db, entry=entry, steps_text=prefix + "2 du") for _ in range(2)
    ))
    assert all(item["broken_step_number"] == 2 and "4" not in item["fix_guide"] for item in results)
    model.assert_awaited_once()
    for writer in vars(writes).values():
        writer.assert_called_once()


def test_legacy_fallbacks_are_ignored_without_deleting_real_diagnoses(tmp_path):
    db = tmp_path / "legacy.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        engine.ensure_closed_loop_tables(conn)
        conn.executemany(
            "INSERT INTO practice_step_diagnoses(diag_id,entry_id,bug_tag,diagnosis,created_at) VALUES (?,1,?,?,1)",
            [("a", "第2步等价变形/边界失守", ""), ("b", "Step 2 Non-Equivalent Transition", ""),
             ("c", "旧标签", "出现了非等价变形或遗漏了限制条件（标准目标为 2）。")],
        )
    assert not engine.get_cognitive_habit_ledger(db)["cognitive_habits"]
    assert not engine.list_active_blindspots(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("INSERT INTO practice_step_diagnoses(diag_id,entry_id,bug_tag,created_at) VALUES ('d',1,'移项错误',2)")
        assert conn.execute("SELECT count(*) FROM practice_step_diagnoses").fetchone() == (4,)
    assert [item["tag"] for item in engine.list_active_blindspots(db)] == ["移项错误"]
    assert engine.get_cognitive_habit_ledger(db)["cognitive_habits"]


@pytest.mark.parametrize(("answer", "leak"), [
    ("5", "$5$"), ("5", "$x=5$"), ("5", "$x = 5$"), ("5", "答案是 5"),
    ("5", "结果为 $10/2$"), ("5", r"\( x = 5.00 \)"), ("x=5", r"\[ x = \boxed{5} \]"),
    ("5", "$$\nx=5\n$$"), ("5", "所以 $x$ = $5$"), ("5", "因此 $x$ = 5"),
    ("1/2", r"$x=\frac{2}{4}$"), (r"\frac{1}{2}", "$$0.50$$"),
    ("5 m/s", r"$v=5\,\mathrm{m/s}$"), ("5", r"\[v=5\text{ m/s}\]"),
    ("5", "5."), ("5", "$x=2+3$"), ("5", r"\(\boxed{x=5}\)"),
    ("5 m/s", "结果为 5 m/s"), ("5", "$5 m$"), ("5", "答案是 10/2"),
    ("-0.5", r"$y=-\frac{1}{2}$"), ("5", r"$x=\boxed{5}.$"), ("5", r"$\displaystyle{x=5}$"),
    ("5", r"结论 $x=5\;\text{cm}.$"), ("1/2", r"\[x=50\%\]"),
])
def test_no_answer_in_stem_hints_or_followups(answer, leak):
    result = sv._normalize_stem_step_result(
        {"all_valid": False, "earliest_error_step": 1, "socratic_followup": leak,
         "steps": [{"status": "error", "hint": leak}]},
        ["草稿"], expected_answer=answer,
    )
    for field in (result["steps"][0]["hint"], result["socratic_followup"]):
        assert "？" in field and not any(ch in field for ch in "0123456789$\\{}")


def test_spoiler_filter_preserves_references_and_other_math():
    safe = "5. 请检查 15 行、第 5 题、第5步、题号 5 和 $x+5=15$，再看 " + r"\(y=50\) 和 $$15$$。"
    assert sv._scrub_spoiler(safe, "5", zh=True) == safe
    assert sv._scrub_spoiler("(5) 请检查第 15 行", "5", zh=True) == "(5) 请检查第 15 行"
    assert "$y=x$" in sv._scrub_spoiler("$y=x$ = 5", "5", zh=True)
    assert sv._scrub_spoiler(safe + "所以 $x = 5$。", "5", zh=True).startswith(safe)
    assert sv._scrub_spoiler("Step 5, line 15, Q5, 50, 1.5", "5", zh=False) == "Step 5, line 15, Q5, 50, 1.5"


@pytest.mark.asyncio
@pytest.mark.parametrize("arrow", ["=>", "⇒", r"\Rightarrow", "→", "->"])
async def test_overflow_precedes_model_and_symbolic_checks(arrow, monkeypatch, tmp_path):
    draft = arrow.join(["x=2"] * 16 + ["x=3"])
    model = AsyncMock()
    monkeypatch.setattr(engine, "_call_llm_json", model)
    monkeypatch.setattr(sv, "_verify_steps_deterministic", Mock(side_effect=AssertionError("checked prefix")))
    assert len(sv.split_derivation_steps(draft)) > 16
    with pytest.raises(ValueError, match="16"):
        await sv.verify_derivation_steps(draft)
    with pytest.raises(ValueError, match="16"):
        await engine.diagnose_derivation_steps(tmp_path / "p.db", entry=ENTRY, steps_text=draft)
    model.assert_not_awaited()
