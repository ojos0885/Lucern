"""Grade subjective submissions, issue review tokens and record rubric evidence."""

from __future__ import annotations

import asyncio
import logging
import math
from pathlib import Path
import time
from typing import Any
import uuid

from deeptutor.learning.pending import derive_subject_id, is_chem_subject
from deeptutor.services.cognition.objectives import record_practice_observation
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .llm_helpers import _call_llm_json, resolve_active_vision_tier
from .pedagogy import (
    RubricUnavailableError,
    _add_column_if_missing,
    _build_antigaming_fast_path_feedback,
    _evaluate_concept_rubric_antigaming,
    _extract_entry_rubric_points,
    ensure_closed_loop_tables,
)

logger = logging.getLogger(__name__)


async def grade_subjective_submission(
    db_path: Path,
    *,
    entry: dict[str, Any],
    user_answer: str = "",
    image_base64: str = "",
    language: str = "zh",
    exam_mode: bool = False,
) -> dict[str, Any]:
    """Grade symbolic fill-in, calculation, proof, subjective essay, OR handwritten scratchpad photo!

    Combines:
    1. PrairieLearn / Math-Verify SymPy symbolic equivalence + constant-offset detection.
    2. PrairieLearn AI Grading atomic Rubric Items (partial credit).
    3. ProcessBench earliest broken step localization + ErrorRadar 3-way error categorization.
    Never taints `answer_revealed`; records misses into `practice_step_diagnoses` for the Cognitive Ledger!
    """

    from deeptutor.services.practice.attempt_artifacts import (
        persist_attempt_artifact,
        save_scratchpad_image,
    )
    from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
    from deeptutor.services.practice.step_verifier import (
        _scrub_spoiler,
        check_step_limit,
        is_step_number,
        split_derivation_steps,
        valid_step_diagnosis,
        verify_derivation_steps,
    )
    from deeptutor.services.practice.storage import PracticeStore
    from deeptutor.utils.latex.text_safe import truncate_math_safe

    zh = language.lower().startswith("zh")
    entry_id = int(entry["id"])
    orig_q = str(entry.get("question") or "").strip()
    expected = str(entry.get("correct_answer") or "").strip()
    explanation = str(entry.get("explanation") or "").strip()
    ans_text = (user_answer or "").strip()
    subject_id = derive_subject_id(
        subject_id=str(entry.get("subject_id") or ""),
        knowledge_point_id=str(entry.get("knowledge_point_id") or ""),
        atlas_kc_id=str(entry.get("atlas_kc_id") or ""),
        kc_id=str(entry.get("kc_label") or entry.get("kc_id") or ""),
        verifier_plugin=str(entry.get("verifier_plugin") or ""),
    )
    is_chem = is_chem_subject(subject_id)
    v_plugin = str(entry.get("verifier_plugin") or "").strip() or ("chemistry" if is_chem else "")
    checker = str(entry.get("checker") or "").strip()
    img_url = ""
    artifact_id = f"art_{uuid.uuid4().hex[:20]}"
    scratchpad_images: list[dict[str, Any]] = []
    if image_base64:
        cleaned = image_base64.strip()
        img_url = (
            cleaned if cleaned.startswith("data:image/") else f"data:image/png;base64,{cleaned}"
        )

    if not ans_text and not img_url:
        raise ValueError("Please enter your answer or upload a handwritten scratchpad photo.")

    if image_base64:
        img_meta = save_scratchpad_image(
            db_path,
            entry_id=entry_id,
            artifact_id=artifact_id,
            idx=0,
            image_base64=image_base64,
        )
        scratchpad_images.append(img_meta)

    # Mock exams show the original question without the delayed prompt.
    confirmation_source = ""
    rephrased_question = None
    if not exam_mode:
        confirmation = await asyncio.to_thread(
            PracticeStore(db_path).confirmation_context, entry_id, entry, for_grading=True
        )
        confirmation_source = confirmation["confirmation_source_request_id"]
        rephrased_question = confirmation["rephrased_question"]
    is_strict_recheck = bool(confirmation_source)

    async def _try_deterministic_grade(ans_override: str | None = None) -> dict[str, Any] | None:
        from deeptutor.services.practice.grading import GradeResult, grade_deterministic

        eff_ans = (ans_override if ans_override is not None else ans_text).strip()
        if not eff_ans:
            return None

        det = await asyncio.to_thread(
            grade_deterministic,
            expected,
            eff_ans,
            question=orig_q,
            language=language,
            allow_sympy=(not is_chem),
            subject_id=subject_id,
            verifier_plugin=v_plugin,
            checker=checker,
        )
        if is_chem and det.tier == "exact" and det.correct is True and expected != eff_ans:
            det = GradeResult(False, "stem_chemistry", "chem_case_mismatch")
        if is_chem and (det.correct is None or det.feedback == "chem_case_mismatch"):
            from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

            stem_res = await asyncio.to_thread(
                dispatch_stem_answer,
                expected,
                eff_ans,
                question=orig_q,
                subject_id=subject_id,
                verifier_plugin="chemistry",
                checker=checker,
                language=language,
            )
            if stem_res is not None and stem_res.passed is not None:
                det = GradeResult(
                    stem_res.passed,
                    "sympy",
                    stem_res.misconception_code or stem_res.tier,
                    details={
                        **stem_res.details,
                        "stem_tier": stem_res.tier,
                        "misconception_code": stem_res.misconception_code,
                        "zero_spoiler_hint": stem_res.zero_spoiler_hint,
                        "bridge_zh": stem_res.bridge_zh,
                    },
                )
        if det.tier == "code_unit_test":
            ce = det.details.get("counterexample") if isinstance(det.details, dict) else None
            code_ok = bool(det.correct)
            ratio = 1.0 if code_ok else 0.3
            if not code_ok:
                btag = "边界/样本单元测试未通过" if zh else "Unit Test Counterexample"
                _record_rubric_diagnosis(
                    db_path,
                    entry,
                    step_num=1,
                    step_text=str((ce or {}).get("input") or eff_ans[:120]),
                    bug_tag=btag,
                    diagnosis=det.feedback,
                )
            code_rubric = [
                {
                    "criterion": "AST 静态安全与 Python 语法合规"
                    if zh
                    else "AST Sandbox & Python Syntax",
                    "points": 3,
                    "earned": 0
                    if (isinstance(det.details, dict) and det.details.get("policy_or_syntax_error"))
                    else 3,
                    "hit": not bool(
                        isinstance(det.details, dict) and det.details.get("policy_or_syntax_error")
                    ),
                    "comment": det.feedback
                    if (isinstance(det.details, dict) and det.details.get("policy_or_syntax_error"))
                    else ("静态安全与语法通过。" if zh else "Syntax & AST checks passed."),
                },
                {
                    "criterion": "沙盒单元测试与边界用例核验"
                    if zh
                    else "Sandboxed Unit & Edge Cases",
                    "points": 7,
                    "earned": 7 if code_ok else 0,
                    "hit": code_ok,
                    "comment": det.feedback,
                },
            ]
            code_btag = (
                "" if code_ok else ("边界/样本单元测试未通过" if zh else "Unit Test Counterexample")
            )
            code_err_text = "" if code_ok else str((ce or {}).get("input") or eff_ans[:120])
            code_err_cat = "complete" if code_ok else "premise_misuse"
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="code_unit_test",
                score_earned=10.0 if code_ok else 3.0,
                score_max=10.0,
                score_ratio=ratio,
                earliest_error_step=None if code_ok else 1,
                earliest_error_text=code_err_text,
                error_category=code_err_cat,
                bug_tag=code_btag,
                misconception_code="",
                feedback_summary=det.feedback,
                transcribed_steps=[eff_ans] if eff_ans else [],
                step_verdicts=[],
                rubric_items=code_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=code_ok,
                score_ratio=ratio,
                transcribed_steps=[eff_ans],
                grading_mode="code_unit_test",
                artifact_id=artifact_id,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": code_ok,
                "grading_mode": "code_unit_test",
                "score_earned": 10.0 if code_ok else 3.0,
                "score_max": 10.0,
                "score_ratio": ratio,
                "transcribed_steps": [],
                "step_verdicts": [],
                "code_counterexample": ce,
                "key_point_checklist": [],
                "rubric_items": code_rubric,
                "earliest_error_step": None if code_ok else 1,
                "earliest_error_text": code_err_text,
                "error_category": code_err_cat,
                "bug_tag": code_btag,
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": det.feedback,
            }

        raw_split_steps = (
            [] if det.feedback == "code_check_unavailable" else split_derivation_steps(eff_ans)
        )
        det_steps = (
            await verify_derivation_steps(
                eff_ans,
                expected_answer=expected,
                question=orig_q,
                language=language,
                allow_llm=False,
                subject_id=subject_id,
                verifier_plugin=v_plugin,
            )
            if len(raw_split_steps) >= 2
            else None
        )
        det_steps_tier = (
            str(det_steps.get("verification_tier") or "") if det_steps is not None else ""
        )
        if (
            det_steps is not None
            and (det_steps_tier == "deterministic_sympy" or det_steps_tier.startswith("stem_"))
            and det_steps.get("all_valid") is False
            and is_step_number(det_steps.get("earliest_error_step"), len(raw_split_steps))
        ):
            k_err = det_steps["earliest_error_step"]
            n_steps = max(1, len(det_steps["steps"]))
            valid_prefix = max(0, k_err - 1)
            earned_pts = (
                round(max(2.0, 8.0 * (valid_prefix / n_steps)), 1) if valid_prefix > 0 else 2.0
            )
            ratio = round(earned_pts / 10.0, 3)
            err_cat = str(det_steps.get("error_category") or "algebra_slip")
            det_step_mc = det_steps.get("detected_misconception")
            flat_mc_code = str(det_steps.get("misconception_code") or "").strip()[:64]
            sym_mc_code = (
                str(det_step_mc.get("code") or "").strip()[:64]
                if isinstance(det_step_mc, dict)
                else ""
            ) or flat_mc_code
            if isinstance(det_step_mc, dict) and det_step_mc.get("tag"):
                btag = str(det_step_mc["tag"]).strip()[:32]
            elif sym_mc_code:
                from deeptutor.services.practice.misconceptions import humanize_misconception_tag

                btag = humanize_misconception_tag(sym_mc_code, language=language)[:32] or (
                    f"第 {k_err} 步等价变形失误" if zh else f"Step {k_err} Equivalence Break"
                )
            else:
                btag = f"第 {k_err} 步等价变形失误" if zh else f"Step {k_err} Equivalence Break"
            _record_rubric_diagnosis(
                db_path,
                entry,
                step_num=k_err,
                step_text=str(det_steps.get("earliest_error_text") or eff_ans[:120]),
                bug_tag=btag,
                diagnosis=str(det_steps.get("socratic_followup") or btag),
                misconception_code=sym_mc_code,
            )
            sym_rubric = [
                {
                    "criterion": f"前序有效推导（第 1~{valid_prefix} 步）"
                    if valid_prefix > 0 and zh
                    else ("列式与起始方向" if zh else "Initial Setup & Valid Prefix"),
                    "points": 6,
                    "earned": min(6.0, earned_pts),
                    "hit": valid_prefix > 0,
                    "comment": (
                        f"第 1~{valid_prefix} 步经 SymPy 核验等价正确。"
                        if valid_prefix > 0 and zh
                        else ("起始步骤出现偏差。" if zh else "Prefix steps verified.")
                    ),
                },
                {
                    "criterion": f"关键跃迁步骤（第 {k_err} 步）与后续计算"
                    if zh
                    else f"Transition at Step {k_err}",
                    "points": 4,
                    "earned": 0,
                    "hit": False,
                    "comment": str(det_steps.get("socratic_followup") or ""),
                },
            ]
            sym_err_text = str(det_steps.get("earliest_error_text") or "")
            sym_summary = str(det_steps.get("socratic_followup") or "")
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_partial",
                score_earned=earned_pts,
                score_max=10.0,
                score_ratio=ratio,
                earliest_error_step=k_err,
                earliest_error_text=sym_err_text,
                error_category=err_cat,
                bug_tag=btag,
                misconception_code=sym_mc_code,
                feedback_summary=sym_summary,
                transcribed_steps=raw_split_steps,
                step_verdicts=det_steps["steps"],
                rubric_items=sym_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=False,
                score_ratio=ratio,
                transcribed_steps=raw_split_steps,
                grading_mode="symbolic_partial",
                artifact_id=artifact_id,
                misconception_code=sym_mc_code,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": False,
                "grading_mode": "symbolic_partial",
                "score_earned": earned_pts,
                "score_max": 10.0,
                "score_ratio": ratio,
                "transcribed_steps": raw_split_steps,
                "step_verdicts": det_steps["steps"],
                "code_counterexample": None,
                "key_point_checklist": [],
                "rubric_items": sym_rubric,
                "earliest_error_step": k_err,
                "earliest_error_text": sym_err_text,
                "error_category": err_cat,
                "bug_tag": btag,
                "misconception_code": sym_mc_code,
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": sym_summary,
            }

        if det_steps is not None and det_steps.get("all_valid") is not True:
            # A matching final value alone cannot certify an unverified derivation.
            return None
        if det.correct is True:
            is_rubric_fast_path = (
                checker.startswith("rubric.")
                or (isinstance(det.details, dict) and det.details.get("stem_tier") == "stem_rubric")
                or bool(entry.get("concept_rubric"))
                or str(entry.get("kp_type") or "").strip().lower() in {"concept", "design"}
            )
            if is_rubric_fast_path and eff_ans:
                ag_rubric_pts = _extract_entry_rubric_points(entry, expected)
                ag_res = _evaluate_concept_rubric_antigaming(
                    eff_ans,
                    question_text=orig_q,
                    rubric_points=ag_rubric_pts,
                )
                if ag_res is not None and ag_res.get("is_gaming"):
                    ag_bug_tag, ag_summary, ag_rubric = _build_antigaming_fast_path_feedback(zh)
                    _record_rubric_diagnosis(
                        db_path,
                        entry,
                        step_num=1,
                        step_text=eff_ans[:120],
                        bug_tag=ag_bug_tag,
                        diagnosis=ag_summary,
                    )
                    persist_attempt_artifact(
                        db_path,
                        entry_id=entry_id,
                        artifact_id=artifact_id,
                        grading_mode="ai_rubric",
                        score_earned=3.0,
                        score_max=10.0,
                        score_ratio=0.3,
                        earliest_error_step=1,
                        earliest_error_text=eff_ans[:120],
                        error_category="premise_misuse",
                        bug_tag=ag_bug_tag,
                        misconception_code="",
                        feedback_summary=ag_summary,
                        transcribed_steps=[eff_ans],
                        step_verdicts=[],
                        rubric_items=ag_rubric,
                        scratchpad_images=scratchpad_images,
                    )
                    gtok = _issue_grade_token(
                        db_path,
                        entry=entry,
                        user_answer=eff_ans,
                        passed=False,
                        score_ratio=0.3,
                        transcribed_steps=[eff_ans],
                        grading_mode="ai_rubric",
                        artifact_id=artifact_id,
                    )
                    return {
                        "entry_id": entry_id,
                        "grade_token": gtok,
                        "artifact_id": artifact_id,
                        "passed": False,
                        "grading_mode": "ai_rubric",
                        "score_earned": 3.0,
                        "score_max": 10.0,
                        "score_ratio": 0.3,
                        "transcribed_steps": [],
                        "step_verdicts": [],
                        "code_counterexample": None,
                        "key_point_checklist": [],
                        "rubric_items": ag_rubric,
                        "earliest_error_step": 1,
                        "earliest_error_text": eff_ans[:120],
                        "error_category": "premise_misuse",
                        "bug_tag": ag_bug_tag,
                        "misconception_code": "",
                        "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                        "feedback_summary": ag_summary,
                    }
            sv_rubric = [
                {
                    "criterion": "数学符号/数值严格等价"
                    if zh
                    else "Exact Symbolic / Numeric Equivalence",
                    "points": 10,
                    "earned": 10,
                    "hit": True,
                    "comment": (
                        "SymPy 代数化简与多点核验确认与标准答案严格等价！"
                        if zh
                        else "Verified algebraically equivalent via SymPy symbolic engine."
                    ),
                }
            ]
            sv_verdicts = det_steps["steps"] if (det_steps and det_steps.get("all_valid")) else []
            sv_summary = (
                "确定性数学引擎核验通过：你的表达式与标准答案完全等价，无需担心写法差异。"
                if zh
                else "Deterministic symbolic check passed: algebraically equivalent to the reference."
            )
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_verified",
                score_earned=10.0,
                score_max=10.0,
                score_ratio=1.0,
                earliest_error_step=None,
                earliest_error_text="",
                error_category="complete",
                bug_tag="",
                misconception_code="",
                feedback_summary=sv_summary,
                transcribed_steps=[eff_ans] if eff_ans else [],
                step_verdicts=sv_verdicts,
                rubric_items=sv_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=True,
                score_ratio=1.0,
                transcribed_steps=[eff_ans],
                grading_mode="symbolic_verified",
                artifact_id=artifact_id,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": True,
                "grading_mode": "symbolic_verified",
                "score_earned": 10.0,
                "score_max": 10.0,
                "score_ratio": 1.0,
                "transcribed_steps": [],
                "step_verdicts": sv_verdicts,
                "code_counterexample": None,
                "key_point_checklist": [],
                "rubric_items": sv_rubric,
                "earliest_error_step": None,
                "earliest_error_text": "",
                "error_category": "complete",
                "bug_tag": "",
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": sv_summary,
            }
        if det.feedback == "constant_offset" or (
            not is_chem
            and det.feedback == "fragment_of_reference"
            and check_symbolic_equivalence(eff_ans, expected) == (False, "constant_offset")
        ):
            bug_tag = "积分常数/边界常数项偏误" if zh else "Constant Offset / Missing +C"
            diag_text = (
                "你的导数与原函数主体完全正确，但遗漏了积分常数 `+C` 或常数偏移项有偏差！"
                if zh
                else "Derivative matches the target, but the constant term / `+C` is missing or shifted."
            )
            _record_rubric_diagnosis(
                db_path, entry, step_num=1, step_text=eff_ans, bug_tag=bug_tag, diagnosis=diag_text
            )
            co_rubric = [
                {
                    "criterion": "核心函数主体 / 导数结构正确"
                    if zh
                    else "Core functional antiderivative structure",
                    "points": 6,
                    "earned": 6,
                    "hit": True,
                    "comment": "求导检验一致，主表达式方向正确。"
                    if zh
                    else "Derivative matches target.",
                },
                {
                    "criterion": "常数项 / 积分常数 +C 完整准确"
                    if zh
                    else "Exact constant term / +C",
                    "points": 4,
                    "earned": 0,
                    "hit": False,
                    "comment": diag_text,
                },
            ]
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_partial",
                score_earned=6.0,
                score_max=10.0,
                score_ratio=0.6,
                earliest_error_step=1,
                earliest_error_text=eff_ans[:120],
                error_category="premise_misuse",
                bug_tag=bug_tag,
                misconception_code="",
                feedback_summary=diag_text,
                transcribed_steps=[eff_ans] if eff_ans else [],
                step_verdicts=[],
                rubric_items=co_rubric,
                scratchpad_images=scratchpad_images,
            )
            gtok = _issue_grade_token(
                db_path,
                entry=entry,
                user_answer=eff_ans,
                passed=False,
                score_ratio=0.6,
                transcribed_steps=[eff_ans],
                grading_mode="symbolic_partial",
                artifact_id=artifact_id,
            )
            return {
                "entry_id": entry_id,
                "grade_token": gtok,
                "artifact_id": artifact_id,
                "passed": False,
                "grading_mode": "symbolic_partial",
                "score_earned": 6.0,
                "score_max": 10.0,
                "score_ratio": 0.6,
                "transcribed_steps": [],
                "rubric_items": co_rubric,
                "earliest_error_step": 1,
                "earliest_error_text": eff_ans[:120],
                "error_category": "premise_misuse",
                "bug_tag": bug_tag,
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": diag_text,
            }
        return None

    # The original reference only supports deterministic grading of the original stem.
    if ans_text and not img_url and expected and not rephrased_question:
        det_out = await _try_deterministic_grade()
        if det_out is not None:
            return det_out

    # Tier 2: Multimodal PrairieLearn Rubric + ProcessBench Earliest-Broken-Step Grader
    strict_clause_zh = (
        "\n【隔日独立严审模式（关键）】本题上次由 AI 判通过，本次为隔日换问法二次确认："
        "按本次题目评分，原题答案与解析只用于核对学科内容。"
        "仅当每个核心条件、因果方向与关键结论完全准确无遗漏时才给 hit=true；任何含糊、漏前提或只罗列关键词一律扣分！"
        if is_strict_recheck
        else "\n4. 同时生成 1 句换角度的隔日复核追问 `rephrase_question`（不剧透答案，换一种问法检验同一核心机制）。"
    )
    strict_clause_en = (
        "\n[Strict Delayed Re-Check] Grade the current question. Use the original answer and explanation only for subject-matter context. "
        "Award hit=true ONLY if every required premise, causal link, and conclusion is stated rigorously."
        if is_strict_recheck
        else "\n4. Also include `rephrase_question`: a concise re-phrased question testing the same core mechanism from a fresh angle without spoiling the answer."
    )
    sys_p = (
        "你是融合了 PrairieLearn 原子采分点机制与 ProcessBench 过程级找错范式的资深阅卷导师。\n"
        "任务：批改学生的文字作答或手写演草照片（绝不剧透过多无关废话）。\n"
        "1. 若附带手写草稿图片，先将学生手写内容逐行准确转录到 `transcribed_steps`（数学公式用 $...$），便于学生核对是否认字准确；\n"
        "2. 将本题拆解为 3~4 个原子采分点 `rubric_items`（总分 10 分），逐项诚实给出 `earned` 与 `hit`（true/false）及 1 句点评；\n"
        "3. 若未拿满分，严格遵循 ProcessBench 铁律找出**第一个出错的步骤**（`earliest_error_step` 从 1 开始，全对则 null）并归入 `error_category`：\n"
        "   - `reading_misread`（抄错题/看漏条件）\n"
        "   - `premise_misuse`（定理前提/换元上下限/定义域误用）\n"
        "   - `algebra_slip`（符号/代数/计算失误）\n"
        "   - `complete`（全对）" + strict_clause_zh + "\n严格只输出 JSON："
        '{"transcribed_steps":["第1步..."],"rubric_items":[{"criterion":"采分点","points":4,"earned":4,"hit":true,"comment":"简评"}],'
        '"earliest_error_step":2,"earliest_error_text":"出错那一步原句","error_category":"premise_misuse",'
        '"bug_tag":"4到12字错因标签","feedback_summary":"2句以内总评与改进抓手","rephrase_question":"换个问法的复核题干"}'
        if zh
        else "You are an expert rubric grader combining PrairieLearn atomic rubric scoring and ProcessBench earliest-error localization.\n"
        "1. If a handwritten image is attached, transcribe the learner's work line-by-line into `transcribed_steps` using $...$ math.\n"
        "2. Grade against 3-4 atomic `rubric_items` summing to 10 points (`points`, `earned`, `hit`, `comment`).\n"
        "3. Identify `earliest_error_step` (1-indexed, or null if full credit) and `error_category` (`reading_misread` | `premise_misuse` | `algebra_slip` | `complete`)."
        + strict_clause_en
        + "\nReturn ONLY JSON: "
        '{"transcribed_steps":["Step 1..."],"rubric_items":[{"criterion":"...","points":4,"earned":4,"hit":true,"comment":"..."}],'
        '"earliest_error_step":null,"earliest_error_text":"","error_category":"complete","bug_tag":"","feedback_summary":"...","rephrase_question":"..."}'
    )
    from deeptutor.services.practice.encoding_ladder import build_key_point_checklist

    answer_steps = split_derivation_steps(ans_text)
    check_step_limit(answer_steps, zh=zh)

    kp_checklist = build_key_point_checklist(expected, explanation, zh=zh) if expected else []
    checklist_block = (
        (
            "预设关键采分要点清单（请逐条对齐评分）：\n"
            + "\n".join(f"- {idx}. {pt}" for idx, pt in enumerate(kp_checklist, start=1))
            + "\n"
        )
        if len(kp_checklist) >= 2
        else ""
    )
    original_context = f"原题（供参考）：{orig_q}\n" if rephrased_question else ""
    usr_p = (
        f"题目：{rephrased_question or orig_q}\n"
        f"{original_context}"
        f"参考答案：{expected or '(未预设，请按学科严谨标准核验)'}\n"
        f"{checklist_block}"
        f"参考解析：{explanation[:900]}\n"
        f"学生文字作答：{ans_text or '(见附带手写草稿照片)'}"
    )

    vision_tier_used, is_local_vision = resolve_active_vision_tier() if img_url else ("", False)
    call_timeout = (60.0 if is_local_vision else 22.0) if img_url else 18.0
    try:
        llm_res = await _call_llm_json(
            sys_p,
            usr_p,
            timeout_sec=call_timeout,
            image_data_url=img_url,
            temperature=0.0,
            purpose="scratchpad_grading",
            language=language,
            raise_on_vision_required=True,
        )
    except RubricUnavailableError:
        if not img_url:
            raise
        llm_res = None

    transcribed_steps: list[str] = []
    rubric_items: list[dict[str, Any]] = []
    earliest_step: int | None = None
    earliest_text = ""
    error_cat = "complete"
    bug_tag = ""
    misconception_code = ""
    summary = ""

    if (
        isinstance(llm_res, dict)
        and isinstance(llm_res.get("rubric_items"), list)
        and llm_res["rubric_items"]
    ):
        raw_steps = llm_res.get("transcribed_steps", [])
        if not isinstance(raw_steps, list) or any(
            not isinstance(s, str) or not s.strip() for s in raw_steps
        ):
            raise RubricUnavailableError(
                "无法核验转录步骤，请重试。" if zh else "Cannot verify the transcript. Try again."
            )
        if raw_steps:
            transcribed_steps = [s.strip() for s in raw_steps]
            check_step_limit(transcribed_steps, zh=zh)
            check_step_limit(split_derivation_steps("\n".join(transcribed_steps)), zh=zh)
        for r in llm_res["rubric_items"][:6]:
            if not isinstance(r, dict) or not r.get("criterion"):
                continue
            try:
                pts = float(r["points"])
                earned = float(r["earned"])
            except (KeyError, TypeError, ValueError, OverflowError):
                rubric_items.clear()
                break
            if not (
                math.isfinite(pts)
                and math.isfinite(earned)
                and 0 < pts <= 10
                and 0 <= earned <= pts
            ):
                rubric_items.clear()
                break
            rubric_items.append(
                {
                    "criterion": str(r["criterion"]).strip()[:120],
                    "points": round(pts, 1),
                    "earned": round(earned, 1),
                    "hit": bool(r.get("hit")) if "hit" in r else (earned >= pts * 0.8),
                    "comment": str(r.get("comment") or "").strip()[:220],
                }
            )
        basis_steps = transcribed_steps if img_url and transcribed_steps else answer_steps
        if rubric_items and not valid_step_diagnosis(llm_res, len(basis_steps)):
            raise RubricUnavailableError(
                "步骤诊断暂时无法核验，请重试。"
                if zh
                else "Step diagnosis is unverified. Try again."
            )
        earliest_step = llm_res.get("earliest_error_step")
        earliest_text = str(llm_res.get("earliest_error_text") or "").strip()[:180]
        error_cat = llm_res.get("error_category")
        bug_tag = str(llm_res.get("bug_tag") or "").strip()[:32]
        summary = truncate_math_safe(
            _scrub_spoiler(str(llm_res.get("feedback_summary") or ""), expected, zh=zh), 360
        )

    if not rubric_items:
        if img_url:
            if expected and not rephrased_question:
                try:
                    from deeptutor.services.ocr.formula_onnx import (
                        is_local_formula_ocr_available,
                        recognize_formula_png,
                    )

                    if is_local_formula_ocr_available():
                        import base64

                        raw_img_bytes = b""
                        if img_url.startswith("data:image/") and "," in img_url:
                            _, _, b64_part = img_url.partition(",")
                            raw_img_bytes = base64.b64decode(b64_part.strip())
                        elif scratchpad_images:
                            first_rel = str(scratchpad_images[0].get("path") or "").strip()
                            if first_rel:
                                cand_path = Path(first_rel)
                                if not cand_path.is_absolute():
                                    cand_path = Path(db_path).parent / first_rel
                                if cand_path.is_file():
                                    raw_img_bytes = await asyncio.to_thread(cand_path.read_bytes)
                        if raw_img_bytes:
                            ocr_res = await recognize_formula_png(raw_img_bytes)
                            ocr_latex = (
                                str(ocr_res.get("latex") or "").strip() if ocr_res.get("ok") else ""
                            )
                            if ocr_latex:
                                det_out = await _try_deterministic_grade(ans_override=ocr_latex)
                                if det_out is not None:
                                    det_out["vision_tier_used"] = "l0_local_formula_onnx"
                                    if not det_out.get("transcribed_steps"):
                                        det_out["transcribed_steps"] = [ocr_latex]
                                    return det_out
                except Exception:
                    logger.debug("Local formula_onnx scratchpad fallback skipped", exc_info=True)
            if ans_text and expected and not rephrased_question:
                det_out = await _try_deterministic_grade()
                if det_out is not None:
                    det_out["vision_tier_used"] = "l4_archived_text_fallback"
                    return det_out
            if isinstance(llm_res, dict):
                # A malformed diagnosis is not evidence for an incorrect first step.
                raise RubricUnavailableError(
                    "步骤诊断暂时无法核验，请重试。"
                    if zh
                    else "Step diagnosis is unverified. Try again."
                )
            l4_bug_tag = (
                "手写照片已存档（待补录关键式）" if zh else "Photo Archived (Key Expression Needed)"
            )
            l4_summary = (
                "已为你完整存档手写演草照片；当前视觉识图暂不可用，请在下方补充关键结果表达式，系统将立即通过 257 套 SymPy 确定性引擎为你免费核验。"
                if zh
                else "Your handwritten scratchpad photo is archived. Vision grading is currently unavailable; enter your key result expression below for instant SymPy verification."
            )
            l4_steps = [ans_text] if ans_text else []
            l4_rubric = [
                {
                    "criterion": (
                        "手写照片存档与 SymPy 手动核验引导"
                        if zh
                        else "Archived Photo & Manual SymPy Verification"
                    ),
                    "points": 10.0,
                    "earned": 0.0,
                    "hit": False,
                    "comment": l4_summary,
                }
            ]
            persist_attempt_artifact(
                db_path,
                entry_id=entry_id,
                artifact_id=artifact_id,
                grading_mode="symbolic_partial",
                score_earned=0.0,
                score_max=10.0,
                score_ratio=0.0,
                earliest_error_step=1,
                earliest_error_text=ans_text[:120],
                error_category="premise_misuse",
                bug_tag=l4_bug_tag,
                misconception_code="",
                feedback_summary=l4_summary,
                transcribed_steps=l4_steps,
                step_verdicts=[],
                rubric_items=l4_rubric,
                scratchpad_images=scratchpad_images,
            )
            return {
                "entry_id": entry_id,
                "artifact_id": artifact_id,
                "passed": False,
                "grading_mode": "symbolic_partial",
                "vision_tier_used": "l4_archived_text_fallback",
                "score_earned": 0.0,
                "score_max": 10.0,
                "score_ratio": 0.0,
                "transcribed_steps": l4_steps,
                "step_verdicts": [],
                "code_counterexample": None,
                "key_point_checklist": kp_checklist,
                "rubric_items": l4_rubric,
                "earliest_error_step": 1,
                "earliest_error_text": ans_text[:120],
                "error_category": "premise_misuse",
                "bug_tag": l4_bug_tag,
                "misconception_code": "",
                "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
                "feedback_summary": l4_summary,
            }
        raise RubricUnavailableError(
            "暂未获得有效批改结果，请检查模型连接后重试。"
            if zh
            else "No valid grade was returned. Check the model connection and try again."
        )

    score_max = round(sum(float(item["points"]) for item in rubric_items), 1) or 10.0
    score_earned = round(sum(float(item["earned"]) for item in rubric_items), 1)
    score_ratio = round(min(1.0, max(0.0, score_earned / score_max)), 3)
    if is_strict_recheck:
        passed = score_ratio >= 0.90 and all(item["hit"] for item in rubric_items)
    else:
        passed = score_ratio >= 0.85 and all(
            item["hit"] for item in rubric_items if float(item["points"]) >= 4.0
        )

    if (earliest_step is None) != passed:
        raise RubricUnavailableError(
            "步骤诊断与评分不一致，请重试。"
            if zh
            else "Step diagnosis and score disagree. Try again."
        )

    det_step_verdicts: list[dict[str, Any]] = []
    if transcribed_steps:
        try:
            det_audit = await verify_derivation_steps(
                "\n".join(transcribed_steps),
                expected_answer=expected,
                question=orig_q,
                language=language,
                allow_llm=False,
                subject_id=subject_id,
                verifier_plugin=v_plugin,
            )
            if isinstance(det_audit, dict):
                raw_es = det_audit.get("earliest_error_step")
                if (
                    is_step_number(raw_es, len(det_audit.get("steps") or []))
                    and det_audit.get("all_valid") is False
                ):
                    passed = False
                    earliest_step = raw_es
                    raw_det_steps = det_audit.get("steps")
                    total_det_steps = max(
                        len(raw_det_steps)
                        if isinstance(raw_det_steps, list) and raw_det_steps
                        else len(transcribed_steps),
                        1,
                    )
                    max_ratio_allowed = round(
                        min(0.65, max(0.0, (earliest_step - 1) / total_det_steps)),
                        3,
                    )
                    if score_ratio > max_ratio_allowed:
                        score_ratio = max_ratio_allowed
                        score_earned = round(score_max * score_ratio, 1)
                    earliest_text = str(
                        det_audit.get("earliest_error_text")
                        or (
                            transcribed_steps[earliest_step - 1]
                            if 1 <= earliest_step <= len(transcribed_steps)
                            else ""
                        )
                        or earliest_text
                    ).strip()[:180]
                    det_cat = str(det_audit.get("error_category") or "").strip().lower()
                    if det_cat in ("reading_misread", "premise_misuse", "algebra_slip"):
                        error_cat = det_cat
                    det_mc = det_audit.get("detected_misconception")
                    if isinstance(det_mc, dict) and det_mc.get("tag"):
                        bug_tag = str(det_mc["tag"]).strip()[:32]
                        misconception_code = str(det_mc.get("code") or "").strip()[:64]
                        det_hint = str(
                            det_mc.get("bridge") or det_audit.get("socratic_followup") or ""
                        ).strip()
                    else:
                        if isinstance(det_mc, dict) and det_mc.get("code"):
                            misconception_code = str(det_mc.get("code") or "").strip()[:64]
                        det_hint = str(det_audit.get("socratic_followup") or "").strip()
                    if det_hint:
                        summary = truncate_math_safe(_scrub_spoiler(det_hint, expected, zh=zh), 360)
                    if isinstance(raw_det_steps, list) and raw_det_steps:
                        for i, item in enumerate(raw_det_steps, start=1):
                            st_status = str(item.get("status") or "unverified")
                            st_hint = str(item.get("hint") or "")
                            if st_status == "error" and st_hint:
                                st_hint = truncate_math_safe(
                                    _scrub_spoiler(st_hint, expected, zh=zh), 160
                                )
                            elif st_status == "unverified" and i > earliest_step and not st_hint:
                                st_hint = (
                                    f"待先修正第 {earliest_step} 步。"
                                    if zh
                                    else f"Fix Step {earliest_step} first."
                                )
                            det_step_verdicts.append(
                                {
                                    "index": int(item.get("index") or i),
                                    "text": str(item.get("text") or ""),
                                    "status": st_status,
                                    "hint": st_hint,
                                }
                            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Deterministic transcribed_steps audit skipped: %s", exc)

    if passed and ans_text:
        ag_rubric_pts = _extract_entry_rubric_points(
            entry,
            expected,
            kp_checklist=kp_checklist,
            rubric_items=rubric_items,
        )
        ag_res = _evaluate_concept_rubric_antigaming(
            ans_text,
            question_text=orig_q,
            rubric_points=ag_rubric_pts,
        )
        if ag_res is not None and ag_res.get("is_gaming"):
            passed = False
            score_ratio = min(score_ratio, 0.4)
            score_earned = round(score_max * score_ratio, 1)
            earliest_step = earliest_step or 1
            earliest_text = earliest_text or ans_text[:180]
            error_cat = "premise_misuse"
            bug_tag = "空洞套话/关键词堆砌" if zh else "Low-Substance / Rubric Gaming"
            summary = (
                "作答存在空洞套话、机械复述题干或仅堆砌关键词，缺少针对核心原理/因果机制的具体说明，请用自己的话写出关键依据。"
                if zh
                else "Answer relies on hollow filler, prompt parroting, or keyword stuffing without concrete causal/mechanism reasoning."
            )

    if not passed:
        if not bug_tag:
            cat_fallback = {
                "reading_misread": "审题/抄录条件遗漏" if zh else "Condition Misread",
                "premise_misuse": "定理前提/边界条件失守" if zh else "Premise / Boundary Misuse",
                "algebra_slip": "符号/代数变形失误" if zh else "Algebraic / Sign Slip",
            }
            bug_tag = cat_fallback.get(error_cat, "关键采分点缺失" if zh else "Rubric Gap")
        _record_rubric_diagnosis(
            db_path,
            entry,
            step_num=earliest_step or 1,
            step_text=earliest_text or ans_text[:120] or "(handwritten)",
            bug_tag=bug_tag,
            diagnosis=summary or bug_tag,
            misconception_code=misconception_code,
        )

    if is_strict_recheck:
        gmode = "multimodal_rubric_strict" if img_url else "ai_rubric_strict"
    else:
        gmode = "multimodal_rubric" if img_url else "ai_rubric"

    # Compute step_verdicts before persisting artifact and issuing grade token.
    step_verdicts: list[dict[str, Any]] = det_step_verdicts
    if not step_verdicts and len(basis_steps) >= 2:
        eff_err = None if passed else earliest_step
        safe_summary = truncate_math_safe(summary, 160)
        for s_idx, s_txt in enumerate(basis_steps, start=1):
            if eff_err is None or s_idx < eff_err:
                step_verdicts.append({"index": s_idx, "text": s_txt, "status": "valid", "hint": ""})
            elif s_idx == eff_err:
                step_verdicts.append(
                    {"index": s_idx, "text": s_txt, "status": "error", "hint": safe_summary}
                )
            else:
                step_verdicts.append(
                    {
                        "index": s_idx,
                        "text": s_txt,
                        "status": "unverified",
                        "hint": f"待先修正第 {eff_err} 步。"
                        if zh
                        else f"Fix Step {eff_err} first.",
                    }
                )

    eff_mc = "" if passed else misconception_code
    persist_attempt_artifact(
        db_path,
        entry_id=entry_id,
        artifact_id=artifact_id,
        grading_mode=gmode,
        score_earned=score_earned,
        score_max=score_max,
        score_ratio=score_ratio,
        earliest_error_step=None if passed else earliest_step,
        earliest_error_text="" if passed else earliest_text,
        error_category="complete" if passed else error_cat,
        bug_tag="" if passed else bug_tag,
        misconception_code=eff_mc,
        feedback_summary=summary,
        transcribed_steps=transcribed_steps,
        step_verdicts=step_verdicts,
        rubric_items=rubric_items,
        scratchpad_images=scratchpad_images,
    )
    gtok = _issue_grade_token(
        db_path,
        entry=entry,
        user_answer=ans_text,
        passed=passed,
        score_ratio=score_ratio,
        transcribed_steps=transcribed_steps or ([ans_text] if ans_text else []),
        grading_mode=gmode,
        confirmation_source_request_id=confirmation_source,
        artifact_id=artifact_id,
        misconception_code=eff_mc,
    )

    # Round 66 Q2: Store a re-phrased stem for the upcoming delayed strict confirmation.
    if passed and not is_strict_recheck:
        rephrased_q = ""
        if isinstance(llm_res, dict):
            rephrased_q = str(llm_res.get("rephrase_question") or "").strip()[:500]
        if not rephrased_q:
            rephrased_q = (
                f"【隔日换问法独立复核】不依赖上次原话，请用你自己的推导/反例说明：{orig_q}"
                if zh
                else f"[Delayed Re-Check] Without repeating prior wording, justify in your own words: {orig_q}"
            )
        try:
            from deeptutor.services.practice.storage import initialize_practice

            with open_sqlite(db_path, timeout=6) as conn:
                initialize_practice(conn)
                conn.execute(
                    """INSERT OR REPLACE INTO practice_confirmation_prompts(
                        entry_id, source_request_id, question, created_at
                    ) VALUES (?, ?, ?, ?)""",
                    (entry_id, gtok, rephrased_q, time.time()),
                )
        except Exception as exc:
            logger.debug("rubric_and_staging:L525 fallback skipped: %s", exc)

    result_payload: dict[str, Any] = {
        "entry_id": entry_id,
        "grade_token": gtok,
        "artifact_id": artifact_id,
        "passed": passed,
        "grading_mode": gmode,
        "score_earned": score_earned,
        "score_max": score_max,
        "score_ratio": score_ratio,
        "transcribed_steps": transcribed_steps,
        "step_verdicts": step_verdicts,
        "code_counterexample": None,
        "key_point_checklist": kp_checklist,
        "rubric_items": rubric_items,
        "earliest_error_step": None if passed else earliest_step,
        "earliest_error_text": "" if passed else earliest_text,
        "error_category": "complete" if passed else error_cat,
        "bug_tag": "" if passed else bug_tag,
        "misconception_code": eff_mc,
        "scratchpad_image_urls": [m["url"] for m in scratchpad_images],
        "feedback_summary": summary,
    }
    if img_url:
        result_payload["vision_tier_used"] = (
            vision_tier_used
            if vision_tier_used and vision_tier_used != "l4_archived_text_fallback"
            else "l3_cloud_byok"
        )
    return result_payload


def _issue_grade_token(
    db_path: Path,
    *,
    entry: dict[str, Any],
    user_answer: str,
    passed: bool,
    score_ratio: float,
    transcribed_steps: list[str],
    grading_mode: str,
    confirmation_source_request_id: str = "",
    artifact_id: str = "",
    misconception_code: str = "",
) -> str:
    """Persist a one-use receipt for the exact answer and reference graded."""

    from deeptutor.services.practice.storage import grade_answer_digest, grade_question_digest

    token = "gt_" + uuid.uuid4().hex[:20]
    transcribed = "\n".join(s.strip() for s in transcribed_steps if s and s.strip())[:20000]
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        # Existing receipts without a binding must be graded again. Serialize
        # the additive migration so simultaneous grading requests can both save.
        _add_column_if_missing(
            conn, "practice_grade_tokens", "question_digest", "TEXT NOT NULL DEFAULT ''"
        )
        _add_column_if_missing(
            conn, "practice_grade_tokens", "answer_digest", "TEXT NOT NULL DEFAULT ''"
        )
        _add_column_if_missing(
            conn,
            "practice_grade_tokens",
            "confirmation_source_request_id",
            "TEXT NOT NULL DEFAULT ''",
        )
        _add_column_if_missing(
            conn, "practice_grade_tokens", "artifact_id", "TEXT NOT NULL DEFAULT ''"
        )
        _add_column_if_missing(
            conn, "practice_grade_tokens", "misconception_code", "TEXT NOT NULL DEFAULT ''"
        )
        conn.execute(
            """
            INSERT INTO practice_grade_tokens(
                grade_token, entry_id, passed, score_ratio, transcribed_text,
                grading_mode, created_at, question_digest, answer_digest,
                confirmation_source_request_id, artifact_id, misconception_code
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token,
                int(entry["id"]),
                int(bool(passed)),
                float(score_ratio),
                transcribed,
                grading_mode,
                time.time(),
                grade_question_digest(entry),
                grade_answer_digest(user_answer),
                confirmation_source_request_id,
                str(artifact_id or "").strip(),
                str(misconception_code or "").strip()[:64],
            ),
        )
    return token


def _record_rubric_diagnosis(
    db_path: Path,
    entry: dict[str, Any],
    *,
    step_num: int,
    step_text: str,
    bug_tag: str,
    diagnosis: str,
    misconception_code: str = "",
) -> None:
    diag_id = "rg_" + uuid.uuid4().hex[:16]
    try:
        with open_sqlite(db_path, timeout=10) as conn:
            ensure_closed_loop_tables(conn)
            conn.execute(
                """
                INSERT INTO practice_step_diagnoses(
                    diag_id, entry_id, broken_step_number, broken_step_text,
                    bug_tag, diagnosis, fix_guide, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    diag_id,
                    int(entry["id"]),
                    int(step_num),
                    step_text[:240],
                    bug_tag[:48],
                    diagnosis[:360],
                    "",
                    time.time(),
                ),
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Rubric diagnosis log skipped: %s", exc)
    record_practice_observation(
        db_path,
        event_kind="step_diagnosis",
        blindspot_tag=bug_tag,
        material_id=str(entry.get("material_id") or ""),
        question_text=str(entry.get("question") or ""),
        passed=False,
        source_id=diag_id,
        misconception_code=misconception_code,
    )
