"""Tests for Kaoyan M1/M2/M3 track pruning, AntiBurnout budget scaling, detour guards & routes."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
import time
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.mastery import WeeklyPacingPlanResponse
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.mastery import _check_detour_eligibility
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    PlacementTestOut,
    QuizAttempt,
    RepetitionState,
    TopicMetadata,
    WeeklyTelemetry,
)
from deeptutor.learning.pacing import (
    DueReviewCard,
    KstFrontierState,
    WeeklyPacingPlanner,
    curriculum_plan_for_subject,
    update_pacing_preferences_for_path,
)
from deeptutor.learning.policy import (
    due_reviews,
    is_kp_folded,
    is_kp_kaoyan_pruned,
    map_summary,
    next_objective,
)
from deeptutor.learning.scheduler import FSRSScheduler
from deeptutor.learning.service import LearningService, push_detour_frame
from deeptutor.learning.storage import LearningStore
from deeptutor.services.path_service import PathService
from deeptutor.services.practice.misconceptions import get_misconception_meta
from deeptutor.services.practice.review_workbench import launch_prereq_detour
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

_FORBIDDEN_INTERNAL_CODES_RE = re.compile(
    r"\b(?:M1|M2|M3|kaoyan_track|u_calc|u_linalg|u_prob|univ_stem|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2)\b"
)


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services.workspace import service as ws_service_mod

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

    db_path = data_root / "sessions.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    sqlite_store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: sqlite_store)
    monkeypatch.setattr(
        "deeptutor.services.session.sqlite_store.get_sqlite_session_store", lambda: sqlite_store
    )
    return db_path


def _seed_univ_path(
    store: LearningStore,
    *,
    path_id: str,
    subject_id: str,
    kc_ids: list[str],
    module_id: str = "u09",
    module_name: str = "多元微积分",
) -> LearningProgress:
    reg = get_atlas_registry()
    kps: list[KnowledgePoint] = []
    for kid in kc_ids:
        spec = reg.get_kc(kid)
        kps.append(
            KnowledgePoint(
                id=spec.atlas_kc_id,
                name=spec.name_zh,
                type=KnowledgeType(spec.kp_type),
                module_id=module_id,
                atlas_kc_id=spec.atlas_kc_id,
                subject_id=spec.subject_id,
                tier=spec.tier,
                kaoyan_tracks=list(spec.kaoyan_tracks),
                atlas_prerequisite_ids=list(spec.prerequisite_ids),
            )
        )
    progress = LearningProgress(
        book_id=path_id,
        name=f"{subject_id} 测试路径",
        atlas_subject_id=subject_id,
        modules=[
            LearningModule(
                id=module_id,
                name=module_name,
                order=1,
                knowledge_points=kps,
            )
        ],
        knowledge_types={kp.id: kp.type for kp in kps},
    )
    store.save(progress)
    store.put_topic(TopicMetadata(path_id=path_id, goal="考研数学备考"), [])
    loaded = store.load(path_id)
    assert loaded is not None
    return loaded


@pytest.mark.parametrize(
    ("subject_id", "track", "expected_active", "expected_pruned"),
    [
        ("u_calc", "all", 469, 0),
        ("u_calc", None, 469, 0),
        ("u_calc", "M1", 457, 12),
        ("u_calc", "M2", 312, 157),
        ("u_calc", "M3", 307, 162),
        ("u_linalg", "all", 356, 0),
        ("u_linalg", None, 356, 0),
        ("u_linalg", "M1", 310, 46),
        ("u_linalg", "M2", 300, 56),
        ("u_linalg", "M3", 300, 56),
        ("u_prob", "all", 375, 0),
        ("u_prob", None, 375, 0),
        ("u_prob", "M1", 313, 62),
        ("u_prob", "M3", 260, 115),
    ],
)
def test_kaoyan_track_pruning_counts_and_zero_broken_chains(
    subject_id: str,
    track: str | None,
    expected_active: int,
    expected_pruned: int,
) -> None:
    reg = get_atlas_registry()
    plan_v2 = curriculum_plan_for_subject(subject_id, registry=reg)
    profile = LearnerProfile(
        study_goal="self_study",
        weekly_minutes_budget=300,
        study_days_per_week=5,
        kaoyan_track=track,  # type: ignore[arg-type]
    )
    weekly = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        profile,
        KstFrontierState(),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(),
        today=date(2026, 12, 3),
        registry=reg,
    )
    expected_norm_track = "all" if track in (None, "all") else track
    assert weekly.kaoyan_track == expected_norm_track
    assert weekly.kaoyan_track_active_count == expected_active
    assert weekly.kaoyan_track_pruned_count == expected_pruned
    assert len(weekly.kaoyan_pruned_kc_ids) == expected_pruned

    pruned_set = set(weekly.kaoyan_pruned_kc_ids)
    assert pruned_set.isdisjoint(weekly.deferred_c_tier_kcs)
    for slot in weekly.days:
        assert pruned_set.isdisjoint(slot.new_lesson_kcs)
        assert pruned_set.isdisjoint(slot.m0_patch_kcs)
        assert pruned_set.isdisjoint(slot.interleave_review_kcs)
        assert pruned_set.isdisjoint(slot.delayed_recall_kcs)

    # Zero broken intra-subject prerequisite chains across the active subgraph
    subject_kcs = reg.iter_subject_kcs(subject_id)
    active_ids = {kc.atlas_kc_id for kc in subject_kcs if kc.atlas_kc_id not in pruned_set}
    assert len(active_ids) == expected_active
    for kid in active_ids:
        spec = reg.get_kc(kid)
        for pid in spec.prerequisite_ids:
            p_spec = reg.get_kc_or_none(pid)
            if p_spec is not None and p_spec.subject_id == subject_id:
                assert pid in active_ids, f"Broken intra-subject chain: {kid} -> {pid}"

    if expected_norm_track in {"M1", "M2", "M3"}:
        assert weekly.kaoyan_track_notice_zh
        assert weekly.kaoyan_track_notice_en
        assert not _FORBIDDEN_INTERNAL_CODES_RE.search(weekly.kaoyan_track_notice_zh)
        assert not _FORBIDDEN_INTERNAL_CODES_RE.search(weekly.kaoyan_track_notice_en)
    else:
        assert weekly.kaoyan_track_notice_zh == ""
        assert weekly.kaoyan_track_notice_en == ""


def test_kaoyan_u_prob_math_ii_warm_bilingual_notice_and_empty_schedule() -> None:
    reg = get_atlas_registry()
    plan_v2 = curriculum_plan_for_subject("u_prob", registry=reg)
    now = 1_800_000_000.0
    due_card = DueReviewCard(
        card_id="prob_1",
        kc_id="u_prob.u01.t01.s1",
        mastery_tier="practiced_assisted",
        review_count=2,
        last_review_at=now - 6 * 86400.0,
        stability=4.0,
    )
    weekly = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="exam_sprint", weekly_minutes_budget=300, kaoyan_track="M2"),
        KstFrontierState(
            m0_foundation_gaps=["h_math.u01.t01.s1"],
            outer_fringe=["u_prob.u01.t01.s1"],
        ),
        fsrs_due_pool=[due_card],
        weekly_telemetry=WeeklyTelemetry(),
        now=now,
        registry=reg,
    )
    assert weekly.kaoyan_track == "M2"
    assert weekly.kaoyan_track_active_count == 0
    assert weekly.kaoyan_track_pruned_count == 375
    assert len(weekly.kaoyan_pruned_kc_ids) == 375
    assert (
        weekly.kaoyan_track_notice_zh
        == "考研数学二不考概率论与数理统计，建议切回高等数学或线性代数专注提分"
    )
    assert "Probability" in weekly.kaoyan_track_notice_en
    assert not _FORBIDDEN_INTERNAL_CODES_RE.search(weekly.kaoyan_track_notice_zh)
    assert not _FORBIDDEN_INTERNAL_CODES_RE.search(weekly.kaoyan_track_notice_en)
    assert weekly.deferred_c_tier_kcs == []
    for slot in weekly.days:
        assert slot.new_lesson_kcs == []
        assert slot.m0_patch_kcs == []
        assert slot.interleave_review_kcs == []
        assert slot.delayed_recall_kcs == []


@pytest.mark.parametrize(
    "subject_id",
    ["j_math", "j_phys", "j_chem", "h_math", "h_phys", "h_chem", "h_bio"],
)
def test_kaoyan_track_k12_noop_safety(subject_id: str, tmp_path: Path) -> None:
    reg = get_atlas_registry()
    plan_v2 = curriculum_plan_for_subject(subject_id, registry=reg)
    weekly = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="self_study", weekly_minutes_budget=200, kaoyan_track="M2"),
        KstFrontierState(),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(),
        today=date(2026, 12, 3),
        registry=reg,
    )
    assert weekly.kaoyan_track is None
    assert weekly.kaoyan_track_active_count is None
    assert weekly.kaoyan_track_pruned_count is None
    assert weekly.kaoyan_pruned_kc_ids == []
    assert weekly.kaoyan_track_notice_zh == ""
    assert weekly.kaoyan_track_notice_en == ""
    assert any(slot.new_lesson_kcs for slot in weekly.days)

    first_a = next(kc for kc in reg.iter_subject_kcs(subject_id) if kc.tier == "A")
    store = LearningStore(tmp_path / f"k12_{subject_id}")
    progress = _seed_univ_path(
        store,
        path_id=f"path_{subject_id}",
        subject_id=subject_id,
        kc_ids=[first_a.atlas_kc_id],
        module_id=first_a.unit_id or "u01",
    )
    progress.learner_profile = LearnerProfile(kaoyan_track="M2")
    store.save(progress)
    assert is_kp_kaoyan_pruned(progress, first_a.atlas_kc_id, registry=reg) is False
    assert is_kp_folded(progress, first_a.atlas_kc_id) is False

    resp = update_pacing_preferences_for_path(
        f"path_{subject_id}",
        {"kaoyan_track": "M2", "weekly_minutes_budget": 240},
        learning_store=store,
        registry=reg,
    )
    assert resp["kaoyan_track"] is None
    assert resp["kaoyan_pruned_kc_ids"] == []
    reloaded = store.load(f"path_{subject_id}")
    assert reloaded is not None
    assert reloaded.learner_profile is not None
    assert reloaded.learner_profile.kaoyan_track is None


def test_kaoyan_track_switch_preserves_earned_progress_and_outline_kps(tmp_path: Path) -> None:
    store = LearningStore(tmp_path / "learning_switch")
    now = time.time()
    sched = FSRSScheduler()
    # u08.t01.s1 is M1-only; u09.t01.s1 & u09.t02.s1 are in M1/M2/M3.
    prog = _seed_univ_path(
        store,
        path_id="path_ucalc_switch",
        subject_id="u_calc",
        kc_ids=["u_calc.u08.t01.s1", "u_calc.u09.t01.s1", "u_calc.u09.t02.s1"],
    )
    st_u08 = sched.get_initial_state(KnowledgeType.PROCEDURE, now=now - 5000)
    st_u08.next_review_at = now - 60
    st_u09 = sched.get_initial_state(KnowledgeType.PROCEDURE, now=now - 5000)
    st_u09.next_review_at = now - 30

    prog.mastery_levels["u_calc.u08.t01.s1"] = 0.95
    prog.mastery_levels["u_calc.u09.t01.s1"] = 0.96
    prog.qualitative_mastery["u_calc.u09.t01.s1"] = True
    prog.quiz_attempts = [
        QuizAttempt(
            question_id="q1",
            knowledge_point_id="u_calc.u08.t01.s1",
            module_id="u09",
            is_correct=True,
        ),
        QuizAttempt(
            question_id="q2",
            knowledge_point_id="u_calc.u09.t01.s1",
            module_id="u09",
            is_correct=True,
        ),
    ]
    prog.placement_test_outs["u_calc.u08.t01.s1"] = PlacementTestOut(
        mode="probed_direct", posterior=0.95, template_quality="dedicated_verified"
    )
    prog.repetition_states = {
        "u_calc.u08.t01.s1": st_u08,
        "u_calc.u09.t01.s1": st_u09,
    }
    prog.review_queue = sched.build_review_queue(prog)
    store.save(prog)

    # 1. Switch all -> M2
    update_pacing_preferences_for_path(
        "path_ucalc_switch",
        {"kaoyan_track": "M2"},
        learning_store=store,
        now=now,
    )
    p_m2 = store.load("path_ucalc_switch")
    assert p_m2 is not None
    assert p_m2.learner_profile is not None
    assert p_m2.learner_profile.kaoyan_track == "M2"
    assert p_m2.folded_kc_ids == []  # non-destructive: never mutates folded_kc_ids
    assert p_m2.mastery_levels["u_calc.u08.t01.s1"] == pytest.approx(0.95)
    assert "u_calc.u08.t01.s1" in p_m2.repetition_states
    assert len(p_m2.quiz_attempts) == 2

    assert is_kp_folded(p_m2, "u_calc.u08.t01.s1") is True
    assert [t.knowledge_point_id for t in p_m2.review_queue] == ["u_calc.u09.t01.s1"]
    assert [t.knowledge_point_id for t in due_reviews(p_m2, now=now)] == ["u_calc.u09.t01.s1"]

    # map_summary retains pruned KP in modules[*].knowledge_points for StudyOutline disclosure
    # while excluding it from counts & module mastered/total.
    summary_m2 = map_summary(p_m2, now=now)
    assert summary_m2["counts"]["total"] == 2
    assert summary_m2["counts"]["mastered"] == 1
    assert summary_m2["modules"][0]["total"] == 2
    assert summary_m2["modules"][0]["mastered"] == 1
    kp_rows = {kp["id"]: kp for kp in summary_m2["modules"][0]["knowledge_points"]}
    assert set(kp_rows) == {"u_calc.u08.t01.s1", "u_calc.u09.t01.s1", "u_calc.u09.t02.s1"}
    assert kp_rows["u_calc.u08.t01.s1"].get("kaoyan_pruned") is True
    assert "kaoyan_pruned" not in kp_rows["u_calc.u09.t01.s1"]

    # Unrelated preference update (omitting kaoyan_track or passing None) preserves M2
    update_pacing_preferences_for_path(
        "path_ucalc_switch",
        {"weekly_minutes_budget": 240, "kaoyan_track": None},
        learning_store=store,
        now=now,
    )
    p_still_m2 = store.load("path_ucalc_switch")
    assert p_still_m2 is not None and p_still_m2.learner_profile is not None
    assert p_still_m2.learner_profile.kaoyan_track == "M2"
    assert p_still_m2.learner_profile.weekly_minutes_budget == 240

    # 2. Switch M2 -> M1: u08.t01.s1 is restored seamlessly
    update_pacing_preferences_for_path(
        "path_ucalc_switch",
        {"kaoyan_track": "M1"},
        learning_store=store,
        now=now,
    )
    p_m1 = store.load("path_ucalc_switch")
    assert p_m1 is not None
    assert is_kp_folded(p_m1, "u_calc.u08.t01.s1") is False
    assert {t.knowledge_point_id for t in p_m1.review_queue} == {
        "u_calc.u08.t01.s1",
        "u_calc.u09.t01.s1",
    }
    summary_m1 = map_summary(p_m1, now=now)
    assert summary_m1["counts"]["total"] == 3
    assert summary_m1["counts"]["mastered"] == 2

    # 3. Switch M1 -> all
    update_pacing_preferences_for_path(
        "path_ucalc_switch",
        {"kaoyan_track": "all"},
        learning_store=store,
        now=now,
    )
    p_all = store.load("path_ucalc_switch")
    assert p_all is not None and p_all.learner_profile is not None
    assert p_all.learner_profile.kaoyan_track == "all"
    assert p_all.learner_profile.is_empty() is False  # weekly_minutes_budget != 180
    assert map_summary(p_all, now=now)["counts"]["total"] == 3


def test_anti_burnout_rescheduler_scales_hour_budget_to_active_track() -> None:
    reg = get_atlas_registry()
    plan_v2 = curriculum_plan_for_subject("u_calc", registry=reg)
    # 14 weeks * 3.5h/week = 49.0h budget:
    # - full u_calc has ~54h+ A/B remaining -> triggers C-tier compression
    # - M2 trims 157 KCs (~19h) -> drops below 49h -> no C-tier compression needed!
    weekly_all = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="self_study", weekly_minutes_budget=210, kaoyan_track="all"),
        KstFrontierState(),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(),
        weeks_to_exam=14.0,
        registry=reg,
    )
    weekly_m2 = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="self_study", weekly_minutes_budget=210, kaoyan_track="M2"),
        KstFrontierState(),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(),
        weeks_to_exam=14.0,
        registry=reg,
    )
    assert len(weekly_all.deferred_c_tier_kcs) > 0
    assert weekly_m2.deferred_c_tier_kcs == []

    # Under exam_sprint on M2, deferred_c_tier_kcs still excludes Kaoyan-pruned KCs
    weekly_m2_sprint = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="exam_sprint", weekly_minutes_budget=210, kaoyan_track="M2"),
        KstFrontierState(),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(),
        registry=reg,
    )
    assert len(weekly_m2_sprint.deferred_c_tier_kcs) > 0
    assert set(weekly_m2_sprint.deferred_c_tier_kcs).isdisjoint(
        set(weekly_m2_sprint.kaoyan_pruned_kc_ids)
    )


def test_kaoyan_prereq_detour_guard_blocks_pruned_node_and_surfaces_bridge_zh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_isolated_env(tmp_path, monkeypatch)
    store = LearningStore()
    prog = _seed_univ_path(
        store,
        path_id="path_detour_m2",
        subject_id="u_calc",
        kc_ids=["u_calc.u01.t01.s1", "u_calc.u08.t01.s1", "u_calc.u09.t01.s1"],
    )
    prog.active_unfolded_tiers = ["A", "B", "C"]
    prog.learner_profile = LearnerProfile(kaoyan_track="M2")
    store.save(prog)

    # Pruned target (direct v2 and legacy v1 alias) blocked with folded_tier_blocked
    assert _check_detour_eligibility(
        prog, "u_calc.u08.t01.s1", parent_kp_id="u_calc.u09.t01.s1"
    ) == (False, "folded_tier_blocked")
    assert _check_detour_eligibility(
        prog, "u_calc.m8.k5", parent_kp_id="u_calc.u09.t01.s1"
    ) == (False, "folded_tier_blocked")
    assert (
        push_detour_frame(
            prog,
            parent_kp_id="u_calc.u09.t01.s1",
            target_atlas_kc_id="u_calc.u08.t01.s1",
            trigger_misconception_code="uc_domain_comp_inv_miss",
        )
        is None
    )

    # review_workbench.launch_prereq_detour blocks pruned target with zero side effects
    wb_res = launch_prereq_detour(
        subject_id="u_calc",
        prereq_kc_id="u_calc.u08.t01.s1",
        weak_kc_id="u_calc.u09.t01.s1",
        trigger_misconception_code="uc_domain_comp_inv_miss",
        path_id="path_detour_m2",
        parent_kp_id="u_calc.u09.t01.s1",
    )
    assert wb_res["launched"] is False
    assert wb_res["status"] == "folded_tier_blocked"

    # Cross-subject K-12 M0 prerequisite remains eligible under M2
    assert _check_detour_eligibility(
        prog, "h_math.u02.t02.s2", parent_kp_id="u_calc.u01.t01.s1"
    ) == (True, "")

    # 2 consecutive misses with pruned prerequisite_atlas_id keep detour_stack empty and
    # fall back inline to MISCONCEPTION_TAXONOMY["uc_domain_comp_inv_miss"]["bridge_zh"].
    svc = LearningService(store)
    expected_bridge = str(
        (get_misconception_meta("uc_domain_comp_inv_miss") or {}).get("bridge_zh") or ""
    ).strip()
    assert expected_bridge
    for q_idx in (1, 2):
        svc._apply_grade(
            prog,
            question_id=f"q_miss_{q_idx}",
            knowledge_point_id="u_calc.u09.t01.s1",
            module_id="u09",
            user_answer="wrong",
            expected_answer="right",
            question_type="short",
            verdict={
                "result": "incorrect",
                "misconception_code": "uc_domain_comp_inv_miss",
                "prerequisite_atlas_id": "u_calc.u08.t01.s1",
            },
        )
    assert prog.detour_stack == []
    assert prog.stage_failure_notes.get("u_calc.u09.t01.s1") == expected_bridge
    assert prog.learning_evidence[-1].feedback == expected_bridge

    # Switching to M1 makes u08.t01.s1 eligible again
    prog.learner_profile.kaoyan_track = "M1"
    assert _check_detour_eligibility(
        prog, "u_calc.u08.t01.s1", parent_kp_id="u_calc.u09.t01.s1"
    ) == (True, "")


def test_kaoyan_mastery_path_router_pacing_and_profile_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import mastery_path

    _setup_isolated_env(tmp_path, monkeypatch)
    monkeypatch.setattr(mastery_path, "_cancel_active_learning_turn", AsyncMock(return_value=None))

    store = LearningStore()
    _seed_univ_path(
        store,
        path_id="path_ucalc_api",
        subject_id="u_calc",
        kc_ids=["u_calc.u08.t01.s1", "u_calc.u09.t01.s1"],
    )
    _seed_univ_path(
        store,
        path_id="path_uprob_api",
        subject_id="u_prob",
        kc_ids=["u_prob.u01.t01.s1"],
        module_id="u01",
        module_name="随机事件与概率",
    )

    app = FastAPI()
    app.include_router(mastery_path.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    # 1. GET weekly-plan on u_calc defaults to "all"
    res_get = client.get("/api/mastery-paths/topics/path_ucalc_api/weekly-plan")
    assert res_get.status_code == 200, res_get.text
    dto_get = WeeklyPacingPlanResponse.model_validate(res_get.json())
    assert dto_get.kaoyan_track == "all"
    assert dto_get.kaoyan_track_active_count == 469
    assert dto_get.kaoyan_track_pruned_count == 0

    # 2. PUT pacing-preferences sets M2
    res_put_m2 = client.put(
        "/api/mastery-paths/topics/path_ucalc_api/pacing-preferences",
        json={"kaoyan_track": "M2", "weekly_minutes_budget": 300},
    )
    assert res_put_m2.status_code == 200, res_put_m2.text
    dto_m2 = WeeklyPacingPlanResponse.model_validate(res_put_m2.json())
    assert dto_m2.kaoyan_track == "M2"
    assert dto_m2.kaoyan_track_active_count == 312
    assert dto_m2.kaoyan_track_pruned_count == 157
    assert len(dto_m2.kaoyan_pruned_kc_ids) == 157

    # 3. Unrelated PUT omitting kaoyan_track preserves M2
    res_put_budget = client.put(
        "/api/mastery-paths/topics/path_ucalc_api/pacing-preferences",
        json={"weekly_minutes_budget": 360},
    )
    assert res_put_budget.status_code == 200, res_put_budget.text
    dto_budget = WeeklyPacingPlanResponse.model_validate(res_put_budget.json())
    assert dto_budget.kaoyan_track == "M2"
    assert dto_budget.weekly_minutes_budget == 360

    # 4. GET topic exposes persisted learner_profile.kaoyan_track & StudyOutline map seam
    res_topic = client.get("/api/mastery-paths/topics/path_ucalc_api")
    assert res_topic.status_code == 200, res_topic.text
    topic_body = res_topic.json()
    assert topic_body["learner_profile"]["kaoyan_track"] == "M2"
    assert topic_body["next"]["knowledge_point_id"] == "u_calc.u09.t01.s1"

    # 5. PUT learner-profile updates kaoyan_track -> M3
    res_profile = client.put(
        "/api/mastery-paths/topics/path_ucalc_api/learner-profile",
        json={"kaoyan_track": "M3"},
    )
    assert res_profile.status_code == 200, res_profile.text
    assert res_profile.json()["learner_profile"]["kaoyan_track"] == "M3"

    # 6. u_prob + M2 returns warm notice & 0 active KCs
    res_uprob = client.put(
        "/api/mastery-paths/topics/path_uprob_api/pacing-preferences",
        json={"kaoyan_track": "M2"},
    )
    assert res_uprob.status_code == 200, res_uprob.text
    dto_uprob = WeeklyPacingPlanResponse.model_validate(res_uprob.json())
    assert dto_uprob.kaoyan_track == "M2"
    assert dto_uprob.kaoyan_track_active_count == 0
    assert dto_uprob.kaoyan_track_pruned_count == 375
    assert (
        dto_uprob.kaoyan_track_notice_zh
        == "考研数学二不考概率论与数理统计，建议切回高等数学或线性代数专注提分"
    )

    # 7. Validation: invalid track & extra forbid
    res_bad_track = client.put(
        "/api/mastery-paths/topics/path_ucalc_api/pacing-preferences",
        json={"kaoyan_track": "M4"},
    )
    assert res_bad_track.status_code == 422

    res_bad_extra = client.put(
        "/api/mastery-paths/topics/path_ucalc_api/pacing-preferences",
        json={"kaoyan_track": "M1", "unexpected_key": True},
    )
    assert res_bad_extra.status_code == 422
