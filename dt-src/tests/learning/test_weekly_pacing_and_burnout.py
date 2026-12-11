"""Tests for 3-tier weekly pacing, anti-burnout rescheduling & FSRS-6 allocation."""

from __future__ import annotations

from datetime import date
import json
import math
from pathlib import Path
import time

import pytest

from deeptutor.api.contracts.responses.mastery import (
    PacingPreferencesUpdateRequest,
    WeeklyPacingPlanResponse,
)
from deeptutor.learning.atlas.loader import AtlasKcSpec, AtlasRegistry, SubjectSpec, get_atlas_registry
from deeptutor.learning.models import (
    AtlasTopicV2,
    AtlasUnitV2,
    CurriculumPlanV2,
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    RepetitionState,
    WeeklyTelemetry,
)
from deeptutor.learning.pacing import (
    GRADE_BAND_CONFIG,
    STUDY_GOAL_WEIGHTS,
    AntiBurnoutRescheduler,
    DailyBudgetAllocator,
    DueReviewCard,
    KstFrontierState,
    WeeklyPacingPlanner,
    curriculum_plan_for_subject,
    get_weekly_pacing_plan_for_path,
    update_pacing_preferences_for_path,
    validate_zero_tier_c_deadlock,
)
from deeptutor.learning.policy import next_objective
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.scheduler import compute_card_retrievability


def _sample_v2_plan(
    *,
    subject_id: str = "j_chem",
    grade_band: str = "junior_high",
) -> CurriculumPlanV2:
    return CurriculumPlanV2(
        subject_id=subject_id,
        discipline_family="chemistry" if "chem" in subject_id else "math",
        grade_band=grade_band,
        units=[
            AtlasUnitV2(
                unit_id=f"{subject_id}.u01",
                module_id="u01",
                order=1,
                name_zh="物质变化与实验",
                kc_tiers={
                    "A": [f"{subject_id}.u01.t01.s1", f"{subject_id}.u01.t01.s2"],
                    "B": [f"{subject_id}.u01.t02.s1"],
                    "C": [f"{subject_id}.u01.t03.s1"],
                },
                recommended_hours=3.0,
                topics=[
                    AtlasTopicV2(
                        topic_id=f"{subject_id}.u01.t01",
                        unit_id=f"{subject_id}.u01",
                        title_zh="变化与性质",
                        est_minutes=12,
                        sub_kc_ids=[f"{subject_id}.u01.t01.s1", f"{subject_id}.u01.t01.s2"],
                    )
                ],
            ),
            AtlasUnitV2(
                unit_id=f"{subject_id}.u02",
                module_id="u02",
                order=2,
                name_zh="质量守恒与方程式",
                kc_tiers={
                    "A": [f"{subject_id}.u02.t01.s1", f"{subject_id}.u02.t01.s2"],
                    "B": [],
                    "C": [f"{subject_id}.u02.t02.s1"],
                },
                recommended_hours=4.0,
            ),
        ],
    )


@pytest.mark.parametrize(
    ("goal", "expected_weights"),
    [
        ("sync_class", (0.55, 0.25, 0.20, 0.25)),
        ("self_study", (0.60, 0.25, 0.15, 0.20)),
        ("remediate_gaps", (0.45, 0.40, 0.15, 0.40)),
        ("exam_sprint", (0.35, 0.45, 0.20, 0.20)),
    ],
)
def test_four_study_goals_weights_and_floor_bucket_splits(
    goal: str,
    expected_weights: tuple[float, float, float, float],
) -> None:
    assert STUDY_GOAL_WEIGHTS[goal] == expected_weights  # type: ignore[index]
    plan_v2 = _sample_v2_plan()
    profile = LearnerProfile(
        study_goal=goal,  # type: ignore[arg-type]
        weekly_minutes_budget=200,
        study_days_per_week=5,
        current_school_unit_id="j_chem.u02",
    )
    planner = WeeklyPacingPlanner()
    weekly = planner.build_weekly_plan(
        plan_v2,
        profile,
        KstFrontierState(m0_foundation_gaps=["j_math.u01.t01.s1"]),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(days_inactive=0, unit_time_ratio=1.0, overdue_count=0),
        today=date(2026, 12, 1),
    )
    assert weekly.daily_budget_minutes == 40
    assert len(weekly.days) == 5
    w_new, w_inter, _, _ = expected_weights
    b_new = int(40 * w_new)
    b_inter = int(40 * w_inter)
    b_delay = 40 - b_new - b_inter
    assert weekly.days[0].buckets == {
        "new_min": b_new,
        "interleave_min": b_inter,
        "delayed_min": b_delay,
    }
    if goal == "exam_sprint":
        assert "j_chem.u01.t03.s1" in weekly.deferred_c_tier_kcs
        assert "j_chem.u02.t02.s1" in weekly.deferred_c_tier_kcs
    if goal == "sync_class":
        # sync_class prioritizes school unit u02 first
        assert weekly.days[0].new_lesson_kcs[0].startswith("j_chem.u02")


@pytest.mark.parametrize(
    ("grade_band", "expected_t_bar"),
    [
        ("junior_high", 1.8),
        ("high_school", 2.5),
        ("university", 3.5),
    ],
)
def test_three_grade_bands_and_overdue_cap_eliminates_99_plus(
    grade_band: str,
    expected_t_bar: float,
) -> None:
    spec = GRADE_BAND_CONFIG[grade_band]  # type: ignore[index]
    assert spec.t_bar == expected_t_bar

    daily_budget = 30
    w_new, w_inter, w_delay, _ = STUDY_GOAL_WEIGHTS["self_study"]
    b_new, b_inter, b_delay = DailyBudgetAllocator.split_daily_buckets(daily_budget, w_new, w_inter)
    expected_c_due = max(3, math.floor((b_inter + b_delay) / expected_t_bar))
    assert (
        DailyBudgetAllocator.compute_overdue_cap(
            daily_budget, w_inter, w_delay, grade_band=grade_band, w_new=w_new
        )
        == expected_c_due
    )

    now = 1_800_000_000.0
    overdue_120 = [
        DueReviewCard(
            card_id=f"c_{i}",
            kc_id=f"j_math.u{(i % 4) + 1:02d}.t01.s{(i % 3) + 1}",
            mastery_tier="practiced_assisted",
            review_count=2,
            last_review_at=now - (5 + (i % 10)) * 86400.0,
            stability=4.0,
        )
        for i in range(120)
    ]
    plan = WeeklyPacingPlanner().build_weekly_plan(
        _sample_v2_plan(subject_id="j_math", grade_band=grade_band),
        LearnerProfile(study_goal="self_study", weekly_minutes_budget=150, study_days_per_week=5),
        KstFrontierState(),
        overdue_120,
        WeeklyTelemetry(overdue_count=120),
        now=now,
    )
    assert plan.overdue_cap_applied is True
    assert plan.deferred_overdue_count > 99
    day1_total_due = len(plan.days[0].delayed_recall_kcs) + len(plan.days[0].interleave_review_kcs)
    # Anti-burnout triggered so effective C_due may adjust slightly, still strictly bounded
    assert day1_total_due <= 15


def test_fsrs6_forgetting_risk_and_delayed_7d_provisional_boost() -> None:
    now = 1_800_000_000.0
    prov_7d = DueReviewCard(
        card_id="prov_7d",
        kc_id="j_phys.u03.t01.s1",
        mastery_tier="provisional_mastered",
        review_count=2,
        last_review_at=now - 8.0 * 86400.0,
        stability=10.0,
    )
    regular_card = DueReviewCard(
        card_id="reg_8d",
        kc_id="j_phys.u03.t01.s2",
        mastery_tier="practiced_assisted",
        review_count=2,
        last_review_at=now - 8.0 * 86400.0,
        stability=10.0,
    )
    r_expected = compute_card_retrievability(
        {"review_count": 2, "last_review_at": now - 8.0 * 86400.0, "stability": 10.0},
        now,
    )
    risk_reg = DailyBudgetAllocator.compute_forgetting_risk(regular_card, now=now)
    risk_prov = DailyBudgetAllocator.compute_forgetting_risk(prov_7d, now=now)
    assert risk_reg == pytest.approx(1.0 - r_expected, abs=1e-4)
    assert risk_prov == pytest.approx((1.0 - r_expected) + 0.25, abs=1e-4)


def test_cross_module_interleaving_parses_v2_u_and_v1_m_segments() -> None:
    cards = [
        DueReviewCard(card_id="1", kc_id="j_math.u01.t01.s1"),
        DueReviewCard(card_id="2", kc_id="j_math.u01.t01.s1"),
        DueReviewCard(card_id="3", kc_id="j_math.u01.t01.s1"),
        DueReviewCard(card_id="4", kc_id="j_math.u02.t02.s1"),
        DueReviewCard(card_id="5", kc_id="j_math.u03.t01.s2"),
        DueReviewCard(card_id="6", kc_id="j_math.m4.k1"),
    ]
    mixed = DailyBudgetAllocator.interleave_due_cards(cards, max_items=6, min_kcs=3, min_modules=2)
    kc_seq = [c.kc_id for c in mixed]
    assert len(set(kc_seq)) >= 3
    modules = {c.kc_id.split(".")[1] for c in mixed}
    assert len(modules) >= 2
    for prev, nxt in zip(kc_seq, kc_seq[1:]):
        assert prev != nxt


def test_anti_burnout_triggers_sub_kc_tier_c_folding_and_zero_deadlock() -> None:
    plan_v2 = _sample_v2_plan()
    # Trigger 1: days_inactive >= 3; Trigger 2: unit_time_ratio >= 1.5; Trigger 3: due > C_due
    for tel, due_n in [
        (WeeklyTelemetry(days_inactive=3), 0),
        (WeeklyTelemetry(unit_time_ratio=1.5), 0),
        (WeeklyTelemetry(), 25),
    ]:
        assert AntiBurnoutRescheduler.should_trigger(tel, due_count=due_n, c_due=6) is True

    w_new, w_inter, _, deferred_c, triggered, notice_zh, notice_en = AntiBurnoutRescheduler.reschedule(
        study_goal="self_study",
        w_new=0.60,
        w_inter=0.25,
        w_delay=0.15,
        curriculum_plan=plan_v2,
        known_set={"j_chem.u02.t02.s1"},
        telemetry=WeeklyTelemetry(days_inactive=4),
        due_count=0,
        c_due=6,
        weekly_minutes_budget=180,
    )
    assert triggered is True
    assert w_new <= 0.40
    assert w_inter == pytest.approx(0.35)
    # Sub-KC granularity: only unmastered Tier-C sub-KCs folded, NOT mastered u02.t02.s1, NOT whole units!
    assert deferred_c == ["j_chem.u01.t03.s1"]
    for jargon in ("KST", "BKT", "FSRS", "Tier-C", "L0", "L1", "L2"):
        assert jargon not in notice_zh
        assert jargon not in notice_en

    # Exam sprint clamps w_new <= 0.25
    w_new_es, *_ = AntiBurnoutRescheduler.reschedule(
        study_goal="exam_sprint",
        w_new=0.35,
        w_inter=0.45,
        w_delay=0.20,
        curriculum_plan=plan_v2,
        known_set=set(),
        telemetry=WeeklyTelemetry(unit_time_ratio=1.8),
        due_count=0,
        c_due=6,
        weekly_minutes_budget=180,
    )
    assert w_new_es <= 0.25

    # Sync folded Tier-C Sub-KCs to LearningProgress without blocking Tier-A/B progress
    progress = LearningProgress(
        book_id="p_fold",
        atlas_subject_id="j_chem",
        modules=[
            LearningModule(
                id="u01",
                name="U1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="j_chem.u01.t01.s1",
                        name="A1",
                        type=KnowledgeType.CONCEPT,
                        module_id="u01",
                        tier="A",
                    ),
                    KnowledgePoint(
                        id="j_chem.u01.t03.s1",
                        name="C1",
                        type=KnowledgeType.DESIGN,
                        module_id="u01",
                        tier="C",
                    ),
                ],
            )
        ],
    )
    AntiBurnoutRescheduler.sync_folded_state_to_progress(
        progress, deferred_c, collapse_tier_c=True
    )
    assert progress.active_unfolded_tiers == ["A", "B"]
    assert "j_chem.u01.t03.s1" in progress.folded_kc_ids
    assert next_objective(progress).knowledge_point_id == "j_chem.u01.t01.s1"

    # Zero non-C -> C deadlock validation catches structural violations
    from dataclasses import replace

    bad_reg = AtlasRegistry()
    sample_kc = bad_reg.get_kc("j_math.u01.t01.s1")
    bad_reg._subjects["j_chem"] = SubjectSpec(
        subject_id="j_chem",
        name_zh="初中化学",
        name_en="Junior Chem",
        grade_band="junior_high",
        symbol_preset="chem_hs",
        default_verifier_plugin="chemistry",
    )
    bad_reg._kcs["j_chem.u01.t01.s1"] = replace(
        sample_kc,
        atlas_kc_id="j_chem.u01.t01.s1",
        subject_id="j_chem",
        module_id="u01",
        grade_band="junior_high",
        name_zh="A节点",
        kp_type="concept",
        tier="A",
        prerequisite_ids=["j_chem.u01.t03.s1"],
    )
    bad_reg._kcs["j_chem.u01.t03.s1"] = replace(
        sample_kc,
        atlas_kc_id="j_chem.u01.t03.s1",
        subject_id="j_chem",
        module_id="u01",
        grade_band="junior_high",
        name_zh="C节点",
        kp_type="design",
        tier="C",
        prerequisite_ids=[],
    )
    with pytest.raises(ValueError, match="deadlock"):
        validate_zero_tier_c_deadlock(plan_v2, registry=bad_reg)


def test_v1_fallback_plan_and_router_service_functions(tmp_path: Path) -> None:
    # Synthesizes a valid CurriculumPlanV2 from a synthetic single-file v1 Atlas fixture when get_v2_plan is None
    v1_fixture = tmp_path / "mini_v1_j_math.json"
    v1_fixture.write_text(
        json.dumps(
            {
                "schema_version": "stem_atlas_v1",
                "default_symbol_bridges": {},
                "subjects": [
                    {
                        "subject_id": "j_math",
                        "grade_band": "junior_high",
                        "name_zh": "初中数学",
                        "name_en": "Junior High Mathematics",
                        "symbol_preset": "math_basic",
                        "default_verifier_plugin": "math_school",
                        "modules": [
                            {
                                "module_id": f"j_math.m{i}",
                                "order": i,
                                "name_zh": f"模块{i}",
                                "objective_zh": f"目标{i}",
                                "kc_ids": [f"j_math.m{i}.k1"],
                            }
                            for i in range(1, 7)
                        ],
                    }
                ],
                "kcs": [
                    {
                        "atlas_kc_id": f"j_math.m{i}.k1",
                        "subject_id": "j_math",
                        "module_id": f"j_math.m{i}",
                        "grade_band": "junior_high",
                        "name_zh": f"知识点{i}",
                        "kp_type": "concept",
                        "est_minutes": 5,
                        "difficulty_tier": 2,
                        "prerequisite_ids": [] if i == 1 else [f"j_math.m{i - 1}.k1"],
                        "misconception_codes": ["sign_inversion", "formula_misapplied"],
                    }
                    for i in range(1, 7)
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    v1_reg = AtlasRegistry(atlas_path=v1_fixture)
    assert v1_reg.get_v2_plan("j_math") is None
    synthesized = curriculum_plan_for_subject("j_math", registry=v1_reg)
    assert synthesized.subject_id == "j_math"
    assert len(synthesized.units) >= 6

    store = LearningStore(tmp_path / "learning")
    now = time.time()
    progress = LearningProgress(
        book_id="path_pacing_svc",
        atlas_subject_id="j_math",
        learner_profile=LearnerProfile(study_goal="self_study", weekly_minutes_budget=180),
        modules=[
            LearningModule(
                id="j_math.m1",
                name="有理数",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="j_math.m1.k1",
                        atlas_kc_id="j_math.m1.k1",
                        subject_id="j_math",
                        module_id="j_math.m1",
                        name="正负数",
                        type=KnowledgeType.CONCEPT,
                        tier="A",
                    )
                ],
            )
        ],
        repetition_states={
            "j_math.m1.k1": RepetitionState(
                review_count=2,
                stability=8.0,
                next_review_at=now - 86400.0,
                last_review_at=now - 9 * 86400.0,
            )
        },
    )
    store.save(progress)

    plan_dict = get_weekly_pacing_plan_for_path(
        "path_pacing_svc",
        learning_store=store,
        registry=v1_reg,
        now=now,
    )
    dto = WeeklyPacingPlanResponse.model_validate(plan_dict)
    assert dto.path_id == "path_pacing_svc"
    assert dto.subject_id == "j_math"

    req = PacingPreferencesUpdateRequest(
        study_goal="exam_sprint",
        weekly_minutes_budget=240,
        study_days_per_week=6,
        active_unfolded_tiers=["A", "B"],
    )
    updated_dict = update_pacing_preferences_for_path(
        "path_pacing_svc",
        req,
        learning_store=store,
        registry=v1_reg,
        now=now,
    )
    updated_dto = WeeklyPacingPlanResponse.model_validate(updated_dict)
    assert updated_dto.study_goal == "exam_sprint"
    assert updated_dto.weekly_minutes_budget == 240
    assert updated_dto.daily_budget_minutes == 40
    assert updated_dto.active_unfolded_tiers == ["A", "B"]


def test_folded_tiers_excluded_across_all_study_goals_without_burnout(tmp_path: Path) -> None:
    plan_v2 = _sample_v2_plan(subject_id="j_chem")
    # Master all Tier-A and Tier-B KCs, leave Tier-C KCs unmastered
    known_ab = {
        "j_chem.u01.t01.s1",
        "j_chem.u01.t01.s2",
        "j_chem.u01.t02.s1",
        "j_chem.u02.t01.s1",
        "j_chem.u02.t01.s2",
    }
    weekly = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="self_study", weekly_minutes_budget=180, study_days_per_week=5),
        KstFrontierState(known_set=known_ab),
        fsrs_due_pool=[],
        weekly_telemetry=WeeklyTelemetry(days_inactive=0, unit_time_ratio=1.0, overdue_count=0),
        active_unfolded_tiers=["A", "B"],
        folded_kc_ids=["j_chem.u01.t03.s1"],
    )
    all_new = [kid for d in weekly.days for kid in d.new_lesson_kcs]
    assert "j_chem.u01.t03.s1" not in all_new
    assert "j_chem.u02.t02.s1" not in all_new
    assert "j_chem.u01.t03.s1" in weekly.deferred_c_tier_kcs
    assert "j_chem.u02.t02.s1" in weekly.deferred_c_tier_kcs

    # Also verify end-to-end via get_weekly_pacing_plan_for_path
    v2_reg = get_atlas_registry()
    store = LearningStore(tmp_path / "learning_fold")
    progress = LearningProgress(
        book_id="path_fold_self",
        atlas_subject_id="j_math",
        learner_profile=LearnerProfile(study_goal="self_study", weekly_minutes_budget=180),
        active_unfolded_tiers=["A", "B"],
        folded_kc_ids=["j_math.u01.t01.s1"],
    )
    store.save(progress)
    resp = get_weekly_pacing_plan_for_path(
        "path_fold_self",
        learning_store=store,
        registry=v2_reg,
    )
    resp_new = [kid for d in resp["days"] for kid in d["new_lesson_kcs"]]
    assert "j_math.u01.t01.s1" not in resp_new
    for kc_id in resp_new:
        kc_spec = v2_reg.get_kc_or_none(kc_id)
        if kc_spec is not None:
            assert kc_spec.tier != "C"


def test_minimum_budget_university_review_rollover_and_sqlite_due_cards(tmp_path: Path) -> None:
    import sqlite3
    from collections import deque

    from deeptutor.learning.pacing import collect_due_cards_from_progress
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    now = 1_800_000_000.0
    due_pool = [
        DueReviewCard(
            card_id=f"u_{i}",
            kc_id=f"u_calc.u{(i % 3) + 1:02d}.t01.s1",
            mastery_tier="practiced_assisted",
            review_count=2,
            last_review_at=now - 6.0 * 86400.0,
            stability=4.0,
        )
        for i in range(10)
    ]
    slot = DailyBudgetAllocator.allocate_day(
        day_index=1,
        daily_budget=15,
        w_new=0.60,
        w_inter=0.25,
        m0_cap=0.20,
        grade_band="university",
        due_pool=due_pool,
        m0_queue=deque(),
        new_queue=deque(),
        now=now,
    )
    assert len(slot.interleave_review_kcs) + len(slot.delayed_recall_kcs) >= 1

    # Real populated SQLite practice_review_state + notebook_entries table
    practice_db = tmp_path / "practice.db"
    SQLiteSessionStore(practice_db)
    with sqlite3.connect(str(practice_db)) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                origin_type, origin_ref, question_id, question,
                mastery_path_id, knowledge_point_id, is_correct, suppress_fsrs,
                created_at, updated_at
            ) VALUES ('quiz', 'ref1', 'q1', '1+1=?', 'p_sql', 'j_math.u01.t01.s1', 0, 0, ?, ?)
            """,
            (now - 10 * 86400.0, now - 10 * 86400.0),
        )
        entry_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (
                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                stability, review_count, last_review_at, suspended
            ) VALUES (?, 1, ?, ?, 2.0, 5.0, 2, ?, 0)
            """,
            (entry_id, now - 10 * 86400.0, now - 3600.0, now - 5 * 86400.0),
        )
        conn.commit()

    progress = LearningProgress(book_id="p_sql", atlas_subject_id="j_math")
    cards = collect_due_cards_from_progress(progress, now=now, practice_db_path=practice_db)
    assert any(c.kc_id == "j_math.u01.t01.s1" and c.review_count == 2 for c in cards)
