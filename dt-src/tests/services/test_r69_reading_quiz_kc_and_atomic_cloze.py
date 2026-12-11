from __future__ import annotations

import sqlite3

import pytest

from deeptutor.learning.assessment import AssessmentRecord, record_assessment
from deeptutor.services.practice.card_quality import (
    audit_card_candidate,
    has_unbalanced_math_or_markdown,
    tokenize_atomic_markdown_math_spans,
)
from deeptutor.services.practice.closed_loop_engine import _build_extractive_cloze_from_text
from deeptutor.services.practice.encoding_ladder import _extract_deterministic_unit_question
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_immersive_reading_quiz_assigns_portable_canonical_kc_and_updates_bkt(
    tmp_path, monkeypatch
):
    """Round 69 P0.3 (F2 + Q4): Standalone Immersive Reading Quiz answers with empty
    `knowledge_point_id` must resolve clean portable sub-skill KCs across `notebook_entries`,
    `assessment_attempts`, `kc_registry`, and `compute_kc_mastery_states` (0% orphan rate)."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path))
    db_path = tmp_path / "r69_reading_quiz.db"
    store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)

    quiz_items = [
        {
            "question_id": "rq_prob_1",
            "question": "设事件 A 与 B 满足 P(A) > 0，利用贝叶斯公式计算后验条件概率 P(A|B) 需要哪些先验量？",
            "options": {
                "A": "先验概率 P(A) 与似然 P(B|A) 及全概率 P(B)",
                "B": "仅需 P(A) + P(B)",
                "C": "仅需样本均值",
                "D": "仅需方差",
            },
            "user_answer": "A",
            "correct_answer": "A",
            "result": "correct",
            "explanation": "由条件概率与贝叶斯定理 P(A|B) = P(A)P(B|A)/P(B)。",
            "expected_subskill": "条件概率与贝叶斯推断",
        },
        {
            "question_id": "rq_calc_2",
            "question": "计算定积分 \\int_0^1 2x e^{x^2} dx 时，令 u = x^2 做换元积分后的积分上下限变为多少？",
            "options": {
                "A": "0 到 1",
                "B": "0 到 2",
                "C": "1 到 e",
                "D": "-1 到 1",
            },
            "user_answer": "B",
            "correct_answer": "A",
            "result": "incorrect",
            "explanation": "定积分换元法要求同步变换积分上下限：x=0 时 u=0，x=1 时 u=1。",
            "expected_subskill": "定积分与换元积分",
        },
        {
            "question_id": "rq_la_3",
            "question": "若三阶矩阵 A 的三个特征值分别为 1, 2, 3，则矩阵 A 的行列式 det(A) 等于多少？",
            "options": {
                "A": "6",
                "B": "5",
                "C": "3",
                "D": "0",
            },
            "user_answer": "A",
            "correct_answer": "A",
            "result": "correct",
            "explanation": "方阵的行列式等于其所有特征值的乘积：1 * 2 * 3 = 6。",
            "expected_subskill": "特征值与相似对角化",
        },
    ]

    recorded_entry_ids: list[int] = []
    for idx, q in enumerate(quiz_items, start=1):
        rec = AssessmentRecord(
            session_id="",
            origin_type="document_analysis",
            origin_ref="mat_prob_calc_book",
            turn_id=f"quiz_turn_{idx}",
            question_id=q["question_id"],
            source="immersive_reading",
            assessment_type="quiz",
            result=q["result"],
            question=q["question"],
            question_type="choice",
            options=q["options"],
            user_answer=q["user_answer"],
            correct_answer=q["correct_answer"],
            explanation=q["explanation"],
            material_id="mat_prob_calc_book",
            material_title="高等工程数学讲义_2026扫描版.pdf",
            section_id="sec_1",
            section_title="第一节",
            mastery_path_id="",
            knowledge_point_id="",
            grading_method="option_match",
        )
        outcome = await record_assessment(rec)
        assert outcome.entry_id is not None and outcome.entry_id > 0
        recorded_entry_ids.append(int(outcome.entry_id))

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        nb_rows = conn.execute(
            "SELECT id, knowledge_point_id FROM notebook_entries ORDER BY id ASC"
        ).fetchall()
        assert len(nb_rows) == 3
        kc_ids = [str(r["knowledge_point_id"] or "").strip() for r in nb_rows]
        assert all(kc_ids), f"Expected 0% empty KC on reading quiz entries, got {kc_ids}"

        att_rows = conn.execute(
            "SELECT attempt_id, knowledge_point_id FROM assessment_attempts ORDER BY occurred_at ASC"
        ).fetchall()
        assert len(att_rows) == 3
        assert [str(r["knowledge_point_id"] or "").strip() for r in att_rows] == kc_ids

        reg_map = {
            str(r["kc_id"]): str(r["label"])
            for r in conn.execute("SELECT kc_id, label FROM kc_registry").fetchall()
        }
        resolved_labels = [reg_map.get(kid, "") for kid in kc_ids]
        assert resolved_labels == [item["expected_subskill"] for item in quiz_items]

        bkt_states = compute_kc_mastery_states(db_path)
        for kid in kc_ids:
            assert kid in bkt_states
            assert bkt_states[kid]["verified_attempts"] >= 1


def test_atomic_span_tokenizer_and_cloze_never_corrupt_latex_or_markdown():
    """Round 69 P0.3 (F2): Extractive cloze & unit fallback must parse `$...$` and `**...**`
    atomically left-to-right, never slicing across `$X$ ... $Y$` or leaving orphan `**`."""
    spans = tokenize_atomic_markdown_math_spans(
        "在 **条件概率** 定义中，若 $P(A) > 0$，则 $P(B|A) = P(AB)/P(A)$ 成立。"
    )
    kinds = [k for k, _ in spans]
    assert "bold" in kinds and kinds.count("math") == 2

    torture_corpora = [
        # Single-char math spans `$A$` + broken bold boundary in surrounding raw text
        "设事件 $A$ 与事件 $B$ 满足正概率前提，在已知 $A$ 发生的条件下条件概率定义为 $P(B|A) = P(AB)/P(A)$。",
        # Two single-char variables `$X$` and `$Y$` with plain-text technical phrase
        "设随机变量 $X$ 与 $Y$ 相互独立，则它们的协方差恒等于零且满足乘积期望分解性质。",
        # Bold technical term + single-char math spans
        "在概率公理化体系中，**全概率公式**能够将复杂事件 $B$ 按完备事件组 $A_i$ 进行加权分解。",
        # Linear algebra `\det` formula
        "若两个方阵 $A$ 与 $B$ 相似，则特征多项式不变且满足 $\\det(A) = \\det(B)$。",
        # Blank between two remaining valid `$...$` math spans (must NOT false-positive!)
        "拉格朗日中值定理要求函数 $f(x)$ 在闭区间 $[a,b]$ 上连续且在开区间 $(a,b)$ 内可导。",
    ]

    for idx, text in enumerate(torture_corpora, start=1):
        cloze = _build_extractive_cloze_from_text(text, language="zh")
        assert cloze is not None, f"Expected valid cloze for corpus #{idx}"
        prompt = cloze["prompt"]
        ans = cloze["expected_answer"]
        assert not has_unbalanced_math_or_markdown(prompt), f"Unbalanced prompt: {prompt}"
        assert not has_unbalanced_math_or_markdown(ans), f"Unbalanced answer: {ans}"
        assert "$A ____" not in prompt and "$X ____" not in prompt
        audit = audit_card_candidate(question=prompt, correct_answer=ans)
        assert audit["passed"] is True, f"Cloze failed SAQUET audit: {audit} | {prompt} -> {ans}"

        unit_q = _extract_deterministic_unit_question(
            unit_text=text,
            unit_locator=idx,
            material_title="高等数学",
            idx=idx,
            zh=True,
        )
        assert not has_unbalanced_math_or_markdown(unit_q["question"])
        assert not has_unbalanced_math_or_markdown(unit_q["expected_answer"])


def test_saquet_audit_hard_blocks_unbalanced_math_and_orphan_markdown():
    """Round 69 P0.3 (F2): `audit_card_candidate` must hard-block corrupted LaTeX/Markdown cards."""
    corrupted_cases = [
        ("【离线原文挖空核验】补全原文关键表述：已知 $A ____ A$ 的范围内", "发生之后**，在"),
        ("补全关键性质：设随机变量 $X ____ Y$ 相互独立", "与"),
        ("补全原文：这里残留了半截 **全概率公式 标记未闭合", "完备事件组"),
        ("补全公式：当条件满足时 $P(B|A) = P(AB)/P(A) 恒成立", "正概率前提"),
        ("补全推导：重要结论如下 $$A = ____ + B$$", "C"),
    ]
    for q_bad, a_bad in corrupted_cases:
        res = audit_card_candidate(question=q_bad, correct_answer=a_bad)
        assert res["passed"] is False, f"Expected hard block for {q_bad!r} / {a_bad!r}"
        assert "unbalanced_math_or_markdown" in res["issues"]

    # Escaped currency `\$` and inline code spans should NOT trigger false positives
    assert has_unbalanced_math_or_markdown(r"若预算为 \$100 且满足 `$PATH` 环境变量配置，求最优解。") is False
