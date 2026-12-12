"""Round 66 P0.1: one server-side grading pipeline for every recall surface.

Every place a learner types an answer (practice cards, chat micro-checks, reading
brief gates, slide checks, recall-first drafts) goes through the same tiers:

1. ``exact``        — normalised string equality / true-false tokens
2. ``numeric``      — fraction / decimal / percent equivalence
3. ``math_verify``  — huggingface Math-Verify (LaTeX -> SymPy) equivalence
4. ``sympy``        — the in-house ``math_verifier`` symbolic + multi-point check
5. ``llm``          — only when every deterministic tier is inconclusive

Only tiers 1–4 are *deterministic*. An ``llm`` pass is recorded as pending
confirmation (never independent mastery) until a delayed, re-phrased, strictly
judged second pass agrees.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
import logging
import re
from typing import Any, Literal
import unicodedata

logger = logging.getLogger(__name__)

GradeTier = Literal[
    "exact",
    "numeric",
    "math_verify",
    "sympy",
    "option_match",
    "code_unit_test",
    "llm",
    "undetermined",
]
DETERMINISTIC_TIERS: frozenset[str] = frozenset(
    {"exact", "numeric", "math_verify", "sympy", "option_match", "code_unit_test"}
)
LLM_TIERS: frozenset[str] = frozenset({"llm", "llm_strict"})

_MAX_MATH_CHARS = 240
_MATH_VERIFY_TIMEOUT_SEC = 2.5
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_MV_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="math-verify")

_TRUE_TOKENS = {"TRUE", "T", "YES", "Y", "对", "正确", "是", "√"}
_FALSE_TOKENS = {"FALSE", "F", "NO", "N", "错", "错误", "否", "×"}
_UNAMBIGUOUS_TRUE_TOKENS = {"TRUE", "YES", "对", "正确", "是", "√"}
_UNAMBIGUOUS_FALSE_TOKENS = {"FALSE", "错", "错误", "否", "×"}
_UNICODE_SCRIPT_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉]")
_CHEM_SUBJECTS = frozenset({"j_chem", "h_chem"})


@dataclass
class GradeResult:
    correct: bool | None
    tier: str
    feedback: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def deterministic(self) -> bool:
        return self.tier in DETERMINISTIC_TIERS and self.correct is not None

    @property
    def needs_confirmation(self) -> bool:
        """An LLM-only pass is evidence-in-waiting, not mastery (R66 Q1)."""
        return self.correct is True and self.tier in LLM_TIERS


def _fold(text: str, *, preserve_case: bool = False, preserve_scripts: bool = False) -> str:
    raw = text or ""
    if preserve_scripts or _UNICODE_SCRIPT_RE.search(raw):
        value = raw.strip()
    else:
        value = unicodedata.normalize("NFKC", raw).strip()
    for prefix, suffix in (("$$", "$$"), ("$", "$"), ("\\(", "\\)"), ("\\[", "\\]")):
        if value.startswith(prefix) and value.endswith(suffix) and len(value) >= len(prefix) + len(suffix):
            value = value[len(prefix) : len(value) - len(suffix)].strip()
            break
    value = re.sub(r"\\(?:(?:left|right|displaystyle|quad|qquad)(?![A-Za-z])|[,;!])", "", value)
    value = value.rstrip("。.，,；;").strip()
    if not preserve_case and _is_plain_words(value):
        return " ".join(value.casefold().split())
    # Formula symbols are case-sensitive. Keep spaces between names so, for
    # example, the LaTeX token `\cos x` does not become `\cosx`.
    value = " ".join(value.split())
    return re.sub(r"(?<![\w]) | (?![\w])", "", value)


_MATH_SIGNAL_RE = re.compile(r"[0-9=+\-*/^\\(){}\[\]<>|]")
_PLAIN_WORDS_RE = re.compile(r"^[A-Za-z][A-Za-z\s'-]{3,}$")


def _is_plain_words(text: str) -> bool:
    """'continuity' must not be parsed as c*o*n*t*i*n*u*i*t*y."""
    stripped = (text or "").strip()
    if not _PLAIN_WORDS_RE.fullmatch(stripped):
        return False
    # Chemical formulas like NaOH / NaCl / AgCl have internal uppercase or parse as species.
    if re.search(r"[A-Za-z][A-Z]", stripped):
        return False
    if " " not in stripped:
        try:
            from .stem_verifiers.chemistry import parse_species

            if parse_species(stripped) is not None:
                return False
        except Exception:  # noqa: BLE001
            pass
    return True


def _is_chemical_equation_syntax(s: str, subject_id: str = "") -> bool:
    """Tiered strong-gated chemical equation detector (j_chem §0.3/§5.2.0, zero physics hijacking)."""
    raw = (s or "").strip()
    if not raw:
        return False
    sid = (subject_id or "").strip()
    if sid and sid not in _CHEM_SUBJECTS:
        return False

    from .stem_verifiers.chemistry import balance_chemical_equation, parse_chemical_equation

    parsed = parse_chemical_equation(raw)
    if parsed is None:
        return False
    lhs, rhs = parsed

    # Tier A: unambiguous chemical-only operators or conditioned double-equals
    if re.search(
        r"\\(?:xlongequal|stackrel|xrightleftharpoons|rightleftharpoons|uparrow|downarrow)|[⇌⇄↑↓]|==[^=\n]+==",
        raw,
    ):
        return True
    if sid in _CHEM_SUBJECTS and (len(lhs) >= 2 or len(rhs) >= 2 or lhs[0][1] != rhs[0][1]):
        return True

    # Tier B: general arrows (->, -->, →, \rightarrow, ...) and bare '='
    if re.search(r"(?<=[A-Za-z\)\]])(?:_\s*\{\s*1\s*\}|_1|₁|1)(?![0-9₀-₉])", raw):
        return False
    if re.search(r"[A-Z]_[0-9]+[A-Z]_[0-9]+", raw):
        return False

    lhs_elements = {el for sp in lhs for el in sp[2]}
    rhs_elements = {el for sp in rhs for el in sp[2]}
    if not lhs_elements or lhs_elements != rhs_elements:
        return False

    has_poly_or_ion = any(len(sp[2]) >= 2 or sp[3] != 0 for sp in (lhs + rhs))
    valid_allotrope = (
        len(lhs_elements) == 1
        and lhs_elements <= {"O", "P", "S", "C"}
        and {sp[1] for sp in lhs} != {sp[1] for sp in rhs}
        and balance_chemical_equation(lhs, rhs) is not None
    )
    if not (has_poly_or_ion or valid_allotrope):
        return False

    has_arrow = bool(
        re.search(r"-->|->|→|\\(?:rightarrow|longrightarrow|xrightarrow)", raw)
    )
    if not has_arrow:
        if not (len(lhs) >= 2 or len(rhs) >= 2):
            return False
        has_two_letter_el = any(len(el) == 2 for sp in (lhs + rhs) for el in sp[2])
        has_chem_syntax = bool(re.search(r"[()\[\]*·•]|\\cdot", raw))
        if balance_chemical_equation(lhs, rhs) is None and not has_chem_syntax and not has_two_letter_el:
            return False
    return True


def _is_bare_chem_species_pair(exp_raw: str, act_raw: str) -> bool:
    """Detect bare chemical species/formulas (CO/Co, NO/ON, Cu/uC, NaOH/naoh) that SymPy must not multiply."""
    from .stem_verifiers.chemistry import parse_species

    e = (exp_raw or "").strip()
    a = (act_raw or "").strip()
    if not e or not a:
        return False
    if not (re.fullmatch(r"[A-Za-z0-9()]+(?:\^?\{?\d*[+-]\}?)?", e) and re.fullmatch(r"[A-Za-z0-9()]+(?:\^?\{?\d*[+-]\}?)?", a)):
        return False
    if len(e) == 1 and len(a) == 1:
        return False
    if not (re.search(r"[A-Z]", e) or re.search(r"[A-Z]", a)):
        return False
    return parse_species(e) is not None or parse_species(a) is not None


def _is_chem_context(
    expected: str,
    answer: str = "",
    *,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    question: str = "",
) -> bool:
    sid = (subject_id or "").strip()
    vp = (verifier_plugin or "").strip()
    ck = (checker or "").strip()
    if sid in _CHEM_SUBJECTS or vp == "chemistry" or ck.startswith("chemistry.") or "jchem" in ck:
        return True
    if sid and sid not in _CHEM_SUBJECTS:
        return False
    if _is_chemical_equation_syntax(expected, sid) or _is_chemical_equation_syntax(answer, sid):
        return True
    if _is_bare_chem_species_pair(expected, answer):
        return True
    return False


def _is_mathy(text: str) -> bool:
    raw = (text or "").strip()
    if not raw or len(raw) > _MAX_MATH_CHARS or _CJK_RE.search(raw) or _is_plain_words(raw):
        return False
    return bool(_MATH_SIGNAL_RE.search(raw)) or len(raw) <= 3


def _wrap_latex(text: str) -> str:
    raw = (text or "").strip()
    if raw.startswith("$") or raw.startswith("\\(") or raw.startswith("\\["):
        return raw
    return f"${raw}$"


def _math_verify_sync(expected: str, answer: str) -> bool | None:
    try:
        from math_verify import parse, verify
        from math_verify.parser import ExprExtractionConfig, LatexExtractionConfig
    except Exception:  # noqa: BLE001 - optional dependency
        return None

    cfg = [LatexExtractionConfig(), ExprExtractionConfig()]
    # Windows: Math-Verify's default timeout spawns processes and silently
    # returns False everywhere. Disable it and bound the call with a thread.
    gold = parse(_wrap_latex(expected), extraction_config=cfg, parsing_timeout=None)
    pred = parse(_wrap_latex(answer), extraction_config=cfg, parsing_timeout=None)
    if not gold or not pred:
        return None
    return bool(verify(gold, pred, timeout_seconds=None))


def math_verify_equivalent(expected: str, answer: str) -> bool | None:
    if not (_is_mathy(expected) and _is_mathy(answer)):
        return None
    # Math-Verify's LaTeX conversion folds symbols to lowercase. Let the
    # case-sensitive symbolic verifier handle expressions that contain capitals.
    if re.search(r"[A-Z]", expected) or re.search(r"[A-Z]", answer):
        return None
    future = _MV_POOL.submit(_math_verify_sync, expected, answer)
    try:
        return future.result(timeout=_MATH_VERIFY_TIMEOUT_SEC)
    except FutureTimeout:
        logger.warning("math-verify timed out; falling back to in-house verifier")
        return None
    except Exception as exc:  # noqa: BLE001
        logger.debug("math-verify failed: %s", exc)
        return None


def _prepare_math_pair(expected: str, answer: str, answer_type: str) -> tuple[str, str] | GradeResult:
    """Decide which labels can be omitted before numeric or domain parsers run."""
    from .answers import invalid_numeric_literal, normalize_digit_groups
    from .math_verifier import _is_deriv_lhs, _split_math_lhs

    if any(invalid_numeric_literal(raw) for raw in (expected, answer)):
        return GradeResult(None, "undetermined", "invalid_numeric_literal")
    expected, answer = normalize_digit_groups(expected), normalize_digit_groups(answer)
    if not ("=" in expected or "=" in answer) or re.search(r"[<>!=]=|==", expected + " " + answer):
        return expected, answer

    if expected.count("=") > 1:
        # A list of roots for one variable may be answered as a set. Preserve
        # explicit variable names before the branch parser drops their labels.
        from .stem_verifiers.math_school import _split_solution_branches

        if _split_solution_branches(expected) and _split_solution_branches(answer):
            if "=" not in answer and answer_type != "equation":
                return expected, answer
            labels = r"\b([A-Za-z])(?:_(?:\{\d+\}|\d+)|\d+)?\s*="
            if set(re.findall(labels, expected)) != set(re.findall(labels, answer)):
                return GradeResult(False, "exact", "assignment_mismatch")

    exp_label, exp_value = _split_math_lhs(expected)
    ans_label, ans_value = _split_math_lhs(answer)
    if "=" in expected and "=" in answer:
        # A derivative assignment is a named value. Ordinary equations keep both sides.
        if _is_deriv_lhs(exp_label) or _is_deriv_lhs(ans_label):
            if exp_label != ans_label:
                return GradeResult(False, "exact", "assignment_mismatch")
            return exp_value, ans_value
        return expected, answer

    label = exp_label or ans_label
    declared_value = answer_type in {"numeric", "calculation", "assignment", "value", "evaluation"}
    if answer_type != "equation" and label and (_is_deriv_lhs(label) or declared_value):
        return exp_value, ans_value
    return GradeResult(False, "exact", "equation_required")


def _is_fragment(expected_folded: str, answer_folded: str) -> bool:
    """'frac' / '可导' are pieces of the reference, not an answer to it."""
    if not answer_folded or answer_folded == expected_folded:
        return False
    return answer_folded in expected_folded and len(answer_folded) <= 0.6 * len(expected_folded)


def _has_domain_boundary_syntax(
    expected: str,
    answer: str,
    question: str,
    *,
    subject_id: str = "",
) -> bool:
    """Detect physics units, chem equations, bio strands/genotypes, or matrices that must bypass `latex_to_python_expr`."""
    from .stem_verifiers.physics import parse_quantity_with_unit_meta

    for raw_val in (expected, answer):
        q_meta = parse_quantity_with_unit_meta(raw_val)
        if (
            q_meta is not None
            and q_meta.get("has_unit")
            and q_meta.get("unit_family") not in {"percent", "dimensionless", ""}
        ):
            return True
    if _is_chemical_equation_syntax(expected, subject_id) or _is_chemical_equation_syntax(answer, subject_id):
        return True
    combined = f"{expected} {answer}"
    if (
        "[[" in combined
        or re.search(r"\\begin\{(?:[bpvV]?matrix|smallmatrix)\}", combined)
        or re.search(r"(?:(?<![a-zA-Z])[A-Z](?:_[0-9]+)?|\)[ ]*)\s*\^\s*\{?(?:-1|[Tt])\}?(?!\s*\()", combined)
    ):
        return True
    if _UNICODE_SCRIPT_RE.search(combined):
        return True
    if re.search(r"[35]['′]\s*[-–→]?\s*[AUCGTaucgt]{3,}", combined):
        return True
    q_low = (question or "").casefold()
    if any(
        k in q_low
        for k in (
            "因式分解", "分解因式", "自交", "自由交配", "致死", "哈迪", "半保留", "并联", "内阻",
            "化学方程式", "离子方程式", "化合价", "质量守恒", "溶解度", "溶质质量分数", "复分解",
        )
    ):
        return True
    return False


def _needs_fallback_stem_dispatch(expected: str, answer: str, subject_id: str, verifier_plugin: str, checker: str) -> bool:
    if subject_id or verifier_plugin or checker:
        return True
    combined = f"{expected} {answer}"
    # Intervals, sets, empty set, inequalities, ratios, or explicit multi-root branches (`±`, `或`, `和`, `、`, `x=1, x=-1`, `{1, -1}`)
    if any(
        tok in combined
        for tok in (
            "∅", "\\varnothing", "\\emptyset", "空集", "\\pm", "±",
            ";", "；", "、", "或", "和", "与", "及", "且", "&",
            "<", ">", "≤", "≥", "\\le", "\\ge", "\\leqslant", "\\geqslant",
            "大于", "小于", "不大于", "不小于",
        )
    ):
        return True
    if re.search(r"\b(?:or|and)\b", combined, re.I):
        return True
    if re.search(r"^[\(\[].*,.*[\)\]]$", expected.strip()) or re.search(r"^[\(\[].*,.*[\)\]]$", answer.strip()):
        return True
    if "{" in combined and "}" in combined and "," in combined:
        return True
    if re.fullmatch(r"\d+(?::\d+)+", expected.strip()) and re.fullmatch(r"\d+(?::\d+)+", answer.strip()):
        return True
    # Only dispatch comma-separated branches when expected itself has branches or an equation/variable appears
    if ("," in expected or "，" in expected) and ("," in answer or "，" in answer):
        return True
    if ("=" in combined or re.search(r"[A-Za-z]", combined)) and ("," in combined or "，" in combined):
        return True
    return False


def _stem_res_to_grade(stem_res: Any) -> GradeResult:
    return GradeResult(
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


def grade_deterministic(
    expected: str,
    answer: str,
    *,
    question: str = "",
    language: str = "zh",
    allow_sympy: bool = True,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
) -> GradeResult:
    """Deterministic tiers only. ``correct=None`` means 'cannot decide without a model'."""
    from .answers import _parse_numeric_equivalent
    from .code_sandbox import (
        build_pyodide_grading_harness,
        grade_python_code,
        looks_like_python_code_task,
    )
    from .math_verifier import _has_oversized_sci_exp, check_symbolic_equivalence
    from .stem_verifiers.chemistry import parse_species

    exp_raw = (expected or "").strip()
    act_raw = (answer or "").strip()
    if not act_raw:
        return GradeResult(False, "exact", "empty_answer")
    if not exp_raw:
        return GradeResult(None, "undetermined", "missing_reference")

    if looks_like_python_code_task(exp_raw, act_raw, question=question):
        code_res = grade_python_code(exp_raw, act_raw, question=question, language=language)
        if code_res is not None:
            return code_res
        # WP-C2: On Windows/macOS without Linux bwrap, provide an AST-audited deterministic
        # harness for execution inside the browser's opaque-origin Pyodide WASM iframe.
        harness = build_pyodide_grading_harness(exp_raw, act_raw, question=question)
        if harness is not None:
            return GradeResult(
                None,
                "undetermined",
                "client_pyodide_required",
                details={"pyodide_harness": harness},
            )
        return GradeResult(None, "undetermined", "code_check_unavailable")

    is_chem = _is_chem_context(
        exp_raw,
        act_raw,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        question=question,
    )
    has_scripts = bool(_UNICODE_SCRIPT_RE.search(exp_raw) or _UNICODE_SCRIPT_RE.search(act_raw))
    if not subject_id and not verifier_plugin and not checker and (
        has_scripts or re.search(r"[A-Z][a-z]?_\{?\d", exp_raw + " " + act_raw)
    ):
        # Without subject metadata, compare explicit chemical notation before a
        # mathematical parser can reinterpret a subscript as an identifier.
        expected_species, actual_species = parse_species(exp_raw), parse_species(act_raw)
        if expected_species is not None and actual_species is not None:
            matched = expected_species == actual_species
            return GradeResult(matched, "exact", "species_match" if matched else "chemistry_mismatch")
    preserve_case = is_chem or _is_bare_chem_species_pair(exp_raw, act_raw)
    preserve_scripts = is_chem or has_scripts

    if not is_chem:
        pair = _prepare_math_pair(exp_raw, act_raw, answer_type)
        if isinstance(pair, GradeResult):
            return pair
        exp_raw, act_raw = pair

    act_f = _fold(act_raw, preserve_case=preserve_case, preserve_scripts=preserve_scripts)
    exp_f = _fold(exp_raw, preserve_case=preserve_case, preserve_scripts=preserve_scripts)
    if exp_f and exp_f == act_f:
        return GradeResult(True, "exact")

    if not is_chem and answer_type != "equation":
        exp_bool, act_bool = exp_f.upper(), act_f.upper()
        true_set = _TRUE_TOKENS if answer_type == "true_false" else _UNAMBIGUOUS_TRUE_TOKENS
        false_set = _FALSE_TOKENS if answer_type == "true_false" else _UNAMBIGUOUS_FALSE_TOKENS
        if exp_bool in (true_set | false_set) and act_bool in (true_set | false_set):
            return GradeResult((exp_bool in true_set) == (act_bool in true_set), "exact")

    # Domain-boundary dispatch BEFORE `_split_math_lhs`, `_parse_numeric_equivalent`,
    # `_is_fragment`, and `if not allow_sympy:` so chemistry/physics/bio/checker items
    # are never mangled or starved.
    has_domain_syntax = _has_domain_boundary_syntax(exp_raw, act_raw, question, subject_id=subject_id)
    has_chem_structured = is_chem and (
        bool(checker)
        or bool(distractor_misconceptions)
        or has_domain_syntax
        or _is_bare_chem_species_pair(exp_raw, act_raw)
        or parse_species(exp_raw) is not None
        or _parse_numeric_equivalent(exp_raw) is not None
    )
    should_dispatch_pre = False
    if subject_id or verifier_plugin or checker or has_domain_syntax or distractor_misconceptions:
        if allow_sympy:
            should_dispatch_pre = True
        elif (
            checker
            or distractor_misconceptions
            or has_domain_syntax
            or has_chem_structured
            or verifier_plugin in {"physics", "biology"}
            or subject_id in {"j_phys", "h_phys", "h_bio"}
        ):
            should_dispatch_pre = True

    if should_dispatch_pre:
        from .stem_verifiers import dispatch_stem_answer

        stem_res = dispatch_stem_answer(
            exp_raw,
            act_raw,
            question=question,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
            allow_sympy=allow_sympy,
        )
        if stem_res is not None and stem_res.passed is not None:
            return _stem_res_to_grade(stem_res)

    exp_num, act_num = _parse_numeric_equivalent(exp_raw), _parse_numeric_equivalent(act_raw)
    if exp_num is not None and act_num is not None:
        return GradeResult(exp_num == act_num, "numeric")

    # Wording fragments are not mathematical counterexamples. An expression
    # such as x can be the complete simplification of a longer reference.
    wording = _is_plain_words(exp_raw) or _is_plain_words(act_raw) or _CJK_RE.search(exp_f + act_f)
    if not is_chem and wording and _is_fragment(exp_f, act_f):
        return GradeResult(False, "exact", "fragment_of_reference")

    if not allow_sympy:
        return GradeResult(None, "undetermined")

    # Never interpret chemical formulas as scalar multiplication.
    if is_chem or _is_bare_chem_species_pair(exp_raw, act_raw):
        return GradeResult(False, "exact", "chemistry_mismatch")

    if _is_plain_words(exp_raw) or _is_plain_words(act_raw):
        return GradeResult(None, "undetermined")

    # Math-Verify may extract just one side of a relation. Compare the whole
    # equation (including the variables and domain) with our relation parser.
    relation = "=" in exp_raw or "=" in act_raw
    sym, reason = check_symbolic_equivalence(act_raw, exp_raw, strip_lhs=False)
    if sym is not None:
        return GradeResult(sym, "sympy", reason)
    if not relation and not _has_oversized_sci_exp(exp_raw + " " + act_raw):
        mv = math_verify_equivalent(exp_raw, act_raw)
        if mv is not None:
            return GradeResult(mv, "math_verify")

    # Fallback domain verifier for intervals/sets/multi-root branches skipped by math_verifier
    if _needs_fallback_stem_dispatch(exp_raw, act_raw, subject_id, verifier_plugin, checker):
        from .stem_verifiers import dispatch_stem_answer

        stem_fb = dispatch_stem_answer(
            exp_raw,
            act_raw,
            question=question,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
            language=language,
            distractor_misconceptions=distractor_misconceptions,
            answer_type=answer_type,
            problem_context=problem_context,
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
            allow_sympy=allow_sympy,
        )
        if stem_fb is not None and stem_fb.passed is not None:
            return _stem_res_to_grade(stem_fb)
    return GradeResult(None, "undetermined")


_STRICT_JUDGE_ZH = (
    "你是极其严格的学科阅卷官，这是一次延迟后的独立复核。只有当学生作答在数学上等价、"
    "或完整准确地表达了参考答案的核心机制（不缺关键条件、不颠倒因果、不偷换概念）时才判通过；"
    "模糊、部分正确、只复述关键词都判不通过。"
    '严格只输出 JSON：{"passed":true或false,"feedback":"1句话点评"}'
)
_STRICT_JUDGE_EN = (
    "You are a strict examiner performing a delayed independent re-check. Pass ONLY if the answer is "
    "mathematically equivalent or states the reference's core mechanism completely (no missing conditions, "
    "no reversed causality). Vague, partial, or keyword-only answers fail. "
    'Return ONLY JSON: {"passed":true/false,"feedback":"one sentence"}'
)
_JUDGE_ZH = (
    "你是严谨的学科阅卷导师。判断学生的填空/一句话回答在数学等价性或核心因果机制上是否正确。"
    '严格只输出 JSON：{"passed":true或false,"feedback":"1句话精准点评（指出对在哪或漏了哪个关键条件）"}'
)
_JUDGE_EN = (
    "Grade whether the learner's short answer is mathematically or causally accurate. "
    'Return ONLY JSON: {"passed":true/false,"feedback":"1 concise sentence"}'
)


async def grade_recall(
    *,
    expected: str,
    answer: str,
    question: str = "",
    key_concepts: list[str] | None = None,
    allow_llm: bool = True,
    strict: bool = False,
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
) -> GradeResult:
    det = await asyncio.to_thread(
        grade_deterministic,
        expected,
        answer,
        question=question,
        language=language,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        distractor_misconceptions=distractor_misconceptions,
        answer_type=answer_type,
        problem_context=problem_context,
        quantity_kind=quantity_kind,
        enforce_target_unit=enforce_target_unit,
        unit_suffix=unit_suffix,
    )
    if det.correct is not None or not allow_llm:
        return det
    if len((answer or "").strip()) < 2:
        return GradeResult(False, "exact", "too_short")

    from .closed_loop_engine import _call_llm_json

    zh = (language or "zh").lower().startswith("zh")
    sys_p = (_STRICT_JUDGE_ZH if zh else _STRICT_JUDGE_EN) if strict else (_JUDGE_ZH if zh else _JUDGE_EN)
    usr_p = (
        f"题目：{question}\n参考标准答案：{expected}\n"
        f"关键得分要素：{', '.join(key_concepts or [])}\n学生作答：{answer}"
    )
    data = await _call_llm_json(sys_p, usr_p, timeout_sec=12.0)
    if isinstance(data, dict) and isinstance(data.get("passed"), bool):
        return GradeResult(
            bool(data["passed"]),
            "llm_strict" if strict else "llm",
            str(data.get("feedback") or "").strip(),
        )
    return GradeResult(None, "undetermined", "llm_unavailable")


def match_draft_to_options(
    draft: str,
    options: dict[str, str],
    correct_keys: set[str],
    *,
    question: str = "",
    language: str = "zh",
    allow_sympy: bool = True,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any]:
    """Recall-first draft vs hidden options — deterministic only, never an LLM (R66 Q4)."""
    text = (draft or "").strip()
    if len(text) < 1 or not options:
        return {"verdict": "undetermined", "matched_key": None}
    matches: list[str] = []
    for key, opt in options.items():
        opt_text = str(opt or "").strip()
        if not opt_text:
            continue
        res = grade_deterministic(
            opt_text,
            text,
            question=question,
            language=language,
            allow_sympy=allow_sympy,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )
        if res.correct is True:
            matches.append(str(key).upper())
    if len(matches) != 1:
        return {"verdict": "undetermined", "matched_key": None}
    key = matches[0]
    return {
        "verdict": "correct" if key in {k.upper() for k in correct_keys} else "distractor",
        "matched_key": key,
    }


_QUIZ_CHOICE_QTYPES = frozenset(
    {"single_choice", "multiple_choice", "multi_choice", "choice", "mcq", "true_false"}
)
_QUIZ_CHOICE_LETTER_SPLIT_RE = re.compile(
    r"[\s,，;；、/|&]+|\band\b|\bor\b|和|与|及|或", re.IGNORECASE
)
_QUIZ_BOOL_TRUE_SET = frozenset({"true", "t", "yes", "y", "正确", "对", "√", "✓"})
_QUIZ_BOOL_FALSE_SET = frozenset({"false", "f", "no", "n", "错误", "错", "×", "✗"})
_QUIZ_UNAMBIGUOUS_BOOL_TRUE = frozenset({"true", "yes", "正确", "对", "√", "✓"})
_QUIZ_UNAMBIGUOUS_BOOL_FALSE = frozenset({"false", "错误", "错", "×", "✗"})


def extract_quiz_choice_set(raw: str, options: dict | None) -> set[str] | None:
    text = (raw or "").strip()
    if not text:
        return None
    valid_keys = {
        str(k).strip().upper()
        for k in (options.keys() if isinstance(options, dict) else ())
        if str(k).strip()
    }
    # 1. Option keys FIRST (prevents {A:"B", B:"C", C:"N", D:"O"} input "B" hitting A!)
    cleaned = re.sub(
        r"^(?:选项|选|答案|choice|option|answer)\s*[:：=]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip(" .。()（）")
    if re.fullmatch(r"[A-Ha-h]{1,6}", cleaned):
        letters = set(cleaned.upper())
        if not valid_keys or letters.issubset(valid_keys):
            return letters
    parts = [
        p.strip(" .。()（）").upper()
        for p in _QUIZ_CHOICE_LETTER_SPLIT_RE.split(cleaned)
        if p.strip(" .。()（）")
    ]
    if parts and all(re.fullmatch(r"[A-H]", p) for p in parts):
        letters = set(parts)
        if not valid_keys or letters.issubset(valid_keys):
            return letters

    # 2. Option values: exact case-sensitive match FIRST, then safe case-insensitive fallback
    if isinstance(options, dict):
        exact_hits = [
            str(k).strip().upper()
            for k, v in options.items()
            if isinstance(v, str) and v.strip() and v.strip() == text
        ]
        if len(exact_hits) == 1:
            return {exact_hits[0]}

        from .stem_verifiers.chemistry import parse_species

        opt_vals = [str(v).strip() for v in options.values() if isinstance(v, str) and v.strip()]
        has_casefold_collision = len({v.casefold() for v in opt_vals}) < len(opt_vals)
        has_chem_species = any(
            _UNICODE_SCRIPT_RE.search(v)
            or (
                bool(re.search(r"[A-Z]", v))
                and bool(re.fullmatch(r"[A-Za-z0-9()]+(?:\^?\{?\d*[+-]\}?)?", v))
                and parse_species(v) is not None
            )
            for v in opt_vals
        )
        if not has_casefold_collision and not has_chem_species:
            norm_text = text.casefold()
            fold_hits = [
                str(k).strip().upper()
                for k, v in options.items()
                if isinstance(v, str) and v.strip() and v.strip().casefold() == norm_text
            ]
            if len(fold_hits) == 1:
                return {fold_hits[0]}
    return None


def evaluate_deterministic_quiz_grade(
    *,
    question_type: str,
    options: dict | None,
    correct_answer: str,
    user_answer: str,
    has_image: bool = False,
    question: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any] | None:
    """Deterministic pre-grading (choice / boolean / SymPy / 10-subject STEM verifiers, WP-11).

    Returns ``None`` when the answer requires semantic/prose/visual LLM grading.
    Otherwise returns a structured verdict dict that locks mathematical/choice
    correctness before prose explanation is streamed.
    """
    if has_image:
        return None
    expected = (correct_answer or "").strip()
    submitted = (user_answer or "").strip()
    if not expected or not submitted:
        return None

    qtype = (question_type or "").strip().lower()
    is_chem = _is_chem_context(
        expected,
        submitted,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        question=question,
    )

    # 1. Boolean / True-False normalization (isolated from chemical formulas NO/N/F)
    if not is_chem:
        exp_low = expected.casefold().strip(" .。")
        sub_low = submitted.casefold().strip(" .。")
        t_set = _QUIZ_BOOL_TRUE_SET if qtype == "true_false" else _QUIZ_UNAMBIGUOUS_BOOL_TRUE
        f_set = _QUIZ_BOOL_FALSE_SET if qtype == "true_false" else _QUIZ_UNAMBIGUOUS_BOOL_FALSE
        if exp_low in (t_set | f_set) and sub_low in (t_set | f_set):
            exp_bool = exp_low in t_set
            sub_bool = sub_low in t_set
            return {
                "verdict": "correct" if exp_bool == sub_bool else "incorrect",
                "category": "none" if exp_bool == sub_bool else "condition_missing",
                "method": "deterministic_boolean",
                "detail": "exact_boolean_match" if exp_bool == sub_bool else "boolean_mismatch",
            }

    # 2. Single / Multi Choice normalization
    if qtype in _QUIZ_CHOICE_QTYPES or (isinstance(options, dict) and options):
        exp_set = extract_quiz_choice_set(expected, options)
        sub_set = extract_quiz_choice_set(submitted, options)
        if exp_set and sub_set:
            if sub_set == exp_set:
                return {
                    "verdict": "correct",
                    "category": "none",
                    "method": "deterministic_choice",
                    "detail": "exact_choice_match",
                }
            if len(exp_set) > 1 and sub_set.issubset(exp_set):
                return {
                    "verdict": "partial",
                    "category": "condition_missing",
                    "method": "deterministic_choice",
                    "detail": "missing_choice_options",
                }
            return {
                "verdict": "incorrect",
                "category": "condition_missing",
                "method": "deterministic_choice",
                "detail": "wrong_choice_option",
            }

    if not is_chem:
        pair = _prepare_math_pair(expected, submitted, qtype)
        if isinstance(pair, GradeResult):
            if pair.correct is None:
                return None
            return {
                "verdict": "incorrect",
                "category": "condition_missing",
                "method": "deterministic_sympy",
                "detail": pair.feedback,
            }
        expected, submitted = pair

    # 3. Domain-boundary STEM verifiers (units, chem balancing, bio fractions/strands, m x n matrices)
    if (
        subject_id
        or verifier_plugin
        or checker
        or _has_domain_boundary_syntax(expected, submitted, question, subject_id=subject_id)
    ):
        from .stem_verifiers import dispatch_stem_answer

        stem_res = dispatch_stem_answer(
            expected,
            submitted,
            question=question,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )
        if stem_res is not None and stem_res.passed is not None:
            return {
                "verdict": "correct" if stem_res.passed else "incorrect",
                "category": "none" if stem_res.passed else "calculation_error",
                "method": "deterministic_sympy",
                "detail": stem_res.misconception_code or stem_res.tier,
                "misconception_code": stem_res.misconception_code,
            }

    # Boundary A: never pass chemical expressions/species to generic SymPy
    if is_chem or _is_bare_chem_species_pair(expected, submitted):
        return {
            "verdict": "correct" if expected == submitted else "incorrect",
            "category": "none" if expected == submitted else "calculation_error",
            "method": "deterministic_chemistry",
            "detail": "exact_chemistry_match" if expected == submitted else "chemistry_mismatch",
        }

    # 4. Deterministic SymPy & AST numeric/symbolic equivalence
    try:
        from .math_verifier import check_symbolic_equivalence

        sym_verdict, sym_reason = check_symbolic_equivalence(submitted, expected, strip_lhs=False)
    except Exception:  # noqa: BLE001
        sym_verdict, sym_reason = None, ""

    if sym_verdict is True:
        return {
            "verdict": "correct",
            "category": "none",
            "method": "deterministic_sympy",
            "detail": sym_reason or "exact_symbolic",
        }
    if sym_verdict is False:
        if sym_reason == "constant_offset":
            return {
                "verdict": "partial",
                "category": "condition_missing",
                "method": "deterministic_sympy",
                "detail": "constant_offset",
            }
        return {
            "verdict": "incorrect",
            "category": "calculation_error",
            "method": "deterministic_sympy",
            "detail": sym_reason or "symbolic_mismatch",
        }

    # 5. Fallback domain STEM verifier (intervals, sets, branches)
    if _needs_fallback_stem_dispatch(expected, submitted, subject_id, verifier_plugin, checker):
        from .stem_verifiers import dispatch_stem_answer

        stem_fb = dispatch_stem_answer(
            expected,
            submitted,
            question=question,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )
        if stem_fb is not None and stem_fb.passed is not None:
            return {
                "verdict": "correct" if stem_fb.passed else "incorrect",
                "category": "none" if stem_fb.passed else "calculation_error",
                "method": "deterministic_sympy",
                "detail": stem_fb.misconception_code or stem_fb.tier,
                "misconception_code": stem_fb.misconception_code,
            }
    return None
