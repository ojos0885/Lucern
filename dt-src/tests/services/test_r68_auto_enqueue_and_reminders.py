"""Round 68 P0.3 (F3 · Q6+Q7): Graded Deterministic Auto-Enqueue & Daily Review Reminder + Calendar Sync tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.services.practice.closed_loop_engine import (
    auto_draft_staged_cards_from_turn,
    list_staged_cards,
    undo_auto_enqueued_card,
)
from deeptutor.services.practice.reminders import (
    get_reminder_prefs,
    sync_reminder_to_calendar,
    update_reminder_prefs,
)
from deeptutor.services.practice.tutor_guard import solve_reference_solution
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_r68_p03_deterministic_verified_card_auto_enqueues_and_can_undo(tmp_path: Path):
    """Q6: Card passing deterministic SymPy/Math-Verify + SAQUET flaw gate auto-enqueues into FSRS;
    low-confidence unverified LLM prose draft stays in Staged Inbox (`pending`)."""
    db_path = tmp_path / "auto_enq.db"
    store = SQLiteSessionStore(db_path)
    await store.create_session(title="微积分求导练习", session_id="sess_auto_1")

    # 1. Deterministic verified math turn -> auto-enqueued directly into notebook_entries + practice_review_state!
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=None),
    ):
        created = await auto_draft_staged_cards_from_turn(
            db_path,
            user_prompt="请讲解如何求复合函数 f(x) = sin(3x) 的一阶导数，为什么很多人会漏掉内层系数？",
            assistant_answer=(
                "观察复合函数结构：外层是正弦函数 sin(u)，内层是线性函数 u = 3x。"
                "根据复合函数求导的链式法则（Chain Rule），第一步先对外层函数求导得到 cos(u) = cos(3x)，"
                "第二步必须再乘以内层函数 u = 3x 对自变量 x 的导数系数 3，因此最终精确导数结果为 3*cos(3*x)。"
                "常见易错点是只写 cos(3x) 而漏乘内层导数系数 3，隔日独立闭卷提取时请务必先写出内外层分解。"
            ),
            session_id="sess_auto_1",
            turn_id="turn_math_1",
            language="zh",
            reference_solution={
                "canonical_question": "求复合函数 $f(x) = \\sin(3x)$ 的一阶导数 $f'(x)$。",
                "final_answer": "3*cos(3*x)",
                "explanation": "外层求导得 cos(3x)，乘以内层导数 3。",
                "knowledge_point": "复合函数链式求导",
                "verified": True,
                "verification_tier": "sympy",
            },
        )
    assert len(created) == 1
    card = created[0]
    assert card["status"] == "auto_enqueued"
    assert card["auto_enqueued"] is True
    assert card["committed_entry_id"] is not None

    # Verify FSRS review_state & canonical KC exist
    with closing(sqlite3.connect(db_path)) as conn:
        rs = conn.execute(
            "SELECT is_mistake, suspended, interval_days FROM practice_review_state WHERE entry_id = ?",
            (card["committed_entry_id"],),
        ).fetchone()
        assert rs is not None
        assert int(rs[1]) == 0
        nb = conn.execute(
            "SELECT knowledge_point_id FROM notebook_entries WHERE id = ?",
            (card["committed_entry_id"],),
        ).fetchone()
        assert nb is not None and nb[0].strip() != ""

    # 2. Low-confidence LLM-only prose turn (no deterministic reference_solution) -> stays in `pending` Staged Inbox!
    llm_prose_card = {
        "cards": [
            {
                "knowledge_point": "辛亥革命历史意义",
                "question": "辛亥革命在政治制度层面最核心的历史突破是什么？",
                "correct_answer": "推翻清王朝封建帝制并建立中华民国资产阶级共和国",
                "explanation": "结束了中国两千多年的君主专制制度。",
            }
        ]
    }
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=llm_prose_card),
    ):
        prose_created = await auto_draft_staged_cards_from_turn(
            db_path,
            user_prompt="请分析辛亥革命的历史意义与局限性，为什么说它开启了近代共和进程？",
            assistant_answer=(
                "辛亥革命推翻了清王朝长达两百余年的统治，结束了中国延续两千多年的封建君主专制制度，"
                "建立了中华民国临时政府并颁布《中华民国临时约法》，使民主共和观念深入人心，推动了近代社会习俗与民族工业发展；"
                "但也因民族资产阶级的软弱性与妥协性，未能彻底完成反帝反封建的民主革命任务，革命果实随后被袁世凯窃取。"
            ),
            session_id="sess_auto_1",
            turn_id="turn_hist_1",
            language="zh",
            reference_solution=None,
        )
    assert len(prose_created) == 1
    assert prose_created[0]["status"] == "pending"
    assert prose_created[0]["committed_entry_id"] is None
    with pytest.raises(LookupError):
        undo_auto_enqueued_card(db_path, prose_created[0]["draft_id"])

    # list_staged_cards surfaces BOTH pending and auto_enqueued lists cleanly
    listed = list_staged_cards(db_path)
    assert listed["pending_count"] == 1
    assert listed["auto_enqueued_count"] == 1
    assert len(listed["auto_enqueued_items"]) == 1

    # 3. 1-click Undo removes/suspends the auto-enqueued card
    undone = undo_auto_enqueued_card(db_path, card["draft_id"])
    assert undone["status"] == "discarded"
    assert undone["suspended_entry_id"] == card["committed_entry_id"]
    with closing(sqlite3.connect(db_path)) as conn:
        susp, version = conn.execute(
            "SELECT suspended, version FROM practice_review_state WHERE entry_id = ?",
            (card["committed_entry_id"],),
        ).fetchone()
    assert int(susp) == 1
    assert undo_auto_enqueued_card(db_path, card["draft_id"]) == undone
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute(
            "SELECT version FROM practice_review_state WHERE entry_id = ?", (card["committed_entry_id"],)
        ).fetchone()[0] == version


@pytest.mark.asyncio
@pytest.mark.parametrize("trusted, candidate_answer", [(False, "16"), (True, "18")])
async def test_auto_enqueue_requires_a_matching_answer_and_verified_reference(tmp_path, trusted, candidate_answer):
    store = SQLiteSessionStore(tmp_path / "drafts.db")
    await store.create_session(title="平方练习", session_id="squares")
    question = "边长为 4 厘米的正方形面积是多少平方厘米？"
    explanation = "正方形面积等于边长乘边长。已知边长是 4 厘米，代入公式并核对单位即可求出面积。"
    model = {"cards": [{"question": question, "correct_answer": candidate_answer, "explanation": explanation}]}
    reference = {"canonical_question": question, "final_answer": "16", "explanation": explanation}
    if trusted:
        reference.update(verified=True, verification_tier="sympy")
    with patch("deeptutor.services.practice.closed_loop_engine._call_llm_json", new=AsyncMock(return_value=model)):
        cards = await auto_draft_staged_cards_from_turn(
            store.db_path, session_id="squares", turn_id="areas",
            user_prompt=question, assistant_answer=explanation * 10, reference_solution=reference,
        )
    assert len(cards) == 1
    assert cards[0]["status"] == "pending"
    assert cards[0]["committed_entry_id"] is None


@pytest.mark.asyncio
async def test_auto_enqueue_uses_verified_offline_equation_from_reference_solver(tmp_path):
    store = SQLiteSessionStore(tmp_path / "offline-drafts.db")
    await store.create_session(title="方程练习", session_id="equations")
    question = "求解方程 x^2 - 5x + 6 = 0"
    with patch("deeptutor.services.practice.closed_loop_engine._call_llm_json", new=AsyncMock(return_value=None)):
        reference = await solve_reference_solution(question)
        constrained = await solve_reference_solution(question + "，且 x > 2")
        cards = await auto_draft_staged_cards_from_turn(
            store.db_path, session_id="equations", turn_id="quadratic",
            user_prompt=question, assistant_answer="将方程两边移到一起，并利用因式分解求解。" * 15,
            reference_solution=reference,
        )
    assert constrained["verified"] is False
    assert len(cards) == 1 and cards[0]["status"] == "auto_enqueued"


def test_r68_p03_reminder_prefs_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Q7: Reminder prefs persist cleanly and validate HH:MM."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    db_path = tmp_path / "reminders.db"
    SQLiteSessionStore(db_path)

    # Default state
    p0 = get_reminder_prefs(db_path)
    assert p0["enabled"] is False
    assert p0["asked_once"] is False
    assert p0["reminder_time"] == "20:00"

    # Reject invalid time
    with pytest.raises(ValueError, match="HH:MM"):
        update_reminder_prefs(db_path, reminder_time="25:99")

    # Save valid preference
    p1 = update_reminder_prefs(db_path, enabled=True, reminder_time="21:30", asked_once=True)
    assert p1["enabled"] is True
    assert p1["reminder_time"] == "21:30"
    assert p1["asked_once"] is True

