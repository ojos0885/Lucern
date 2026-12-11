from __future__ import annotations

import sqlite3
import time

import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    ReviewTask,
)
from deeptutor.learning.policy import is_assessed_mastered, map_summary, next_objective
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.practice.scheduler import DAY, compute_target_pace_ms
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _seed_notebook_card(
    db_path,
    *,
    question_id: str,
    question: str,
    options: dict[str, str],
    correct_answer: str,
    mastery_path_id: str = "",
    knowledge_point_id: str = "",
) -> int:
    store = SQLiteSessionStore(db_path=db_path)
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        store._upsert_notebook_entries_in_conn(
            conn,
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "r69_p1_seed",
                    "turn_id": "seed_turn",
                    "question_id": question_id,
                    "source": "mastery_path" if mastery_path_id else "deep_question",
                    "assessment_type": "quiz",
                    "result": "correct",
                    "is_correct": True,
                    "question": question,
                    "question_type": "choice",
                    "options": options,
                    "user_answer": correct_answer,
                    "correct_answer": correct_answer,
                    "explanation": "标准解析。",
                    "mastery_path_id": mastery_path_id,
                    "knowledge_point_id": knowledge_point_id,
                }
            ],
        )
        row = conn.execute(
            "SELECT id FROM notebook_entries WHERE question_id = ?",
            (question_id,),
        ).fetchone()
        assert row is not None
        return int(row[0])


def test_two_tier_daily_review_lapse_syncs_to_learning_store_without_first_lapse_hijack(
    tmp_path, monkeypatch
):
    """Round 69 P1 (Q5):
    - 1st Daily Review lapse marks amber `decay_warning` + active `ErrorRecord` WITHOUT revoking
      `is_assessed_mastered` or hijacking `next_objective` away from the current forward chapter.
    - Subsequent independent pass clears `decay_warning` and graduates `ErrorRecord`.
    - >= 2 consecutive Daily Review lapses revoke `is_assessed_mastered` for both quantitative
      (`PROCEDURE`/`MEMORY`) and qualitative (`CONCEPT`) KPs."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "r69_q5.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    now = 1_780_000_000.0
    path_id = "path_calc_r69"
    lstore = LearningStore(root=tmp_path / "learning")
    monkeypatch.setattr(
        "deeptutor.learning.storage.LearningStore",
        lambda *args, **kwargs: LearningStore(root=tmp_path / "learning"),
    )

    kp_proc = KnowledgePoint(
        id="kp_ch1_proc", module_id="mod_1", name="定积分换元法计算", type=KnowledgeType.PROCEDURE
    )
    kp_concept = KnowledgePoint(
        id="kp_ch1_concept", module_id="mod_1", name="微积分基本定理直觉", type=KnowledgeType.CONCEPT
    )
    kp_ch2 = KnowledgePoint(
        id="kp_ch2_forward", module_id="mod_2", name="多元偏导数与链式法则", type=KnowledgeType.PROCEDURE
    )

    prog = LearningProgress(
        book_id=path_id,
        name="高等数学进阶路径",
        modules=[
            LearningModule(id="mod_1", name="第一章 积分", order=1, knowledge_points=[kp_proc, kp_concept]),
            LearningModule(id="mod_2", name="第二章 多元微分", order=2, knowledge_points=[kp_ch2]),
        ],
        mastery_levels={"kp_ch1_proc": 0.95},
        qualitative_mastery={"kp_ch1_concept": True},
        knowledge_types={
            "kp_ch1_proc": KnowledgeType.PROCEDURE,
            "kp_ch1_concept": KnowledgeType.CONCEPT,
            "kp_ch2_forward": KnowledgeType.PROCEDURE,
        },
        repetition_states={
            "kp_ch1_proc": RepetitionState(
                interval_index=2,
                next_review_at=now - 3600,
                stability=7.0,
                review_count=2,
                last_review_at=now - 7 * DAY,
                last_scheduled_at=now - 7 * DAY,
            ),
            "kp_ch1_concept": RepetitionState(
                interval_index=2,
                next_review_at=now - 3600,
                stability=7.0,
                review_count=2,
                last_review_at=now - 7 * DAY,
                last_scheduled_at=now - 7 * DAY,
            ),
        },
        review_queue=[
            ReviewTask(
                id="rt_proc",
                knowledge_point_id="kp_ch1_proc",
                knowledge_type=KnowledgeType.PROCEDURE,
                due_at=now - 3600,
                priority=4,
                state=RepetitionState(next_review_at=now - 3600, stability=7.0),
            ),
            ReviewTask(
                id="rt_concept",
                knowledge_point_id="kp_ch1_concept",
                knowledge_type=KnowledgeType.CONCEPT,
                due_at=now + 5 * DAY,
                priority=3,
                state=RepetitionState(next_review_at=now + 5 * DAY, stability=7.0),
            ),
        ],
    )
    lstore.save(prog)

    proc_card_id = _seed_notebook_card(
        db_path,
        question_id="q_proc_1",
        question="计算定积分 \\int_0^1 2x dx 的值为多少？",
        options={"A": "1", "B": "2", "C": "0", "D": "1/2"},
        correct_answer="A",
        mastery_path_id=path_id,
        knowledge_point_id="kp_ch1_proc",
    )
    concept_card_id = _seed_notebook_card(
        db_path,
        question_id="q_concept_1",
        question="牛顿-莱布尼茨公式将定积分与变上限积分的哪一性质联系起来？",
        options={"A": "原函数导数", "B": "矩阵秩", "C": "样本方差", "D": "泰勒余项"},
        correct_answer="A",
        mastery_path_id=path_id,
        knowledge_point_id="kp_ch1_concept",
    )

    pstore = PracticeStore(db_path)

    # 1. First Daily Review lapse on `kp_ch1_proc`
    st0 = pstore.state(proc_card_id)
    out1 = pstore.review(
        proc_card_id,
        "req_r69_q5_lapse_0001",
        st0["version"],
        "again",
        "B",
        now=now,
    )
    assert out1["correct"] is False
    assert out1.get("mastery_sync", {}).get("tier") == "decay_warning"
    replay = pstore.review(
        proc_card_id, "req_r69_q5_lapse_0001", st0["version"], "again", "B", now=now,
    )
    assert replay["mastery_sync"] == out1["mastery_sync"]

    after_1 = lstore.load(path_id)
    assert after_1 is not None
    assert after_1.review_decay_warnings.get("kp_ch1_proc") == 1
    assert any(
        e.knowledge_point_id == "kp_ch1_proc" and e.status == "active"
        for e in after_1.error_records
    )
    # Tier 1 MUST NOT revoke mastery or yank `next_objective` away from Chapter 2!
    assert is_assessed_mastered(after_1, kp_proc) is True
    step_after_1 = next_objective(after_1, now=now)
    assert step_after_1.knowledge_point_id == "kp_ch2_forward"
    summary_1 = map_summary(after_1, now=now)
    ch1_kps_1 = {k["id"]: k for k in summary_1["modules"][0]["knowledge_points"]}
    assert ch1_kps_1["kp_ch1_proc"]["decay_warning"] is True
    assert ch1_kps_1["kp_ch1_proc"]["review_lapse_streak"] == 1
    assert ch1_kps_1["kp_ch1_proc"]["status"] == "mastered"

    # 2. Independent pass on `kp_ch1_proc` clears the 1st-lapse warning & graduates ErrorRecord
    st1 = pstore.state(proc_card_id)
    out_recover = pstore.review(
        proc_card_id,
        "req_r69_q5_recover_001",
        st1["version"],
        "good",
        "A",
        now=now + DAY,
    )
    assert out_recover["correct"] is True
    after_recover = lstore.load(path_id)
    assert after_recover is not None
    assert "kp_ch1_proc" not in after_recover.review_decay_warnings
    assert all(
        e.status == "graduated"
        for e in after_recover.error_records
        if e.id == "rev_lapse_kp_ch1_proc"
    )

    # 3. Two consecutive review lapses on `kp_ch1_proc` (quantitative) AND `kp_ch1_concept` (qualitative)
    for idx in (1, 2):
        st_p = pstore.state(proc_card_id)
        pstore.review(
            proc_card_id,
            f"req_r69_q5_proc_consec_{idx:04d}",
            st_p["version"],
            "again",
            "C",
            now=now + (2 + idx) * DAY,
        )
        st_c = pstore.state(concept_card_id)
        pstore.review(
            concept_card_id,
            f"req_r69_q5_conc_consec_{idx:04d}",
            st_c["version"],
            "again",
            "D",
            now=now + (2 + idx) * DAY,
        )

    after_2 = lstore.load(path_id)
    assert after_2 is not None
    assert after_2.review_decay_warnings.get("kp_ch1_proc") == 2
    assert after_2.review_decay_warnings.get("kp_ch1_concept") == 2
    assert is_assessed_mastered(after_2, kp_proc) is False
    assert is_assessed_mastered(after_2, kp_concept) is False
    assert after_2.mastery_levels["kp_ch1_proc"] <= 0.65
    assert after_2.qualitative_mastery["kp_ch1_concept"] is False

    # Undo only the second lapse, preserving the first warning and the other
    # knowledge point's more recent learning updates on the same path.
    pstore.undo(proc_card_id, "req_r69_q5_proc_consec_0002", now=now + 4 * DAY + 1)
    restored = lstore.load(path_id)
    assert restored is not None
    assert restored.review_decay_warnings["kp_ch1_proc"] == 1
    assert is_assessed_mastered(restored, kp_proc) is True
    assert is_assessed_mastered(restored, kp_concept) is False


def test_response_time_fluency_modulation_bkt_discount_and_one_click_override(
    tmp_path, monkeypatch
):
    """Round 69 P1 (Q6):
    - Auto-graded correct answer taking `> 2.0x` target pace modulates `good -> hard`
      (`fluency_modulated=True`, `fluency_state='slow_correct'`) and discounts BKT `p_learn`.
    - 1-click `override_fluency_modulation` restores the exact normal `good` interval & BKT score.
    - Manual self-rating (`manual_rating=True`) 100% honors user rating without modulation."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "r69_q6.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    now = 1_780_100_000.0
    fast_id = _seed_notebook_card(
        db_path,
        question_id="q_fast_1",
        question="若 P(A)=0.5, P(B|A)=0.4，求 P(AB)。",
        options={"A": "0.2", "B": "0.9", "C": "0.1", "D": "0.5"},
        correct_answer="A",
        knowledge_point_id="kc_fluent_fast",
    )
    slow_id = _seed_notebook_card(
        db_path,
        question_id="q_slow_1",
        question="若 P(A)=0.6, P(B|A)=0.5，求 P(AB)。",
        options={"A": "0.3", "B": "0.8", "C": "0.2", "D": "0.6"},
        correct_answer="A",
        knowledge_point_id="kc_fluent_slow",
    )
    manual_id = _seed_notebook_card(
        db_path,
        question_id="q_manual_1",
        question="简述条件概率与独立事件的本质区别。",
        options={},
        correct_answer="",
        knowledge_point_id="kc_manual_rate",
    )

    pstore = PracticeStore(db_path)

    # Give `fast_id` and `slow_id` identical Day-0 baseline passes
    pstore.review(
        fast_id,
        "req_r69_q6_seed_fast_01",
        pstore.state(fast_id)["version"],
        "good",
        "A",
        now=now - 3 * DAY,
        response_time_ms=10_000,
    )
    pstore.review(
        slow_id,
        "req_r69_q6_seed_slow_01",
        pstore.state(slow_id)["version"],
        "good",
        "A",
        now=now - 3 * DAY,
        response_time_ms=10_000,
    )

    pace_ms = compute_target_pace_ms({"question_type": "choice", "question": "若 P(A)=0.6, P(B|A)=0.5，求 P(AB)。"})
    assert 30_000 <= pace_ms <= 50_000

    # Fast review (`12s` << `2.0 * pace_ms`) -> normal `good`
    out_fast = pstore.review(
        fast_id,
        "req_r69_q6_eval_fast_02",
        pstore.state(fast_id)["version"],
        "good",
        "A",
        now=now,
        response_time_ms=12_000,
    )
    assert out_fast["rating"] == "good"
    assert not out_fast.get("fluency_modulated")
    assert out_fast.get("fluency_state") == "fluent_correct"

    # Slow review (`95s` > `2.0 * pace_ms`) -> modulated `good -> hard`
    out_slow = pstore.review(
        slow_id,
        "req_r69_q6_eval_slow_02",
        pstore.state(slow_id)["version"],
        "good",
        "A",
        now=now,
        response_time_ms=95_000,
    )
    assert out_slow["rating"] == "hard"
    assert out_slow["requested_rating"] == "good"
    assert out_slow["fluency_modulated"] is True
    assert out_slow["fluency_state"] == "slow_correct"
    assert out_slow["interval_days"] < out_fast["interval_days"]
    assert out_slow["normal_interval_days"] == pytest.approx(out_fast["interval_days"], rel=0.1)

    with pytest.raises(ReviewConflict):
        pstore.review(slow_id, "req_r69_q6_eval_slow_02", 0, "hard", "A", now=now)

    with sqlite3.connect(db_path) as conn:
        rt_row = conn.execute(
            "SELECT response_time_ms FROM practice_review_events WHERE request_id = ?",
            ("req_r69_q6_eval_slow_02",),
        ).fetchone()
        assert rt_row is not None and int(rt_row[0]) == 95_000

    # BKT mastery reflects slower learning gain on `slow_correct`
    from deeptutor.services.practice.learner_model import resolve_canonical_kc_id

    slow_kc, _ = resolve_canonical_kc_id(db_path, raw_tag="kc_fluent_slow")
    fast_kc, _ = resolve_canonical_kc_id(db_path, raw_tag="kc_fluent_fast")
    bkt_before_override = compute_kc_mastery_states(db_path, now=now)
    assert bkt_before_override[slow_kc]["p_mastery"] < bkt_before_override[fast_kc]["p_mastery"]

    # 1-Click Override (`按正常间隔记录`) restores normal `good` schedule & BKT parity!
    overridden = pstore.override_fluency_modulation(
        slow_id,
        "req_r69_q6_eval_slow_02",
        now=now + 2.0,
    )
    assert overridden["rating"] == "good"
    assert overridden["fluency_modulated"] is False
    assert overridden["fluency_overridden"] is True
    assert overridden["interval_days"] == pytest.approx(out_slow["normal_interval_days"])

    bkt_after_override = compute_kc_mastery_states(db_path, now=now + 2.0)
    assert bkt_after_override[slow_kc]["p_mastery"] == pytest.approx(
        bkt_after_override[fast_kc]["p_mastery"],
        abs=0.005,
    )

    assert pstore.undo(slow_id, "req_r69_q6_eval_slow_02", now=now + 3.0)["undone"]
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT response_time FROM notebook_entries WHERE id=?", (slow_id,),
        ).fetchone()[0] == 10.0

    # Manual self-rating (`manual_rating=True`) 100% honors user rating even at 120s
    out_manual = pstore.review(
        manual_id,
        "req_r69_q6_manual_0001",
        pstore.state(manual_id)["version"],
        "good",
        "我的自评口述回答",
        now=now,
        response_time_ms=120_000,
        manual_rating=True,
    )
    assert out_manual["rating"] == "good"
    assert not out_manual.get("fluency_modulated")


def test_practice_api_review_and_fluency_override_endpoints(tmp_path, monkeypatch):
    """Verify FastAPI `/questions/{id}/review` (`response_time_ms`) + `/fluency-override` contract."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from deeptutor.api.routers.practice import router as practice_router

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "data" / "r69_api.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.get_sqlite_session_store",
        lambda: store,
    )

    card_id = _seed_notebook_card(
        db_path,
        question_id="q_api_fluency_1",
        question="若矩阵 A 可逆，则 det(A) 满足什么条件？",
        options={"A": "不等于 0", "B": "等于 0", "C": "小于 0", "D": "无穷大"},
        correct_answer="A",
        knowledge_point_id="kc_api_fluency",
    )

    app = FastAPI()
    app.include_router(practice_router, prefix="/api/practice")
    client = TestClient(app)

    q_res = client.get(f"/api/practice/questions/{card_id}")
    assert q_res.status_code == 200
    ver = q_res.json()["state"]["version"]

    rev_res = client.post(
        f"/api/practice/questions/{card_id}/review",
        json={
            "request_id": "req_api_fluency_00001",
            "version": ver,
            "rating": "good",
            "answer": "A",
            "response_time_ms": 98_000,
            "manual_rating": False,
            "timezone": "UTC",
        },
    )
    assert rev_res.status_code == 200
    body = rev_res.json()
    assert body["fluency_modulated"] is True
    assert body["rating"] == "hard"
    modulated_ivl = body["interval_days"]

    ov_res = client.post(
        f"/api/practice/questions/{card_id}/fluency-override",
        json={"request_id": "req_api_fluency_00001"},
    )
    assert ov_res.status_code == 200
    ov_body = ov_res.json()
    assert ov_body["rating"] == "good"
    assert ov_body["fluency_modulated"] is False
    assert ov_body["fluency_overridden"] is True
    assert ov_body["interval_days"] > modulated_ivl

