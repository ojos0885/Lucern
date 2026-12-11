"""Round 65 P1.2: Card Quality Loop, Honest Offline Cloze & Suspension Tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
import time
from unittest.mock import AsyncMock

import pytest

from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.card_quality import (
    audit_card_candidate,
    list_flagged_bad_cards,
    set_card_suspended,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_pre_ingestion_card_quality_audit_and_staging_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # 1. Clean atomic grounded card passes
    good = audit_card_candidate(
        question="拉格朗日中值定理要求函数 $f(x)$ 在闭区间 $[a,b]$ 上满足什么条件？",
        correct_answer="在闭区间 $[a,b]$ 上连续且在开区间 $(a,b)$ 内可导",
        source_excerpt="拉格朗日中值定理要求函数 $f(x)$ 在闭区间 $[a,b]$ 上连续且在开区间 $(a,b)$ 内可导。",
    )
    assert good["passed"] is True
    assert good["score"] >= 80
    assert good["issues"] == []

    # 2. Giveaway boilerplate distractor fails immediately
    giveaway = audit_card_candidate(
        question="关于中值定理，下列哪项正确？",
        correct_answer="A",
        options={
            "A": "闭区间连续开区间可导",
            "B": "可无条件忽略该前提直接推广",
            "C": "仅需满足逆命题即可等价替代",
            "D": "该约束在边界退化点自动失效",
        },
    )
    assert giveaway["passed"] is False
    assert "giveaway_distractor" in giveaway["issues"]

    # 3. Unverifiable answer ("见解析") fails
    unverifiable = audit_card_candidate(
        question="请证明柯西中值定理。",
        correct_answer="见解析",
    )
    assert unverifiable["passed"] is False
    assert "empty_or_unverifiable_answer" in unverifiable["issues"]

    # 4. Multi-subquestion non-atomic card is penalized
    packed = audit_card_candidate(
        question="(1) 求导数 (2) 求极值 (3) 求凹凸区间 " + ("附加超长题干背景条件" * 40),
        correct_answer="x=1",
    )
    assert "too_long_non_atomic" in packed["issues"]

    # 5. Pre-ingestion gate blocks broken LLM drafts inside auto_draft_staged_cards_from_turn
    store = SQLiteSessionStore(tmp_path / "p12_gate.db")
    monkeypatch.setattr(
        cle,
        "_call_llm_json",
        AsyncMock(
            return_value={
                "cards": [
                    {
                        "knowledge_point": "链式法则",
                        "question": "复合函数 $f(g(x))$ 求导时为什么要乘 $g'(x)$？",
                        "correct_answer": "见解析",
                        "explanation": "略",
                    },
                    {
                        "knowledge_point": "链式法则",
                        "question": "计算 $\\frac{d}{dx}\\sin(3x)$ 的导数结果：",
                        "correct_answer": "$3\\cos(3x)$",
                        "explanation": "外层求导乘内层导数 3。",
                    },
                ]
            }
        ),
    )
    drafted = asyncio.run(
        cle.auto_draft_staged_cards_from_turn(
            store.db_path,
            user_prompt="复合函数 sin(3x) 怎么求导？",
            assistant_answer=(
                "根据复合函数求导的链式法则，设外层函数为 $\\sin(u)$，内层函数为 $u = 3x$。"
                "先对外层求导得到 $\\cos(u)$，再乘以内层函数对 $x$ 的导数 $u' = 3$，"
                "因此最终导数结果为 $\\frac{d}{dx}\\sin(3x) = 3\\cos(3x)$。常见易错点是漏乘内层导数系数 3。"
            ),
            language="zh",
        )
    )
    assert len(drafted) == 1
    assert "3\\cos(3x)" in drafted[0]["correct_answer"]


def test_post_ingestion_bad_card_audit_and_suspension_removes_from_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_p12"))
    store = SQLiteSessionStore(tmp_path / "p12_audit.db")
    repo = PracticeStore(store.db_path)

    asyncio.run(store.ensure_notebook_session("sess_p12", "P12 Audit"))
    asyncio.run(
        store.upsert_notebook_entries(
            "sess_p12",
            [
                {
                    "question_id": "p12_high_lapse",
                    "question": "计算极限 $\\lim_{x\\to 0} \\frac{\\sin x}{x}$ 的值：",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "1",
                    "explanation": "重要极限。",
                    "is_correct": False,
                    "knowledge_point_id": "重要极限",
                },
                {
                    "question_id": "p12_good_card",
                    "question": "求函数 $y=x^2$ 的导数：",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "2x",
                    "explanation": "幂函数求导。",
                    "is_correct": False,
                    "knowledge_point_id": "幂函数求导",
                },
            ],
        )
    )
    bad_e = asyncio.run(store.find_notebook_entry("sess_p12", "p12_high_lapse"))
    good_e = asyncio.run(store.find_notebook_entry("sess_p12", "p12_good_card"))
    assert bad_e and good_e

    now = time.time()
    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
        # Make both due immediately; give bad_e 4 reviews with 3 lapses (75% lapse rate) + 1 open appeal!
        conn.execute(
            """UPDATE practice_review_state
            SET due_at=?, review_count=4, lapses=3, last_review_at=?
            WHERE entry_id=?""",
            (now - 120, now - 3600, bad_e["id"]),
        )
        conn.execute(
            "UPDATE practice_review_state SET due_at=? WHERE entry_id=?",
            (now - 60, good_e["id"]),
        )
        conn.commit()
    repo.appeal(bad_e["id"], "wrong_key", "题干条件有歧义", answer="0")

    audit = list_flagged_bad_cards(store.db_path)
    assert audit["flagged_count"] == 1
    assert audit["suspended_count"] == 0
    flagged = audit["items"][0]
    assert flagged["entry_id"] == bad_e["id"]
    assert "high_lapse_rate" in flagged["issues"]
    assert "open_appeal" in flagged["issues"]
    assert flagged["severity"] == "high"

    # Both cards are initially in the active due queue
    q_before = repo.queue("UTC", now=now)
    assert bad_e["id"] in q_before and good_e["id"] in q_before

    # 1-click suspend removes bad_e from queue & overview due count!
    res = set_card_suspended(store.db_path, bad_e["id"], suspended=True)
    assert res["suspended"] is True

    q_after = repo.queue("UTC", now=now)
    assert bad_e["id"] not in q_after
    assert good_e["id"] in q_after

    ov = repo.overview("UTC", now=now)
    assert ov["due"] == 1

    # Unsuspend restores it immediately
    res2 = set_card_suspended(store.db_path, bad_e["id"], suspended=False)
    assert res2["suspended"] is False
    assert bad_e["id"] in repo.queue("UTC", now=now)


def test_flagged_bad_cards_preview_distinguishes_shared_passage_questions(tmp_path: Path) -> None:
    store = SQLiteSessionStore(tmp_path / "shared_passage.db")
    shared_passage = "悬泉置遗址位于敦煌与瓜州交界处的祁连山支脉三危山北麓戈壁边缘。" + ("汉代丝绸之路驿站简牍记载丰富。" * 35)
    asyncio.run(store.ensure_notebook_session("sess_shared", "Shared Passage"))
    asyncio.run(
        store.upsert_notebook_entries(
            "sess_shared",
            [
                {
                    "question_id": "sp_q1",
                    "question": f"{shared_passage}\n\n1. 下列关于悬泉置遗址地理位置的说法，正确的是：",
                    "question_type": "multiple_choice",
                    "options": {"A": "河西走廊西端", "B": "东北平原"},
                    "correct_answer": "A",
                    "explanation": "定位第一段。",
                    "is_correct": False,
                    "knowledge_point_id": "悬泉置阅读",
                },
                {
                    "question_id": "sp_q2",
                    "question": f"{shared_passage}\n\n2. 简牍文献主要反映了汉代丝绸之路的哪项制度？",
                    "question_type": "multiple_choice",
                    "options": {"A": "邮驿接待制度", "B": "科举考试制度"},
                    "correct_answer": "A",
                    "explanation": "定位第二段。",
                    "is_correct": False,
                    "knowledge_point_id": "悬泉置阅读",
                },
            ],
        )
    )
    audit = list_flagged_bad_cards(store.db_path)
    assert audit["flagged_count"] == 2
    previews = [item["question"] for item in audit["items"]]
    assert len(set(previews)) == 2
    assert any("地理位置" in p for p in previews)
    assert any("邮驿" in p or "哪项制度" in p for p in previews)

