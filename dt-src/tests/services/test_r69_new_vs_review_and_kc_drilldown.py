"""Round 69 P0.1 (Q3 + Q4): Anki V3 New-vs-Review Queue Separation, Workload Protection,
FSRS Fuzz Load Balancing, and Portable Fine-Grained Sub-Skill KC Drill-Down."""

from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from deeptutor.services.practice.daily_session import prepare_daily_learning_session
from deeptutor.services.practice.importing import normalize_question
from deeptutor.services.practice.learner_model import (
    assign_canonical_kc_in_conn,
    backfill_missing_kcs,
    get_unified_today_queue,
    list_canonical_kcs,
    retag_entry_kc,
)
from deeptutor.services.practice.scheduler import DAY, save_study_target
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _build_mixed_200_bank() -> list[dict]:
    templates = [
        ("计算定积分 $\\int_0^1 2x e^{{x^2}} dx$ 的换元积分值（第 {i} 题）", "高等数学"),
        ("设三阶实对称矩阵 A 的特征值为 1, 2, {i}，求正交对角化后的迹", "线性代数"),
        ("已知事件 A 与 B 满足条件概率 P(B|A)=0.6，用全概率与贝叶斯公式求后验概率 #{i}", "概率论"),
        ("从所给的四个选项中，选择最合适的一个填入问号处使立体图形对称轴数量呈规律 #{i}", "GongkaoNaoku"),
        ("依次填入画横线部分最恰当的一项是（成语使用辨析 #{i}）", "言语理解与表达"),
        ("以下哪项如果为真，最能削弱上述专家的论证前提 #{i}？", "判断推理"),
        ("2025年同比基期量与同比增长率计算题 #{i}", "资料分析"),
        ("一般纳税人销售货物发生增值税销项税额与进项税额抵扣 #{i}", "会计"),
    ]
    out: list[dict] = []
    for i in range(200):
        stem_tpl, raw_tag = templates[i % len(templates)]
        out.append(
            normalize_question(
                {
                    "question": stem_tpl.format(i=i + 1),
                    "A": "选项A",
                    "B": "选项B",
                    "C": "选项C",
                    "D": "选项D",
                    "answer": "B",
                    "tags": raw_tag,
                }
            )
        )
    return out


def test_r69_p01_bank_import_zero_day1_due_and_priority_inversion_fixed(tmp_path: Path, monkeypatch):
    """Q3: Importing 200 `target='bank'` cards sets `due==0` (zero fake red badge), paces 15/day,
    and NEVER lets R=1.0 unseen bank cards starve real decaying FSRS reviews (`R ≈ 0.85`)."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_home"))
    db_path = tmp_path / "study.db"
    store = SQLiteSessionStore(db_path)
    repo = PracticeStore(db_path)
    now = 1_780_000_000.0

    save_study_target(daily_budget=20, new_cards_per_day=15, timezone="UTC", now=now)

    token = repo.stage_import("GongkaoNaoku.json", "bank", _build_mixed_200_bank())
    committed = repo.commit_import(token, include_entry_ids=True)
    assert committed["created"] == 200
    bank_ids = set(committed["entry_ids"])

    # 1. Day-1 overview & unified today queue: due == 0, unseen_bank_total == 200, new_available == 15
    ov = repo.overview("UTC", now=now)
    assert ov["total"] == 200
    assert ov["due"] == 0
    assert ov["overdue"] == 0
    assert ov["unseen_bank_total"] == 200
    assert ov["new_available"] == 15
    assert ov["new_throttled_by_reviews"] is False

    uq = get_unified_today_queue(db_path, timezone="UTC", now=now)
    assert uq["total_due"] == 0  # Sidebar numeric badge strictly counts real due reviews!
    assert uq["new_available"] == 15
    assert uq["unseen_bank_total"] == 200

    # 2. Paced new queue returns exactly 15 interleaved items with < 10% adjacent same-KC collisions
    q_initial = repo.queue("UTC", limit=20, now=now)
    assert len(q_initial) == 15
    with closing(sqlite3.connect(db_path)) as conn:
        kps = [
            conn.execute("SELECT knowledge_point_id FROM notebook_entries WHERE id=?", (eid,)).fetchone()[0]
            for eid in q_initial
        ]
    adjacent_same = sum(1 for a, b in zip(kps, kps[1:]) if a == b)
    assert adjacent_same == 0

    # 3. Seed 5 real decaying FSRS review cards (`review_count=2`, `R ≈ 0.86`)
    due_seed_items = [
        {
            "question_id": f"cliff_{idx}",
            "question": f"已学到期复习题 {idx}：求极限 $\\lim_{{x\\to 0}} \\frac{{\\sin x}}{{x}}$",
            "question_type": "single_choice",
            "options": {"A": "0", "B": "1"},
            "correct_answer": "B",
            "is_correct": False,
        }
        for idx in range(5)
    ]
    asyncio.run(store.ensure_notebook_session("chap1", "第一章复习"))
    asyncio.run(store.upsert_notebook_entries("chap1", due_seed_items))
    due_ids = [
        asyncio.run(store.find_notebook_entry("chap1", f"cliff_{idx}"))["id"]
        for idx in range(5)
    ]
    with repo.connect() as conn:
        initialize_practice(conn)
        for idx, eid in enumerate(due_ids):
            conn.execute(
                """UPDATE practice_review_state
                   SET due_at=?, interval_days=5.0, review_count=2, last_review_at=?
                   WHERE entry_id=?""",
                (now - (idx + 1) * 3600, now - 6.5 * DAY, eid),
            )

    ov_with_due = repo.overview("UTC", now=now)
    assert ov_with_due["due"] == 5
    assert ov_with_due["new_available"] == 15  # min(15, 20 - 5) == 15
    assert get_unified_today_queue(db_path, timezone="UTC", now=now)["total_due"] == 5

    q_mixed = repo.queue("UTC", limit=10, now=now)
    assert len(q_mixed) == 10
    # FIRST 5 MUST BE 100% REAL DECAYING FSRS REVIEWS — zero starvation by R=1.0 bank items!
    assert set(q_mixed[:5]) == set(due_ids)
    assert all(eid in bank_ids for eid in q_mixed[5:])


def test_due_cards_with_review_history_keep_priority_over_older_unreviewed_items(tmp_path: Path):
    store = SQLiteSessionStore(tmp_path / "queue-priority.db")
    repo = PracticeStore(store.db_path)
    now = 1_780_000_000.0
    with repo.connect() as conn:
        store._upsert_notebook_entries_in_conn(
            conn,
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "queue-priority",
                    "question_id": f"card-{index}",
                    "question": f"Review queue fixture {index}",
                    "question_type": "single_choice",
                    "options": {"A": "Yes", "B": "No"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "kc_reviewed" if index >= 81 else "kc_unreviewed",
                }
                for index in range(83)
            ],
        )
        reviewed = [
            int(row[0]) for row in conn.execute(
                "SELECT id FROM notebook_entries WHERE question_id IN ('card-81', 'card-82') ORDER BY id"
            )
        ]
        conn.execute("UPDATE practice_review_state SET due_at=?", (now - 2 * DAY,))
        conn.executemany(
            "UPDATE practice_review_state SET due_at=?, review_count=1, last_review_at=? WHERE entry_id=?",
            [(now - 60, now - DAY, entry_id) for entry_id in reviewed],
        )

    assert set(repo.queue("UTC", limit=2, now=now, due_only=True)) == set(reviewed)
    with repo.connect() as conn:
        conn.execute("UPDATE practice_review_state SET due_at=? WHERE review_count=0", (now - 10,))
    assert set(repo.queue("UTC", limit=2, now=now, due_only=True)) == set(reviewed)


def test_r69_p01_workload_throttling_and_extra_new_boost(tmp_path: Path, monkeypatch):
    """Q3: When due reviews >= daily_budget, automatic new-card injection pauses until cleared
    or explicitly boosted via `+15 extra new`."""
    monkeypatch.setattr(
        "deeptutor.services.cognition.preferences.get_sqlite_session_store", lambda: store
    )
    db_path = tmp_path / "throttle.db"
    store = SQLiteSessionStore(db_path)
    repo = PracticeStore(db_path)
    now = 1_780_100_000.0

    save_study_target(daily_budget=10, new_cards_per_day=15, timezone="UTC", now=now)
    token = repo.stage_import("chapter_02_bank.json", "bank", _build_mixed_200_bank()[:40])
    repo.commit_import(token)

    # Seed 12 due reviews (>= daily_budget=10)
    asyncio.run(store.ensure_notebook_session("s_due", "Due Session"))
    items = [
        {
            "question_id": f"d_{i}",
            "question": f"Due card {i}",
            "question_type": "single_choice",
            "options": {"A": "1", "B": "2"},
            "correct_answer": "B",
            "is_correct": False,
        }
        for i in range(12)
    ]
    asyncio.run(store.upsert_notebook_entries("s_due", items))
    due_ids = [asyncio.run(store.find_notebook_entry("s_due", f"d_{i}"))["id"] for i in range(12)]
    with repo.connect() as conn:
        initialize_practice(conn)
        for eid in due_ids:
            conn.execute(
                "UPDATE practice_review_state SET due_at=?, review_count=1, last_review_at=? WHERE entry_id=?",
                (now - 600, now - 2 * DAY, eid),
            )

    ov_throttled = repo.overview("UTC", now=now)
    assert ov_throttled["due"] == 12
    assert ov_throttled["new_available"] == 0
    assert ov_throttled["new_throttled_by_reviews"] is True
    assert set(repo.queue("UTC", limit=10, now=now)).issubset(set(due_ids))

    # User clicks "+ 加练 15 道新题" -> unlocks 15 extra new items today!
    save_study_target(add_extra_new_today=15, timezone="UTC", now=now)
    ov_boosted = repo.overview("UTC", now=now)
    assert ov_boosted["new_available"] == 15
    assert ov_boosted["new_throttled_by_reviews"] is False

    prepared = asyncio.run(prepare_daily_learning_session(store, timezone="UTC", now=now))
    assert prepared["total_due"] == 12
    assert prepared["counts"]["new_bank"] == 13  # base_budget(10) + extra(15) - due(12) = 13


def test_r69_p01_fsrs_fuzz_load_balancer_smooths_batch_clumps(tmp_path: Path, monkeypatch):
    """FSRS Fuzz Load Balancer spreads same-day batch reviews across neighboring days in [0.92*I, 1.08*I]."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_fuzz"))
    db_path = tmp_path / "fuzz.db"
    store = SQLiteSessionStore(db_path)
    repo = PracticeStore(db_path)
    now = 1_780_200_000.0

    asyncio.run(store.ensure_notebook_session("fuzz_s", "Fuzz"))
    items = [
        {
            "question_id": f"fz_{i}",
            "question": f"Fuzz item {i}",
            "question_type": "single_choice",
            "options": {"A": "wrong", "B": "right"},
            "correct_answer": "B",
            "is_correct": False,
        }
        for i in range(8)
    ]
    asyncio.run(store.upsert_notebook_entries("fuzz_s", items))
    eids = [asyncio.run(store.find_notebook_entry("fuzz_s", f"fz_{i}"))["id"] for i in range(8)]
    with repo.connect() as conn:
        initialize_practice(conn)
        for eid in eids:
            conn.execute(
                """UPDATE practice_review_state
                   SET interval_days=10.0, ease=2.5, review_count=3, last_review_at=?, due_at=?
                   WHERE entry_id=?""",
                (now - 10.0 * DAY, now - 60, eid),
            )

    due_day_buckets = set()
    for idx, eid in enumerate(eids):
        st = repo.state(eid)
        out = repo.review(eid, f"fuzz_req_{idx:08d}", st["version"], "good", "B", now=now)
        day_offset = int(round((out["due_at"] - now) / DAY))
        due_day_buckets.add(day_offset)

    # Instead of all 8 landing on 1 identical day spike, fuzz spreads them across >= 3 days!
    assert len(due_day_buckets) >= 3
    # Independent chat entries on an inferred topic should not silently
    # move earlier cards out of the dates returned by their review calls.
    persisted = [repo.state(eid) for eid in eids]
    assert {round((row["due_at"] - now) / DAY) for row in persisted} == due_day_buckets
    assert {row["version"] for row in persisted} == {1}


def test_chat_topic_requires_provenance_for_automatic_sibling_dispersion():
    from deeptutor.services.practice.scheduler import _resolve_sibling_group_key

    card = {"origin_type": "conversation", "origin_ref": "thread", "knowledge_point_id": "kc_42"}
    assert not _resolve_sibling_group_key(card)
    assert _resolve_sibling_group_key(card, group_strategy="knowledge_point") == "kp::kc_42"
    assert _resolve_sibling_group_key({**card, "turn_id": "t"}) == "conversation:thread:t"
    assert _resolve_sibling_group_key({**card, "material_id": "book"}) == "kp:book:kc_42"
    assert _resolve_sibling_group_key({**card, "sibling_group_id": "pair"}) == "explicit:pair"


def test_r69_p01_kc_noise_blocking_umbrella_drilldown_and_cross_source_fusion(tmp_path: Path):
    """Q4: Filename stems (`GongkaoNaoku`) drop to 0%, coarse umbrellas drill down to portable
    sub-skills, cross-source items fuse onto the same KC, and generic sections prefix book title."""
    db_path = tmp_path / "kc_q4.db"
    store = SQLiteSessionStore(db_path)
    repo = PracticeStore(db_path)

    token = repo.stage_import("GongkaoNaoku.json", "bank", _build_mixed_200_bank()[:32])
    repo.commit_import(token)

    reg = list_canonical_kcs(db_path)
    labels = {k["label"] for k in reg["kcs"]}
    assert "GongkaoNaoku" not in labels
    assert "高等数学" not in labels
    assert "定积分与换元积分" in labels
    assert "特征值与相似对角化" in labels
    assert "条件概率与贝叶斯推断" in labels
    assert "图形推理与空间重构" in labels
    assert "逻辑填空与成语辨析" in labels
    assert "逻辑判断与削弱加强" in labels
    assert "增长率与基期现期计算" in labels
    assert "增值税与进项税额抵扣" in labels

    # Cross-source fusion: a Reading Quiz / Chat item on Conditional Probability fuses into the EXACT SAME kc_id!
    with closing(sqlite3.connect(db_path)) as conn, conn:
        chat_kc_id, chat_label = assign_canonical_kc_in_conn(
            conn,
            raw_tag="",
            question="在《概率论》中，已知事件 A 发生求 P(B|A) 的条件概率公式是什么？",
            section_title="§1.4",
            material_title="概率论与数理统计浙大版.pdf",
        )
        generic_kc_id, generic_label = assign_canonical_kc_in_conn(
            conn,
            raw_tag="",
            question="请结合本章内容简述核心要点。",
            section_title="课后习题",
            material_title="宏观经济学讲义.pdf",
        )
    assert chat_label == "条件概率与贝叶斯推断"
    bank_cond_id = next(k["kc_id"] for k in reg["kcs"] if k["label"] == "条件概率与贝叶斯推断")
    assert chat_kc_id == bank_cond_id
    # Generic section without sub-skill match prefixes material title per Q4
    assert generic_label == "宏观经济学讲义 › 课后习题"
    assert generic_kc_id.startswith("kc_")

    # Legacy polluted `"GongkaoNaoku"` entries reclassify cleanly while preserving manual `'user'` retags!
    asyncio.run(store.ensure_notebook_session("leg", "Legacy"))
    asyncio.run(
        store.upsert_notebook_entries(
            "leg",
            [
                {
                    "question_id": "polluted_1",
                    "question": "计算不定积分 $\\int \\cos(2x) dx$ 的原函数",
                    "question_type": "fill_blank",
                    "options": {},
                    "correct_answer": "sin(2x)/2",
                    "material_title": "GongkaoNaoku.json",
                },
                {
                    "question_id": "manual_1",
                    "question": "自定义专题题干",
                    "question_type": "fill_blank",
                    "options": {},
                    "correct_answer": "42",
                },
            ],
        )
    )
    p_entry = asyncio.run(store.find_notebook_entry("leg", "polluted_1"))
    m_entry = asyncio.run(store.find_notebook_entry("leg", "manual_1"))
    retag_entry_kc(db_path, entry_id=m_entry["id"], kc_label="用户手标专属考点")

    # Simulate pre-R69 polluted file tag in DB
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "INSERT OR REPLACE INTO kc_registry(kc_id, label, source_path_id, updated_at, refinement_tier) VALUES ('kc_bad_file', 'GongkaoNaoku', '', 1.0, 'rule')"
        )
        conn.execute(
            "UPDATE notebook_entries SET knowledge_point_id='kc_bad_file' WHERE id=?",
            (p_entry["id"],),
        )

    bf = backfill_missing_kcs(db_path, reclassify_coarse=True, limit=1)
    assert bf["updated"] >= 1
    refreshed_p = asyncio.run(store.get_notebook_entry(p_entry["id"]))
    refreshed_m = asyncio.run(store.get_notebook_entry(m_entry["id"]))
    assert refreshed_p["kc_label"] == "定积分与换元积分"
    assert refreshed_m["kc_label"] == "用户手标专属考点"

    # An explicit selection of an existing registry item is also a manual correction.
    correction = retag_entry_kc(
        db_path, entry_id=m_entry["id"], kc_label="", kc_id="kc_bad_file", merge_old_alias=False
    )
    backfill_missing_kcs(db_path, reclassify_coarse=True)
    assert (
        asyncio.run(store.get_notebook_entry(m_entry["id"]))["knowledge_point_id"]
        == correction["kc_id"]
    )
    assert correction["kc_id"].startswith("kc_") and correction["kc_label"] == "定积分与换元积分"
