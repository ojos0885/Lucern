"""Round 66 P2 (Q17): Eedi-Style Misconception-Tagged Distractors & Q4 Shared Taxonomy tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3

import pytest

from deeptutor.services.practice.closed_loop_engine import (
    commit_turn_micro_check,
    generate_targeted_micro_remediation,
    generate_turn_micro_check,
)
from deeptutor.services.practice.misconceptions import (
    infer_distractor_misconception,
    lookup_distractor_misconception,
    remap_distractor_misconceptions_after_shuffle,
    save_distractor_misconceptions,
)
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_r66_p2_eedi_solve_first_micro_check_tags_distractors_and_routes_remediation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q17:
    1. Solve-first MCQ generation persists per-distractor misconception tags across option shuffling.
    2. Selecting a distractor on commit returns that exact misconception tag/reason/bridge and copies
       tags onto the committed notebook entry.
    3. Both Q4 recall-first draft (`grade_recall_draft`) and Q17 micro-remediation
       (`generate_targeted_micro_remediation`) share the exact same misconception tag!
    """
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))

    async def _fake_llm_json(*_args, **_kwargs):
        return {
            "blindspot_tag": "链式法则求导",
            "solved_answer": "$3\\cos(3x)$",
            "question": "已知复合函数 $f(x)=\\sin(3x)$，求导数 $f'(x)$：",
            "choices": ["$3\\cos(3x)$", "$\\cos(3x)$", "$-3\\cos(3x)$", "$3\\sin(3x)$"],
            "correct_index": 0,
            "distractor_misconceptions": {
                "1": {
                    "code": "chain_rule_missing_inner",
                    "tag": "漏乘内层导数系数",
                    "reason": "只对外层 sin 求导得到 cos(3x)，漏乘了内层 3x 的导数 3。",
                    "bridge": "复合求导必须遵循 [f(g(x))]' = f'(g(x))·g'(x)，外层求导后乘以内层导数 3。",
                },
                "2": {
                    "code": "sign_inversion",
                    "tag": "正负号反号失误",
                    "reason": "误把 sin 求导记成了负号（那是 cos 求导的符号）。",
                    "bridge": "牢记 (sin u)' = +cos u · u'，(cos u)' = -sin u · u'。",
                },
                "3": {
                    "code": "trig_function_swap",
                    "tag": "三角函数求导对象混淆",
                    "reason": "乘了系数 3 却忘了把 sin 切换为导函数 cos。",
                    "bridge": "先将外层 sin 求导换成 cos，再乘以内层导数系数。",
                },
            },
            "explanation": "由链式法则得 $f'(x)=3\\cos(3x)$。",
        }

    async def _fake_blind_solver(*_args, **_kwargs):
        return {"answer_index": 0}

    monkeypatch.setattr(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        _fake_llm_json,
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.closed_loop_engine._call_blind_solver_json",
        _fake_blind_solver,
    )

    store = SQLiteSessionStore(db_path=tmp_path / "p2_eedi.db")
    mc = await generate_turn_micro_check(
        store.db_path,
        user_prompt="sin(3x)怎么求导？",
        assistant_answer="用链式法则得 3cos(3x)。",
        mode="choice",
        language="zh",
    )
    assert mc["question_mode"] == "choice"
    # Find which shuffled letter holds `$\cos(3x)$` (the missing-inner-derivative distractor!)
    missing_inner_key = next(k for k, v in mc["options"].items() if v.strip() == "$\\cos(3x)$")

    commit = await commit_turn_micro_check(
        store,
        check_id=mc["check_id"],
        user_answer=missing_inner_key,
        language="zh",
    )
    assert commit["is_correct"] is False
    assert commit["misconception_code"] == "chain_rule_missing_inner"
    assert commit["misconception_tag"] == "漏乘内层导数系数"
    assert "漏乘了内层 3x" in commit["misconception_reason"]
    entry_id = int(commit["entry_id"])
    assert entry_id > 0

    # Q4 Recall-First draft typing `cos(3x)` MUST resolve to the EXACT same misconception tag!
    pstore = PracticeStore(store.db_path)
    draft_res = pstore.grade_recall_draft(entry_id, r"\cos(3x)")
    assert draft_res["verdict"] == "distractor"
    assert draft_res["matched_key"] == missing_inner_key
    assert draft_res["misconception_code"] == "chain_rule_missing_inner"
    assert draft_res["misconception_tag"] == "漏乘内层导数系数"

    # Q17 Targeted micro-remediation routes DIRECTLY to the pre-tagged distractor misconception!
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        entry_row = dict(conn.execute("SELECT * FROM notebook_entries WHERE id = ?", (entry_id,)).fetchone())
        entry_row["options"] = mc["options"]

    remed = await generate_targeted_micro_remediation(
        store.db_path,
        entry=entry_row,
        wrong_answer=missing_inner_key,
        language="zh",
    )
    assert remed["from_distractor_tag"] is True
    assert remed["misconception_code"] == "chain_rule_missing_inner"
    assert remed["trap_hit"] == "漏乘内层导数系数"
    assert "漏乘了内层 3x" in remed["why_wrong"]


def test_r66_p2_deterministic_taxonomy_fallback_for_legacy_mcqs(tmp_path: Path):
    """Legacy/imported MCQs without pre-tagged rows still classify exact math misconceptions."""
    sign_m = infer_distractor_misconception(
        question="求 $f(x)=\\sin(3x)$ 的导数",
        correct_text="$3\\cos(3x)$",
        wrong_text="$-3\\cos(3x)$",
        language="zh",
    )
    assert sign_m["code"] == "sign_inversion"
    assert "正负号" in sign_m["tag"]

    chain_m = infer_distractor_misconception(
        question="求复合函数 $f(x)=\\sin(3x)$ 的导数",
        correct_text="$3\\cos(3x)$",
        wrong_text="$\\cos(3x)$",
        language="zh",
    )
    assert chain_m["code"] == "chain_rule_missing_inner"
    assert "内层导数" in chain_m["tag"]
