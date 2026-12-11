from __future__ import annotations

import sqlite3
from pathlib import Path

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    ProblemStepSpec,
    RepetitionState,
    StepHintLevel,
    StepScaffoldProblemSpec,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    submit_step_scaffold_answer,
)


def _build_prereq_progress(path_id: str, now: float) -> LearningProgress:
    # DAG: kp_hop2 -> kp_hop1 -> kp_target
    kp_hop2 = KnowledgePoint(
        id="kp.hop2",
        atlas_kc_id="kc.hop2",
        name="代数恒等变形",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
        prerequisite_ids=[],
    )
    kp_hop1 = KnowledgePoint(
        id="kp.hop1",
        atlas_kc_id="kc.hop1",
        name="一元二次方程因式分解",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
        prerequisite_ids=["kp.hop2"],
    )
    kp_target = KnowledgePoint(
        id="kp.target",
        atlas_kc_id="kc.target",
        name="含参二次不等式求解",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
        prerequisite_ids=["kp.hop1"],
    )
    mod = LearningModule(
        id="m1",
        name="二次代数与不等式",
        order=1,
        knowledge_points=[kp_hop2, kp_hop1, kp_target],
    )
    due_base = now + 86_400.0
    last_rev = now - 86_400.0
    return LearningProgress(
        book_id=path_id,
        name="FIRe 专题测试",
        modules=[mod],
        mastery_levels={"kp.hop2": 0.92, "kp.hop1": 0.90, "kp.target": 0.65},
        delayed_recall_verified_kps=["kp.hop2", "kp.hop1"],
        repetition_states={
            "kp.hop2": RepetitionState(
                next_review_at=due_base,
                stability=4.0,
                difficulty=0.35,
                review_count=2,
                last_review_at=last_rev,
                last_scheduled_at=last_rev,
            ),
            "kp.hop1": RepetitionState(
                next_review_at=due_base,
                stability=3.5,
                difficulty=0.35,
                review_count=2,
                last_review_at=last_rev,
                last_scheduled_at=last_rev,
            ),
        },
    )


def _single_step_l2_spec(kc_id: str = "kc.target") -> StepScaffoldProblemSpec:
    return StepScaffoldProblemSpec(
        problem_id="prob.fire.l2",
        atlas_kc_id=kc_id,
        subject_id="h_math",
        variant_family="unseen_transfer",
        stem_zh="已知 $(x-1)(x-4) < 0$，写出整数解个数。",
        steps=[
            ProblemStepSpec(
                step_id="step_l2_1",
                step_index=1,
                kc_id=kc_id,
                prompt_zh="写出整数解的个数。",
                action_zh="解集为 $1 < x < 4$，整数解为 2, 3，共 2 个。",
                why_zh="严格不等号不含端点。",
                answer_type="numeric",
                expected_answer="2",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="先求区间范围")],
            )
        ],
        final_answer="2",
    )


def _init_cognition_and_practice_db(db_path: Path, *, with_notebook_rows: bool) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        ensure_cognition_schema(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notebook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                knowledge_point_id TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS practice_implicit_credit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_entry_id INTEGER NOT NULL REFERENCES notebook_entries(id),
                target_entry_id INTEGER NOT NULL REFERENCES notebook_entries(id),
                prereq_kp_id TEXT NOT NULL,
                gamma REAL NOT NULL,
                prev_due_at REAL NOT NULL,
                new_due_at REAL NOT NULL,
                credited_at REAL NOT NULL,
                source_request_id TEXT NOT NULL,
                hop_depth INTEGER NOT NULL DEFAULT 1,
                new_effective_anchor_at REAL,
                prev_stability REAL,
                new_stability REAL,
                prev_implicit_count INTEGER NOT NULL DEFAULT 0,
                new_implicit_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        if with_notebook_rows:
            conn.executemany(
                "INSERT INTO notebook_entries (id, knowledge_point_id) VALUES (?, ?)",
                [
                    (101, "kc.target"),
                    (102, "kc.hop1"),
                    (103, "kc.hop2"),
                ],
            )
        conn.commit()
    finally:
        conn.close()


def test_l2_independent_pass_fires_1hop_and_2hop_credit_fk_safe_without_notebook_rows(
    tmp_path: Path,
) -> None:
    now = 1_700_200_000.0
    path_id = "path_fire_no_nb"
    db_path = tmp_path / "cog_no_nb.db"
    _init_cognition_and_practice_db(db_path, with_notebook_rows=False)

    store = LearningStore(tmp_path / "data")
    progress = _build_prereq_progress(path_id, now)
    store.save(progress)

    due_hop1_before = progress.repetition_states["kp.hop1"].next_review_at
    due_hop2_before = progress.repetition_states["kp.hop2"].next_review_at

    rt = StepScaffoldRuntime(learning_store=store, cognition_db_path=db_path)
    created = rt.start_session(
        path_id=path_id,
        atlas_kc_id="kc.target",
        mode="L2",
        seed=1,
        progress=progress,
        problem_spec=_single_step_l2_spec(),
    )
    store.save(progress)

    res = submit_step_scaffold_answer(
        session_id=created["session_id"],
        step_id="step_l2_1",
        answer="2",
        confidence="certain",
        path_id=path_id,
        now=now,
        runtime=rt,
    )
    assert res["session_completed"] is True
    assert res["independent_pass"] is True
    assert set(res["fire_credited_kp_ids"]) == {"kp.hop1", "kp.hop2"}
    assert set(res["fire_credited_labels"]) == {"一元二次方程因式分解", "代数恒等变形"}

    reloaded = store.load(path_id)
    assert reloaded is not None
    # Repetition states credited & scheduled later
    rep1 = reloaded.repetition_states["kp.hop1"]
    rep2 = reloaded.repetition_states["kp.hop2"]
    assert rep1.next_review_at > due_hop1_before
    assert rep2.next_review_at > due_hop2_before
    assert rep1.consecutive_implicit_count == 1
    assert rep2.consecutive_implicit_count == 1
    assert rep1.last_fire_credit_at == now
    assert rep2.last_fire_credit_at == now

    # LearningEvidence persisted with exact hop & gamma weights (0.40 / 0.15)
    fire_evs = [ev for ev in reloaded.learning_evidence if ev.source == "fire_implicit"]
    assert len(fire_evs) == 2
    by_kp = {ev.knowledge_point_id: ev for ev in fire_evs}
    assert by_kp["kp.hop1"].fire_gamma == 0.40
    assert by_kp["kp.hop1"].fire_hop == 1
    assert by_kp["kp.hop2"].fire_gamma == 0.15
    assert by_kp["kp.hop2"].fire_hop == 2

    # SQLite cognitive_evidence_log receives events, and practice_implicit_credit_events
    # stays empty without FK IntegrityError when notebook_entries rows are absent.
    conn = sqlite3.connect(str(db_path))
    try:
        cog_rows = conn.execute(
            "SELECT source_brain, evidence_weight FROM cognitive_evidence_log WHERE source_brain='fire_implicit'"
        ).fetchall()
        assert len(cog_rows) == 2
        assert sorted(r[1] for r in cog_rows) == [0.15, 0.40]
        pic_count = conn.execute(
            "SELECT COUNT(*) FROM practice_implicit_credit_events"
        ).fetchone()[0]
        assert pic_count == 0
    finally:
        conn.close()


def test_l2_fire_persists_practice_implicit_credit_events_when_notebook_entries_exist(
    tmp_path: Path,
) -> None:
    now = 1_700_300_000.0
    path_id = "path_fire_with_nb"
    db_path = tmp_path / "cog_with_nb.db"
    _init_cognition_and_practice_db(db_path, with_notebook_rows=True)

    store = LearningStore(tmp_path / "data")
    progress = _build_prereq_progress(path_id, now)
    store.save(progress)

    rt = StepScaffoldRuntime(learning_store=store, cognition_db_path=db_path)
    created = rt.start_session(
        path_id=path_id,
        atlas_kc_id="kc.target",
        mode="L2",
        seed=2,
        progress=progress,
        problem_spec=_single_step_l2_spec(),
    )
    store.save(progress)

    res = rt.submit_step(
        session_id=created["session_id"],
        step_id="step_l2_1",
        answer="2",
        confidence="certain",
        path_id=path_id,
        now=now,
    )
    assert set(res["fire_credited_kp_ids"]) == {"kp.hop1", "kp.hop2"}

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT source_entry_id, target_entry_id, prereq_kp_id, gamma, hop_depth FROM practice_implicit_credit_events ORDER BY hop_depth ASC"
        ).fetchall()
        assert len(rows) == 2
        assert rows[0] == (101, 102, "kc.hop1", 0.4, 1)
        assert rows[1] == (101, 103, "kc.hop2", 0.15, 2)
    finally:
        conn.close()


def test_fire_blocked_for_non_l2_hints_wrong_attempts_and_revealed_worked_example(
    tmp_path: Path, monkeypatch
) -> None:
    now = 1_700_400_000.0
    from types import SimpleNamespace
    from deeptutor.services.settings import interface_settings

    settings_dir = tmp_path / "settings"
    settings_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        interface_settings,
        "get_path_service",
        lambda: SimpleNamespace(get_settings_file=lambda name: settings_dir / f"{name}.json"),
    )

    store = LearningStore(tmp_path / "data")

    # Case A: L1 mode -> no FIRe even when answered on first try without hints
    p_l1 = _build_prereq_progress("path_l1", now)
    store.save(p_l1)
    rt_l1 = StepScaffoldRuntime(learning_store=store)
    s_l1 = rt_l1.start_session(
        path_id="path_l1",
        atlas_kc_id="kc.target",
        mode="L1",
        problem_spec=_single_step_l2_spec(),
    )
    res_l1 = rt_l1.submit_step(
        session_id=s_l1["session_id"],
        step_id="step_l2_1",
        answer="2",
        path_id="path_l1",
        now=now,
    )
    assert res_l1["session_completed"] is True
    assert res_l1["fire_credited_kp_ids"] == []
    assert res_l1["fire_credited_labels"] == []

    # Case B: L2 wrong attempt -> incomplete / independent_pass=False -> no FIRe
    p_wrong = _build_prereq_progress("path_wrong", now)
    store.save(p_wrong)
    rt_wrong = StepScaffoldRuntime(learning_store=store)
    s_wrong = rt_wrong.start_session(
        path_id="path_wrong",
        atlas_kc_id="kc.target",
        mode="L2",
        problem_spec=_single_step_l2_spec(),
    )
    res_wrong = rt_wrong.submit_step(
        session_id=s_wrong["session_id"],
        step_id="step_l2_1",
        answer="99",
        confidence="certain",
        path_id="path_wrong",
        now=now,
    )
    assert res_wrong["session_completed"] is False
    assert res_wrong["independent_pass"] is False
    assert res_wrong["fire_credited_kp_ids"] == []

    # Case C: L2 with revealed worked example -> worked_example_revealed=True -> no FIRe
    p_we = _build_prereq_progress("path_we", now)
    store.save(p_we)
    rt_we = StepScaffoldRuntime(learning_store=store)
    s_we = rt_we.start_session(
        path_id="path_we",
        atlas_kc_id="kc.target",
        mode="L2",
        problem_spec=_single_step_l2_spec(),
    )
    rt_we.reveal_worked_example(s_we["session_id"], path_id="path_we", now=now)
    res_we = rt_we.submit_step(
        session_id=s_we["session_id"],
        step_id="step_l2_1",
        answer="2",
        confidence="certain",
        path_id="path_we",
        now=now + 5.0,
    )
    assert res_we["session_completed"] is True
    assert res_we["independent_pass"] is False
    assert res_we["fire_credited_kp_ids"] == []
    loaded_we = store.load("path_we")
    assert loaded_we is not None
    assert [ev for ev in loaded_we.learning_evidence if ev.source == "fire_implicit"] == []

    # Case D: L1 with hint_level_used > 0 -> no FIRe
    p_hint = _build_prereq_progress("path_hint", now)
    store.save(p_hint)
    rt_hint = StepScaffoldRuntime(learning_store=store)
    s_hint = rt_hint.start_session(
        path_id="path_hint",
        atlas_kc_id="kc.target",
        mode="L1",
        problem_spec=_single_step_l2_spec(),
    )
    rt_hint.request_hint(session_id=s_hint["session_id"], step_id="step_l2_1", level=1, path_id="path_hint")
    # Force state to L2 to verify hint_level_used > 0 guard independently suppresses FIRe
    st_hint, _, _ = rt_hint._sessions[s_hint["session_id"]]
    st_hint.mode = "L2"
    st_hint.independent_pass = True
    res_hint = rt_hint.submit_step(
        session_id=s_hint["session_id"],
        step_id="step_l2_1",
        answer="2",
        confidence="certain",
        path_id="path_hint",
        now=now + 5.0,
    )
    assert res_hint["hint_level_used"] == 1
    assert res_hint["fire_credited_kp_ids"] == []
