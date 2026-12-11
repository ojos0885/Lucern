"""Unit & API contract tests for E2 Track T1: Session Director, 7-Day Calibrator,
328h Kaoyan Pacing + Exam ROI Injection, and 2-Miss Dual-Choice Intervention.
"""

from __future__ import annotations

import ast
from datetime import date, timedelta
import json
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.mastery import WeeklyPacingPlanResponse
from deeptutor.api.contracts.responses.session_director import (
    DirectorAdvanceResponse,
    DirectorCompressResponse,
    DirectorDailyPlanPayload,
    DirectorTodayResponse,
    DirectorWrapEarlyResponse,
    StepSubmitWithInterventionResponse,
)
from deeptutor.api.routers import mastery_path
from deeptutor.api.routers.learning import session_director as director_router
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.duration_calibrator import compute_duration_calibration, winsorize_ratio
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    ProblemStepSpec,
    RepetitionState,
    StepHintLevel,
    StepScaffoldProblemSpec,
)
from deeptutor.learning.pacing import (
    KAOYAN_7_STAGE_WEIGHTS,
    collect_weekly_telemetry,
    compute_kaoyan_7_stage_hours,
    inject_exam_roi_into_pacing,
    update_pacing_preferences_for_path,
)
from deeptutor.learning.session_director import (
    advance_director_item,
    build_director_launch_href,
    compress_director_session,
    ensure_session_director_schema,
    get_or_create_today_plan,
    inject_calc_warmup,
    select_synthesis_boss_problems,
    start_director_session,
    wrap_director_session_early,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime
from deeptutor.services.settings import interface_settings
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import read_database

SRC_ROOT = Path(__file__).resolve().parents[2]


def _seed_univ_path(
    store: LearningStore,
    *,
    path_id: str = "path_e2_calc",
    subject_id: str = "u_calc",
    days_to_exam: int | None = 30,
    kaoyan_track: str | None = "M1",
    teaching_strategy: str = "probe_first",
    now: float | None = None,
) -> LearningProgress:
    ref_today = date(2026, 12, 8)
    exam_date = (
        (ref_today + timedelta(days=days_to_exam)).isoformat()
        if days_to_exam is not None
        else None
    )
    reg = get_atlas_registry()
    kcs = reg.iter_subject_kcs(subject_id)[:4]
    kps = [
        KnowledgePoint(
            id=kc.atlas_kc_id,
            atlas_kc_id=kc.atlas_kc_id,
            subject_id=subject_id,
            module_id=kc.unit_id or kc.module_id,
            name=kc.name_zh,
            type=KnowledgeType.PROCEDURE,
            tier=kc.tier,
            est_minutes=max(5, int(kc.est_minutes or 8)),
        )
        for kc in kcs
    ]
    ts_now = float(now) if now is not None else time.time()
    rep_states = {}
    if kps:
        rep_states[kps[0].id] = RepetitionState(
            next_review_at=ts_now - 3600.0,
            stability=4.0,
            difficulty=0.4,
            review_count=2,
            last_review_at=ts_now - 5 * 86400.0,
        )
    progress = LearningProgress(
        book_id=path_id,
        name=f"E2-{subject_id}",
        atlas_subject_id=subject_id,
        desired_retention=0.88,
        modules=[
            LearningModule(
                id=kps[0].module_id if kps else f"{subject_id}.u01",
                name="核心单元",
                order=1,
                knowledge_points=kps,
            )
        ],
        learner_profile=LearnerProfile(
            study_goal="self_study",
            weekly_minutes_budget=210,
            study_days_per_week=5,
            target_exam_date=exam_date,
            kaoyan_track=kaoyan_track,  # type: ignore[arg-type]
            teaching_strategy=teaching_strategy,  # type: ignore[arg-type]
        ),
        repetition_states=rep_states,
    )
    store.save(progress)
    return progress


# ---------------------------------------------------------------------------
# 1. Headless Core AST Boundary & D-05 Schema Hygiene
# ---------------------------------------------------------------------------


def test_e2_t1_headless_core_boundary_and_d05_schema(tmp_path: Path) -> None:
    forbidden = {"fastapi", "starlette", "httpx", "aiohttp", "electron"}
    heavy_top = {"sympy", "mpmath", "pypdfium2", "jsonschema"}
    for rel in (
        "deeptutor/learning/models.py",
        "deeptutor/learning/duration_calibrator.py",
        "deeptutor/learning/session_director.py",
        "deeptutor/learning/pacing.py",
        "deeptutor/services/practice/step_scaffold_runtime.py",
    ):
        fpath = SRC_ROOT / rel
        src = fpath.read_text(encoding="utf-8")
        assert "sqlite3.connect(" not in src, f"Bare sqlite3.connect in {rel}"
        assert 'mode="ro"' not in src and "mode='ro'" not in src, f"mode='ro' in {rel}"
        tree = ast.parse(src, filename=str(fpath))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "deeptutor.api" and not alias.name.startswith("deeptutor.api.")
                    assert alias.name.split(".", 1)[0] not in forbidden
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module != "deeptutor.api" and not node.module.startswith("deeptutor.api.")
                assert node.module.split(".", 1)[0] not in forbidden
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".", 1)[0] not in heavy_top
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".", 1)[0] not in heavy_top

    store = LearningStore(tmp_path / "learning")
    ensure_session_director_schema(store.db_path)
    assert store.db_path.name == "mastery.sqlite3"
    with read_database(store.db_path) as conn:
        ver_row = conn.execute(
            "SELECT version FROM lucern_store_versions WHERE feature='session_director'"
        ).fetchone()
        assert ver_row is not None and int(ver_row[0]) == 1
        sess_cols = {r[1] for r in conn.execute("PRAGMA table_info(director_daily_sessions)").fetchall()}
        run_cols = {r[1] for r in conn.execute("PRAGMA table_info(director_item_runs)").fetchall()}
        assert {"user_id", "workspace_id", "stage_phase", "strategy", "status", "cram_only"} <= sess_cols
        assert {"user_id", "workspace_id", "item_kind", "quadrant", "actual_active_sec"} <= run_cols
        idx_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_director_runs_calib'"
        ).fetchone()
        assert idx_row is not None


# ---------------------------------------------------------------------------
# 2. LearnerProfile.active_exam_set_ids & is_empty()
# ---------------------------------------------------------------------------


def test_learner_profile_active_exam_set_ids_and_is_empty() -> None:
    empty_profile = LearnerProfile()
    assert empty_profile.active_exam_set_ids == []
    assert empty_profile.is_empty() is True

    with_set = LearnerProfile(active_exam_set_ids=["eps_abc123"])
    assert with_set.is_empty() is False


# ---------------------------------------------------------------------------
# 3. 7-Day Duration Calibrator (Winsorize + EMA + Bayesian Shrinkage)
# ---------------------------------------------------------------------------


def test_duration_calibrator_cold_start_winsorize_and_ema(tmp_path: Path) -> None:
    store = LearningStore(tmp_path / "learning")
    ensure_session_director_schema(store.db_path)
    now = 1_800_000_000.0

    # Zero samples -> exact (1.0, 0)
    ratio0, count0 = compute_duration_calibration(
        store.db_path, subject_id="u_calc", now=now
    )
    assert ratio0 == 1.0
    assert count0 == 0

    # Insert 3 runs: 2 valid within 7d (one winsorized high at 4.0 -> 2.5, one at 0.5),
    # 1 stale (8 days ago), 1 skipped -> only the 2 valid completed runs count.
    with open_sqlite(store.db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = [
            # run1: 5 min est, 1200 sec actual -> raw 4.0 -> winsorized 2.5
            ("r1", "d1", "i1", "local", "default", "p1", "u_calc", "u_calc.u01.t01.s1", "new_kc", "practice", "core_new", 0.5, 5, 5, 1200.0, "completed", now - 2 * 86400, now - 2 * 86400),
            # run2: 10 min est, 300 sec actual -> raw 0.5
            ("r2", "d1", "i2", "local", "default", "p1", "u_calc", "u_calc.u01.t02.s1", "new_kc", "practice", "core_new", 0.5, 10, 10, 300.0, "completed", now - 1 * 86400, now - 1 * 86400),
            # run3: stale 8d ago (excluded)
            ("r3", "d0", "i3", "local", "default", "p1", "u_calc", "u_calc.u01.t03.s1", "new_kc", "practice", "core_new", 0.5, 10, 10, 600.0, "completed", now - 8 * 86400, now - 8 * 86400),
            # run4: skipped (excluded)
            ("r4", "d1", "i4", "local", "default", "p1", "u_calc", "u_calc.u01.t03.s1", "new_kc", "practice", "core_new", 0.5, 10, 10, 600.0, "skipped", now - 1 * 86400, now - 1 * 86400),
        ]
        conn.executemany(
            """
            INSERT INTO director_item_runs (
                run_id, director_session_id, item_id, user_id, workspace_id,
                path_id, subject_id, kc_id, item_kind, stage, quadrant,
                roi_score, est_minutes, calibrated_minutes, actual_active_sec,
                outcome, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()

    ema = 0.35 * winsorize_ratio(300.0, 10) + 0.65 * winsorize_ratio(1200.0, 5)
    expected = round((2 * ema + 5.0) / (2 + 5.0), 4)
    ratio, count = compute_duration_calibration(store.db_path, subject_id="u_calc", now=now)
    assert count == 2
    assert ratio == pytest.approx(expected, abs=1e-4)


# ---------------------------------------------------------------------------
# 4. 3-Stage Morphing, D-08 Boss Track Filter & D-18 launch_href
# ---------------------------------------------------------------------------


def test_session_director_three_stage_morphing_and_d08_boss_filter(tmp_path: Path) -> None:
    store = LearningStore(tmp_path / "learning")
    ref_today = date(2026, 12, 8)
    now = 1_800_000_000.0

    # Stage 1: foundation_advance (> 21d)
    _seed_univ_path(store, path_id="p_found", days_to_exam=45, teaching_strategy="teach_first", now=now)
    p_found = get_or_create_today_plan("p_found", learning_store=store, today=ref_today, now=now)
    assert p_found is not None
    DirectorDailyPlanPayload.model_validate(p_found)
    assert p_found["stage_phase"] == "foundation_advance"
    assert p_found["cram_only"] is False
    assert p_found["strategy"] == "teach_first"
    for it in p_found["items"]:
        assert "/sessions/new" not in it["launch_href"]
        assert "/sessions/study" not in it["launch_href"]
        assert f"/learning/mastery/p_found/sessions?" in it["launch_href"]
        assert f"director={p_found['director_session_id']}" in it["launch_href"]
        assert f"item={it['item_id']}" in it["launch_href"]

    # Stage 2: synthesis_boss (8..21d)
    _seed_univ_path(store, path_id="p_boss", days_to_exam=14, kaoyan_track="M2", now=now)
    p_boss = get_or_create_today_plan("p_boss", learning_store=store, today=ref_today, now=now)
    assert p_boss is not None
    assert p_boss["stage_phase"] == "synthesis_boss"
    assert 0.80 <= p_boss["desired_retention"] <= 0.90
    assert any(it["item_kind"] == "boss_fusion" and it["boss_id"] for it in p_boss["items"])
    boss_item = next(it for it in p_boss["items"] if it["item_kind"] == "boss_fusion")
    assert f"&boss={boss_item['boss_id']}" in boss_item["launch_href"]

    # D-08 check: u_linalg (kaoyan_track=None) matches M2; u_prob (kaoyan_track=None) excluded for M2, included for M1
    linalg_m2 = select_synthesis_boss_problems("u_linalg", kaoyan_track="M2", limit=3)
    assert len(linalg_m2) >= 1
    prob_m2 = select_synthesis_boss_problems("u_prob", kaoyan_track="M2", limit=3)
    assert prob_m2 == []
    prob_m1 = select_synthesis_boss_problems("u_prob", kaoyan_track="M1", limit=3)
    assert len(prob_m1) >= 1

    # Stage 3: final_insulation (<= 7d)
    _seed_univ_path(store, path_id="p_final", days_to_exam=5, now=now)
    p_final = get_or_create_today_plan("p_final", learning_store=store, today=ref_today, now=now)
    assert p_final is not None
    assert p_final["stage_phase"] == "final_insulation"
    assert p_final["new_kc_quota"] == 0
    assert p_final["cram_only"] is True
    assert 0.80 <= p_final["desired_retention"] <= 0.90
    assert all(it["item_kind"] != "new_kc" for it in p_final["items"])


# ---------------------------------------------------------------------------
# 5. Start, Advance (0-LLM Recap), Compress (<20ms), Wrap-Early, Warmup Facade
# ---------------------------------------------------------------------------


def test_session_director_lifecycle_compress_perf_and_warmup(tmp_path: Path) -> None:
    store = LearningStore(tmp_path / "learning")
    ref_today = date(2026, 12, 8)
    now = 1_800_000_000.0
    _seed_univ_path(store, path_id="p_life", days_to_exam=40, now=now)

    # Inject calc warmup facade
    warmed = inject_calc_warmup(
        "p_life",
        levels=["u_calc.u01.t01.s1"],
        duration_minutes=10,
        focus_slip_codes=["sign_error"],
        learning_store=store,
        today=ref_today,
        now=now,
    )
    assert warmed["items"][0]["item_kind"] == "m0_warmup"
    dsid = warmed["director_session_id"]

    # Compress to 10 min -> O(N log N), compute_ms < 20ms, deferred + 2-4 day spread
    comp = compress_director_session(
        dsid,
        target_minutes=10,
        learning_store=store,
        today=ref_today,
        now=now,
    )
    DirectorCompressResponse.model_validate(comp)
    assert comp["compute_ms"] < 20.0
    assert 2 <= comp["rescheduled_spread_days"] <= 4
    assert comp["plan"]["status"] == "compressed"
    assert len(comp["kept_item_ids"]) >= 1

    # Fresh session for start -> advance -> wrap-early
    _seed_univ_path(store, path_id="p_wrap", days_to_exam=30, now=now)
    p2 = get_or_create_today_plan("p_wrap", learning_store=store, today=ref_today, now=now)
    assert p2 is not None
    dsid2 = p2["director_session_id"]
    started = start_director_session(dsid2, learning_store=store, now=now)
    assert started["status"] == "active"
    assert started["items"][0]["outcome"] == "in_progress"

    adv = advance_director_item(
        dsid2,
        item_id=started["items"][0]["item_id"],
        outcome="completed",
        actual_active_sec=240.0,
        learning_store=store,
        now=now,
    )
    DirectorAdvanceResponse.model_validate(adv)

    if not adv["session_completed"]:
        wrapped = wrap_director_session_early(
            dsid2,
            actual_active_sec=60.0,
            learning_store=store,
            now=now,
        )
        DirectorWrapEarlyResponse.model_validate(wrapped)
        assert wrapped["plan"]["status"] == "wrapped_early"
        assert wrapped["recap_30s"]["completed_count"] == 1
        assert wrapped["recap_30s"]["total_active_minutes"] >= 4.0
        assert wrapped["recap_30s"]["next_step_href"] == "/learning/mastery/p_wrap?view=schedule"
        assert "/schedule" not in wrapped["recap_30s"]["next_step_href"]


# ---------------------------------------------------------------------------
# 6. 328h Kaoyan Pacing, Unit Time Ratio Calibration, Exam ROI & Sync
# ---------------------------------------------------------------------------


def test_kaoyan_7_stage_weights_exam_roi_injection_and_unit_time_ratio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sum(KAOYAN_7_STAGE_WEIGHTS.values()) == pytest.approx(1.0, abs=1e-6)
    hours = compute_kaoyan_7_stage_hours(328.0)
    assert sum(hours.values()) == pytest.approx(328.0, abs=0.1)

    store = LearningStore(tmp_path / "learning")
    now = 1_800_000_000.0
    progress = _seed_univ_path(store, path_id="p_roi", days_to_exam=45, kaoyan_track="M1", now=now)

    # Telemetry defaults to 1.0 when 0 calibration samples
    tel0 = collect_weekly_telemetry(progress, now=now, learning_db_path=store.db_path)
    assert tel0.unit_time_ratio == 1.0

    # Exam ROI injection updates active_exam_set_ids and avoids /sessions/study
    roi_plan = inject_exam_roi_into_pacing(
        "p_roi",
        active_exam_set_ids=["eps_test_1"],
        target_exam_date="2026-12-28",
        learning_store=store,
        today=date(2026, 12, 8),
        now=now,
    )
    WeeklyPacingPlanResponse.model_validate(roi_plan)
    reloaded = store.load("p_roi")
    assert reloaded is not None and reloaded.learner_profile is not None
    assert reloaded.learner_profile.active_exam_set_ids == ["eps_test_1"]
    for day in roi_plan["days"]:
        for t in day["tasks"]:
            assert "/sessions/study" not in t["action_href"]
            assert "/sessions?" in t["action_href"]

    # Bidirectional sync call to scheduler.save_study_target(..., _sync_from_pacing=True)
    sync_calls: list[dict[str, object]] = []
    import deeptutor.services.practice.scheduler as sched_mod

    def _fake_save_study_target(*, exam_date=None, subject_id=None, _sync_from_pacing=False, **kw):
        sync_calls.append(
            {"exam_date": exam_date, "subject_id": subject_id, "_sync_from_pacing": _sync_from_pacing}
        )
        return {}

    monkeypatch.setattr(sched_mod, "save_study_target", _fake_save_study_target)
    update_pacing_preferences_for_path(
        "p_roi",
        {"target_exam_date": "2027-01-10"},
        learning_store=store,
        now=now,
    )
    assert sync_calls and sync_calls[0]["_sync_from_pacing"] is True
    assert sync_calls[0]["exam_date"] == "2027-01-10"


# ---------------------------------------------------------------------------
# 7. StepScaffoldRuntime 2-Miss Dual-Choice Intervention & Strict Lock
# ---------------------------------------------------------------------------


def test_step_scaffold_two_miss_dual_choice_and_strict_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LearningStore(tmp_path / "learning")
    _seed_univ_path(store, path_id="p_2miss", subject_id="u_calc", days_to_exam=30)

    spec = StepScaffoldProblemSpec(
        problem_id="prob_u_calc_2miss",
        atlas_kc_id="u_calc.u01.t01.s1",
        subject_id="u_calc",
        stem_zh="求分段函数在 $x=0$ 处的极限。",
        steps=[
            ProblemStepSpec(
                step_id="step_1",
                step_index=1,
                kc_id="u_calc.u01.t01.s1",
                prompt_zh="判断右极限数值。",
                action_zh="直接代入右侧表达式。",
                why_zh="分段点需分别考察左右极限。",
                answer_type="numeric",
                expected_answer="1",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="注意分界点")],
            )
        ],
        final_answer="1",
    )

    # Mock unlocked policy first
    monkeypatch.setattr(
        interface_settings,
        "get_guidance_policy",
        lambda: {"strict_lock_enabled": False, "strict_lock_has_pin": False},
    )
    rt = StepScaffoldRuntime(learning_store=store)
    sess = rt.start_session(
        path_id="p_2miss",
        atlas_kc_id="u_calc.u01.t01.s1",
        mode="L1",
        problem_spec=spec,
    )
    sid = sess["session_id"]

    # 1st miss -> no intervention_prompt
    r1 = rt.submit_step(session_id=sid, step_id="step_1", answer="99", path_id="p_2miss")
    assert r1["is_correct"] is False
    assert "intervention_prompt" not in r1

    # 2nd consecutive miss -> intervention_prompt unlocked
    r2 = rt.submit_step(session_id=sid, step_id="step_1", answer="88", path_id="p_2miss")
    StepSubmitWithInterventionResponse.model_validate(r2)
    ip = r2.get("intervention_prompt")
    assert ip is not None
    assert ip["consecutive_misses"] == 2
    assert ip["worked_demo_locked"] is False
    assert ip["requires_pin"] is False
    assert ip["mutates_verified_mastered"] is False
    assert ip["detour_available"] is True
    assert ip["detour_m0_pack_id"] == "m0.u_calc.01_piecewise_sgn_floor"
    assert ip["detour_kc_id"] is not None
    assert get_atlas_registry().get_kc_or_none(ip["detour_kc_id"]) is not None
    assert ip["options"][0]["id"] == "worked_demo" and ip["options"][0]["enabled"] is True

    # Enable strict lock -> 3rd consecutive miss must NOT auto-call reveal_worked_example / raise StrictLockActiveError
    monkeypatch.setattr(
        interface_settings,
        "get_guidance_policy",
        lambda: {"strict_lock_enabled": True, "strict_lock_has_pin": True},
    )
    r3 = rt.submit_step(session_id=sid, step_id="step_1", answer="77", path_id="p_2miss")
    ip_locked = r3["intervention_prompt"]
    assert ip_locked["worked_demo_locked"] is True
    assert ip_locked["requires_pin"] is True
    assert ip_locked["options"][0]["id"] == "worked_demo"
    assert ip_locked["options"][0]["enabled"] is False
    assert ip_locked["options"][0]["requires_pin"] is True


# ---------------------------------------------------------------------------
# 8. FastAPI Router Endpoints (6 Routes)
# ---------------------------------------------------------------------------


def test_session_director_and_roi_routers_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LearningStore(tmp_path / "learning")
    _seed_univ_path(store, path_id="p_api", subject_id="u_calc", days_to_exam=15, now=time.time())

    async def _no_active_turns(_session_id: str) -> list[dict]:
        return []

    monkeypatch.setattr(director_router, "LearningStore", lambda: LearningStore(tmp_path / "learning"))
    monkeypatch.setattr(mastery_path, "LearningStore", lambda: LearningStore(tmp_path / "learning"))
    monkeypatch.setattr(mastery_path, "_cancel_active_learning_turn", AsyncMock(return_value=None))
    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: SimpleNamespace(
            db_path=tmp_path / "sessions.sqlite3",
            list_active_turns=_no_active_turns,
        ),
    )

    app = FastAPI()
    app.include_router(director_router.router, prefix="/api/mastery-paths/director")
    app.include_router(mastery_path.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    resp_today = client.get("/api/mastery-paths/director/today", params={"path_id": "p_api"})
    assert resp_today.status_code == 200
    today_dto = DirectorTodayResponse.model_validate(resp_today.json())
    assert today_dto.has_plan is True and today_dto.plan is not None
    dsid = today_dto.plan.director_session_id
    first_item = today_dto.plan.items[0]

    resp_start = client.post(f"/api/mastery-paths/director/sessions/{dsid}/start", json={})
    assert resp_start.status_code == 200
    DirectorDailyPlanPayload.model_validate(resp_start.json())

    resp_comp = client.post(
        f"/api/mastery-paths/director/sessions/{dsid}/compress",
        json={"target_minutes": 10, "language": "zh"},
    )
    assert resp_comp.status_code == 200
    DirectorCompressResponse.model_validate(resp_comp.json())

    resp_adv = client.post(
        f"/api/mastery-paths/director/sessions/{dsid}/advance",
        json={"item_id": first_item.item_id, "outcome": "completed", "actual_active_sec": 180.0},
    )
    assert resp_adv.status_code == 200
    DirectorAdvanceResponse.model_validate(resp_adv.json())

    resp_wrap = client.post(
        f"/api/mastery-paths/director/sessions/{dsid}/wrap-early",
        json={"actual_active_sec": 30.0, "language": "zh"},
    )
    assert resp_wrap.status_code == 200
    wrap_dto = DirectorWrapEarlyResponse.model_validate(resp_wrap.json())
    assert wrap_dto.recap_30s.next_step_href == "/learning/mastery/p_api?view=schedule"
    assert "/schedule" not in wrap_dto.recap_30s.next_step_href

    resp_roi = client.post(
        "/api/mastery-paths/topics/p_api/pacing/inject-exam-roi",
        json={"active_exam_set_ids": ["eps_api_1"]},
    )
    assert resp_roi.status_code == 200
    WeeklyPacingPlanResponse.model_validate(resp_roi.json())

    # Unknown path returns has_plan=False gracefully
    resp_missing = client.get("/api/mastery-paths/director/today", params={"path_id": "nonexistent_p"})
    assert resp_missing.status_code == 200
    assert resp_missing.json()["has_plan"] is False
