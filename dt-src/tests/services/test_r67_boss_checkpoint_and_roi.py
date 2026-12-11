"""Round 67 P1.2 (Q10): Soft-Gated 5-Minute Chapter Boss Checkpoint & Top-3 ROI Weaknesses."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.services.practice.chapter_checkpoint import (
    compute_top_roi_weaknesses,
    list_module_checkpoint_badges,
    start_chapter_checkpoint,
    submit_chapter_checkpoint,
)
from deeptutor.services.practice.closed_loop_engine import get_closed_loop_stats
from deeptutor.services.practice.learner_model import ensure_kc_registry_table
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests.cognition_assertions import persisted_kc


@pytest.mark.asyncio
async def test_r67_p12_chapter_boss_checkpoint_soft_gate_unseen_transfer_and_gold_badge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q10a:
    - Generates 5 zero-hint interleaved questions across module KCs, with >= 1 unseen transfer item.
    - < 80% does NOT lock downstream modules and queues missed questions directly into Phase-1 (`due_at <= now`).
    - >= 80% (within 5 min) awards `verified_chapter_mastery=True` and lights up `list_module_checkpoint_badges`.
    """
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    learning_dir = tmp_path / "learning"
    monkeypatch.setattr(learning_storage, "LearningStore", lambda base_dir=learning_dir: learning_storage._ORIG_LS(base_dir)) if hasattr(learning_storage, "_ORIG_LS") else None

    orig_ls = learning_storage.LearningStore
    monkeypatch.setattr(learning_storage, "LearningStore", lambda base_dir=learning_dir: orig_ls(base_dir))

    lstore = learning_storage.LearningStore()
    prog = LearningProgress(
        book_id="linalg_boss_r67",
        name="线性代数核心通关",
        modules=[
            LearningModule(
                id="mod_eigen",
                name="行列式与特征值",
                objective="独立计算三角矩阵行列式与特征值迹",
                order=0,
                knowledge_points=[
                    KnowledgePoint(id="kp_det", module_id="mod_eigen", name="上三角矩阵行列式", type=KnowledgeType.PROCEDURE),
                    KnowledgePoint(id="kp_eig", module_id="mod_eigen", name="矩阵特征值与迹", type=KnowledgeType.PROCEDURE),
                ],
            ),
            LearningModule(
                id="mod_svd",
                name="奇异值分解",
                objective="掌握正交对角化与 SVD",
                order=1,
                knowledge_points=[
                    KnowledgePoint(id="kp_svd", module_id="mod_svd", name="奇异值几何意义", type=KnowledgeType.CONCEPT),
                ],
            ),
        ],
    )
    lstore.save(prog)

    store = SQLiteSessionStore(db_path=tmp_path / "p12_boss.db")

    with pytest.raises(ValueError, match="enough"):
        start_chapter_checkpoint(store.db_path, path_id=prog.book_id, module_id="mod_svd", language="en")

    # 1. Start checkpoint -> 5 questions, zero hints, >= 1 unseen transfer item, zero expected_answer leaked
    started = start_chapter_checkpoint(
        store.db_path,
        path_id="linalg_boss_r67",
        module_id="mod_eigen",
        language="zh",
    )
    assert started["hints_enabled"] is False
    assert started["time_limit_sec"] == 300
    assert len(started["questions"]) == 5
    assert started["unseen_transfer_count"] >= 1
    assert any(q["is_unseen_transfer"] for q in started["questions"])
    assert all("expected_answer" not in q for q in started["questions"])

    # 2. Fail attempt (0/5) -> next_module_locked is False, 5 misses queued into Phase-1 (`imported_boss_*`)
    fail_res = await submit_chapter_checkpoint(
        store,
        started["checkpoint_id"],
        answers={},
        elapsed_sec=120,
        language="zh",
    )
    assert fail_res["passed"] is False
    assert fail_res["verified_chapter_mastery"] is False
    assert fail_res["next_module_locked"] is False
    assert fail_res["queued_phase1_count"] == 5

    replays = await asyncio.gather(
        *(
            submit_chapter_checkpoint(store, started["checkpoint_id"], answers={}, elapsed_sec=360)
            for _ in range(2)
        )
    )
    assert replays == [fail_res, fail_res]

    with sqlite3.connect(store.db_path) as conn:
        due_cnt = conn.execute(
            "SELECT COUNT(*) FROM practice_review_state WHERE is_mistake = 1 AND due_at <= ?",
            (time.time() + 1.0,),
        ).fetchone()[0]
        assert due_cnt == 5
        assert conn.execute("SELECT MAX(lapses) FROM practice_review_state").fetchone()[0] == 1

    # 3. Start second checkpoint & answer >= 4/5 (all 5) accurately within 5 min -> unlocks gold badge!
    started2 = start_chapter_checkpoint(
        store.db_path,
        path_id="linalg_boss_r67",
        module_id="mod_eigen",
        language="zh",
    )
    with sqlite3.connect(store.db_path) as conn:
        raw_qs = __import__("json").loads(
            conn.execute(
                "SELECT questions_json FROM practice_chapter_checkpoints WHERE checkpoint_id = ?",
                (started2["checkpoint_id"],),
            ).fetchone()[0]
        )
    right_answers = {q["item_id"]: q["expected_answer"] for q in raw_qs[:4]}
    right_answers[raw_qs[4]["item_id"]] = "wrong"

    pass_res = await submit_chapter_checkpoint(
        store,
        started2["checkpoint_id"],
        answers=right_answers,
        elapsed_sec=185,
        language="zh",
    )
    assert pass_res["score_pct"] == 80.0
    assert pass_res["passed"] is True
    assert pass_res["verified_chapter_mastery"] is True

    badges = list_module_checkpoint_badges(store.db_path, "linalg_boss_r67")
    assert badges["mod_eigen"]["passed"] is True
    assert badges["mod_eigen"]["best_score_pct"] == 80.0


@pytest.mark.asyncio
async def test_r67_p12_top_roi_weaknesses_ranks_decaying_high_lapse_kcs_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q10b: `compute_top_roi_weaknesses` & `get_closed_loop_stats` surface Top-3 highest-ROI KCs."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    store = SQLiteSessionStore(db_path=tmp_path / "p12_roi.db")
    now = time.time()

    await store.ensure_notebook_session("imported_roi", "ROI Ranking")
    await store.upsert_notebook_entries(
        "imported_roi",
        [
            {
                "question_id": "q_high_roi",
                "question": "换元积分上下限变换",
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": "e - 1",
                "knowledge_point_id": "kc_high_roi",
            },
            {
                "question_id": "q_mid_roi",
                "question": "分部积分符号法则",
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": "1",
                "knowledge_point_id": "kc_mid_roi",
            },
        ],
    )
    with sqlite3.connect(store.db_path) as conn:
        ensure_kc_registry_table(conn)
        initialize_practice(conn)
        conn.execute(
            "UPDATE cognitive_kcs SET display_name=?,updated_at=?,initial_prior=? WHERE kc_id=?",
            ("换元积分区间同步", now, 0.20, persisted_kc(store.db_path, "kc_high_roi")),
        )
        conn.execute(
            "UPDATE cognitive_kcs SET display_name=?,updated_at=?,initial_prior=? WHERE kc_id=?",
            ("分部积分负号核验", now, 0.55, persisted_kc(store.db_path, "kc_mid_roi")),
        )
        ids = [r[0] for r in conn.execute("SELECT id FROM notebook_entries ORDER BY id ASC").fetchall()]
        # kc_high_roi: overdue by 10 days, 4 lapses!
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at, version) VALUES (?, 1, ?, ?, 1.0, 2.1, 0, 4, 5, ?, 1)",
            (ids[0], now - 12 * DAY, now - 10 * DAY, now - 11 * DAY),
        )
        # kc_mid_roi: recently reviewed, 0 lapses
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at, version) VALUES (?, 0, ?, ?, 5.0, 2.5, 1, 0, 2, ?, 1)",
            (ids[1], now - 2 * DAY, now + 3 * DAY, now - 1 * DAY),
        )
        conn.commit()

    top_roi = compute_top_roi_weaknesses(store.db_path, limit=3, now=now)
    assert len(top_roi) == 2
    assert top_roi[0]["kc_id"] == persisted_kc(store.db_path, "kc_high_roi")
    assert top_roi[0]["kc_label"] == "换元积分区间同步"
    assert top_roi[0]["roi_score"] > top_roi[1]["roi_score"]

    stats = get_closed_loop_stats(store.db_path)
    assert stats["top_roi_weaknesses"][0]["kc_id"] == persisted_kc(store.db_path, "kc_high_roi")
