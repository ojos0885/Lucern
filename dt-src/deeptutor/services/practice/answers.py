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


def _parse_numeric_equivalent(text: str, *, strip_lhs: bool = True) -> Fraction | None:
    cleaned = _strip_outer_math(text)
    if strip_lhs and "=" in cleaned:
        lhs, rhs = cleaned.split("=", 1)
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\\^{}]*", lhs.strip()):
            cleaned = rhs.strip()
    if not cleaned or len(cleaned) > _MAX_NUMERIC_LENGTH:
        return None
    cleaned = _GROUPED_INTEGER_RE.sub(lambda match: match[0].replace(",", ""), cleaned)
    is_percent = cleaned.endswith("%")
    if is_percent:
        cleaned = cleaned[:-1].strip()
    frac_match = _SIMPLE_FRAC_RE.fullmatch(cleaned)
    if frac_match:
        num = _parse_numeric_equivalent(frac_match.group(1), strip_lhs=strip_lhs)
        den = _parse_numeric_equivalent(frac_match.group(2), strip_lhs=strip_lhs)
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
    compact = re.sub(r"\s+", "", cleaned)
    match = _PLAIN_NUM_RE.fullmatch(compact)
    if match:
        exponent = match[1]
        if exponent is not None and abs(int(exponent)) > _MAX_SCIENTIFIC_EXPONENT:
            return None
        try:
            val = Fraction(compact)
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
