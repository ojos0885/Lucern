"""Round 67 P1.1 (Q4 / F3b): ProcessBench Step-K Derivation & Scratchpad Verifier.

Pinpoints the *earliest* broken step ``k`` in a multi-step mathematical derivation,
proof, or scratchpad chain while:
1. Marking steps ``1 .. k-1`` as ``"valid"`` (green check).
2. Marking step ``k`` as ``"error"`` with a 1-sentence Socratic prompt targeting the
   exact transition ``(k-1) -> k``.
3. Marking downstream steps ``k+1 .. N`` as ``"unverified"`` WITHOUT spoiling steps
   ``k+1 .. N`` or the final answer!

Uses deterministic SymPy root-preservation, differential ``du`` checks, and symbolic
equivalence BEFORE falling back to ProcessBench LLM JSON verification on prose steps.
"""

from __future__ import annotations

import ast
import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
import re
from typing import Any

from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage

from .math_verifier import (
    _ast_eval_const,
    _ast_to_sympy,
    _split_math_lhs,
    check_symbolic_equivalence,
    latex_to_python_expr,
)

logger = logging.getLogger(__name__)

_STEP_PREFIX_RE = re.compile(
    r"^\s*(?:(?:step|步骤|第)\s*\d+\s*[步:：.)）\-]*|\(\d+\)(?=\s)|\d+[.)）](?=\s)|\d+[、:：]|[-*](?=\s)|•)\s*",
    re.IGNORECASE,
)
MAX_DERIVATION_STEPS = 16
_ARROW_SPLIT_RE = re.compile(r"\s*(?:\\Rightarrow|\\rightarrow|==>|<=>|=>|⟹|⇒|->|→)\s*")
_UNEVALUATED_CALCULUS_RE = re.compile(r"(?:\\int|∫|\\lim|\blim\b|\\sum|∑|\\frac\{d\}\{d[a-zA-Z]\})", re.IGNORECASE)
_SUB_DU_RE = re.compile(
    r"u\s*=\s*([^,，;；\n]+?)\s*[,，;；\s]+(?:则\s*|所以\s*|可得\s*|so\s*|then\s*)?du\s*=\s*([^,，;；\n]+?)\s*d([a-zA-Z])\b",
    re.IGNORECASE,
)
_INDEF_INTEGRAL_STEP_RE = re.compile(
    r"(?:\\int|∫)\s*(.+?)\s*d\s*([a-zA-Z])\s*=\s*(.+)$",
    re.IGNORECASE,
)
_DEF_INTEGRAL_STEP_RE = re.compile(
    r"(?:\\int|∫)\s*_(?:\{([^}]+)\}|([A-Za-z0-9\-+\\.]+))\s*\^(?:\{([^}]+)\}|([A-Za-z0-9\-+\\.]+))\s*(.+?)\s*d\s*([a-zA-Z])\s*=\s*(.+)$",
    re.IGNORECASE,
)
_LIMIT_STEP_RE = re.compile(
    r"(?:\\lim|\blim)\s*_\{([a-zA-Z])\s*(?:\\to|->|→)\s*([^}]+)\}\s*(.+?)\s*=\s*(.+)$",
    re.IGNORECASE,
)
_INEQ_RE = re.compile(r"(?:<=|>=|\\leq|\\geq|\\le|\\ge|≤|≥|<|>)")
_PROSE_LEAD_WORDS_RE = re.compile(
    r"^(?:(?:solve|find|compute|evaluate|simplify|expand|factor|differentiate|integrate|"
    r"calculate|determine|for|the|equation|inequality|expression|given|where|with|if|let)\b\s*)+",
    re.IGNORECASE,
)
_TRAILING_CONST_RE = re.compile(r"(?:\+\s*[CcKk]\b|\-\s*[CcKk]\b)\s*$")
_MATH_SPANS_RE = re.compile(r"\$\$(.+?)\$\$|\$([^$]+)\$", re.DOTALL)


def _with_confidence(verdicts: list[dict[str, Any]], *, default_conf: float) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in verdicts:
        st = str(item.get("status") or "unverified")
        conf = float(item["confidence"]) if "confidence" in item else (0.0 if st == "unverified" else default_conf)
        out.append({**item, "confidence": round(max(0.0, min(1.0, conf)), 3)})
    return out


def _extract_math_from_mixed_prose(raw: str) -> str:
    """Extract mathematical formula content out of mixed Chinese/English prose steps."""
    s = _STEP_PREFIX_RE.sub("", (raw or "").strip()).strip()
    if not s:
        return ""
    # Strip parenthetical Chinese commentary like `（移项变号）` or `(合并同类项)`
    s = re.sub(r"（[^）]*[\u4e00-\u9fff][^）]*）", "", s)
    s = re.sub(r"\([^)]*[\u4e00-\u9fff][^)]*\)", "", s)

    # If the step has CJK text around explicit `$...$` / `$$...$$` math spans, lift the math spans.
    if re.search(r"[\u4e00-\u9fff]", s) and "$" in s:
        spans = [(m.group(1) or m.group(2) or "").strip() for m in _MATH_SPANS_RE.finditer(s)]
        spans = [sp_txt for sp_txt in spans if sp_txt]
        if spans:
            eq_spans = [sp_txt for sp_txt in spans if "=" in sp_txt or _INEQ_RE.search(sp_txt)]
            if len(spans) == 2 and re.search(r"\bu\s*=", spans[0]) and re.search(r"\bdu\s*=", spans[1]):
                s = f"{spans[0]}, {spans[1]}"
            elif eq_spans:
                s = eq_spans[-1]
            else:
                s = spans[-1]

    s = re.sub(
        r"^(?:由题意得?|移项得?|化简得?|合并同类项得?|两边[^，,：:]*[，,：:]\s*|代入[^，,：:]*[，,：:]\s*|"
        r"令|设|解得|可得|求得|所以|因此|故|得|即|therefore|thus|hence|so|then)\s*",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = s.strip("。.；;，, ")
    # If CJK prose still surrounds an ASCII/LaTeX equation or expression, extract the math core.
    if re.search(r"[\u4e00-\u9fff]", s):
        s_nodollar = s.replace("$", " ")
        # Prefer extracting a full equation or inequality segment free of CJK characters
        math_segs = [
            seg.strip(" ：:,，;；。")
            for seg in re.split(r"[\u4e00-\u9fff]+", s_nodollar)
            if seg.strip(" ：:,，;；。")
        ]
        eq_segs = [
            seg
            for seg in math_segs
            if ("=" in seg or _INEQ_RE.search(seg)) and re.search(r"[0-9a-zA-Z]", seg)
        ]
        if eq_segs:
            s = eq_segs[-1]
        else:
            expr_segs = [
                seg
                for seg in math_segs
                if re.search(r"[+\-*/^\\]|(?:\d+[a-zA-Z])|(?:[a-zA-Z]\^\d)", seg)
            ]
            if expr_segs:
                s = expr_segs[-1]

    if s.count("$") == 2 and s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    else:
        s = s.replace("$", " ")
    s = re.sub(r"\\(?:quad|qquad|[,;!])\s*", " ", s)
    return s.strip()


def _strip_prose_around_math(step_raw: str) -> str:
    """Clean step numbering and light CJK/English connector prefixes around math."""
    return _extract_math_from_mixed_prose(step_raw)


def split_derivation_steps(steps_text: str) -> list[str]:
    """Keep explicit line numbers and expose every step, including overflow, to callers."""
    from deeptutor.utils.latex.macros import expand_macros

    raw = re.sub(r"\\(?:label|tag)\*?\{[^{}]*\}|\\(?:nonumber|notag)\b", "", steps_text or "")
    # Unwrap outer `$$...$$` / `\[...\]` around aligned derivation blocks before splitting lines
    raw = re.sub(
        r"(?:\$\$|\\\[)\s*(\\begin\{(?:aligned|align|eqnarray|gathered)\*?\}[\s\S]*?\\end\{(?:aligned|align|eqnarray|gathered)\*?\})\s*(?:\$\$|\\\])",
        r"\1",
        raw,
    )
    raw = re.sub(
        r"\\begin\{(aligned|align|eqnarray|gathered)\*?\}(.*?)\\end\{\1\*?\}",
        lambda m: m[2].replace("&", "").replace(r"\\", "\n"),
        raw,
        flags=re.S,
    )
    # Split standalone LaTeX `\\` linebreaks outside matrix/cases environments (common in VLM transcripts)
    if r"\\" in raw and not re.search(r"\\begin\{(?:[pbvBV]?matrix|cases|array)", raw):
        raw = re.sub(r"\\{2,}", "\n", raw)
    raw = re.sub(r"\\text\{([^{}]*)\}", r"\1", raw)
    raw = expand_macros(raw.strip())
    raw = re.sub(r"\\(?:mathbf|boldsymbol|mathrm)\{([^{}]+)\}", r"\1", raw)

    if not raw:
        return []
    raw_lines = [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and line.strip() not in {"$$", r"\[", r"\]"}
    ]
    multi_line = len(raw_lines) > 1
    out: list[str] = []
    for line in raw_lines:
        # A numbered line owns its index, even with an inline implication (B8).
        # Arrows in a limit's subscript are not derivation boundaries.
        if (multi_line and _STEP_PREFIX_RE.match(line)) or _LIMIT_STEP_RE.search(line):
            parts = [line]
        else:
            parts = [p.strip() for p in _ARROW_SPLIT_RE.split(line) if p.strip()]
        for part in parts:
            had_explicit_prefix = bool(_STEP_PREFIX_RE.match(part))
            cleaned = _STEP_PREFIX_RE.sub("", part).strip()
            if not cleaned:
                continue
            # Expand multi-hop chained equalities like `I = e^1 - e^0 = e` when >= 2 `=` (and not comma-separated `u = ..., du = ...`)
            if (
                not multi_line
                and not had_explicit_prefix
                and cleaned.count("=") >= 2
                and "==" not in cleaned
                and "<=" not in cleaned
                and ">=" not in cleaned
                and not any(sep in cleaned for sep in (",", "，", ";", "；"))
            ):
                eq_segs = [seg.strip() for seg in cleaned.split("=") if seg.strip()]
                if len(eq_segs) >= 3:
                    first_lhs_like = bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_'\(\)]*", eq_segs[0]))
                    if first_lhs_like:
                        lhs_lbl = eq_segs[0]
                        for rhs_seg in eq_segs[1:]:
                            out.append(f"{lhs_lbl} = {rhs_seg}")
                        continue
                    for idx in range(len(eq_segs) - 1):
                        out.append(f"{eq_segs[idx]} = {eq_segs[idx + 1]}")
                    continue
            out.append(cleaned)
    return out


def check_step_limit(steps: list[str], *, zh: bool) -> None:
    if len(steps) > MAX_DERIVATION_STEPS:
        raise ValueError(
            f"每次最多核验 {MAX_DERIVATION_STEPS} 步，请分段提交。"
            if zh else f"Split your derivation into sections of at most {MAX_DERIVATION_STEPS} steps."
        )


def is_step_number(value: Any, count: int) -> bool:
    return type(value) is int and 1 <= value <= count


def has_usable_confidence(data: dict[str, Any]) -> bool:
    """Optional confidence must be a positive probability when supplied."""
    value = data.get("confidence", 1.0)
    return type(value) in (float, int) and 0 < value <= 1


def valid_step_diagnosis(data: Any, count: int) -> bool:
    """Only an explicit (null, complete) pair can certify an error-free derivation."""
    if not isinstance(data, dict) or "earliest_error_step" not in data or count < 1:
        return False
    step = data["earliest_error_step"]
    category = data.get("error_category")
    if not isinstance(category, str):
        return False
    string_fields = ("step_hint", "socratic_followup", "earliest_error_text", "bug_tag")
    if any(key in data and not isinstance(data[key], str) for key in string_fields):
        return False
    if not has_usable_confidence(data):
        return False
    if step is None:
        return (
            category == "complete"
            and data.get("status", "complete") in ("valid", "complete")
            and data.get("all_valid", True) is True
            and not data.get("earliest_error_text")
            and not data.get("bug_tag")
        )
    return (
        is_step_number(step, count)
        and category in {"reading_misread", "premise_misuse", "algebra_slip"}
        and data.get("status", "error") == "error"
        and data.get("all_valid", False) is False
    )


def _parse_sympy_expr(raw: str, sp: Any, sym_cache: dict[str, Any]) -> Any | None:
    s = _strip_prose_around_math(raw)
    if not s or _UNEVALUATED_CALCULUS_RE.search(s) or re.search(r"[\u4e00-\u9fff]", s):
        return None
    py = latex_to_python_expr(s)
    if not py or len(py) > 220:
        return None
    try:
        tree = ast.parse(py, mode="eval")
        return _ast_to_sympy(tree, sp, sym_cache)
    except Exception:  # noqa: BLE001
        return None


def _extract_stem_equation(question: str, sp: Any, sym_cache: dict[str, Any]) -> tuple[Any, Any] | None:
    """Safely extract a single equation ``LHS = RHS`` from a problem stem without matching prose words."""
    q = str(question or "").strip()
    if not q or "=" not in q:
        return None
    candidates: list[str] = []
    for m in _MATH_SPANS_RE.finditer(q):
        span = (m.group(1) or m.group(2) or "").strip()
        if "=" in span and "==" not in span and not _INEQ_RE.search(span):
            candidates.append(span)
    q_clean = _strip_prose_around_math(q)
    q_clean = _PROSE_LEAD_WORDS_RE.sub("", q_clean).strip()
    if "=" in q_clean and "==" not in q_clean and not _INEQ_RE.search(q_clean):
        candidates.append(q_clean)
    for cand in candidates:
        lhs_raw, rhs_raw = cand.split("=", 1)
        lhs_raw = _PROSE_LEAD_WORDS_RE.sub("", lhs_raw.strip(" :：，,;；")).strip()
        rhs_raw = re.split(r"[,，;；。\n]", rhs_raw.strip())[0].strip()
        if not lhs_raw or not rhs_raw:
            continue
        ql = _parse_sympy_expr(lhs_raw, sp, sym_cache)
        qr = _parse_sympy_expr(rhs_raw, sp, sym_cache)
        if ql is not None and qr is not None:
            return (ql, qr)
    return None


def _extract_stem_expression(question: str, sp: Any, sym_cache: dict[str, Any]) -> Any | None:
    """Safely extract a standalone starting expression (no ``=``, no calculus) from a stem."""
    q = str(question or "").strip()
    if not q or "=" in q or _INEQ_RE.search(q) or _UNEVALUATED_CALCULUS_RE.search(q):
        return None
    if not any(
        kw in q.lower()
        for kw in ("simplify", "expand", "factor", "evaluate", "化简", "展开", "因式分解", "计算")
    ):
        return None
    for m in _MATH_SPANS_RE.finditer(q):
        span = (m.group(1) or m.group(2) or "").strip()
        if span and "=" not in span and not _UNEVALUATED_CALCULUS_RE.search(span):
            ex = _parse_sympy_expr(span, sp, sym_cache)
            if ex is not None:
                return ex
    return None


def _parse_single_inequality(step_text: str, sp: Any, sym_cache: dict[str, Any]) -> tuple[Any, Any] | None:
    """Parse a 1-variable real inequality into ``(SymPy Relational, target_symbol)``."""
    clean = _strip_prose_around_math(step_text)
    clean = (
        clean.replace(r"\leq", "<=")
        .replace(r"\geq", ">=")
        .replace(r"\le", "<=")
        .replace(r"\ge", ">=")
        .replace("≤", "<=")
        .replace("≥", ">=")
    )
    m = re.fullmatch(r"(.+?)\s*(<=|>=|<|>)\s*(.+)", clean)
    if not m:
        return None
    lhs_s, op, rhs_s = m.group(1).strip(), m.group(2), m.group(3).strip()
    if any(ch in lhs_s or ch in rhs_s for ch in ("=", "<", ">")):
        return None
    l_ex = _parse_sympy_expr(lhs_s, sp, sym_cache)
    r_ex = _parse_sympy_expr(rhs_s, sp, sym_cache)
    if l_ex is None or r_ex is None:
        return None
    syms = l_ex.free_symbols | r_ex.free_symbols
    if len(syms) != 1:
        return None
    sym = next(iter(syms))
    if not (l_ex - r_ex).is_polynomial(sym) or sp.degree(l_ex - r_ex, sym) > 3:
        return None
    rel_map = {"<": sp.Lt, ">": sp.Gt, "<=": sp.Le, ">=": sp.Ge}
    return rel_map[op](l_ex, r_ex), sym


def has_substitution_bounds_error(question: str, steps: list[str]) -> bool:
    """Prove a specific u-substitution contradiction before diagnosing without a model.

    Only consider a single polynomial integral followed by u=g(x), du=g'(x) dx
    and a bare integral of du. An unparsed expression supplies no evidence.
    """
    if len(steps) < 2 or not _SUB_DU_RE.search(steps[0]):
        return False
    integral = r"(?:\\int|∫)\s*_\{?(-?\d{1,6})\}?\s*\^\{?(-?\d{1,6})\}?\s+"
    stem = re.fullmatch(
        rf"(?:计算|求|evaluate|compute)?\s*(?:定积分)?\s*{integral}(.+?)\s*d([a-zA-Z])",
        question.strip(" $。."), re.I,
    )
    substitution = _SUB_DU_RE.fullmatch(re.sub(r"^(?:令|设|let)\s*", "", steps[0].strip("$"), flags=re.I))
    changed = re.fullmatch(rf"(?:(?:原式|I)?\s*=\s*)?{integral}du", steps[1].strip("$"))
    if not stem or not substitution or not changed or substitution[3] != stem[4]:
        return False
    try:
        import sympy as sp

        symbols: dict[str, Any] = {}
        u, du, integrand = (
            _parse_sympy_expr(expr, sp, symbols) for expr in (substitution[1], substitution[2], stem[3])
        )
        x = symbols.get(stem[4])
        if x is None or any(expr is None or expr.free_symbols - {x} for expr in (u, du, integrand)):
            return False
        if not u.is_polynomial(x) or sp.degree(u, x) > 8 or sp.diff(u, x) != du or du != integrand:
            return False
        delta = u.subs(x, int(stem[2])) - u.subs(x, int(stem[1]))
        return delta.is_Rational is True and delta != int(changed[2]) - int(changed[1])
    except (ImportError, TypeError, ValueError, ArithmeticError):
        return False


def _verify_definite_integral_step(clean: str, sp: Any, sym_cache: dict[str, Any]) -> bool | None:
    """Pure-SymPy + mpmath definite integral verification (returns None when ambiguous/singular)."""
    m = _DEF_INTEGRAL_STEP_RE.search(clean)
    if not m:
        return None
    a_raw = (m.group(1) or m.group(2) or "").strip()
    b_raw = (m.group(3) or m.group(4) or "").strip()
    integrand_raw = m.group(5).strip()
    var_name = m.group(6).strip()
    rhs_raw = m.group(7).strip()
    if not a_raw or not b_raw or not integrand_raw or not rhs_raw:
        return None
    a_ex = _parse_sympy_expr(a_raw, sp, sym_cache)
    b_ex = _parse_sympy_expr(b_raw, sp, sym_cache)
    f_ex = _parse_sympy_expr(integrand_raw, sp, sym_cache)
    rhs_ex = _parse_sympy_expr(rhs_raw, sp, sym_cache)
    if any(v is None for v in (a_ex, b_ex, f_ex, rhs_ex)):
        return None
    var_sym = sym_cache.get(var_name) or sp.Symbol(var_name, real=True)
    if (f_ex.free_symbols - {var_sym}) or a_ex.free_symbols or b_ex.free_symbols or rhs_ex.free_symbols:
        return None
    try:
        a_val = float(sp.N(a_ex))
        b_val = float(sp.N(b_ex))
        rhs_val = float(sp.N(rhs_ex))
        if not all(abs(v) < 1e6 for v in (a_val, b_val, rhs_val)):
            return None
        # Check midpoint/interior values for singularities before quadrature
        fn = sp.lambdify(var_sym, f_ex, modules=["math"])
        for frac in (0.13, 0.37, 0.63, 0.87):
            probe = fn(a_val + (b_val - a_val) * frac)
            if not isinstance(probe, (int, float)) or abs(probe) > 1e8 or probe != probe:
                return None
        import mpmath

        with mpmath.workdps(15):
            num_val = float(mpmath.quad(lambda t: float(fn(float(t))), [a_val, b_val], maxdegree=4))
        if num_val != num_val or abs(num_val) > 1e8:
            return None
        tol = 1e-4 * max(1.0, abs(num_val), abs(rhs_val))
        return abs(num_val - rhs_val) <= tol
    except Exception:  # noqa: BLE001
        return None


def _verify_limit_step(clean: str, sp: Any, sym_cache: dict[str, Any]) -> bool | None:
    """Pure-SymPy limit step verification (returns None when unevaluated/ambiguous)."""
    m = _LIMIT_STEP_RE.search(clean)
    if not m:
        return None
    var_name = m.group(1).strip()
    pt_raw = m.group(2).strip()
    expr_raw = m.group(3).strip()
    rhs_raw = m.group(4).strip()
    direction = "+-"
    if pt_raw.endswith("^+") or pt_raw.endswith("+"):
        direction = "+"
        pt_raw = pt_raw.rstrip("+").rstrip("^").strip() or "0"
    elif pt_raw.endswith("^-") or (pt_raw.endswith("-") and len(pt_raw) > 1):
        direction = "-"
        pt_raw = pt_raw.rstrip("-").rstrip("^").strip() or "0"
    if pt_raw in {r"\infty", r"+\infty", "oo", "+oo", "∞", "+∞"}:
        pt_ex = sp.oo
        direction = "-"
    elif pt_raw in {r"-\infty", "-oo", "-∞"}:
        pt_ex = -sp.oo
        direction = "+"
    else:
        pt_ex = _parse_sympy_expr(pt_raw, sp, sym_cache)
    if rhs_raw in {r"\infty", r"+\infty", "oo", "+oo", "∞", "+∞"}:
        rhs_ex = sp.oo
    elif rhs_raw in {r"-\infty", "-oo", "-∞"}:
        rhs_ex = -sp.oo
    else:
        rhs_ex = _parse_sympy_expr(rhs_raw, sp, sym_cache)
    f_ex = _parse_sympy_expr(expr_raw, sp, sym_cache)
    if any(v is None for v in (pt_ex, f_ex, rhs_ex)):
        return None
    var_sym = sym_cache.get(var_name) or sp.Symbol(var_name, real=True)
    if f_ex.free_symbols - {var_sym}:
        return None
    try:
        lim_val = sp.limit(f_ex, var_sym, pt_ex, dir=direction)
        if isinstance(lim_val, sp.Limit) or lim_val.has(sp.Limit):
            return None
        if lim_val in (sp.oo, -sp.oo) or rhs_ex in (sp.oo, -sp.oo):
            return bool(lim_val == rhs_ex)
        return bool(sp.simplify(lim_val - rhs_ex) == 0)
    except Exception:  # noqa: BLE001
        return None


def _resolve_step_verifier_timeout() -> float:
    """Resolve dynamic LLM timeout (14s-35s) from active model capability tier (B8 + B14)."""
    try:
        from deeptutor.services.config.runtime_settings import load_llm_settings
        from deeptutor.services.local_runtime_probe import infer_model_capability_profile

        cfg = load_llm_settings() or {}
        model_name = str(cfg.get("model") or cfg.get("chat_model") or "")
        if model_name:
            profile = infer_model_capability_profile(model_name)
            timeout = profile.get("step_verifier_timeout_s") or profile.get("step_verifier_timeout")
            if isinstance(timeout, (int, float)) and timeout >= 10.0:
                return float(timeout)
            if profile.get("is_reasoning"):
                return 35.0
    except Exception:  # noqa: BLE001
        pass
    return 14.0


_NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
_QUANTITY_RE = re.compile(
    rf"[+-]?(?:\\[dt]?frac\s*\{{\s*[+-]?{_NUMBER}\s*\}}\s*\{{\s*[+-]?{_NUMBER}\s*\}}"
    rf"|{_NUMBER}(?:\s*/\s*[+-]?{_NUMBER})?)(?:\\?%)?"
)
_REFERENCE_RE = re.compile(
    r"(?:第|题号|行号|步骤|(?:step|line|question|exercise|item|page|Q)\b|#)\s*[:：#(（]?\s*$", re.I
)
_CONCLUSION_RE = re.compile(
    r"(?:最终答案|答案|结果|结论|解得|可得|所以|因此|故|\\therefore|"
    r"\b(?:answer|result|solution|therefore|thus|hence)\b)\s*(?:是|为|is|equals?)?\s*[:：=]?\s*",
    re.I,
)


def _answer_value(raw: str) -> str:
    value = raw.strip().strip("$").strip()
    if (value.startswith(r"\(") and value.endswith(r"\)")) or (
        value.startswith(r"\[") and value.endswith(r"\]")
    ):
        value = value[2:-2]
    value = re.sub(r"\\(?:left|right|displaystyle|quad|qquad|[,;! ])|~", "", value)
    value = re.sub(r"\\(?:text|mathrm|operatorname)\{([^{}]*)\}", r"\1", value)
    value = _CONCLUSION_RE.sub("", value.strip()).strip(" \t\r\n。；;,，").rstrip(".")
    wrapper = r"^(?:\\(?:boxed|fbox))?\{(.*)\}$"
    value = re.sub(wrapper, r"\1", value)
    value = re.split(r"=|≈|\\approx\b", value)[-1].strip()
    value = re.sub(wrapper, r"\1", value)
    return re.sub(r"\s+", "", value).replace(r"\%", "%").replace("−", "-")


def _numeric_answer(value: str):
    from .answers import _parse_numeric_equivalent

    quantity = _QUANTITY_RE.match(value)
    if quantity and (quantity.end() == len(value) or value[quantity.end():] in _SPOILER_UNITS):
        raw = quantity[0]
        number = _parse_numeric_equivalent(raw.lstrip("+-"), strip_lhs=False)
        return -number if number is not None and raw.startswith("-") else number
    if len(value) <= 128 and re.fullmatch(r"[\d()+*/.^-]+", value):
        try:
            return _ast_eval_const(ast.parse(value.replace("^", "**"), mode="eval"))
        except (ValueError, SyntaxError, ArithmeticError):
            pass
    return None


def _scrub_spoiler(text: str, expected_answer: str, *, zh: bool) -> str:
    """Replace an answer-bearing span as a unit. Never edit inside a formula."""
    from deeptutor.utils.latex.text_safe import iter_math_segments

    out = (text or "").strip()
    target = _answer_value(expected_answer or "")
    if not target or not out:
        return out
    number = _numeric_answer(target)
    probe = "这一步代回原式后还成立吗？" if zh else "Does this step still hold after substitution?"

    def matches(value: str) -> bool:
        normalized = _answer_value(value)
        return normalized == target or (number is not None and _numeric_answer(normalized) == number)

    # Match whole numbers (including fractions), never the final digit of 15 or part of a name.
    token = _PROSE_QUANTITY if number is not None else re.escape(target)
    pattern = re.compile(rf"(?<![A-Za-z0-9_.])(?:{token})(?![A-Za-z0-9_]|\.\d)")

    def replace_prose(match: re.Match[str]) -> str:
        before, after = match.string[:match.start()], match.string[match.end():]
        if _REFERENCE_RE.search(before) or re.match(r"^\s*[)）]?\s*(?:行|题|步|页|章|节|项|号)", after):
            return match[0]
        if not before.strip() and re.match(r"^(?:[.、)）]\s*|[:：]\s+)\S", after):
            return match[0]
        if before.strip() in ("(", "（") and re.match(r"^[)）]\s*\S", after):
            return match[0]
        return probe if matches(match[0]) else match[0]

    parts: list[str] = []
    for is_math, segment in iter_math_segments(out):
        if is_math:
            # A multi-line display may contain several conclusions or an equality chain.
            inner = segment[1:-1] if segment.startswith("$") and not segment.startswith("$$") else segment[2:-2]
            inner = re.sub(r"\\(?:[,;!]|(?:begin|end)\{[a-zA-Z*]+\})", "", inner)
            leak = matches(inner) or any(
                matches(part) for part in re.split(r"\\\\|\n|[,，;；]|\\(?:Rightarrow|implies)|⇒", inner)
            )
            if leak:
                segment = probe
        else:
            segment = pattern.sub(replace_prose, segment)
        parts.append(segment)
    cleaned = "".join(parts)
    if probe in cleaned:
        # Only remove a complete variable span or a whole name before a redacted value.
        # Optional dollar signs independently would corrupt e.g. "$y=x$ = 5".
        variable = r"(?:\$[A-Za-z]\$|\\\([A-Za-z]\\\)|(?<![A-Za-z0-9_])[A-Za-z])"
        cleaned = re.sub(
            rf"(?:{_CONCLUSION_RE.pattern})?(?:{variable}\s*=\s*)?{re.escape(probe)}[。.]?",
            lambda _: probe,
            cleaned,
            flags=re.I,
        )
    return cleaned


_CHEM_PHYS_SUBJECTS = frozenset({"j_chem", "h_chem", "j_phys", "h_phys"})
_MATH_SUBJECTS = frozenset({"j_math", "h_math", "u_calc", "u_linalg", "u_prob"})
_SINGLE_LETTER_UNITS = frozenset({
    "g", "t", "L", "l", "m", "s", "N", "J", "W", "V", "A", "K", "C", "T", "F", "H", "S", "h", "d",
})
_UNAMBIGUOUS_UNIT_STRS = frozenset({
    "kg", "mg", "ug", "μg",
    "mol", "mmol", "kmol",
    "mL", "ml", "cc",
    "g/mol", "mol/L", "kJ/mol", "g/cm^3", "kg/m^3",
    "km/h", "m/s", "m/s^2",
    "cm", "mm", "dm", "km", "um", "μm", "nm",
    "ms", "us", "μs", "ns", "min", "hr",
    "Hz", "kHz", "MHz", "GHz",
    "kN", "mN", "MN",
    "Pa", "hPa", "kPa", "MPa", "GPa", "bar", "atm",
    "kJ", "MJ", "GJ", "mJ", "cal", "kcal", "Wh", "kWh",
    "kW", "MW", "GW", "mW",
    "mA", "μA", "uA", "nA", "pA", "kA",
    "mV", "kV", "MV", "μV", "uV",
    "mC", "μC", "uC", "nC", "pC",
    "Ω", "ohm", "ohms", "mΩ", "kΩ", "MΩ", "kohm", "Mohm",
    "mF", "μF", "uF", "nF", "pF",
    "mH", "μH", "uH", "Wb", "mWb", "mT", "μT",
    "rad", "mrad", "deg", "dB",
    "°C", "℃", "°F", "℉", "°", "%",
})
_CONTEXTUAL_SINGLE_UNITS = _SINGLE_LETTER_UNITS
_ALL_ALLOWED_SI_UNITS = _UNAMBIGUOUS_UNIT_STRS | _CONTEXTUAL_SINGLE_UNITS
_SPOILER_UNITS = _ALL_ALLOWED_SI_UNITS | {"米", "秒", "千克", "厘米", "牛顿", "米/秒"}
_UNIT_PATTERN = "|".join(re.escape(unit) for unit in sorted(_SPOILER_UNITS, key=len, reverse=True))
_PROSE_QUANTITY = rf"{_QUANTITY_RE.pattern}(?:\s*(?:{_UNIT_PATTERN}))?"
_UNAMBIGUOUS_UNIT_RE = re.compile(
    r"(?:[\d\)\]]\s*(?:g/mol|mol/L|kJ/mol|g/cm\^?3|g/cm³|kg/m\^?3|kg/m³|km/h|m/s\^?2|m/s²|m/s|"
    r"mmol|kmol|mol|mg|kg|ug|μg|mL|ml|cc|cm|mm|dm|km|um|μm|nm|ms|us|μs|ns|min|hr|"
    r"kHz|MHz|GHz|Hz|kN|mN|MN|hPa|kPa|MPa|GPa|Pa|bar|atm|kJ|MJ|GJ|mJ|cal|kcal|kWh|Wh|"
    r"kW|MW|GW|mW|mA|μA|uA|nA|pA|kA|mV|kV|MV|μV|uV|mC|μC|uC|nC|pC|kohm|Mohm|ohms|ohm|"
    r"mΩ|kΩ|MΩ|Ω|mF|μF|uF|nF|pF|mH|μH|uH|mWb|Wb|mT|μT|mrad|rad|deg|dB|°C|℃|°F|℉|°|%)\b|[%°℃℉]$)"
)
_INLINE_UNIT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"(?P<ws>\s*)"
    r"(?P<unit>[A-Za-zΩμÅ°℃℉%]+(?:\^[+-]?\d+)?(?:[*/][A-Za-zΩμÅ°℃℉%]+(?:\^[+-]?\d+)?)*)"
    r"(?![A-Za-z0-9_(])"
)
_INLINE_MULTI_UNIT_RE = re.compile(
    r"(?<=[\d\)])\s*(?:g/mol|mol/L|kJ/mol|km/h|m/s\^?2|m/s|mol|mg|kg|mL|kJ|Hz|Pa|kPa)\b"
)
_DIM_TO_UNIT_FAMILY: dict[tuple[int, ...], str] = {
    (1, 0, 0, 0, 0, 0, 0): "mass",
    (0, 1, 0, 0, 0, 0, 0): "length",
    (0, 0, 1, 0, 0, 0, 0): "time",
    (0, 0, 0, 1, 0, 0, 0): "current",
    (0, 0, 0, 0, 1, 0, 0): "temperature",
    (0, 0, 0, 0, 0, 1, 0): "amount",
    (0, 0, 0, 0, 0, 0, 1): "luminous",
    (0, 2, 0, 0, 0, 0, 0): "area",
    (0, 3, 0, 0, 0, 0, 0): "volume",
    (0, 0, -1, 0, 0, 0, 0): "frequency",
    (0, 1, -1, 0, 0, 0, 0): "speed",
    (0, 1, -2, 0, 0, 0, 0): "acceleration",
    (1, -3, 0, 0, 0, 0, 0): "density",
    (1, 1, -1, 0, 0, 0, 0): "momentum",
    (1, 1, -2, 0, 0, 0, 0): "force",
    (1, -1, -2, 0, 0, 0, 0): "pressure",
    (1, 2, -2, 0, 0, 0, 0): "energy",
    (1, 2, -3, 0, 0, 0, 0): "power",
    (0, 0, 1, 1, 0, 0, 0): "charge",
    (1, 2, -3, -1, 0, 0, 0): "voltage",
    (1, 2, -3, -2, 0, 0, 0): "resistance",
    (-1, -2, 3, 2, 0, 0, 0): "conductance",
    (-1, -2, 4, 2, 0, 0, 0): "capacitance",
    (1, 2, -2, -2, 0, 0, 0): "inductance",
    (1, 2, -2, -1, 0, 0, 0): "flux",
    (1, 0, -2, -1, 0, 0, 0): "bfield",
}
_ASSIGN_LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_'\(\)\{\}\s]{0,18}$")
_MATH_FUNC_NAMES = frozenset({
    "sin", "cos", "tan", "cot", "sec", "csc", "asin", "acos", "atan",
    "sinh", "cosh", "tanh", "log", "ln", "exp", "sqrt", "abs", "det", "tr", "trace",
})


def _is_assign_label(raw: str) -> bool:
    s = (raw or "").strip()
    if not s or not _ASSIGN_LABEL_RE.fullmatch(s):
        return False
    head = s.split("(", 1)[0].strip().lower()
    if head in _MATH_FUNC_NAMES:
        return False
    # Disallow multi-word prose like "two x" unless parentheses follow the identifier
    if " " in s and "(" not in s:
        return False
    return True


_SUP_MASK_TRANS = str.maketrans({
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
    "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁻": "-", "⁺": "+", "·": "*", "⋅": "*",
})
_NUMERIC_UNIT_MASK_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"(?P<ws>[ \t]*)"
    r"(?P<unit>[A-Za-z°℃℉ΩµμÅ%]+(?:\^[+-]?\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)?"
    r"(?:(?:[ \t]*/[ \t]*|[ \t]*[·⋅][ \t]*|\*)[A-Za-z°℃℉ΩµμÅ%]+(?:\^[+-]?\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)?)*)"
    r"(?![A-Za-z0-9_])"
)


def _mask_numeric_unit_tokens(expr_str: str) -> str:
    """Strip unit tokens preceded by a numeric literal before variable-reference regex checks."""
    from .stem_verifiers.physics import _parse_unit_expr

    def _repl(m: re.Match[str]) -> str:
        ws = m.group("ws")
        unit_raw = m.group("unit")
        unit_norm = re.sub(
            r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
            lambda sm: "^" + sm.group(1).translate(_SUP_MASK_TRANS),
            unit_raw,
        ).translate(_SUP_MASK_TRANS)
        unit_compact = re.sub(r"[ \t]+", "", unit_norm)
        if _parse_unit_expr(unit_compact) is None:
            return m.group(0)
        if not ws:
            has_compound_op = any(op in unit_raw for op in ("/", "·", "⋅", "*"))
            if not has_compound_op and unit_compact not in _UNAMBIGUOUS_UNIT_STRS:
                return m.group(0)
        return m.group("num")

    return _NUMERIC_UNIT_MASK_RE.sub(_repl, expr_str)


def _has_binary_arithmetic(expr_str: str) -> tuple[bool, str]:
    """Return (has_binary_arith, masked_expr) ignoring unit ratios, unary signs, sci-notation, and exponents."""
    masked = _mask_numeric_unit_tokens(expr_str)
    probe = re.sub(
        r"(?<![A-Za-z_])(?:\d+(?:\.\d*)?|\.\d+)[eE][+-]?\d+",
        "0",
        masked,
    )
    probe = re.sub(r"\^[+-]?\d+", "", probe)
    probe = probe.translate(
        str.maketrans({"−": "-", "÷": "/", "×": "*", "·": "*", "⋅": "*"})
    )
    has_arith = bool(re.search(r"[+*/]|(?<=[\dA-Za-z_\)])\s*-", probe))
    return has_arith, masked


def _number_to_sympy(raw_num: Any, sp: Any) -> Any:
    if hasattr(raw_num, "numerator") and hasattr(raw_num, "denominator"):
        return sp.Rational(int(raw_num.numerator), int(raw_num.denominator))
    if isinstance(raw_num, int):
        return sp.Integer(raw_num)
    try:
        return sp.Rational(str(raw_num))
    except Exception:  # noqa: BLE001
        return sp.Float(float(raw_num))


def _is_unit_allowed_in_context(
    unit_str: str,
    *,
    has_ws: bool,
    subject_id: str = "",
    exp_has_unit: bool = False,
    has_unit_ctx: bool = False,
    exp_lhs: str = "",
    scalar_defs: dict[str, Any] | None = None,
    var_si_defs: dict[str, tuple[Any, tuple[int, ...], str]] | None = None,
) -> bool:
    u = unit_str.strip()
    if not u:
        return False
    if u in _SINGLE_LETTER_UNITS:
        if subject_id in _MATH_SUBJECTS:
            return False
        if (
            scalar_defs
            and u in scalar_defs
            and not (var_si_defs and u in var_si_defs)
            and (
                not has_ws
                or (not exp_has_unit and not has_unit_ctx and subject_id not in _CHEM_PHYS_SUBJECTS)
            )
        ):
            return False
        if exp_lhs and u == exp_lhs and not (
            exp_has_unit and (subject_id in _CHEM_PHYS_SUBJECTS or has_unit_ctx or bool(var_si_defs))
        ):
            return False
        if subject_id in _CHEM_PHYS_SUBJECTS:
            return True
        if not has_ws and not exp_has_unit:
            return False
        if (exp_has_unit or has_unit_ctx) and u in _ALL_ALLOWED_SI_UNITS:
            return True
        return False
    if subject_id in _CHEM_PHYS_SUBJECTS:
        return True
    if exp_lhs and u == exp_lhs:
        return False
    if u in _UNAMBIGUOUS_UNIT_STRS:
        return True
    if (exp_has_unit or has_unit_ctx) and has_ws and u in _ALL_ALLOWED_SI_UNITS:
        return True
    return False


def _extract_unit_quantity(
    raw: str,
    sp: Any,
    *,
    subject_id: str = "",
    exp_has_unit: bool = False,
    has_unit_ctx: bool = False,
    exp_lhs: str = "",
    scalar_defs: dict[str, Any] | None = None,
    var_si_defs: dict[str, tuple[Any, tuple[int, ...], str]] | None = None,
) -> tuple[Any, dict[str, Any]] | None:
    s = _strip_prose_around_math(raw)
    if not s or "=" in s or re.search(r"[\u4e00-\u9fff]", s):
        return None
    in_chem_phys = subject_id in _CHEM_PHYS_SUBJECTS
    has_spaced_single = bool(
        (exp_has_unit or has_unit_ctx)
        and subject_id not in _MATH_SUBJECTS
        and re.search(r"[\d\)\]]\s+(?:[smNJWVACKTFHShdlgL])\b", s)
    )
    if not (in_chem_phys or exp_has_unit or has_unit_ctx or has_spaced_single or _UNAMBIGUOUS_UNIT_RE.search(s)):
        return None
    try:
        from .stem_verifiers.physics import parse_quantity_with_unit_meta

        q_meta = parse_quantity_with_unit_meta(s)
        if q_meta is not None and q_meta.get("has_unit"):
            raw_num = q_meta.get("raw_num")
            if raw_num is None:
                raw_num = q_meta.get("value")
            if raw_num is not None:
                unit_str = str(q_meta.get("unit") or "").strip()
                has_ws = bool(re.search(rf"\s+{re.escape(unit_str)}$", s.replace("²", "^2").replace("³", "^3")))
                if _is_unit_allowed_in_context(
                    unit_str,
                    has_ws=has_ws,
                    subject_id=subject_id,
                    exp_has_unit=exp_has_unit,
                    has_unit_ctx=has_unit_ctx,
                    exp_lhs=exp_lhs,
                    scalar_defs=scalar_defs,
                    var_si_defs=var_si_defs,
                ):
                    return _number_to_sympy(raw_num, sp), q_meta
    except Exception:  # noqa: BLE001
        pass
    return None


def _eval_unit_expr(
    raw: str,
    sp: Any,
    *,
    subject_id: str = "",
    exp_has_unit: bool = False,
    has_unit_ctx: bool = False,
    exp_lhs: str = "",
    scalar_defs: dict[str, Any] | None = None,
    var_si_defs: dict[str, tuple[Any, tuple[int, ...], str]] | None = None,
) -> tuple[Any, dict[str, Any]] | None:
    """Evaluate compound arithmetic expressions containing inline physics/chemistry units."""
    from fractions import Fraction

    from .stem_verifiers.physics import DIM_ZERO, _add_dim, _derive_family, _parse_unit_expr, _pow_dim

    s = _strip_prose_around_math(raw)
    if not s or "=" in s or re.search(r"[\u4e00-\u9fff]", s):
        return None
    # Normalize unicode superscripts and multiplication/division symbols for inline parsing
    sup_map = str.maketrans({
        "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
        "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
        "⁻": "-", "⁺": "+", "−": "-", "×": "*", "·": "*", "⋅": "*", "÷": "/",
    })
    s = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)", lambda m: "^" + m.group(1).translate(sup_map), s)
    s = s.translate(sup_map)
    s = s.replace(r"\times", "*").replace(r"\cdot", "*")

    matches = list(_INLINE_UNIT_TOKEN_RE.finditer(s))
    has_si_var_ctx = bool(
        var_si_defs
        and any(re.search(rf"(?<![A-Za-z0-9_]){re.escape(k)}(?![A-Za-z0-9_])", s) for k in var_si_defs)
    )
    if not matches and not has_si_var_ctx:
        return None

    expr_has_unambig = bool(_UNAMBIGUOUS_UNIT_RE.search(s))
    effective_ctx = has_unit_ctx or expr_has_unambig

    uq_map: dict[str, tuple[Fraction | float, tuple[int, ...], str]] = {}
    parts: list[str] = []
    last = 0
    for idx, m in enumerate(matches):
        num_s = m.group("num")
        ws_s = m.group("ws")
        unit_s = m.group("unit")
        parsed_u = _parse_unit_expr(unit_s)
        if parsed_u is None:
            continue
        if not _is_unit_allowed_in_context(
            unit_s,
            has_ws=bool(ws_s),
            subject_id=subject_id,
            exp_has_unit=exp_has_unit,
            has_unit_ctx=effective_ctx,
            exp_lhs=exp_lhs,
            scalar_defs=scalar_defs,
            var_si_defs=var_si_defs,
        ):
            continue
        try:
            num_val = Fraction(num_s)
        except Exception:  # noqa: BLE001
            continue
        scale, dim, fam = parsed_u
        si_val = num_val * scale
        key = f"q{9000 + idx}"
        uq_map[key] = (si_val, dim, fam)
        parts.append(s[last : m.start()])
        parts.append(f"({key})")
        last = m.end()

    if not uq_map and not has_si_var_ctx:
        return None
    parts.append(s[last:])
    py_expr = latex_to_python_expr("".join(parts))
    if not py_expr or len(py_expr) > 220:
        return None
    try:
        tree = ast.parse(py_expr, mode="eval")
    except SyntaxError:
        return None

    def _dim_family(dim: tuple[int, ...], f1: str, f2: str) -> str:
        if dim in _DIM_TO_UNIT_FAMILY:
            return _DIM_TO_UNIT_FAMILY[dim]
        return _derive_family(dim, f1, f2)

    used_si = False

    def _eval_node(node: ast.AST) -> tuple[Fraction | float, tuple[int, ...], str]:
        nonlocal used_si
        if isinstance(node, ast.Expression):
            return _eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return Fraction(str(node.value)), DIM_ZERO, "dimensionless"
        if isinstance(node, ast.Name):
            if node.id in uq_map:
                used_si = True
                return uq_map[node.id]
            if var_si_defs and node.id in var_si_defs:
                used_si = True
                return var_si_defs[node.id]
            if scalar_defs and node.id in scalar_defs:
                sv = scalar_defs[node.id]
                if not getattr(sv, "free_symbols", None):
                    try:
                        if getattr(sv, "is_Integer", False):
                            return Fraction(int(sv)), DIM_ZERO, "dimensionless"
                        if getattr(sv, "is_Rational", False):
                            return Fraction(int(sv.p), int(sv.q)), DIM_ZERO, "dimensionless"
                        return float(sv.evalf()), DIM_ZERO, "dimensionless"
                    except Exception:  # noqa: BLE001
                        pass
            raise ValueError(f"Unknown unit/symbol: {node.id}")
        if isinstance(node, ast.UnaryOp):
            v, d, f = _eval_node(node.operand)
            if isinstance(node.op, ast.UAdd):
                return v, d, f
            if isinstance(node.op, ast.USub):
                return -v, d, f
            raise ValueError("Unsupported unary op")
        if isinstance(node, ast.BinOp):
            lv, ld, lf = _eval_node(node.left)
            rv, rd, rf = _eval_node(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                if ld != rd:
                    raise ValueError("Incompatible dimensions")
                if ld == DIM_ZERO and lf != rf and "dimensionless" not in (lf, rf):
                    raise ValueError("Incompatible dimensionless families")
                out_v = (lv + rv) if isinstance(node.op, ast.Add) else (lv - rv)
                out_f = lf if lf != "dimensionless" else rf
                return out_v, ld, out_f
            if isinstance(node.op, ast.Mult):
                out_d = _add_dim(ld, rd)
                out_v = lv * rv if (isinstance(lv, Fraction) and isinstance(rv, Fraction)) else (float(lv) * float(rv))
                return out_v, out_d, _dim_family(out_d, lf, rf)
            if isinstance(node.op, ast.Div):
                if rv == 0:
                    raise ZeroDivisionError()
                out_d = _add_dim(ld, _pow_dim(rd, -1))
                out_v = lv / rv if (isinstance(lv, Fraction) and isinstance(rv, Fraction)) else (float(lv) / float(rv))
                return out_v, out_d, _dim_family(out_d, lf, rf)
            if isinstance(node.op, ast.Pow):
                if rd != DIM_ZERO:
                    raise ValueError("Exponent must be dimensionless")
                if ld != DIM_ZERO:
                    if not (isinstance(rv, Fraction) and rv.denominator == 1 and abs(rv.numerator) <= 10):
                        raise ValueError("Dimensional exponent must be small integer")
                    exp_i = rv.numerator
                    out_d = _pow_dim(ld, exp_i)
                    out_v = lv ** exp_i
                    return out_v, out_d, _dim_family(out_d, lf, lf)
                out_v = lv ** rv.numerator if (isinstance(lv, Fraction) and isinstance(rv, Fraction) and rv.denominator == 1 and abs(rv.numerator) <= 30) else (float(lv) ** float(rv))
                return out_v, DIM_ZERO, "dimensionless"
        raise ValueError("Unsupported AST node in unit expr")

    try:
        si_val, dim, fam = _eval_node(tree)
    except Exception:  # noqa: BLE001
        return None
    if dim == DIM_ZERO and fam == "dimensionless":
        if used_si:
            return _number_to_sympy(si_val, sp), None
        return None
    return _number_to_sympy(si_val, sp), {
        "raw_num": si_val,
        "si_value": si_val,
        "scale": Fraction(1),
        "dim": dim,
        "unit": "",
        "unit_family": fam,
        "has_unit": True,
    }


def _parse_unit_or_sympy(
    raw: str,
    sp: Any,
    sym_cache: dict[str, Any],
    *,
    subject_id: str = "",
    exp_has_unit: bool = False,
    has_unit_ctx: bool = False,
    exp_lhs: str = "",
    scalar_defs: dict[str, Any] | None = None,
    var_si_defs: dict[str, tuple[Any, tuple[int, ...], str]] | None = None,
) -> tuple[Any | None, dict[str, Any] | None]:
    uq = _extract_unit_quantity(
        raw,
        sp,
        subject_id=subject_id,
        exp_has_unit=exp_has_unit,
        has_unit_ctx=has_unit_ctx,
        exp_lhs=exp_lhs,
        scalar_defs=scalar_defs,
        var_si_defs=var_si_defs,
    )
    if uq is not None:
        return uq
    compound_uq = _eval_unit_expr(
        raw,
        sp,
        subject_id=subject_id,
        exp_has_unit=exp_has_unit,
        has_unit_ctx=has_unit_ctx,
        exp_lhs=exp_lhs,
        scalar_defs=scalar_defs,
        var_si_defs=var_si_defs,
    )
    if compound_uq is not None:
        return compound_uq
    expr = _parse_sympy_expr(raw, sp, sym_cache)
    if expr is not None and scalar_defs and expr.free_symbols:
        subs_map = {
            sym: scalar_defs[sym.name]
            for sym in expr.free_symbols
            if sym.name in scalar_defs
        }
        if subs_map and len(subs_map) == len(expr.free_symbols):
            try:
                expr = sp.simplify(expr.subs(subs_map))
            except Exception:  # noqa: BLE001
                pass
    if (
        (expr is None or expr.free_symbols)
        and (subject_id in _CHEM_PHYS_SUBJECTS or exp_has_unit or has_unit_ctx)
    ):
        cleaned = _strip_prose_around_math(raw)
        if cleaned and _INLINE_MULTI_UNIT_RE.search(cleaned):
            stripped = _INLINE_MULTI_UNIT_RE.sub("", cleaned).strip()
            ex2 = _parse_sympy_expr(stripped, sp, sym_cache)
            if ex2 is not None and not ex2.free_symbols:
                return ex2, None
    return expr, None


def _compare_parsed_quantities(
    l_ex: Any,
    l_meta: dict[str, Any] | None,
    r_ex: Any,
    r_meta: dict[str, Any] | None,
    sp: Any,
) -> bool:
    if l_meta and r_meta and l_meta.get("has_unit") and r_meta.get("has_unit"):
        if l_meta.get("dim") != r_meta.get("dim"):
            return False
        if l_meta.get("unit_family") != r_meta.get("unit_family"):
            return False
        l_si = l_meta.get("si_value")
        r_si = r_meta.get("si_value")
        if l_si is not None and r_si is not None:
            try:
                if hasattr(l_si, "numerator") and hasattr(r_si, "numerator"):
                    return l_si == r_si
                lf, rf = float(l_si), float(r_si)
                return abs(lf - rf) <= 1e-6 * max(1.0, abs(lf), abs(rf))
            except Exception:  # noqa: BLE001
                return False
    if l_ex is None or r_ex is None:
        return False
    if l_ex.free_symbols != r_ex.free_symbols:
        return False
    try:
        diff_ex = sp.simplify(l_ex - r_ex)
        if diff_ex == 0:
            return True
        if not l_ex.free_symbols and not r_ex.free_symbols:
            return abs(complex(diff_ex.evalf())) < 1e-6
    except Exception:  # noqa: BLE001
        return False
    return False


def _extract_scalar_expected_expr_and_unit(
    expected_answer: str,
    sp: Any,
    sym_cache: dict[str, Any],
    *,
    subject_id: str = "",
    has_unit_ctx: bool = False,
) -> tuple[str, Any | None, dict[str, Any] | None]:
    exp_lhs, exp_rhs = _split_math_lhs(expected_answer)
    raw_target = exp_rhs or expected_answer
    exp_expr = _parse_sympy_expr(raw_target, sp, sym_cache) if expected_answer else None
    exp_meta: dict[str, Any] | None = None
    has_spaced_unit_tail = bool(
        re.search(
            r"[\d\)\]]\s+(?:[s m N J W V A C K T F H S h d l g L]|Pa|Hz|mol|kg|mg|mL|cm|mm|km|min|m/s|m/s\^?2|m/s²|km/h|g/mol|mol/L|kJ/mol)\b",
            raw_target,
        )
    )
    should_try_unit = bool(expected_answer) and (
        exp_expr is None
        or (
            bool(exp_expr.free_symbols)
            and (
                subject_id in _CHEM_PHYS_SUBJECTS
                or has_spaced_unit_tail
                or bool(_UNAMBIGUOUS_UNIT_RE.search(raw_target))
            )
        )
    )
    if should_try_unit:
        try:
            from .stem_verifiers.physics import parse_quantity_with_unit_meta

            q_meta = parse_quantity_with_unit_meta(raw_target)
            if q_meta is not None and q_meta.get("has_unit"):
                raw_num = q_meta.get("raw_num")
                if raw_num is None:
                    raw_num = q_meta.get("value")
                if raw_num is not None:
                    unit_str = str(q_meta.get("unit") or "").strip()
                    has_ws = bool(re.search(rf"\s+{re.escape(unit_str)}$", raw_target.strip().replace("²", "^2").replace("³", "^3")))
                    is_single_math = subject_id in _MATH_SUBJECTS and unit_str in _SINGLE_LETTER_UNITS
                    is_unspaced_single = (
                        unit_str in _SINGLE_LETTER_UNITS
                        and not has_ws
                        and subject_id not in _CHEM_PHYS_SUBJECTS
                    )
                    if not is_single_math and not is_unspaced_single and (
                        subject_id in _CHEM_PHYS_SUBJECTS
                        or unit_str in _UNAMBIGUOUS_UNIT_STRS
                        or (has_ws and unit_str in _ALL_ALLOWED_SI_UNITS and (unit_str != exp_lhs or has_unit_ctx))
                    ):
                        exp_expr = _number_to_sympy(raw_num, sp)
                        exp_meta = q_meta
        except Exception:  # noqa: BLE001
            pass
    return exp_lhs, exp_expr, exp_meta


def _extract_scalar_expected_expr(
    expected_answer: str,
    sp: Any,
    sym_cache: dict[str, Any],
    *,
    subject_id: str = "",
) -> tuple[str, Any | None]:
    exp_lhs, exp_expr, _ = _extract_scalar_expected_expr_and_unit(
        expected_answer, sp, sym_cache, subject_id=subject_id
    )
    return exp_lhs, exp_expr


def _find_same_dim_collision_var(
    same_dim_targets: list[str],
    var_values: dict[str, tuple[Any, dict[str, Any] | None, int]],
    trail_text: str | None,
    target_ex: Any,
    target_meta: dict[str, Any] | None,
    sp: Any,
) -> str | None:
    """Detect raw-number or mismatched/unitless-literal reuse of prior same-dim variables."""
    if target_ex is None or getattr(target_ex, "free_symbols", None) or target_meta is None:
        return None
    target_scale = target_meta.get("scale")
    if target_scale is None:
        return None

    for vk in same_dim_targets:
        vk_ex, vk_meta, _ = var_values[vk]
        vk_scale = vk_meta.get("scale") if vk_meta else None
        if (
            vk_ex is not None
            and not vk_ex.free_symbols
            and vk_scale is not None
            and vk_scale != target_scale
            and _compare_parsed_quantities(vk_ex, None, target_ex, None, sp)
        ):
            return vk

    if not trail_text:
        return None

    from fractions import Fraction

    from .stem_verifiers.physics import _parse_unit_expr

    sup_map = str.maketrans({
        "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
        "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
        "⁻": "-", "⁺": "+", "−": "-", "×": "*", "⋅": "*", "÷": "/",
    })
    segments = [seg.strip() for seg in trail_text.split("=") if seg.strip()] or [trail_text]
    for seg in segments:
        seg_norm = re.sub(
            r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
            lambda m: "^" + m.group(1).translate(sup_map),
            seg,
        ).translate(sup_map)
        seg_occurrences: list[tuple[Any, Any | None]] = []
        for lm in re.finditer(
            r"(?<![A-Za-z0-9_.])"
            r"(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(?![0-9.])"
            r"(?:(?P<ws>\s*)(?P<unit>[A-Za-zΩμµÅ°℃℉%]+(?:\^[+-]?\d+)?(?:(?:\s*/\s*|\s*·\s*|\*)[A-Za-zΩμµÅ°℃℉%]+(?:\^[+-]?\d+)?)*)(?![A-Za-z0-9_(]))?",
            seg_norm,
        ):
            try:
                lit_ex = _number_to_sympy(Fraction(lm.group("num")), sp)
            except Exception:  # noqa: BLE001
                continue
            u_raw = re.sub(r"\s+", "", (lm.group("unit") or ""))
            u_parsed = _parse_unit_expr(u_raw) if u_raw else None
            u_scale = u_parsed[0] if u_parsed is not None else None
            seg_occurrences.append((lit_ex, u_scale))

        seg_has_units = any(u_scale is not None for _, u_scale in seg_occurrences)
        for vk in same_dim_targets:
            vk_ex, vk_meta, _ = var_values[vk]
            vk_scale = vk_meta.get("scale") if vk_meta else None
            if (
                vk_ex is None
                or vk_ex.free_symbols
                or vk_scale is None
                or vk_scale == target_scale
            ):
                continue
            if any(
                _compare_parsed_quantities(lit_ex, None, vk_ex, None, sp)
                and (
                    (lit_scale is not None and lit_scale != vk_scale)
                    or (lit_scale is None and not seg_has_units)
                )
                for lit_ex, lit_scale in seg_occurrences
            ):
                return vk
    return None


def _verify_steps_deterministic(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    zh: bool = True,
    subject_id: str = "",
) -> dict[str, Any] | None:
    """Attempt pure SymPy step-by-step verification when steps contain symbolic math."""
    if not steps:
        return None
    try:
        import sympy as sp
    except Exception:  # noqa: BLE001
        return None

    sym_cache: dict[str, Any] = {}
    cleaned_steps = [_strip_prose_around_math(st) for st in steps]
    steps_have_unit_ctx = any(bool(_UNAMBIGUOUS_UNIT_RE.search(cs)) for cs in cleaned_steps)
    if not steps_have_unit_ctx and subject_id not in _MATH_SUBJECTS:
        step_lhs_names: set[str] = set()
        self_unit_assign = False
        for cs in cleaned_steps:
            if "=" in cs and not cs.startswith("=") and "==" not in cs and "<=" not in cs and ">=" not in cs:
                raw_segs = [seg.strip() for seg in cs.split("=") if seg.strip()]
                if len(raw_segs) >= 2 and _is_assign_label(raw_segs[0]):
                    lhs_name = raw_segs[0].strip()
                    step_lhs_names.add(lhs_name)
                    if len(raw_segs) == 2:
                        rhs_u_m = re.fullmatch(
                            r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s+([A-Za-z])",
                            raw_segs[1],
                        )
                        if (
                            rhs_u_m
                            and rhs_u_m.group(1) in _SINGLE_LETTER_UNITS
                            and lhs_name == rhs_u_m.group(1)
                        ):
                            self_unit_assign = True
        if self_unit_assign:
            steps_have_unit_ctx = True
        else:
            for cs in cleaned_steps:
                if any(
                    m.group(1) in _SINGLE_LETTER_UNITS and m.group(1) not in step_lhs_names
                    for m in re.finditer(r"(?<![A-Za-z0-9_])(?:\d+(?:\.\d+)?)\s+([A-Za-z])\b", cs)
                ):
                    steps_have_unit_ctx = True
                    break
    exp_lhs, exp_expr, exp_unit_meta = _extract_scalar_expected_expr_and_unit(
        expected_answer,
        sp,
        sym_cache,
        subject_id=subject_id,
        has_unit_ctx=steps_have_unit_ctx,
    )
    exp_has_unit = bool(exp_unit_meta and exp_unit_meta.get("has_unit"))
    has_unit_ctx = exp_has_unit or steps_have_unit_ctx

    # 1. Determine if this is a single-variable equation-solving chain (supporting intra-step `=>` without shifting indices)
    parsed_eq_groups: list[list[tuple[Any, Any, dict[str, Any] | None, dict[str, Any] | None]] | None] = []
    equation_vars: set[Any] = set()
    eq_unit_dims: set[tuple[int, ...]] = set()
    for st in steps:
        sub_parts = [p.strip() for p in _ARROW_SPLIT_RE.split(st) if p.strip()]
        group: list[tuple[Any, Any, dict[str, Any] | None, dict[str, Any] | None]] = []
        valid_group = True
        for sub in sub_parts:
            clean = _strip_prose_around_math(sub)
            if "=" in clean and "==" not in clean and "<=" not in clean and ">=" not in clean and not _INEQ_RE.search(clean):
                lhs_s, rhs_s = clean.split("=", 1)
                if re.fullmatch(
                    r"[fghFGH]'?\s*\([a-zA-Z]\)|[ISyu]|d[uy](?:/d[a-z])?|(?:\\)?det\([A-Z]\)",
                    lhs_s.strip(),
                ):
                    valid_group = False
                    break
                l_ex, l_meta = _parse_unit_or_sympy(
                    lhs_s,
                    sp,
                    sym_cache,
                    subject_id=subject_id,
                    exp_has_unit=exp_has_unit,
                    has_unit_ctx=has_unit_ctx,
                    exp_lhs=exp_lhs,
                )
                r_ex, r_meta = _parse_unit_or_sympy(
                    rhs_s,
                    sp,
                    sym_cache,
                    subject_id=subject_id,
                    exp_has_unit=exp_has_unit,
                    has_unit_ctx=has_unit_ctx,
                    exp_lhs=exp_lhs,
                )
                if l_ex is not None and r_ex is not None:
                    group.append((l_ex, r_ex, l_meta, r_meta))
                    equation_vars |= (l_ex.free_symbols | r_ex.free_symbols)
                    if l_meta and l_meta.get("dim") is not None:
                        eq_unit_dims.add(tuple(l_meta["dim"]))
                    if r_meta and r_meta.get("dim") is not None:
                        eq_unit_dims.add(tuple(r_meta["dim"]))
                    continue
            valid_group = False
            break
        parsed_eq_groups.append(group if (valid_group and group) else None)

    # Check if we have >= 2 algebraic equation steps in 1 unknown variable
    if sum(1 for item in parsed_eq_groups if item is not None) >= 2 and len(equation_vars) == 1:
        target_sym = next(iter(equation_vars))
        has_ground_unit_eq = bool(eq_unit_dims) and any(
            grp is not None
            and all(target_sym not in (l_ex.free_symbols | r_ex.free_symbols) for l_ex, r_ex, _, _ in grp)
            for grp in parsed_eq_groups
        )
        assigned_unit_idx: int | None = None
        has_later_non_assign_eq = False
        has_later_unit_eq = False
        if eq_unit_dims:
            for g_idx, grp in enumerate(parsed_eq_groups):
                if not grp:
                    continue
                is_unit_assign = len(grp) == 1 and (
                    (
                        grp[0][0] == target_sym
                        and not (grp[0][2] and grp[0][2].get("has_unit"))
                        and bool(grp[0][3] and grp[0][3].get("has_unit"))
                    )
                    or (
                        grp[0][1] == target_sym
                        and not (grp[0][3] and grp[0][3].get("has_unit"))
                        and bool(grp[0][2] and grp[0][2].get("has_unit"))
                    )
                )
                grp_has_unit = any(
                    bool((l_m and l_m.get("has_unit")) or (r_m and r_m.get("has_unit")))
                    for _, _, l_m, r_m in grp
                )
                if assigned_unit_idx is not None:
                    if grp_has_unit:
                        has_later_unit_eq = True
                    if not is_unit_assign:
                        has_later_non_assign_eq = True
                elif is_unit_assign:
                    assigned_unit_idx = g_idx
        has_known_unit_var_subst = assigned_unit_idx is not None and (
            has_later_unit_eq
            or (has_later_non_assign_eq and (exp_has_unit or subject_id in _CHEM_PHYS_SUBJECTS))
        )
    else:
        target_sym = None
        has_ground_unit_eq = False
        has_known_unit_var_subst = False
    if target_sym is not None and not has_ground_unit_eq and not has_known_unit_var_subst:

        def solution_set(pair: tuple[Any, ...]) -> Any | None:
            expr = pair[0] - pair[1]
            if expr.free_symbols - {target_sym}:
                return None
            if expr == 0:
                return None
            if expr.is_polynomial(target_sym):
                if sp.degree(expr, target_sym) > 6:
                    return None
                return sp.solveset(expr, target_sym, domain=sp.S.Reals)
            # Transcendental/log/exp: only accept clean non-ConditionSet solveset results (never force=True)
            try:
                sol = sp.solveset(expr, target_sym, domain=sp.S.Reals)
                if isinstance(sol, (sp.FiniteSet, sp.EmptySet.__class__)):
                    return sol
            except Exception:  # noqa: BLE001
                return None
            return None

        roots = None
        stem_eq = _extract_stem_equation(question, sp, sym_cache)
        if stem_eq is not None:
            roots = solution_set(stem_eq)
        dim_mismatch = (
            exp_has_unit
            and bool(eq_unit_dims)
            and exp_unit_meta is not None
            and exp_unit_meta.get("dim") is not None
            and tuple(exp_unit_meta["dim"]) not in eq_unit_dims
        )
        if (
            roots is None
            and not dim_mismatch
            and exp_expr is not None
            and not exp_expr.free_symbols
            and (not exp_lhs or exp_lhs == target_sym.name)
        ):
            roots = sp.FiniteSet(exp_expr)
        if roots is None and parsed_eq_groups[0] is not None:
            roots = solution_set(parsed_eq_groups[0][0])

        if roots is not None:
            verdicts: list[dict[str, Any]] = []
            earliest_idx: int | None = None
            ref_unit_pair: tuple[Any, dict[str, Any]] | None = (
                (exp_expr, exp_unit_meta)
                if (exp_has_unit and exp_expr is not None and not exp_expr.free_symbols and (not exp_lhs or exp_lhs == target_sym.name))
                else None
            )
            for idx, st in enumerate(steps, start=1):
                if earliest_idx is not None:
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "unverified",
                        "hint": (
                            f"待先修正第 {earliest_idx} 步后再顺推重算。"
                            if zh
                            else f"Recompute after fixing Step {earliest_idx}."
                        ),
                    })
                    continue
                eq_group = parsed_eq_groups[idx - 1]
                if not eq_group:
                    verdicts.append({"index": idx, "text": st, "status": "unverified", "hint": ""})
                    continue
                unit_ok = True
                unit_checked = False
                for l_ex, r_ex, l_meta, r_meta in eq_group:
                    l_has_u = bool(l_meta and l_meta.get("has_unit"))
                    r_has_u = bool(r_meta and r_meta.get("has_unit"))
                    if l_has_u and r_has_u:
                        unit_checked = True
                        if not _compare_parsed_quantities(l_ex, l_meta, r_ex, r_meta, sp):
                            unit_ok = False
                            break
                    elif (l_ex == target_sym and not l_has_u and r_has_u) or (
                        r_ex == target_sym and not r_has_u and l_has_u
                    ):
                        q_ex, q_meta = (r_ex, r_meta) if r_has_u else (l_ex, l_meta)
                        assert q_meta is not None
                        unit_checked = True
                        if ref_unit_pair is not None:
                            if not _compare_parsed_quantities(q_ex, q_meta, ref_unit_pair[0], ref_unit_pair[1], sp):
                                unit_ok = False
                                break
                        else:
                            ref_unit_pair = (q_ex, q_meta)
                if unit_checked and not unit_ok:
                    earliest_idx = idx
                    hint_msg = (
                        f"第 {idx} 步单位或数值量纲与目标不一致：请核对单位换算（如 g 与 kg）及数值计算。"
                        if zh
                        else f"Step {idx} unit or quantity mismatches the target; re-check unit conversion and arithmetic."
                    )
                    hint_msg = _scrub_spoiler(hint_msg, expected_answer, zh=zh)
                    verdicts.append({"index": idx, "text": st, "status": "error", "hint": hint_msg})
                    continue
                if unit_checked and unit_ok and all(
                    (l_ex == target_sym and r_meta and r_meta.get("has_unit"))
                    or (r_ex == target_sym and l_meta and l_meta.get("has_unit"))
                    for l_ex, r_ex, l_meta, r_meta in eq_group
                ):
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                    continue
                sub_sets = [solution_set(pair) for pair in eq_group]
                if any(s is None for s in sub_sets):
                    verdicts.append({"index": idx, "text": st, "status": "unverified", "hint": ""})
                elif all(s == roots for s in sub_sets):
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                else:
                    earliest_idx = idx
                    hint_msg = (
                        f"第 {idx} 步与上一步不等价：请重点核对该步移项正负号或两边同乘/同除系数是否一致。"
                        if zh
                        else f"Step {idx} is not algebraically equivalent to the previous equation; check sign transposition or division."
                    )
                    hint_msg = _scrub_spoiler(hint_msg, expected_answer, zh=zh)
                    verdicts.append({"index": idx, "text": st, "status": "error", "hint": hint_msg})

            if earliest_idx is not None:
                socratic = (
                    f"前 {earliest_idx - 1} 步完全正确！第 {earliest_idx} 步开始出现变形偏差——对比第 {max(1, earliest_idx - 1)} 步，这一步的符号或系数发生了什么变化？"
                    if earliest_idx > 1 and zh
                    else (
                        "第 1 步列式或变形有误，请对照题干重新核对等式两边。"
                        if zh
                        else f"Steps 1..{earliest_idx - 1} are valid, but Step {earliest_idx} breaks equivalence. Check the sign or coefficient change at Step {earliest_idx}."
                    )
                )
                return {
                    "steps": _with_confidence(verdicts, default_conf=1.0),
                    "earliest_error_step": earliest_idx,
                    "earliest_error_index": earliest_idx - 1,
                    "earliest_error_text": steps[earliest_idx - 1],
                    "error_category": "algebra_slip" if earliest_idx > 1 else "reading_misread",
                    "socratic_followup": _scrub_spoiler(socratic, expected_answer, zh=zh),
                    "all_valid": False,
                    "verification_tier": "deterministic_sympy",
                    "protocol_version": "processbench_v1",
                }
            if any(item["status"] != "valid" for item in verdicts):
                return None
            return {
                "steps": _with_confidence(verdicts, default_conf=1.0),
                "earliest_error_step": None,
                "earliest_error_index": None,
                "earliest_error_text": "",
                "error_category": "complete",
                "socratic_followup": "每一步等价变形均经 SymPy 核验无误！" if zh else "Every step verified algebraically equivalent!",
                "all_valid": True,
                "verification_tier": "deterministic_sympy",
                "protocol_version": "processbench_v1",
            }

    # 1b. Single-variable real inequality chain (catches sign-flip slips on negative multiplication/division)
    parsed_ineqs = [_parse_single_inequality(st, sp, sym_cache) for st in steps]
    ineq_syms = {item[1] for item in parsed_ineqs if item is not None}
    if sum(1 for item in parsed_ineqs if item is not None) >= 2 and len(ineq_syms) == 1:
        ineq_sym = next(iter(ineq_syms))

        def _ineq_set(rel: Any) -> Any | None:
            try:
                return sp.solveset(rel, ineq_sym, domain=sp.S.Reals)
            except Exception:  # noqa: BLE001
                return None

        ref_ineq_set = None
        if question and _INEQ_RE.search(question):
            q_ineq = _parse_single_inequality(_PROSE_LEAD_WORDS_RE.sub("", question), sp, sym_cache)
            if q_ineq is not None and q_ineq[1] == ineq_sym:
                ref_ineq_set = _ineq_set(q_ineq[0])
        if ref_ineq_set is None and parsed_ineqs[0] is not None:
            ref_ineq_set = _ineq_set(parsed_ineqs[0][0])

        if ref_ineq_set is not None:
            verdicts = []
            earliest_idx = None
            for idx, st in enumerate(steps, start=1):
                if earliest_idx is not None:
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "unverified",
                        "hint": f"待先修正第 {earliest_idx} 步后再继续。" if zh else f"Fix Step {earliest_idx} first.",
                    })
                    continue
                pair = parsed_ineqs[idx - 1]
                cur_set = _ineq_set(pair[0]) if pair is not None else None
                if cur_set is None:
                    verdicts.append({"index": idx, "text": st, "status": "unverified", "hint": ""})
                elif cur_set == ref_ineq_set:
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                else:
                    earliest_idx = idx
                    hint_msg = (
                        f"第 {idx} 步不等式解集发生变化：请检查两边同乘或同除负数时不等号方向是否翻转。"
                        if zh
                        else f"Step {idx} changes the inequality solution set; check whether the inequality direction flipped when dividing by a negative."
                    )
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "error",
                        "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    })
            if earliest_idx is not None:
                return {
                    "steps": _with_confidence(verdicts, default_conf=1.0),
                    "earliest_error_step": earliest_idx,
                    "earliest_error_index": earliest_idx - 1,
                    "earliest_error_text": steps[earliest_idx - 1],
                    "error_category": "algebra_slip",
                    "socratic_followup": _scrub_spoiler(verdicts[earliest_idx - 1]["hint"], expected_answer, zh=zh),
                    "all_valid": False,
                    "verification_tier": "deterministic_sympy",
                    "protocol_version": "processbench_v1",
                }
            if all(item["status"] == "valid" for item in verdicts):
                return {
                    "steps": _with_confidence(verdicts, default_conf=1.0),
                    "earliest_error_step": None,
                    "earliest_error_index": None,
                    "earliest_error_text": "",
                    "error_category": "complete",
                    "socratic_followup": "每一步不等式变形均经 SymPy 核验无误！" if zh else "Every inequality step verified!",
                    "all_valid": True,
                    "verification_tier": "deterministic_sympy",
                    "protocol_version": "processbench_v1",
                }

    # 2. Expression / Derivative / Substitution / Constant evaluation chains
    verdicts = []
    earliest_idx = None
    earliest_cat = "algebra_slip"
    checked_any = False
    prev_expr: Any | None = None
    prev_meta: dict[str, Any] | None = None
    prev_idx: int | None = None
    definitions = {}
    var_values: dict[str, tuple[Any, dict[str, Any] | None, int]] = {}
    scalar_defs: dict[str, Any] = {}
    var_si_defs: dict[str, tuple[Any, tuple[int, ...], str]] = {}
    last_lhs_label: str | None = None
    last_unlabelled_clean: str | None = None

    def _var_si_entry(meta: dict[str, Any] | None) -> tuple[Any, tuple[int, ...], str] | None:
        if not meta or not meta.get("has_unit"):
            return None
        si_val = meta.get("si_value")
        dim = meta.get("dim")
        if si_val is None or dim is None:
            return None
        fam = str(meta.get("unit_family") or "dimensionless")
        return si_val, tuple(int(d) for d in dim), fam
    has_calculus_ctx = bool(
        re.search(r"(?:求导|导数|积分|derivative|differentiate|d/d|'|\\int|∫|sin|cos|tan|exp|ln)", f"{question}\n" + "\n".join(steps), re.I)
    ) and subject_id not in _CHEM_PHYS_SUBJECTS

    for idx, st in enumerate(steps, start=1):
        if earliest_idx is not None:
            verdicts.append({
                "index": idx,
                "text": st,
                "status": "unverified",
                "hint": (
                    f"待先修正第 {earliest_idx} 步后再继续推导。"
                    if zh
                    else f"Pause here and fix Step {earliest_idx} first."
                ),
            })
            continue

        # 2a. Check `u = g(x), du = h(x) dx` differential consistency (stripping LaTeX spacing `\,`/`\;`!)
        sub_norm = re.sub(r"\\(?:mathrm|text)\{\s*d\s*\}", "d", st.replace("$", ""))
        sub_norm = re.sub(r"\\(?:quad|qquad|[,;!])\s*", " ", sub_norm)
        sub_m = _SUB_DU_RE.search(sub_norm)
        if sub_m:
            u_raw, du_raw, var_name = sub_m.group(1), sub_m.group(2), sub_m.group(3)
            u_ex = _parse_sympy_expr(u_raw, sp, sym_cache)
            du_ex = _parse_sympy_expr(du_raw, sp, sym_cache)
            var_sym = sym_cache.get(var_name) or sp.Symbol(var_name, real=True)
            if u_ex is not None and du_ex is not None:
                checked_any = True
                true_du = sp.diff(u_ex, var_sym)
                if sp.simplify(true_du - du_ex) == 0:
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                else:
                    earliest_idx = idx
                    earliest_cat = "premise_misuse"
                    hint_msg = (
                        f"换元微分有误：对 u = {u_raw.strip()} 求导时，请重新检查 d(u)/d{var_name} 的系数或指数。"
                        if zh
                        else f"Differential mismatch in substitution: re-check d({u_raw.strip()})/d{var_name}."
                    )
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "error",
                        "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    })
                continue

        clean = _strip_prose_around_math(st)

        definition = re.fullmatch(r"([yu])\s*=\s*(.+)", clean)
        if definition and "," not in definition[2] and "，" not in definition[2]:
            value = _parse_sympy_expr(definition[2], sp, sym_cache)
            if value is not None:
                definitions[definition[1]] = value
                verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                continue
        derivative = re.fullmatch(
            r"(?:d([yu])/d([a-z])|\\frac\{d([yu])\}\{d([a-z])\})\s*=\s*(.+)", clean
        )
        matrix = re.fullmatch(
            r"([A-Z])\s*=\s*(?:\\left[\[\(\|]\s*)?\\begin\{[bpvBV]?matrix\}(.+?)\\end\{[bpvBV]?matrix\}(?:\s*\\right[\]\)\|])?",
            clean,
        )
        determinant = re.fullmatch(r"(?:\\)?det\s*\(([A-Z])\)\s*=\s*(.+)", clean)
        trace_m = re.fullmatch(r"(?:\\operatorname\{tr\}|tr|trace)\s*\(([A-Z])\)\s*=\s*(.+)", clean, re.IGNORECASE)
        target = answer = None
        if derivative and (name := derivative[1] or derivative[3]) in definitions:
            var = derivative[2] or derivative[4]
            target = sp.diff(definitions[name], sym_cache.get(var, sp.Symbol(var, real=True)))
            answer = _parse_sympy_expr(derivative[5], sp, sym_cache)
        if matrix:
            rows = [
                [_parse_sympy_expr(cell.strip(), sp, sym_cache) for cell in row.split("&")]
                for row in matrix[2].split(r"\\")
            ]
            if 1 <= len(rows) <= 4 and all(
                len(row) == len(rows) and None not in row for row in rows
            ):
                definitions[matrix[1]] = sp.Matrix(rows)
                verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                continue
        if determinant and isinstance(definitions.get(determinant[1]), sp.MatrixBase):
            target = definitions[determinant[1]].det()
            answer = _parse_sympy_expr(determinant[2], sp, sym_cache)
        if trace_m and isinstance(definitions.get(trace_m[1]), sp.MatrixBase):
            target = definitions[trace_m[1]].trace()
            answer = _parse_sympy_expr(trace_m[2], sp, sym_cache)
        if target is not None and answer is not None:
            checked_any = True
            ok = sp.simplify(target - answer) == 0
            if not ok:
                earliest_idx = idx
            hint = "" if ok else ("请复核这个算子的计算。" if zh else "Recheck this operation.")
            verdicts.append(
                {"index": idx, "text": st, "status": "valid" if ok else "error", "hint": hint}
            )
            continue

        # 2a-bis. Deterministic SymPy definite & indefinite integral and limit verification
        integral_text = re.sub(r"\\(?:mathrm|text)\{\s*d\s*\}", "d", clean)
        integral_text = re.sub(r"\\[,;!]", " ", integral_text)
        def_int_ok = _verify_definite_integral_step(integral_text, sp, sym_cache)
        if def_int_ok is not None:
            checked_any = True
            if def_int_ok:
                verdicts.append({"index": idx, "text": st, "status": "valid", "hint": "", "confidence": 1.0})
            else:
                earliest_idx = idx
                earliest_cat = "algebra_slip"
                hint_msg = (
                    f"第 {idx} 步定积分求值不一致：请重新核对原函数与积分上下限代入差值。"
                    if zh
                    else f"Step {idx} definite integral value mismatches; re-check the antiderivative and integration bounds."
                )
                verdicts.append({
                    "index": idx,
                    "text": st,
                    "status": "error",
                    "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    "confidence": 1.0,
                })
            continue

        lim_ok = _verify_limit_step(clean, sp, sym_cache)
        if lim_ok is not None:
            checked_any = True
            if lim_ok:
                verdicts.append({"index": idx, "text": st, "status": "valid", "hint": "", "confidence": 1.0})
            else:
                earliest_idx = idx
                earliest_cat = "premise_misuse"
                hint_msg = (
                    f"第 {idx} 步极限求值有误：请核对未定式前提（如 0/0 或 ∞/∞）与趋近方向。"
                    if zh
                    else f"Step {idx} limit evaluation is incorrect; re-check indeterminate form conditions and limit direction."
                )
                verdicts.append({
                    "index": idx,
                    "text": st,
                    "status": "error",
                    "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    "confidence": 1.0,
                })
            continue

        int_m = _INDEF_INTEGRAL_STEP_RE.search(integral_text)
        if int_m and not re.search(r"(?:\\int|∫)\s*[_^]", clean):
            integrand_raw = int_m.group(1).strip()
            var_name = int_m.group(2).strip()
            antideriv_raw = _TRAILING_CONST_RE.sub("", int_m.group(3).strip()).strip()
            integrand_ex = _parse_sympy_expr(integrand_raw, sp, sym_cache)
            antideriv_ex = _parse_sympy_expr(antideriv_raw, sp, sym_cache)
            var_sym = sym_cache.get(var_name) or sp.Symbol(var_name, real=True)
            if integrand_ex is not None and antideriv_ex is not None:
                checked_any = True
                deriv_diff = sp.simplify(sp.trigsimp(sp.diff(antideriv_ex, var_sym) - integrand_ex))
                if deriv_diff == 0:
                    prev_expr = antideriv_ex
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": "", "confidence": 1.0})
                else:
                    earliest_idx = idx
                    earliest_cat = "algebra_slip"
                    hint_msg = (
                        f"第 {idx} 步不定积分原函数求导验算不一致：请对右边表达式求 d/d{var_name}，核对积分系数（如 1/a）或正负号。"
                        if zh
                        else f"Step {idx} antiderivative fails d/d{var_name} check; verify constant factors or signs."
                    )
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "error",
                        "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                        "confidence": 1.0,
                    })
                continue

        if _UNEVALUATED_CALCULUS_RE.search(clean):
            verdicts.append({"index": idx, "text": st, "status": "unverified", "hint": ""})
            continue

        # 2b. Check explicit equality `A = B` or chained equality `L = A = B = C` inside one step (BUG-56 + B8)
        lhs_label: str | None = None
        if "=" in clean and not clean.startswith("=") and "==" not in clean and "<=" not in clean and ">=" not in clean:
            raw_segs = [seg.strip() for seg in clean.split("=") if seg.strip()]
            if len(raw_segs) >= 3 and _is_assign_label(raw_segs[0]):
                lhs_label = raw_segs[0].strip()
                expr_segs = raw_segs[1:]
            else:
                expr_segs = raw_segs
            pairs_to_check: list[tuple[str, str]] = []
            if len(expr_segs) >= 2:
                first_is_label = len(expr_segs) == 2 and _is_assign_label(expr_segs[0])
                if not first_is_label:
                    pairs_to_check = [
                        (expr_segs[i], expr_segs[i + 1]) for i in range(len(expr_segs) - 1)
                    ]
                else:
                    lhs_label = expr_segs[0].strip()
                    clean = expr_segs[1].strip()
            if pairs_to_check:
                step_all_ok = True
                step_checked = False
                step_has_unparsed = False
                step_multi_var = False
                last_r_ex: Any | None = None
                last_r_meta: dict[str, Any] | None = None
                for lhs_s, rhs_s in pairs_to_check:
                    l_raw_ex = _parse_sympy_expr(lhs_s, sp, sym_cache)
                    r_raw_ex = _parse_sympy_expr(rhs_s, sp, sym_cache)
                    l_ex, l_meta = _parse_unit_or_sympy(
                        lhs_s,
                        sp,
                        sym_cache,
                        subject_id=subject_id,
                        exp_has_unit=exp_has_unit,
                        has_unit_ctx=has_unit_ctx,
                        exp_lhs=exp_lhs,
                        scalar_defs=scalar_defs,
                        var_si_defs=var_si_defs,
                    )
                    r_ex, r_meta = _parse_unit_or_sympy(
                        rhs_s,
                        sp,
                        sym_cache,
                        subject_id=subject_id,
                        exp_has_unit=exp_has_unit,
                        has_unit_ctx=has_unit_ctx,
                        exp_lhs=exp_lhs,
                        scalar_defs=scalar_defs,
                        var_si_defs=var_si_defs,
                    )
                    if l_ex is None or r_ex is None:
                        step_has_unparsed = True
                        continue
                    step_checked = True
                    has_unit_side = bool((l_meta and l_meta.get("has_unit")) or (r_meta and r_meta.get("has_unit")))
                    used_scalar_sub = bool(
                        l_raw_ex is None
                        or r_raw_ex is None
                        or l_raw_ex.free_symbols != l_ex.free_symbols
                        or r_raw_ex.free_symbols != r_ex.free_symbols
                        or (
                            scalar_defs
                            and (
                                (l_raw_ex.free_symbols and l_raw_ex != l_ex)
                                or (r_raw_ex.free_symbols and r_raw_ex != r_ex)
                            )
                        )
                    )
                    l_has_u = bool(l_meta and l_meta.get("has_unit"))
                    r_has_u = bool(r_meta and r_meta.get("has_unit"))
                    multi_var = (not has_unit_side) and len(l_ex.free_symbols | r_ex.free_symbols) >= 2
                    step_multi_var = step_multi_var or multi_var
                    if l_has_u and r_has_u:
                        eq_ok = _compare_parsed_quantities(l_ex, l_meta, r_ex, r_meta, sp)
                    elif has_unit_side:
                        u_meta = l_meta if l_has_u else r_meta
                        u_dim = tuple(u_meta.get("dim") or ()) if u_meta else ()
                        u_fam = u_meta.get("unit_family") if u_meta else None
                        has_prior_same_dim = any(
                            vv[1]
                            and vv[1].get("has_unit")
                            and tuple(vv[1].get("dim") or ()) == u_dim
                            and vv[1].get("unit_family") == u_fam
                            for vk, vv in var_values.items()
                            if vk != lhs_label
                        )
                        allow_labelled_shorthand = bool(
                            lhs_label is not None
                            and not l_has_u
                            and r_has_u
                            and var_values
                            and not has_prior_same_dim
                        )
                        if allow_labelled_shorthand:
                            eq_ok = _compare_parsed_quantities(l_ex, l_meta, r_ex, r_meta, sp)
                        else:
                            eq_ok = False
                    elif used_scalar_sub:
                        eq_ok = _compare_parsed_quantities(l_ex, l_meta, r_ex, r_meta, sp)
                    elif multi_var:
                        try:
                            diff_mv = sp.simplify(sp.expand(l_ex - r_ex))
                            if diff_mv != 0:
                                diff_mv = sp.simplify(sp.trigsimp(l_ex - r_ex))
                            eq_ok = diff_mv == 0
                        except Exception:  # noqa: BLE001
                            eq_ok = False
                    else:
                        eq_ok, _ = check_symbolic_equivalence(lhs_s, rhs_s)
                    if eq_ok is True:
                        last_r_ex = r_ex
                        last_r_meta = r_meta
                    else:
                        step_all_ok = False
                        break
                if step_checked:
                    checked_any = True
                    if step_all_ok and not step_has_unparsed and lhs_label is not None and lhs_label in var_values:
                        prev_v, prev_m, _ = var_values[lhs_label]
                        if not _compare_parsed_quantities(last_r_ex, last_r_meta, prev_v, prev_m, sp):
                            step_all_ok = False
                    unit_collision_2b = False
                    if (
                        step_all_ok
                        and not step_has_unparsed
                        and last_r_ex is not None
                        and last_r_meta is not None
                        and last_r_meta.get("has_unit")
                        and last_r_meta.get("dim") is not None
                    ):
                        cur_dim_2b = tuple(last_r_meta["dim"])
                        cur_fam_2b = last_r_meta.get("unit_family")
                        same_dim_vars_2b = [
                            (vk, vv)
                            for vk, vv in var_values.items()
                            if vk != lhs_label
                            and vv[1]
                            and vv[1].get("has_unit")
                            and tuple(vv[1].get("dim") or ()) == cur_dim_2b
                            and vv[1].get("unit_family") == cur_fam_2b
                        ]
                        if same_dim_vars_2b:
                            has_arith_2b, masked_2b = _has_binary_arithmetic(clean)
                            refs_same_2b = any(
                                re.search(
                                    rf"(?<![A-Za-z0-9_]){re.escape(vk)}(?![A-Za-z0-9_])",
                                    masked_2b,
                                )
                                for vk, _ in same_dim_vars_2b
                            )
                            matches_same_2b = any(
                                _compare_parsed_quantities(last_r_ex, last_r_meta, vx, vm, sp)
                                for _, (vx, vm, _) in same_dim_vars_2b
                            )
                            if (
                                not refs_same_2b
                                and not matches_same_2b
                                and (prev_meta is None or has_arith_2b or last_lhs_label is not None)
                            ):
                                use_exp_for_col = bool(
                                    exp_expr is not None
                                    and not getattr(exp_expr, "free_symbols", None)
                                    and exp_unit_meta is not None
                                    and exp_unit_meta.get("has_unit")
                                    and tuple(exp_unit_meta.get("dim") or ()) == cur_dim_2b
                                    and exp_unit_meta.get("unit_family") == cur_fam_2b
                                )
                                col_ex_2b = exp_expr if use_exp_for_col else last_r_ex
                                col_meta_2b = exp_unit_meta if use_exp_for_col else last_r_meta
                                col_vk_2b = _find_same_dim_collision_var(
                                    [vk for vk, _ in same_dim_vars_2b],
                                    var_values,
                                    clean,
                                    col_ex_2b,
                                    col_meta_2b,
                                    sp,
                                )
                                if col_vk_2b is not None:
                                    step_all_ok = False
                                    unit_collision_2b = True
                    if not step_all_ok:
                        earliest_idx = idx
                        hint_msg = (
                            (
                                f"第 {idx} 步单位或数值与前一步变量不一致，请核对单位换算（如 g 与 kg）及数值计算。"
                                if unit_collision_2b
                                else (
                                    f"第 {idx} 步多变量恒等变形不成立，请检查展开交叉项（如 2ab）、合并同类项或符号变化。"
                                    if step_multi_var
                                    else f"第 {idx} 步等号左右不相等，请检查数值运算、单位或展开合并。"
                                )
                            )
                            if zh
                            else (
                                f"Step {idx} quantity or unit contradicts the earlier variable assignment; re-check unit conversion."
                                if unit_collision_2b
                                else (
                                    f"Step {idx} multi-variable identity does not hold; check cross terms, factoring, or signs."
                                    if step_multi_var
                                    else f"Left and right sides in Step {idx} are not equal; check arithmetic, units, or algebraic expansion."
                                )
                            )
                        )
                        verdicts.append({
                            "index": idx,
                            "text": st,
                            "status": "error",
                            "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                            "confidence": 1.0,
                        })
                    elif step_has_unparsed:
                        # B8 fix: NEVER mark a chained equality valid if any link failed to parse!
                        verdicts.append({"index": idx, "text": st, "status": "unverified", "hint": ""})
                    else:
                        if lhs_label is not None:
                            first_idx = var_values[lhs_label][2] if lhs_label in var_values else idx
                            merged_meta = last_r_meta or (var_values[lhs_label][1] if lhs_label in var_values else None)
                            var_values[lhs_label] = (last_r_ex, merged_meta, first_idx)
                            if last_r_ex is not None and not last_r_ex.free_symbols:
                                scalar_defs[lhs_label] = last_r_ex
                            si_entry = _var_si_entry(merged_meta)
                            if si_entry is not None:
                                var_si_defs[lhs_label] = si_entry
                            last_lhs_label = lhs_label
                            last_unlabelled_clean = None
                        else:
                            prev_expr = last_r_ex
                            prev_meta = last_r_meta
                            prev_idx = idx
                            last_lhs_label = None
                            last_unlabelled_clean = clean
                        verdicts.append({"index": idx, "text": st, "status": "valid", "hint": "", "confidence": 1.0})
                    continue

        elif clean.startswith("="):
            clean = clean[1:].strip()

        # 2c. Standalone expression, labelled assignment `var = expr`, or `= expr`
        cur_ex, cur_meta = _parse_unit_or_sympy(
            clean,
            sp,
            sym_cache,
            subject_id=subject_id,
            exp_has_unit=exp_has_unit,
            has_unit_ctx=has_unit_ctx,
            exp_lhs=exp_lhs,
            scalar_defs=scalar_defs,
            var_si_defs=var_si_defs,
        )
        if lhs_label is not None and cur_ex is not None:
            if lhs_label in var_values:
                prev_v, prev_m, first_idx = var_values[lhs_label]
                checked_any = True
                if _compare_parsed_quantities(cur_ex, cur_meta, prev_v, prev_m, sp):
                    merged_meta = cur_meta or prev_m
                    var_values[lhs_label] = (cur_ex, merged_meta, first_idx)
                    if not cur_ex.free_symbols:
                        scalar_defs[lhs_label] = cur_ex
                    si_entry = _var_si_entry(merged_meta)
                    if si_entry is not None:
                        var_si_defs[lhs_label] = si_entry
                    last_lhs_label = lhs_label
                    last_unlabelled_clean = None
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                else:
                    earliest_idx = idx
                    hint_msg = (
                        f"第 {idx} 步变量 {lhs_label} 的计算结果与前一步不一致，请核对数值运算、单位或正负号。"
                        if zh
                        else f"Step {idx} value for {lhs_label} does not match the previous expression; re-check arithmetic, units, or signs."
                    )
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "error",
                        "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    })
                continue
            var_values[lhs_label] = (cur_ex, cur_meta, idx)
            if not cur_ex.free_symbols:
                scalar_defs[lhs_label] = cur_ex
            si_entry = _var_si_entry(cur_meta)
            if si_entry is not None:
                var_si_defs[lhs_label] = si_entry
            last_lhs_label = lhs_label
            last_unlabelled_clean = None
            verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
            continue

        if (
            lhs_label is None
            and cur_ex is not None
            and cur_meta is not None
            and cur_meta.get("has_unit")
            and cur_meta.get("dim") is not None
        ):
            cur_dim = tuple(cur_meta["dim"])
            cur_fam = cur_meta.get("unit_family")
            same_dim_vars = [
                (vk, vv)
                for vk, vv in var_values.items()
                if vv[1]
                and vv[1].get("has_unit")
                and tuple(vv[1].get("dim") or ()) == cur_dim
                and vv[1].get("unit_family") == cur_fam
            ]
            has_arith, masked_clean = _has_binary_arithmetic(clean)
            contradicts_same_dim = False
            if same_dim_vars and (prev_meta is None or has_arith or last_lhs_label is not None):
                if not has_arith:
                    contradicts_same_dim = not any(
                        _compare_parsed_quantities(cur_ex, cur_meta, var_ex, var_meta, sp)
                        for _, (var_ex, var_meta, _) in same_dim_vars
                    )
                else:
                    refs_any_same_dim = any(
                        re.search(rf"(?<![A-Za-z0-9_]){re.escape(vk)}(?![A-Za-z0-9_])", masked_clean)
                        for vk, _ in same_dim_vars
                    )
                    matches_any_same_dim = any(
                        _compare_parsed_quantities(cur_ex, cur_meta, var_ex, var_meta, sp)
                        for _, (var_ex, var_meta, _) in same_dim_vars
                    )
                    if not refs_any_same_dim and not matches_any_same_dim:
                        use_exp_col = bool(
                            exp_expr is not None
                            and not getattr(exp_expr, "free_symbols", None)
                            and exp_unit_meta is not None
                            and exp_unit_meta.get("has_unit")
                            and tuple(exp_unit_meta.get("dim") or ()) == cur_dim
                            and exp_unit_meta.get("unit_family") == cur_fam
                        )
                        col_ex = exp_expr if use_exp_col else cur_ex
                        col_meta = exp_unit_meta if use_exp_col else cur_meta
                        col_vk = _find_same_dim_collision_var(
                            [vk for vk, _ in same_dim_vars],
                            var_values,
                            clean,
                            col_ex,
                            col_meta,
                            sp,
                        )
                        if col_vk is not None:
                            contradicts_same_dim = True
            if contradicts_same_dim:
                checked_any = True
                earliest_idx = idx
                hint_msg = (
                    f"第 {idx} 步单位或数值与前一步变量不一致，请核对单位换算（如 g 与 kg）及数值计算。"
                    if zh
                    else f"Step {idx} quantity or unit contradicts the earlier variable assignment; re-check unit conversion."
                )
                verdicts.append({
                    "index": idx,
                    "text": st,
                    "status": "error",
                    "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    "confidence": 1.0,
                })
                continue

        if (
            cur_ex is not None
            and prev_expr is None
            and (idx == 1 and len(steps) > 1 or exp_expr is None)
        ):
            last_lhs_label = None
            last_unlabelled_clean = clean
            # B8 fix: Check Step 1 against question stem expression when stem explicitly supplies one!
            stem_expr = _extract_stem_expression(question, sp, sym_cache) if idx == 1 else None
            if stem_expr is not None and cur_ex.free_symbols == stem_expr.free_symbols:
                checked_any = True
                stem_ok = sp.simplify(sp.expand(cur_ex - stem_expr)) == 0
                if not stem_ok and exp_expr is not None and cur_ex.free_symbols == exp_expr.free_symbols:
                    stem_ok = sp.simplify(sp.expand(cur_ex - exp_expr)) == 0
                if not stem_ok:
                    earliest_idx = idx
                    earliest_cat = "reading_misread"
                    hint_msg = (
                        "第 1 步表达式与题干不一致，请重新核对题干中的原始式子与系数。"
                        if zh
                        else "Step 1 does not match the starting expression in the problem stem; re-check the given formula."
                    )
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "error",
                        "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    })
                    continue
            prev_expr = cur_ex
            prev_meta = cur_meta
            prev_idx = idx
            verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
            continue
        if cur_ex is not None and (prev_expr is not None or exp_expr is not None):
            last_lhs_label = None
            last_unlabelled_clean = clean
            ref_ex = prev_expr if prev_expr is not None else exp_expr
            if ref_ex is not None and cur_ex.free_symbols == ref_ex.free_symbols:
                checked_any = True
                if prev_expr is None and exp_unit_meta and cur_meta:
                    ok = _compare_parsed_quantities(cur_ex, cur_meta, exp_expr, exp_unit_meta, sp)
                elif prev_meta and cur_meta:
                    ok = _compare_parsed_quantities(cur_ex, cur_meta, prev_expr, prev_meta, sp)
                elif (
                    prev_meta and prev_meta.get("has_unit") and not (cur_meta and cur_meta.get("has_unit"))
                ) or (
                    prev_expr is not None
                    and not (prev_meta and prev_meta.get("has_unit"))
                    and bool(cur_meta and cur_meta.get("has_unit"))
                ):
                    ok = False
                else:
                    diff_ex = sp.simplify(cur_ex - ref_ex)
                    try:
                        ok = (diff_ex == 0) or (not cur_ex.free_symbols and abs(complex(diff_ex.evalf())) < 1e-6)
                    except Exception:  # noqa: BLE001
                        ok = diff_ex == 0
                if ok:
                    prev_expr = cur_ex
                    prev_meta = cur_meta or prev_meta
                    prev_idx = idx
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                else:
                    earliest_idx = idx
                    if has_calculus_ctx:
                        hint_msg = (
                            f"第 {idx} 步的化简/求导结果发生偏差，请检查是否漏乘内层导数系数、错算常数项或符号变号。"
                            if zh
                            else f"Step {idx} deviates from the target expression; check inner derivative factors, constants, or signs."
                        )
                    else:
                        hint_msg = (
                            f"第 {idx} 步的计算结果与目标不一致，请核对数值运算、单位换算或正负号。"
                            if zh
                            else f"Step {idx} result deviates from the target; re-check arithmetic, units, or signs."
                        )
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "error",
                        "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    })
                continue

        verdicts.append({"index": idx, "text": st, "status": "unverified", "hint": ""})

    target_var_label: str | None = None
    if exp_lhs and exp_lhs in var_values:
        target_var_label = exp_lhs
    elif not exp_lhs:
        if last_lhs_label is not None and last_lhs_label in var_values:
            target_var_label = last_lhs_label
        if (
            exp_unit_meta
            and exp_unit_meta.get("has_unit")
            and exp_unit_meta.get("dim") is not None
            and (prev_meta is None or last_lhs_label is None)
        ):
            exp_dim = tuple(exp_unit_meta["dim"])
            exp_fam = exp_unit_meta.get("unit_family")
            last_matches_dim = bool(
                target_var_label is not None
                and var_values[target_var_label][1]
                and var_values[target_var_label][1].get("has_unit")
                and tuple(var_values[target_var_label][1].get("dim") or ()) == exp_dim
                and var_values[target_var_label][1].get("unit_family") == exp_fam
            )
            if not last_matches_dim:
                same_dim_targets = [
                    vk
                    for vk, vv in var_values.items()
                    if vv[1]
                    and vv[1].get("has_unit")
                    and tuple(vv[1].get("dim") or ()) == exp_dim
                    and vv[1].get("unit_family") == exp_fam
                ]
                masked_trail = (
                    _mask_numeric_unit_tokens(last_unlabelled_clean)
                    if last_lhs_label is None and last_unlabelled_clean
                    else ""
                )
                trailing_refs_same_dim = bool(
                    masked_trail
                    and any(
                        re.search(
                            rf"(?<![A-Za-z0-9_]){re.escape(vk)}(?![A-Za-z0-9_])",
                            masked_trail,
                        )
                        for vk in same_dim_targets
                    )
                )
                if len(same_dim_targets) == 1 and prev_meta is None:
                    target_var_label = same_dim_targets[0]
                elif (
                    same_dim_targets
                    and exp_expr is not None
                    and not exp_expr.free_symbols
                    and not trailing_refs_same_dim
                    and not any(
                        _compare_parsed_quantities(
                            var_values[vk][0], var_values[vk][1], exp_expr, exp_unit_meta, sp
                        )
                        for vk in same_dim_targets
                    )
                ):
                    target_var_label = _find_same_dim_collision_var(
                        same_dim_targets,
                        var_values,
                        last_unlabelled_clean,
                        exp_expr,
                        exp_unit_meta,
                        sp,
                    )

    if (
        earliest_idx is None
        and target_var_label is not None
        and target_var_label in var_values
        and exp_expr is not None
        and not exp_expr.free_symbols
    ):
        final_ex, final_meta, assign_idx = var_values[target_var_label]
        if final_ex is not None and not final_ex.free_symbols:
            checked_any = True
            if not _compare_parsed_quantities(final_ex, final_meta, exp_expr, exp_unit_meta, sp):
                earliest_idx = assign_idx
                hint_msg = (
                    f"第 {assign_idx} 步列式或单位计算与最终目标不一致，请核对已知量、系数或单位换算。"
                    if zh
                    else f"Step {assign_idx} expression or unit does not match the target quantity; re-check values, factors, or units."
                )
                verdicts[assign_idx - 1] = {
                    "index": assign_idx,
                    "text": steps[assign_idx - 1],
                    "status": "error",
                    "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                    "confidence": 1.0,
                }
                for rest_i in range(assign_idx, len(verdicts)):
                    verdicts[rest_i] = {
                        "index": rest_i + 1,
                        "text": steps[rest_i],
                        "status": "unverified",
                        "hint": (
                            f"待先修正第 {assign_idx} 步后再顺推重算。"
                            if zh
                            else f"Recompute after fixing Step {assign_idx}."
                        ),
                    }
    elif (
        earliest_idx is None
        and last_lhs_label is None
        and prev_expr is not None
        and prev_idx is not None
        and not prev_expr.free_symbols
        and exp_expr is not None
        and not exp_expr.free_symbols
        and not exp_lhs
        and (prev_meta is not None or exp_unit_meta is not None)
    ):
        checked_any = True
        if not _compare_parsed_quantities(prev_expr, prev_meta, exp_expr, exp_unit_meta, sp):
            earliest_idx = prev_idx
            hint_msg = (
                f"第 {prev_idx} 步数值或单位计算与最终目标不一致，请核对数值或单位换算。"
                if zh
                else f"Step {prev_idx} value or unit does not match the target quantity; re-check arithmetic or units."
            )
            verdicts[prev_idx - 1] = {
                "index": prev_idx,
                "text": steps[prev_idx - 1],
                "status": "error",
                "hint": _scrub_spoiler(hint_msg, expected_answer, zh=zh),
                "confidence": 1.0,
            }
            for rest_i in range(prev_idx, len(verdicts)):
                verdicts[rest_i] = {
                    "index": rest_i + 1,
                    "text": steps[rest_i],
                    "status": "unverified",
                    "hint": (
                        f"待先修正第 {prev_idx} 步后再顺推重算。"
                        if zh
                        else f"Recompute after fixing Step {prev_idx}."
                    ),
                }

    if not checked_any:
        return None

    if earliest_idx is not None:
        socratic = (
            f"第 1~{earliest_idx - 1} 步方向正确，问题出在第 {earliest_idx} 步：{verdicts[earliest_idx - 1]['hint']}"
            if earliest_idx > 1 and zh
            else (
                verdicts[0]["hint"]
                if zh
                else f"Steps 1..{earliest_idx - 1} look good; check Step {earliest_idx}: {verdicts[earliest_idx - 1]['hint']}"
            )
        )
        return {
            "steps": _with_confidence(verdicts, default_conf=1.0),
            "earliest_error_step": earliest_idx,
            "earliest_error_index": earliest_idx - 1,
            "earliest_error_text": steps[earliest_idx - 1],
            "error_category": earliest_cat,
            "socratic_followup": _scrub_spoiler(socratic, expected_answer, zh=zh),
            "all_valid": False,
            "verification_tier": "deterministic_sympy",
            "protocol_version": "processbench_v1",
        }

    if any(item["status"] == "unverified" for item in verdicts):
        return None
    return {
        "steps": _with_confidence(verdicts, default_conf=1.0),
        "earliest_error_step": None,
        "earliest_error_index": None,
        "earliest_error_text": "",
        "error_category": "complete",
        "socratic_followup": "各步推导均经符号引擎核验通过！" if zh else "All derivation steps verified!",
        "all_valid": True,
        "verification_tier": "deterministic_sympy",
        "protocol_version": "processbench_v1",
    }


def classify_step_k_misconception(
    question: str,
    earliest_error_text: str,
    error_category: str,
    *,
    hint_text: str = "",
    language: str = "zh",
) -> dict[str, str]:
    """SYN-02: Deterministically map a Step-k derivation break to the canonical 8-code MISCONCEPTION_TAXONOMY."""
    from .misconceptions import MISCONCEPTION_TAXONOMY

    zh = (language or "zh").lower().startswith("zh")
    combined = f"{question or ''} {earliest_error_text or ''} {hint_text or ''}".lower()
    cat = (error_category or "").strip().lower()

    code = "formula_misapplied"
    if any(k in combined for k in ("上下限", "定积分", "bounds", "limits of integration")) or (
        any(k in combined for k in ("\\int", "∫", "积分", "integral"))
        and any(k in combined for k in ("_0", "_1", "^{", "换元", "substit"))
    ):
        code = "integral_bounds_not_updated"
    elif any(k in combined for k in ("u =", "u=", "du =", "du=", "换元微分", "differential mismatch")) or (
        any(k in combined for k in ("\\int", "∫", "积分", "integral"))
    ):
        code = "coefficient_dropped"
    elif any(k in combined for k in ("充要", "必要", "充分", "逆命题", "converse", "necessary", "sufficient")):
        code = "converse_confusion"
    elif cat == "premise_misuse" or any(k in combined for k in ("\\lim", "极限", "定义域", "连续", "domain", "limit")):
        code = "domain_boundary_omitted"
    elif any(k in combined for k in ("链式", "内层导数", "chain rule", "inner derivative")) or (
        any(k in combined for k in ("d/dx", "求导", "导数", "derivative", "f'(x)"))
        and bool(re.search(r"(?:sin|cos|exp|ln|e\^)\s*\(?\s*\d+\s*[a-z]", combined))
    ):
        code = "chain_rule_missing_inner"
    elif any(k in combined for k in ("sin", "cos", "tan", "三角")) and any(
        k in combined for k in ("求导", "导数", "'", "deriv", "diff")
    ):
        if "cos" in combined and "-" not in (earliest_error_text or ""):
            code = "sign_inversion"
        else:
            code = "trig_function_swap"
    elif any(k in combined for k in ("移项", "正负号", "反号", "sign", "transposition")):
        code = "sign_inversion"
    elif cat == "algebra_slip":
        code = "sign_inversion" if "=" in (earliest_error_text or "") else "formula_misapplied"

    meta = MISCONCEPTION_TAXONOMY.get(code) or MISCONCEPTION_TAXONOMY["formula_misapplied"]
    return {
        "code": code,
        "tag": meta["tag_zh" if zh else "tag_en"],
        "reason": meta["reason_zh" if zh else "reason_en"],
        "bridge": meta["bridge_zh" if zh else "bridge_en"],
    }


def _enrich_step_result_with_synergy(
    result: dict[str, Any],
    *,
    question: str,
    language: str,
) -> dict[str, Any]:
    """Attach SYN-02 detected_misconception and SymPy recommended_isomorphic_variant when a Step-k error exists."""
    from .misconceptions import MISCONCEPTION_TAXONOMY

    earliest_step = result.get("earliest_error_step")
    if earliest_step is None or result.get("all_valid"):
        return {
            **result,
            "detected_misconception": None,
            "recommended_isomorphic_variant": None,
        }
    zh = (language or "zh").lower().startswith("zh")
    plugin_code = str(result.get("misconception_code") or "").strip()
    if plugin_code and plugin_code in MISCONCEPTION_TAXONOMY:
        meta = MISCONCEPTION_TAXONOMY[plugin_code]
        detected = {
            "code": plugin_code,
            "tag": meta["tag_zh" if zh else "tag_en"],
            "reason": meta["reason_zh" if zh else "reason_en"],
            "bridge": meta["bridge_zh" if zh else "bridge_en"],
        }
    else:
        hint_text = ""
        steps_list = result.get("steps") or []
        if isinstance(earliest_step, int) and 1 <= earliest_step <= len(steps_list):
            hint_text = str(steps_list[earliest_step - 1].get("hint") or "")
        detected = classify_step_k_misconception(
            question,
            str(result.get("earliest_error_text") or ""),
            str(result.get("error_category") or "algebra_slip"),
            hint_text=hint_text,
            language=language,
        )
    return {
        **result,
        "detected_misconception": detected,
        "recommended_isomorphic_variant": None,
    }


def _normalize_stem_step_result(
    stem_res: dict[str, Any],
    steps: list[str],
    *,
    expected_answer: str = "",
    zh: bool = True,
) -> dict[str, Any]:
    """Normalize plugin `dispatch_stem_steps` payloads to canonical ProcessBench + Track 0A/0C shape."""
    out = dict(stem_res)
    es = out.get("earliest_error_step")
    index = out.get("earliest_error_index")
    if index is not None:
        if type(index) is not int or not 0 <= index < len(steps):
            return unverified_derivation(steps, zh=zh)
        if "earliest_error_step" not in out:
            es = index + 1
        elif es != index + 1:
            return unverified_derivation(steps, zh=zh)
    if es is None:
        if out.get("all_valid", out.get("verified_all")) is not True:
            return unverified_derivation(steps, zh=zh)
    elif not is_step_number(es, len(steps)) or out.get("all_valid", False) is not False:
        return unverified_derivation(steps, zh=zh)

    out["earliest_error_step"] = es
    out["earliest_error_index"] = (es - 1) if es is not None else None
    out["all_valid"] = es is None

    tier = str(out.get("verification_tier") or "").strip()
    if tier == "partial_valid" or not tier:
        tier = "heuristic"
    out["verification_tier"] = tier
    out["misconception_code"] = str(out.get("misconception_code") or "").strip()

    if es is not None and not out.get("earliest_error_text"):
        out["earliest_error_text"] = steps[es - 1]
    elif es is None:
        out.setdefault("earliest_error_text", "")

    if not out.get("error_category"):
        out["error_category"] = "complete" if out["all_valid"] else "algebra_slip"

    if not out.get("socratic_followup"):
        raw_detail = str(out.get("details") or "")
        out["socratic_followup"] = _scrub_spoiler(raw_detail, expected_answer, zh=zh)
    else:
        out["socratic_followup"] = _scrub_spoiler(str(out["socratic_followup"]), expected_answer, zh=zh)

    if isinstance(out.get("steps"), list):
        out["steps"] = [
            {**item, "hint": _scrub_spoiler(str(item.get("hint") or ""), expected_answer, zh=zh)}
            for item in out["steps"]
        ]
    else:
        err_map: dict[int, str] = {}
        for err in out.get("errors") or []:
            if isinstance(err, dict) and err.get("step_index") is not None:
                try:
                    err_map[int(err["step_index"]) + 1] = str(err.get("detail") or "")
                except (TypeError, ValueError):
                    pass
        verdicts: list[dict[str, Any]] = []
        for idx, st in enumerate(steps, start=1):
            if es is None:
                status = "valid" if out["all_valid"] else "unverified"
                hint = ""
            elif idx < es:
                status = "valid"
                hint = ""
            elif idx == es:
                status = "error"
                hint = _scrub_spoiler(
                    err_map.get(idx) or str(out.get("details") or ""),
                    expected_answer,
                    zh=zh,
                )
            else:
                status = "unverified"
                hint = f"待先修正第 {es} 步。" if zh else f"Fix Step {es} first."
            verdicts.append({"index": idx, "text": st, "status": status, "hint": hint})
        out["steps"] = _with_confidence(verdicts, default_conf=1.0 if tier.startswith("stem_") else 0.7)

    out.setdefault("protocol_version", "processbench_v1")
    return out


def _resolve_domain_step_tier(subject_id: str, verifier_plugin: str, ck_prefix: str) -> str:
    sid = (subject_id or "").strip()
    vp = (verifier_plugin or "").strip()
    ck = (ck_prefix or "").strip()
    if sid in ("j_phys", "h_phys") or vp == "physics" or ck == "physics":
        return "stem_physics"
    if sid in ("j_chem", "h_chem") or vp == "chemistry" or ck == "chemistry":
        return "stem_chemistry"
    if sid == "h_bio" or vp == "biology" or ck == "biology":
        return "stem_biology"
    if sid == "u_linalg" or vp == "u_linalg" or ck == "u_linalg":
        return "stem_univ_linalg"
    if sid == "u_prob" or vp == "u_prob" or ck == "u_prob":
        return "stem_univ_prob"
    if sid == "u_calc" or vp == "u_calc" or ck == "u_calc":
        return "stem_univ_calc"
    if sid in ("j_math", "h_math") or vp == "math_school" or ck == "math_school":
        return "stem_math_school"
    return ""


async def verify_derivation_steps(
    steps_text: str,
    *,
    expected_answer: str = "",
    question: str = "",
    language: str = "zh",
    allow_llm: bool = True,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any]:
    """Verify multi-step student work and pinpoint the earliest error step without spoiling."""
    zh = (language or "zh").lower().startswith("zh")
    steps = split_derivation_steps(steps_text)
    if not steps:
        raise ValueError("Please provide at least one derivation step to check.")
    check_step_limit(steps, zh=zh)

    import asyncio

    from .stem_verifiers import _has_strict_matrix_syntax, dispatch_stem_steps, normalize_checker_name

    sid = (subject_id or "").strip()
    vp = (verifier_plugin or "").strip()
    ck_prefix, _ = normalize_checker_name(checker)
    has_strict_matrix = _has_strict_matrix_syntax(f"{question}\n{steps_text}")
    is_linalg_or_matrix = (
        has_strict_matrix
        or sid == "u_linalg"
        or vp == "u_linalg"
        or ck_prefix == "u_linalg"
    )
    is_domain_plugin = (
        sid in {"j_chem", "h_chem", "j_phys", "h_phys", "h_bio", "u_prob", "u_calc"}
        or vp in {"chemistry", "physics", "biology", "u_prob", "u_calc", "univ_stem"}
        or ck_prefix in {"chemistry", "physics", "biology", "u_prob", "u_calc"}
        or bool(checker)
    )

    # Branch 1 (UL-P0-2): Noncommutative matrices / u_linalg MUST bypass commuting scalar Section 2b/2c.
    if is_linalg_or_matrix:
        stem_det = await asyncio.to_thread(
            dispatch_stem_steps,
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=sid,
            verifier_plugin=vp,
            checker=checker,
            language=language,
        )
        if isinstance(stem_det, dict) and (
            stem_det.get("all_valid") is False
            or stem_det.get("earliest_error_step") is not None
            or stem_det.get("verified_all") is True
        ):
            norm_res = _normalize_stem_step_result(stem_det, steps, expected_answer=expected_answer, zh=zh)
            return _enrich_step_result_with_synergy(norm_res, question=question, language=language)

    # Branch 2 (HC-P0-2 + j_chem Defect J): Domain plugins run before/alongside scalar SymPy;
    # if both detect an error, take the strictly earlier `earliest_error_step`.
    elif is_domain_plugin:
        stem_det = await asyncio.to_thread(
            dispatch_stem_steps,
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=sid,
            verifier_plugin=vp,
            checker=checker,
            language=language,
        )
        det = await asyncio.to_thread(
            _verify_steps_deterministic,
            steps,
            expected_answer=expected_answer,
            question=question,
            zh=zh,
            subject_id=sid,
        )
        norm_stem = (
            _normalize_stem_step_result(stem_det, steps, expected_answer=expected_answer, zh=zh)
            if isinstance(stem_det, dict)
            else None
        )
        stem_err = norm_stem.get("earliest_error_step") if norm_stem else None
        det_err = det.get("earliest_error_step") if isinstance(det, dict) else None

        if stem_err is not None and det_err is not None:
            chosen = norm_stem if stem_err <= det_err else det
            return _enrich_step_result_with_synergy(chosen, question=question, language=language)
        if norm_stem is not None and (stem_err is not None or norm_stem.get("all_valid") is False):
            return _enrich_step_result_with_synergy(norm_stem, question=question, language=language)
        if isinstance(det, dict) and (det_err is not None or det.get("all_valid") is False):
            return _enrich_step_result_with_synergy(det, question=question, language=language)
        if isinstance(det, dict) and det.get("all_valid") is True:
            if norm_stem is not None and str(norm_stem.get("verification_tier") or "").startswith("stem_"):
                det = {**det, "verification_tier": norm_stem["verification_tier"]}
            else:
                domain_tier = _resolve_domain_step_tier(sid, vp, ck_prefix)
                if domain_tier:
                    det = {**det, "verification_tier": domain_tier}
            return _enrich_step_result_with_synergy(det, question=question, language=language)
        if (
            norm_stem is not None
            and isinstance(stem_det, dict)
            and norm_stem.get("all_valid") is True
            and stem_det.get("verified_all") is True
        ):
            return _enrich_step_result_with_synergy(norm_stem, question=question, language=language)

    # Branch 3: General school math / untagged symbolic derivations
    else:
        det = await asyncio.to_thread(
            _verify_steps_deterministic,
            steps,
            expected_answer=expected_answer,
            question=question,
            zh=zh,
            subject_id=sid,
        )
        if det is not None:
            if det.get("earliest_error_step") is not None and not det.get("misconception_code"):
                stem_probe = await asyncio.to_thread(
                    dispatch_stem_steps,
                    steps,
                    expected_answer=expected_answer,
                    question=question,
                    subject_id=sid,
                    verifier_plugin=vp,
                    checker=checker,
                    language=language,
                )
                if (
                    isinstance(stem_probe, dict)
                    and stem_probe.get("earliest_error_step") == det.get("earliest_error_step")
                    and stem_probe.get("misconception_code")
                ):
                    det = {**det, "misconception_code": stem_probe["misconception_code"]}
            return _enrich_step_result_with_synergy(det, question=question, language=language)

        stem_det = await asyncio.to_thread(
            dispatch_stem_steps,
            steps,
            expected_answer=expected_answer,
            question=question,
            subject_id=sid,
            verifier_plugin=vp,
            checker=checker,
            language=language,
        )
        if isinstance(stem_det, dict) and (
            stem_det.get("all_valid") is False
            or stem_det.get("earliest_error_step") is not None
            or stem_det.get("verified_all") is True
        ):
            norm_res = _normalize_stem_step_result(stem_det, steps, expected_answer=expected_answer, zh=zh)
            return _enrich_step_result_with_synergy(norm_res, question=question, language=language)

    if allow_llm:
        from .closed_loop_engine import PracticeModelError, _call_llm_json

        numbered = "\n".join(f"Step {i}: {s}" for i, s in enumerate(steps, start=1))
        sys_p = (
            "你是严格遵循 ProcessBench 标准的逐行推导诊断教练。\n"
            "任务：逐行核验学生的推导或代码步骤，找出**第一个出错的步骤编号** `earliest_error_step`（从 1 开始；若全部正确则为 null）。\n"
            "全部正确时必须同时返回 null 和 error_category=complete。否则类别只能是 reading_misread、premise_misuse 或 algebra_slip。\n"
            "铁律：严禁泄露最终标准答案或替学生写出后续步骤 k+1..N！对出错的第 k 步只给 1 句苏格拉底式纠偏提示。\n"
            '严格只输出 JSON：{"earliest_error_step":2,"error_category":"premise_misuse",'
            '"step_hint":"针对第k步的1句不剧透提示","socratic_followup":"1句启发追问"}'
            if zh
            else "You are a ProcessBench step-level verifier. Identify the 1-indexed `earliest_error_step` (or null if all steps are valid). "
            "Pair null only with error_category=complete. Otherwise use reading_misread, premise_misuse, or algebra_slip. "
            "NEVER reveal the final answer or solve steps k+1..N; give only a 1-sentence Socratic hint for step k.\n"
            'Return ONLY JSON: {"earliest_error_step":2,"error_category":"premise_misuse","step_hint":"...","socratic_followup":"..."}'
        )
        usr_p = (
            f"题目：{question}\n参考答案（仅供后台比对，严禁在提示中写出）：{expected_answer}\n"
            f"学生分步推导：\n{numbered}"
        )
        try:
            llm_res = await _call_llm_json(sys_p, usr_p, timeout_sec=_resolve_step_verifier_timeout())
        except (TimeoutError, PracticeModelError):
            llm_res = None
        if valid_step_diagnosis(llm_res, len(steps)):
            es = llm_res["earliest_error_step"]
            raw_cat = llm_res["error_category"]
            step_hint = _scrub_spoiler(str(llm_res.get("step_hint") or ""), expected_answer, zh=zh)
            followup = _scrub_spoiler(str(llm_res.get("socratic_followup") or step_hint), expected_answer, zh=zh)
            verdicts = []
            for idx, st in enumerate(steps, start=1):
                if es is None or idx < es:
                    verdicts.append({"index": idx, "text": st, "status": "valid", "hint": ""})
                elif idx == es:
                    verdicts.append({"index": idx, "text": st, "status": "error", "hint": step_hint})
                else:
                    verdicts.append({
                        "index": idx,
                        "text": st,
                        "status": "unverified",
                        "hint": f"待先修正第 {es} 步。" if zh else f"Fix Step {es} first.",
                    })
            llm_conf = min(0.95, llm_res.get("confidence", 0.78))
            return _enrich_step_result_with_synergy(
                {
                    "steps": _with_confidence(verdicts, default_conf=llm_conf),
                    "earliest_error_step": es,
                    "earliest_error_index": (es - 1) if es is not None else None,
                    "earliest_error_text": steps[es - 1] if es else "",
                    "error_category": raw_cat,
                    "socratic_followup": followup,
                    "all_valid": es is None,
                    "verification_tier": "processbench_llm",
                    "protocol_version": "processbench_v1",
                },
                question=question,
                language=language,
            )

    return unverified_derivation(steps, zh=zh)


def unverified_derivation(steps: list[str], *, zh: bool) -> dict[str, Any]:
    return {
        "steps": [
            {"index": i, "text": step, "status": "unverified", "hint": "", "confidence": 0.0}
            for i, step in enumerate(steps, start=1)
        ],
        "earliest_error_step": None,
        "earliest_error_index": None,
        "earliest_error_text": "",
        "error_category": "unverified",
        "socratic_followup": (
            "暂时无法核验这些步骤，请补充推导依据或稍后重试。"
            if zh else "These steps could not be verified. Add the missing reasoning or try again."
        ),
        "all_valid": False,
        "verification_tier": "heuristic",
        "protocol_version": "processbench_v1",
        "detected_misconception": None,
        "recommended_isomorphic_variant": None,
    }


def _run_verify_derivation_steps_sync(
    steps_text: str,
    *,
    expected_answer: str = "",
    question: str = "",
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any]:
    """Safely run async `verify_derivation_steps(..., allow_llm=False)` from sync/worker threads."""
    coro = verify_derivation_steps(
        steps_text,
        expected_answer=expected_answer,
        question=question,
        language=language,
        allow_llm=False,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result(timeout=15)


def diagnose_ink_lasso_handwriting(
    recognized_steps: str,
    *,
    expected_answer: str = "",
    question: str = "",
    material_id: str = "",
    page: int = 0,
    db_path: Path | None = None,
    stage_to_inbox: bool = False,
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any]:
    """SYN-16: Diagnose handwritten Ink-Lasso derivation steps with offline SymPy & zero-spoiler guard."""
    from deeptutor.services.practice.card_inbox import stage_card_to_inbox

    zh = (language or "zh").lower().startswith("zh")
    audit = _run_verify_derivation_steps_sync(
        recognized_steps,
        expected_answer=expected_answer,
        question=question,
        language=language,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )
    # Codex v19 #12: Read canonical `earliest_error_step`, `earliest_error_text`, `error_category`,
    # and `all_valid` returned by `verify_derivation_steps` so a rejected draft NEVER displays
    # "no algebraic step break detected" or skips staging!
    raw_err_step = audit.get("earliest_error_step")
    if raw_err_step is None:
        raw_err_step = audit.get("first_error_step")
    first_err_step = raw_err_step if is_step_number(raw_err_step, len(audit.get("steps") or [])) else None
    all_valid = audit.get("all_valid")
    verif_tier = str(audit.get("verification_tier") or "")
    if verif_tier == "partial_valid":
        verif_tier = "heuristic"
        audit["verification_tier"] = verif_tier
    has_step_error = first_err_step is not None and all_valid is False
    first_err_text = str(audit.get("earliest_error_text") or audit.get("first_error_text") or "")
    first_err_cat = str(audit.get("error_category") or audit.get("first_error_category") or "")

    misconception: dict[str, str] = {}
    if has_step_error:
        step_label = first_err_step
        audit_mc = audit.get("detected_misconception")
        misconception = (
            dict(audit_mc)
            if isinstance(audit_mc, dict) and audit_mc.get("code")
            else classify_step_k_misconception(
                question or recognized_steps[:80],
                first_err_text,
                first_err_cat or "algebra",
                language=language,
            )
        )
        cat_label = (
            misconception.get("tag")
            or misconception.get("label")
            or first_err_cat
            or ("代数变形偏差" if zh else "algebraic inconsistency")
        )
        hint = (
            f"请回到第 {step_label} 步重新检查符号变换与等式守恒（误区类别：{cat_label}），先尝试自己修正这一步。"
            if zh
            else f"Re-check Step {step_label} for algebraic/sign consistency ({cat_label}) before proceeding."
        )
    elif all_valid is not True:
        hint = (
            "未检测到代数断裂，但现有信息不足以核验推导。请补充每步依据后重试。"
            if zh else "No algebraic step break detected. The steps remain unverified. Add reasoning and try again."
        )
    else:
        hint = (
            "目前手写推导各步未检测到代数断裂，可核对边界条件并尝试口述每步依据。"
            if zh
            else "No algebraic step break detected in your draft; verify boundary conditions and state each justification."
        )

    # Zero-spoiler audit: guarantee expected_answer is NEVER leaked in the Socratic hint!
    leak_check = (
        detect_runtime_answer_leakage(hint, expected_answer=expected_answer, language=language)
        if expected_answer.strip()
        else {"leaked": False}
    )
    if has_step_error and leak_check.get("leaked"):
        hint = (
            f"第 {first_err_step} 步存在关键转换偏差，请核对等号两侧的运算法则后重新化简。"
            if zh
            else f"Check the transformation rule at Step {first_err_step} and simplify both sides again."
        )

    staged_draft_id = ""
    if stage_to_inbox and db_path is not None and has_step_error:
        step_label = first_err_step
        staged = stage_card_to_inbox(
            db_path,
            question=(
                f"【手写诊错 · 第 {step_label} 步】原题：{question[:100] or recognized_steps[:80]}"
                if zh
                else f"[Handwriting Step-{step_label} Drill] {question[:100] or recognized_steps[:80]}"
            ),
            correct_answer=expected_answer or "Correct the Step-k transformation",
            explanation=hint,
            source_kind="reading",
            material_id=material_id,
            locator=int(page or 0),
        )
        staged_draft_id = str(staged.get("draft_id") or "")

    return {
        "synergy_id": "SYN-16",
        "step_audit": audit,
        "all_valid": bool(all_valid) if all_valid is not None else (not has_step_error),
        "earliest_error_step": first_err_step,
        "earliest_error_index": (first_err_step - 1) if first_err_step is not None else None,
        "first_error_step": first_err_step,
        "earliest_error_text": first_err_text,
        "error_category": first_err_cat,
        "misconception_code": misconception.get("code") or str(audit.get("misconception_code") or ""),
        "misconception": misconception,
        "verification_tier": verif_tier,
        "zero_spoiler_hint": hint,
        "spoiler_leaked": False,
        "staged_draft_id": staged_draft_id,
    }
