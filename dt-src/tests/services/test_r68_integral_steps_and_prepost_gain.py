"""Round 68 P1 (N1+N2 · Q8):
- Unified ProcessBench v1 + SymPy Antiderivative/Integral & Multi-Variable Step Verifier
- Optional 3-Question Chapter Pre-Test Baseline & Pre/Post Gain Delta
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import KnowledgePoint, KnowledgeType, LearningModule, LearningProgress
from deeptutor.services.practice.chapter_checkpoint import (
    list_module_checkpoint_badges,
    start_chapter_checkpoint_async,
    submit_chapter_checkpoint,
)
from deeptutor.services.practice.step_verifier import verify_derivation_steps
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_r68_p1_sympy_integral_antiderivative_step_check_and_processbench_schema():
    """Q8a: Antiderivative steps verified via `sp.diff`; catches missing 1/3 factor without spoiling answer."""
    # Valid antiderivative chain
    ok_res = await verify_derivation_steps(
        "1. \\int 3x^2 dx = x^3 + C\n2. \\int cos(3*x) dx = sin(3*x)/3 + C",
        expected_answer="sin(3*x)/3 + C",
        question="计算不定积分",
        language="zh",
        allow_llm=False,
    )
    assert ok_res["all_valid"] is True
    assert ok_res["earliest_error_step"] is None
    assert ok_res["verification_tier"] == "deterministic_sympy"
    assert ok_res["protocol_version"] == "processbench_v1"
    assert all(s["confidence"] == 1.0 for s in ok_res["steps"])

    # Broken antiderivative at Step 2 (missing 1/3 coefficient!) -> caught deterministically with confidence=1.0
    bad_res = await verify_derivation_steps(
        "1. \\int 3x^2 dx = x^3 + C\n2. \\int cos(3*x) dx = sin(3*x) + C\n3. F(pi/6) = 1",
        expected_answer="sin(3*x)/3 + C",
        question="求 cos(3x) 的不定积分",
        language="zh",
        allow_llm=False,
    )
    assert bad_res["all_valid"] is False
    assert bad_res["earliest_error_step"] == 2
    assert bad_res["verification_tier"] == "deterministic_sympy"
    assert bad_res["protocol_version"] == "processbench_v1"
    assert bad_res["steps"][0]["status"] == "valid"
    assert bad_res["steps"][0]["confidence"] == 1.0
    assert bad_res["steps"][1]["status"] == "error"
    assert bad_res["steps"][1]["confidence"] == 1.0
    assert bad_res["steps"][2]["status"] == "unverified"
    assert bad_res["steps"][2]["confidence"] == 0.0
    assert "sin(3*x)/3" not in bad_res["socratic_followup"]


@pytest.mark.asyncio
async def test_typeset_differential_does_not_bypass_integral_verification():
    result = await verify_derivation_steps(
        r"\int \cos(3x)\,\mathrm{d}x = \sin(3x) + C",
        expected_answer="sin(3*x)/3 + C", allow_llm=False,
    )
    assert result["earliest_error_step"] == 1
    assert result["steps"][0]["status"] == "error"


@pytest.mark.asyncio
async def test_r68_p1_sympy_multivariable_algebraic_identity_check():
    """Q8a: Multi-variable identities over (a, b, x, y) verify valid expansions and catch missing cross terms."""
    ok_mv = await verify_derivation_steps(
        "1. (a + b)^2 = a^2 + 2*a*b + b^2\n2. (x + y)*(x - y) = x^2 - y^2",
        language="zh",
        allow_llm=False,
    )
    assert ok_mv["all_valid"] is True
    assert ok_mv["verification_tier"] == "deterministic_sympy"
    assert ok_mv["protocol_version"] == "processbench_v1"

    bad_mv = await verify_derivation_steps(
        "1. (x + y)*(x - y) = x^2 - y^2\n2. (a + b)^2 = a^2 + b^2\n3. (a + b)^2 - a^2 = b^2",
        expected_answer="2*a*b + b^2",
        language="zh",
        allow_llm=False,
    )
    assert bad_mv["all_valid"] is False
    assert bad_mv["earliest_error_step"] == 2
    assert bad_mv["steps"][0]["status"] == "valid"
    assert bad_mv["steps"][1]["status"] == "error"
    assert bad_mv["steps"][2]["status"] == "unverified"
    assert "2*a*b + b^2" not in bad_mv["socratic_followup"]


@pytest.mark.asyncio
async def test_r68_p1_optional_pretest_and_prepost_chapter_gain_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q8b: Optional 3-Q pre-test records baseline without awarding gold badge; post-test computes gain_delta_pct."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    learning_dir = tmp_path / "learning"
    orig_ls = learning_storage.LearningStore
    monkeypatch.setattr(learning_storage, "LearningStore", lambda base_dir=learning_dir: orig_ls(base_dir))

    lstore = learning_storage.LearningStore()
    prog = LearningProgress(
        book_id="calc_gain_r68",
        name="微积分增益闭环路径",
        modules=[
            LearningModule(
                id="mod_calc_1",
                name="第一章 导数与定积分",
                objective="独立完成链式法则求导与换元定积分计算",
                order=0,
                knowledge_points=[
                    KnowledgePoint(id="kp_deriv", module_id="mod_calc_1", name="复合函数链式求导", type=KnowledgeType.PROCEDURE),
                    KnowledgePoint(id="kp_int", module_id="mod_calc_1", name="定积分换元计算", type=KnowledgeType.PROCEDURE),
                ],
            )
        ],
    )
    lstore.save(prog)
    store = SQLiteSessionStore(db_path=tmp_path / "gain.db")

    earlier_boss = await start_chapter_checkpoint_async(
        store.db_path, path_id=prog.book_id, module_id="mod_calc_1", allow_llm=False,
    )
    late_pretest = await start_chapter_checkpoint_async(
        store.db_path, path_id=prog.book_id, module_id="mod_calc_1", mode="pretest", allow_llm=False,
    )
    await submit_chapter_checkpoint(store, late_pretest["checkpoint_id"], answers={}, elapsed_sec=201)
    assert list_module_checkpoint_badges(store.db_path, prog.book_id)["mod_calc_1"]["pretest_score_pct"] is None

    # 1. Start optional 3-question pre-test -> get 1/3 (33.3%) baseline, NEVER gold badge!
    pre = await start_chapter_checkpoint_async(
        store.db_path,
        path_id="calc_gain_r68",
        module_id="mod_calc_1",
        mode="pretest",
        language="zh",
        allow_llm=False,
    )
    assert pre["mode"] == "pretest"
    assert len(pre["questions"]) == 3
    with sqlite3.connect(store.db_path) as conn:
        pre_qs = json.loads(
            conn.execute(
                "SELECT questions_json FROM practice_chapter_checkpoints WHERE checkpoint_id = ?",
                (pre["checkpoint_id"],),
            ).fetchone()[0]
        )
    pre_res = await submit_chapter_checkpoint(
        store,
        pre["checkpoint_id"],
        answers={pre_qs[0]["item_id"]: pre_qs[0]["expected_answer"]},
        elapsed_sec=40,
        language="zh",
    )
    assert pre_res["mode"] == "pretest"
    assert pre_res["passed"] is False
    assert pre_res["verified_chapter_mastery"] is False
    assert pre_res["score_pct"] == pytest.approx(33.3, abs=0.2)
    assert pre_res["pretest_score_pct"] == pytest.approx(33.3, abs=0.2)
    assert pre_res["gain_delta_pct"] is None
    await submit_chapter_checkpoint(store, earlier_boss["checkpoint_id"], answers={}, elapsed_sec=90)

    badges_mid = list_module_checkpoint_badges(store.db_path, "calc_gain_r68")
    assert badges_mid["mod_calc_1"]["passed"] is False
    assert badges_mid["mod_calc_1"]["pretest_score_pct"] == pytest.approx(33.3, abs=0.2)
    assert badges_mid["mod_calc_1"]["gain_delta_pct"] is None

    # 2. Complete post-module Boss Checkpoint -> score 5/5 (100%), gold badge + gain_delta_pct = +66.7!
    boss = await start_chapter_checkpoint_async(
        store.db_path,
        path_id="calc_gain_r68",
        module_id="mod_calc_1",
        mode="boss",
        language="zh",
        allow_llm=False,
    )
    assert boss["mode"] == "boss"
    assert len(boss["questions"]) == 5
    with sqlite3.connect(store.db_path) as conn:
        boss_qs = json.loads(
            conn.execute(
                "SELECT questions_json FROM practice_chapter_checkpoints WHERE checkpoint_id = ?",
                (boss["checkpoint_id"],),
            ).fetchone()[0]
        )
    boss_res = await submit_chapter_checkpoint(
        store,
        boss["checkpoint_id"],
        answers={q["item_id"]: q["expected_answer"] for q in boss_qs},
        elapsed_sec=110,
        language="zh",
    )
    assert boss_res["passed"] is True
    assert boss_res["score_pct"] == 100.0
    assert boss_res["gain_delta_pct"] == pytest.approx(66.7, abs=0.2)

    badges_after = list_module_checkpoint_badges(store.db_path, "calc_gain_r68")
    assert badges_after["mod_calc_1"]["passed"] is True
    assert badges_after["mod_calc_1"]["pretest_score_pct"] == pytest.approx(33.3, abs=0.2)
    assert badges_after["mod_calc_1"]["best_score_pct"] == 100.0
    assert badges_after["mod_calc_1"]["gain_delta_pct"] == pytest.approx(66.7, abs=0.2)
