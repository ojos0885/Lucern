"""v1.0-B4a P0 regression tests: honest mastery, diagnosis trend alignment, P0-B caching/offload, cross-workspace library merge, cheatsheet & Atlas cleanups."""

from __future__ import annotations

import asyncio
from datetime import datetime
from datetime import timezone as dt_timezone
from pathlib import Path
import sqlite3
import time

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import dashboard, reading
from deeptutor.api.routers.auth import _install_request_workspace
from deeptutor.api.routers.practice import review_workbench_routes
from deeptutor.learning import storage as learning_storage
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.multi_user import paths as multi_paths
from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.cognition.schema import (
    ensure_cognition_schema,
    project_stem_atlas_to_cognition,
)
from deeptutor.services.cognition.store import append_cognitive_evidence
from deeptutor.services.path_service import PathService
from deeptutor.services.practice import review_workbench as rw
from deeptutor.services.practice import taxonomy as tax_mod
from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
    generate_exam_cheatsheet,
)
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.workspace import service as ws_service_mod
from deeptutor.services.workspace.context import current_workspace_id, workspace_context


def _setup_isolated_workspaces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
    monkeypatch.setattr("deeptutor.services.session.sqlite_store._instances", {})
    fresh_svc = ws_service_mod.ContentWorkspaceService()
    monkeypatch.setattr(ws_service_mod, "_service", fresh_svc)
    monkeypatch.setattr("deeptutor.services.workspace.get_content_workspace_service", lambda: fresh_svc)
    monkeypatch.setattr("deeptutor.services.workspace.navigation.get_content_workspace_service", lambda: fresh_svc)
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None)
    rw.invalidate_review_workbench_cache()
    return fresh_svc


async def _seed_3_of_448_jmath(db_path: Path, now: float) -> None:
    store = SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        ensure_cognition_schema(conn)
        project_stem_atlas_to_cognition(
            conn,
            kc_ids=("j_math.u01.t01.s1", "j_math.u01.t01.s2", "j_math.u01.t02.s1"),
        )
        conn.commit()

    await store.ensure_notebook_session("sess_jm", "Junior Math")
    await store.upsert_notebook_entries(
        "sess_jm",
        [
            {
                "question_id": "jm_q1",
                "question": "Compute $(-2)^3$",
                "question_type": "choice",
                "options": {"A": "-8", "B": "8"},
                "correct_answer": "A",
                "is_correct": False,
                "knowledge_point_id": "j_math.u01.t01.s1",
                "subject_id": "j_math",
                "module_id": "j_math.u01",
            },
            {
                "question_id": "jm_q2",
                "question": "Compare $-a^2$ and $(-a)^2$",
                "question_type": "choice",
                "options": {"A": "Different", "B": "Same"},
                "correct_answer": "A",
                "is_correct": False,
                "knowledge_point_id": "j_math.u01.t01.s2",
                "subject_id": "j_math",
                "module_id": "j_math.u01",
            },
        ],
    )
    r1 = await store.find_notebook_entry("sess_jm", "jm_q1")
    r2 = await store.find_notebook_entry("sess_jm", "jm_q2")
    assert r1 is not None and r2 is not None
    eid1, eid2 = int(r1["id"]), int(r2["id"])
    user, workspace = scope_keys(None, None)
    cur_ws = current_workspace_id()
    pstore = PracticeStore(db_path)
    pstore.review(
        eid1, "req_jm_1", 0, "good", "A", now=now - 200, owner_id=user, workspace_id=cur_ws
    )
    pstore.review(
        eid2, "req_jm_2", 0, "good", "A", now=now - 150, owner_id=user, workspace_id=cur_ws
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        # Standalone cognitive_evidence_log row with entry_id IS NULL (placement/KST)
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "event_id": "cel_jm_placement_3",
                "kc_id": "j_math.u01.t02.s1",
                "source_brain": "mastery_path",
                "source_ref_id": "placement:jm:1",
                "event_kind": "quiz_attempt",
                "is_correct": 1,
                "grading_tier": "deterministic",
                "observed_at": now - 100,
            },
        )
        # Boost the 3 covered KCs to ~0.81 mastery to reproduce the 3/448 -> 81% inflation case
        conn.execute(
            """
            UPDATE learner_kc_state
            SET bkt_p_known = 0.81, verified_attempts = 2, last_verified_at = ?
            WHERE kc_id IN ('j_math.u01.t01.s1', 'j_math.u01.t01.s2', 'j_math.u01.t02.s1')
            """,
            (now - 50,),
        )
        conn.commit()


@pytest.mark.asyncio
async def test_honest_mastery_3_of_448_daily_trend_and_cognition_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    now = time.time()

    ws_math = fresh_svc.ensure_subject_workspace("j_math", "Junior Math WS")["workspace_id"]
    ws_math_2 = fresh_svc.create_workspace("Junior Math Extra")["workspace_id"]

    with workspace_context(ws_math):
        db1 = Path(SQLiteSessionStore().db_path)
        await _seed_3_of_448_jmath(db1, now)

        ov1 = rw.get_subjects_overview(db1, timezone="Asia/Shanghai", now=now, run_backfill=False)
        jm_ov = next(s for s in ov1["stem_groups"]["junior_high"] if s["subject_id"] == "j_math")
        assert jm_ov["total_kcs"] == 448
        assert jm_ov["covered_kcs"] == 3
        assert jm_ov["avg_mastery_pct"] is not None and jm_ov["avg_mastery_pct"] <= 1
        assert jm_ov["covered_avg_mastery_pct"] == 81

        # Unstarted subject stays None (never 0)
        jc_ov = next(s for s in ov1["stem_groups"]["junior_high"] if s["subject_id"] == "j_chem")
        assert jc_ov["covered_kcs"] == 0
        assert jc_ov["avg_mastery_pct"] is None
        assert jc_ov["covered_avg_mastery_pct"] is None

        diag1 = rw.get_subject_diagnosis(
            db1, subject_id="j_math", days=30, timezone="Asia/Shanghai", now=now
        )
        assert diag1["kpis"]["total_kcs"] == 448
        assert diag1["kpis"]["covered_kcs"] == 3
        assert diag1["kpis"]["avg_mastery_pct"] <= 1
        assert diag1["kpis"]["covered_avg_mastery_pct"] == 81
        assert diag1["kpis"]["independent_graded"] == 3
        assert diag1["kpis"]["window_independent_graded"] == 3
        assert len(diag1["daily_trend"]) == 30
        assert sum(pt["graded"] for pt in diag1["daily_trend"]) == 3
        expected_sh_date = datetime.fromtimestamp(now, tz=dt_timezone.utc).astimezone(
            rw._resolve_zone("Asia/Shanghai")
        ).date().isoformat()
        assert diag1["daily_trend"][-1]["date"] == expected_sh_date
        assert diag1["daily_trend"][-1]["graded"] == 3

        # Attempt history includes entry_id=None cognition row and serializes via Pydantic model
        hist = rw.list_attempt_history(db1, scope=tax_mod.PracticeScopeFilter(subject_id="j_math"))
        parsed_hist = review_workbench_routes.PracticeHistoryPageResponse.model_validate(hist)
        cel_items = [it for it in parsed_hist.items if it.attempt_key.startswith("cel:")]
        assert len(cel_items) == 1
        assert cel_items[0].entry_id is None
        assert cel_items[0].kc_id == "j_math.u01.t02.s1"

        # Dedicated UTC->Asia/Shanghai day boundary rollover check (18:00 UTC -> next day in +08:00)
        now_tz = datetime(2026, 5, 10, 18, 0, tzinfo=dt_timezone.utc).timestamp()
        with sqlite3.connect(db1) as conn:
            conn.execute("UPDATE practice_review_events SET reviewed_at = ?", (now_tz - 60,))
            conn.execute("UPDATE cognitive_evidence_log SET observed_at = ?", (now_tz - 30,))
            conn.commit()
        diag_tz = rw.get_subject_diagnosis(
            db1, subject_id="j_math", days=7, timezone="Asia/Shanghai", now=now_tz
        )
        assert diag_tz["daily_trend"][-1]["date"] == "2026-05-11"
        assert diag_tz["daily_trend"][-1]["graded"] == 3
        # Restore timestamps near `now` for live TestClient call below
        with sqlite3.connect(db1) as conn:
            conn.execute("UPDATE practice_review_events SET reviewed_at = ?", (now - 60,))
            conn.execute("UPDATE cognitive_evidence_log SET observed_at = ?", (now - 30,))
            conn.commit()

    # Seed overlapping KC in ws_math_2 -> multi-workspace MUST NOT double-count total_kcs or inflate > 100%
    with workspace_context(ws_math_2):
        db2 = Path(SQLiteSessionStore().db_path)
        await _seed_3_of_448_jmath(db2, now - 30)

    ov_multi = await rw.get_subjects_overview_multi(timezone="Asia/Shanghai", now=now)
    jm_multi = next(s for s in ov_multi["stem_groups"]["junior_high"] if s["subject_id"] == "j_math")
    assert jm_multi["total_kcs"] == 448
    assert jm_multi["covered_kcs"] == 3
    assert jm_multi["avg_mastery_pct"] <= 1
    assert jm_multi["covered_avg_mastery_pct"] == 81
    assert jm_multi["avg_retrievability_pct"] is not None
    assert 0 <= jm_multi["avg_retrievability_pct"] <= 100
    jm_u01 = next(m for m in jm_multi["modules"] if m["module_id"] == "j_math.u01")
    assert jm_u01["avg_retrievability_pct"] is not None
    assert 0 <= jm_u01["avg_retrievability_pct"] <= 100

    diag_multi = await rw.get_subject_diagnosis_multi(
        subject_id="j_math", days=30, timezone="Asia/Shanghai", now=now
    )
    assert diag_multi["kpis"]["avg_mastery_pct"] <= 1
    assert diag_multi["kpis"]["covered_avg_mastery_pct"] == 81
    assert diag_multi["kpis"]["window_independent_graded"] == diag_multi["kpis"]["independent_graded"]
    assert sum(pt["graded"] for pt in diag_multi["daily_trend"]) == diag_multi["kpis"]["independent_graded"]

    # Endpoint validates timezone and serializes SubjectDiagnosisResponse
    app = FastAPI()
    app.include_router(review_workbench_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)
    resp = client.get(
        "/api/question-notebook/practice/subjects/j_math/diagnosis?all_workspaces=true&timezone=Asia/Shanghai"
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["kpis"]["avg_mastery_pct"] <= 1
    assert payload["kpis"]["covered_avg_mastery_pct"] == 81
    assert payload["kpis"]["window_independent_graded"] == payload["kpis"]["independent_graded"]
    assert sum(pt["graded"] for pt in payload["daily_trend"]) == payload["kpis"]["independent_graded"]
    assert len(payload["daily_trend"]) == 30


@pytest.mark.asyncio
async def test_p0_b_overview_multi_to_thread_backfill_memo_kc_cache_and_ttl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    for sid, label in (
        ("j_math", "Junior Math WS"),
        ("j_phys", "Junior Physics WS"),
        ("j_chem", "Junior Chem WS"),
        ("h_math", "High Math WS"),
        ("h_phys", "High Physics WS"),
        ("h_chem", "High Chem WS"),
        ("h_bio", "High Bio WS"),
    ):
        fresh_svc.ensure_subject_workspace(sid, label)

    # 1. AtlasRegistry.get_kc_by_id_cf returns the same cached dict across repeated reads
    reg = get_atlas_registry()
    cf1 = reg.get_kc_by_id_cf()
    cf2 = reg.get_kc_by_id_cf()
    assert cf1 is cf2
    assert len(cf1) == 3992

    # 2. Track asyncio.to_thread offloading and backfill calls
    to_thread_targets: list[str] = []
    orig_to_thread = asyncio.to_thread

    async def spy_to_thread(func, /, *args, **kwargs):
        to_thread_targets.append(getattr(func, "__name__", str(func)))
        return await orig_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(rw.asyncio, "to_thread", spy_to_thread)

    backfill_calls = 0
    orig_backfill = tax_mod.backfill_review_taxonomy_batch

    def spy_backfill(*args, **kwargs):
        nonlocal backfill_calls
        backfill_calls += 1
        return orig_backfill(*args, **kwargs)

    monkeypatch.setattr(tax_mod, "backfill_review_taxonomy_batch", spy_backfill)

    with workspace_context(""):
        SQLiteSessionStore()

    tax_mod._BACKFILL_CHECKED_SIGS.clear()
    rw.invalidate_review_workbench_cache()

    # Cold call: offloads via to_thread and schedules background backfill at most once per DB
    ov_cold = await rw.get_subjects_overview_multi(timezone="UTC")
    assert ov_cold["stem_groups"]["junior_high"]
    assert "_get_subjects_overview_with_kc_mastery" in to_thread_targets
    await asyncio.sleep(0.05)  # allow scheduled background backfill task to finish
    calls_after_cold = backfill_calls

    # Hot read within 5s TTL: < 150 ms and zero extra backfill runs
    t0 = time.perf_counter()
    ov_hot = await rw.get_subjects_overview_multi(timezone="UTC")
    hot_ms = (time.perf_counter() - t0) * 1000.0
    assert hot_ms < 150.0, f"Hot overview read exceeded 150ms: {hot_ms:.2f}ms"
    assert ov_hot["total_cards"] == ov_cold["total_cards"]
    await asyncio.sleep(0.02)
    assert backfill_calls == calls_after_cold

    # Invalidating TTL cache still does NOT re-run backfill when DB mtime is unchanged
    rw.invalidate_review_workbench_cache()
    await rw.get_subjects_overview_multi(timezone="UTC")
    await asyncio.sleep(0.02)
    assert backfill_calls == calls_after_cold


@pytest.mark.asyncio
async def test_p0_b_diagnosis_multi_post_sigs_cache_and_singleflight_coalescing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    ws_ids: list[str] = [""]
    for sid, label in (
        ("j_math", "Junior Math WS"),
        ("j_phys", "Junior Physics WS"),
        ("j_chem", "Junior Chem WS"),
        ("h_math", "High Math WS"),
        ("h_phys", "High Physics WS"),
        ("h_chem", "High Chem WS"),
        ("h_bio", "High Bio WS"),
    ):
        ws_ids.append(fresh_svc.ensure_subject_workspace(sid, label)["workspace_id"])

    # Create fresh SQLite session DBs across all 8 workspaces without pre-initializing practice tables
    for ws_id in ws_ids:
        with workspace_context(ws_id):
            SQLiteSessionStore()

    diag_calls = 0
    orig_diag = rw.get_subject_diagnosis

    def spy_diag(*args, **kwargs):
        nonlocal diag_calls
        diag_calls += 1
        return orig_diag(*args, **kwargs)

    overview_calls = 0
    orig_overview = rw._get_subjects_overview_with_kc_mastery

    def spy_overview(*args, **kwargs):
        nonlocal overview_calls
        overview_calls += 1
        return orig_overview(*args, **kwargs)

    monkeypatch.setattr(rw, "get_subject_diagnosis", spy_diag)
    monkeypatch.setattr(rw, "_get_subjects_overview_with_kc_mastery", spy_overview)

    rw.invalidate_review_workbench_cache()

    # 1. Cold diagnosis read initializes practice schema in fresh DBs; post_sigs must make immediate hot read hit
    diag_cold = await rw.get_subject_diagnosis_multi(subject_id="j_math", days=30, timezone="UTC")
    assert diag_cold["subject_id"] == "j_math"
    assert diag_calls == 8

    t0 = time.perf_counter()
    diag_hot = await rw.get_subject_diagnosis_multi(subject_id="j_math", days=30, timezone="UTC")
    hot_ms = (time.perf_counter() - t0) * 1000.0
    assert hot_ms < 150.0, f"Hot diagnosis read exceeded 150ms: {hot_ms:.2f}ms"
    assert diag_calls == 8, f"Expected immediate cache hit after cold read, got {diag_calls} calls"
    assert diag_hot["kpis"] == diag_cold["kpis"]

    # 2. 4x concurrent diagnosis calls on cold cache coalesce via singleflight (8 DB reads, not 32)
    rw.invalidate_review_workbench_cache()
    diag_calls = 0
    diag_batch = await asyncio.gather(
        *(rw.get_subject_diagnosis_multi(subject_id="j_math", days=30, timezone="UTC") for _ in range(4))
    )
    assert diag_calls == 8, f"Expected singleflight coalescing (8 reads), got {diag_calls}"
    assert all(item["kpis"] == diag_batch[0]["kpis"] for item in diag_batch)

    # 3. 4x concurrent overview calls on cold cache coalesce via singleflight (8 DB reads, not 32)
    rw.invalidate_review_workbench_cache()
    overview_calls = 0
    ov_batch = await asyncio.gather(
        *(rw.get_subjects_overview_multi(timezone="UTC") for _ in range(4))
    )
    assert overview_calls == 8, f"Expected singleflight coalescing (8 reads), got {overview_calls}"
    assert all(item["total_cards"] == ov_batch[0]["total_cards"] for item in ov_batch)


def test_p0_c_cross_workspace_learning_library_merge_and_general_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    ws_chem = fresh_svc.ensure_subject_workspace("j_chem", "Junior Chem WS")["workspace_id"]
    ws_phys = fresh_svc.ensure_subject_workspace("j_phys", "Junior Phys WS")["workspace_id"]

    # Seed legacy PDF material + collection in General workspace ("")
    with workspace_context(""):
        import pypdfium2 as pdfium

        gen_src = tmp_path / "general_legacy.pdf"
        pdf_doc = pdfium.PdfDocument.new()
        pdf_doc.new_page(200, 200)
        pdf_doc.save(gen_src)
        pdf_doc.close()
        gen_mat = ReadingStore().ingest(gen_src)
        gen_cat = ReadingCatalogStore()
        gen_cat.register_manifest(gen_mat)
        gen_col = gen_cat.create_workspace("General Reading Collection", [gen_mat.material_id])

    # Seed subject-owned material + collection in ws_chem
    with workspace_context(ws_chem):
        chem_src = tmp_path / "chem_only.txt"
        chem_src.write_text("Junior chemistry acid-base notes.", encoding="utf-8")
        chem_mat = ReadingStore().ingest(chem_src)
        chem_cat = ReadingCatalogStore()
        chem_cat.register_manifest(chem_mat)
        chem_col = chem_cat.create_workspace("Chem Collection", [chem_mat.material_id])

    # Seed isolated material in ws_phys (must NEVER leak into ws_chem!)
    with workspace_context(ws_phys):
        phys_src = tmp_path / "phys_private.txt"
        phys_src.write_text("Private physics mechanics notes.", encoding="utf-8")
        phys_mat = ReadingStore().ingest(phys_src)
        ReadingCatalogStore().register_manifest(phys_mat)

    app = FastAPI()

    async def install_ws(request: Request):
        _install_request_workspace(request)

    app.include_router(dashboard.router, prefix="/api/dashboard", dependencies=[Depends(install_ws)])
    app.include_router(reading.router, prefix="/api/reading", dependencies=[Depends(install_ws)])
    client = TestClient(app)

    # Inside ws_chem, /learning-library/materials returns both ws_chem + general legacy materials
    mats_resp = client.get(f"/api/dashboard/learning-library/materials?dt_workspace={ws_chem}")
    assert mats_resp.status_code == 200, mats_resp.text
    mats = {m["material_id"]: m for m in mats_resp.json()["items"]}
    assert chem_mat.material_id in mats
    assert gen_mat.material_id in mats
    assert phys_mat.material_id not in mats  # strict cross-subject isolation!
    assert mats[chem_mat.material_id]["content_workspace_id"] == ws_chem
    assert mats[gen_mat.material_id]["content_workspace_id"] == ""
    assert mats[gen_mat.material_id]["content_workspace_name"] == "General workspace"

    # Zero disk file copies into ws_chem reading store!
    with workspace_context(ws_chem):
        assert not ReadingStore().has_manifest(gen_mat.material_id)

    # /learning-library/reading merges general collections with true content_workspace_id
    cols_resp = client.get(f"/api/dashboard/learning-library/reading?dt_workspace={ws_chem}")
    assert cols_resp.status_code == 200, cols_resp.text
    cols = {c["workspace_id"]: c for c in cols_resp.json()["items"]}
    assert chem_col.workspace_id in cols
    assert gen_col.workspace_id in cols
    assert cols[chem_col.workspace_id]["content_workspace_id"] == ws_chem
    assert cols[gen_col.workspace_id]["content_workspace_id"] == ""

    # Reading endpoints honor explicit ?dt_workspace= (empty string for General workspace) with 0 404s
    assert client.get("/api/reading/library/materials?dt_workspace=").status_code == 200
    assert (
        client.get(f"/api/reading/materials/{gen_mat.material_id}/raw?dt_workspace=").status_code
        == 200
    )
    assert (
        client.get(f"/api/reading/materials/{gen_mat.material_id}/render?dt_workspace=").status_code
        == 200
    )
    assert (
        client.post(
            f"/api/reading/workspaces/{gen_col.workspace_id}/materials?dt_workspace=",
            json={"material_id": gen_mat.material_id, "make_active": False},
        ).status_code
        == 200
    )


@pytest.mark.asyncio
async def test_p0_d_exam_cheatsheet_title_numbering_katex_and_atlas_unit_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None)
    lstore = learning_storage.LearningStore(root=tmp_path / "learn")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda *a, **k: lstore)

    lstore.save(
        LearningProgress(
            book_id="phys_path_1",
            name="初中物理",
            atlas_subject_id="j_phys",
            modules=[
                LearningModule(
                    id="j_phys.u04",
                    name="光现象与凸透镜成像",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_power_formula",
                            name="乘方符号辨析 $( -a )^n$ 与 $(-a)^n$ 规律",
                            type=KnowledgeType.CONCEPT,
                            module_id="j_phys.u04",
                        )
                    ],
                )
            ],
        )
    )

    db_path = tmp_path / "cs.db"
    SQLiteSessionStore(db_path=db_path)

    sheet = await generate_exam_cheatsheet(
        db_path,
        course_filter="j_phys",
        language="zh",
        pinned_notes=[
            {
                "title": "易混幂运算",
                "body": "区分 $(-a)^n$ 与 $-a^n$ 的底数范围",
                "kp_id": "j_phys.u04.t01.s1",
            }
        ],
    )
    md = sheet["markdown"]
    assert "《初中物理》" in sheet["title"]
    assert "《j_phys》" not in md
    assert sheet["illusions_count"] == 0
    # Sequential numbering without skipping 三 when illusions is empty
    assert "## 一、" in md
    assert "## 二、" in md
    assert "## 三、考前最后 30 分钟优先扫雷的知识节点" in md
    assert "## 四、" not in md
    # Formula must NOT be wrapped in backticks
    assert "$(-a)^n$" in md
    assert "`$(-a)^n$`" not in md
    assert "`乘方符号辨析" not in md

    # Atlas unit names cleaned in j_math.u11, j_phys.u04, j_phys.u07
    fresh_reg = AtlasRegistry()
    jm_u11 = next(m for m in fresh_reg.get_subject("j_math").modules if m.module_id == "j_math.u11")
    jp_u04 = next(m for m in fresh_reg.get_subject("j_phys").modules if m.module_id == "j_phys.u04")
    jp_u07 = next(m for m in fresh_reg.get_subject("j_phys").modules if m.module_id == "j_phys.u07")
    assert jm_u11.name_zh == "一元二次方程与二次函数"
    assert jp_u04.name_zh == "光现象与凸透镜成像"
    assert jp_u07.name_zh == "压强与浮力"
    for name in (jm_u11.name_zh, jp_u04.name_zh, jp_u07.name_zh):
        assert "★" not in name
        assert "独立拆出" not in name
        assert "标杆" not in name
