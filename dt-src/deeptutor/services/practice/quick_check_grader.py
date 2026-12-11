"""3-tier zero-pollution grader for inline whiteboard Quick Checks.

Hard invariants:
- NEVER imports ``PracticeStore`` write methods or any BKT/FSRS promotion functions.
- NEVER mutates ``verified_mastered``, ``p_mastery``, ``practice_review_state``, or FIRe.
- Updates ONLY ``LearningProgress.familiar_progress``, ``whiteboard_last_frame``,
  ``quick_check_passed_ids``, and ``lesson_phase_states`` capped at ``p3_l0_demo``.
"""

from __future__ import annotations

from collections.abc import Sequence
import logging
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.models import LessonPhaseState
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.whiteboard_compiler import WhiteboardQuickCheckSpec, compile_whiteboard_deck
from deeptutor.services.practice.math_verifier import latex_to_python_v2
from deeptutor.services.practice.offloading_guard import evaluate_offloading_guard
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer
from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage

logger = logging.getLogger(__name__)

_SPOKEN_PREFIX_RE = re.compile(
    r"^\s*(?:DTL\s*[:：]|答案(?:是|为)?\s*[:：]?|答\s*[:：]|结果(?:是|为)?\s*[:：]?|"
    r"等于\s*[:：]?|应该是\s*|我觉得(?:是)?\s*|我认为(?:是)?\s*|选\s*)+",
    re.IGNORECASE,
)
_TRAILING_ZH_QUANTIFIER_RE = re.compile(r"(个|条|种|次|倍|元|米|秒|克|摩尔|mol)$", re.IGNORECASE)
_PUNCT_WS_RE = re.compile(r"[\s，,。\.!！?？;；:：、\"'“”‘’（）()\[\]【】`]+")
_MATH_LIKE_RE = re.compile(r"(?:^[-+]?\d+(?:\.\d+)?(?:/\d+)?$|[=+\-*/^$\\]|\\frac|\\sqrt)")
_ENGLISH_SPOKEN_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"i\s+(?:think|believe|guess|suppose)\s+(?:that\s+)?|"
    r"(?:(?:the|my)\s+)?(?:final\s+)?answer\s*(?:(?:is|should\s+be|would\s+be)\b\s*[:：=]?\s*|[:：=]\s*)|"
    r"it\s*(?:'s|is)\s+(?:probably\s+|likely\s+)?"
    r")+",
    re.IGNORECASE,
)
_NEGATION_POLARITY_RE = re.compile(
    r"(?:\b(?:not|no|never|neither|nor|none|nothing|nowhere|cannot|false|wrong)\b|"
    r"\b[a-z]+n['’]t\b|"
    r"(?:不是|没有|并非|绝非|并不|不会|不能|不可|[不无]))",
    re.IGNORECASE,
)


class QuickCheckGradeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_id: str
    kp_id: str
    verdict: Literal["correct", "partial", "misconception", "uncertain"]
    tier_hit: Literal["tier1_sympy", "tier2_anchor", "tier3_tutor"]
    latency_ms: int = Field(ge=0)
    feedback_zh: str
    feedback_en: str = ""
    matched_misconception_code: str | None = None
    jump_anchor_id: str | None = None
    familiar_progress: float = Field(ge=0.0, le=1.0)
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False


def strip_conversational_prefixes(raw: str) -> str:
    s = str(raw or "").strip()
    s = _SPOKEN_PREFIX_RE.sub("", s).strip()
    return s


def _norm_prose(raw: str) -> str:
    return _PUNCT_WS_RE.sub("", str(raw or "")).casefold()


def _is_math_expected(expected: str, sympy_expr: str | None) -> bool:
    if sympy_expr and str(sympy_expr).strip():
        return True
    s = str(expected or "").strip()
    if not s:
        return False
    return bool(_MATH_LIKE_RE.search(s))


_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


def _sympy_equivalent(candidate: str, target: str) -> bool | None:
    if _CJK_CHAR_RE.search(candidate) or _CJK_CHAR_RE.search(target):
        return None
    try:
        import sympy as sp

        lhs_py = latex_to_python_v2(candidate)
        rhs_py = latex_to_python_v2(target)
        if not lhs_py or not rhs_py:
            return None
        lhs = sp.sympify(lhs_py)
        rhs = sp.sympify(rhs_py)
        diff = sp.simplify(lhs - rhs)
        if diff == 0:
            return True
        if lhs.is_number and rhs.is_number:
            return abs(complex(lhs.evalf()) - complex(rhs.evalf())) < 1e-6
        return False
    except Exception:
        return None


def _resolve_quick_check_spec(
    *,
    path_id: str,
    kp_id: str,
    check_id: str,
    frame_id: str,
    progress: Any = None,
) -> tuple[WhiteboardQuickCheckSpec | None, int, str]:
    deck = compile_whiteboard_deck(kp_id, path_id=path_id, progress=progress)
    total_checks = sum(1 for fr in deck.frames if fr.quick_check is not None)
    matched: WhiteboardQuickCheckSpec | None = None
    for fr in deck.frames:
        qc = fr.quick_check
        if qc is None:
            continue
        if qc.check_id == check_id or fr.frame_id == frame_id:
            matched = qc
            break
    if matched is None:
        for fr in deck.frames:
            if fr.quick_check is not None:
                matched = fr.quick_check
                break
    return matched, max(1, total_checks), (matched.anchor_block_id if matched else f"{frame_id}_board")


def _tier1_sympy_grade(
    cleaned_answer: str,
    *,
    kp_id: str,
    spec: WhiteboardQuickCheckSpec,
) -> tuple[Literal["correct", "partial", "misconception", "uncertain"] | None, str]:
    if not cleaned_answer or not _is_math_expected(spec.expected_answer_canonical, spec.sympy_expr):
        return None, ""

    candidates = [cleaned_answer]
    no_unit = _TRAILING_ZH_QUANTIFIER_RE.sub("", cleaned_answer).strip()
    if no_unit and no_unit != cleaned_answer:
        candidates.append(no_unit)

    targets = [t for t in (spec.expected_answer_canonical, spec.sympy_expr) if t and str(t).strip()]
    subject_id = kp_id.split(".", 1)[0] if "." in kp_id else ""

    for cand in candidates:
        for tgt in targets:
            res = dispatch_stem_answer(
                tgt,
                cand,
                question=spec.question_zh,
                subject_id=subject_id,
                language="zh",
                allow_sympy=True,
            )
            if res is not None and res.passed is True:
                return "correct", str(res.misconception_code or "")
            eq = _sympy_equivalent(cand, tgt)
            if eq is True:
                return "correct", ""

    # Check if both clearly parsed as unequal numeric/symbolic values
    for cand in candidates:
        for tgt in targets:
            eq = _sympy_equivalent(cand, tgt)
            if eq is False:
                return "misconception", ""
    return None, ""


def _tier2_anchor_grade(
    cleaned_answer: str,
    *,
    kp_id: str,
    spec: WhiteboardQuickCheckSpec,
) -> tuple[Literal["correct", "partial", "misconception", "uncertain"] | None, str | None]:
    norm_ans = _norm_prose(cleaned_answer)
    if not norm_ans:
        return None, None

    # 1. Explicit trap patterns
    for idx, pat in enumerate(spec.trap_patterns, start=1):
        p_clean = str(pat or "").strip()
        if not p_clean:
            continue
        matched_trap = False
        try:
            if re.search(p_clean, cleaned_answer, re.IGNORECASE):
                matched_trap = True
        except re.error:
            if _norm_prose(p_clean) in norm_ans:
                matched_trap = True
        if matched_trap:
            code = p_clean if len(p_clean) <= 48 else f"trap_{idx}"
            return "misconception", code

    # 2. Offline tutor misconception branches (if answer directly echoes a misconception code or key)
    tree = offline_tutor_store.get_tutor_tree(kp_id)
    if isinstance(tree, dict):
        for mb in tree.get("misconception_socratic_branches") or ():
            if not isinstance(mb, dict):
                continue
            code = str(mb.get("code") or "").strip()
            trigger = str(mb.get("trigger") or mb.get("pattern") or "").strip()
            if trigger and _norm_prose(trigger) and _norm_prose(trigger) in norm_ans:
                return "misconception", code or None

    # 3. Canonical & accepted variants
    targets = [spec.expected_answer_canonical, *spec.accepted_variants]
    for tgt in targets:
        nt = _norm_prose(tgt)
        if not nt:
            continue
        if norm_ans == nt:
            return "correct", None
        if len(nt) >= 2 and (nt in norm_ans or (len(norm_ans) >= 2 and norm_ans in nt)):
            # Guard against opposite negation
            if ("不" in cleaned_answer) != ("不" in tgt) or ("无" in cleaned_answer) != ("无" in tgt):
                continue
            return "correct", None

    # 4. must_include_any groups
    groups = [g for g in spec.must_include_any if g]
    if groups:
        hits = sum(
            1
            for grp in groups
            if any(_norm_prose(kw) and _norm_prose(kw) in norm_ans for kw in grp)
        )
        if hits == len(groups):
            return "correct", None
        if hits > 0:
            return "partial", None

    return None, None


def _build_safe_feedback(
    *,
    verdict: Literal["correct", "partial", "misconception", "uncertain"],
    spec: WhiteboardQuickCheckSpec,
    guidance_policy: str,
    matched_code: str | None,
    kp_id: str,
    language: Literal["zh", "en"],
) -> tuple[str, str]:
    is_strict = guidance_policy == "strict_lock"

    if verdict == "correct":
        zh = spec.praise_zh or "回答正确！你已经抓住了这一帧的核心要点。"
        en = "Spot on! You've got the key idea of this frame."
        return zh, en

    if verdict == "partial":
        zh = spec.gentle_nudge_zh or "方向对了一半，再结合板书中的前提条件补充完整。"
        en = "You're halfway there—check the prerequisite condition on the board to complete it."
        return zh, en

    if verdict == "misconception":
        if matched_code:
            branch = offline_tutor_store.get_misconception_branch(kp_id, matched_code)
            if isinstance(branch, dict) and str(branch.get("socratic_zh") or "").strip():
                zh = str(branch["socratic_zh"]).strip()
                return zh, "Check the highlighted trap on the board and try again."
        nudge = spec.gentle_nudge_zh or "这里容易踩坑，先对照板书里的公式条件与边界再检查一遍。"
        if is_strict and spec.expected_answer_canonical and spec.expected_answer_canonical in nudge:
            nudge = "这里出现常见偏差，请先核对板书上的成立前提，再独立修正结论。"
        return nudge, "Watch out for the common trap—recheck the condition on the board."

    # uncertain
    nudge = spec.gentle_nudge_zh or "暂未完全匹配标准要点，可以先点「定位板书」回看核心公式与条件后再试一次。"
    if is_strict:
        nudge = "请结合板书核心定义与成立条件再独立思考一次（自律锁模式下不直接提示答案）。"
    return nudge, "Not quite clear yet—review the board anchor and try again."


async def _tier3_tutor_fallback(
    *,
    cleaned_answer: str,
    spec: WhiteboardQuickCheckSpec,
    guidance_policy: str,
    language: Literal["zh", "en"],
    allow_llm: bool,
) -> tuple[Literal["correct", "partial", "misconception", "uncertain"], str, str]:
    is_strict = guidance_policy == "strict_lock"
    if allow_llm and cleaned_answer:
        try:
            from deeptutor.services.llm import LLMConfigError, complete
            from deeptutor.services.llm.config import get_llm_config

            get_llm_config()
            prompt = (
                f"题目：{spec.question_zh}\n"
                f"参考要点：{spec.expected_answer_canonical}\n"
                f"学生回答：{cleaned_answer}\n"
                "请用1-2句判断学生是否抓住了核心要点（若未掌握只给启发提示，不要直接给出完整答案）。"
            )
            raw = await complete(
                prompt=prompt,
                system_prompt="你是课堂15秒轻测助教，仅输出1-2句简短反馈。",
                tools=None,
                max_tokens=180,
                temperature=0.1,
                max_retries=0,
            )
            reply = str(raw or "").strip()
            if reply:
                if is_strict:
                    leak = detect_runtime_answer_leakage(
                        reply,
                        expected_answer=spec.expected_answer_canonical,
                        user_prompt=cleaned_answer,
                        language=language,
                    )
                    off = evaluate_offloading_guard(
                        reply,
                        student_text=cleaned_answer,
                        expected_answer=spec.expected_answer_canonical,
                        language=language,
                        explicit_worked_example_mode=False,
                    )
                    if leak.get("leaked") or off.recommended_action != "allow":
                        zh, en = _build_safe_feedback(
                            verdict="uncertain",
                            spec=spec,
                            guidance_policy=guidance_policy,
                            matched_code=None,
                            kp_id=spec.kc_id,
                            language=language,
                        )
                        return "uncertain", zh, en
                return "partial", reply, reply
        except Exception:
            pass

    zh, en = _build_safe_feedback(
        verdict="uncertain",
        spec=spec,
        guidance_policy=guidance_policy,
        matched_code=None,
        kp_id=spec.kc_id,
        language=language,
    )
    return "uncertain", zh, en


async def grade_quick_check(
    *,
    path_id: str,
    kp_id: str,
    check_id: str,
    frame_id: str,
    learner_answer: str,
    guidance_policy: str | None = None,
    language: Literal["zh", "en"] = "zh",
    learning_store: LearningStore | None = None,
    quick_check_spec: WhiteboardQuickCheckSpec | None = None,
    allow_llm: bool = False,
) -> QuickCheckGradeResult:
    """Grade a 15s whiteboard Quick Check across Tier 1/2/3 with zero FSRS/mastery pollution."""
    started = time.perf_counter()
    store = learning_store or LearningStore()
    progress = store.load(path_id) if path_id else None

    if not guidance_policy:
        try:
            from deeptutor.services.settings.interface_settings import resolve_effective_guidance_mode

            guidance_policy = resolve_effective_guidance_mode("practice")
        except Exception:
            guidance_policy = "guided_flexible"

    if quick_check_spec is not None:
        spec = quick_check_spec
        total_checks = 1
        anchor_block = spec.anchor_block_id
    else:
        resolved, total_checks, anchor_block = _resolve_quick_check_spec(
            path_id=path_id,
            kp_id=kp_id,
            check_id=check_id,
            frame_id=frame_id,
            progress=progress,
        )
        spec = resolved or WhiteboardQuickCheckSpec(
            check_id=check_id,
            kc_id=kp_id,
            question_zh=kp_id,
            expected_answer_canonical="",
            anchor_frame_id=frame_id,
            anchor_block_id=anchor_block,
        )

    cleaned = strip_conversational_prefixes(learner_answer)

    verdict: Literal["correct", "partial", "misconception", "uncertain"] | None = None
    tier_hit: Literal["tier1_sympy", "tier2_anchor", "tier3_tutor"] = "tier1_sympy"
    matched_code: str | None = None

    t1_verdict, t1_code = _tier1_sympy_grade(cleaned, kp_id=kp_id, spec=spec)
    if t1_verdict is not None:
        verdict = t1_verdict
        tier_hit = "tier1_sympy"
        matched_code = t1_code or None
    else:
        t2_verdict, t2_code = _tier2_anchor_grade(cleaned, kp_id=kp_id, spec=spec)
        if t2_verdict is not None:
            verdict = t2_verdict
            tier_hit = "tier2_anchor"
            matched_code = t2_code

    if verdict is not None:
        feedback_zh, feedback_en = _build_safe_feedback(
            verdict=verdict,
            spec=spec,
            guidance_policy=guidance_policy,
            matched_code=matched_code,
            kp_id=kp_id,
            language=language,
        )
    else:
        tier_hit = "tier3_tutor"
        verdict, feedback_zh, feedback_en = await _tier3_tutor_fallback(
            cleaned_answer=cleaned,
            spec=spec,
            guidance_policy=guidance_policy,
            language=language,
            allow_llm=allow_llm,
        )

    # Zero-pollution progress persistence (ONLY familiar_progress, whiteboard_last_frame, quick_check_passed_ids, lesson_phase_states<=p3_l0_demo)
    prev_familiar = float((progress.familiar_progress.get(kp_id, 0.0) if progress else 0.0) or 0.0)
    passed_list = list((progress.quick_check_passed_ids.get(kp_id, []) if progress else []))
    if verdict == "correct" and check_id not in passed_list:
        passed_list.append(check_id)
    if verdict == "correct":
        computed_fam = min(1.0, round(0.4 + 0.6 * (len(passed_list) / max(1, total_checks)), 2))
    elif verdict == "partial":
        computed_fam = 0.35
    else:
        computed_fam = 0.25
    new_familiar = round(max(prev_familiar, computed_fam), 2)

    if progress is not None and path_id:
        with store.transaction(path_id, create=False) as tx:
            tx_prog = tx.progress
            tx_prog.familiar_progress[kp_id] = new_familiar
            tx_prog.whiteboard_last_frame[kp_id] = frame_id
            existing_passed = list(tx_prog.quick_check_passed_ids.get(kp_id) or [])
            if verdict == "correct" and check_id not in existing_passed:
                existing_passed.append(check_id)
            tx_prog.quick_check_passed_ids[kp_id] = existing_passed

            cur_phase_state = tx_prog.lesson_phase_states.get(kp_id)
            if cur_phase_state is None:
                tx_prog.lesson_phase_states[kp_id] = LessonPhaseState(phase="p3_l0_demo")
            elif cur_phase_state.phase in {"p1_hook", "p2_build"}:
                cur_phase_state.phase = "p3_l0_demo"
            tx.touch()

    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    return QuickCheckGradeResult(
        check_id=check_id,
        kp_id=kp_id,
        verdict=verdict,
        tier_hit=tier_hit,
        latency_ms=elapsed_ms,
        feedback_zh=feedback_zh,
        feedback_en=feedback_en,
        matched_misconception_code=matched_code,
        jump_anchor_id=anchor_block,
        familiar_progress=new_familiar,
        mutates_verified_mastered=False,
        mutates_fsrs=False,
    )


def _strip_pure_conversational_prefixes(raw: str) -> str:
    cleaned = strip_conversational_prefixes(raw)
    prev = None
    while cleaned and cleaned != prev:
        prev = cleaned
        cleaned = _ENGLISH_SPOKEN_PREFIX_RE.sub("", cleaned).strip()
        cleaned = strip_conversational_prefixes(cleaned)
    return cleaned


def _has_negation_polarity(text: str) -> bool:
    return bool(_NEGATION_POLARITY_RE.search(str(text or "")))


def grade_short_answer_pure(
    learner_answer: str,
    *,
    expected_answer: str = "",
    accepted_variants: Sequence[str] = (),
    sympy_expr: str | None = None,
    must_include_any: Sequence[Sequence[str]] = (),
    trap_patterns: Sequence[str] = (),
    kp_id: str = "",
    question_zh: str = "",
    gentle_nudge_zh: str = "",
    praise_zh: str = "",
    language: Literal["zh", "en"] = "zh",
) -> dict[str, Any]:
    """Pure 0-IO, 0-DB, 0-LLM short-answer grader reusing Tier 1/2 quick-check logic."""
    cleaned = _strip_pure_conversational_prefixes(learner_answer)
    if not cleaned:
        return {
            "verdict": "uncertain",
            "tier_hit": "none",
            "cleaned_answer": "",
            "matched_misconception_code": None,
            "feedback_zh": "请先输入你的回答，再提交检验。",
            "feedback_en": "Please enter your answer before submitting.",
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
        }

    has_rubric = bool(
        str(expected_answer or "").strip()
        or str(sympy_expr or "").strip()
        or any(str(v or "").strip() for v in accepted_variants)
        or any(any(str(k or "").strip() for k in grp) for grp in must_include_any)
    )
    if not has_rubric:
        return {
            "verdict": "uncertain",
            "tier_hit": "none",
            "cleaned_answer": cleaned,
            "matched_misconception_code": None,
            "feedback_zh": "当前题目暂无自动核对标准，可展开参考答案自行对照。",
            "feedback_en": "No automatic grading key is attached; expand the reference answer to self-check.",
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
        }

    spec = WhiteboardQuickCheckSpec(
        check_id="pure",
        kc_id=kp_id,
        question_zh=question_zh,
        expected_answer_canonical=expected_answer,
        accepted_variants=[str(v) for v in accepted_variants if str(v).strip()],
        sympy_expr=sympy_expr,
        praise_zh=praise_zh,
        gentle_nudge_zh=gentle_nudge_zh,
        must_include_any=[[str(k) for k in g if str(k).strip()] for g in must_include_any if g],
        trap_patterns=[str(p) for p in trap_patterns if str(p).strip()],
        anchor_frame_id="pure",
        anchor_block_id="pure",
    )

    verdict: Literal["correct", "partial", "misconception", "uncertain"]
    tier_hit: Literal["tier1_sympy", "tier2_anchor", "none"]
    matched_code: str | None = None

    t1_verdict, t1_code = _tier1_sympy_grade(cleaned, kp_id=kp_id, spec=spec)
    if t1_verdict is not None:
        verdict = t1_verdict
        tier_hit = "tier1_sympy"
        matched_code = t1_code or None
    else:
        t2_verdict, t2_code = _tier2_anchor_grade(cleaned, kp_id=kp_id, spec=spec)
        if t2_verdict is not None:
            verdict = t2_verdict
            tier_hit = "tier2_anchor"
            matched_code = t2_code
        else:
            verdict = "uncertain"
            tier_hit = "none"

    if verdict in ("correct", "partial"):
        non_empty_targets = [
            str(t).strip()
            for t in (expected_answer, *accepted_variants, sympy_expr or "")
            if str(t or "").strip()
        ]
        learner_neg = _has_negation_polarity(cleaned)
        if non_empty_targets:
            any_target_neg = any(_has_negation_polarity(t) for t in non_empty_targets)
            all_targets_neg = all(_has_negation_polarity(t) for t in non_empty_targets)
            if (learner_neg and not any_target_neg) or (not learner_neg and all_targets_neg):
                verdict = "misconception"
                tier_hit = "none"
                matched_code = None
        elif learner_neg:
            rubric_has_neg = any(
                _has_negation_polarity(kw)
                for grp in must_include_any
                for kw in grp
            )
            if not rubric_has_neg:
                verdict = "misconception"
                tier_hit = "none"
                matched_code = None

    feedback_zh, feedback_en = _build_safe_feedback(
        verdict=verdict,
        spec=spec,
        guidance_policy="guided_flexible",
        matched_code=matched_code,
        kp_id=kp_id,
        language=language,
    )
    return {
        "verdict": verdict,
        "tier_hit": tier_hit,
        "cleaned_answer": cleaned,
        "matched_misconception_code": matched_code,
        "feedback_zh": feedback_zh,
        "feedback_en": feedback_en,
        "mutates_verified_mastered": False,
        "mutates_fsrs": False,
    }


__all__ = [
    "QuickCheckGradeResult",
    "grade_quick_check",
    "grade_short_answer_pure",
    "strip_conversational_prefixes",
]
