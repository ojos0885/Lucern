"""3-tier zero-pollution grader for inline whiteboard Quick Checks.

Hard invariants:
- NEVER imports ``PracticeStore`` write methods or any BKT/FSRS promotion functions.
- NEVER mutates ``verified_mastered``, ``p_mastery``, ``practice_review_state``, or FIRe.
- Updates ONLY ``LearningProgress.familiar_progress``, ``whiteboard_last_frame``,
  ``whiteboard_deck_ids``, ``quick_check_passed_ids``, and ``lesson_phase_states`` capped at ``p3_l0_demo``.
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Sequence
from decimal import Decimal
import logging
import re
import threading
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.grading import (
    has_negation,
    incomplete_or_opposite,
    is_structured_value,
    polarity_conflict,
)
from deeptutor.learning.models import LessonPhaseState
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.whiteboard_compiler import (
    WhiteboardLessonDeck,
    WhiteboardQuickCheckSpec,
    has_incomplete_board_math,
)
from deeptutor.services.practice.grading import _fold, grade_deterministic
from deeptutor.services.practice.offloading_guard import evaluate_offloading_guard
from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage
from deeptutor.utils.latex.balanced import incomplete_math_body, read_group

logger = logging.getLogger(__name__)

_SPOKEN_PREFIX_RE = re.compile(
    r"^\s*(?:DTL\s*[:：]|答案(?:是|为)?\s*[:：]?|答\s*[:：]|结果(?:是|为)?\s*[:：]?|"
    r"等于\s*[:：]?|应该是\s*|我觉得(?:是)?\s*|我认为(?:是)?\s*|选\s*)+",
    re.IGNORECASE,
)
_TRAILING_ZH_QUANTIFIER_RE = re.compile(r"(?<=\d)(?:个|条|种|次)$")
_PUNCT_WS_RE = re.compile(r"[\s，,。\.!！?？;；:：、\"'“”‘’（）()\[\]【】`]+")
_ENGLISH_SPOKEN_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"i\s+(?:think|believe|guess|suppose)\s+(?:that\s+)?|"
    r"(?:(?:the|my)\s+)?(?:final\s+)?answer\s*(?:(?:is|should\s+be|would\s+be)\b\s*[:：=]?\s*|[:：=]\s*)|"
    r"it\s*(?:'s|is)\s+(?:probably\s+|likely\s+)?"
    r")+",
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


class WhiteboardReloadRequired(ValueError):
    """The submitted frame/check pair is not uniquely identified in an issued lesson."""


# Store only detached question specs. Restarts, expiry and eviction require a refresh,
# never reconstruction using a potentially different (e.g. offline) lesson.
_SNAPSHOT_LIMIT = 256
_SNAPSHOT_TTL = 30 * 60
_SnapshotKey = tuple[str, str, str, str]
_Snapshot = tuple[float, dict[tuple[str, str], WhiteboardQuickCheckSpec]]
_snapshots: OrderedDict[_SnapshotKey, _Snapshot] = OrderedDict()
_snapshot_lock = threading.Lock()


def remember_whiteboard_deck(store: LearningStore, deck: WhiteboardLessonDeck) -> None:
    frame_counts = Counter(f.frame_id for f in deck.frames)
    check_counts = Counter(f.quick_check.check_id for f in deck.frames if f.quick_check)
    checks = {}
    for frame in deck.frames:
        qc = frame.quick_check
        if (
            qc is not None
            and qc.check_id
            and frame.frame_id
            and qc.kc_id == deck.kp_id
            and qc.anchor_frame_id == frame.frame_id
            and qc.question_zh.strip()
            and (
                qc.expected_answer_canonical.strip()
                or any(v.strip() for v in qc.accepted_variants)
                or qc.sympy_expr
                or qc.must_include_any
            )
            and frame_counts[frame.frame_id] == check_counts[qc.check_id] == 1
        ):
            checks[frame.frame_id, qc.check_id] = qc.model_copy(deep=True)
    key = (store.event_scope, deck.path_id, deck.kp_id, deck.deck_id)
    with _snapshot_lock:
        now = time.monotonic()
        while _snapshots and next(iter(_snapshots.values()))[0] <= now:
            _snapshots.popitem(last=False)
        _snapshots[key] = (now + _SNAPSHOT_TTL, checks)
        _snapshots.move_to_end(key)
        while len(_snapshots) > _SNAPSHOT_LIMIT:
            _snapshots.popitem(last=False)


def _resolve_quick_check_spec(
    store: LearningStore,
    path_id: str,
    kp_id: str,
    deck_id: str | None,
    frame_id: str,
    check_id: str,
) -> tuple[str, WhiteboardQuickCheckSpec, set[str]]:
    scope = (store.event_scope, path_id, kp_id)
    with _snapshot_lock:
        key = (
            (*scope, deck_id)
            if deck_id is not None
            else next((k for k in reversed(_snapshots) if k[:3] == scope), None)
        )
        if key is not None and key in _snapshots:
            expires, checks = _snapshots[key]
            match = checks.get((frame_id, check_id))
            if expires > time.monotonic() and match is not None:
                return key[3], match, {cid for _, cid in checks}
    raise WhiteboardReloadRequired("Reload the whiteboard lesson before retrying this check.")


_SUBSCRIPT_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def assignment_label(label: str) -> str:
    from .math_verifier import _split_math_lhs

    label = re.sub(r"\\(?:mid|vert)(?![a-zA-Z])", "|", label)
    label = re.sub(r"[₀-₉]+", lambda m: "_" + m[0].translate(_SUBSCRIPT_DIGITS), label)
    folded = _fold(label, preserve_case=True)
    name, _ = _split_math_lhs(folded + "=0")
    return name or folded


def named_answer_pair(key: str, answer: str) -> tuple[str, str] | None:
    """Unwrap equal names, preserving full equations for legitimate rearrangements.

    None means the submission changes a declared target. Some domain checkers
    only compare right sides, so they must not grade mismatched assignments.
    """
    from .math_verifier import check_symbolic_equivalence

    expected = _fold(key, preserve_case=True)
    submitted = _fold(answer, preserve_case=True)
    if expected.count("=") != 1 or re.search(r"[<>!=]=", expected + " " + submitted):
        return key, answer
    if submitted.count("=") != 1:
        return None
    lhs, rhs = expected.split("=")
    left, right = submitted.split("=")
    if not (lhs and rhs and left and right) or re.search(r"[,，.;；。]$", left):
        return None
    target = assignment_label(lhs)
    if assignment_label(left) == target:
        return rhs, right
    if assignment_label(right) == target:
        return rhs, left

    # An equivalent equation can solve for a different variable, e.g.
    # y=x/2 for x=2y. Keep both sides through the subject verifier.
    equivalent, _ = check_symbolic_equivalence(answer, key, strip_lhs=False)
    return (key, answer) if equivalent is True else None


_BOUND_SIGN = re.compile(
    r"[<>＜＞≤≥≦≧≠≰≱≮≯]|[!！]\s*[=＝]|\\not\s*[=＝]"
    r"|\\(?:neq?|notin|n?[lg](?:t|e(?:q(?:q|slant)?)?))(?![a-zA-Z])"
)


def has_bound_sign(value: str) -> bool:
    return _BOUND_SIGN.search(value) is not None


def bound_instead_of_value(key: str, answer: str) -> bool:
    """Keep the relation when a scalar verifier would otherwise compare only the RHS."""
    if not has_bound_sign(answer) or has_bound_sign(key):
        return False
    # A constraint can legitimately describe the same interval or set.
    return bool(key.strip()) and not re.search(
        r"[,，;；∞∈∪∩]|\\(?:infty|in|cup|cap)(?![a-zA-Z])", key
    )


_PRICE = re.compile(r"\\?\$\s*([+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+))")


def _dollar_amount(text: str) -> str | None:
    raw = text.strip()
    if wrapped := re.fullmatch(r"(\${1,2})(\\\$[^$]+)\1", raw):
        raw = wrapped[2]
    raw = re.sub(r"^([+-])\s*\\?\$\s*", r"$\1", raw)
    price = _PRICE.fullmatch(raw)
    return price[1].replace(",", "") if price else None


def _unwrap_math_value(text: str) -> str:
    raw = text.strip()
    for start, end in ((r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")):
        if (
            raw.startswith(start)
            and raw.endswith(end)
            and raw.count(start) == (2 if start == end else 1)
        ):
            raw = raw[len(start) : -len(end)].strip()
            break
    if box := re.match(r"\\boxed\s*", raw):
        group = read_group(raw, box.end())
        if group and group[1] == len(raw):
            return group[0].strip()
    return raw


def checked_math_inputs(key: str, answer: str) -> tuple[str, str] | None:
    """Check the original notation before domain graders can strip delimiters."""
    if "$" in key or "$" in answer:
        expected, submitted = _dollar_amount(key), _dollar_amount(answer)
        if expected or submitted:
            # Currency must not inherit a science subject's measuring tolerance.
            if not expected or not submitted or Decimal(expected) != Decimal(submitted):
                return None
            return expected, submitted
    for text in (key, answer):
        if len(re.findall(r"(?<!\\)\$", text)) % 2 or has_incomplete_board_math(text):
            return None
        if incomplete_math_body(text):
            return None
        # Open/closed interval ends may differ. Ordinary groups must balance.
        if not re.search(r"[\[\]]|\\(?:left|right)", text) and text.count("(") != text.count(")"):
            return None
    return _unwrap_math_value(key), _unwrap_math_value(answer)


def _tier1_sympy_grade(
    cleaned_answer: str,
    *,
    kp_id: str,
    spec: WhiteboardQuickCheckSpec,
) -> tuple[Literal["correct", "partial", "misconception", "uncertain"] | None, str]:
    primary = spec.expected_answer_canonical.strip() or next(
        (value for value in spec.accepted_variants if value.strip()), ""
    )
    if not cleaned_answer or not (is_structured_value(primary) or spec.sympy_expr):
        return None, ""

    # Grade whole values, including units and case, with the canonical domain
    # verifier. A failed or unsupported value cannot drop into prose matching.
    subject_id = kp_id.split(".", 1)[0] if "." in kp_id else ""
    answer = _TRAILING_ZH_QUANTIFIER_RE.sub("", cleaned_answer)
    mismatch = None
    for target in dict.fromkeys((primary, spec.sympy_expr, *spec.accepted_variants)):
        if not target or not str(target).strip():
            continue
        key, submitted = target.replace("＝", "="), answer.replace("＝", "=")
        if not subject_id.endswith("_chem"):
            checked = checked_math_inputs(key, submitted)
            if checked is None:
                continue
            key, submitted = checked
            if "=" in key and "=" in submitted:
                pair = named_answer_pair(key, submitted)
                if pair is None:
                    continue
                key, submitted = pair
            if bound_instead_of_value(key, submitted):
                continue
        result = grade_deterministic(
            key, submitted, question=spec.question_zh, subject_id=subject_id, language="zh"
        )
        if result.correct is True:
            return "correct", ""
        if result.correct is False and mismatch is None:
            mismatch = result
    if mismatch is not None:
        return "misconception", str(mismatch.details.get("misconception_code") or "")
    return "uncertain", ""


def _tier2_anchor_grade(
    cleaned_answer: str,
    *,
    kp_id: str,
    spec: WhiteboardQuickCheckSpec,
) -> tuple[Literal["correct", "partial", "misconception", "uncertain"] | None, str | None]:
    if is_structured_value(spec.expected_answer_canonical) or spec.sympy_expr:
        return _tier1_sympy_grade(cleaned_answer, kp_id=kp_id, spec=spec)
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

    # 3. Only complete, polarity-consistent variants count as a match.
    targets = [t for t in (spec.expected_answer_canonical, *spec.accepted_variants) if t.strip()]
    for target in targets:
        if is_structured_value(target):
            if cleaned_answer == target:
                return "correct", None
        elif norm_ans == _norm_prose(target) and not polarity_conflict(cleaned_answer, target):
            return "correct", None

    if targets and incomplete_or_opposite(cleaned_answer, targets[0]):
        return "uncertain", None

    # 4. Keyword groups cannot override polarity, or reward a piece of a value.
    groups = [[kw for kw in group if kw.strip()] for group in spec.must_include_any]
    groups = [group for group in groups if group]
    if groups:
        if (
            not targets
            and has_negation(cleaned_answer)
            and not any(has_negation(kw) for group in groups for kw in group)
        ):
            return "uncertain", None

        def matches(keyword: str) -> bool:
            if is_structured_value(keyword):
                return cleaned_answer == keyword
            if keyword.isascii():
                pattern = r"(?<![a-z0-9_])" + re.escape(keyword) + r"(?![a-z0-9_])"
                return bool(re.search(pattern, cleaned_answer, re.I))
            token = _norm_prose(keyword)
            return bool(token) and token in norm_ans

        hits = sum(any(matches(kw) for kw in group) for group in groups)
        if hits == len(groups):
            return "correct", None
        if hits:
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
    nudge = (
        spec.gentle_nudge_zh
        or "暂未完全匹配标准要点，可以先点「定位板书」回看核心公式与条件后再试一次。"
    )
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
            from deeptutor.services.llm import complete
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
    deck_id: str | None = None,
    guidance_policy: str | None = None,
    language: Literal["zh", "en"] = "zh",
    learning_store: LearningStore | None = None,
    quick_check_spec: WhiteboardQuickCheckSpec | None = None,
    allow_llm: bool = False,
) -> QuickCheckGradeResult:
    """Grade a 15s whiteboard Quick Check across Tier 1/2/3 with zero FSRS/mastery pollution."""
    started = time.perf_counter()
    store = learning_store or LearningStore()
    if path_id:
        issued = _resolve_quick_check_spec(store, path_id, kp_id, deck_id, frame_id, check_id)
        version, spec, valid_ids = issued
    elif quick_check_spec is not None:
        spec = quick_check_spec
    else:
        raise WhiteboardReloadRequired("Missing whiteboard lesson.")
    anchor_block = spec.anchor_block_id

    if not guidance_policy:
        try:
            from deeptutor.services.settings.interface_settings import (
                resolve_effective_guidance_mode,
            )

            guidance_policy = resolve_effective_guidance_mode("practice")
        except Exception:
            guidance_policy = "guided_flexible"

    cleaned = _strip_pure_conversational_prefixes(learner_answer)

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

    new_familiar = 1.0 if verdict == "correct" else 0.0
    if path_id:
        with store.transaction(path_id, create=False) as tx:
            # Recheck after a possible model wait, including a legacy client's current deck.
            if issued != _resolve_quick_check_spec(
                store, path_id, kp_id, deck_id, frame_id, check_id
            ):
                raise WhiteboardReloadRequired("The whiteboard lesson changed. Reload and retry.")
            progress = tx.progress
            previous = progress.whiteboard_deck_ids.get(kp_id)
            raw_ids = progress.quick_check_passed_ids.get(kp_id, [])
            passed = set(raw_ids) & valid_ids if previous in (None, version) else set()
            new_familiar = min(1.0, max(0.0, progress.familiar_progress.get(kp_id, 0.0)))
            fresh_pass = verdict == "correct" and check_id not in passed
            if fresh_pass:
                passed.add(check_id)
                score = round(0.4 + 0.6 * len(passed) / len(valid_ids), 2)
                new_familiar = max(new_familiar, score)
                phase = progress.lesson_phase_states.get(kp_id)
                if phase is None:
                    progress.lesson_phase_states[kp_id] = LessonPhaseState(phase="p3_l0_demo")
                elif phase.phase in {"p1_hook", "p2_build"}:
                    phase.phase = "p3_l0_demo"
            if (
                fresh_pass
                or previous != version
                or raw_ids != sorted(passed)
                or progress.whiteboard_last_frame.get(kp_id) != frame_id
            ):
                progress.familiar_progress[kp_id] = new_familiar
                progress.whiteboard_last_frame[kp_id] = frame_id
                progress.whiteboard_deck_ids[kp_id] = version
                progress.quick_check_passed_ids[kp_id] = sorted(passed)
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
