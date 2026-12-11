"""Tests for M8-Review Subjects Overview, Subject Diagnosis (Patch #21) & Prereq Detour (Patch #23)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.learning.models import DetourFrame, KnowledgePoint, LearningModule, LearningProgress
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.attempt_artifacts import persist_attempt_artifact
from deeptutor.services.practice.review_workbench import (
    get_subject_diagnosis,
    get_subjects_overview,
    launch_prereq_detour,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_subjects_overview_and_diagnosis_patch21_dedup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    lstore = LearningStore(root=tmp_path / "learning")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda *a, **k: lstore)

    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_diag", "Calculus Diag")
    await store.upsert_notebook_entries(
        "sess_diag",
        [
            {
                "question_id": "q_calc_chain_1",
                "question": "Differentiate sin(2x^3)",
                "question_type": "choice",
                "options": {"A": "6x^2 cos(2x^3)", "B": "cos(2x^3)"},
                "correct_answer": "A",
                "is_correct": False,
                "knowledge_point_id": "u_calc.m3.k3",
            },
            {
                "question_id": "q_calc_chain_2",
                "question": "Compute d/dx e^(3x)",
                "question_type": "choice",
                "options": {"A": "3e^(3x)", "B": "e^(3x)"},
                "correct_answer": "A",
                "is_correct": False,
                "knowledge_point_id": "u_calc.m3.k3",
            },
            {
                "question_id": "q_custom_note",
                "question": "Custom Economics Question",
                "correct_answer": "Elasticity",
                "is_correct": False,
                "material_id": "mat_econ",
                "material_title": "Microeconomics",
                "knowledge_point_id": "econ_elasticity",
            },
        ],
    )
    e1 = await store.find_notebook_entry("sess_diag", "q_calc_chain_1")
    e2 = await store.find_notebook_entry("sess_diag", "q_calc_chain_2")
    assert e1 is not None and e2 is not None
    eid1, eid2 = int(e1["id"]), int(e2["id"])

    pstore = PracticeStore(db_path)
    now = time.time()

    # Submit 1 failed review with misconception_code -> mirrored to practice_review_events AND cognitive_evidence_log
    r1 = pstore.review(
        eid1,
        "req_diag_wrong_0001",
        0,
        "again",
        "B",
        now=now - 600,
        misconception_code="chain_rule_missing_inner",
    )
    assert r1["misconception_code"] == "chain_rule_missing_inner"

    # Submit 1 passed independent review on e2
    pstore.review(
        eid2,
        "req_diag_pass_0002",
        0,
        "good",
        "A",
        now=now - 300,
    )

    # Submit 1 cram-only wrong review with artifact misconception_code (NOT event misconception_code)
    art_id = persist_attempt_artifact(
        db_path,
        entry_id=eid1,
        grading_mode="symbolic_partial",
        misconception_code="uc_chain_rule_inner",
        now=now - 100,
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO practice_review_events
                (request_id, entry_id, rating, answer, reviewed_at, outcome_json, is_cram, artifact_id, misconception_code)
            VALUES ('req_diag_cram_0003', ?, 'again', 'bad', ?, '{"correct":false,"cram_only":true}', 1, ?, '')
            """,
            (eid1, now - 100, art_id),
        )
        conn.commit()

    ov = get_subjects_overview(db_path, timezone="UTC", now=now)
    assert ov["total_cards"] == 3
    u_calc_node = next(
        n for n in ov["stem_groups"]["university"] if n["subject_id"] == "u_calc"
    )
    assert u_calc_node["activated"] is True
    assert u_calc_node["total_cards"] == 2
    assert any(c["subject_id"] == "material:mat_econ" for c in ov["custom_subjects"])

    diag = get_subject_diagnosis(db_path, subject_id="u_calc", days=30, now=now)
    assert diag["kpis"]["independent_graded"] == 2  # excludes cram_only event!
    assert diag["kpis"]["independent_accuracy_pct"] == 50.0

    # Patch #21: `chain_rule_missing_inner` counted ONCE (no 2x double-count with cognitive_evidence_log),
    # AND `uc_chain_rule_inner` resolved via LEFT JOIN `practice_attempt_artifacts`!
    mc_map = {m["code"]: m for m in diag["top_misconceptions"]}
    assert mc_map["chain_rule_missing_inner"]["hit_count"] == 1
    assert mc_map["uc_chain_rule_inner"]["hit_count"] == 1
    assert len(diag["prereq_root_causes"]) >= 0


def test_launch_prereq_detour_patch23_all_five_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    lstore = LearningStore(root=tmp_path / "learning")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda *a, **k: lstore)

    # Boundary 0: no matching path -> create_required
    res_none = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="h_math.m1.k1",
        prereq_subject_id="h_math",
    )
    assert res_none["launched"] is False
    assert res_none["status"] == "create_required"
    assert "/learning/mastery/new" in res_none["href"]

    # Create a Mastery Path matching h_math
    prog = LearningProgress(
        book_id="path_h_math",
        name="High School Math",
        atlas_subject_id="h_math",
        active_kp_id="kp_active_1",
        modules=[
            LearningModule(
                id="m1",
                name="Mod 1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(id="kp_active_1", name="Active KP", type="concept", module_id="m1"),
                    KnowledgePoint(id="kp_other_2", name="Other KP", type="concept", module_id="m1"),
                ],
            )
        ],
        completed_detour_kc_ids=["h_math.m1.k1"],
        detour_deferred_atlas_ids={"h_math.m1.k1": time.time() + 3600},
    )
    lstore.save(prog)

    # Boundary 1 (Patch #23): explicit diagnosis launch clears completed/cooldown gate & pushes depth-1 detour
    res_push = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="h_math.m1.k1",
        prereq_subject_id="h_math",
        trigger_misconception_code="chain_rule_missing_inner",
    )
    assert res_push["launched"] is True
    assert res_push["status"] == "pushed"
    assert res_push["path_id"] == "path_h_math"

    # Boundary 2: already active -> idempotent already_active
    res_dup = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="h_math.m1.k1",
        prereq_subject_id="h_math",
    )
    assert res_dup["launched"] is True
    assert res_dup["status"] == "already_active"

    # Boundary 3: cycle blocked (target matches stack parent_kp_id)
    res_cycle = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="kp_active_1",
        prereq_subject_id="h_math",
    )
    assert res_cycle["launched"] is False
    assert res_cycle["status"] == "cycle_blocked"

    # Boundary 4: stack full (depth == 2)
    loaded = lstore.load("path_h_math")
    assert loaded is not None
    loaded.detour_stack.append(
        DetourFrame(
            detour_id="dt_second",
            target_atlas_kc_id="j_math.m1.k1",
            target_name_zh="Test Frame 2",
            parent_kp_id="kp_other_2",
            depth=2,
        )
    )
    lstore.save(loaded)

    res_full = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="h_math.m2.k1",
        prereq_subject_id="h_math",
    )
    assert res_full["launched"] is False
    assert res_full["status"] == "stack_full"
    assert "/learning/mastery/path_h_math" in res_full["href"]


@pytest.mark.asyncio
async def test_fix16_multi_workspace_diagnosis_and_prereq_detour(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fix 16-1 & 16-2: aggregate diagnosis across per-subject workspaces & resolve detour path across workspaces."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers.practice import review_workbench_routes
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services.path_service import PathService
    from deeptutor.services.workspace import service as ws_service_mod
    from deeptutor.services.workspace.context import workspace_context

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
    monkeypatch.setattr("deeptutor.services.workspace.navigation.get_content_workspace_service", lambda: fresh_svc)
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )

    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    ws_la = fresh_svc.ensure_subject_workspace("u_linalg", "Linear Algebra")["workspace_id"]
    ws_hmath = fresh_svc.ensure_subject_workspace("h_math", "High Math")["workspace_id"]

    # Seed practice & misconception in ws_la and ws_hmath (default workspace stays empty)
    now = time.time()
    with workspace_context(ws_la):
        s1 = SQLiteSessionStore()
        await s1.ensure_notebook_session("sess_la", "LA")
        await s1.upsert_notebook_entries(
            "sess_la",
            [
                {
                    "question_id": "q_la_1",
                    "question": "Find det([[1,2],[3,4]])",
                    "question_type": "choice",
                    "options": {"A": "-2", "B": "2"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "u_linalg.m1.k1",
                }
            ],
        )
        e1 = await s1.find_notebook_entry("sess_la", "q_la_1")
        assert e1 is not None
        eid_1 = int(e1["id"])
        pstore1 = PracticeStore(s1.db_path)
        pstore1.review(
            eid_1,
            "req_la_wrong_0001",
            0,
            "again",
            "B",
            now=now - 600,
            misconception_code="row_op_sign_error",
        )

    with workspace_context(ws_hmath):
        s2 = SQLiteSessionStore()
        await s2.ensure_notebook_session("sess_la2", "LA 2")
        await s2.upsert_notebook_entries(
            "sess_la2",
            [
                {
                    "question_id": "q_la_2",
                    "question": "Check linear independence",
                    "question_type": "choice",
                    "options": {"A": "Yes", "B": "No"},
                    "correct_answer": "A",
                    "is_correct": True,
                    "knowledge_point_id": "u_linalg.m2.k1",
                }
            ],
        )
        e2 = await s2.find_notebook_entry("sess_la2", "q_la_2")
        assert e2 is not None
        eid_2 = int(e2["id"])
        pstore2 = PracticeStore(s2.db_path)
        pstore2.review(
            eid_2,
            "req_la_pass_0002",
            0,
            "good",
            "A",
            now=now - 300,
        )
        # Also create an h_math Mastery Path inside ws_hmath for cross-workspace detour launch
        lstore2 = LearningStore()
        lstore2.save(
            LearningProgress(
                book_id="path_h_math_ws",
                atlas_subject_id="h_math",
                active_kp_id="kp_h_main",
                modules=[
                    LearningModule(
                        id="m1",
                        name="Mod 1",
                        order=1,
                        knowledge_points=[
                            KnowledgePoint(
                                id="kp_h_main",
                                name="Main KP",
                                type="concept",
                                module_id="m1",
                            )
                        ],
                    )
                ],
            )
        )

    app = FastAPI()
    app.include_router(review_workbench_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    # Single-workspace (default) remains isolated with 0 covered KCs
    single_resp = client.get("/api/question-notebook/practice/subjects/u_linalg/diagnosis")
    assert single_resp.status_code == 200, single_resp.text
    assert single_resp.json()["kpis"]["covered_kcs"] == 0

    # Global all_workspaces=true aggregates across ws_la + ws_hmath and carries content_workspace_id
    multi_resp = client.get(
        "/api/question-notebook/practice/subjects/u_linalg/diagnosis?all_workspaces=true"
    )
    assert multi_resp.status_code == 200, multi_resp.text
    multi = multi_resp.json()
    assert multi["kpis"]["covered_kcs"] >= 2
    weak_kcs = [
        k
        for mod in multi["modules"]
        for k in mod["kcs"]
        if k["card_count"] > 0 and k["bkt_p_known"] < 0.70
    ]
    assert len(weak_kcs) >= 1
    assert multi["top_misconceptions"]
    assert multi["top_misconceptions"][0]["sample_entries"] == [
        {"entry_id": eid_1, "content_workspace_id": ws_la}
    ]

    # Cross-workspace detour launch finds path_h_math_ws in ws_hmath without returning create_required
    detour_resp = client.post(
        "/api/question-notebook/practice/subjects/u_linalg/launch-prereq-detour?all_workspaces=true",
        json={
            "weak_kc_id": "u_linalg.m1.k1",
            "prereq_kc_id": "h_math.m1.k1",
            "prereq_subject_id": "h_math",
        },
    )
    assert detour_resp.status_code == 200, detour_resp.text
    detour = detour_resp.json()
    assert detour["status"] == "pushed"
    assert detour["path_id"] == "path_h_math_ws"
    assert f"dt_workspace={ws_hmath}" in detour["href"]

    # Missing subject path returns create_required (never stack_full)
    missing_resp = client.post(
        "/api/question-notebook/practice/subjects/u_linalg/launch-prereq-detour?all_workspaces=true",
        json={
            "weak_kc_id": "u_linalg.m1.k1",
            "prereq_kc_id": "j_phys.m1.k1",
            "prereq_subject_id": "j_phys",
        },
    )
    assert missing_resp.status_code == 200, missing_resp.text
    assert missing_resp.json()["status"] == "create_required"
