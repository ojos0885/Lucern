"""Round 66 P1.2: Worked-Example Fading Ladder (Q15) & Post-Import Cold-Start Diagnostic (Q16) tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.services.practice.encoding_ladder import (
    DIAG_PRIOR_HIT,
    DIAG_PRIOR_MISS,
    generate_cold_start_diagnostic,
    get_cold_start_diagnostic_status,
    skip_cold_start_diagnostic,
    start_encoding_ladder,
    submit_cold_start_diagnostic,
    submit_encoding_ladder_step,
)
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_r66_p12_worked_example_fading_ladder_transitions_and_stepdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q15:
    - Step 1 requires BOTH completion answer (SymPy/Math-Verify) AND a genuine 1-sentence self-explanation.
    - Step 2 miss triggers automatic step-down (`stage='completion'`, `fallback_count=1`).
    - Step 2 pass completes the ladder and persists verified FSRS + BKT evidence in a hidden session.
    """
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))

    async def author_exercise(system, prompt, **kwargs):
        if "completion_expected" not in system:
            return None
        assert "sin(3x)" in prompt
        return {
            "completion_prompt": "设 u=3x，已知正弦的导数是余弦。求 y=sin(3x) 对 x 的导数。",
            "completion_expected": "3*cos(3*x)",
            "self_explain_prompt": "为什么求最后一步导数时要乘以内层系数？",
            "self_explain_expected": "因为根据链式法则，复合函数求导必须乘以内层函数的导数系数。",
            "independent_prompt": "不使用提示，求函数 y=sin(5x) 对自变量 x 的导数。",
            "independent_expected": "5*cos(5*x)",
        }

    monkeypatch.setattr(
        "deeptutor.services.practice.encoding_ladder._call_llm_json_safe",
        author_exercise,
    )

    store = SQLiteSessionStore(db_path=tmp_path / "p12_ladder.db")
    ladder = await start_encoding_ladder(
        store.db_path,
        user_prompt="请帮我讲一下复合函数 sin(3x) 求导的链式法则",
        assistant_answer="对复合函数求导时，外层 sin(u) 求导得 cos(u)，再乘以内层 u=3x 的导数 3，得到 3cos(3x)。",
        kc_label="链式法则求导",
        language="zh",
    )
    assert ladder["stage"] == "completion"
    assert ladder["ladder_id"].startswith("ldr_")
    from deeptutor.services.practice.storage import ReviewConflict

    with pytest.raises(ReviewConflict):
        await submit_encoding_ladder_step(store, ladder["ladder_id"], step="independent", answer=r"5\cos(5x)")

    # 1. Right formula, empty/pure-number self-explanation -> MUST stay in completion!
    bad_se = await submit_encoding_ladder_step(
        store,
        ladder["ladder_id"],
        step="completion",
        answer=r"3\cos(3x)",
        self_explanation="3",
        language="zh",
    )
    assert bad_se["answer_correct"] is True
    assert bad_se["self_explanation_passed"] is False
    assert bad_se["passed"] is False
    assert bad_se["stage"] == "completion"

    # 2. Equivalent LaTeX formula + genuine causal self-explanation -> unlocks Step 2 (`independent`)!
    ok_comp = await submit_encoding_ladder_step(
        store,
        ladder["ladder_id"],
        step="completion",
        answer=r"3\cos(3x)",
        self_explanation="因为根据链式法则，复合函数求导必须乘以内层函数的导数系数 3。",
        language="zh",
    )
    assert ok_comp["answer_correct"] is True
    assert ok_comp["self_explanation_passed"] is True
    assert ok_comp["passed"] is True
    assert ok_comp["stage"] == "independent"

    # 3. Miss Step 2 (forgetting inner derivative 5) -> MUST step back down to completion!
    miss_ind = await submit_encoding_ladder_step(
        store,
        ladder["ladder_id"],
        step="independent",
        answer=r"\cos(5x)",
        language="zh",
    )
    assert miss_ind["passed"] is False
    assert miss_ind["stepped_down"] is True
    assert miss_ind["stage"] == "completion"
    assert miss_ind["fallback_count"] == 1
    assert miss_ind["committed_entry_id"] is not None

    # Re-enter the completion step after a miss, as the client requires.
    await submit_encoding_ladder_step(
        store, ladder["ladder_id"], step="completion", answer=r"3\cos(3x)",
        self_explanation="因为根据链式法则，复合函数求导必须乘以内层函数的导数系数 3。",
    )
    # 4. Pass Step 2 with mathematically equivalent expression -> completes & writes verified BKT evidence!
    pass_ind = await submit_encoding_ladder_step(
        store,
        ladder["ladder_id"],
        step="independent",
        answer=r"5\cos(5x)",
        language="zh",
    )
    assert pass_ind["passed"] is True
    assert pass_ind["completed"] is True
    assert pass_ind["stage"] == "completed"
    replay = await submit_encoding_ladder_step(store, ladder["ladder_id"], step="independent", answer=r"5\cos(5x)")
    assert replay == pass_ind

    # Verify hidden session naming (`imported_ladder_*`) & BKT evidence recorded
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM practice_review_events").fetchone()[0] == 2
        sids = [r[0] for r in conn.execute("SELECT DISTINCT session_id FROM notebook_entries").fetchall()]
        assert all(s.startswith("imported_ladder_") for s in sids)

    kc_states = compute_kc_mastery_states(store.db_path)
    assert ladder["kc_id"] in kc_states
    assert kc_states[ladder["kc_id"]]["verified_attempts"] >= 2


@pytest.mark.asyncio
async def test_r66_p12_cold_start_diagnostic_initializes_priors_never_mastered_and_skippable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Q16:
    - Generates up to 5 quality-audited questions from ReadingStore material units.
    - Hit initializes prior=0.60 (`in_progress`, NEVER `mastered`) & due in 2d.
    - Miss initializes prior=0.15 (`weak`) & due now (`is_mistake=1`).
    - Skip marks status='skipped' persistently.
    """
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))

    async def _no_llm(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "deeptutor.services.practice.encoding_ladder._call_llm_json_safe",
        _no_llm,
    )

    from deeptutor.reading.store import ReadingStore

    rstore = ReadingStore()
    mat_id = "a1b2c3d4e5f61234"
    units = [
        "## 第一节 极限定义\n当 $x \\to 0$ 时，重要极限满足 $\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1$，这是微积分的核心前提。",
        "## 第二节 链式法则\n复合函数 $f(g(x))$ 的导数必须满足 $(f(g(x)))' = f'(g(x))g'(x)$，不可漏乘内层导数。",
        "## 第三节 洛必达法则\n使用洛必达法则前必须先核验分式极限属于 $0/0$ 型或 $\\infty/\\infty$ 型未定式。",
        "## 第四节 换元积分\n定积分换元令 $u = \\varphi(x)$ 时，必须同步更新积分上下限区间 $[\\alpha, \\beta]$。",
        "## 第五节 分部积分\n分部积分基本公式定义为 $\\int u\\,dv = uv - \\int v\\,du$，常用于乘积函数积分。",
    ]
    rstore.ingest_units(
        mat_id,
        filename="calculus_notes.md",
        units=units,
        unit="section",
        title="高等数学核心讲义",
        mime="text/markdown",
        content_format="web_markdown",
    )

    store = SQLiteSessionStore(db_path=tmp_path / "p12_diag.db")
    st0 = get_cold_start_diagnostic_status(store.db_path, mat_id)
    assert st0["status"] == "unstarted"

    gen = await generate_cold_start_diagnostic(store.db_path, material_id=mat_id, language="zh")
    assert gen["status"] == "ready"
    assert len(gen["questions"]) == 5
    # Must NOT leak expected_answer to client payload
    assert all("expected_answer" not in q for q in gen["questions"])

    # Read stored ground truth to answer first 3 right and last 2 wrong
    with sqlite3.connect(store.db_path) as conn:
        raw_qs = json.loads(
            conn.execute(
                "SELECT questions_json FROM practice_cold_start_diagnostics WHERE material_id = ?",
                (mat_id,),
            ).fetchone()[0]
        )

    answers = {}
    for idx, q in enumerate(raw_qs):
        answers[q["item_id"]] = q["expected_answer"] if idx < 3 else "完全无关的错误答案xyz"

    sub = await submit_cold_start_diagnostic(store, material_id=mat_id, answers=answers, language="zh")
    assert sub["status"] == "completed"
    assert sub["total"] == 5
    assert sub["score"] == 3
    assert len(sub["kc_mastery_map"]) == 5

    # CRITICAL Q16 invariant: NONE of the 5 KCs may be marked `mastered` upfront!
    for node in sub["kc_mastery_map"]:
        assert node["status"] != "mastered"
        assert node["verified_attempts"] == 0

    hit_kcs = {r["kc_id"] for r in sub["results"] if r["correct"]}
    miss_kcs = {r["kc_id"] for r in sub["results"] if not r["correct"]}
    map_by_kc = {n["kc_id"]: n for n in sub["kc_mastery_map"]}
    for hk in hit_kcs:
        assert map_by_kc[hk]["p_mastery"] == pytest.approx(DIAG_PRIOR_HIT, abs=0.01)
        assert map_by_kc[hk]["status"] == "in_progress"
    for mk in miss_kcs:
        assert map_by_kc[mk]["p_mastery"] == pytest.approx(DIAG_PRIOR_MISS, abs=0.01)
        assert map_by_kc[mk]["status"] == "weak"

    # Verify hidden session (`imported_diag_*`) & initial FSRS review_state created
    with sqlite3.connect(store.db_path) as conn:
        sids = [r[0] for r in conn.execute("SELECT DISTINCT session_id FROM notebook_entries").fetchall()]
        assert all(s.startswith("imported_diag_") for s in sids)
        cnt = conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0]
        assert cnt == 5

    # Verify 1-click skip on another material persists cleanly
    skip_res = skip_cold_start_diagnostic(store.db_path, material_id="mat_other_skip")
    assert skip_res["status"] == "skipped"
    assert get_cold_start_diagnostic_status(store.db_path, "mat_other_skip")["status"] == "skipped"
