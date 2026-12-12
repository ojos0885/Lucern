"""Deterministic answer grading + coarse error classification for Mastery Path."""

from __future__ import annotations

from difflib import SequenceMatcher
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from deeptutor.learning.models import ErrorType

_CHEM_SUBJECTS = frozenset({"j_chem", "h_chem"})
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_UNICODE_SCRIPT_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉]")
_CLAUSE_SPLIT_RE = re.compile(r"(?:[，,。；;！!？?、\n]|(?:但是|然而|不过|而是|但|却))")
_ATTRIBUTIVE_NEG_PHRASE_RE = re.compile(
    r"(?:不溶于水|不溶性|不饱和|不纯|不活泼|未反应|不会分解|不可再生)[\u4e00-\u9fff]{0,6}(?:的[\u4e00-\u9fff]{1,6}|溶液中?)"
)
_TRAILING_ZH_NEG_RE = re.compile(r"(?:不|没|无|未|非|别|莫|勿|禁)$")
_STANDALONE_ZH_NEG_RE = re.compile(r"(?:不|未|无|非|没)[\u4e00-\u9fff]{1,3}")

_FALLBACK_NON_NEGATING_COMPOUNDS: tuple[str, ...] = tuple(
    sorted(
        {
            "无色", "无味", "无毒", "无水", "无臭", "无害", "无氧", "无菌",
            "非金属", "非电解质", "非晶体", "非纯净物",
            "浸没", "淹没", "沉没", "埋没", "出没", "没收", "覆没", "湮没",
            "分别", "鉴别", "区别", "辨别", "判别", "识别", "特别", "个别",
            "类别", "组别", "差别", "性别", "级别", "离别", "告别", "别人", "别的", "别处",
            "不仅", "不但", "不只", "不断", "不停", "不绝", "不难", "不失", "不妨",
            "不是为了", "not only",
            "不必说", "不可或缺", "不可缺少", "不可替代", "不可避免", "不得不",
            "不动产", "不法侵害", "不当得利", "不可抗力", "无因管理", "无过错",
        },
        key=len,
        reverse=True,
    )
)
_FALLBACK_PRED_NEG_ZH_RE = re.compile(
    r"(?:不得|不能|不可|不应|不须|不需|不必|不会|不是|不属(?:于)?|不构成|不成立|不允许|不适用|不需要|不应当|不必须|"
    r"不影响|不承担|不享有|不具有|不包括|不存在|不发生|不引起|不产生|不导致|不行使|不履行|不支付|不办理|不登记|不交付|"
    r"未经|未达|未满|未(?:明显)?超过|未形成|未完成|未履行|未取得|未满足|未构成|未办理|未登记|未交付|未支付|"
    r"无须|无需|无法|无效|没有(?:超过|完成|登记|交付|构成|形成|取得|支付|发生|承担|履行)?|"
    r"禁止|禁用|严禁|忌用|禁忌|免于|排除|并非|绝非|而非)"
)
_FALLBACK_PRED_NEG_EN_RE = re.compile(
    r"\b(?:not|never|no|without|cannot|can't|won't|don't|doesn't|didn't|shouldn't|mustn't|forbidden|prohibited|contraindicated)\b",
    re.I,
)


def _apply_compound_mask(text: str, compounds: tuple[str, ...]) -> str:
    out = (text or "").casefold()
    for cmp_word in compounds:
        if not cmp_word:
            continue
        if " " in cmp_word and cmp_word.isascii():
            pat = r"\b" + r"\s+".join(re.escape(part) for part in cmp_word.split()) + r"\b"
            out = re.sub(pat, " ", out)
        elif cmp_word in out:
            out = out.replace(cmp_word, " ")
    return out


def _get_negation_helpers():
    try:
        from deeptutor.services.practice.encoding_ladder import (
            _NON_NEGATING_COMPOUNDS,
            _PREDICATE_NEG_EN_RE,
            _PREDICATE_NEG_ZH_RE,
            _mask_non_negating_compounds,
        )
        combined = tuple(
            sorted(
                set(_NON_NEGATING_COMPOUNDS) | set(_FALLBACK_NON_NEGATING_COMPOUNDS),
                key=len,
                reverse=True,
            )
        )
        extra = tuple(
            sorted(
                (c for c in combined if c not in _NON_NEGATING_COMPOUNDS or (" " in c and c.isascii())),
                key=len,
                reverse=True,
            )
        )

        def _mask_combined(text: str) -> str:
            pre = text or ""
            for cmp_word in extra:
                if " " in cmp_word and cmp_word.isascii():
                    pat = r"\b" + r"\s+".join(re.escape(part) for part in cmp_word.split()) + r"\b"
                    pre = re.sub(pat, " ", pre, flags=re.IGNORECASE)
            out = _mask_non_negating_compounds(pre)
            for cmp_word in extra:
                if not (" " in cmp_word and cmp_word.isascii()) and cmp_word in out:
                    out = out.replace(cmp_word, " ")
            return out

        return combined, _mask_combined, _PREDICATE_NEG_ZH_RE, _PREDICATE_NEG_EN_RE
    except Exception:  # noqa: BLE001
        def _fallback_mask(text: str) -> str:
            return _apply_compound_mask(text, _FALLBACK_NON_NEGATING_COMPOUNDS)

        return _FALLBACK_NON_NEGATING_COMPOUNDS, _fallback_mask, _FALLBACK_PRED_NEG_ZH_RE, _FALLBACK_PRED_NEG_EN_RE


def _is_chem_token_or_context(
    text_a: str,
    text_b: str = "",
    *,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> bool:
    sid = (subject_id or "").strip()
    vp = (verifier_plugin or "").strip()
    ck = (checker or "").strip()
    if sid in _CHEM_SUBJECTS or vp == "chemistry" or ck.startswith("chemistry.") or "jchem" in ck:
        return True
    combined = f"{text_a} {text_b}"
    if _UNICODE_SCRIPT_RE.search(combined):
        return True
    try:
        from deeptutor.services.practice.stem_verifiers.chemistry import (
            parse_chemical_equation,
            parse_species,
        )

        if parse_chemical_equation(text_a) is not None or (text_b and parse_chemical_equation(text_b) is not None):
            return True
        for raw in (text_a, text_b):
            tok = raw.strip()
            if not tok or not re.search(r"[A-Z]", tok):
                continue
            if re.fullmatch(r"[A-Za-z0-9()+\-.*]+", tok) and parse_species(tok) is not None:
                if re.search(r"[A-Za-z][A-Z]|[0-9+\-()]", tok) or len(tok) <= 3:
                    return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _prefix_is_negated(clause_prefix: str) -> bool:
    if not clause_prefix:
        return False
    compounds, mask_fn, pred_zh_re, pred_en_re = _get_negation_helpers()
    cleaned = _ATTRIBUTIVE_NEG_PHRASE_RE.sub(" ", clause_prefix)
    masked = mask_fn(cleaned)
    for cmp_word in _FALLBACK_NON_NEGATING_COMPOUNDS:
        if cmp_word not in compounds and cmp_word in masked:
            masked = masked.replace(cmp_word, " ")
    if _TRAILING_ZH_NEG_RE.search(masked.strip()):
        return True
    if pred_zh_re.search(masked) or pred_en_re.search(masked):
        return True
    if _STANDALONE_ZH_NEG_RE.search(masked):
        return True
    return False


_DIRECTION_PAIRS = (
    (r"正比|正相关|\bdirectly proportional\b", r"反比|负相关|\binversely proportional\b"),
    (r"增大|增加|上升|升高|增多|\bincreas\w*", r"减小|减少|下降|降低|变小|\bdecreas\w*"),
    (r"充分条件|\bsufficient\b", r"必要条件|\bnecessary\b"),
)


def has_negation(text: str) -> bool:
    """Use the same predicate and non-negating compound masks as open responses."""
    return _prefix_is_negated(text.replace("’", "'")) or bool(
        re.search(
            r"(?:说法|结论|判断)?(?:是|为)错(?:误|的)|恰好相反|"
            r"\b(?:neither|nor|none|nothing|nowhere|false|wrong|incorrect|[a-z]+n['’]t)\b",
            text,
            re.I,
        )
    )


def polarity_conflict(answer: str, reference: str) -> bool:
    if has_negation(answer) != has_negation(reference):
        return True
    for positive, negative in _DIRECTION_PAIRS:
        for direction, opposite in ((positive, negative), (negative, positive)):
            if (
                re.search(direction, reference, re.I)
                and not re.search(opposite, reference, re.I)
                and re.search(opposite, answer, re.I)
            ):
                return True
    return False


def is_structured_value(text: str) -> bool:
    """Separate notation from prose before stripping punctuation or folding case."""
    value = text.strip()
    if not value:
        return False
    if _UNICODE_SCRIPT_RE.search(value) or re.search(r"[=^_\\$<>±×÷−]", value):
        return True
    if _CJK_RE.search(value):
        return bool(re.fullmatch(r"[+-]?\d+(?:\.\d+)?\s*(?:米|秒|克|牛顿|千克|摩尔)", value))
    return bool(
        re.search(r"\d|[+*/%％]", value)
        or re.fullmatch(r"[A-Za-z]|[A-Za-z]{0,2}[A-Z][A-Za-z]{0,2}", value)
        or re.search(r"[A-Za-z][A-Z]", value)
        or re.fullmatch(r"-?[a-zA-Z]\(.*\)|[+-]?[a-zA-Z](?:-[a-zA-Z])?", value)
    )


def incomplete_or_opposite(answer: str, reference: str) -> bool:
    """A fragment or a contradiction must not be rescued by keyword or fuzzy matching."""
    def phrase(text: str) -> str:
        value = text.strip().strip("，,。.!！?？;；:：、\"'“”‘’（）()").strip().casefold()
        return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", value)

    actual, target = phrase(answer), phrase(reference)
    return not actual or (actual != target and actual in target) or polarity_conflict(answer, reference)


def _keyword_matched_unnegated(user_raw: str, kw: str, *, case_sensitive: bool) -> bool:
    flags = 0 if case_sensitive else re.IGNORECASE
    for m in re.finditer(re.escape(kw), user_raw, flags):
        pos = m.start()
        prefix = user_raw[:pos]
        parts = _CLAUSE_SPLIT_RE.split(prefix)
        clause_prefix = parts[-1] if parts else prefix
        if not _prefix_is_negated(clause_prefix):
            return True
    return False


def grade_answer(
    user_answer: str,
    expected_answer: str,
    question_type: str = "short",
    *,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> bool:
    """Grade user answer against expected answer.

    Args:
        user_answer: The user's submitted answer.
        expected_answer: The stored expected answer.
        question_type: One of "choice", "short", "open".
        subject_id: Optional subject identifier (e.g. "j_chem", "h_chem").
        verifier_plugin: Optional verifier plugin name.
        checker: Optional checker name.

    Returns:
        True if answer is correct.
    """
    user_raw = (user_answer or "").strip()
    expected_raw = (expected_answer or "").strip()

    if not expected_raw or not user_raw:
        return False

    is_chem = _is_chem_token_or_context(
        expected_raw,
        user_raw,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )

    structured = is_structured_value(expected_raw) or is_structured_value(user_raw)
    if question_type == "choice":
        if (is_chem or structured) and not re.fullmatch(r"[A-Ha-h](?:\s*[,，]\s*[A-Ha-h])*", expected_raw):
            return user_raw.replace(" ", "") == expected_raw.replace(" ", "")
        user_norm = user_raw.lower().replace(" ", "")
        expected_norm = expected_raw.lower().replace(" ", "")
        return user_norm == expected_norm

    if question_type == "short" or (question_type == "open" and is_structured_value(expected_raw)):
        if not structured:
            if user_raw == expected_raw or (not is_chem and user_raw.casefold() == expected_raw.casefold()):
                return True
            if incomplete_or_opposite(user_raw, expected_raw):
                return False
        # Prefer deterministic symbolic/numeric grading over fuzzy string matching so
        # `0.5` == `1/2` passes and `x^2 - 1` != `x^2 + 1` is never misgraded.
        try:
            from deeptutor.services.practice.grading import grade_deterministic

            det = grade_deterministic(
                expected_answer,
                user_answer,
                subject_id=subject_id,
                verifier_plugin=verifier_plugin,
                checker=checker,
            )
            if det.correct is not None:
                return bool(det.correct)
        except Exception:  # noqa: BLE001
            pass
        # Never fuzzy-match numeric, symbolic, chemical, or CJK factual text via SequenceMatcher!
        if (
            is_chem
            or structured
            or _CJK_RE.search(expected_raw)
            or _CJK_RE.search(user_raw)
            or re.search(r"[0-9+\-*/^=<>\\]", expected_raw)
            or re.search(r"[0-9+\-*/^=<>\\]", user_raw)
        ):
            return False
        if len(expected_raw) <= 30:
            return SequenceMatcher(None, user_raw.lower(), expected_raw.lower()).ratio() >= 0.85
        return False

    if question_type == "open":
        if polarity_conflict(user_raw, expected_raw):
            return False
        keywords = [k.strip() for k in re.split(r"[,;，；。\n]+", expected_raw) if k.strip()]
        if not keywords:
            return False
        matched = 0
        for kw in keywords:
            kw_chem = is_chem or _is_chem_token_or_context(kw) or (
                bool(_CJK_RE.search(kw)) and bool(re.search(r"[A-Z]", kw))
            )
            if _keyword_matched_unnegated(user_raw, kw, case_sensitive=kw_chem):
                matched += 1
        return matched / len(keywords) >= 0.6

    return False


def classify_error(user_answer: str) -> ErrorType:
    """Coarse error classification for a wrong answer.

    A blank answer signals the student did not know (metacognitive); anything
    else is treated as a wrong application. The richer four-type taxonomy is
    assigned later by the LLM in the error-diagnosis stage.
    """
    from deeptutor.learning.models import ErrorType

    return ErrorType.METACOGNITIVE if not user_answer.strip() else ErrorType.APPLICATION_ERROR


__all__ = ["grade_answer", "classify_error"]
