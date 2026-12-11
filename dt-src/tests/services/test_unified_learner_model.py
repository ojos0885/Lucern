"""Round 65 P1.1: Unified Canonical KC Learner Model (BKT + Forgetting) & Single Today Queue tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3

import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    ReviewTask,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.learner_model import (
    BKT_P_INIT,
    compute_kc_mastery_states,
    get_unified_today_queue,
    ingest_sprint_attempt_to_practice,
    resolve_canonical_kc_id,
)
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests.cognition_assertions import persisted_kc


def test_r65_p11_canonical_kc_bkt_forgetting_sprint_bridge_and_unified_queue(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    import deeptutor.learning.storage as lstorage

    learn_dir = tmp_path / "learning_p11"
    learn_dir.mkdir(parents=True, exist_ok=True)
    _OrigStore = lstorage.LearningStore
    monkeypatch.setattr(
        lstorage,
        "LearningStore",
        lambda *a, **kw: _OrigStore(root=learn_dir),
    )
    store = SQLiteSessionStore(db_path=tmp_path / "p11.db")
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)

    now = 1_770_000_000.0
    lstore = _OrigStore(root=learn_dir)
    lstore.save(
        LearningProgress(
            book_id="calc_p11",
            name="高数统一学习者模型",
            modules=[
                LearningModule(
                    id="m_p11",
                    name="微积分核心",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_p11_chain",
                            name="链式求导法则",
                            type=KnowledgeType.PROCEDURE,
                            module_id="m_p11",
                        ),
                        KnowledgePoint(
                            id="kp_p11_taylor",
                            name="泰勒公式展开",
                            type=KnowledgeType.CONCEPT,
                            module_id="m_p11",
                        ),
                    ],
                )
            ],
            review_queue=[
                ReviewTask(
                    id="rt_chain",
                    knowledge_point_id="kp_p11_chain",
                    knowledge_type=KnowledgeType.PROCEDURE,
                    due_at=now - 3600,
                    priority=1,
                    state=RepetitionState(next_review_at=now - 3600),
                ),
                ReviewTask(
                    id="rt_taylor",
                    knowledge_point_id="kp_p11_taylor",
                    knowledge_type=KnowledgeType.CONCEPT,
                    due_at=now - 1800,
                    priority=2,
                    state=RepetitionState(next_review_at=now - 1800),
                ),
            ],
        )
    )

    from deeptutor.services.cognition.objectives import register_path_objectives

    register_path_objectives("calc_p11", lstore.load("calc_p11").modules, db_path=store.db_path)
    # A registered objective and a card with its display name share one canonical identity.
    kc_id_1, kc_label_1 = resolve_canonical_kc_id(store.db_path, raw_tag="链式求导法则")
    assert kc_id_1 == persisted_kc(store.db_path, "kp_p11_chain", path_id="calc_p11")
    assert kc_label_1 == "链式求导法则"

    # Free-text tag gets stable deterministic `kc_*` ID stored in `kc_registry`
    kc_custom_1, _ = resolve_canonical_kc_id(store.db_path, raw_tag="隐函数求导技巧")
    kc_custom_2, _ = resolve_canonical_kc_id(store.db_path, raw_tag="隐函数求导技巧")
    assert kc_custom_1.startswith("kc_")
    assert kc_custom_1 == kc_custom_2

    # 2. Seed practice cards & run verified attempts to validate pyBKT-with-Forgetting
    async def seed():
        await store.ensure_notebook_session("sess_p11", "高数 P1.1")
        await store.upsert_notebook_entries(
            "sess_p11",
            [
                {
                    "question_id": "p11_q1",
                    "question": "对 $f(x)=\\sin(x^2)$ 求导",
                    "question_type": "single_choice",
                    "options": {"A": "$2x\\cos(x^2)$", "B": "$\\cos(x^2)$"},
                    "correct_answer": "A",
                    "knowledge_point_id": kc_id_1,
                },
                {
                    "question_id": "p11_q2",
                    "question": "隐函数求导题",
                    "question_type": "single_choice",
                    "options": {"A": "$-x/y$", "B": "$x/y$"},
                    "correct_answer": "A",
                    "knowledge_point_id": kc_custom_1,
                },
            ],
        )
        return (
            await store.find_notebook_entry("sess_p11", "p11_q1"),
            await store.find_notebook_entry("sess_p11", "p11_q2"),
        )

    e1, e2 = asyncio.run(seed())
    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
    repo = PracticeStore(store.db_path)

    # 2 consecutive machine-verified hits on `kp_p11_chain` -> high BKT p_mastery
    r1 = repo.review(e1["id"], "p11_hit_00000001", 0, "good", "A", now=now - 4 * DAY)
    repo.review(e1["id"], "p11_hit_00000002", r1["version"], "good", "A", now=now - 1 * DAY)
    # 1 miss on `kc_custom_1` + 1 self-report skip (skip must NOT inflate BKT!)
    r_miss = repo.review(e2["id"], "p11_miss_0000001", 0, "again", "B", now=now - 2 * DAY)
    repo.review(e2["id"], "p11_skip_0000002", r_miss["version"], "good", "", now=now - 1 * DAY, self_report=True)

    states_now = compute_kc_mastery_states(store.db_path, now=now)
    assert states_now[kc_id_1]["p_mastery"] >= 0.85
    assert states_now[kc_id_1]["status"] == "in_progress"
    assert states_now[kc_id_1]["verified_attempts"] == 2
    assert states_now[kc_custom_1]["p_mastery"] < BKT_P_INIT
    assert states_now[kc_custom_1]["verified_attempts"] == 1  # self-report excluded!

    # Forgetting decay check: 60 days later without review, p_mastery decays back toward prior
    states_future = compute_kc_mastery_states(store.db_path, now=now + 60 * DAY)
    assert states_future[kc_id_1]["p_mastery"] < states_now[kc_id_1]["p_mastery"]

    # 3. Sprint -> Practice bridge ingests missed sprint recall into FSRS pool
    ingested = ingest_sprint_attempt_to_practice(
        plan={"id": "plan_1", "title": "期末冲刺", "exam_date": "2026-12-20", "topics": [{"id": "t_seq", "title": "数列收敛判别"}]},
        job={"topic_id": "t_seq", "result": {"questions": [{"prompt": "写出单调有界准则的条件", "answer": "单调且有界"}]}},
        attempt_row={"rating": "again", "answers": ["不确定"]},
        now=now - 30,
    )
    assert ingested == 1

    # 4. Unified Today Queue deduplicates across Practice + Mastery Path and enforces daily_budget
    # Make e1 due now so `kp_p11_chain` is covered by practice -> Mastery Path only contributes `kp_p11_taylor`!
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE practice_review_state SET due_at=? WHERE entry_id=?", (now - 60, e1["id"]))
        conn.commit()
    uq = get_unified_today_queue(store.db_path, timezone="UTC", now=now)
    assert uq["breakdown"]["practice"] >= 2  # e1 + sprint ingested card
    assert uq["breakdown"]["mastery"] == 1  # only kp_p11_taylor; kp_p11_chain deduplicated!
    mastery_items = [i for i in uq["items"] if i["kind"] == "mastery"]
    assert mastery_items[0]["kc_id"] == persisted_kc(
        store.db_path, "kp_p11_taylor", path_id="calc_p11"
    )
    assert len(uq["kc_mastery_summary"]) >= 2


def test_r66_p03_two_phase_daily_session_materialization_interleaving_and_sync(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Round 66 P0.3 (Q10 + Q11):
    1. Reuses least-recently-reviewed card when >=2 cards exist for a due Mastery KP.
    2. Synthesizes & quality-gates a grounded card when 0 cards exist for a due Mastery KP,
       without polluting native chat history (`imported_mastery_*`).
    3. Exposes Phase-2 New Learning target (`phase2_new_lesson`).
    4. Passing the materialized Mastery review card advances `LearningStore.review_queue.due_at`.
    """
    import deeptutor.learning.storage as lstorage
    from deeptutor.services.practice import closed_loop_engine as cle
    from deeptutor.services.practice.daily_session import prepare_daily_learning_session

    monkeypatch.setattr(cle, "_call_llm_json", lambda *a, **kw: asyncio.sleep(0, result=None))
    learn_dir = tmp_path / "learning_p03"
    learn_dir.mkdir(parents=True, exist_ok=True)
    _OrigStore = lstorage.LearningStore
    monkeypatch.setattr(lstorage, "LearningStore", lambda *a, **kw: _OrigStore(root=learn_dir))
    store = SQLiteSessionStore(db_path=tmp_path / "p03_session.db")
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)

    now = 1_771_000_000.0
    lstore = _OrigStore(root=learn_dir)
    lstore.save(
        LearningProgress(
            book_id="calc_p03",
            name="高数二阶段专注会话",
            modules=[
                LearningModule(
                    id="m_p03",
                    name="微分中值定理",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_rolle",
                            name="罗尔定理",
                            type=KnowledgeType.CONCEPT,
                            module_id="m_p03",
                        ),
                        KnowledgePoint(
                            id="kp_lagrange",
                            name="拉格朗日中值定理",
                            type=KnowledgeType.CONCEPT,
                            module_id="m_p03",
                        ),
                        KnowledgePoint(
                            id="kp_cauchy",
                            name="柯西中值定理",
                            type=KnowledgeType.CONCEPT,
                            module_id="m_p03",
                        ),
                    ],
                )
            ],
            review_queue=[
                ReviewTask(
                    id="rt_rolle",
                    knowledge_point_id="kp_rolle",
                    knowledge_type=KnowledgeType.CONCEPT,
                    due_at=now - 1800,
                    priority=1,
                    state=RepetitionState(next_review_at=now - 1800),
                ),
                ReviewTask(
                    id="rt_lagrange",
                    knowledge_point_id="kp_lagrange",
                    knowledge_type=KnowledgeType.CONCEPT,
                    due_at=now - 900,
                    priority=1,
                    state=RepetitionState(next_review_at=now - 900),
                ),
            ],
        )
    )

    # Seed 2 NOT-yet-due cards for `kp_rolle`: card A reviewed yesterday, card B reviewed 5 days ago -> must reuse card B!
    async def seed_rolle():
        await store.ensure_notebook_session("imported_seed_rolle", "罗尔定理题库")
        await store.upsert_notebook_entries(
            "imported_seed_rolle",
            [
                {
                    "question_id": "rolle_recent",
                    "question": "罗尔定理要求端点值满足什么关系？",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "f(a)=f(b)",
                    "explanation": "端点函数值相等。",
                    "is_correct": True,
                    "knowledge_point_id": "kp_rolle",
                    "section_title": "罗尔定理",
                },
                {
                    "question_id": "rolle_older",
                    "question": "满足罗尔定理条件时，开区间内至少存在一点 c 使得导数等于多少？",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "0",
                    "explanation": "f'(c)=0。",
                    "is_correct": True,
                    "knowledge_point_id": "kp_rolle",
                    "section_title": "罗尔定理",
                },
            ],
        )
        return (
            await store.find_notebook_entry("imported_seed_rolle", "rolle_recent"),
            await store.find_notebook_entry("imported_seed_rolle", "rolle_older"),
        )

    e_recent, e_older = asyncio.run(seed_rolle())
    repo = PracticeStore(store.db_path)
    repo.review(e_older["id"], "req_seed_older_01", 0, "good", "0", now=now - 5 * DAY)
    repo.review(e_recent["id"], "req_seed_recen_01", 0, "good", "f(a)=f(b)", now=now - 1 * DAY)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE practice_review_state SET due_at=? WHERE entry_id IN (?, ?)", (now + 5 * DAY, e_recent["id"], e_older["id"]))
        conn.commit()
    # Ensure Mastery Path's ReviewTasks are due right now so Q10 inline reuse + pre-generation both trigger!
    def _reset_due(tx):
        for t in tx.progress.review_queue:
            t.due_at = now - 900
        tx.touch()

    lstore.mutate("calc_p03", _reset_due)

    prepared = asyncio.run(
        prepare_daily_learning_session(store, timezone="UTC", now=now)
    )
    # Both kp_rolle (reused older card!) and kp_lagrange (freshly synthesized card!) are inline in Phase 1!
    assert prepared["counts"]["mastery"] == 2
    assert e_older["id"] in prepared["entry_ids"]
    assert e_recent["id"] not in prepared["entry_ids"]
    assert len(prepared["questions"]) == 2
    # Zero native chat sidebar pollution (`imported_*` sessions are excluded)
    assert asyncio.run(store.list_sessions()) == []

    # Phase 2 New Learning points to unmastered KP!
    p2 = prepared["phase2_new_lesson"]
    assert p2 is not None
    assert p2["path_id"] == "calc_p03"
    assert p2["kp_id"] in {"kp_rolle", "kp_lagrange", "kp_cauchy"}

    # Reviewing the synthesized kp_lagrange card advances LearningStore's review_queue!
    lag_id = [eid for eid in prepared["entry_ids"] if eid != e_older["id"]][0]
    lag_entry = asyncio.run(store.get_notebook_entry(lag_id))
    repo = PracticeStore(store.db_path)
    lag_state = repo.state(lag_id)
    repo.review(
        lag_id,
        "req_p03_lagrange_01",
        lag_state["version"],
        "good",
        lag_entry["correct_answer"],
        now=now,
    )
    reloaded = lstore.load("calc_p03")
    lag_task = [t for t in reloaded.review_queue if t.knowledge_point_id == "kp_lagrange"][0]
    assert lag_task.due_at > now


def test_fresh_install_with_seeded_unseen_kcs_returns_empty_mastery_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A brand-new learner with seeded cognitive_kcs priors (0 attempts, 0 due cards)
    must not see bogus 'weak KC' percentages on the Today Review page."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    store = SQLiteSessionStore(tmp_path / "fresh-learner.db")
    PracticeStore(store.db_path)
    now = 1_780_000_000.0
    with sqlite3.connect(store.db_path) as conn:
        from deeptutor.services.practice.learner_model import ensure_kc_registry_table

        ensure_kc_registry_table(conn)
        conn.execute(
            """INSERT OR IGNORE INTO cognitive_kcs
               (user_id, workspace_id, kc_id, display_name, initial_prior, status, created_at, updated_at)
               VALUES ('local', 'default', 'j_math.m1.right_triangle', '已知直角三角形两边求第三边', 0.13, 'active', ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT OR IGNORE INTO cognitive_kcs
               (user_id, workspace_id, kc_id, display_name, initial_prior, status, created_at, updated_at)
               VALUES ('local', 'default', 'h_chem.m2.ksp', '沉淀转化实质 K_sp', 0.25, 'active', ?, ?)""",
            (now, now),
        )
        conn.commit()

    uq = get_unified_today_queue(store.db_path, timezone="UTC", now=now)
    assert uq["total_due"] == 0
    assert uq["kc_mastery_summary"] == []


