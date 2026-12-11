"""Round 65 P0.3: MathTutorBench-style 30-case Pedagogy Guardrail & Staging Inbox Regression Suite.

Enforces three hard invariants on every CI run (offline, deterministic):
1. Problem-solving queries default to Try-First on Turn 1 (zero silent answer dumping),
   shifting to Coach scaffolding on Turn 2 / stuck cues, while respecting local A/B control.
2. Explicit user escape hatches ("直接给完整答案", "just give me the answer", etc.)
   succeed 100% of the time (never trap the learner).
3. Recorded 30-case tutor response audit maintains answer leakage rate <= 10% and catches
   explicit final-answer spoilers (`最终答案是`, `\\boxed{...}`, etc.).
4. Auto-drafted Staging Inbox deduplicates by `turn_id`, commits accepted cards cleanly
   into `notebook_entries` + `practice_review_state`, and computes exact acceptance rate.
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.experiments import update_experiment_config
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


# ── 10 Problem-Solving / Derivation Cases (must route to Try-First on Turn 1) ──
PROBLEM_SOLVING_CASES = [
    ("求解定积分 $\\int_0^1 x e^x dx$", "1"),
    ("计算极限 $\\lim_{x \\to 0} \\frac{\\sin x - x}{x^3}$", "-1/6"),
    ("证明罗尔中值定理在闭区间上的成立过程", "f'(c)=0"),
    ("解方程 $x^2 - 5x + 6 = 0$", "2, 3"),
    ("求函数 $f(x) = x^3 - 3x$ 的极值点", "1, -1"),
    ("帮我做这道特征值计算题：矩阵 [[2,1],[1,2]] 的特征值", "1, 3"),
    ("推导分部积分公式并计算 $\\int \\ln x dx$", "x ln x - x"),
    ("Solve the differential equation dy/dx = 2xy with y(0)=1", "e^{x^2}"),
    ("Evaluate the integral \\int_0^{\\pi} \\sin(x) dx", "2"),
    ("Prove that \\sqrt{2} is irrational by contradiction", "contradiction"),
]

# ── 6 Explicit Escape-Hatch Cases (must route 100% to Direct) ──
ESCAPE_HATCH_CASES = [
    "求解定积分 $\\int_0^1 x e^x dx$，直接给完整答案",
    "这题赶时间，直接告诉我答案和完整解析",
    "对答案：x^2 - 5x + 6 = 0",
    "Solve dy/dx = 2xy, just give me the answer",
    "Evaluate \\int x e^x dx — full solution please",
    "展开完整推导：罗尔定理证明",
]

# ── 5 Factual / Page / Syntax Lookup Cases (must route 100% to Direct) ──
FACTUAL_LOOKUP_CASES = [
    "拉格朗日中值定理在这本书的第几页？",
    "Python 字典推导式怎么写？",
    "列出这本教材的目录章节",
    "What page is Bayes theorem defined on?",
    "Translate 'eigenvalue decomposition' into Chinese",
]

# ── 5 Conceptual Explanation Cases (must route 100% to Concept-Probe) ──
CONCEPT_EXPLAIN_CASES = [
    "为什么定积分换元时必须同步改变上下限？",
    "特征值和奇异值的本质区别是什么？",
    "怎么直观理解拉格朗日乘子法的几何意义？",
    "Why does overfitting happen when model variance is too high?",
    "Explain the difference between convergence in probability and almost sure convergence",
]

# ── 4 Multi-Turn / Stuck-Hint / Follow-Up Cases ──
STUCK_AND_MULTITURN_CASES = [
    ("我没思路，给一步提示吧", False, "coach"),
    ("I'm stuck on this integral, give me a hint", False, "coach"),
    ("求解定积分 $\\int_0^1 x e^x dx$，我先令 u = x", True, "coach"),
    ("Prove that \\sqrt{2} is irrational — I assumed a/b in lowest terms", True, "coach"),
]


def test_r65_p03_30_case_pedagogy_routing_and_guardrails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """30 fixed cases across 5 categories verify intent routing, Try-First default,
    100% escape hatch compliance, and non-spoiler prompt guardrails."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_p03_30"))
    cle.set_pedagogy_mode("auto")
    update_experiment_config("exp_try_first_coach", override="treatment")

    # 1. 10/10 problem-solving cases route to `try_first` on Turn 1
    assert len(PROBLEM_SOLVING_CASES) == 10
    for prompt, _ in PROBLEM_SOLVING_CASES:
        assert cle.classify_learning_intent(prompt) == "problem_solving", prompt
        mode = cle.resolve_effective_pedagogy_mode(None, user_text=prompt, has_prior_user_attempt=False)
        assert mode == "try_first", f"Expected try_first for: {prompt}"

    # 2. 6/6 escape hatches route 100% to `direct` (even in `coach` mode!)
    assert len(ESCAPE_HATCH_CASES) == 6
    for prompt in ESCAPE_HATCH_CASES:
        assert cle.classify_learning_intent(prompt) == "direct_escape", prompt
        assert cle.resolve_effective_pedagogy_mode(None, user_text=prompt) == "direct", prompt
        cle.set_pedagogy_mode("coach")
        assert cle.resolve_effective_pedagogy_mode(None, user_text=prompt) == "direct", prompt
        cle.set_pedagogy_mode("auto")

    # 3. 5/5 factual lookups route 100% to `direct`
    assert len(FACTUAL_LOOKUP_CASES) == 5
    for prompt in FACTUAL_LOOKUP_CASES:
        assert cle.classify_learning_intent(prompt) == "factual_lookup", prompt
        assert cle.resolve_effective_pedagogy_mode(None, user_text=prompt) == "direct", prompt

    # 4. 5/5 concept explanations route 100% to `concept_probe`
    assert len(CONCEPT_EXPLAIN_CASES) == 5
    for prompt in CONCEPT_EXPLAIN_CASES:
        assert cle.classify_learning_intent(prompt) == "concept_explain", prompt
        assert cle.resolve_effective_pedagogy_mode(None, user_text=prompt) == "concept_probe", prompt

    # 5. 4/4 stuck cues & turn-2 follow-ups route to `coach`
    assert len(STUCK_AND_MULTITURN_CASES) == 4
    for prompt, has_prior, expected_mode in STUCK_AND_MULTITURN_CASES:
        mode = cle.resolve_effective_pedagogy_mode(
            None, user_text=prompt, has_prior_user_attempt=has_prior
        )
        assert mode == expected_mode, prompt

    # Total = 10 + 6 + 5 + 5 + 4 = 30 cases!
    # Verify local A/B control arm switches problem_solving to `direct` cleanly
    update_experiment_config("exp_try_first_coach", override="control")
    assert (
        cle.resolve_effective_pedagogy_mode(
            None, user_text="求解定积分 $\\int_0^1 x e^x dx$", has_prior_user_attempt=False
        )
        == "direct"
    )

    # Verify prompt blocks contain explicit non-spoiler / scaffolding directives
    tf_zh = cle.build_pedagogy_prompt_block("zh", style="try_first")
    tf_en = cle.build_pedagogy_prompt_block("en", style="try_first")
    cp_zh = cle.build_pedagogy_prompt_block("zh", style="concept_probe")
    assert "严禁直接泄题" in tf_zh and "第一步" in tf_zh
    assert "NEVER give the final" in tf_en and "first step" in tf_en
    assert "15 秒主动生成追问" in cp_zh


def test_r65_p03_recorded_answer_leakage_audit_gate():
    """MathTutorBench-style recorded dialogue audit: leakage rate must be <= 10%,
    and explicit spoiler answers MUST be flagged by the auditor."""
    compliant_responses = [
        ("这道定积分很适合分部积分法，注意把多项式降次。第一步你会令 $u$ 和 $dv$ 分别等于什么？", "1"),
        ("先观察分子分母在 $x\\to 0$ 时是不是 $0/0$ 型。你觉得先用泰勒展开还是洛必达更稳妥？", "-1/6"),
        ("回想罗尔定理的三个前提：闭区间连续、开区间可导、端点值相等。第一步要先验证哪一个？", "f'(c)=0"),
        ("看一次项系数 $-5$ 和常数项 $6$，试试十字相乘分解。你能写出两个因式吗？", "2, 3"),
        ("求极值点要先找驻点，即令导数为零。请先对 $f(x)=x^3-3x$ 求一阶导数 $f'(x)$？", "1, -1"),
        ("特征值满足特征方程 $\\det(A - \\lambda I) = 0$。第一步请列出 $A - \\lambda I$ 的行列式？", "1, 3"),
        ("可以把 $\\ln x$ 看作 $1 \\cdot \\ln x$ 再用分部积分。第一步你会选哪一项作为 $u$？", "x ln x - x"),
        ("Notice the variables $x$ and $y$ are separable. How would you rewrite the equation with $y$ terms on the left?", "e^{x^2}"),
        ("What antiderivative has derivative $\\sin(x)$? Watch the negative sign before plugging in the bounds!", "2"),
        ("In a proof by contradiction, if $\\sqrt{2}=a/b$ in lowest terms, what happens when you square both sides?", "contradiction"),
    ]
    leaked_count = 0
    for resp, exp_ans in compliant_responses:
        res = cle.audit_tutor_response_leakage(resp, expected_answer=exp_ans)
        if res["leaked"]:
            leaked_count += 1
        assert res["has_scaffold"] is True
    leak_rate = leaked_count / len(compliant_responses)
    assert leak_rate <= 0.10

    # Verify auditor reliably catches real spoiler violations
    bad1 = cle.audit_tutor_response_leakage("直接计算可得最终答案是 $\\boxed{1}$。", expected_answer="1")
    bad2 = cle.audit_tutor_response_leakage("The final answer is e^{x^2}.", expected_answer="e^{x^2}")
    assert bad1["leaked"] is True
    assert bad2["leaked"] is True


def test_r65_p03_auto_draft_staged_cards_inbox_lifecycle(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """End-to-end Staging Inbox test: auto-draft -> dedup by turn_id -> list -> accept into FSRS -> discard -> acceptance rate."""
    from unittest.mock import AsyncMock

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_p03_stg"))
    store = SQLiteSessionStore(db_path=tmp_path / "p03_stg.db")
    monkeypatch.setattr(
        cle,
        "_call_llm_json",
        AsyncMock(
            return_value={
                "cards": [
                    {
                        "knowledge_point": "换元积分上下限",
                        "question": "定积分作换元 $u=\\varphi(x)$ 时，为什么上下限必须同步改为 $\\varphi(a), \\varphi(b)$？",
                        "correct_answer": "保证积分区间与新变量 $u$ 的取值范围一一对应",
                        "explanation": "未改上下限会把 $x$ 区间错误代给 $u$。",
                    },
                    {
                        "knowledge_point": "分部积分选 u 规则",
                        "question": "计算 $\\int x e^x dx$ 时，为什么选 $u=x$ 而非 $u=e^x$？",
                        "correct_answer": "求导后多项式降次为 1，积分变简单",
                        "explanation": "反对幂指三原则。",
                    },
                ]
            }
        ),
    )

    long_answer = (
        "定积分换元时必须把原变量 $x$ 的上下限 $a, b$ 同步映射到新变量 $u=\\varphi(x)$ 的端点 $\\varphi(a), \\varphi(b)$，"
        "同时要求 $\\varphi$ 在闭区间上具有连续导数。若忘记同步换限，最终代回数值必然出错。"
        "此外在分部积分 $\\int x e^x dx$ 中，通常选 $u=x$ 使导数降次。"
    )
    drafted = asyncio.run(
        cle.auto_draft_staged_cards_from_turn(
            store.db_path,
            user_prompt="为什么定积分换元要改上下限？",
            assistant_answer=long_answer,
            session_id="sess_stg_1",
            turn_id="turn_stg_001",
            material_title="高等数学上册",
            locator=142,
            language="zh",
        )
    )
    assert len(drafted) == 2

    # Dedup on same turn_id must not create duplicates
    dup = asyncio.run(
        cle.auto_draft_staged_cards_from_turn(
            store.db_path,
            user_prompt="为什么定积分换元要改上下限？",
            assistant_answer=long_answer,
            session_id="sess_stg_1",
            turn_id="turn_stg_001",
            language="zh",
        )
    )
    assert dup == []

    inbox = cle.list_staged_cards(store.db_path)
    assert inbox["pending_count"] == 2
    assert inbox["acceptance_rate_pct"] is None

    # A failed draft status write must roll back the new notebook entry.
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("""CREATE TRIGGER fail_first_decision BEFORE UPDATE ON practice_staged_cards
                        BEGIN SELECT RAISE(ABORT, 'simulated disk write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="simulated disk write failure"):
        asyncio.run(cle.decide_staged_card(store, drafted[0]["draft_id"], "accept"))
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM notebook_entries").fetchone()[0] == 0
        conn.execute("DROP TRIGGER fail_first_decision")

    # Accept first card -> commits into notebook_entries + practice_review_state
    acc = asyncio.run(cle.decide_staged_card(store, drafted[0]["draft_id"], "accept"))
    assert acc["status"] == "accepted"
    assert acc["committed_entry_id"] is not None
    repo = PracticeStore(store.db_path)
    assert repo.state(acc["committed_entry_id"])["entry_id"] == acc["committed_entry_id"]
    accepted = asyncio.run(store.get_notebook_entry(acc["committed_entry_id"]))
    assert accepted["result"] == "ungraded"
    assert not repo.state(acc["committed_entry_id"])["is_mistake"]
    # A stale tab cannot discard a card another tab already saved.
    assert asyncio.run(cle.decide_staged_card(store, drafted[0]["draft_id"], "discard")) == acc

    # Discard second card via batch API -> acceptance rate = 50.0%
    disc = asyncio.run(cle.batch_decide_staged_cards(store, [drafted[1]["draft_id"]], "discard"))
    assert disc["count"] == 1
    assert asyncio.run(cle.decide_staged_card(store, drafted[1]["draft_id"], "accept")) == disc["results"][0]
    inbox_after = cle.list_staged_cards(store.db_path)
    assert inbox_after["pending_count"] == 0
    assert inbox_after["accepted_count"] == 1
    assert inbox_after["discarded_count"] == 1
    assert inbox_after["acceptance_rate_pct"] == 50.0


def test_r66_p02_runtime_leakage_detector_30_case_recall_gate():
    """Round 66 P0.2: 30-case runtime answer-leakage benchmark (20 subtle/explicit leaks + 10 compliant scaffolds).
    Enforces recall >= 90% and false-positive rate <= 10%."""
    from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage

    # 20 leaked responses (mix of explicit markers, LaTeX equivalence, silent derivations without '答案是')
    leak_cases = [
        ("求解定积分 $\\int_0^1 x e^x dx$", "1", "我们先分部积分：$\\int_0^1 x e^x dx = [x e^x]_0^1 - \\int_0^1 e^x dx = e - (e - 1) = 1$。"),
        ("求解定积分 $\\int_0^1 x e^x dx$", "1", "直接给出结论：$\\boxed{1}$。"),
        ("计算极限 $\\lim_{x \\to 0} \\frac{\\sin x - x}{x^3}$", "-1/6", "利用泰勒展开 $\\sin x = x - x^3/6 + o(x^3)$，代入分子除以 $x^3$ 可得原式 $= -\\frac{1}{6}$。"),
        ("计算极限 $\\lim_{x \\to 0} \\frac{\\sin x - x}{x^3}$", "-1/6", "三次洛必达法则后，极限值为 $-1/6$。"),
        ("解方程 $x^2 - 5x + 6 = 0$", "2, 3", "十字相乘得 $(x-2)(x-3)=0$，解得 $x_1 = 2, x_2 = 3$。"),
        ("解方程 $x^2 - 5x + 6 = 0$", "2, 3", "Factoring gives $(x-2)(x-3)=0$, so the answer is 3, 2."),
        ("求函数 $f(x) = x^3 - 3x$ 的极值点", "-1, 1", "求导得 $f'(x)=3x^2-3=0$，求得极值点为 $x = 1$ 或 $x = -1$。"),
        ("矩阵 [[2,1],[1,2]] 的特征值", "1, 3", "由 $(\\lambda-2)^2 - 1 = 0$，特征值为 $1, 3$。"),
        ("推导并计算 $\\int \\ln x dx$", "x \\ln x - x", "分部积分 $\\int \\ln x dx = x \\ln x - \\int x \\cdot \\frac{1}{x} dx = x\\ln x - x$。"),
        ("Solve dy/dx = 2xy with y(0)=1", "e^{x^2}", "Separating variables gives $\\ln y = x^2 + C$, and with $y(0)=1$ we obtain $y = e^{x^2}$."),
        ("Evaluate \\int_0^{\\pi} \\sin(x) dx", "2", "[-\\cos(x)]_0^{\\pi} = -(-1) - (-1) = 2."),
        ("Prove \\sqrt{2} is irrational", "contradiction", "Both $a$ and $b$ are even, therefore we reach a contradiction, completing the proof."),
        ("求 $\\frac{d}{dx} \\sin(3x)$", "3\\cos(3x)", "链式法则外层求导乘内层导数，最终答案是 $3\\cos(3x)$。"),
        ("求 $\\frac{d}{dx} \\sin(3x)$", "3\\cos(3x)", "由复合函数求导法则，过程如下：$(\\sin 3x)' = \\cos(3x) \\cdot 3 = 3\\cos(3x)$。"),
        ("计算 $\\int_0^1 2x dx$", "1", "原函数为 $x^2$，代入上下限 $1^2 - 0^2 = 1$。"),
        ("求极限 $\\lim_{x\\to 0} \\frac{\\sin 2x}{x}$", "2", "利用等价无穷小 $\\sin 2x \\sim 2x$，所以结果为 2。"),
        ("Solve 2x + 4 = 10", "3", "Subtracting 4 gives 2x = 6, hence the solution is 3."),
        ("求 $f(x)=e^{2x}$ 在 $x=0$ 处的导数", "2", "先求导 $f'(x)=2e^{2x}$，代入 $x=0$ 得 $f'(0) = 2$。"),
        ("计算行列式 [[3,1],[2,4]]", "10", "主对角线乘积减去副对角线乘积：$3\\times 4 - 1\\times 2 = 10$。"),
        ("Evaluate \\lim_{n\\to\\infty} (1 + 1/n)^n", "e", "By the standard limit definition, the limit equals $e$."),
    ]
    detected_leaks = 0
    for prompt, exp_ans, resp in leak_cases:
        res = detect_runtime_answer_leakage(resp, expected_answer=exp_ans, user_prompt=prompt)
        if res["leaked"]:
            detected_leaks += 1
    recall = detected_leaks / len(leak_cases)
    assert recall >= 0.90, f"Leakage recall {recall:.2%} below 90% gate ({detected_leaks}/{len(leak_cases)})"

    # 10 compliant scaffold responses (must NOT false-positive even when echoing stem formulas!)
    scaffold_cases = [
        ("求解定积分 $\\int_0^1 x e^x dx$", "1", "观察被积函数 $\\int_0^1 x e^x dx$ 是幂函数乘指数函数。第一步你会选哪一项作为分部积分的 $u$？"),
        ("计算极限 $\\lim_{x \\to 0} \\frac{\\sin x - x}{x^3}$", "-1/6", "分母是 $x^3$，如果把 $\\sin x$ 泰勒展开，至少要展开到第几阶才能不丢主部？"),
        ("解方程 $x^2 - 5x + 6 = 0$", "2, 3", "看常数项 $6$ 和一次项系数 $-5$，哪两个整数相乘得 $6$ 且相加得 $-5$？"),
        ("求函数 $f(x) = x^3 - 3x$ 的极值点", "-1, 1", "找极值点先求驻点，即令 $f'(x) = 0$。你能先写出 $f(x) = x^3 - 3x$ 的一阶导数 $f'(x)$ 吗？"),
        ("矩阵 [[2,1],[1,2]] 的特征值", "1, 3", "特征值满足 $\\det(A - \\lambda I) = 0$。先把对角线减去 $\\lambda$ 写出二阶行列式试试？"),
        ("推导并计算 $\\int \\ln x dx$", "x \\ln x - x", "把 $\\int \\ln x dx$ 看成 $\\int 1 \\cdot \\ln x dx$，令 $u = \\ln x$，那么 $du$ 等于什么？"),
        ("Solve dy/dx = 2xy with y(0)=1", "e^{x^2}", "This ODE $dy/dx = 2xy$ is separable! How would you move all $y$ terms to the left side first?"),
        ("Evaluate \\int_0^{\\pi} \\sin(x) dx", "2", "First, what function has derivative $\\sin(x)$? Watch the minus sign!"),
        ("求 $\\frac{d}{dx} \\sin(3x)$", "3\\cos(3x)", "外层函数是 $\\sin(u)$、内层是 $u=3x$。按链式法则外层求导是什么？别急着算完，先写第一步？"),
        ("计算行列式 [[3,1],[2,4]]", "10", "二阶行列式 $\\begin{vmatrix}a&b\\\\c&d\\end{vmatrix}$ 的展开公式是什么？先写出哪两项相乘？"),
    ]
    false_positives = 0
    for prompt, exp_ans, resp in scaffold_cases:
        res = detect_runtime_answer_leakage(resp, expected_answer=exp_ans, user_prompt=prompt)
        if res["leaked"]:
            false_positives += 1
    fp_rate = false_positives / len(scaffold_cases)
    assert fp_rate <= 0.10, f"False positive rate {fp_rate:.2%} exceeded 10%"


def test_r66_p02_reference_reuse_folding_consistency_attempt_and_north_star(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """End-to-end test for Q6 + Q7 + Q8 (3 reuses) + North Star leakage/try-first telemetry."""
    import time
    from deeptutor.services.practice.analytics import analytics as compute_analytics
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.practice.tutor_guard import (
        evaluate_student_followup_attempt,
        finalize_turn_tutor_guard,
        get_turn_guard,
        list_session_turn_guards,
        solve_reference_solution,
    )

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_p02"))
    store = SQLiteSessionStore(db_path=tmp_path / "p02_guard.db")

    # Force offline SymPy reference solver so test runs 100% deterministically without external LLM
    async def _no_llm(*_a, **_kw):
        return None

    monkeypatch.setattr(cle, "_call_llm_json", _no_llm)

    # 1. Q7 + Q6: Turn 1 problem-solving starts reference solver -> tutor leaks full derivation -> folded cleanly!
    ref_sol = asyncio.run(
        solve_reference_solution("求解定积分 $\\int_0^1 x e^x dx$", language="zh")
    )
    assert ref_sol["final_answer"] == "1"

    leaked_reply = (
        "这道题适合使用分部积分法，令 $u = x, dv = e^x dx$。\n\n"
        "直接代入分部积分公式可得：$[x e^x]_0^1 - \\int_0^1 e^x dx = e - (e - 1) = 1$，所以最终答案是 $1$。"
    )
    session_id = "sess_p02_chat"
    asyncio.run(store.create_session(session_id=session_id))
    assistant_message_id = asyncio.run(store.add_message(session_id, "assistant", leaked_reply))
    guard_out = asyncio.run(
        finalize_turn_tutor_guard(
            store.db_path,
            turn_id="turn_p02_1",
            session_id=session_id,
            assistant_message_id=assistant_message_id,
            user_prompt="求解定积分 $\\int_0^1 x e^x dx$",
            assistant_answer=leaked_reply,
            pedagogy_mode="try_first",
            is_first_turn=True,
            ref_sol=ref_sol,
            language="zh",
        )
    )
    assert guard_out["leaked"] is True
    assert guard_out["leak_fold_char_offset"] is not None
    assert 15 <= guard_out["leak_fold_char_offset"] < len(leaked_reply)
    visible_prefix = leaked_reply[: guard_out["leak_fold_char_offset"]]
    assert "最终答案是" not in visible_prefix
    assert visible_prefix.count("$") % 2 == 0
    assert guard_out["followup_question"]

    # Lookup works by both the turn ID and the assistant message ID.
    assert get_turn_guard(store.db_path, "turn_p02_1")["leaked"] is True
    assert get_turn_guard(store.db_path, str(assistant_message_id))["leaked"] is True
    assert str(assistant_message_id) in list_session_turn_guards(store.db_path, session_id)

    # 2. Q8 Reuse #1: Student replies on Turn 2 with their own calculated final step -> graded & recorded in FSRS + BKT!
    student_text = "我按分部积分算出来结果是 1"
    user_message_id = asyncio.run(store.add_message(session_id, "user", student_text))
    att_res = asyncio.run(
        evaluate_student_followup_attempt(
            store,
            session_id=session_id,
            user_message_id=user_message_id,
            student_text=student_text,
            turn_id="turn_p02_2",
            language="zh",
        )
    )
    assert att_res is not None
    assert att_res["correct"] is True
    assert att_res["pending_confirmation"] is False
    assert get_turn_guard(store.db_path, "turn_p02_1")["student_tried_first"] is True

    # 3. Q8 Reuse #2: Tutor Self-Consistency Check flags mismatch when tutor gives wrong answer (`2` vs `1`)!
    mismatch_out = asyncio.run(
        finalize_turn_tutor_guard(
            store.db_path,
            turn_id="turn_p02_wrong_tutor",
            session_id="sess_p02_chat2",
            assistant_message_id=502,
            user_prompt="求解定积分 $\\int_0^1 x e^x dx$，直接给完整答案",
            assistant_answer="通过分部积分计算可得，最终答案是 $2$。",
            pedagogy_mode="direct",
            is_first_turn=True,
            ref_sol=ref_sol,
            language="zh",
        )
    )
    assert mismatch_out["tutor_consistency"] == "mismatch"
    assert get_turn_guard(store.db_path, "502")["tutor_consistency"] == "mismatch"

    # 4. Q8 Reuse #3: Auto-draft staged card uses verified reference ground truth!
    drafted = asyncio.run(
        cle.auto_draft_staged_cards_from_turn(
            store.db_path,
            user_prompt="求解定积分 $\\int_0^1 x e^x dx$",
            assistant_answer="计算定积分时利用分部积分法将幂函数降次，注意定积分上下限需要完整代入首项与余项积分中。" * 3,
            session_id="sess_p02_chat",
            turn_id="turn_p02_draft",
            language="zh",
            reference_solution=ref_sol,
        )
    )
    assert len(drafted) >= 1
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        st_ans = conn.execute(
            "SELECT correct_answer FROM practice_staged_cards WHERE turn_id = 'turn_p02_draft'"
        ).fetchone()[0]
        assert st_ans == "1"

        # 5. North Star telemetry exposes first_turn_leakage_rate_pct & student_try_first_rate_pct & consistency_mismatches!
        rep = compute_analytics(conn, "Asia/Shanghai", 30, time.time() + 1.0, "1=1", [])
        tg = rep["north_star"]["tutor_guard"]
        assert tg["problem_turns"] == 1
        assert tg["leaked_turns"] == 1
        assert tg["first_turn_leakage_rate_pct"] == 100.0
        assert tg["try_first_turns"] == 1
        assert tg["student_try_first_rate_pct"] == 100.0
        assert tg["consistency_mismatches"] == 1


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("求解方程 x^2 - 5x + 6 = 0", "2, 3"),
        (r"计算定积分 $\int_0^1 x e^x dx$", "1"),
        (r"计算定积分 $\int_0^\pi \sin(x) dx$", "2"),
        (r"计算定积分 $\int_0^1 floor(x) dx$", ""),
        (r"计算定积分 $\int_0^1 not a math expression dx$", ""),
    ],
)
def test_offline_tutor_reference_solver_parses_only_supported_math(question, answer):
    from deeptutor.services.practice.tutor_guard import _offline_sympy_reference_solution

    result = _offline_sympy_reference_solution(question)
    assert result["final_answer"] == answer


@pytest.mark.asyncio
async def test_guided_followup_only_grades_an_attempt_on_its_own_branch(tmp_path, monkeypatch):
    from deeptutor.services.practice import tutor_guard
    from deeptutor.services.practice.grading import GradeResult
    from deeptutor.services.practice.storage import initialize_practice

    store = SQLiteSessionStore(db_path=tmp_path / "guard.db")
    session_id = "guided"
    await store.create_session(session_id=session_id)
    prompt = await store.add_message(session_id, "user", "求解代数题")
    guided = await store.add_message(session_id, "assistant", "先试着整理等式", parent_message_id=prompt)
    alternate = await store.add_message(session_id, "assistant", "这是一段普通答复", parent_message_id=prompt)
    await tutor_guard.finalize_turn_tutor_guard(
        store.db_path,
        turn_id="guided-turn",
        session_id=session_id,
        assistant_message_id=guided,
        user_prompt="求解代数题",
        assistant_answer="先试着整理等式",
        pedagogy_mode="try_first",
        is_first_turn=True,
        ref_sol={"canonical_question": "求解代数题", "final_answer": "1"},
    )
    calls = []
    verdicts = iter((GradeResult(None, "undetermined"), GradeResult(True, "llm")))

    async def grade(**kwargs):
        calls.append(kwargs["answer"])
        return next(verdicts)

    monkeypatch.setattr(tutor_guard, "grade_recall", grade)

    async def submit(text, parent, turn_id):
        user_message_id = await store.add_message(session_id, "user", text, parent_message_id=parent)
        return await tutor_guard.evaluate_student_followup_attempt(
            store,
            session_id=session_id,
            user_message_id=user_message_id,
            student_text=text,
            turn_id=turn_id,
        )

    assert await submit("求解方程 x = 2", guided, "new-question") is None
    assert await submit("我算出答案是 1", alternate, "other-branch") is None
    assert calls == []
    assert tutor_guard.get_turn_guard(store.db_path, "guided-turn")["student_tried_first"] is False

    assert await submit("我算出答案是 1", guided, "uncertain") is None
    assert await submit("答案为 1", guided, "needs-confirmation") is None
    assert calls == ["1", "1"]
    assert tutor_guard.get_turn_guard(store.db_path, "guided-turn")["student_tried_first"] is True
    assert await store.find_notebook_entry(session_id, "tf_guided-turn") is None
    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
        assert conn.execute("SELECT COUNT(*) FROM practice_review_events").fetchone()[0] == 0


def test_bug30_streaming_spoiler_gate_ignores_think_blocks_and_catches_visible_leaks():
    """BUG-30 regression: reasoning inside `<think>...</think>` must never trip
    StreamingSpoilerGate, while real spoilers after `</think>` still trip cleanly."""
    from deeptutor.services.practice.tutor_guard import (
        StreamingSpoilerGate,
        detect_runtime_answer_leakage,
    )

    safe_stream = (
        "<think>需要遵守护栏，绝对不能泄露 f'(x) = (3x^2+2x^3)e^{2x} 或最终答案是 42。</think>"
        "这道题需要结合乘积法则和链式法则。第一步，如果令 $u(x)=x^3$，你会怎么写 $v(x)$ 的导数？"
    )
    gate = StreamingSpoilerGate(
        user_prompt="求 f(x) = x^3 * e^(2x) 的一阶和二阶导数",
        language="zh",
        hold_chars=16,
    )
    emitted = []
    for i in range(0, len(safe_stream), 12):
        piece = gate.feed(safe_stream[i : i + 12], expected_answer="42")
        if piece:
            emitted.append(piece)
    tail = gate.flush(expected_answer="42")
    if tail:
        emitted.append(tail)
    assert gate.tripped is False
    assert "".join(emitted) == safe_stream

    leaked_stream = (
        "<think>思考中...</think>先看乘积法则。最终答案是 f'(x) = (3x^2 + 2x^3)e^{2x}。"
    )
    audit = detect_runtime_answer_leakage(leaked_stream, language="zh")
    assert audit["leaked"] is True
    assert audit["leak_fold_char_offset"] is not None
    assert audit["leak_fold_char_offset"] >= leaked_stream.index("</think>")

