"""Conservative objective grading; prose and qualitative work uses self-assessment."""

from __future__ import annotations

from fractions import Fraction
import json
import re
from typing import TYPE_CHECKING
import unicodedata

if TYPE_CHECKING:
    from deeptutor.services.practice.grading import GradeResult

_TRUE_TOKENS = {"TRUE", "T", "YES", "Y", "对", "正确", "是", "√"}
_FALSE_TOKENS = {"FALSE", "F", "NO", "N", "错", "错误", "否", "×"}
_UNAMBIGUOUS_TRUE_TOKENS = {"TRUE", "YES", "对", "正确", "是", "√"}
_UNAMBIGUOUS_FALSE_TOKENS = {"FALSE", "错", "错误", "否", "×"}
_OBJECTIVE_NON_MCQ_KINDS = {
    "numeric",
    "calculation",
    "fill_in_blank",
    "fill_blank",
    "true_false",
    "equation",
    "symbolic",
    "short",
}
_SIMPLE_FRAC_RE = re.compile(r"^\\(?:d|t)?frac\{([^{}]+)\}\{([^{}]+)\}$")
_PLAIN_FRAC_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*/\s*([+-]?\d+(?:\.\d+)?)$")
_PLAIN_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE]([+-]?\d+))?$")
_GROUPED_INTEGER_RE = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])")
_UNICODE_SCRIPT_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉]")
_MAX_NUMERIC_LENGTH = 256
_MAX_SCIENTIFIC_EXPONENT = 1000


def _strip_outer_math(text: str, *, preserve_scripts: bool = False) -> str:
    raw = text or ""
    if preserve_scripts or _UNICODE_SCRIPT_RE.search(raw):
        value = raw.strip()
    else:
        value = unicodedata.normalize("NFKC", raw).strip()
    if value.startswith("$$") and value.endswith("$$") and len(value) >= 4:
        value = value[2:-2].strip()
    elif value.startswith("$") and value.endswith("$") and len(value) >= 2:
        value = value[1:-1].strip()
    elif value.startswith("\\(") and value.endswith("\\)") and len(value) >= 4:
        value = value[2:-2].strip()
    return value


_SPACED_DIGITS = re.compile(r"\d+(?:[ \u00a0\u202f\u2009]+\d+)+")
_GROUPED_SPACES = re.compile(r"\d{1,3}(?:[ \u00a0\u202f\u2009]\d{3})+")


def normalize_digit_groups(text: str) -> str:
    """Join thousands groups only. A decimal tail or malformed group is not a number."""
    def join(match: re.Match[str]) -> str:
        if match.start() and text[match.start() - 1] in ".eE":
            return match[0]
        if _GROUPED_SPACES.fullmatch(match[0]):
            return "".join(match[0].split())
        return match[0]

    return _SPACED_DIGITS.sub(join, text)


def invalid_numeric_literal(text: str) -> bool:
    """Block malformed scalars before an optional parser can erase their boundaries."""
    raw = _strip_outer_math(text).replace("−", "-")
    if re.search(r"\d\s+\d|\d\s+\.\s*\d|\d\.\s+\d", normalize_digit_groups(raw)):
        return True
    value = raw.removesuffix("%").strip()
    if _PLAIN_NUM_RE.fullmatch(value) or _PLAIN_FRAC_RE.fullmatch(value):
        return _parse_numeric_equivalent(value) is None
    frac = _SIMPLE_FRAC_RE.fullmatch(value)
    return bool(frac and _parse_numeric_equivalent(frac[2]) == 0)


def _parse_numeric_equivalent(text: str, *, strip_lhs: bool = False) -> Fraction | None:
    cleaned = _strip_outer_math(text).replace("−", "-")
    if strip_lhs and "=" in cleaned:
        from .math_verifier import _split_math_lhs

        _, cleaned = _split_math_lhs(cleaned)
    if not cleaned or len(cleaned) > _MAX_NUMERIC_LENGTH:
        return None
    cleaned = normalize_digit_groups(cleaned)
    cleaned = _GROUPED_INTEGER_RE.sub(lambda match: match[0].replace(",", ""), cleaned)
    cleaned = re.sub(r"(^|/)\s*([+-])\s+(?=[.\d])", r"\1\2", cleaned)
    is_percent = cleaned.endswith("%")
    if is_percent:
        cleaned = cleaned[:-1].strip()
    frac_match = _SIMPLE_FRAC_RE.fullmatch(cleaned)
    if frac_match:
        num = _parse_numeric_equivalent(frac_match.group(1))
        den = _parse_numeric_equivalent(frac_match.group(2))
        if num is None or den is None or den == 0:
            return None
        val = num / den
        return val / 100 if is_percent else val
    plain_frac = _PLAIN_FRAC_RE.fullmatch(cleaned)
    if plain_frac:
        den = Fraction(plain_frac.group(2))
        if den == 0:
            return None
        val = Fraction(plain_frac.group(1)) / den
        return val / 100 if is_percent else val
    match = _PLAIN_NUM_RE.fullmatch(cleaned)
    if match:
        exponent = match[1]
        if exponent is not None and abs(int(exponent)) > _MAX_SCIENTIFIC_EXPONENT:
            return None
        try:
            val = Fraction(cleaned)
            return val / 100 if is_percent else val
        except (ValueError, ZeroDivisionError):
            return None
    return None


def _fold_math_text(
    text: str,
    *,
    preserve_case: bool = False,
    preserve_scripts: bool = False,
) -> str:
    stripped = _strip_outer_math(text, preserve_scripts=preserve_scripts)
    norm = re.sub(r"\s+", " ", stripped)
    return norm if preserve_case else norm.upper()


def _derive_subject_from_entry(entry: dict) -> str:
    sid = str(entry.get("subject_id") or "").strip()
    if sid:
        return sid
    kc_id = str(entry.get("knowledge_point_id") or entry.get("kc_id") or "").strip()
    if "." in kc_id:
        prefix = kc_id.split(".", 1)[0].strip()
        try:
            from deeptutor.services.practice.taxonomy import STEM_SUBJECT_IDS

            if prefix in STEM_SUBJECT_IDS:
                return prefix
        except Exception:  # noqa: BLE001
            pass
    return ""


def check_answer_detailed(
    entry: dict,
    answer: str,
    *,
    allow_sympy: bool = True,
    language: str = "zh",
) -> GradeResult | None:
    """Detailed deterministic grading returning a ``GradeResult`` (with ``details['matched_key']`` for MCQs)."""
    from deeptutor.services.practice.grading import (
        GradeResult,
        _is_bare_chem_species_pair,
        _is_chem_context,
        grade_deterministic,
    )
    from deeptutor.services.practice.stem_verifiers.chemistry import parse_species

    kind = str(entry.get("question_type") or "").strip().lower()
    raw_opts = entry.get("options")
    if not raw_opts and entry.get("options_json"):
        raw_opts = json.loads(entry.get("options_json") or "{}")
    options = raw_opts if isinstance(raw_opts, dict) else {}
    expected = str(entry.get("correct_answer") or "").strip()
    question = str(entry.get("question") or "")
    subject_id = _derive_subject_from_entry(entry)
    verifier_plugin = str(entry.get("verifier_plugin") or "").strip()
    checker = str(entry.get("checker") or entry.get("verifier_checker") or "").strip()
    distractor_misconceptions = (
        entry.get("distractor_misconceptions")
        if isinstance(entry.get("distractor_misconceptions"), dict)
        else None
    )
    answer_type = str(entry.get("answer_type") or "").strip()
    if not answer_type and kind in {"numeric", "calculation", "equation"}:
        answer_type = kind
    quantity_kind = str(entry.get("quantity_kind") or "default").strip() or "default"
    enforce_target_unit = bool(entry.get("enforce_target_unit", False))
    unit_suffix = entry.get("unit_suffix")

    if not expected or kind in {"qualitative", "essay", "free_response"}:
        return None
    if kind == "short_answer" and not (
        checker or subject_id in {"j_chem", "h_chem"} or verifier_plugin == "chemistry"
    ):
        return None

    if not options:
        from deeptutor.services.practice.modality import split_inline_choice_options

        _, inline_opts = split_inline_choice_options(question, None)
        if len(inline_opts) >= 2 and (
            kind in {"", "single_choice", "multiple_choice", "multi_choice", "multiple_select", "choice", "mcq"}
            or bool(re.fullmatch(r"[A-E](?:\s*[,，、/\s]\s*[A-E])*", expected, re.I))
        ):
            options = inline_opts

    if not options:
        is_chem_short = kind == "short_answer" and (
            checker or subject_id in {"j_chem", "h_chem"} or verifier_plugin == "chemistry"
        )
        if kind not in _OBJECTIVE_NON_MCQ_KINDS and not is_chem_short:
            return None
        actual_raw = str(answer or "").strip()
        if not actual_raw:
            return GradeResult(False, "exact", "empty_answer")

        is_chem = _is_chem_context(
            expected,
            actual_raw,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
            question=question,
        ) or _is_bare_chem_species_pair(expected, actual_raw)
        if not is_chem:
            exp_token = _fold_math_text(expected)
            act_token = _fold_math_text(actual_raw)
            t_set = _TRUE_TOKENS if kind == "true_false" else _UNAMBIGUOUS_TRUE_TOKENS
            f_set = _FALSE_TOKENS if kind == "true_false" else _UNAMBIGUOUS_FALSE_TOKENS
            if exp_token in (t_set | f_set):
                exp_bool = True if exp_token in t_set else False
                act_bool = True if act_token in t_set else (False if act_token in f_set else None)
                if act_bool is not None:
                    return GradeResult(exp_bool == act_bool, "exact")
                if kind == "true_false":
                    return None

        return grade_deterministic(
            expected,
            actual_raw,
            question=question,
            language=language,
            allow_sympy=allow_sympy,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
        )

    norm_options = {
        str(k).strip().upper(): str(v or "").strip()
        for k, v in options.items()
        if str(k).strip()
    }
    opt_vals = [v for v in norm_options.values() if v]
    has_casefold_collision = len({v.casefold() for v in opt_vals}) < len(opt_vals)
    has_chem_opt = (
        subject_id in {"j_chem", "h_chem"}
        or verifier_plugin == "chemistry"
        or any(
            _UNICODE_SCRIPT_RE.search(v)
            or (
                bool(re.search(r"[A-Z]", v))
                and bool(re.fullmatch(r"[A-Za-z0-9()]+(?:\^?\{?\d*[+-]\}?)?", v))
                and parse_species(v) is not None
            )
            for v in opt_vals
        )
    )

    def folded(text: str) -> str:
        raw = str(text or "")
        if _UNICODE_SCRIPT_RE.search(raw):
            return " ".join(raw.strip().split())
        norm = unicodedata.normalize("NFKC", raw).strip()
        return " ".join(norm.split()) if has_chem_opt else " ".join(norm.upper().split())

    def keys(value: str) -> set[str]:
        val_raw = str(value or "").strip()
        if not val_raw:
            return set()

        # Stage 1: Option KEYS first
        cleaned_key = re.sub(
            r"^(?:选项|选|答案|choice|option|answer)\s*[:：=]?\s*",
            "",
            val_raw,
            flags=re.IGNORECASE,
        ).strip(" .。()（）")
        if cleaned_key.upper() in norm_options:
            return {cleaned_key.upper()}
        parts = {
            part.strip(" .。()（）").upper()
            for part in re.split(r"[,;，；、/\s]+", cleaned_key)
            if part.strip(" .。()（）")
        }
        if parts and parts <= norm_options.keys():
            return parts
        if (
            kind in {"multi_choice", "multiple_choice", "multiple_select"}
            and re.fullmatch(r"[A-Fa-f]{2,6}", cleaned_key)
            and set(cleaned_key.upper()) <= norm_options.keys()
        ):
            return set(cleaned_key.upper())

        # Stage 2: Exact case-sensitive option VALUE match
        val_stripped = _strip_outer_math(val_raw, preserve_scripts=True)
        exact_hits = [
            key
            for key, text in norm_options.items()
            if val_raw in {text, f"{key}. {text}", f"{key}) {text}"}
            or (val_stripped and val_stripped == _strip_outer_math(text, preserve_scripts=True))
        ]
        if len(exact_hits) == 1:
            return {exact_hits[0]}

        # Stage 3: Safe case-insensitive option VALUE match (only when non-chem & non-colliding)
        if not has_chem_opt and not has_casefold_collision:
            norm_val = _fold_math_text(val_raw)
            fold_hits = [
                key
                for key, text in norm_options.items()
                if folded(val_raw) in {
                    folded(key),
                    folded(text),
                    folded(f"{key}. {text}"),
                    folded(f"{key}) {text}"),
                } or (norm_val and norm_val == _fold_math_text(text))
            ]
            if len(fold_hits) == 1:
                return {fold_hits[0]}

        return set()

    expected_keys, actual_keys = keys(expected), keys(answer)
    if not expected_keys or not expected_keys <= norm_options.keys():
        return None  # A malformed legacy answer key must never invent a grade.

    matched_key: str | None = None
    if len(actual_keys) == 1:
        matched_key = next(iter(actual_keys))
    elif actual_keys:
        matched_key = ",".join(sorted(actual_keys))

    is_ok = bool(actual_keys) and actual_keys == expected_keys
    return GradeResult(
        is_ok,
        "option_match",
        "exact_choice_match" if is_ok else "wrong_choice_option",
        details={
            "matched_key": matched_key,
            "expected_keys": sorted(expected_keys),
            "actual_keys": sorted(actual_keys),
        },
    )


def check_answer(entry: dict, answer: str) -> bool | None:
    res = check_answer_detailed(entry, answer)
    return None if res is None else res.correct
