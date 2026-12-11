"""Track 1 acceptance tests for Lucern v1.0.1: stability, course dedup & <120ms review/diagnosis."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import billing as billing_router
from deeptutor.api.routers import mastery_path as mastery_router
from deeptutor.api.routers import study_duration as study_duration_router
from deeptutor.capabilities.mastery.pipeline import MasteryLoopPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    SourceSliceRef,
    TopicMetadata,
)
from deeptutor.learning.service import LearningService
from deeptutor.learning.storage import LearningStore
from deeptutor.multi_user import paths as multi_paths
from deeptutor.services.path_service import PathService
from deeptutor.services.practice import review_workbench as rw
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.workspace import service as ws_service_mod
from deeptutor.services.workspace.context import workspace_context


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
    monkeypatch.setattr(
        "deeptutor.services.workspace.get_content_workspace_service", lambda: fresh_svc
    )
    monkeypatch.setattr(
        "deeptutor.services.workspace.navigation.get_content_workspace_service",
        lambda: fresh_svc,
    )
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None
    )
    rw.invalidate_review_workbench_cache()
    return fresh_svc


@pytest.mark.asyncio
async def test_pipeline_stem_atlas_run_no_str_id_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    """Case 1: MasteryLoopPipeline.run unpacks (kp_obj, module_id, _) safely without mod_obj.id crash."""
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline

    expected_slice = SourceSliceRef(
        material_id="mat_1",
        label="第一章 有理数",
        locator_from=1,
        locator_to=5,
    )
    kp = KnowledgePoint(
        id="kp_rational",
        name="有理数概念",
        type=KnowledgeType.CONCEPT,
        module_id="j_math.u01",
        atlas_kc_id="j_math.u01.t01.s1",
    )
    mod = LearningModule(
        id="j_math.u01",
        name="有理数",
        order=1,
        knowledge_points=[kp],
        source_slices=[expected_slice],
    )
    progress = LearningProgress(
        book_id="path_jmath_1",
        name="初中数学",
        atlas_subject_id="j_math",
        modules=[mod],
    )

    pipeline = MasteryLoopPipeline.__new__(MasteryLoopPipeline)

    async def _fake_load(path_id: str, *, force_refresh: bool = False):
        return progress, None

    async def _fake_super_run(self, context: UnifiedContext, stream):
        return {"status": "ok", "unit_id": context.metadata.get("unit_id")}

    monkeypatch.setattr(pipeline, "_load_cached_mastery_state", _fake_load)
    monkeypatch.setattr(AgenticLoopPipeline, "run", _fake_super_run)

    ctx = UnifiedContext(user_message="请带我复习有理数")
    ctx.metadata["mastery_path_id"] = "path_jmath_1"
    result = await pipeline.run(ctx, stream=None)

    assert result["status"] == "ok"
    assert ctx.metadata["atlas_subject_id"] == "j_math"
    assert ctx.metadata["atlas_kc_id"] == "j_math.u01.t01.s1"
    assert ctx.metadata["unit_id"] == "j_math.u01"
    assert ctx.metadata["source_slices"] == [expected_slice]

    # Also verify empty module_id does not set unit_id or crash
    progress_no_mod = LearningProgress(
        book_id="path_empty_mod",
        name="初中数学",
        atlas_subject_id="j_math",
        modules=[
            LearningModule(
                id="",
                name="Empty",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_x",
                        name="X",
                        type=KnowledgeType.CONCEPT,
                        module_id="",
                    )
                ],
            )
        ],
    )

    async def _fake_load_empty(path_id: str, *, force_refresh: bool = False):
        return progress_no_mod, None

    monkeypatch.setattr(pipeline, "_load_cached_mastery_state", _fake_load_empty)
    ctx2 = UnifiedContext(user_message="hello")
    ctx2.metadata["mastery_path_id"] = "path_empty_mod"
    await pipeline.run(ctx2, stream=None)
    assert "unit_id" not in ctx2.metadata


def test_settings_billing_and_study_duration_none_fields_no_500(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Case 2: Legacy None fields in billing & study-duration responses never raise ResponseValidationError."""
    admin_user = SimpleNamespace(id="admin", is_admin=True)
    monkeypatch.setattr(billing_router, "get_current_user", lambda: admin_user)
    monkeypatch.setattr(study_duration_router, "get_current_user", lambda: admin_user)

    legacy_price = {
        "price_id": "legacy-p1",
        "model": "deepseek-chat",
        "currency": "CNY",
        "observed_at": 1793923200.0,
        "valid_from": 1793923200.0,
        "expires_at": 1794528000.0,
        "source": "official_public_price",
        "source_url": None,
        "provider_id": None,
        "connection_revision": None,
    }
    monkeypatch.setattr(
        billing_router.billing_report,
        "report",
        lambda *args, **kwargs: {
            "schema_version": 1,
            "month": "2026-12",
            "timezone": "UTC",
            "generated_at": 1794000000.0,
            "summary": {
                "total_calls": 1,
                "total_tokens": 100,
                "unknown_cost_calls": 0,
                "pending_calls": 0,
                "estimated_usage_calls": 1,
                "currencies": [{"currency": "CNY", "lower": "0.01", "upper": "0.02", "priced_calls": 1}],
                "cache_read_savings": None,
            },
            "groups": [
                {
                    "key": None,
                    "summary": {
                        "total_calls": 1,
                        "total_tokens": 100,
                        "unknown_cost_calls": 0,
                        "pending_calls": 0,
                        "estimated_usage_calls": 1,
                        "currencies": [],
                        "cache_read_savings": None,
                    },
                }
            ],
            "rows": [
                {
                    "call_id": "c1",
                    "started_at": 1794000000.0,
                    "session_id": None,
                    "turn_id": None,
                    "operation_id": None,
                    "task_kind": "chat",
                    "model": "deepseek-chat",
                    "provider_id": None,
                    "material_id": None,
                    "status": "completed",
                    "usage_basis": "estimated",
                    "tokens": None,
                    "cost": None,
                    "cost_state": "unknown",
                    "cost_reason": None,
                    "price_snapshot": legacy_price,
                }
            ],
            "offset": 0,
            "limit": 50,
            "has_more": False,
            "ledger_scope": "durable_call_ledger_only",
            "official_charges_available": False,
            "filters": {"task_kind": ["chat"]},
        },
    )
    monkeypatch.setattr(
        billing_router.billing_policy,
        "read_policy",
        lambda: {
            "version": 1,
            "prices": [legacy_price],
            "budget": {
                "amount": "100",
                "currency": "CNY",
                "threshold_percent": 80,
                "hard_stop": None,
                "timezone": "UTC",
            },
        },
    )
    monkeypatch.setattr(
        billing_router.billing_report,
        "budget_status",
        lambda: {
            "status": "not_configured",
            "version": 0,
            "budget": None,
            "automatic_stop": None,
            "lower": None,
            "month": None,
            "pending_calls": None,
            "unknown_cost_calls": None,
            "upper": None,
        },
    )

    async def _fake_forecast():
        return {
            "schema_version": 1,
            "generated_at": 1794000000.0,
            "context_revision": "0" * 64,
            "policy": {
                "version": 0,
                "plan": {
                    "capability": "immersive_reading",
                    "confirmed_at": None,
                    "currency": "CNY",
                    "funding_source": "official_balance",
                    "material_id": "",
                    "model_id": None,
                    "profile_id": None,
                    "route_revision": None,
                    "tasks_per_hour_min": "5",
                    "tasks_per_hour_max": "10",
                },
            },
            "targets": [],
            "capabilities": ["immersive_reading", "chat", "deep_solve"],
            "default_target": None,
            "status": "insufficient_data",
            "estimate": None,
            "reasons": ["model_unavailable"],
            "balance": None,
            "remaining_funds": None,
            "current_price": legacy_price,
            "sample": {
                "completed_tasks": 0,
                "confidence": None,
                "cost_lower": None,
                "cost_upper": None,
                "failed_or_cancelled_tasks": 0,
                "failed_or_interrupted_calls": 0,
                "minimum_required": 3,
            },
            "lookback_days": 30,
            "minimum_samples": 3,
            "valid_until": 1794000060.0,
            "effective_plan": {
                "capability": "immersive_reading",
                "confirmed_at": None,
                "currency": "CNY",
                "funding_source": "official_balance",
                "material_id": "",
                "model_id": None,
                "profile_id": None,
                "route_revision": None,
                "tasks_per_hour_min": "5",
                "tasks_per_hour_max": "10",
            },
            "legacy_calls_excluded": None,
            "pace_assumption": None,
        }

    monkeypatch.setattr(study_duration_router.study_duration, "forecast", _fake_forecast)

    app = FastAPI()
    app.include_router(billing_router.router, prefix="/api/settings/billing")
    app.include_router(study_duration_router.router, prefix="/api/settings/study-duration")

    with TestClient(app) as client:
        r_rep = client.get("/api/settings/billing?month=2026-12")
        assert r_rep.status_code == 200
        assert r_rep.json()["rows"][0]["price_snapshot"]["provider_id"] is None

        r_pol = client.get("/api/settings/billing/policy")
        assert r_pol.status_code == 200

        r_bud = client.get("/api/settings/billing/budget-status")
        assert r_bud.status_code == 200

        r_dur = client.get("/api/settings/study-duration")
        assert r_dur.status_code == 200
        assert r_dur.json()["effective_plan"]["model_id"] is None


def test_cross_workspace_from_atlas_idempotent_and_list_dedup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Case 3: Cross-workspace from-atlas idempotency & non-destructive list dedup preserving completed_kps > 0."""
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)

    app = FastAPI()
    app.include_router(mastery_router.router, prefix="/api/mastery-paths")

    with TestClient(app) as client:
        # 1. Repeated quick-start commits for j_math reuse the exact same path & workspace idempotently
        c1 = client.post(
            "/api/mastery-paths/stem-atlas/placement/commit",
            json={"subject_id": "j_math", "zero_base_fast_start": True, "language": "zh"},
        )
        assert c1.status_code == 200
        d1 = c1.json()
        c2 = client.post(
            "/api/mastery-paths/stem-atlas/placement/commit",
            json={"subject_id": "j_math", "zero_base_fast_start": True, "language": "zh"},
        )
        assert c2.status_code == 200
        d2 = c2.json()
        assert d2["path_id"] == d1["path_id"]
        assert d2["content_workspace_id"] == d1["content_workspace_id"]

        # 2. Legacy 0-progress h_math (70 KCs) in default workspace "" is reused by from-atlas commit,
        #    and when an additional 206-KC path exists in h_math workspace, /topics folds the 0-progress duplicate.
        with workspace_context(""):
            def_store = LearningStore()
            legacy_kps = [
                KnowledgePoint(
                    id=f"h_math.leg.{i}",
                    name=f"Old KP {i}",
                    type=KnowledgeType.CONCEPT,
                    module_id="h_math.leg",
                )
                for i in range(70)
            ]
            def_store.save(
                LearningProgress(
                    book_id="legacy_hmath_70",
                    name="高中数学(旧版)",
                    atlas_subject_id="h_math",
                    placement_completed=True,
                    updated_at=100.0,
                    modules=[
                        LearningModule(
                            id="h_math.leg",
                            name="旧模块",
                            order=1,
                            knowledge_points=legacy_kps,
                        )
                    ],
                )
            )
            def_store.put_topic(
                TopicMetadata(path_id="legacy_hmath_70", goal="旧版高中数学"), []
            )

        # Quick-start commit finds the existing legacy path across workspaces instead of creating a duplicate
        reuse_resp = client.post(
            "/api/mastery-paths/stem-atlas/placement/commit",
            json={"subject_id": "h_math", "zero_base_fast_start": True, "language": "zh"},
        )
        assert reuse_resp.status_code == 200
        assert reuse_resp.json()["path_id"] == "legacy_hmath_70"

        # Simulate pre-existing duplicate in h_math dedicated workspace (0/206 vs 0/70)
        ws_hmath = fresh_svc.ensure_subject_workspace("h_math", "高中数学")["workspace_id"]
        with workspace_context(ws_hmath):
            sub_store = LearningStore()
            new_kps = [
                KnowledgePoint(
                    id=f"h_math.new.{i}",
                    name=f"New KP {i}",
                    type=KnowledgeType.CONCEPT,
                    module_id="h_math.new",
                )
                for i in range(206)
            ]
            sub_store.save(
                LearningProgress(
                    book_id="full_hmath_206",
                    name="高中数学",
                    atlas_subject_id="h_math",
                    placement_completed=True,
                    updated_at=200.0,
                    modules=[
                        LearningModule(
                            id="h_math.new",
                            name="新模块",
                            order=1,
                            knowledge_points=new_kps,
                        )
                    ],
                )
            )
            sub_store.put_topic(
                TopicMetadata(path_id="full_hmath_206", goal="新版高中数学"), []
            )

        topics_resp = client.get("/api/mastery-paths/topics")
        assert topics_resp.status_code == 200
        hmath_cards = [
            t for t in topics_resp.json()["topics"] if t.get("atlas_subject_id") == "h_math"
        ]
        assert len(hmath_cards) == 1
        assert hmath_cards[0]["path_id"] == "full_hmath_206"
        assert hmath_cards[0]["deduped_legacy_count"] == 1

        # LearningService.list_path_overviews & list_progress also dedup consistently
        svc_overviews = LearningService(LearningStore()).list_path_overviews()
        hmath_ov = [o for o in svc_overviews if o.get("atlas_subject_id") == "h_math"]
        assert len(hmath_ov) == 1 and hmath_ov[0]["path_id"] == "full_hmath_206"

        svc_prog = LearningService(LearningStore()).list_progress()["summaries"]
        hmath_pr = [p for p in svc_prog if p.get("atlas_subject_id") == "h_math"]
        assert len(hmath_pr) == 1 and hmath_pr[0]["book_id"] == "full_hmath_206"

        # 3. Hard rule: if legacy path has completed_kps > 0, it MUST win and NEVER be deleted
        with workspace_context(""):
            def_store = LearningStore()
            prog_legacy = def_store.load("legacy_hmath_70")
            assert prog_legacy is not None
            prog_legacy.mastery_levels["h_math.leg.0"] = 0.95
            prog_legacy.qualitative_mastery["h_math.leg.0"] = True
            def_store.save(prog_legacy)

        topics_resp2 = client.get("/api/mastery-paths/topics")
        assert topics_resp2.status_code == 200
        hmath_cards2 = [
            t for t in topics_resp2.json()["topics"] if t.get("atlas_subject_id") == "h_math"
        ]
        assert len(hmath_cards2) == 1
        assert hmath_cards2[0]["path_id"] == "legacy_hmath_70"
        assert hmath_cards2[0]["deduped_legacy_count"] == 1
        # Verify both paths still exist physically on disk
        with workspace_context(""):
            assert LearningStore().exists("legacy_hmath_70")
        with workspace_context(ws_hmath):
            assert LearningStore().exists("full_hmath_206")


@pytest.mark.asyncio
async def test_cold_subjects_overview_multi_zero_full_atlas_load_and_fast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Case 4: Cold get_subjects_overview_multi never calls _ensure_all_subjects_loaded() and completes < 150ms."""
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    for sid, label in (
        ("j_math", "Junior Math WS"),
        ("j_phys", "Junior Physics WS"),
        ("h_math", "High Math WS"),
        ("h_phys", "High Physics WS"),
    ):
        ws_id = fresh_svc.ensure_subject_workspace(sid, label)["workspace_id"]
        with workspace_context(ws_id):
            SQLiteSessionStore()
    with workspace_context(""):
        SQLiteSessionStore()

    fresh_registry = AtlasRegistry()
    full_load_calls = 0
    orig_ensure_all = fresh_registry._ensure_all_subjects_loaded

    def _spy_ensure_all() -> None:
        nonlocal full_load_calls
        full_load_calls += 1
        return orig_ensure_all()

    monkeypatch.setattr(fresh_registry, "_ensure_all_subjects_loaded", _spy_ensure_all)
    monkeypatch.setattr(rw, "_resolve_atlas_registry", lambda: fresh_registry)

    # Pre-warm workspace path resolution outside the cold overview assertion? No, include full cold call!
    rw.invalidate_review_workbench_cache()
    t0 = time.perf_counter()
    ov = await rw.get_subjects_overview_multi(timezone="UTC")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert full_load_calls == 0, f"Expected 0 _ensure_all_subjects_loaded calls, got {full_load_calls}"
    assert fresh_registry._all_subjects_loaded is False
    assert elapsed_ms < 150.0, f"Cold get_subjects_overview_multi took {elapsed_ms:.2f} ms (>= 150 ms)"

    j_math_node = next(
        s for s in ov["stem_groups"]["junior_high"] if s["subject_id"] == "j_math"
    )
    assert j_math_node["total_kcs"] == 448
    assert len(j_math_node["modules"]) == 14


@pytest.mark.asyncio
async def test_subject_diagnosis_multi_concurrency_and_wal_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Case 5: get_subject_diagnosis_multi concurrent aggregation, initialize_practice memoization, and WAL cache invalidation."""
    assert rw._MULTI_READ_CACHE_TTL_S == 60.0
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    fresh_svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    ws_ids: list[str] = [""]
    for sid, label in (
        ("j_math", "Junior Math WS"),
        ("j_phys", "Junior Physics WS"),
        ("h_math", "High Math WS"),
        ("h_phys", "High Physics WS"),
    ):
        ws_ids.append(fresh_svc.ensure_subject_workspace(sid, label)["workspace_id"])

    for ws_id in ws_ids:
        with workspace_context(ws_id):
            SQLiteSessionStore()

    # Seed one j_math card in default workspace and one in j_math workspace
    with workspace_context(""):
        s0 = SQLiteSessionStore()
        await s0.ensure_notebook_session("sess_ws0", "JM 0")
        await s0.upsert_notebook_entries(
            "sess_ws0",
            [
                {
                    "question_id": "q_ws0_1",
                    "question": "Compute (-2)^3",
                    "question_type": "choice",
                    "options": {"A": "-8", "B": "8"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "j_math.u01.t01.s1",
                    "subject_id": "j_math",
                    "module_id": "j_math.u01",
                }
            ],
        )

    ws_jm = ws_ids[1]
    with workspace_context(ws_jm):
        s1 = SQLiteSessionStore()
        await s1.ensure_notebook_session("sess_ws1", "JM 1")
        await s1.upsert_notebook_entries(
            "sess_ws1",
            [
                {
                    "question_id": "q_ws1_1",
                    "question": "Compute | -5 |",
                    "question_type": "choice",
                    "options": {"A": "5", "B": "-5"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "j_math.u01.t02.s1",
                    "subject_id": "j_math",
                    "module_id": "j_math.u01",
                }
            ],
        )

    init_calls = 0
    orig_init = rw.initialize_practice

    def _spy_init(conn: sqlite3.Connection) -> None:
        nonlocal init_calls
        init_calls += 1
        return orig_init(conn)

    diag_calls = 0
    orig_diag = rw.get_subject_diagnosis

    def _spy_diag(*args, **kwargs):
        nonlocal diag_calls
        diag_calls += 1
        return orig_diag(*args, **kwargs)

    monkeypatch.setattr(rw, "initialize_practice", _spy_init)
    monkeypatch.setattr(rw, "get_subject_diagnosis", _spy_diag)
    rw._PRACTICE_INIT_CACHE.clear()
    rw.invalidate_review_workbench_cache()

    # 1. Cold concurrent diagnosis across 5 workspaces
    d_cold = await rw.get_subject_diagnosis_multi(subject_id="j_math", days=30, timezone="UTC")
    assert diag_calls == 5
    assert d_cold["kpis"]["covered_kcs"] >= 2
    init_after_cold = init_calls

    # 2. Warm read hits 60s WAL-checked cache (0 new get_subject_diagnosis / initialize_practice calls)
    d_warm = await rw.get_subject_diagnosis_multi(subject_id="j_math", days=30, timezone="UTC")
    assert diag_calls == 5
    assert init_calls == init_after_cold
    assert d_warm["kpis"] == d_cold["kpis"]

    # 3. Write new card -> WAL/mtime signature changes -> instant cache invalidation on next read
    with workspace_context(ws_jm):
        s1 = SQLiteSessionStore()
        await s1.upsert_notebook_entries(
            "sess_ws1",
            [
                {
                    "question_id": "q_ws1_2",
                    "question": "Compute 3 - 7",
                    "question_type": "choice",
                    "options": {"A": "-4", "B": "4"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "j_math.u01.t03.s1",
                    "subject_id": "j_math",
                    "module_id": "j_math.u01",
                }
            ],
        )

    d_after_write = await rw.get_subject_diagnosis_multi(
        subject_id="j_math", days=30, timezone="UTC"
    )
    assert diag_calls == 10
    assert d_after_write["kpis"]["covered_kcs"] >= 3


def test_subject_diagnosis_cold_without_preimported_atlas_loader(tmp_path: Path) -> None:
    """Case 5b: Cold get_subject_diagnosis('j_math') loads real STEM Atlas modules even when atlas.loader wasn't pre-imported."""
    import json
    import os
    import subprocess
    import sys

    dt_src = Path(__file__).resolve().parents[1]
    probe = """
import json, sys
from pathlib import Path
from deeptutor.services.practice import review_workbench as rw

assert "deeptutor.learning.atlas.loader" not in sys.modules
db_path = Path(r"{db_path}")
diag = rw.get_subject_diagnosis(db_path, subject_id="j_math", days=30, timezone="UTC")
print(json.dumps({{
    "subject_id": diag.get("subject_id"),
    "module_count": len(diag.get("modules") or []),
    "total_kcs": int((diag.get("kpis") or {{}}).get("total_kcs") or 0),
    "loader_imported": "deeptutor.learning.atlas.loader" in sys.modules,
}}))
""".format(db_path=str(tmp_path / "cold_diag.db"))

    env = dict(os.environ)
    env["DEEPTUTOR_HOME"] = str(tmp_path / "home")
    env["DEEPTUTOR_DATA_DIR"] = str(tmp_path / "data")
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(dt_src),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=True,
    )
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["subject_id"] == "j_math"
    assert payload["module_count"] > 0
    assert payload["total_kcs"] > 0
    assert payload["loader_imported"] is True
