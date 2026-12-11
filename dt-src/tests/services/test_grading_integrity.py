"""Round 66 P0.1: 60-case grading integrity regression gate.

Gate: false-positive rate <= 2% (a wrong/fragmentary answer judged correct),
false-negative rate <= 10% (an equivalent answer not recognised deterministically).
`None` expectation = must stay undetermined (escalate to LLM), never auto-pass.
"""

from __future__ import annotations

import pytest

from deeptutor.services.practice.grading import (
    GradeResult,
    grade_deterministic,
    match_draft_to_options,
)
from tests.cognition_assertions import persisted_kc

T, F, U = True, False, None

CASES: list[tuple[str, str, bool | None]] = [
    # --- exact / normalisation ---
    ("单调且有界", "单调且有界", T),
    ("单调且有界", " 单调且有界。", T),
    ("continuous", "Continuous", T),
    ("$f(x)$", "f(x)", T),
    ("对", "正确", T),
    ("True", "错", F),
    ("连续", "", F),
    # --- numeric ---
    ("0.5", "1/2", T),
    ("50%", "0.5", T),
    ("\\frac{3}{4}", "0.75", T),
    ("1,000", "1000", T),
    ("2", "3", F),
    ("0.333", "1/3", F),
    ("-1", "1", F),
    # --- symbolic equivalence (Math-Verify / SymPy) ---
    ("\\frac{f(b)-f(a)}{b-a}", "(f(b)-f(a))/(b-a)", T),
    ("3\\cos(3x)", "3\\cos 3x", T),
    ("3\\cos(3x)", "3*cos(3*x)", T),
    ("x^2+2x+1", "(x+1)^2", T),
    ("\\sqrt{2}/2", "\\frac{1}{\\sqrt{2}}", T),
    ("2x", "x+x", T),
    ("e^{2x}", "(e^x)^2", T),
    ("\\sin^2 x + \\cos^2 x", "1", T),
    ("\\ln(ab)", "\\ln a + \\ln b", T),
    ("(x-1)e^x", "xe^x - e^x", T),
    ("\\frac{1}{x}", "x^{-1}", T),
    ("2\\pi", "6.2832", T),
    ("[a,b]", "[a,b]", T),
    ("-x/y", "-\\frac{x}{y}", T),
    ("\\frac{dy}{dx}=-\\frac{x}{y}", "-x/y", T),
    ("a^2-b^2", "(a-b)(a+b)", T),
    # --- wrong but well-formed math must be rejected ---
    ("3\\cos(3x)", "\\cos(3x)", F),
    ("3\\cos(3x)", "-3\\cos(3x)", F),
    ("x^2+2x+1", "(x-1)^2", F),
    ("[a,b]", "(a,b)", F),
    ("(x-1)e^x", "(x+1)e^x", F),
    ("2x", "x^2", F),
    ("\\frac{1}{x}", "\\ln x", F),
    ("e^{2x}", "2e^x", F),
    ("-x/y", "x/y", F),
    ("a^2-b^2", "(a-b)^2", F),
    # --- fragments of the reference must NEVER pass (R66 hotfix class) ---
    ("\\frac{f(b)-f(a)}{b-a}", "frac", F),
    ("\\frac{f(b)-f(a)}{b-a}", "f(b)", F),
    ("\\frac{f(b)-f(a)}{b-a}", "b-a", F),
    ("3\\cos(3x)", "cos", F),
    ("x^2+2x+1", "x^2", F),
    ("单调且有界", "单调", F),
    ("在闭区间上连续且在开区间内可导", "可导", F),
    ("continuity", "conti", F),
    # --- semantic wording: must escalate (undetermined), never auto-pass ---
    ("continuity", "continuous", U),
    ("在闭区间上连续", "闭区间连续", U),
    ("外层求导乘以内层导数", "先对外层求导再乘内层的导数", U),
    ("互斥事件交集为空", "两个事件不能同时发生", U),
    ("monotone and bounded", "bounded monotonic", U),
    ("因为特征值不同所以内积为零", "特征值相异导致正交", U),
    # --- negation / reversal traps must not auto-pass ---
    ("必须连续", "不必连续", U),
    ("充分条件", "必要条件", U),
    ("increasing", "decreasing", U),
    # --- answer with extra prose around math ---
    ("2", "答案是 3", U),
    ("1/2", "我觉得是0.5", U),
    ("x=2", "x = 2", T),
]


def test_case_count_is_sixty():
    assert len(CASES) == 60


def _outcome(expected: str, answer: str) -> GradeResult:
    return grade_deterministic(expected, answer)


def test_grading_integrity_gate():
    false_pos: list[tuple[str, str, object]] = []
    false_neg: list[tuple[str, str, object]] = []
    undetermined_violations: list[tuple[str, str, object]] = []
    positives = sum(1 for *_ , w in CASES if w is True)
    non_positives = len(CASES) - positives

    for expected, answer, want in CASES:
        res = _outcome(expected, answer)
        if want is True and res.correct is not True:
            false_neg.append((expected, answer, res))
        if want is not True and res.correct is True:
            false_pos.append((expected, answer, res))
        if want is None and res.correct is False and res.tier not in {"exact"}:
            # A semantic answer judged "wrong" by a math parser is also a grading bug.
            undetermined_violations.append((expected, answer, res))

    fp_rate = len(false_pos) / max(1, non_positives)
    fn_rate = len(false_neg) / max(1, positives)
    report = (
        f"FP {len(false_pos)}/{non_positives}={fp_rate:.1%} {false_pos}\n"
        f"FN {len(false_neg)}/{positives}={fn_rate:.1%} {false_neg}\n"
        f"semantic-misjudged {undetermined_violations}"
    )
    assert fp_rate <= 0.02, report
    assert fn_rate <= 0.10, report
    assert not undetermined_violations, report


@pytest.mark.parametrize("expected,answer", [("x = 2", "y = 2"), ("$x^2$", "$X^2$"), ("$\\leftarrow$", "arrow")])
def test_distinct_math_symbols_or_assignment_labels_never_pass(expected, answer):
    assert grade_deterministic(expected, answer).correct is not True


@pytest.mark.parametrize(
    "draft,verdict,key",
    [
        ("3cos(3x)", "correct", "A"),
        ("$3\\cos 3x$", "correct", "A"),
        ("cos(3x)", "distractor", "B"),
        ("外层乘内层导数", "undetermined", None),
        ("", "undetermined", None),
    ],
)
def test_recall_first_draft_matching(draft, verdict, key):
    options = {"A": "$3\\cos(3x)$", "B": "$\\cos(3x)$", "C": "$-3\\cos(3x)$", "D": "$3\\sin(3x)$"}
    res = match_draft_to_options(draft, options, {"A"})
    assert res["verdict"] == verdict
    assert res["matched_key"] == key


def test_r66_p01_pending_confirmation_promotion_recall_draft_bkt_and_reading_gate(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    """End-to-end backend test for R66 P0.1 Q1/Q2/Q3/Q4 & Reading Gate evidence."""
    import asyncio
    import sqlite3
    import time
    from unittest.mock import AsyncMock

    from deeptutor.services.practice import closed_loop_engine as cle, misconceptions
    from deeptutor.services.practice.learner_model import compute_kc_mastery_states
    from deeptutor.services.practice.scheduler import DAY
    from deeptutor.services.practice.storage import PracticeStore, ReviewConflict, initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r66_p01"))
    store = SQLiteSessionStore(tmp_path / "r66_p01.db")
    repo = PracticeStore(store.db_path)

    asyncio.run(store.ensure_notebook_session("sess_r66", "R66 P0.1"))
    asyncio.run(
        store.upsert_notebook_entries(
            "sess_r66",
            [
                {
                    "question_id": "q_concept_llm",
                    "question": "为什么拉格朗日中值定理要求闭区间连续？",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": "保证辅助函数在端点处连续并满足罗尔定理最值定理条件",
                    "explanation": "闭区间连续才能应用最值定理。",
                    "is_correct": False,
                    "knowledge_point_id": "kc_mvt_premise",
                },
                {
                    "question_id": "q_mcq_gen",
                    "question": "对 $\\sin(3x)$ 求导：",
                    "question_type": "single_choice",
                    "options": {"A": "$3\\cos(3x)$", "B": "$\\cos(3x)$"},
                    "correct_answer": "A",
                    "explanation": "链式法则。",
                    "is_correct": False,
                    "knowledge_point_id": "kc_chain_gen",
                },
                {
                    "question_id": "q_mcq_plain",
                    "question": "对 $\\cos(2x)$ 求导：",
                    "question_type": "single_choice",
                    "options": {"A": "$-2\\sin(2x)$", "B": "$2\\sin(2x)$"},
                    "correct_answer": "A",
                    "explanation": "链式法则。",
                    "is_correct": False,
                    "knowledge_point_id": "kc_chain_plain",
                },
            ],
        )
    )
    e_concept = asyncio.run(store.find_notebook_entry("sess_r66", "q_concept_llm"))
    e_mcq_gen = asyncio.run(store.find_notebook_entry("sess_r66", "q_mcq_gen"))
    e_mcq_plain = asyncio.run(store.find_notebook_entry("sess_r66", "q_mcq_plain"))
    assert e_concept and e_mcq_gen and e_mcq_plain
    with store._connect() as conn:  # type: ignore[attr-defined]
        initialize_practice(conn)

    t0 = time.time() - 3 * DAY
    monkeypatch.setattr(time, "time", lambda: t0)

    # 1. Q1 + Q2: First LLM-only rubric pass -> pending_confirmation=True, NOT independent!
    monkeypatch.setattr(
        cle,
        "_call_llm_json",
        AsyncMock(
            return_value={
                "transcribed_steps": ["端点不连续可能无界或取不到极值"],
                "rubric_items": [
                    {"criterion": "指出最值定理前提", "points": 5, "earned": 5, "hit": True, "comment": "准确"},
                    {"criterion": "衔接罗尔定理", "points": 5, "earned": 5, "hit": True, "comment": "完整"},
                ],
                "earliest_error_step": None,
                "earliest_error_text": "",
                "error_category": "complete",
                "bug_tag": "",
                "feedback_summary": "逻辑清晰",
                "rephrase_question": "若去掉闭区间端点连续性，举反例说明中值定理哪一步推导会断裂？",
            }
        ),
    )
    g1 = asyncio.run(
        cle.grade_subjective_submission(
            store.db_path,
            entry=e_concept,
            user_answer="需要闭区间连续才能应用魏尔斯特拉斯最值定理进而推出罗尔定理",
        )
    )
    assert g1["grading_mode"] == "ai_rubric"
    st_c0 = repo.state(e_concept["id"])
    out1 = repo.review(
        e_concept["id"],
        "r66_req_llm_1",
        st_c0["version"],
        "good",
        "需要闭区间连续才能应用魏尔斯特拉斯最值定理进而推出罗尔定理",
        now=t0,
        grade_token=g1["grade_token"],
    )
    assert out1["pending_confirmation"] is True
    assert out1["mastered"] is False
    assert repo.evidence(e_concept["id"])["state"] == "pending"
    kc_after_1 = compute_kc_mastery_states(store.db_path, now=t0 + 60)
    assert kc_after_1[persisted_kc(store.db_path, "kc_mvt_premise")]["verified_attempts"] == 0

    # A subsequent, unsaved grading preview belongs to a different answer
    # attempt and must not replace the saved attempt's confirmation question.
    mock_grade = cle._call_llm_json
    first_prompt = mock_grade.return_value["rephrase_question"]
    monkeypatch.setattr(time, "time", lambda: t0 + 30)
    mock_grade.return_value = {**mock_grade.return_value, "rephrase_question": "另一份未保存的复核问题"}
    asyncio.run(cle.grade_subjective_submission(
        store.db_path, entry=e_concept, user_answer="端点连续保障闭区间上能够找到极值",
    ))

    # Context >=1 day later surfaces rephrased_question & ready_for_strict_recheck!
    ctx_delayed = repo.confirmation_context(e_concept["id"], entry=e_concept, now=t0 + DAY + 60)
    assert ctx_delayed["pending_confirmation"] is True
    assert ctx_delayed["ready_for_strict_recheck"] is True
    assert ctx_delayed["rephrased_question"] == first_prompt
    assert "confirmation_source_request_id" not in ctx_delayed
    edited_entry = {**e_concept, "question": "请陈述罗尔定理的全部条件"}
    edited_ctx = repo.confirmation_context(e_concept["id"], entry=edited_entry, now=t0 + DAY + 60)
    assert not edited_ctx["ready_for_strict_recheck"]
    assert edited_ctx["rephrased_question"] is None

    # Delayed strict recheck (>=1d) promotes to confirmed_after_delay=True & independent!
    # Patch confirmation_context clock via monkeypatch on time.time for grade_subjective_submission
    monkeypatch.setattr(time, "time", lambda: t0 + DAY + 120)
    original_answer_grade = asyncio.run(cle.grade_subjective_submission(
        store.db_path, entry=e_concept, user_answer=e_concept["correct_answer"],
    ))
    assert original_answer_grade["grading_mode"] == "ai_rubric_strict"
    assert first_prompt in mock_grade.call_args.args[1]

    ocr_answer = "例如端点跳跃间断会导致无法用最值定理找内部极值点，罗尔定理失效"
    mock_grade.return_value = {**mock_grade.return_value, "transcribed_steps": [ocr_answer]}
    exam_grade = asyncio.run(cle.grade_subjective_submission(
        store.db_path, entry=e_concept, image_base64="data:image/png;base64,iVBORw0KGgo=", exam_mode=True,
    ))
    assert exam_grade["grading_mode"] == "multimodal_rubric"
    assert mock_grade.call_args.args[1].startswith(f"题目：{e_concept['question']}\n")
    assert first_prompt not in mock_grade.call_args.args[1]

    g2 = asyncio.run(
        cle.grade_subjective_submission(
            store.db_path,
            entry=e_concept,
            image_base64="data:image/png;base64,iVBORw0KGgo=",
        )
    )
    assert first_prompt in mock_grade.call_args.args[1]
    assert g2["grading_mode"] == "multimodal_rubric_strict"

    # Isolate the receipt binding by changing the source review ID without
    # changing the ordinary version check.
    request_id = "r66_req_llm_1"
    with repo.connect() as conn:
        conn.execute(
            "UPDATE practice_review_events SET request_id=? WHERE request_id=?",
            ("r66_other_review", request_id),
        )
    with pytest.raises(ReviewConflict, match="confirmation attempt changed"):
        repo.review(
            e_concept["id"], "r66_req_llm_2", out1["version"], "good", ocr_answer,
            now=t0 + DAY + 120, grade_token=g2["grade_token"],
        )
    with repo.connect() as conn:
        conn.execute(
            "UPDATE practice_review_events SET request_id=? WHERE request_id=?",
            (request_id, "r66_other_review"),
        )
    out2 = repo.review(
        e_concept["id"],
        "r66_req_llm_2",
        out1["version"],
        "good",
        ocr_answer,
        now=t0 + DAY + 120,
        grade_token=g2["grade_token"],
    )
    assert out2.get("confirmed_after_delay") is True
    assert out2.get("pending_confirmation") is None
    assert out2["mastered"] is True
    assert repo.evidence(e_concept["id"])["state"] == "independent"
    kc_after_2 = compute_kc_mastery_states(store.db_path, now=t0 + DAY + 130)
    assert kc_after_2[persisted_kc(store.db_path, "kc_mvt_premise")]["verified_attempts"] == 1
    assert (
        kc_after_2[persisted_kc(store.db_path, "kc_mvt_premise")]["pending_confirmation"] is False
    )

    # 2. Q3 + Q4: Recall-first draft matching boosts BKT over plain MCQ recognition!
    def cold_misconception_lookup(db_path, *args, **kwargs):
        # The first lookup may need a write lock to initialize its tables.
        with sqlite3.connect(db_path, timeout=0) as conn:
            conn.execute("BEGIN IMMEDIATE")
            misconceptions.ensure_misconception_tables(conn)
        return {"tag": "漏乘内层导数"}

    monkeypatch.setattr(misconceptions, "lookup_distractor_misconception", cold_misconception_lookup)
    d_bad = repo.grade_recall_draft(e_mcq_gen["id"], "cos(3x)", now=t0)
    assert d_bad["verdict"] == "distractor" and d_bad["matched_key"] == "B"
    assert d_bad["misconception_tag"] == "漏乘内层导数"

    d_ok = repo.grade_recall_draft(e_mcq_gen["id"], "3*cos(3*x)", now=t0 + 5)
    assert d_ok["verdict"] == "correct" and d_ok["matched_key"] == "A"

    out_gen = repo.review(
        e_mcq_gen["id"],
        "r66_req_mcq_gen",
        repo.state(e_mcq_gen["id"])["version"],
        "good",
        "A",
        now=t0 + 10,
    )
    assert out_gen["generative_recall"] is True

    out_plain = repo.review(
        e_mcq_plain["id"],
        "r66_req_mcq_plain",
        repo.state(e_mcq_plain["id"])["version"],
        "good",
        "A",
        now=t0 + 10,
    )
    assert out_plain.get("generative_recall") is None
    kc_cmp = compute_kc_mastery_states(store.db_path, now=t0 + 20)
    assert (
        kc_cmp[persisted_kc(store.db_path, "kc_chain_gen")]["p_mastery"]
        > kc_cmp[persisted_kc(store.db_path, "kc_chain_plain")]["p_mastery"]
    )

    # 3. Reading Brief Gate uses unified server grading & records evidence on BOTH pass and fail!
    monkeypatch.setattr(cle, "_call_llm_json", AsyncMock(return_value=None))
    monkeypatch.setattr(
        cle,
        "_load_reading_excerpt_with_vision",
        lambda mid, loc, max_chars=2400: (
            "拉格朗日中值定理要求函数 $f(x)$ 在闭区间 $[a,b]$ 上连续且在开区间 $(a,b)$ 内可导，则至少存在一点 $\\xi \\in (a,b)$ 使得 $f'(\\xi) = \\frac{f(b)-f(a)}{b-a}$。",
            "",
            False,
        ),
    )
    brief = asyncio.run(
        cle.generate_reading_active_brief(
            store.db_path, material_id="mat_r66", locator=5, language="zh"
        )
    )
    rb_cid = brief["gate_question"]["check_id"]
    assert rb_cid.startswith("mc_rb_")
    # Fragment "frac" MUST fail on server
    miss_res = asyncio.run(cle.commit_turn_micro_check(store, check_id=rb_cid, user_answer="frac"))
    assert miss_res["is_correct"] is False
    assert repo.evidence(miss_res["entry_id"])["state"] == "unmastered"

    # Equivalent non-LaTeX math "(f(b)-f(a))/(b-a)" on a fresh brief MUST pass via Math-Verify AND record evidence!
    brief2 = asyncio.run(
        cle.generate_reading_active_brief(
            store.db_path, material_id="mat_r66", locator=6, language="zh"
        )
    )
    hit_res = asyncio.run(
        cle.commit_turn_micro_check(
            store,
            check_id=brief2["gate_question"]["check_id"],
            user_answer="f'(\\xi) = (f(b)-f(a))/(b-a)",
        )
    )
    assert hit_res["is_correct"] is True
    assert hit_res["grading_tier"] in {"math_verify", "sympy"}
    assert hit_res["pending_confirmation"] is False
    assert repo.evidence(hit_res["entry_id"])["state"] == "independent"

