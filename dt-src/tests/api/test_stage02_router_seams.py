"""Regression tests for Stage 0.2 merged backend router & non-router seams."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    LearningModule,
    LearningProgress,
    PlacementTestOut,
)


def test_mastery_path_dedicated_test_outs_and_request_schemas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import ValidationError

    from deeptutor.api.routers import mastery_path
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services.path_service import PathService
    from deeptutor.services.workspace import service as ws_service_mod
    from deeptutor.services.workspace.context import workspace_context

    prog = LearningProgress(
        book_id="p_fold",
        atlas_subject_id="h_math",
        active_unfolded_tiers=["A"],
        folded_kc_ids=["h_math.m1.k2"],
        modules=[
            LearningModule(
                id="m1",
                name="Mod 1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(id="h_math.m1.k1", name="K1", type="concept", module_id="m1", tier="A"),
                    KnowledgePoint(id="h_math.m1.k2", name="K2", type="concept", module_id="m1", tier="A"),
                    KnowledgePoint(id="h_math.m1.k3", name="K3", type="concept", module_id="m1", tier="B"),
                ],
            )
        ],
        placement_test_outs={
            "h_math.m1.k1": PlacementTestOut(
                atlas_kc_id="h_math.m1.k1", mode="probed_direct", template_quality="dedicated"
            ),
            "h_math.m1.k2": PlacementTestOut(
                atlas_kc_id="h_math.m1.k2", mode="probed_direct", template_quality="dedicated_verified"
            ),
            "h_math.m1.k3": PlacementTestOut(
                atlas_kc_id="h_math.m1.k3", mode="probed_direct", template_quality="dedicated_verified"
            ),
            "h_math.m1.k4": PlacementTestOut(
                atlas_kc_id="h_math.m1.k4", mode="probed_direct", template_quality="generic"
            ),
        },
    )
    outs = mastery_path._dedicated_test_outs(prog)
    assert set(outs.keys()) == {"h_math.m1.k1"}

    req = mastery_path.StemPlacementStartRequest(
        subject_id="h_math", active_unfolded_tiers=["A", "B"], folded_kc_ids=["h_math.m1.k2"]
    )
    assert req.active_unfolded_tiers == ["A", "B"]
    with pytest.raises(ValidationError):
        mastery_path.StemPlacementStartRequest(subject_id="h_math", active_unfolded_tiers=[])

    # Cross-workspace _resolve_placement_subject_id (#5B)
    data_root = tmp_path / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    PathService.reset_instance()
    monkeypatch.setattr(PathService, "_instance", None)
    monkeypatch.setattr(multi_paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(multi_paths, "ADMIN_WORKSPACE_ROOT", data_root)
    monkeypatch.setattr(multi_paths, "USERS_ROOT", data_root / "users")
    monkeypatch.setattr(multi_paths, "SYSTEM_ROOT", data_root / "system")
    monkeypatch.setattr(multi_paths, "_path_services", {})
    fresh_svc = ws_service_mod.ContentWorkspaceService()
    monkeypatch.setattr(ws_service_mod, "_service", fresh_svc)
    monkeypatch.setattr("deeptutor.services.workspace.get_content_workspace_service", lambda: fresh_svc)
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    ws_id = fresh_svc.ensure_subject_workspace("j_chem", "Junior Chem")["workspace_id"]
    with workspace_context(ws_id):
        LearningStore().save(
            LearningProgress(book_id="chem_ws_path", atlas_subject_id="j_chem", modules=[])
        )
    assert mastery_path._resolve_placement_subject_id("", "chem_ws_path") == "j_chem"


@pytest.mark.asyncio
async def test_review_workbench_routes_confidence_overconfident_and_backward_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.api.routers.practice import review_workbench_routes as rwr

    item = rwr.DiagnosisKcItem(
        kc_id="h_math.m1.k1",
        name="集合",
        module_id="m1",
        bkt_p_known=0.6,
        confidence=0.81,
        confidence_tier="high",
    )
    assert item.confidence == pytest.approx(0.81)
    assert item.confidence_tier == "high"

    resp = rwr.SubjectDiagnosisResponse(
        subject_id="h_math",
        subject_name="高中数学",
        grade_band="high_school",
        days=30,
        kpis={},
        overconfident_top5=[
            {
                "kc_id": "h_math.m1.k1",
                "kc_name": "集合",
                "module_id": "m1",
                "trap_count": 2,
                "cbm_samples": 3,
                "overconfident_rate": 0.667,
                "last_trap_at": 100.0,
                "sample_entry_id": 1,
                "content_workspace_id": "",
            }
        ],
    )
    assert len(resp.overconfident_top5) == 1
    assert resp.overconfident_top5[0].trap_count == 2

    captured: list[dict[str, object]] = []

    def fake_launch(**kwargs):
        captured.append(kwargs)
        return {
            "launched": True,
            "status": "pushed",
            "detour_id": "d1",
            "path_id": "p1",
            "href": "/learning/mastery/p1",
            "target_atlas_kc_id": "j_math.m1.k1",
            "target_name_zh": "有理数",
        }

    async def fake_launch_multi(**kwargs):
        captured.append({"multi": True, **kwargs})
        return fake_launch(**kwargs)

    monkeypatch.setattr(rwr, "launch_prereq_detour", fake_launch)
    monkeypatch.setattr(rwr, "launch_prereq_detour_multi", fake_launch_multi)

    req = rwr.LaunchPrereqDetourRequest(prereq_kc_id="j_math.m1.k1", enforce_backward_only=True)
    await rwr.launch_prereq_detour_endpoint("h_math", req, all_workspaces=False)
    await rwr.launch_prereq_detour_endpoint("h_math", req, all_workspaces=True)
    assert captured[0]["enforce_backward_only"] is True
    assert captured[1]["enforce_backward_only"] is True


def test_quiz_judge_forwards_subject_id_for_chemistry_case_sensitivity() -> None:
    from deeptutor.api.routers import quiz_judge

    app = FastAPI()
    app.include_router(quiz_judge.router, prefix="/api/quiz")
    client = TestClient(app)

    with client.websocket_connect("/api/quiz/questions/judge") as ws:
        ws.send_json(
            {
                "question": "写出二氧化碳的化学式。",
                "question_type": "short_answer",
                "correct_answer": "CO2",
                "user_answer": "co2",
                "subject_id": "j_chem",
                "deterministic_fast_path": True,
                "language": "zh",
            }
        )
        events = []
        while True:
            msg = ws.receive_json()
            events.append(msg)
            if msg.get("type") in {"done", "error"}:
                break
    text_out = "".join(e.get("content", "") for e in events if e.get("type") == "text")
    assert text_out
    assert "错误" in text_out or "incorrect" in text_out.lower() or "CO2" in text_out


@pytest.mark.asyncio
async def test_core_routes_check_and_review_matched_key_and_subject_forwarding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers.practice import core_routes, shared
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "practice.sqlite3"
    session_store = SQLiteSessionStore(db_path=db_path)
    await session_store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "seam-test",
                "question_id": "mcq_val_text",
                "question": "类比推理：医生 对于 （  ） 相当于 教师 对于 学校",
                "question_type": "single_choice",
                "options": {"A": "医院", "B": "病历", "C": "教室", "D": "学生"},
                "correct_answer": "A",
                "explanation": "B项：病历是记录文本，对应关系错误，排除。",
                "source": "import",
                "material_title": "GongkaoNaoku.json",
            }
        ],
    )
    pstore = PracticeStore(db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        eid = int(
            conn.execute("SELECT id FROM notebook_entries WHERE question_id='mcq_val_text'").fetchone()[0]
        )

    monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: session_store)
    monkeypatch.setattr(shared, "get_sqlite_session_store", lambda: session_store)

    chk = await core_routes.check(eid, shared.AnswerRequest(answer="病历", language="zh"))
    assert chk["correct"] is False
    assert chk["misconception"]["code"] == "analogy_relation_mismatch"

    rev = await core_routes.review(
        eid,
        shared.ReviewRequest(
            request_id="req_seam_test_0001",
            version=0,
            rating="again",
            answer="病历",
            language="zh",
        ),
    )
    assert rev["entry_id"] == eid


def test_worksheet_routes_chemistry_case_protection(tmp_path: Path) -> None:
    from deeptutor.api.routers.practice.worksheet_routes import _grade_and_commit_worksheet_return
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    import time

    db_path = tmp_path / "ws.sqlite3"
    SQLiteSessionStore(db_path)
    now = time.time()
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        cur1 = conn.execute(
            """INSERT INTO notebook_entries (
                origin_ref, question_id, question, correct_answer, question_type, subject_id,
                created_at, updated_at
            ) VALUES ('chem', 'q_co', '写出一氧化碳的化学式', 'CO', 'fill_in_blank', 'j_chem', ?, ?)""",
            (now, now),
        )
        e1 = int(cur1.lastrowid)
        cur2 = conn.execute(
            """INSERT INTO notebook_entries (
                origin_ref, question_id, question, correct_answer, question_type, subject_id,
                created_at, updated_at
            ) VALUES ('chem', 'q_co_ok', '写出一氧化碳的化学式', 'CO', 'fill_in_blank', 'j_chem', ?, ?)""",
            (now, now),
        )
        e2 = int(cur2.lastrowid)

    res = _grade_and_commit_worksheet_return(
        db_path,
        worksheet_id="lws_chem01",
        items=[
            {"entry_id": e1, "transcribed_answer": "co"},
            {"entry_id": e2, "transcribed_answer": "CO"},
        ],
        timezone="UTC",
        language="zh",
        owner_id="local",
        workspace_id="ws_default",
    )
    by_id = {it["entry_id"]: it for it in res["items"]}
    assert by_id[e1]["correct"] is False
    assert by_id[e2]["correct"] is True


@pytest.mark.asyncio
async def test_closed_loop_routes_sprint_recall_and_step_check_subject_forwarding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers.practice import closed_loop_routes as clr
    from deeptutor.api.routers.practice import shared
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    sprint_calls: list[dict[str, object]] = []

    async def fake_grade_sprint(store, **kwargs):
        sprint_calls.append(kwargs)
        return {"total": 1, "passed": 1, "items": [], "ingested_mistakes": 0}

    monkeypatch.setattr(
        "deeptutor.services.practice.closed_loop_engine.grade_sprint_recall_answers",
        fake_grade_sprint,
    )
    sp = clr.SprintGradeRecallPayload(
        subject_id="j_chem",
        items=[clr.SprintRecallItemPayload(prompt="p", expected_answer="CO2", user_answer="CO2", subject_id="j_chem")],
    )
    await clr.sprint_grade_recall(sp)
    assert sprint_calls[0]["subject_id"] == "j_chem"

    db_path = tmp_path / "step.sqlite3"
    session_store = SQLiteSessionStore(db_path=db_path)
    await session_store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "step",
                "question_id": "q_linalg",
                "question": "Compute AB",
                "question_type": "short_answer",
                "correct_answer": "[[1,0],[0,1]]",
                "knowledge_point_id": "u_linalg.m1.k1",
            }
        ],
    )
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        eid = int(conn.execute("SELECT id FROM notebook_entries WHERE question_id='q_linalg'").fetchone()[0])

    monkeypatch.setattr(shared, "get_sqlite_session_store", lambda: session_store)
    monkeypatch.setattr(clr, "get_sqlite_session_store", lambda: session_store)

    step_calls: list[dict[str, object]] = []

    async def fake_verify_steps(steps_text, **kwargs):
        step_calls.append(kwargs)
        return {
            "steps": [{"index": 1, "text": steps_text, "status": "valid", "hint": "", "confidence": 1.0}],
            "all_valid": True,
        }

    monkeypatch.setattr(
        "deeptutor.services.practice.step_verifier.verify_derivation_steps",
        fake_verify_steps,
    )
    await clr.check_derivation_steps_endpoint(clr.StepCheckRequest(steps_text="A=I", entry_id=eid))
    assert step_calls[0]["subject_id"] == "u_linalg"


def test_non_router_seams_schema_encoding_ladder_atlas_init() -> None:
    from deeptutor.learning import atlas
    from deeptutor.services.cognition import schema as cog_schema
    from deeptutor.services.practice.encoding_ladder import (
        _NON_NEGATING_COMPOUNDS,
        _clause_has_negation,
    )
    from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

    assert cog_schema._STEM_SUBJECT_IDS == STEM_SUBJECT_IDS
    assert "j_chem" in cog_schema._STEM_SUBJECT_IDS
    assert len(cog_schema._STEM_SUBJECT_IDS) == 10

    assert "不是为了" in _NON_NEGATING_COMPOUNDS
    assert "not only" in _NON_NEGATING_COMPOUNDS
    assert _clause_has_negation("他这样做不是为了个人利益") is False
    assert _clause_has_negation("This is not only valid") is False
    assert _clause_has_negation("该物质属于不饱和烃") is True
    assert _clause_has_negation("碳酸钙难溶或不溶于水") is True

    for sym in (
        "validate_v2_atlas",
        "check_bridge_topology",
        "resolve_cross_subject_bridge",
        "run_quality_gate",
    ):
        assert hasattr(atlas, sym), sym


@pytest.mark.asyncio
async def test_upsert_notebook_entries_preserves_j_chem_and_check_rejects_co_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers.practice import core_routes, shared
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "jchem_upsert.sqlite3"
    session_store = SQLiteSessionStore(db_path=db_path)
    await session_store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "document_analysis",
                "origin_ref": "seam-jchem",
                "question_id": "q_cobalt",
                "question": "写出钴的元素符号",
                "question_type": "short_answer",
                "correct_answer": "Co",
                "subject_id": "j_chem",
                "knowledge_point_id": "j_chem.elem.symbols",
            }
        ],
    )
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, subject_id, grade_band, knowledge_point_id, taxonomy_source FROM notebook_entries WHERE question_id='q_cobalt'"
        ).fetchone()
        assert row is not None
        eid = int(row["id"])
        assert row["subject_id"] == "j_chem"
        assert row["grade_band"] == "junior_high"
        assert row["knowledge_point_id"]
        assert row["taxonomy_source"] in {"explicit_subject", "rule_map"}

    monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: session_store)
    monkeypatch.setattr(shared, "get_sqlite_session_store", lambda: session_store)

    app = FastAPI()
    app.include_router(core_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    resp_wrong = client.post(
        f"/api/question-notebook/practice/questions/{eid}/check",
        json={"answer": "CO", "language": "zh"},
    )
    assert resp_wrong.status_code == 200
    assert resp_wrong.json()["correct"] is False

    resp_right = client.post(
        f"/api/question-notebook/practice/questions/{eid}/check",
        json={"answer": "Co", "language": "zh"},
    )
    assert resp_right.status_code == 200
    assert resp_right.json()["correct"] is True
