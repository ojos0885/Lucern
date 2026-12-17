"""Permanent STEM Atlas Content Invariants (INV-1 ~ INV-7) & Baseline Exemptions.

Shared single source of truth used by:
- ``deeptutor.learning.atlas.quality_gate`` (QG-3b / QG-7 CI gates)
- ``scripts/audit_mastery_all10.py`` (full 10-subject L0..L10 deterministic audit)
- ``tests/learning/test_stem_atlas_invariants.py`` (permanent CI regression tests)
"""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
import gzip
import itertools
import json
import math
from pathlib import Path
import re
from typing import Any

from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.services.practice.stem_verifiers import chemistry as chem_verifier
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer
from deeptutor.services.practice.stem_verifiers import physics as phys_verifier

from .loader import AtlasRegistry, _preprocess_js_ternary, _safe_ast_eval_expr

ALL_10_SUBJECTS: tuple[str, ...] = (
    "j_math",
    "j_phys",
    "j_chem",
    "h_math",
    "h_phys",
    "h_chem",
    "h_bio",
    "u_calc",
    "u_linalg",
    "u_prob",
)

# ---------------------------------------------------------------------------
# Baseline exemptions for uncleaned L3..L7 banks during Boost 1 -> Boost 6.
# As each subject is cleaned in Boost 2..6, remove its subject_id from the
# relevant set to turn that invariant into a zero-tolerance hard block.
# Note: INV-7 (source_slices), loader.py LaTeX subscript protection, kit_v2,
# and L1 visualizer_binding have ZERO exemptions (hard-blocking in Boost 1).
# ---------------------------------------------------------------------------
_CLEANED_SUBJECTS: frozenset[str] = frozenset(
    {"h_phys", "j_phys", "u_calc", "u_linalg", "u_prob", "h_bio", "h_math", "j_math"}
)
_UNEXEMPTED_BASELINE: frozenset[str] = frozenset(
    s for s in ALL_10_SUBJECTS if s not in _CLEANED_SUBJECTS
)

INVARIANT_BASELINE_EXEMPTIONS: dict[str, frozenset[str]] = {
    "INV-1": _UNEXEMPTED_BASELINE,
    "INV-2": _UNEXEMPTED_BASELINE,
    "INV-3": _UNEXEMPTED_BASELINE,
    "INV-4": _UNEXEMPTED_BASELINE,
    "INV-5": _UNEXEMPTED_BASELINE,
    "INV-6": _UNEXEMPTED_BASELINE,
    "INV-7": frozenset(),  # ZERO exemptions — hard-blocking immediately!
}


def is_invariant_exempt(invariant_id: str, subject_id: str) -> bool:
    """Return True if ``subject_id`` is still in the pre-cleanup baseline exemption list."""
    return str(subject_id or "").strip() in INVARIANT_BASELINE_EXEMPTIONS.get(invariant_id, frozenset())


# ---------------------------------------------------------------------------
# INV-7: Canonical per-subject source_slices book_id whitelist
# ---------------------------------------------------------------------------
SOURCE_SLICE_BOOK_WHITELIST: dict[str, frozenset[str]] = {
    "j_math": frozenset({"wiki_j_math_01", "wiki_h_math_04"}),
    "h_math": frozenset(
        {
            "wiki_h_math_04",
            "wiki_j_math_01",
            "wiki_u_calc_08",
            "wiki_u_calc_11",
            "wiki_u_linalg_09",
            "wiki_u_prob_10",
        }
    ),
    "u_calc": frozenset({"wiki_u_calc_08", "wiki_u_calc_11", "wiki_h_math_04"}),
    "u_linalg": frozenset({"wiki_u_linalg_09", "wiki_h_math_04", "wiki_u_calc_08", "wiki_u_calc_11"}),
    "u_prob": frozenset({"wiki_u_prob_10", "wiki_h_math_04", "wiki_u_calc_08", "wiki_u_calc_11"}),
    "j_phys": frozenset({"wiki_j_phys_02", "wiki_h_phys_05", "wiki_h_phys_12"}),
    "h_phys": frozenset({"wiki_h_phys_05", "wiki_h_phys_12", "wiki_j_phys_02"}),
    "j_chem": frozenset({"wiki_j_chem_03", "wiki_h_chem_06"}),
    "h_chem": frozenset({"wiki_h_chem_06", "wiki_j_chem_03"}),
    "h_bio": frozenset({"wiki_h_bio_07"}),
}

FORBIDDEN_SOURCE_BOOK_PREFIXES: tuple[str, ...] = ("epmc_", "gh_")


@dataclass(frozen=True, slots=True)
class InvariantViolation:
    invariant: str
    code: str
    severity: str  # "critical" | "high" | "medium"
    subject_id: str
    item_id: str
    detail: str

    def format_error(self) -> str:
        return f"{self.invariant}[{self.code}] ({self.subject_id}/{self.item_id}): {self.detail}"


# ---------------------------------------------------------------------------
# Text normalization & option equivalence helpers
# ---------------------------------------------------------------------------
_BARE_LETTER_RE = re.compile(
    r"^\s*\$?\s*(?:\\text\{)?\s*[\(（\[]?\s*(?:[A-Da-d]|choice)\s*[\)）\]]?\s*\}?\s*\$?\s*$",
    re.IGNORECASE,
)

_GIBBERISH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bold_ref_leak", re.compile(r"加粗引用")),
    ("raw_w_slot_leak", re.compile(r"「w\d」|【w\d】|\bw[123]\b(?=[：:，,。])")),
    ("code_fence_leak", re.compile(r"```")),
    ("latex_ifndef_leak", re.compile(r"\\\s*ifndef\b")),
    ("latex_textst_leak", re.compile(r"\\\s*textst(?!yle\b)\w*")),
    (
        "duplicate_unit",
        re.compile(
            r"(?:\\text\{\s*(kg|g|mg|km|cm|mm|m|ms|s|min|h|N|J|W|V|A|Pa|Hz|mol|L|mL|K|Ω)\s*\}\s*\\text\{\s*\1\s*\}"
            r"|(?<![A-Za-z\\])(kg|g|mg|km|cm|mm|m|ms|s|N|J|W|V|A|Pa|Hz|mol|L|mL|K)\s*\\text\{\s*\2\s*\})"
        ),
    ),
    ("stray_period_digit", re.compile(r"。[0-9]+(?:\s|$|[，。])")),
    ("meta_misconception_in_stem", re.compile(r"「[^」]{2,40}(?:写混|搞反|混淆|误写|漏写)[^」]{0,20}」")),
    ("latex_overline_numeric_leak", re.compile(r"\\overline\{\s*\d+(?:\.\d+)?\s*\}")),
    ("latex_vec_hat_numeric_leak", re.compile(r"\\(?:hat|bar|tilde)\{\s*\d+(?:\.\d+)?\s*\}|\\vec\{\s*(?:[1-9]\d*(?:\.\d+)?|0\.\d+)\s*\}")),
    ("control_char_latex_corruption", re.compile(r"[\t\r\b\f\a\v]|(?<![A-Za-z])h\s+u_0\b|\\nu-\s*u_0\b")),
    ("single_char_quote_slice_corruption", re.compile(r"「[一-龥]」[^。；！？\n]{0,8}「[一-龥]」")),
    ("prompt_instruction_leak", re.compile(r"不要直接剧透|剧透具体数值")),
    (
        "blind_regex_garble_artifact",
        re.compile(
            r"除以以|乘以以|加上上|减去去|无需保留了|等价合并|等价互换|写为成|直接等价为作|"
            r"无需加上回|而无需不定积分|遗未乘以|需错误|视作为|保持原号不变成|无需可能|"
            r"E\(if\(|\$,n\$|未除以以|绝不不必|别无需|推出广至|算作或|顺序无需交换|分子分分母|"
            r"主体表达式结构正确"
        ),
    ),
)

# Reversed/paradoxical discrete ellipsis set like `{1, 2, 3, ..., 2}` or `\{1, 2, 3, \ldots, 2\}`
_ELLIPSIS_SET_RE = re.compile(
    r"(?:\\)?\{\s*(-?\d+)\s*,\s*(-?\d+)(?:\s*,\s*(-?\d+))?\s*,\s*(?:\\dots|\\ldots|\.\.\.|…)\s*,\s*(-?\d+)\s*(?:\\)?\}"
)

# Numeric closed/open interval `[a, b]` or `(a, b)` where a > b (excluding coordinate points preceded by point names)
_INTERVAL_RE = re.compile(
    r"(?:∈|\\in|区间|范围|属于)\s*[\[\(]\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*[\]\)]"
)

# Unresolved template placeholder `{var}` outside LaTeX command/script/set contexts
_IDENT_BRACE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,24}$")
_TWO_ARG_LATEX_CMDS: frozenset[str] = frozenset(
    {"frac", "dfrac", "tfrac", "cfrac", "binom", "dbinom", "tbinom", "overset", "underset", "stackrel", "textcolor", "color"}
)
_ONE_ARG_LATEX_CMDS: frozenset[str] = frozenset(
    {
        "text", "mathrm", "mathbf", "mathit", "mathbb", "mathcal", "mathfrak", "mathsf", "mathtt",
        "operatorname", "sqrt", "hat", "widehat", "vec", "overrightarrow", "bar", "overline",
        "underline", "tilde", "widetilde", "dot", "ddot", "cancel", "boxed", "boldsymbol", "bm",
        "begin", "end", "pmod", "bmod", "operatorname*", "phantom", "hphantom", "vphantom",
        "left", "right", "Big", "big", "bigg", "Bigg", "mathrm", "rm", "bf", "it",
        "xrightarrow", "xleftarrow", "xRightarrow",
    }
)


def _find_unresolved_placeholders(
    text: str,
    *,
    allowed_blank_slots: set[str] | frozenset[str] | None = None,
) -> list[str]:
    """Return genuinely unresolved `{var}` placeholders while ignoring valid LaTeX brace groups
    and intentional EmbeddedMathBlankScaffold `{{slotId}}` placeholders."""
    found: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if (
            allowed_blank_slots
            and ch == "{"
            and i + 1 < n
            and text[i + 1] == "{"
        ):
            close_dbl = text.find("}}", i + 2)
            if close_dbl != -1:
                slot_name = text[i + 2 : close_dbl].strip()
                if slot_name in allowed_blank_slots:
                    i = close_dbl + 2
                    continue
        if ch == "\\":
            # Parse LaTeX command name
            j = i + 1
            while j < n and text[j].isalpha():
                j += 1
            cmd = text[i + 1 : j]
            if not cmd:
                i += 2
                continue
            i = j
            # Skip optional `[...]` arg (e.g., \sqrt[3]{x})
            if i < n and text[i] == "[":
                end_sq = text.find("]", i + 1)
                if end_sq != -1:
                    i = end_sq + 1
            arg_count = 2 if cmd in _TWO_ARG_LATEX_CMDS else (1 if cmd in _ONE_ARG_LATEX_CMDS else 0)
            if cmd == "begin" and text[i : i + 7] == "{array}":
                arg_count = 2
            for _ in range(arg_count):
                while i < n and text[i].isspace():
                    i += 1
                if i < n and text[i] == "{":
                    depth = 1
                    k = i + 1
                    while k < n and depth > 0:
                        if text[k] == "\\" and k + 1 < n:
                            k += 2
                            continue
                        if text[k] == "{":
                            depth += 1
                        elif text[k] == "}":
                            depth -= 1
                        k += 1
                    i = k
            continue
        if ch in {"_", "^"} and i + 1 < n and text[i + 1] == "{":
            depth = 1
            k = i + 2
            while k < n and depth > 0:
                if text[k] == "\\" and k + 1 < n:
                    k += 2
                    continue
                if text[k] == "{":
                    depth += 1
                elif text[k] == "}":
                    depth -= 1
                k += 1
            i = k
            continue
        if ch == "{":
            close = text.find("}", i + 1)
            if close != -1 and "{" not in text[i + 1 : close]:
                inner = text[i + 1 : close]
                if _IDENT_BRACE_RE.match(inner):
                    # Ignore single-letter math sets like `{x}` inside `$...$` unless flanked by CJK text
                    if not (len(inner) == 1 and "$" in text):
                        found.append(inner)
                i = close + 1
                continue
        i += 1
    return found


def normalize_option_text(text: str) -> str:
    """Canonicalize option text for collision comparison."""
    s = str(text or "").strip()
    if len(s) >= 2 and s[0] == "$" and s[-1] == "$" and s.count("$") == 2:
        s = s[1:-1].strip()
    s = re.sub(r"\\text\{\s*([^}]*)\s*\}", r"\1", s)
    s = re.sub(r"\\mathrm\{\s*([^}]*)\s*\}", r"\1", s)
    s = re.sub(r"\\left|\\right|\\,|\\;|\\:|\\!", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s.casefold()


def _try_numeric_value(norm_text: str) -> float | None:
    s = norm_text.strip()
    if not s:
        return None
    m_frac = re.fullmatch(r"\\frac\{(-?\d+(?:\.\d+)?)\}\{(-?\d+(?:\.\d+)?)\}", s)
    if m_frac:
        den = float(m_frac.group(2))
        return float(m_frac.group(1)) / den if den != 0 else None
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:/-?\d+(?:\.\d+)?)?", s):
        if "/" in s:
            a, b = s.split("/", 1)
            den = float(b)
            return float(a) / den if den != 0 else None
        return float(s)
    m_bin = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s+([+\-])\s+(\d+(?:\.\d+)?)", s)
    if m_bin:
        lhs, op, rhs = float(m_bin.group(1)), m_bin.group(2), float(m_bin.group(3))
        return lhs + rhs if op == "+" else lhs - rhs
    return None


def options_equivalent(a: str, b: str) -> bool:
    """Return True if two option texts are exact/normalized/simple-numeric duplicates."""
    na = normalize_option_text(a)
    nb = normalize_option_text(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    va = _try_numeric_value(na)
    vb = _try_numeric_value(nb)
    if va is not None and vb is not None and math.isfinite(va) and math.isfinite(vb):
        return abs(va - vb) <= 1e-9 * max(1.0, abs(va), abs(vb))
    return False


def is_bare_letter_answer(answer: str) -> bool:
    """Return True if ``answer`` is a bare choice letter (`A/B/C/D` or `choice`)."""
    return bool(_BARE_LETTER_RE.match(str(answer or "")))


# ---------------------------------------------------------------------------
# INV-1: Independent Reference Solver / SymPy Cross-Check (No Reflexive Self-Check)
# ---------------------------------------------------------------------------
def _prob_binom_pmf(k: int, n: int, p: float) -> float:
    return math.comb(int(n), int(k)) * (float(p) ** int(k)) * ((1.0 - float(p)) ** (int(n) - int(k)))


def _prob_binom_cdf(k: int, n: int, p: float) -> float:
    return sum(_prob_binom_pmf(i, int(n), float(p)) for i in range(0, int(k) + 1))


def _prob_poisson_pmf(k: int, lam: float) -> float:
    return math.exp(-float(lam)) * (float(lam) ** int(k)) / math.factorial(int(k))


def _prob_poisson_cdf(k: int, lam: float) -> float:
    return sum(_prob_poisson_pmf(i, float(lam)) for i in range(0, int(k) + 1))


def _prob_hypergeom_pmf(k: int, N: int, M: int, n: int) -> float:
    return (math.comb(int(M), int(k)) * math.comb(int(N) - int(M), int(n) - int(k))) / math.comb(int(N), int(n))


def _format_sympy_solver_value(val: Any, sp: Any) -> str:
    if isinstance(val, sp.MatrixBase):
        rows = [[str(sp.simplify(cell)) for cell in row] for row in val.tolist()]
        return "[" + ", ".join("[" + ", ".join(r) + "]" for r in rows) + "]"
    if isinstance(val, sp.Interval):
        lo_b = "(" if val.left_open else "["
        hi_b = ")" if val.right_open else "]"
        return f"{lo_b}{sp.simplify(val.start)}, {sp.simplify(val.end)}{hi_b}"
    if isinstance(val, (tuple, sp.Tuple)):
        return "(" + ", ".join(str(sp.simplify(item)) for item in val) + ")"
    return str(sp.simplify(val))


def evaluate_reference_solver(
    solver: str | Callable[[dict[str, Any]], Any],
    env: Mapping[str, Any] | None = None,
) -> Any:
    """Evaluate a declarative or callable independent ``reference_solver``.

    Supported formats for string ``solver``:
    - ``"sympy:<expr>"`` — evaluated using ``sympy.sympify`` with ``env`` symbols substituted
    - ``"prob:<expr>"`` — evaluated via safe AST with exact statistical helpers (normal/t/chi2/F/binom/poisson)
    - ``"ast:<expr>"`` or plain Python math expression — evaluated via ``_safe_ast_eval_expr``
    """
    params = dict(env or {})
    if callable(solver):
        return solver(params)
    expr = str(solver or "").strip()
    if not expr:
        raise ValueError("Empty reference_solver")
    if expr.startswith("sympy:"):
        import sympy as sp

        body = expr[len("sympy:") :].strip()
        sym_locals: dict[str, Any] = {}
        for k, v in params.items():
            if isinstance(v, bool):
                sym_locals[k] = v
            elif isinstance(v, Fraction):
                sym_locals[k] = sp.Rational(v.numerator, v.denominator)
            elif isinstance(v, int):
                sym_locals[k] = sp.Integer(v)
            elif isinstance(v, float):
                sym_locals[k] = sp.nsimplify(v, rational=True, tolerance=1e-9)
            elif isinstance(v, str):
                # Avoid shadowing SymPy symbols/functions with prose or non-numeric strings
                s_val = v.strip()
                if s_val and len(s_val) <= 64 and not re.search(r"[\u4e00-\u9fff]", s_val):
                    try:
                        sym_locals[k] = sp.sympify(s_val)
                    except Exception:
                        sym_locals[k] = v
            else:
                sym_locals[k] = v
        val = sp.sympify(body, locals=sym_locals)
        if hasattr(val, "doit"):
            val = val.doit()
        return _format_sympy_solver_value(val, sp)
    if expr.startswith("prob:"):
        from deeptutor.services.practice.stem_verifiers import univ_stem

        body = expr[len("prob:") :].strip()
        prob_env: dict[str, Any] = dict(params)
        prob_env.update(
            {
                "abs": abs,
                "round": round,
                "min": min,
                "max": max,
                "int": int,
                "float": float,
                "str": str,
                "sqrt": math.sqrt,
                "exp": math.exp,
                "log": math.log,
                "floor": math.floor,
                "ceil": math.ceil,
                "comb": math.comb,
                "factorial": math.factorial,
                "pi": math.pi,
                "Fraction": Fraction,
                "normal_cdf": lambda x: float(univ_stem.exact_normal_cdf(float(x))),
                "normal_sf": lambda x: float(univ_stem.exact_normal_sf(float(x))),
                "normal_q_upper": lambda alpha: float(univ_stem.exact_normal_quantile(float(alpha))),
                "t_cdf": lambda x, df: float(univ_stem.exact_t_cdf(float(x), float(df))),
                "t_sf": lambda x, df: float(univ_stem.exact_t_sf(float(x), float(df))),
                "t_q_upper": lambda alpha, df: float(univ_stem.exact_t_quantile(float(alpha), float(df))),
                "chi2_sf": lambda x, df: float(univ_stem.exact_chi2_sf(float(x), float(df))),
                "chi2_q_upper": lambda alpha, df: float(univ_stem.exact_chi2_quantile(float(alpha), float(df))),
                "f_sf": lambda x, d1, d2: float(univ_stem.exact_f_sf(float(x), float(d1), float(d2))),
                "f_q_upper": lambda alpha, d1, d2: float(univ_stem.exact_f_quantile(float(alpha), float(d1), float(d2))),
                "binom_pmf": _prob_binom_pmf,
                "binom_cdf": _prob_binom_cdf,
                "poisson_pmf": _prob_poisson_pmf,
                "poisson_cdf": _prob_poisson_cdf,
                "hypergeom_pmf": _prob_hypergeom_pmf,
            }
        )
        tree = ast.parse(_preprocess_js_ternary(body), mode="eval")
        val = _eval_prob_ast(tree, prob_env)
        if isinstance(val, float) and math.isfinite(val) and val.is_integer():
            return str(int(val))
        return str(val)
    if expr.startswith("ast:"):
        expr = expr[len("ast:") :].strip()
    val = _safe_ast_eval_expr(expr, params)
    if isinstance(val, float) and math.isfinite(val) and val.is_integer():
        return str(int(val))
    return str(val)


def _eval_prob_ast(node: ast.AST, env: dict[str, Any]) -> Any:
    """Safe AST evaluator for ``prob:`` statistical reference solvers."""
    if isinstance(node, ast.Expression):
        return _eval_prob_ast(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise NameError(node.id)
    if isinstance(node, ast.UnaryOp):
        v = _eval_prob_ast(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.Not):
            return not v
        raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        lval = _eval_prob_ast(node.left, env)
        rval = _eval_prob_ast(node.right, env)
        if isinstance(node.op, ast.Add):
            return lval + rval
        if isinstance(node.op, ast.Sub):
            return lval - rval
        if isinstance(node.op, ast.Mult):
            return lval * rval
        if isinstance(node.op, ast.Div):
            return lval / rval
        if isinstance(node.op, ast.Pow):
            return lval**rval
        if isinstance(node.op, ast.Mod):
            return lval % rval
        raise ValueError(f"Unsupported binary op: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_prob_ast(node.left, env)
        for op, comp in zip(node.ops, node.comparators, strict=True):
            right = _eval_prob_ast(comp, env)
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.Lt):
                ok = left < right
            elif isinstance(op, ast.LtE):
                ok = left <= right
            elif isinstance(op, ast.Gt):
                ok = left > right
            elif isinstance(op, ast.GtE):
                ok = left >= right
            else:
                raise ValueError(f"Unsupported compare op: {type(op).__name__}")
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return _eval_prob_ast(node.body if _eval_prob_ast(node.test, env) else node.orelse, env)
    if isinstance(node, ast.Tuple):
        return tuple(_eval_prob_ast(el, env) for el in node.elts)
    if isinstance(node, ast.List):
        return [_eval_prob_ast(el, env) for el in node.elts]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and callable(env.get(node.func.id)):
        fn = env[node.func.id]
        args = [_eval_prob_ast(a, env) for a in node.args]
        return fn(*args)
    raise ValueError(f"Unsupported AST node in prob solver: {type(node).__name__}")


def check_inv1_independent_solver(
    spec: StepScaffoldProblemSpec,
    *,
    params: Mapping[str, Any] | None = None,
    reference_solver: str | Callable[[dict[str, Any]], Any] | None = None,
    require_independent_solver: bool = False,
) -> list[InvariantViolation]:
    """INV-1: Cross-check ``spec.final_answer`` against an independent reference solver.

    Explicitly forbids relying on reflexive ``dispatch(ans, ans)`` whenever:
    - ``reference_solver`` is supplied (or declared on ``spec.reference_solver``), EVEN on
      ``rubric_and_audit`` specs, OR
    - ``require_independent_solver=True`` (or ``spec.audit_status == "verified"`` on
      non-rubric symbolic/numeric problems).
    """
    violations: list[InvariantViolation] = []

    active_solver: str | Callable[[dict[str, Any]], Any] | None = (
        reference_solver if reference_solver is not None else (spec.reference_solver.strip() or None)
    )
    must_have_solver = (
        spec.symbolic_proof_mode != "rubric_and_audit"
        and (require_independent_solver or spec.audit_status == "verified")
    )

    if active_solver is None:
        if must_have_solver:
            violations.append(
                InvariantViolation(
                    invariant="INV-1",
                    code="missing_reference_solver",
                    severity="critical",
                    subject_id=spec.subject_id,
                    item_id=spec.problem_id,
                    detail=(
                        "Reflexive self-check dispatch(ans, ans) is forbidden for verified/strict specs; "
                        "declare an independent reference_solver."
                    ),
                )
            )
        return violations

    effective_params = params if params is not None else (spec.instantiated_params or None)
    try:
        truth = str(evaluate_reference_solver(active_solver, effective_params)).strip()
    except Exception as exc:
        violations.append(
            InvariantViolation(
                invariant="INV-1",
                code="reference_solver_crash",
                severity="critical",
                subject_id=spec.subject_id,
                item_id=spec.problem_id,
                detail=f"reference_solver failed to evaluate: {type(exc).__name__}: {exc}",
            )
        )
        return violations

    primary_checker = ""
    for step in spec.steps:
        if step.checker:
            primary_checker = step.checker

    res_pos = dispatch_stem_answer(
        truth,
        spec.final_answer,
        subject_id=spec.subject_id,
        checker=primary_checker,
        question=spec.stem_zh,
    )
    if res_pos is None or not res_pos.passed:
        violations.append(
            InvariantViolation(
                invariant="INV-1",
                code="solver_answer_mismatch",
                severity="critical",
                subject_id=spec.subject_id,
                item_id=spec.problem_id,
                detail=(
                    f"final_answer={spec.final_answer!r} disagrees with independent "
                    f"reference_solver truth={truth!r} (res={res_pos})"
                ),
            )
        )

    # Also ensure every distractor fails against the independent truth AND is pairwise distinct
    distractor_texts: list[str] = []
    skipped_correct = False
    final_clean = spec.final_answer.strip()
    for opt in spec.final_options:
        txt = str(opt.get("text", "")).strip()
        if not txt:
            continue
        is_corr = str(opt.get("is_correct", "")).strip().lower() == "true"
        has_misc = bool(str(opt.get("misconception_code", "")).strip())
        if not skipped_correct and (is_corr or (not has_misc and txt == final_clean)):
            skipped_correct = True
            continue
        distractor_texts.append(txt)
        res_neg = dispatch_stem_answer(
            truth,
            txt,
            subject_id=spec.subject_id,
            checker=primary_checker,
            question=spec.stem_zh,
        )
        if res_neg is not None and res_neg.passed:
            violations.append(
                InvariantViolation(
                    invariant="INV-1",
                    code="distractor_matches_truth",
                    severity="critical",
                    subject_id=spec.subject_id,
                    item_id=spec.problem_id,
                    detail=f"Distractor {txt!r} falsely matches reference_solver truth={truth!r}",
                )
            )

    for i in range(len(distractor_texts)):
        for j in range(i + 1, len(distractor_texts)):
            if options_equivalent(distractor_texts[i], distractor_texts[j]):
                violations.append(
                    InvariantViolation(
                        invariant="INV-1",
                        code="distractor_pairwise_collision",
                        severity="high",
                        subject_id=spec.subject_id,
                        item_id=spec.problem_id,
                        detail=f"Distractors collide: {distractor_texts[i]!r} == {distractor_texts[j]!r}",
                    )
                )

    return violations


_UNIV_MATH_SUBJECTS: frozenset[str] = frozenset({"u_calc", "u_linalg", "u_prob"})
_LATEX_MACRO_ARG_COLLISION_RE = re.compile(
    r"\\(?:vec|hat|bar|tilde|dot|ddot|overline|underline|mathbf|mathrm|mathcal|mathbb)\{([A-Za-z_][A-Za-z0-9_]*)\}"
)
_SUBSCRIPT_PARAM_RE = re.compile(r"_\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ADJ_DIGIT_PARAM_RE = re.compile(r"(?<![A-Za-z0-9_\\])\d\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ADJ_PARAM_PARAM_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}\{([A-Za-z_][A-Za-z0-9_]*)\}")
_BARE_LATEX_CMD_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|sqrt|pi|alpha|beta|gamma|sigma|lambda|mu|rho|chi|sum|int|iint|iiint|oint|lim|infty|cdot|times|le|ge|ne|pm|to|rightarrow|vec|hat|bar|mathbf|mathrm|text|begin|binom|ln|sin|cos|tan|sec|csc|cot|arctan|arcsin|arccos)\b"
)
_RAW_CJK_IN_MATH_SPAN_RE = re.compile(r"\$(?!\$)([^$\n]+)\$")
_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff、，。；：！？（）【】]")


def _extract_solver_var_names(solver_str: str) -> set[str]:
    """Return AST variable names referenced by a string reference_solver expression."""
    body = solver_str.strip()
    for pref in ("sympy:", "prob:", "ast:"):
        if body.startswith(pref):
            body = body[len(pref) :].strip()
            break
    try:
        tree = ast.parse(body, mode="eval")
    except SyntaxError:
        return set()
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}


def check_raw_bank_template_hygiene(raw_spec: Mapping[str, Any]) -> list[InvariantViolation]:
    """INV-5: Catch raw template bugs (adjacent placeholder concat, LaTeX macro collision, subscript-swallowed params)."""
    violations: list[InvariantViolation] = []
    if not isinstance(raw_spec, Mapping):
        return violations
    sid = str(raw_spec.get("subject_id") or "").strip()
    item_id = str(raw_spec.get("sub_kc_id") or raw_spec.get("problem_id") or "raw_spec").strip()
    vp = raw_spec.get("variant_pool")
    pkeys: set[str] = set()
    if isinstance(vp, Mapping):
        vp_params = vp.get("params")
        if isinstance(vp_params, Mapping):
            pkeys.update(str(k) for k in vp_params.keys())
        vp_derived = vp.get("derived")
        if isinstance(vp_derived, Mapping):
            pkeys.update(str(k) for k in vp_derived.keys())
    elif isinstance(vp, list):
        for item in vp:
            if isinstance(item, Mapping):
                pkeys.update(str(k) for k in item.keys() if k not in {"sc", "ok", "w1", "w2", "w3", "stem_zh_template", "final_answer_template"})
    if not pkeys:
        return violations

    fields: list[tuple[str, str]] = [
        ("stem", str(raw_spec.get("stem_zh_template") or raw_spec.get("stem_zh") or "")),
        ("final_answer", str(raw_spec.get("final_answer_template") or raw_spec.get("final_answer") or "")),
    ]
    for i, st in enumerate(raw_spec.get("steps") or ()):
        if isinstance(st, Mapping):
            fields.append((f"s{i + 1}.prompt", str(st.get("prompt_zh") or "")))
    for oi, o in enumerate(raw_spec.get("final_options") or ()):
        if isinstance(o, Mapping):
            fields.append((f"fopt{oi}", str(o.get("text") or "")))

    for lbl, txt in fields:
        if not txt:
            continue
        for m in _ADJ_DIGIT_PARAM_RE.finditer(txt):
            if m.group(1) in pkeys:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="adjacent_placeholder_concat",
                        severity="critical",
                        subject_id=sid,
                        item_id=item_id,
                        detail=f"[{lbl}] digit concatenated directly with placeholder {m.group(0)!r}",
                    )
                )
        for m in _ADJ_PARAM_PARAM_RE.finditer(txt):
            k1, k2 = m.group(1), m.group(2)
            if k1 in pkeys and k2 in pkeys:
                # Ignore valid two-arg LaTeX commands like \frac{a}{b}, \binom{n}{k}
                prefix = txt[max(0, m.start() - 12) : m.start()]
                if re.search(r"\\(?:frac|dfrac|tfrac|cfrac|binom|dbinom|tbinom|overset|underset|stackrel)\s*$", prefix):
                    continue
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="adjacent_placeholder_concat",
                        severity="critical",
                        subject_id=sid,
                        item_id=item_id,
                        detail=f"[{lbl}] adjacent placeholders concatenated {m.group(0)!r}",
                    )
                )
        for m in _LATEX_MACRO_ARG_COLLISION_RE.finditer(txt):
            if m.group(1) in pkeys:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="latex_macro_param_collision",
                        severity="critical",
                        subject_id=sid,
                        item_id=item_id,
                        detail=f"[{lbl}] LaTeX command collides with param name {m.group(0)!r}",
                    )
                )
        for m in _SUBSCRIPT_PARAM_RE.finditer(txt):
            if m.group(1) in pkeys:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="subscript_swallowed_param",
                        severity="critical",
                        subject_id=sid,
                        item_id=item_id,
                        detail=f"[{lbl}] subscript swallows param placeholder {m.group(0)!r}",
                    )
                )
    return violations


def check_inv1_raw_bank_spec_cartesian(
    raw_spec: Mapping[str, Any],
    *,
    reference_solver: str | Callable[[dict[str, Any]], Any] | None = None,
    max_samples: int = 50,
) -> list[InvariantViolation]:
    """INV-1: Cross-check a raw bank spec's ``variant_pool`` over up to ``max_samples`` valid combos.

    Evaluates ``reference_solver`` independently on each sampled parameter combination,
    renders ``final_answer`` and distractors (``final_options`` or ``w1..w3``), and asserts
    ``equiv(final_answer, truth)`` and ``all(not equiv(w_i, truth))``.
    """
    violations: list[InvariantViolation] = []
    if not isinstance(raw_spec, Mapping):
        return violations

    active_solver: str | Callable[[dict[str, Any]], Any] | None = (
        reference_solver
        if reference_solver is not None
        else (str(raw_spec.get("reference_solver") or "").strip() or None)
    )
    if active_solver is None:
        return violations

    sid = str(raw_spec.get("subject_id") or "").strip()
    item_id = str(raw_spec.get("sub_kc_id") or raw_spec.get("problem_id") or "raw_spec").strip()
    stem_tmpl = str(raw_spec.get("stem_zh_template") or raw_spec.get("stem_zh") or "")
    final_tmpl = str(raw_spec.get("final_answer_template") or raw_spec.get("final_answer") or "")
    primary_checker = str(raw_spec.get("verifier_checker") or "")
    for st in raw_spec.get("steps") or ():
        if isinstance(st, Mapping) and st.get("checker"):
            primary_checker = str(st["checker"])

    vp = raw_spec.get("variant_pool")
    # Static check: reference_solver must NEVER read derived-only keys (prevents reflexive self-checks).
    if isinstance(active_solver, str) and isinstance(vp, Mapping):
        vp_derived = vp.get("derived")
        if isinstance(vp_derived, Mapping) and vp_derived:
            raw_param_keys = set(str(k) for k in (vp.get("params") or {}).keys())
            for sc_item in vp.get("scenarios") or ():
                if isinstance(sc_item, Mapping):
                    raw_param_keys.update(str(k) for k in sc_item.keys())
            derived_only = set(str(k) for k in vp_derived.keys()) - raw_param_keys
            used_derived = sorted(_extract_solver_var_names(active_solver) & derived_only)
            if used_derived:
                violations.append(
                    InvariantViolation(
                        invariant="INV-1",
                        code="reference_solver_uses_derived_key",
                        severity="critical",
                        subject_id=sid,
                        item_id=item_id,
                        detail=f"reference_solver references derived-only keys {used_derived} instead of raw params",
                    )
                )
                return violations
    if sid in _UNIV_MATH_SUBJECTS:
        violations.extend(check_raw_bank_template_hygiene(raw_spec))

    sample_envs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if isinstance(vp, list):
        for raw_var in vp[:max_samples]:
            if not isinstance(raw_var, Mapping):
                continue
            base_env: dict[str, Any] = {}
            for bucket in ("scenarios", "params"):
                sub = raw_var.get(bucket)
                if isinstance(sub, Mapping):
                    base_env.update(sub)
            for k, v in raw_var.items():
                if k not in {"params", "constraint", "derived", "scenarios"}:
                    base_env[str(k)] = v
            derived = raw_var.get("derived")
            if isinstance(derived, Mapping) and derived:
                p_out, r_out, ok = AtlasRegistry._resolve_variant_derived(dict(derived), base_env)
                if ok:
                    sample_envs.append((p_out, r_out))
            else:
                sample_envs.append((base_env, dict(base_env)))
    elif isinstance(vp, Mapping):
        scenarios = vp.get("scenarios")
        sc_list = [s for s in scenarios if isinstance(s, Mapping)] if isinstance(scenarios, list) and scenarios else [{}]
        vp_params = vp.get("params")
        constraint = vp.get("constraint")
        derived = vp.get("derived")
        list_keys: list[str] = []
        list_vals: list[list[Any]] = []
        scalar_params: dict[str, Any] = {}
        if isinstance(vp_params, Mapping):
            for pk, pv in vp_params.items():
                if isinstance(pv, list) and pv:
                    list_keys.append(str(pk))
                    list_vals.append(pv)
                elif not isinstance(pv, (Mapping, list)):
                    scalar_params[str(pk)] = pv
        for sc_dict in sc_list:
            for combo in (itertools.product(*list_vals) if list_vals else [()]):
                if len(sample_envs) >= max_samples:
                    break
                env: dict[str, Any] = dict(sc_dict)
                env.update(scalar_params)
                for k, v in zip(list_keys, combo, strict=True):
                    env[k] = v
                if isinstance(constraint, str) and constraint.strip():
                    try:
                        if not bool(_safe_ast_eval_expr(constraint, env)):
                            continue
                    except Exception:
                        continue
                if isinstance(derived, Mapping) and derived:
                    p_out, r_out, ok = AtlasRegistry._resolve_variant_derived(dict(derived), env)
                    if not ok:
                        continue
                    sample_envs.append((p_out, r_out))
                else:
                    sample_envs.append((env, dict(env)))
            if len(sample_envs) >= max_samples:
                break
    else:
        sample_envs.append(({}, {}))

    for idx, (params, raw_env) in enumerate(sample_envs):
        cur_stem_tmpl = str(params.get("stem_zh_template") or stem_tmpl)
        cur_final_tmpl = str(params.get("final_answer_template") or final_tmpl)
        rendered_stem = AtlasRegistry._format_bank_template_text(cur_stem_tmpl, params, raw_env)
        rendered_final = AtlasRegistry._format_bank_template_text(cur_final_tmpl, params, raw_env)
        try:
            truth = str(evaluate_reference_solver(active_solver, raw_env)).strip()
        except Exception as exc:
            violations.append(
                InvariantViolation(
                    invariant="INV-1",
                    code="reference_solver_crash",
                    severity="critical",
                    subject_id=sid,
                    item_id=item_id,
                    detail=f"combo#{idx} env={raw_env}: reference_solver crashed ({type(exc).__name__}: {exc})",
                )
            )
            return violations

        res_pos = dispatch_stem_answer(
            truth,
            rendered_final,
            subject_id=sid,
            checker=primary_checker,
            question=rendered_stem,
        )
        if res_pos is None or not res_pos.passed:
            violations.append(
                InvariantViolation(
                    invariant="INV-1",
                    code="solver_answer_mismatch",
                    severity="critical",
                    subject_id=sid,
                    item_id=item_id,
                    detail=(
                        f"combo#{idx} env={raw_env}: final_answer={rendered_final!r} "
                        f"disagrees with reference_solver truth={truth!r}"
                    ),
                )
            )
            return violations

        distractors: list[str] = []
        raw_fo = raw_spec.get("final_options")
        if isinstance(raw_fo, list):
            skipped_corr = False
            final_clean = rendered_final.strip()
            for o in raw_fo:
                if not isinstance(o, Mapping):
                    continue
                t = AtlasRegistry._format_bank_template_text(str(o.get("text", "")), params, raw_env).strip()
                if not t:
                    continue
                is_corr = str(o.get("is_correct", "")).strip().lower() == "true"
                has_misc = bool(str(o.get("misconception_code", "")).strip())
                if not skipped_corr and (is_corr or (not has_misc and t == final_clean)):
                    skipped_corr = True
                    continue
                distractors.append(t)
        elif any(k in params for k in ("w1", "w2", "w3")):
            for wk in ("w1", "w2", "w3"):
                if wk in params and str(params[wk]).strip():
                    distractors.append(
                        AtlasRegistry._format_bank_template_text(str(params[wk]), params, raw_env).strip()
                    )

        for d_txt in distractors:
            res_neg = dispatch_stem_answer(
                truth,
                d_txt,
                subject_id=sid,
                checker=primary_checker,
                question=rendered_stem,
            )
            if res_neg is not None and res_neg.passed:
                violations.append(
                    InvariantViolation(
                        invariant="INV-1",
                        code="distractor_matches_truth",
                        severity="critical",
                        subject_id=sid,
                        item_id=item_id,
                        detail=f"combo#{idx} env={raw_env}: distractor {d_txt!r} matches truth={truth!r}",
                    )
                )
                return violations

        for i in range(len(distractors)):
            for j in range(i + 1, len(distractors)):
                if options_equivalent(distractors[i], distractors[j]):
                    violations.append(
                        InvariantViolation(
                            invariant="INV-1",
                            code="distractor_pairwise_collision",
                            severity="high",
                            subject_id=sid,
                            item_id=item_id,
                            detail=(
                                f"combo#{idx} env={raw_env}: distractors collide: "
                                f"{distractors[i]!r} == {distractors[j]!r}"
                            ),
                        )
                    )
                    return violations

    return violations


# ---------------------------------------------------------------------------
# INV-2: Discipline Hard Conservation Hooks (Physics 7D SI, Chemistry Atom/Charge,
#        Math Domain/Probability, Biology Ratios & Base-Pairing)
# ---------------------------------------------------------------------------
_CHEM_EQ_RE = re.compile(
    r"(?:[A-Z][a-z]?(?:\d|\(|\)|\^|\{|\}|\+|\-|\s)*\+?\s*)+(?:\s*(?:=|==|->|→|⇌|\\rightleftharpoons|\\to|\\xrightarrow\{[^}]*\})\s*)(?:[A-Z][a-z]?(?:\d|\(|\)|\^|\{|\}|\+|\-|\s)*\+?\s*)+"
)
_PROB_ASSIGN_RE = re.compile(
    r"(?<![A-Za-z])P\s*\(\s*([A-Z][^)]{0,30})\s*\)\s*=\s*(-?\d+(?:\.\d+)?(?:/\d+)?)"
)
_BASE_PAIR_RE = re.compile(r"\b([ATGCU])\s*=\s*(\d+(?:\.\d+)?)\s*%")


_QUANTITY_KIND_DEFAULT_UNIT: dict[str, str] = {
    "force": "N",
    "speed": "m/s",
    "velocity": "m/s",
    "acceleration": "m/s^2",
    "energy": "J",
    "work": "J",
    "power": "W",
    "voltage": "V",
    "potential": "V",
    "current": "A",
    "resistance": "ohm",
    "capacitance": "F",
    "pressure": "Pa",
    "frequency": "Hz",
    "charge": "C",
    "mass": "kg",
    "length": "m",
    "distance": "m",
    "displacement": "m",
    "time": "s",
}


def check_physics_dimension_consistency(
    answer: str,
    *,
    expected_unit: str | None = None,
    subject_id: str = "h_phys",
    item_id: str = "",
) -> list[InvariantViolation]:
    """Verify 7D SI dimensional consistency using ``stem_verifiers/physics.py``."""
    violations: list[InvariantViolation] = []
    if not expected_unit:
        return violations
    clean_ans = re.sub(r"\\[,;:!\s]", " ", str(answer or "").strip())
    ans_meta = phys_verifier.parse_quantity_with_unit_meta(clean_ans)
    exp_meta = phys_verifier.parse_quantity_with_unit_meta(f"1 {expected_unit.strip()}")
    if ans_meta is None or exp_meta is None:
        return violations
    if ans_meta.get("has_unit") and exp_meta.get("has_unit") and ans_meta["dim"] != exp_meta["dim"]:
        violations.append(
            InvariantViolation(
                invariant="INV-2",
                code="physics_si_dim_mismatch",
                severity="critical",
                subject_id=subject_id,
                item_id=item_id,
                detail=(
                    f"7D SI dimension mismatch: answer={answer!r} has dim={ans_meta['dim']} "
                    f"({ans_meta.get('unit_family')}), expected unit={expected_unit!r} "
                    f"has dim={exp_meta['dim']} ({exp_meta.get('unit_family')})"
                ),
            )
        )
    return violations


def check_chemistry_equation_conservation(
    equation: str,
    *,
    subject_id: str = "h_chem",
    item_id: str = "",
) -> list[InvariantViolation]:
    """Verify atom and charge conservation using ``stem_verifiers/chemistry.py``."""
    violations: list[InvariantViolation] = []
    parsed = chem_verifier.parse_chemical_equation(str(equation or "").strip())
    if parsed is None:
        return violations
    lhs, rhs = parsed
    lhs_atoms: Counter[str] = Counter()
    rhs_atoms: Counter[str] = Counter()
    lhs_charge = 0
    rhs_charge = 0
    for _c, _sp, atoms, charge in lhs:
        lhs_atoms.update(atoms)
        lhs_charge += charge
    for _c, _sp, atoms, charge in rhs:
        rhs_atoms.update(atoms)
        rhs_charge += charge

    if lhs_atoms != rhs_atoms:
        violations.append(
            InvariantViolation(
                invariant="INV-2",
                code="chem_atom_imbalance",
                severity="critical",
                subject_id=subject_id,
                item_id=item_id,
                detail=f"Atom conservation violated in {equation!r}: LHS={dict(lhs_atoms)} != RHS={dict(rhs_atoms)}",
            )
        )
    if lhs_charge != rhs_charge:
        violations.append(
            InvariantViolation(
                invariant="INV-2",
                code="chem_charge_imbalance",
                severity="critical",
                subject_id=subject_id,
                item_id=item_id,
                detail=f"Charge conservation violated in {equation!r}: LHS={lhs_charge} != RHS={rhs_charge}",
            )
        )
    return violations


def check_math_domain_and_prob_conservation(
    text: str,
    *,
    subject_id: str = "h_math",
    item_id: str = "",
) -> list[InvariantViolation]:
    """Verify mathematical interval ordering, discrete ellipsis bounds, and probability bounds [0, 1]."""
    violations: list[InvariantViolation] = []
    s = str(text or "")
    for m in _ELLIPSIS_SET_RE.finditer(s):
        n1 = int(m.group(1))
        n2 = int(m.group(2))
        n3 = int(m.group(3)) if m.group(3) is not None else None
        n_end = int(m.group(4))
        last_head = n3 if n3 is not None else n2
        step = n2 - n1
        if (step > 0 and n_end <= last_head) or (step < 0 and n_end >= last_head):
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="math_reversed_ellipsis_set",
                    severity="high",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Paradoxical/reversed discrete set {m.group(0)!r}",
                )
            )
    for m in _INTERVAL_RE.finditer(s):
        lo, hi = float(m.group(1)), float(m.group(2))
        if lo > hi:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="math_reversed_interval",
                    severity="high",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Reversed interval bounds {m.group(0)!r} ({lo} > {hi})",
                )
            )
    if subject_id == "u_prob" or any(kw in s for kw in ("概率", "随机事件", "事件", "古典概型", "条件概率")):
        for m in _PROB_ASSIGN_RE.finditer(s):
            raw_p = m.group(2)
            val = _try_numeric_value(raw_p)
            if val is not None and (val < -1e-9 or val > 1.0 + 1e-9):
                violations.append(
                    InvariantViolation(
                        invariant="INV-2",
                        code="prob_out_of_bounds",
                        severity="critical",
                        subject_id=subject_id,
                        item_id=item_id,
                        detail=f"Probability outside [0, 1]: {m.group(0)!r} (val={val})",
                    )
                )
    return violations


def check_biology_conservation(
    text: str,
    *,
    subject_id: str = "h_bio",
    item_id: str = "",
) -> list[InvariantViolation]:
    """Verify DNA double-strand Chargaff base-pairing conservation (A=T, G=C, U=0, <=50% each, sum=100%)."""
    violations: list[InvariantViolation] = []
    s = str(text or "")
    if "双链" in s and "DNA" in s.upper():
        bases: dict[str, float] = {}
        for m in _BASE_PAIR_RE.finditer(s):
            bases[m.group(1)] = float(m.group(2))
        if bases.get("U", 0.0) > 0.0:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="bio_dna_contains_uracil",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Double-stranded DNA cannot contain uracil (U={bases['U']}%)",
                )
            )
        for b_key in ("A", "T", "G", "C"):
            if b_key in bases and bases[b_key] > 50.5:
                violations.append(
                    InvariantViolation(
                        invariant="INV-2",
                        code="bio_chargaff_exceeds_50pct",
                        severity="critical",
                        subject_id=subject_id,
                        item_id=item_id,
                        detail=f"Double-stranded DNA base {b_key}={bases[b_key]}% > 50% (impossible since complementary pair would exceed 100%)",
                    )
                )
        if "A" in bases and "T" in bases and abs(bases["A"] - bases["T"]) > 0.5:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="bio_chargaff_at_mismatch",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Double-stranded DNA violates A=T: A={bases['A']}%, T={bases['T']}%",
                )
            )
        if "G" in bases and "C" in bases and abs(bases["G"] - bases["C"]) > 0.5:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="bio_chargaff_gc_mismatch",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Double-stranded DNA violates G=C: G={bases['G']}%, C={bases['C']}%",
                )
            )
        if "A" in bases and "G" in bases and abs(bases["A"] + bases["G"] - 50.0) > 0.5:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="bio_chargaff_purine_sum_not_50",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Double-stranded DNA violates A+G=50%: A={bases['A']}%, G={bases['G']}%",
                )
            )
        if "T" in bases and "C" in bases and abs(bases["T"] + bases["C"] - 50.0) > 0.5:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="bio_chargaff_pyrimidine_sum_not_50",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"Double-stranded DNA violates T+C=50%: T={bases['T']}%, C={bases['C']}%",
                )
            )
        dna_bases = {k: v for k, v in bases.items() if k in {"A", "T", "G", "C"}}
        if len(dna_bases) == 4 and abs(sum(dna_bases.values()) - 100.0) > 0.5:
            violations.append(
                InvariantViolation(
                    invariant="INV-2",
                    code="bio_base_sum_not_100",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"DNA base percentages do not sum to 100%: {dna_bases}",
                )
            )
    return violations


def check_inv2_conservation(spec: StepScaffoldProblemSpec) -> list[InvariantViolation]:
    """INV-2: Dispatch discipline-specific hard conservation checks on ``spec``."""
    violations: list[InvariantViolation] = []
    sid = spec.subject_id

    # Physics: 7D SI dimension consistency across steps AND final_answer
    # Only the last step's unit applies to final_answer (never bleed an intermediate step's unit).
    if sid in {"j_phys", "h_phys"}:
        last_step_unit: str | None = None
        for idx, step in enumerate(spec.steps):
            step_unit = step.unit_suffix or _QUANTITY_KIND_DEFAULT_UNIT.get(
                str(step.quantity_kind or "").strip().lower()
            )
            if step_unit:
                violations.extend(
                    check_physics_dimension_consistency(
                        step.expected_answer,
                        expected_unit=step_unit,
                        subject_id=sid,
                        item_id=f"{spec.problem_id}.{step.step_id}",
                    )
                )
            if idx == len(spec.steps) - 1:
                last_step_unit = step_unit
        if last_step_unit and spec.final_answer:
            violations.extend(
                check_physics_dimension_consistency(
                    spec.final_answer,
                    expected_unit=last_step_unit,
                    subject_id=sid,
                    item_id=f"{spec.problem_id}.final_answer",
                )
            )

    # Chemistry: atom & charge conservation on equation answers / steps
    if sid in {"j_chem", "h_chem"}:
        if any(tok in spec.final_answer for tok in ("=", "→", "->", "⇌")):
            violations.extend(
                check_chemistry_equation_conservation(
                    spec.final_answer,
                    subject_id=sid,
                    item_id=spec.problem_id,
                )
            )
        for step in spec.steps:
            if step.answer_type == "equation" or any(tok in step.expected_answer for tok in ("=", "→", "->", "⇌")):
                violations.extend(
                    check_chemistry_equation_conservation(
                        step.expected_answer,
                        subject_id=sid,
                        item_id=f"{spec.problem_id}.{step.step_id}",
                    )
                )

    # Math / Probability: interval & domain & probability bounds
    all_texts = [spec.stem_zh, spec.final_answer] + [s.prompt_zh for s in spec.steps]
    for txt in all_texts:
        violations.extend(
            check_math_domain_and_prob_conservation(txt, subject_id=sid, item_id=spec.problem_id)
        )

    # Biology: Chargaff base-pairing conservation
    if sid == "h_bio":
        for txt in all_texts:
            violations.extend(check_biology_conservation(txt, subject_id=sid, item_id=spec.problem_id))

    return violations


# ---------------------------------------------------------------------------
# INV-3: `derived` AST Safety (No non-gcd `//`, No LaTeX `\`) + Full Cartesian Zero-Crash
# ---------------------------------------------------------------------------
def _is_gcd_call_node(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name):
        if node.func.id == "gcd":
            return True
        if node.func.id in {"int", "abs"} and len(node.args) == 1:
            return _is_gcd_call_node(node.args[0])
    if (
        isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "math"
        and node.func.attr == "gcd"
    ):
        return True
    return False


def _has_non_gcd_floordiv(tree: ast.AST, gcd_vars: set[str]) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.FloorDiv):
            rhs = node.right
            is_gcd_reduction = _is_gcd_call_node(rhs) or (
                isinstance(rhs, ast.Name) and rhs.id in gcd_vars
            )
            if not is_gcd_reduction:
                return True
    return False


def audit_derived_ast(
    derived: Mapping[str, Any] | None,
    *,
    subject_id: str = "",
    item_id: str = "",
) -> list[InvariantViolation]:
    """INV-3a: Inspect ``variant_pool['derived']`` AST for unsafe ``//`` and LaTeX backslashes."""
    violations: list[InvariantViolation] = []
    if not isinstance(derived, Mapping) or not derived:
        return violations

    # First pass: collect derived variable names assigned from gcd(...)
    gcd_vars: set[str] = set()
    for dk, dv in derived.items():
        if not isinstance(dv, str):
            continue
        expr = dv.strip()
        if not expr or "{" in expr or "$" in expr or "\\" in expr:
            continue
        try:
            tree = ast.parse(_preprocess_js_ternary(expr), mode="eval")
            if _is_gcd_call_node(tree.body):
                gcd_vars.add(str(dk))
        except SyntaxError:
            pass

    for dk, dv in derived.items():
        if not isinstance(dv, str):
            continue
        expr = dv.strip()
        if not expr:
            continue

        # 1. LaTeX backslash inside derived expression
        if "\\" in expr:
            violations.append(
                InvariantViolation(
                    invariant="INV-3",
                    code="derived_latex_backslash",
                    severity="high",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"derived[{dk!r}] contains LaTeX backslash: {expr!r}",
                )
            )
            continue

        # 2. Template-formatted string expressions (contain `{...}` or `$`):
        #    audit embedded `{expr}` placeholders evaluated by loader._resolve_template_placeholder
        if "{" in expr or "$" in expr:
            for m in re.finditer(r"(?<![_^])\{([^{}]+)\}", expr):
                inner = m.group(1).strip()
                if not inner or "//" not in inner:
                    continue
                try:
                    sub_tree = ast.parse(_preprocess_js_ternary(inner), mode="eval")
                except SyntaxError:
                    continue
                if _has_non_gcd_floordiv(sub_tree, gcd_vars):
                    violations.append(
                        InvariantViolation(
                            invariant="INV-3",
                            code="derived_non_gcd_floordiv",
                            severity="high",
                            subject_id=subject_id,
                            item_id=item_id,
                            detail=f"derived[{dk!r}] template uses non-gcd floor division '//': {expr!r}",
                        )
                    )
                    break
            continue

        # 3. Python / JS-ternary expression AST validation
        prepared = _preprocess_js_ternary(expr)
        try:
            tree = ast.parse(prepared, mode="eval")
        except SyntaxError as exc:
            violations.append(
                InvariantViolation(
                    invariant="INV-3",
                    code="derived_syntax_error",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"derived[{dk!r}] SyntaxError: {exc} in {expr!r}",
                )
            )
            continue

        if _has_non_gcd_floordiv(tree, gcd_vars):
            violations.append(
                InvariantViolation(
                    invariant="INV-3",
                    code="derived_non_gcd_floordiv",
                    severity="high",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"derived[{dk!r}] uses non-gcd floor division '//': {expr!r}",
                )
            )

    return violations


def _extract_expr_names(expr: str) -> set[str]:
    try:
        tree = ast.parse(expr, mode="eval")
        return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    except SyntaxError:
        return set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", expr))


def _check_finite_values(env: Mapping[str, Any]) -> str | None:
    for k, v in env.items():
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return f"{k}={v}"
        if isinstance(v, complex):
            return f"{k}={v} (complex)"
    return None


def audit_variant_pool_cartesian(
    variant_pool: Any,
    *,
    subject_id: str = "",
    item_id: str = "",
) -> tuple[list[InvariantViolation], int, int]:
    """INV-3b: 100% full Cartesian product evaluation of ``constraint`` + ``derived``.

    Returns ``(violations, total_param_combos, valid_param_combos)``.
    """
    violations: list[InvariantViolation] = []
    if variant_pool is None:
        return violations, 0, 0

    if isinstance(variant_pool, list):
        total = len(variant_pool)
        valid = 0
        for idx, raw_var in enumerate(variant_pool):
            if not isinstance(raw_var, dict):
                continue
            base_env: dict[str, Any] = {}
            for bucket in ("scenarios", "params"):
                sub = raw_var.get(bucket)
                if isinstance(sub, dict):
                    base_env.update(sub)
            for k, v in raw_var.items():
                if k not in {"params", "constraint", "derived", "scenarios"}:
                    base_env[str(k)] = v
            derived = raw_var.get("derived")
            if isinstance(derived, dict) and derived:
                violations.extend(audit_derived_ast(derived, subject_id=subject_id, item_id=f"{item_id}[{idx}]"))
                params, raw_env, all_ok = AtlasRegistry._resolve_variant_derived(derived, base_env)
                bad_num = _check_finite_values(raw_env)
                if not all_ok or bad_num:
                    violations.append(
                        InvariantViolation(
                            invariant="INV-3",
                            code="derived_eval_crash",
                            severity="critical",
                            subject_id=subject_id,
                            item_id=item_id,
                            detail=f"variant_pool[{idx}] derived failed (all_ok={all_ok}, bad_num={bad_num}) env={base_env}",
                        )
                    )
                else:
                    valid += 1
            else:
                valid += 1
        return violations, total, valid

    if not isinstance(variant_pool, dict):
        return violations, 0, 0

    derived = variant_pool.get("derived")
    if isinstance(derived, dict) and derived:
        violations.extend(audit_derived_ast(derived, subject_id=subject_id, item_id=item_id))

    scenarios = variant_pool.get("scenarios")
    vp_params = variant_pool.get("params")
    constraint = variant_pool.get("constraint")

    list_param_keys: list[str] = []
    list_param_vals: list[list[Any]] = []
    scalar_params: dict[str, Any] = {}
    str_expr_params: dict[str, str] = {}

    if isinstance(vp_params, dict):
        for pk, pv in vp_params.items():
            kstr = str(pk)
            if isinstance(pv, list) and pv:
                list_param_keys.append(kstr)
                list_param_vals.append(pv)
            elif isinstance(pv, str):
                str_expr_params[kstr] = pv
            elif not isinstance(pv, (dict, list)):
                scalar_params[kstr] = pv

    # Determine if constraint or derived depends on any scenario dict keys
    scenario_keys: set[str] = set()
    if isinstance(scenarios, list):
        for sc in scenarios:
            if isinstance(sc, dict):
                scenario_keys.update(str(k) for k in sc.keys())

    dep_names: set[str] = set()
    if isinstance(constraint, str) and constraint.strip():
        dep_names.update(_extract_expr_names(constraint))
    if isinstance(derived, dict):
        for dv in derived.values():
            if isinstance(dv, str):
                dep_names.update(_extract_expr_names(dv))
    for pv in str_expr_params.values():
        dep_names.update(_extract_expr_names(pv))

    depends_on_scenarios = bool(scenario_keys & dep_names) and isinstance(scenarios, list) and bool(scenarios)
    iter_scenarios: list[dict[str, Any]] = (
        [s for s in scenarios if isinstance(s, dict)]
        if depends_on_scenarios
        else ([scenarios[0]] if isinstance(scenarios, list) and scenarios and isinstance(scenarios[0], dict) else [{}])
    )

    param_product = itertools.product(*list_param_vals) if list_param_vals else [()]
    total_combos = len(iter_scenarios)
    for vals in list_param_vals:
        total_combos *= len(vals)

    valid_combos = 0
    constraint_crash_reported = False
    derived_crash_reported = False

    for sc_dict in iter_scenarios:
        for combo in param_product if not list_param_vals else itertools.product(*list_param_vals):
            env: dict[str, Any] = dict(sc_dict)
            env.update(scalar_params)
            for k, v in zip(list_param_keys, combo, strict=True):
                env[k] = v
            for pk, pexpr in str_expr_params.items():
                try:
                    env[pk] = _safe_ast_eval_expr(pexpr, env)
                except Exception:
                    env[pk] = pexpr

            if isinstance(constraint, str) and constraint.strip():
                try:
                    c_ok = bool(_safe_ast_eval_expr(constraint, env))
                except Exception as exc:
                    c_ok = False
                    if not constraint_crash_reported:
                        constraint_crash_reported = True
                        violations.append(
                            InvariantViolation(
                                invariant="INV-3",
                                code="constraint_eval_crash",
                                severity="critical",
                                subject_id=subject_id,
                                item_id=item_id,
                                detail=f"constraint={constraint!r} crashed ({type(exc).__name__}: {exc}) on env={env}",
                            )
                        )
                if not c_ok:
                    continue

            if isinstance(derived, dict) and derived:
                _params, raw_env, all_ok = AtlasRegistry._resolve_variant_derived(derived, env)
                bad_num = _check_finite_values(raw_env)
                if not all_ok or bad_num:
                    if not derived_crash_reported:
                        derived_crash_reported = True
                        violations.append(
                            InvariantViolation(
                                invariant="INV-3",
                                code="derived_cartesian_crash",
                                severity="critical",
                                subject_id=subject_id,
                                item_id=item_id,
                                detail=(
                                    f"derived failed on valid Cartesian combo (all_ok={all_ok}, "
                                    f"bad_num={bad_num}) env={env}"
                                ),
                            )
                        )
                    continue
            valid_combos += 1

    if total_combos > 0 and valid_combos == 0:
        violations.append(
            InvariantViolation(
                invariant="INV-3",
                code="zero_valid_cartesian_combos",
                severity="critical",
                subject_id=subject_id,
                item_id=item_id,
                detail=f"All {total_combos} Cartesian combinations rejected by constraint or crashed in derived.",
            )
        )

    return violations, total_combos, valid_combos


# ---------------------------------------------------------------------------
# INV-4: Statutory Physical / Chemical Constants & Discipline Exception Redlines
# ---------------------------------------------------------------------------
STATUTORY_CONSTANT_REDLINES: tuple[tuple[str, frozenset[str], re.Pattern[str], str], ...] = (
    (
        "wrong_speed_of_light",
        frozenset({"j_phys", "h_phys"}),
        re.compile(
            r"(?:光速\s*\$?\s*c?|(?<![A-Za-z])c)\s*[=≈]\s*(?:"
            r"3\s*(?:×|\*|\\times)\s*10\^\{?(?:[1-7]|9|10)\}?\s*(?:\\text\{\s*m/s\s*\}|m/s)"
            r"|30{2,5}\s*(?:\\text\{\s*m/s\s*\}|m/s))"
        ),
        "Speed of light c must be 3×10^8 m/s (or 3×10^5 km/s)",
    ),
    (
        "wrong_water_density_si",
        frozenset({"j_phys", "h_phys"}),
        re.compile(
            r"(?:水的密度[^，。；]{0,20}(?:=|为)\s*1(?:\.0)?\s*(?:\\text\{\s*)?(?:kg/m\}?\^?\{?3\}?|kg/m³)"
            r"|(?:水流|水柱)[^。！？\n]{0,45}密度[^。！？\n]{0,12}(?:=|为)\s*1(?:\.0)?\s*(?:\\text\{\s*)?(?:kg/m\}?\^?\{?3\}?|kg/m³))"
        ),
        "Water density in SI is 1.0×10^3 kg/m³ (1 g/cm³), NOT 1 kg/m³",
    ),
    (
        "wrong_planck_constant_exp",
        frozenset({"h_phys"}),
        re.compile(r"普朗克常[数量]\s*\$?h?\$?\s*[=≈]\s*6\.6[23]\s*(?:×|\*|\\times)\s*10\^\{?-?(?:3[012356789]|2\d)\}?"),
        "Planck constant h must be 6.626×10^-34 J·s (6.63×10^-34)",
    ),
    (
        "wrong_elementary_charge_exp",
        frozenset({"h_phys", "j_phys"}),
        re.compile(r"元电荷\s*\$?e?\$?\s*[=≈]\s*1\.6\s*(?:×|\*|\\times)\s*10\^\{?-?(?:1[0-8]|2\d)\}?"),
        "Elementary charge e must be 1.6×10^-19 C",
    ),
    (
        "caoh2_cooling_crystallization",
        frozenset({"j_chem", "h_chem"}),
        re.compile(
            r"(?:(?:氢氧化钙|熟石灰|Ca\(OH\)(?:_?2|₂))[^。！？\n]{0,45}"
            r"(?:降温结晶|冷却热饱和溶液|溶解度随温度升高而增大)"
            r"|(?:降温结晶|冷却热饱和溶液)[^。！？\n]{0,30}(?:氢氧化钙|熟石灰|Ca\(OH\)(?:_?2|₂)))"
        ),
        "Ca(OH)2 solubility DECREASES with temperature: use heating (升温) to precipitate, NOT cooling!",
    ),
    (
        "stp_224_non_gas",
        frozenset({"h_chem"}),
        re.compile(
            r"(?:标准状况|标况)[^。！？\n]{0,30}(?:22\.4\s*L)[^。！？\n]{0,20}"
            r"(?:液态水|H_?2O\s*\(l\)|CCl_?4|SO_?3|苯|己烷)[^。！？\n]{0,15}(?:的物质的量为\s*1\s*mol|含\s*N_?A)"
        ),
        "22.4 L/mol at STP applies ONLY to gases, NOT liquid H2O/CCl4/SO3/benzene",
    ),
)


def check_inv4_statutory_constants(
    texts: Sequence[tuple[str, str]],
    *,
    subject_id: str,
    item_id: str,
    params: Mapping[str, Any] | None = None,
) -> list[InvariantViolation]:
    """INV-4: Verify statutory physical/chemical constants and exception redlines."""
    violations: list[InvariantViolation] = []
    joined_all = "\n".join(txt for _lbl, txt in texts if txt)
    for label, txt in texts:
        if not txt:
            continue
        for rule_id, subjects, pattern, msg in STATUTORY_CONSTANT_REDLINES:
            if subject_id and subject_id not in subjects:
                continue
            m = pattern.search(txt)
            if m:
                violations.append(
                    InvariantViolation(
                        invariant="INV-4",
                        code=rule_id,
                        severity="critical",
                        subject_id=subject_id,
                        item_id=item_id,
                        detail=f"[{label}] {msg} (matched: {m.group(0)!r})",
                    )
                )
    if params and subject_id in {"h_phys", "j_phys"}:
        # Catch fabricated Planck constant `h = 4, 6, 8` in photoelectric/modern physics specs
        if any(kw in joined_all for kw in ("普朗克", "光电效应", "逸出功", "极限频率", "光子能量")):
            h_val = params.get("h")
            if isinstance(h_val, (int, float)) and 0.5 <= float(h_val) <= 100.0:
                violations.append(
                    InvariantViolation(
                        invariant="INV-4",
                        code="wrong_planck_constant_param",
                        severity="critical",
                        subject_id=subject_id,
                        item_id=item_id,
                        detail=f"[params] Non-physical Planck constant h={h_val!r} in modern physics spec",
                    )
                )
    return violations


# ---------------------------------------------------------------------------
# INV-5: Format, Option Collisions, Gibberish, LaTeX Script Integrity, Boilerplate Step-1
# ---------------------------------------------------------------------------
_BOILERPLATE_VAGUE_STEM_RE = re.compile(
    r"^(?:"
    r"请根据所学知识(?:解答|分析|判断)下列问题[。：:?？]?"
    r"|下列关于(?:该知识点|本题)的说法正确的是[。：:?？]?"
    r"|针对以下条件：.{1,160}，请依次完成下列探究[。：:?？]?"
    r"|在高中物理典型(?:模型|图像|规律)的「.{1,160}」中，请分步判断物理规律适用条件与.{1,24}[。：:?？]?"
    r"|在高中生物核心实验与遗传推理「.{1,160}」情境中，(?:考察对象为「[^」]{1,40}」，)?请分步判定正确机理与实验规范[。：:?？]?"
    r"|在高等数学微积分核心定理辨析[^」]{0,40}「.{1,160}」情境中，请分步判定定理条件与等价结论[。：:?？]?"
    r"|在\s*\$?n\s*=\s*[^$]{1,12}\$?\s*阶线性代数矩阵结构分析的「.{1,160}」情境中，请分步判定矩阵运算法则与等价不变量结论[。：:?？]?"
    r")$"
)


def check_text_gibberish_and_placeholders(
    texts: Sequence[tuple[str, str]],
    *,
    subject_id: str,
    item_id: str,
    allowed_slots_by_label: Mapping[str, set[str]] | None = None,
) -> list[InvariantViolation]:
    """Scan rendered text fields for LLM gibberish, duplicate units, and unresolved placeholders."""
    violations: list[InvariantViolation] = []
    for label, txt in texts:
        if not txt:
            continue
        for code, pat in _GIBBERISH_PATTERNS:
            m = pat.search(txt)
            if m:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code=code,
                        severity="high",
                        subject_id=subject_id,
                        item_id=item_id,
                        detail=f"[{label}] matched {m.group(0)!r}",
                    )
                )
        # Check unresolved `{var}` placeholders outside valid LaTeX command/script args
        allowed_slots = allowed_slots_by_label.get(label) if allowed_slots_by_label else None
        unresolved = _find_unresolved_placeholders(txt, allowed_blank_slots=allowed_slots)
        if unresolved:
            violations.append(
                InvariantViolation(
                    invariant="INV-5",
                    code="unresolved_placeholder",
                    severity="critical",
                    subject_id=subject_id,
                    item_id=item_id,
                    detail=f"[{label}] unresolved placeholder '{{{unresolved[0]}}}' in {txt[:120]!r}",
                )
            )
    return violations


def check_inv5_spec(spec: StepScaffoldProblemSpec) -> list[InvariantViolation]:
    """INV-5: Single-spec format, bare-letter answer, option collision, and gibberish checks."""
    violations: list[InvariantViolation] = []
    sid = spec.subject_id
    pid = spec.problem_id

    # 1. Bare-letter final_answer
    if is_bare_letter_answer(spec.final_answer):
        violations.append(
            InvariantViolation(
                invariant="INV-5",
                code="bare_letter_final_answer",
                severity="critical",
                subject_id=sid,
                item_id=pid,
                detail=f"Bare-letter final_answer is forbidden: {spec.final_answer!r}",
            )
        )

    # 2. Option collisions on final_options (`ok == w_i` and `w_i == w_j`)
    if spec.final_options:
        texts = [str(o.get("text", "")).strip() for o in spec.final_options]
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                if options_equivalent(texts[i], texts[j]):
                    violations.append(
                        InvariantViolation(
                            invariant="INV-5",
                            code="final_options_collision",
                            severity="critical",
                            subject_id=sid,
                            item_id=pid,
                            detail=f"Duplicate/equivalent final_options: {texts[i]!r} == {texts[j]!r}",
                        )
                    )

    # 3. Step choice option collisions
    for step in spec.steps:
        if step.answer_type == "choice" and step.options:
            opt_vals = (
                list(step.options.values())
                if isinstance(step.options, dict)
                else [str(x) for x in step.options]
            )
            for i in range(len(opt_vals)):
                for j in range(i + 1, len(opt_vals)):
                    if options_equivalent(opt_vals[i], opt_vals[j]):
                        violations.append(
                            InvariantViolation(
                                invariant="INV-5",
                                code="step_options_collision",
                                severity="critical",
                                subject_id=sid,
                                item_id=f"{pid}.{step.step_id}",
                                detail=f"Duplicate/equivalent step options: {opt_vals[i]!r} == {opt_vals[j]!r}",
                            )
                        )

    # 4. Vague / empty stem
    stem_clean = spec.stem_zh.strip()
    if len(stem_clean) < 8 or _BOILERPLATE_VAGUE_STEM_RE.match(stem_clean):
        violations.append(
            InvariantViolation(
                invariant="INV-5",
                code="vague_or_empty_stem",
                severity="medium",
                subject_id=sid,
                item_id=pid,
                detail=f"Stem is empty or vague boilerplate: {stem_clean!r}",
            )
        )

    # 5. Gibberish / duplicate units / unresolved placeholders across fields
    fields: list[tuple[str, str]] = [
        ("stem_zh", spec.stem_zh),
        ("final_answer", spec.final_answer),
    ]
    for opt in spec.final_options:
        fields.append(("final_option", str(opt.get("text", ""))))
    allowed_slots_by_label: dict[str, set[str]] = {}
    for step in spec.steps:
        p_label = f"{step.step_id}.prompt_zh"
        fields.append((p_label, step.prompt_zh))
        if (
            step.answer_type != "choice"
            and isinstance(step.options, dict)
            and step.options
            and "{{" in step.prompt_zh
        ):
            allowed_slots_by_label[p_label] = {str(k).strip() for k in step.options.keys() if str(k).strip()}
        fields.append((f"{step.step_id}.expected_answer", step.expected_answer))
        fields.append((f"{step.step_id}.why_zh", step.why_zh))
        for h in step.hints:
            fields.append((f"{step.step_id}.h{h.level}", h.prompt_zh))

    violations.extend(
        check_text_gibberish_and_placeholders(
            fields,
            subject_id=sid,
            item_id=pid,
            allowed_slots_by_label=allowed_slots_by_label or None,
        )
    )

    # 6. Univ math KaTeX / bare-LaTeX hygiene checks
    if sid in _UNIV_MATH_SUBJECTS:
        for lbl, txt in (("final_answer", spec.final_answer),) + tuple(
            ("final_option", str(opt.get("text", ""))) for opt in spec.final_options
        ):
            stripped = re.sub(r"\$\$[\s\S]*?\$\$|\$[^$]*\$", "", txt)
            m_bare = _BARE_LATEX_CMD_RE.search(stripped)
            if m_bare:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="bare_latex_outside_math",
                        severity="high",
                        subject_id=sid,
                        item_id=pid,
                        detail=f"[{lbl}] bare LaTeX command {m_bare.group(0)!r} outside $...$ in {txt[:100]!r}",
                    )
                )
        for lbl, txt in fields:
            for m_span in _RAW_CJK_IN_MATH_SPAN_RE.finditer(txt):
                cleaned_span = re.sub(r"\\(?:text|mathrm|textbf|mbox)\{[^}]*\}", "", m_span.group(1))
                if _CJK_CHAR_RE.search(cleaned_span):
                    violations.append(
                        InvariantViolation(
                            invariant="INV-5",
                            code="raw_cjk_inside_math",
                            severity="high",
                            subject_id=sid,
                            item_id=pid,
                            detail=f"[{lbl}] raw CJK/punctuation inside math span: {m_span.group(0)[:80]!r}",
                        )
                    )
                    break

    return violations


_UNIV_KC_NAME_CACHE: dict[str, dict[str, tuple[str, ...]]] = {}
_GENERIC_STEP1_OPENER_RE = re.compile(r"^(?:处理|考察|针对|在运用|在推导与检验|解析|就|围绕)")


def _get_univ_kc_names(subject_id: str) -> dict[str, tuple[str, ...]]:
    """Lazily load L1 ``sub_kc_id -> (raw_name_zh, stripped_parens_name_zh)`` for univ math subjects."""
    cached = _UNIV_KC_NAME_CACHE.get(subject_id)
    if cached is not None:
        return cached
    mapping: dict[str, tuple[str, ...]] = {}
    units_dir = Path(__file__).resolve().parent / "subjects" / subject_id / "units"
    if units_dir.is_dir():
        for unit_file in sorted(units_dir.glob("u*.json")):
            try:
                data = json.loads(unit_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            for sk in data.get("sub_kcs", []):
                skid = str(sk.get("sub_kc_id") or "").strip()
                raw_nm = str(sk.get("name_zh") or "").strip()
                if not skid or len(raw_nm) < 4:
                    continue
                variants = [raw_nm]
                no_bold = raw_nm.replace("**", "").strip()
                if len(no_bold) >= 4 and no_bold not in variants:
                    variants.append(no_bold)
                no_parens = re.sub(r"（[^）]*）", "", no_bold).strip()
                if len(no_parens) >= 4 and no_parens not in variants:
                    variants.append(no_parens)
                variants.sort(key=len, reverse=True)
                mapping[skid] = tuple(variants)
    _UNIV_KC_NAME_CACHE[subject_id] = mapping
    return mapping


def check_inv5_step1_repetition(
    specs: Sequence[StepScaffoldProblemSpec],
    *,
    max_repeats: int = 2,
) -> list[InvariantViolation]:
    """INV-5: Enforce per-subject Step 1 ``prompt_zh`` repetition ceiling ``<= max_repeats`` across distinct KCs."""
    violations: list[InvariantViolation] = []
    # Deduplicate by (subject_id, atlas_kc_id or problem_id) so multi-seed renders of the same KC aren't double counted
    per_subject_prompts: dict[str, Counter[str]] = {}
    per_subject_norm_prompts: dict[str, Counter[str]] = {}
    per_subject_generic_frames: dict[str, Counter[str]] = {}
    seen_keys: set[tuple[str, str]] = set()

    for spec in specs:
        if not spec.steps:
            continue
        dedup_key = (spec.subject_id, spec.atlas_kc_id or spec.problem_id)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        p1 = re.sub(r"\s+", " ", spec.steps[0].prompt_zh.strip())
        if not p1:
            continue
        per_subject_prompts.setdefault(spec.subject_id, Counter())[p1] += 1
        if spec.subject_id in _UNIV_MATH_SUBJECTS:
            norm_p1 = re.sub(r"「[^」]+」", "「<KC>」", p1)
            kc_names = _get_univ_kc_names(spec.subject_id)
            for nm in kc_names.get(spec.atlas_kc_id, ()):
                if nm in norm_p1:
                    norm_p1 = norm_p1.replace(nm, "<KC>")
                    break
            per_subject_norm_prompts.setdefault(spec.subject_id, Counter())[norm_p1] += 1
            m_open = _GENERIC_STEP1_OPENER_RE.match(norm_p1)
            if m_open and len(norm_p1) >= 20:
                frame = f"{m_open.group(0)}<KC>...{norm_p1[-14:]}"
                per_subject_generic_frames.setdefault(spec.subject_id, Counter())[frame] += 1

    for sid, counter in per_subject_prompts.items():
        for prompt, cnt in counter.items():
            if cnt > max_repeats:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="step1_boilerplate_repetition",
                        severity="medium",
                        subject_id=sid,
                        item_id=sid,
                        detail=f"Step 1 prompt repeated {cnt} times (> {max_repeats}) in {sid}: {prompt[:80]!r}",
                    )
                )
    for sid, counter in per_subject_norm_prompts.items():
        for prompt, cnt in counter.items():
            if cnt > max_repeats:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="step1_template_boilerplate_repetition",
                        severity="high",
                        subject_id=sid,
                        item_id=sid,
                        detail=f"Step 1 KC-stuffed template repeated {cnt} times (> {max_repeats}) in {sid}: {prompt[:80]!r}",
                    )
                )
    for sid, counter in per_subject_generic_frames.items():
        for frame, cnt in counter.items():
            if cnt > max_repeats:
                violations.append(
                    InvariantViolation(
                        invariant="INV-5",
                        code="step1_template_boilerplate_repetition",
                        severity="high",
                        subject_id=sid,
                        item_id=sid,
                        detail=f"Step 1 unquoted generic boilerplate frame repeated {cnt} times (> {max_repeats}) in {sid}: {frame!r}",
                    )
                )
    return violations


# ---------------------------------------------------------------------------
# INV-6: 121-Unit Cross-Unit Keyword Blacklists & Subject Redline Regex Assertions
# ---------------------------------------------------------------------------
# High-precision topic-isolated forbidden keywords per unit family.
# Each entry maps `unit_id` -> tuple of strictly out-of-scope keywords that indicate
# cross-unit Frankenstein stitching (especially in L4 variants & L5 boss).
_H_PHYS_EM_OPTICS_MODERN = (
    "电磁感应", "磁通量", "感应电动势", "感应电流", "切割磁感线", "匀强磁场",
    "洛伦兹力", "安培力", "法拉第电磁感应", "理想变压器", "光电效应", "氢原子能级",
    "半衰期", "核裂变", "布朗运动", "分子势能", "双缝干涉", "全反射", "楞次定律",
)
_H_PHYS_MODERN_ONLY = ("光电效应", "氢原子能级", "半衰期", "核裂变", "核聚变", "德布罗意波")
_H_PHYS_THERMO_ONLY = ("布朗运动", "分子势能", "热力学第一定律", "理想气体状态方程", "等温变化")

_J_PHYS_EM_ONLY = ("欧姆定律", "电功率", "焦耳定律", "电磁铁", "电磁感应")
_J_PHYS_OPTICS_SOUND = ("凸透镜成像", "平面镜成像", "超声波", "次声波")

_H_CHEM_ORGANIC_ONLY = ("银镜反应", "酯化反应", "缩聚反应", "核磁共振氢谱", "苯酚", "醛基")
_H_CHEM_ELECTRO_ONLY = ("原电池", "电解池", "质子交换膜", "阳极反应", "阴极反应")
_H_CHEM_CRYSTAL_ONLY = ("晶胞", "均摊法", "配位数", "杂化轨道")

_H_BIO_BIOTECH_ONLY = ("PCR扩增", "限制酶", "DNA连接酶", "质粒载体", "单克隆抗体", "胚胎移植")
_H_BIO_ECOLOGY_ONLY = ("食物网", "生态位", "碳循环", "群落演替", "标志重捕法")
_H_BIO_GENETICS_ONLY = ("自由组合定律", "伴X隐性遗传", "测交", "基因频率")

_H_MATH_CALC_ONLY = ("洛必达", "极值点偏移", "二阶导数")
_H_MATH_CONIC_ONLY = ("双曲线的渐近线", "抛物线的准线", "椭圆的离心率")
_H_MATH_PROB_ONLY = ("正态分布", "超几何分布", "独立性检验", "二项分布")

_U_CALC_SERIES_ONLY = ("幂级数收敛半径", "傅里叶级数", "比值审敛法")
_U_CALC_MULTI_ONLY = ("格林公式", "高斯公式", "斯托克斯公式", "三重积分")

_U_PROB_INFERENCE_ONLY = ("显著性水平", "拒绝域", "置信区间", "单因素方差分析", "最小二乘回归")

UNIT_CROSS_KEYWORD_BLACKLIST: dict[str, tuple[str, ...]] = {
    # --- h_phys (13 units) ---
    "h_phys.u01": _H_PHYS_EM_OPTICS_MODERN + ("核聚变", "德布罗意波", "万有引力", "开普勒", "完全非弹性碰撞", "欧姆定律"),
    "h_phys.u02": _H_PHYS_EM_OPTICS_MODERN + ("核聚变", "德布罗意波", "开普勒", "第一宇宙速度", "完全非弹性碰撞"),
    "h_phys.u03": _H_PHYS_EM_OPTICS_MODERN + ("核聚变", "德布罗意波", "完全非弹性碰撞", "自感系数", "自感电动势", "亨利"),
    "h_phys.u04": ("电磁感应", "磁通量", "感应电动势", "感应电流", "切割磁感线", "匀强磁场", "洛伦兹力", "安培力", "理想变压器", "光电效应", "氢原子能级", "半衰期", "核裂变", "核聚变", "布朗运动", "分子势能", "双缝干涉", "楞次定律", "完全非弹性碰撞"),
    "h_phys.u05": ("电磁感应", "磁通量", "感应电动势", "感应电流", "切割磁感线", "匀强磁场", "洛伦兹力", "安培力", "理想变压器", "光电效应", "氢原子能级", "半衰期", "核裂变", "核聚变", "布朗运动", "分子势能", "双缝干涉", "楞次定律"),
    "h_phys.u06": ("电磁感应", "磁通量", "感应电动势", "感应电流", "切割磁感线", "楞次定律", "理想变压器", "光电效应", "氢原子能级", "半衰期", "核裂变", "核聚变", "布朗运动", "分子势能", "双缝干涉", "光的全反射"),
    "h_phys.u07": ("万有引力", "开普勒", "光电效应", "氢原子能级", "半衰期", "核裂变", "核聚变", "布朗运动", "双缝干涉", "光的全反射", "分子势能", "完全非弹性碰撞"),
    "h_phys.u08": ("电磁感应", "磁通量", "感应电动势", "楞次定律", "理想变压器", "半衰期", "核裂变", "核聚变", "布朗运动", "分子势能", "双缝干涉", "光的全反射"),
    "h_phys.u09": ("电磁感应", "磁通量", "感应电动势", "楞次定律", "洛伦兹力", "安培力", "理想变压器", "半衰期", "核裂变", "核聚变", "氢原子能级", "布朗运动", "分子势能", "万有引力", "闭合电路欧姆定律"),
    "h_phys.u10": ("光电效应", "氢原子能级", "布朗运动", "分子势能", "双缝干涉", "光的全反射", "半衰期", "核裂变", "核聚变", "理想变压器", "万有引力", "完全非弹性碰撞"),
    "h_phys.u11": ("光电效应", "氢原子能级", "布朗运动", "分子势能", "双缝干涉", "光的全反射", "半衰期", "核裂变", "核聚变", "万有引力", "完全非弹性碰撞"),
    "h_phys.u12": ("电磁感应", "磁通量", "感应电动势", "洛伦兹力", "安培力", "楞次定律", "理想变压器", "双缝干涉", "光的全反射", "万有引力", "半衰期", "光电效应", "原子能级", "核裂变", "核聚变", "完全非弹性碰撞"),
    "h_phys.u13": ("电磁感应", "磁通量", "楞次定律", "理想变压器", "布朗运动", "分子势能", "万有引力", "闭合电路欧姆定律", "完全非弹性碰撞"),
    # --- j_phys (12 units) ---
    "j_phys.u01": _J_PHYS_EM_ONLY + _J_PHYS_OPTICS_SOUND + ("浮力", "阿基米德原理", "热机效率", "核裂变", "核聚变"),
    "j_phys.u02": _J_PHYS_EM_ONLY + ("凸透镜成像", "浮力", "阿基米德原理", "比热容", "热机效率", "核裂变", "核聚变"),
    "j_phys.u03": _J_PHYS_EM_ONLY + _J_PHYS_OPTICS_SOUND + ("阿基米德原理", "核裂变", "核聚变"),
    "j_phys.u04": _J_PHYS_EM_ONLY + ("超声波", "阿基米德原理", "热机效率", "核裂变", "核聚变"),
    "j_phys.u05": _J_PHYS_EM_ONLY + _J_PHYS_OPTICS_SOUND + ("热机效率", "核裂变", "核聚变"),
    "j_phys.u06": _J_PHYS_EM_ONLY + _J_PHYS_OPTICS_SOUND + ("热机效率", "核裂变", "核聚变"),
    "j_phys.u07": _J_PHYS_EM_ONLY + _J_PHYS_OPTICS_SOUND + ("热机效率", "核裂变", "核聚变"),
    "j_phys.u08": ("凸透镜成像", "平面镜成像", "超声波", "电磁铁", "欧姆定律", "电功率", "焦耳定律"),
    "j_phys.u09": _J_PHYS_OPTICS_SOUND + ("阿基米德原理", "电磁铁", "欧姆定律", "电功率"),
    "j_phys.u10": _J_PHYS_OPTICS_SOUND + ("阿基米德原理", "热机效率", "核裂变", "核聚变"),
    "j_phys.u11": _J_PHYS_OPTICS_SOUND + ("阿基米德原理", "核裂变", "核聚变"),
    "j_phys.u12": _J_PHYS_OPTICS_SOUND + ("阿基米德原理",),
    # --- h_chem (13 units) ---
    "h_chem.u01": _H_CHEM_ORGANIC_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u02": _H_CHEM_ORGANIC_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u03": _H_CHEM_ORGANIC_ONLY + ("质子交换膜",),
    "h_chem.u04": _H_CHEM_ORGANIC_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u05": _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u06": _H_CHEM_ORGANIC_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u07": _H_CHEM_ORGANIC_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u08": _H_CHEM_ORGANIC_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u09": _H_CHEM_ORGANIC_ONLY + _H_CHEM_ELECTRO_ONLY,
    "h_chem.u10": _H_CHEM_ORGANIC_ONLY + _H_CHEM_ELECTRO_ONLY,
    "h_chem.u11": _H_CHEM_ELECTRO_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u12": _H_CHEM_ELECTRO_ONLY + _H_CHEM_CRYSTAL_ONLY,
    "h_chem.u13": ("晶胞", "均摊法", "质子交换膜", "核磁共振氢谱"),
    # --- j_chem (10 units) ---
    "j_chem.u01": ("复分解反应", "溶解度曲线", "金属活动性顺序", "中和反应"),
    "j_chem.u02": ("复分解反应", "溶解度曲线", "中和反应"),
    "j_chem.u03": ("溶解度曲线", "中和反应", "金属活动性顺序"),
    "j_chem.u04": ("溶解度曲线", "复分解反应", "中和反应"),
    "j_chem.u05": ("溶解度曲线",),
    "j_chem.u06": ("溶解度曲线", "中和反应"),
    "j_chem.u07": ("溶解度曲线",),
    "j_chem.u08": ("金属活动性顺序",),
    "j_chem.u09": ("晶胞", "核磁共振氢谱", "洛伦兹力", "电磁感应"),
    "j_chem.u10": ("晶胞", "核磁共振氢谱", "洛伦兹力", "电磁感应"),
    # --- h_bio (12 units) ---
    "h_bio.u01": _H_BIO_BIOTECH_ONLY + _H_BIO_ECOLOGY_ONLY + _H_BIO_GENETICS_ONLY,
    "h_bio.u02": _H_BIO_BIOTECH_ONLY + _H_BIO_ECOLOGY_ONLY + _H_BIO_GENETICS_ONLY,
    "h_bio.u03": _H_BIO_BIOTECH_ONLY + _H_BIO_GENETICS_ONLY + ("标志重捕法", "群落演替"),
    "h_bio.u04": _H_BIO_BIOTECH_ONLY + _H_BIO_ECOLOGY_ONLY,
    "h_bio.u05": _H_BIO_BIOTECH_ONLY + _H_BIO_ECOLOGY_ONLY,
    "h_bio.u06": _H_BIO_BIOTECH_ONLY + _H_BIO_ECOLOGY_ONLY,
    "h_bio.u07": _H_BIO_ECOLOGY_ONLY + ("胚胎移植", "单克隆抗体"),
    "h_bio.u08": _H_BIO_BIOTECH_ONLY + _H_BIO_ECOLOGY_ONLY + _H_BIO_GENETICS_ONLY,
    "h_bio.u09": _H_BIO_ECOLOGY_ONLY + _H_BIO_GENETICS_ONLY + ("PCR扩增", "胚胎移植"),
    "h_bio.u10": _H_BIO_BIOTECH_ONLY + ("伴X隐性遗传", "测交"),
    "h_bio.u11": _H_BIO_ECOLOGY_ONLY + ("伴X隐性遗传",),
    "h_bio.u12": _H_BIO_ECOLOGY_ONLY,
    # --- h_math (14 units) ---
    "h_math.u01": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY + _H_MATH_CALC_ONLY,
    "h_math.u02": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY,
    "h_math.u03": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY,
    "h_math.u04": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY,
    "h_math.u05": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY,
    "h_math.u06": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY + _H_MATH_CALC_ONLY,
    "h_math.u07": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY + _H_MATH_CALC_ONLY,
    "h_math.u08": _H_MATH_CONIC_ONLY + _H_MATH_CALC_ONLY,
    "h_math.u09": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY,
    "h_math.u10": _H_MATH_PROB_ONLY,
    "h_math.u11": _H_MATH_PROB_ONLY,
    "h_math.u12": _H_MATH_CONIC_ONLY + _H_MATH_PROB_ONLY,
    "h_math.u13": _H_MATH_PROB_ONLY,
    "h_math.u14": _H_MATH_CONIC_ONLY,
    # --- j_math (14 units) ---
    "j_math.u01": ("勾股定理", "一元二次方程", "反比例函数", "圆周角", "锐角三角函数", "相似三角形"),
    "j_math.u02": ("一元二次方程", "反比例函数", "锐角三角函数", "二次根式"),
    "j_math.u03": ("一元二次方程", "反比例函数", "二次根式", "箱线图"),
    "j_math.u04": ("一元二次方程", "反比例函数", "圆周角", "锐角三角函数"),
    "j_math.u05": ("勾股定理", "一元二次方程", "圆周角", "锐角三角函数"),
    "j_math.u06": ("一元二次方程", "反比例函数", "锐角三角函数", "箱线图"),
    "j_math.u07": ("圆周角", "锐角三角函数", "相似三角形", "箱线图"),
    "j_math.u08": ("圆周角", "反比例函数", "箱线图"),
    "j_math.u09": ("一元二次方程", "反比例函数", "箱线图"),
    "j_math.u10": ("圆周角", "锐角三角函数", "相似三角形"),
    "j_math.u11": ("箱线图",),
    "j_math.u12": ("箱线图",),
    "j_math.u13": ("箱线图",),
    "j_math.u14": ("箱线图",),
    # --- u_calc (12 units) ---
    "u_calc.u01": _U_CALC_SERIES_ONLY + _U_CALC_MULTI_ONLY,
    "u_calc.u02": _U_CALC_SERIES_ONLY + _U_CALC_MULTI_ONLY,
    "u_calc.u03": _U_CALC_SERIES_ONLY + _U_CALC_MULTI_ONLY,
    "u_calc.u04": _U_CALC_SERIES_ONLY + _U_CALC_MULTI_ONLY,
    "u_calc.u05": _U_CALC_SERIES_ONLY + _U_CALC_MULTI_ONLY,
    "u_calc.u06": _U_CALC_SERIES_ONLY + ("格林公式", "高斯公式", "斯托克斯公式"),
    "u_calc.u07": _U_CALC_MULTI_ONLY + ("傅里叶级数",),
    "u_calc.u08": _U_CALC_SERIES_ONLY + ("格林公式", "高斯公式", "斯托克斯公式"),
    "u_calc.u09": _U_CALC_SERIES_ONLY + ("格林公式", "高斯公式", "斯托克斯公式"),
    "u_calc.u10": _U_CALC_SERIES_ONLY + ("斯托克斯公式",),
    "u_calc.u11": _U_CALC_SERIES_ONLY,
    "u_calc.u12": _U_CALC_MULTI_ONLY,
    # --- u_linalg (10 units) ---
    "u_linalg.u01": ("施密特正交化", "二次型", "正定矩阵", "奇异值分解", "SVD"),
    "u_linalg.u02": ("施密特正交化", "二次型", "正定矩阵", "奇异值分解", "SVD"),
    "u_linalg.u03": ("施密特正交化", "二次型", "正定矩阵", "奇异值分解", "SVD"),
    "u_linalg.u04": ("二次型", "正定矩阵", "奇异值分解", "SVD"),
    "u_linalg.u05": ("二次型", "正定矩阵", "奇异值分解", "SVD"),
    "u_linalg.u06": ("二次型", "惯性指数"),
    "u_linalg.u07": ("傅里叶级数", "格林公式", "高斯公式", "斯托克斯公式", "显著性水平"),
    "u_linalg.u08": ("傅里叶级数", "格林公式", "高斯公式", "斯托克斯公式", "显著性水平"),
    "u_linalg.u09": ("傅里叶级数", "格林公式", "高斯公式", "斯托克斯公式", "显著性水平"),
    "u_linalg.u10": ("傅里叶级数", "格林公式", "高斯公式", "斯托克斯公式", "显著性水平"),
    # --- u_prob (11 units) ---
    "u_prob.u01": _U_PROB_INFERENCE_ONLY + ("中心极限定理", "切比雪夫不等式"),
    "u_prob.u02": _U_PROB_INFERENCE_ONLY,
    "u_prob.u03": _U_PROB_INFERENCE_ONLY,
    "u_prob.u04": _U_PROB_INFERENCE_ONLY,
    "u_prob.u05": _U_PROB_INFERENCE_ONLY,
    "u_prob.u06": ("单因素方差分析", "最小二乘回归"),
    "u_prob.u07": ("单因素方差分析", "最小二乘回归"),
    "u_prob.u08": ("单因素方差分析",),
    "u_prob.u09": ("单因素方差分析",),
    "u_prob.u10": ("格林公式", "斯托克斯公式", "施密特正交化", "二次型"),
    "u_prob.u11": ("格林公式", "斯托克斯公式", "施密特正交化", "二次型"),
}


# Discipline axiom redline positive-assertion regexes (statements that are ALWAYS false
# when asserted affirmatively in explanations, correct answers, feynman cards, or trees).
# Guarded with negative lookbehind/context for negation markers (`不是`, `不能`, `并非`, `错误`, `误区`)
# to minimize false positives on pitfall warnings.
_NEGATION_GUARD = r"(?<!不是)(?<!不能)(?<!并非)(?<!并非是)(?<!误以为)(?<!错以为)"

SUBJECT_REDLINE_RULES: tuple[tuple[str, frozenset[str], re.Pattern[str], str], ...] = (
    (
        "h_phys_spring_instant_zero",
        frozenset({"h_phys"}),
        re.compile(
            r"弹簧(?:弹力|的弹力)[^，,；;。！？\n]{0,18}"
            r"(?:(?:会?瞬间)?(?:突变(?:为|至)|变为|降为|归为?)[？?：:]?\s*"
            r"\$?\s*(?:\\(?:mathrm|text|mathbf)\{\s*)?(?:0(?:\.0+)?(?![.\d])|零)|立即消失)"
        ),
        "Spring force CANNOT jump instantaneously to zero (unlike an inextensible string).",
    ),
    (
        "h_phys_xt_area_displacement",
        frozenset({"h_phys", "j_phys"}),
        re.compile(
            r"(?:\$?[xs]\$?\s*[-—–]\s*\$?t\$?)\s*图(?:像|象)?"
            r"(?:(?!(?:\$?[va]\$?\s*[-—–]\s*\$?t\$?|速度[-—–]时间))[^。！？\n]){0,45}面积(?:表示|等于|代表)位移"
        ),
        "Area under v-t graph is displacement; area under x-t graph is NOT displacement!",
    ),
    (
        "h_phys_deflection_half_chord",
        frozenset({"h_phys"}),
        re.compile(r"偏向角[^。！？\n]{0,12}(?:等于|是|为)\s*(?:弦切角的\s*一半|1/2\s*弦切角)"),
        "Deflection angle equals 2× chord-tangent angle (and equals central angle), NOT half!",
    ),
    (
        "h_phys_ohmmeter_red_positive",
        frozenset({"h_phys"}),
        re.compile(
            r"红表笔(?:应|应该|须|总是|始终)?(?:接|连)内部(?:电源|电池)正极"
            r"|(?:欧姆(?:表|挡)|换挡后(?:必须)?(?:重新)?(?:短接)?调零)[^。！？\n]{0,25}红表笔(?:应|应该|须)?(?:接|连)正极"
            r"|欧姆(?:表|挡)[^。！？\n]{0,35}红表笔(?:应)?接二极管正极[^。！？\n]{0,20}阻值小"
        ),
        "Ohmmeter red lead connects to INTERNAL battery NEGATIVE pole (current enters red lead); forward diode conduction uses black lead on anode.",
    ),
    (
        "h_phys_neutral_plane_max_emf",
        frozenset({"h_phys"}),
        re.compile(r"(?<!垂直)(?<!垂直于)中性面[^；;。！？\n]{0,35}(?:感应电动势最大|电动势(?:达到)?最大|电流最大)"),
        "At neutral plane, magnetic flux is max and induced EMF/current is ZERO.",
    ),
    (
        "h_phys_r_lt_r0_ep_decreases",
        frozenset({"h_phys"}),
        re.compile(r"r\s*<\s*r_?\{?0\}?[^。！？\n]{0,35}分子势能[^。！？\n]{0,14}随[^。！？\n]{0,10}(?:增大|增加)而(?:增大|增加)"),
        "For r < r0, intermolecular force is repulsive, so E_p DECREASES as r increases toward r0.",
    ),
    (
        "h_phys_half_deflect_plus_half_rx",
        frozenset({"h_phys"}),
        re.compile(r"r1\s*\+\s*rx\s*\+\s*0\.5\s*\*\s*rx"),
        "Half-deflection exact Kirchhoff formula is (r1*rx)/(r1+rx), NOT (r1*rx)/(r1+1.5*rx).",
    ),
    (
        "j_phys_inertia_is_force",
        frozenset({"j_phys", "h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:受到|产生|施加)惯性(?:力|的作用)"),
        "Inertia is a property of matter, NOT a force ('受到惯性' is a canonical misconception).",
    ),
    (
        "h_phys_parallel_current_proportional",
        frozenset({"h_phys", "j_phys"}),
        re.compile(
            r"并联(?:电路|支路)?[^，,；;。！？\n]{0,18}(?:电流与(?:各支路)?(?:电阻|阻值)成正比|(?:按(?:电阻|阻值))?正比分流)"
        ),
        "Parallel branches split current INVERSELY proportional to resistance (I1:I2 = R2:R1), NEVER directly proportional!",
    ),
    (
        "h_phys_circular_vt_area_disp",
        frozenset({"h_phys"}),
        re.compile(r"圆周运动[^。！？\n]{0,30}(?:\$?v\$?\s*[-—–]\s*\$?t\$?|速度[-—–]时间)[^。！？\n]{0,20}面积[^。！？\n]{0,12}(?:算|求|表示|等于)位移"),
        "For circular motion, speed-time graph area gives arc length (distance), NOT vector displacement!",
    ),
    (
        "h_phys_cap_disconnected_u_const",
        frozenset({"h_phys"}),
        re.compile(r"断开电源(?:后)?[^，,；;。！？\n]{0,18}电容器(?:两极板间)?(?:电压|电势差)(?:保持)?不变"),
        "After disconnecting from the power source, capacitor charge Q is constant (NOT voltage U).",
    ),
    (
        "h_phys_shm_endpoint_half_t_zero",
        frozenset({"h_phys"}),
        re.compile(
            r"(?:最大位移处|端点)[^。！？\n]{0,20}(?:经|经过)?\s*\$?(?:T\s*/\s*2|\\frac\{T\}\{2\})\$?"
            r"[^。！？\n]{0,16}位移(?:一定)?(?:为|等于)\s*(?:\$?0(?:\.0+)?(?![.\d])\$?|零)"
        ),
        "In SHM starting from an endpoint, displacement after T/2 has magnitude 2A (NOT 0).",
    ),
    (
        "j_phys_contains_heat",
        frozenset({"j_phys", "h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:物体|物质|各自)(?:含有|具有)(?:较多|较少|很多|一定)?的?热量"),
        "Heat (热量) is a process quantity, NEVER a state property contained in an object ('含有热量' is invalid).",
    ),
    (
        "j_phys_hydrometer_scale_inverted",
        frozenset({"j_phys"}),
        re.compile(r"密度计(?:的)?刻度[^，,；;。！？\n]{0,10}上大下小"),
        "Hydrometer scale increases DOWNWARD (上小下大) because denser liquid requires less submerged volume.",
    ),
    (
        "j_phys_pendulum_top_uniform_motion",
        frozenset({"j_phys", "h_phys"}),
        re.compile(r"单摆[^。！？\n]{0,12}最高点[^。！？\n]{0,25}外力(?:突然)?消失[^。！？\n]{0,15}匀速直线运动"),
        "At the highest point of a pendulum, instantaneous velocity is 0, so removing all forces leaves it AT REST.",
    ),
    (
        "j_phys_headrest_braking_forward",
        frozenset({"j_phys"}),
        re.compile(r"头枕[^。！？\n]{0,18}(?:急刹车|突然减速)[^。！？\n]{0,18}防止[^。！？\n]{0,10}向前"),
        "Car headrests protect against rearward neck whip during rear-end collisions/acceleration, NOT forward pitch during braking.",
    ),
    (
        "j_phys_pier_buoyancy",
        frozenset({"j_phys", "h_phys"}),
        re.compile(_NEGATION_GUARD + r"桥墩[^，,；;。！？\n]{0,12}(?:受到|存在)浮力"),
        "A bridge pier embedded in the riverbed has no upward water pressure on its bottom and experiences NO buoyancy.",
    ),
    (
        "h_phys_static_friction_never_works",
        frozenset({"h_phys", "j_phys"}),
        re.compile(_NEGATION_GUARD + r"静摩擦力(?:一定|总是|永远|绝对)?不做功"),
        "Static friction CAN do positive, negative, or zero work (only a pair of static friction forces sums to zero net work).",
    ),
    (
        "h_phys_voltmeter_parallel_resistor",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"改装电压表[^，,；;。！？\n]{0,14}(?:应|需|须|要|加个|通过)?并联[^，,；;。！？\n]{0,10}电阻"),
        "Converting a galvanometer into a voltmeter requires a SERIES large multiplier resistor (parallel is for an ammeter!).",
    ),
    (
        "h_phys_coaxial_same_linear_v",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"同轴(?:传动|转动)?[^，,；;。！？\n]{0,12}(?:边缘)?线速度(?:相等|相同)"),
        "Coaxial wheels share equal ANGULAR velocity omega (v = omega*r scales with radius); belt/gear drives share linear velocity.",
    ),
    (
        "h_phys_top_rope_tension_inverted",
        frozenset({"h_phys"}),
        re.compile(r"轻绳[^，,；;。！？\n]{0,12}最高点[^，,；;。！？\n]{0,14}T\s*=\s*m\s*\(\s*g\s*-"),
        "At the top of a vertical circle, light-string tension is T = m(v^2/R - g), NOT m(g - v^2/R)!",
    ),
    (
        "h_phys_efield_toward_positive",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"场强[^，,；;。！？\n]{0,10}方向[^，,；;。！？\n]{0,8}指向正电荷"),
        "Electric field E points AWAY from positive charges and TOWARD negative charges.",
    ),
    (
        "h_phys_closed_cycle_zero_net_work",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:闭合|封闭)?循环(?:过程)?[^，,；;。！？\n]{0,14}(?:对外做的?)?净功(?:恒)?(?:为|等于)\s*(?:0|零)"),
        "In a closed p-V thermodynamic cycle, delta U = 0, but net work equals the ENCLOSED AREA (!= 0).",
    ),
    (
        "h_phys_isobaric_expansion_cools",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"等压膨胀[^，,；;。！？\n]{0,18}(?:温度降低|内能减少)"),
        "Isobaric expansion of an ideal gas increases V at constant p, so T rises (V/T=C) and internal energy INCREASES (delta U > 0).",
    ),
    (
        "j_phys_water_0_to_4_density_decreases",
        frozenset({"j_phys", "h_phys"}),
        re.compile(
            r"0\s*(?:\^?\\?circ|\\?°)?\s*C?\$?\s*(?:到|至|-|—|~)\s*\$?\s*4\s*(?:\^?\\?circ|\\?°)?\s*C?"
            r"[^，,；;。！？\n]{0,16}密度[^，,；;。！？\n]{0,12}(?:随温度升高而)?(?:减小|变小|降低)"
        ),
        "Water shows anomalous contraction from 0°C to 4°C: density INCREASES as temperature rises to 4°C (max at 4°C).",
    ),
    (
        "h_phys_half_life_missing_half",
        frozenset({"h_phys"}),
        re.compile(r"半衰期[^，,；;。！？\n]{0,20}m\s*=\s*m_0\^\{?t/\\?(?:tau|T)\}?"),
        "Half-life decay formula is m = m_0 * (1/2)^(t/tau), NEVER m = m_0^(t/tau)!",
    ),
    (
        "h_phys_current_transformer_fewer_secondary",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"电流互感器[^，,；;。！？\n]{0,16}副线圈[^，,；;。！？\n]{0,10}(?:少匝|匝数比原线圈少|匝数少于原线圈)"),
        "A current transformer steps DOWN current (I1/I2 = n2/n1), so secondary has MORE turns (n2 > n1), never fewer.",
    ),
    (
        "h_phys_electron_shorter_debroglie",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"电子[^。！？\n]{0,16}(?:德布罗意)?波长比质子短"),
        "Under the same accelerating voltage, lambda = h/sqrt(2mqU): smaller mass m gives a LONGER de Broglie wavelength for electrons than protons.",
    ),
    (
        "j_phys_myopia_screen_forward",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"近视眼镜[^，,；;。！？\n]{0,22}(?:光屏|屏幕)[^，,；;。！？\n]{0,8}(?:往前移|向前移动)"),
        "A concave myopia lens diverges light and increases image distance, so the screen must move AWAY from the lens (backwards), NOT forward.",
    ),
    (
        "j_phys_b_ultrasound_energy_only",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:B\s*超|超声波检查)[^，,；;。！？\n]{0,16}(?:利用了?)?(?:超声波的)?能量传递"),
        "Medical B-ultrasound imaging uses ultrasound to transmit INFORMATION, not energy (lithotripsy/cleaning uses energy).",
    ),
    (
        "j_phys_household_fuse_before_main_switch",
        frozenset({"j_phys"}),
        re.compile(r"电能表\s*(?:→|->)\s*保险(?:装置|丝)\s*(?:→|->)\s*总开关"),
        "Household circuit order MUST be meter -> main switch -> fuse/breaker (电能表→总开关→保险装置) so fuse replacement is de-energized.",
    ),
    (
        "j_phys_fiber_speed_equals_c",
        frozenset({"j_phys", "h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:光纤|光导纤维)[^，,；;。！？\n]{0,18}(?:波速|速度|传播速度)(?:恒定)?(?:为|等于)\s*\$?c?\s*=?\s*3"),
        "Light speed in optical fiber glass is v = c/n < c (~2×10^8 m/s), NOT vacuum speed c = 3×10^8 m/s.",
    ),
    (
        "h_phys_belt_same_omega",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"皮带(?:传动的?)?[^，,；;。！？\n]{0,10}角速度(?:相等|相同)"),
        "Non-slipping belt/gear drives share equal edge LINEAR velocity v (omega scales inversely with r), NOT equal angular velocity.",
    ),
    (
        "h_phys_ammeter_series_resistor",
        frozenset({"h_phys"}),
        re.compile(
            _NEGATION_GUARD
            + r"改装电流表(?:(?!(?:、|电压表))[^，,；;。！？\n]){0,14}(?:应|需|须|要|时[，,]?)串联[^，,；;。！？\n]{0,10}电阻"
        ),
        "Converting a galvanometer into an ammeter requires a PARALLEL small shunt resistor (series is for a voltmeter!).",
    ),
    (
        "h_phys_ac_heat_avg_or_peak",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:计算)?焦耳热(?:时)?(?:应|必须)?(?:使)?用(?:平均值|峰值|最大值)"),
        "AC Joule heating MUST be computed with the RMS (有效值) value, NEVER average or peak value.",
    ),
    (
        "h_phys_ac_cap_breakdown_eff_or_avg",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:计算)?电容(?:器)?耐压(?:时)?(?:应|必须)?(?:使)?用(?:有效值|平均值)"),
        "Capacitor breakdown voltage rating MUST be compared against AC PEAK (最大值/峰值), NEVER RMS or average value.",
    ),
    (
        "h_phys_elastic_pe_same_sign",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"弹簧弹力做功与弹性势能变化同号"),
        "Spring elastic force work and elastic potential energy change have OPPOSITE signs (W_elastic = -Delta E_p).",
    ),
    (
        "h_phys_projectile_v0_faster_land",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"初速度越大[^，,；;。！？\n]{0,8}落地越快"),
        "Horizontal projectile flight time t = sqrt(2h/g) depends ONLY on height h, NEVER faster for larger initial speed v0.",
    ),
    (
        "h_phys_flux_cos_plane_angle",
        frozenset({"h_phys"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:(?:Φ|Phi|\\Phi)\s*=\s*B\s*S\s*\\?cos\s*\\?theta[^。！？\n]{0,20}线圈平面(?!法线)|线圈平面(?!法线)与磁场夹角的余弦值)"
        ),
        "In Phi = B*S*cos(theta), theta is the angle between B and the coil NORMAL (for coil-plane angle alpha, use B*S*sin(alpha)).",
    ),
    (
        "h_phys_photoelectric_intensity_ek",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:增大|增加|提高)光强(?:能|可以|会)(?:提高|增大|增加)(?:光电子)?最大初动能"),
        "In the photoelectric effect, light intensity affects photocurrent only; max kinetic energy E_km = h*nu - W_0 depends ONLY on frequency.",
    ),
    (
        "j_phys_st_horiz_uniform",
        frozenset({"j_phys", "h_phys"}),
        re.compile(_NEGATION_GUARD + r"\$?[sx]\$?\s*[-—–]\s*\$?t\$?\s*图(?:像|象)?(?:中)?的?水平线(?:表示|代表)匀速"),
        "A horizontal line on an s-t / x-t graph means AT REST (only a horizontal v-t line means uniform motion).",
    ),
    (
        "j_phys_grad_cyl_parallax_inverted",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:量筒|量水时)[^。！？\n]{0,14}俯视读数(?:会)?偏小"),
        "Reading a graduated cylinder from above (俯视) gives a TOO LARGE reading (and from below/仰视 gives TOO SMALL).",
    ),
    (
        "j_phys_below_zero_count_up",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"零下刻度[^，,；;。！？\n]{0,16}(?:[，,]\s*)?(?:要|应|需)?从下往上(?:数|增大)"),
        "Below-zero thermometer scale numbers increase DOWNWARD and must be counted top-down with a minus sign.",
    ),
    (
        "j_phys_infrasound_lithotripsy",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"次声波碎石"),
        "Medical lithotripsy (体外碎石) uses ULTRASOUND (超声波), NEVER infrasound (次声波).",
    ),
    (
        "j_phys_lever_same_side_same_dir",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:(?:两端|杠杆|力矩平衡)[^。！？\n]{0,14}(?:应|必须)?同侧同向施力|^同侧同向施力)"),
        "To balance a lever, forces on the SAME side of the fulcrum must point in OPPOSITE directions (same direction only on opposite sides).",
    ),
    (
        "j_phys_total_energy_decreases",
        frozenset({"j_phys", "h_phys"}),
        re.compile(_NEGATION_GUARD + r"机械能(?:不守恒|不再守恒|并不守恒)[^。！？\n]{0,24}(?:导致)?总能量(?:会)?减少"),
        "With friction/drag, MECHANICAL energy decreases (converting to thermal energy), but TOTAL energy is ALWAYS conserved.",
    ),
    (
        "j_phys_lens_f_2f_diminished",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"f\s*<\s*u\s*<\s*2f[^。！？\n]{0,20}倒立缩小"),
        "For a convex lens with f < u < 2f, the image is inverted and MAGNIFIED (projector), NOT diminished (u > 2f is diminished).",
    ),
    (
        "h_phys_lorentz_does_work",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"洛伦兹力[^，,；;。！？\n]{0,12}(?:可能|会|能)做功"),
        "Lorentz force F = q(v × B) is ALWAYS perpendicular to velocity v and NEVER does work (even in non-uniform B).",
    ),
    (
        "h_phys_tir_sparse_to_dense",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:光是从|从)光疏介质射向光密介质[^。！？\n]{0,26}(?:才可能|才会|时?会)(?:涉及|发生)全反射"),
        "Total internal reflection ONLY occurs from optically DENSER to optically RARER medium (never sparse -> dense).",
    ),
    (
        "h_phys_vt_area_not_displacement",
        frozenset({"h_phys", "j_phys"}),
        re.compile(
            r"(?:\$?v\$?\s*[-—–]\s*\$?t\$?|速度[-—–]时间)\s*图(?:像|象)?[^。！？\n]{0,24}"
            r"(?:面积误认为位移|面积直接视为位移|面积不(?:代表|表示|等于)位移)"
        ),
        "Signed area under a rectilinear v-t graph IS displacement (only x-t graph area is NOT displacement).",
    ),
    (
        "h_phys_downstream_shortest_crossing",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:顺着水流渡河航程最短|航程最短是顺着水流)"),
        "Shortest river-crossing path requires angling the boat UPSTREAM to cancel river drift, NEVER downstream.",
    ),
    (
        "h_phys_down_decel_light",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"向下减速时(?:感觉轻|失重)"),
        "Downward deceleration has UPWARD acceleration (overweight / 超重), NOT feeling lighter.",
    ),
    (
        "h_phys_satellite_catchup_lcm",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:相距最近|追及)[^。！？\n]{0,24}周期比的最小公倍数"),
        "Coplanar satellite conjunction period is T1*T2/|T2-T1| (inner laps outer by 2π), NOT the LCM of periods.",
    ),
    (
        "h_phys_flux_depends_on_turns",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"磁通量(?!(?:变化|的变化率))(?:(?!(?:电动势|电压))[^。！？\n]){0,26}(?:需要考虑线圈的匝数|必须乘以匝数)"),
        "Magnetic flux Phi = B*S*cos(theta) is INDEPENDENT of number of coil turns N (only EMF/charge multiplies by N).",
    ),
    (
        "h_phys_caliper_micrometer_swapped",
        frozenset({"h_phys"}),
        re.compile(r"游标卡尺量金属丝直径|螺旋测微器量管内径|卡尺不适合测量内部尺寸"),
        "Micrometer (螺旋测微器) measures thin wire diameter; Vernier caliper (游标卡尺) has inner jaws for tube inner diameter.",
    ),
    (
        "h_phys_alpha_closest_dist_inverted",
        frozenset({"h_phys"}),
        re.compile(r"d\s*=\s*(?:\\frac\{kE\}\{q\^2\}|kE/q\^2)"),
        "Alpha-scattering closest approach distance is d = k*q1*q2 / E_k (inversely proportional to E_k), NEVER d = kE/q^2.",
    ),
    (
        "h_phys_wave_stops_when_source_stops",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"波源停止振动[^。！？\n]{0,12}波传播也会立即停止"),
        "Already emitted mechanical waves continue propagating through the medium even after the wave source stops vibrating.",
    ),
    (
        "h_phys_nonuniform_efield_path_dependent",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"非均匀电场中[^。！？\n]{0,12}路径(?:选择)?会影响做功"),
        "Electrostatic fields are ALWAYS conservative (work W = qU is path-independent) even when non-uniform.",
    ),
    (
        "h_phys_turntable_heavier_slides_first",
        frozenset({"h_phys"}),
        re.compile(_NEGATION_GUARD + r"质量较大的物块会先滑动"),
        "On a horizontal turntable, critical angular speed omega_c = sqrt(mu*g/r) is independent of mass m (larger radius r slides first).",
    ),
    (
        "h_phys_force_is_scalar",
        frozenset({"h_phys", "j_phys"}),
        re.compile(_NEGATION_GUARD + r"(?:绳子拉力|重力|弹力|摩擦力)是标量"),
        "Force (including tension) is a VECTOR (矢量), NEVER a scalar (标量).",
    ),
    (
        "j_phys_gravity_perp_down",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"重力(?:的)?(?:方向)?(?:始终|总是|应|是)?垂直向下"),
        "Gravity direction MUST be stated as vertically downward (竖直向下), NEVER '垂直向下' (perpendicular downward).",
    ),
    (
        "j_phys_motor_is_elec_to_mag",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"电动机(?:是|用)电生磁"),
        "Electric motor principle is force on a current-carrying conductor in a magnetic field (通电导体在磁场中受力运动), NOT '电生磁'.",
    ),
    (
        "j_phys_boiling_temp_rises",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"水沸腾时温度(?:会)?继续上升"),
        "During boiling at constant pressure, liquid temperature stays CONSTANT at the boiling point (does NOT keep rising).",
    ),
    (
        "j_phys_two_wire_rcd_imbalance",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"接触火线和零线[^。！？\n]{0,24}导致电流不平衡"),
        "During two-wire shock (live + neutral, insulated from ground), I_live == I_neutral so an RCD (漏电保护器) does NOT trip.",
    ),
    (
        "j_phys_oxygen_half_vol_half",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"氧气用去一半[^。！？\n]{0,18}体积也减半"),
        "Gas fills its entire steel cylinder: using half the oxygen halves mass and density while VOLUME stays constant.",
    ),
    (
        "j_phys_four_stroke_two_strokes_work",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"每两个冲程完成一次做功"),
        "A four-stroke internal combustion engine completes 1 power stroke every FOUR strokes (2 crankshaft revolutions), NOT every 2 strokes.",
    ),
    (
        "j_phys_series_burn_other_lit",
        frozenset({"j_phys"}),
        re.compile(_NEGATION_GUARD + r"两灯泡串联[^。！？\n]{0,16}烧毁[^。！？\n]{0,12}另一灯泡仍能亮"),
        "In a series circuit, one burnt-out bulb opens the entire circuit so the other bulb goes out immediately.",
    ),
    (
        "j_chem_catalyst_increases_yield",
        frozenset({"j_chem", "h_chem"}),
        re.compile(_NEGATION_GUARD + r"催化剂(?:能|可以)增加(?:生成物|产物|氧气)的(?:总)?质量"),
        "Catalyst changes reaction rate only, NEVER total equilibrium yield / mass of product.",
    ),
    (
        "h_bio_virus_has_cell",
        frozenset({"h_bio"}),
        re.compile(_NEGATION_GUARD + r"病毒(?:具有|有|属于)细胞结构"),
        "Viruses have NO cellular structure (and cannot be cultured on cell-free media).",
    ),
    (
        "u_linalg_eigenvector_zero",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"零向量(?:可以|能够|也)?(?:作为|是)特征向量"),
        "Zero vector can NEVER be an eigenvector by definition.",
    ),
    (
        "u_calc_param_d2y_wrong_formula",
        frozenset({"u_calc"}),
        re.compile(
            r"\\frac\{y''\(t\)\}\{\(?x'\(t\)\)?\^3\}"
            r"|x\s*=\s*e\^t[^。！？\n]{0,25}y\s*=\s*e\^\{?2t\}?[^。！？\n]{0,40}y''_?x?\s*=\s*2e\^\{?-t\}?"
        ),
        "Parametric 2nd derivative is (y''(t)x'(t)-y'(t)x''(t))/(x'(t))^3; for x=e^t, y=e^{2t}, d^2y/dx^2 = 2 (NOT 2e^{-t}).",
    ),
    (
        "u_calc_equiv_inf_in_sum_always",
        frozenset({"u_calc"}),
        re.compile(
            _NEGATION_GUARD
            + r"等价无穷小[^，,；;。！？\n]{0,18}(?:加减(?:法|项|运算)?中?)[^，,；;。！？\n]{0,12}(?:无条件|均|都|一定)(?:可|可以)(?:直接)?(?:替换|代换)"
        ),
        "Equivalent infinitesimals CANNOT be unconditionally substituted in sums/differences when leading terms cancel.",
    ),
    (
        "u_calc_lhopital_non_indet_invariant",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"非未定式[^，,；;。！？\n]{0,16}求导后极限值不变"),
        "L'Hopital's rule applies ONLY to 0/0 or inf/inf indeterminate forms; differentiating non-indeterminate ratios changes the limit.",
    ),
    (
        "u_calc_lines_imply_2d_limit",
        frozenset({"u_calc"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:沿)?(?:所有|任意)直线[^，,；;。！？\n]{0,16}极限(?:都)?相等[^，,；;。！？\n]{0,14}(?:必|即|则)(?:推出)?(?:二元|重)?极限存在"
        ),
        "Equal limits along all straight lines y=kx do NOT imply a 2D limit exists (e.g. x^2*y/(x^4+y^2) along y=x^2).",
    ),
    (
        "u_calc_unique_stationary_global_ext",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"唯一驻点[^，,；;。！？\n]{0,10}(?:必为|即为|一定是)(?:全局)?最值"),
        "A unique stationary point need NOT be a global extremum (e.g. f(x)=x^3 at 0); it must be a unique LOCAL extremum.",
    ),
    (
        "u_calc_wallis_power_half",
        frozenset({"u_calc"}),
        re.compile(r"(?:\\pi/2|\\frac\{\\pi\}\{2\})\s*\\?\)?\s*\^\s*\{?\s*n/2\s*\}?"),
        "Wallis formula multiplies even n by a single factor pi/2 (NEVER (pi/2)^{n/2}).",
    ),
    (
        "u_calc_parallelepiped_one_sixth",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"平行六面体(?:的)?体积(?:为|等于|=|是|\s)*\$?\s*(?:1/6|\\frac\{1\}\{6\})"),
        "Parallelepiped volume is |[a b c]| (factor 1/6 is for a TETRAHEDRON, not parallelepiped).",
    ),
    (
        "u_calc_line_plane_angle_cos",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"直线与平面(?:的)?夹角[^，,；;。！？\n]{0,18}\\cos\s*\\?(?:theta|varphi|alpha)\s*="),
        "Line-plane angle satisfies sin(theta) = |s·n|/(|s||n|), NOT cos(theta).",
    ),
    (
        "u_calc_lagrange_requires_eq_endpoints",
        frozenset({"u_calc"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:拉格朗日中值定理[^，,；;。！？\n]{0,36}(?:端点(?:函数)?值相等|不适用[^，,；;。！？\n]{0,18}端点(?:函数)?值不等)"
            + r"|因端点(?:函数)?值不等[^。！？\n]{0,24}拉格朗日中值定理)"
        ),
        "Lagrange MVT does NOT require f(a) = f(b) (that condition is Rolle's theorem).",
    ),
    (
        "u_calc_closed_loop_work_always_zero",
        frozenset({"u_calc"}),
        re.compile(
            _NEGATION_GUARD
            + r"闭合(?:曲线|路径|轨迹)做功(?:恒)?(?:为|等于)\s*(?:零|0)(?![^，,；;。！？\n]{0,8}(?:的)?(?:充要|充分|必要)?条件)"
        ),
        "Work along a closed curve is NOT identically 0 for a general vector field (only for conservative/potential fields).",
    ),
    (
        "u_calc_improper_0_inf_xp_converges",
        frozenset({"u_calc"}),
        re.compile(
            r"\\int_0\^\{?\+?\\?infty\}?\s*x\^\{?-p\}?\,?d?x?[^，,；;。！？\n]{0,24}"
            r"(?:p\s*>\s*1[^，,；;。！？\n]{0,12}收敛|收敛(?:条件)?[^，,；;。！？\n]{0,12}p\s*>\s*1)"
        ),
        "The doubly improper integral int_0^inf x^{-p} dx DIVERGES for ALL real p (both 0 and inf cannot converge simultaneously).",
    ),
    (
        "u_calc_alt_p_series_div_p_lt_1",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"交错\s*\$?p\$?\s*级数[^，,；;。！？\n]{0,32}p\s*<\s*1[^，,；;。！？\n]{0,10}发散"),
        "Alternating p-series sum (-1)^n / n^p converges conditionally for 0 < p <= 1 (diverges ONLY for p <= 0).",
    ),
    (
        "u_calc_1_over_x_jump_disc",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"(?:1/x|\\frac\{1\}\{x\})[^，,；;。！？\n]{0,24}(?:属于|是|为)跳跃间断"),
        "1/x at x=0 has infinite one-sided limits and is an INFINITE discontinuity (second kind), NEVER a jump discontinuity.",
    ),
    (
        "u_calc_infinitesimal_order_reversed",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"\\lim\s*\\frac\{\\beta\}\{\\alpha\}\s*=\s*0[^；;。！？\n]{0,20}\$?\\alpha\$?\s*是\s*\$?\\beta\$?\s*的高阶无穷小"),
        "lim(beta/alpha)=0 means beta is higher-order than alpha (beta = o(alpha)), NEVER alpha higher-order than beta.",
    ),
    (
        "u_linalg_eigvec_dir_unchanged_blanket",
        frozenset({"u_linalg"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:特征向量[^。！？\n]{0,32}(?:不会改变(?:它的)?方向|变换后(?:仍)?(?:保持)?方向不变|只改变长度而不改变方向|只伸缩不改变方向|而不改变方向|描述不变方向|为不变方向|下的不变方向)"
            + r"|特征向量不变方向|(?:几何|寻找矩阵|找到矩阵的)不变方向|拉伸或压缩[，,]?\s*而不改变方向|矩阵乘向量[，,]?\s*方向(?:是否)?不变"
            + r"|Av\s*=\s*(?:\\lambda|λ|&lambda;)v[^。\n]{0,12}方向不变)"
        ),
        "Eigenvectors satisfy Av = lambda*v (collinear / invariant line): lambda < 0 REVERSES direction, so do not claim blanket '方向不变' / '不变方向' / '不改变方向'.",
    ),
    (
        "u_linalg_lin_indep_nonzero_coeff",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"线性无关(?:是指|指的是|(?:的)?定义(?:为|是)|[，,]?即)存在(?:非全零|不全为零|非零)系数"),
        "Linear independence means k_1*a_1 + ... + k_s*a_s = 0 has ONLY the all-zero solution (existence of non-all-zero coefficients defines linear DEPENDENCE).",
    ),
    (
        "u_linalg_3x3_det_8_terms",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"三阶行列式[^，,；;。！？\n]{0,16}(?:共有|展开有?|含|的)\s*8\s*项"),
        "A 3x3 determinant has 3! = 6 permutation terms (3 positive + 3 negative), NEVER 8 terms.",
    ),
    (
        "u_linalg_svd_sqrt_eig_of_A",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"奇异值(?:就)?是(?:原矩阵\s*\$?A\$?\s*的)?特征值的平方根"),
        "Singular values of A are sqrt(eigenvalues of A^T A), NOT sqrt(eigenvalues of A).",
    ),
    (
        "u_linalg_semidef_leading_minor_suff",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"半正定(?:的)?判据(?:是|为)顺序主子式(?:全|全部)?(?:大于等于|>=|\\ge)\s*(?:零|0)"),
        "Positive semidefiniteness requires ALL principal minors >= 0 (NOT merely leading principal minors; counterexample diag(0, -1)).",
    ),
    (
        "u_linalg_congruence_preserves_det",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"合同(?:矩阵|变换|关系)[^。！？\n不非未]{0,16}(?:行列式(?:数值)?(?:相等|相同|不变)|保持行列式(?:和迹)?不变)"),
        "Congruence C^TAC preserves rank and inertia (p, q) and determinant SIGN (|C^TAC| = |C|^2|A|), NOT determinant value or trace.",
    ),
    (
        "u_linalg_col_op_changes_rank",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"(?:初等)?列变换(?:会|可以|可能)改变(?:矩阵的)?秩"),
        "Elementary column operations preserve matrix rank (just like elementary row operations).",
    ),
    (
        "u_calc_alt_harmonic_abs_conv",
        frozenset({"u_calc"}),
        re.compile(_NEGATION_GUARD + r"交错(?:调和)?级数[^，,；;。！？\n]{0,20}\\frac\{\(-1\)\^n\}\{n\}[^，,；;。！？\n]{0,12}(?:是|为)?绝对收敛(?!还是条件收敛)"),
        "The alternating harmonic series sum (-1)^n / n is CONDITIONALLY convergent (since sum 1/n diverges), NEVER absolutely convergent.",
    ),
    (
        "u_prob_t_stat_not_pivotal",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"t\s*统计量\)?(?:不再是|不是)枢轴量"),
        "When population variance sigma^2 is unknown, T = (X_bar - mu)/(S/sqrt(n)) ~ t(n-1) IS a valid pivotal quantity (depends on mu only, known distribution).",
    ),
    (
        "u_linalg_tri_det_antidiag_sign",
        frozenset({"u_linalg"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:(?:上|下)三角行列式[^，,；;。！？\n副]{0,20}(?:等于|为|需乘|须乘|乘以)[^，,；;。！？\n副]{0,12}\(-1\)\^\{?n\(n-1\)/2\}?"
            + r"|行列式是矩阵主对角线元素乘积的代数和)"
        ),
        "Upper/lower triangular determinant equals the product of main diagonal entries WITHOUT (-1)^{n(n-1)/2} (that sign is only for anti-diagonal matrices).",
    ),
    (
        "u_linalg_svd_uv_subspace_swapped",
        frozenset({"u_linalg"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:\$?U\$?\s*(?:的列|给出|对应)[^，,；;。！？\n]{0,18}行空间|\$?U\$?\s*(?:和|与)\s*\$?V\$?\s*(?:分别)?(?:给出|对应)[^，,；;。！？\n]{0,14}行空间(?:和|与)列空间)"
        ),
        "In SVD A = U*Sigma*V^T, U spans Col(A) & Null(A^T) while V spans Row(A) & Null(A) (NEVER swapped).",
    ),
    (
        "u_linalg_sum_eigenvalues_additive",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"A\s*\+\s*B[^，,；;。！？\n]{0,18}特征值(?:为|是|等于)\s*\$?\\lambda_i\s*\+\s*\\mu_i"),
        "Eigenvalues of A + B are NOT lambda_i + mu_i in general (prove A+B positive definite via x^T(A+B)x = x^TAx + x^TBx > 0).",
    ),
    (
        "u_linalg_nonhomog_closed_add",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"非齐次[^，,；;。！？\n]{0,20}解(?:集|空间)[^，,；;。！？\n]{0,14}(?:封闭于加法|对加法封闭)"),
        "The solution set of non-homogeneous Ax = b (b != 0) is closed under NEITHER addition nor scalar multiplication.",
    ),
    (
        "u_linalg_row_op_preserves_eigenvalues",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"(?:初等)?行变换[^，,；;。！？\n不非未]{0,12}(?:不改变|保持)[^，,；;。！？\n]{0,8}特征值"),
        "Elementary row operations do NOT preserve eigenvalues (only similarity P^{-1}AP preserves eigenvalues).",
    ),
    (
        "u_linalg_matmul_commutative",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"矩阵乘法(?:一般|总是|恒)?满足交换律"),
        "Matrix multiplication is NOT commutative in general (AB != BA).",
    ),
    (
        "u_linalg_ab_zero_implies_factor_zero",
        frozenset({"u_linalg"}),
        re.compile(_NEGATION_GUARD + r"AB\s*=\s*[0O]\$?[^，,；;。！？\n]{0,10}(?:必推出|必有|推出|一定有)\s*\$?A\s*=\s*[0O]\$?\s*或\s*\$?B\s*=\s*[0O]\$?"),
        "Matrix multiplication has nonzero zero-divisors: AB = O does NOT imply A = O or B = O.",
    ),
    (
        "u_linalg_det_kA_linear",
        frozenset({"u_linalg"}),
        re.compile(r"(?:\\det\(kA\)|\|kA\|)\s*=\s*k\s*(?:\\det\(A\)|\|A\|)(?!\s*\^)"),
        "For an n×n matrix A, |kA| = k^n |A|, NOT k|A|.",
    ),
    (
        "u_prob_mut_excl_implies_indep",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"(?:互斥|互不相容)[^，,；;。！？\n不非未]{0,10}(?:必|一定|即|等价于)[^，,；;。！？\n不非未]{0,6}(?:相互)?独立"),
        "Mutually exclusive events with positive probability are NEVER independent (P(AB)=0 != P(A)P(B)).",
    ),
    (
        "u_prob_uncorr_implies_indep",
        frozenset({"u_prob"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?<!二维正态)(?<!联合正态)(?<!多元正态)(?<!联合多元正态分布，两两)(?:不相关|协方差为\s*0|\\rho\s*=\s*0)[^，,；;。！？\n不非未]{0,8}(?:必|一定|即|等价于)[^，,；;。！？\n不非未]{0,6}(?:相互|两两)?独立"
        ),
        "Uncorrelated (Cov=0) does NOT imply independent in general (only for jointly normal variables).",
    ),
    (
        "u_prob_pdf_le_one",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"(?:概率)?密度(?:函数)?[^，,；;。！？\n]{0,14}(?:不能大于\s*1|不超过\s*1|取值不超过\s*1)"),
        "Probability density f(x) CAN exceed 1 (e.g. U(0, 0.5) has f(x)=2); only the total integral must equal 1.",
    ),
    (
        "u_prob_ci_fixed_interval_prob",
        frozenset({"u_prob"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:总体均值|真值|总体参数)[^，,；;。！？\n]{0,16}(?:以|有)\s*\$?9[059]\\?%\$?[^，,；;。！？\n]{0,10}(?:的)?概率落在(?:该|此|这个)?(?:固定|具体|数字)?区间"
        ),
        "A realized numerical confidence interval does NOT assign 95% probability to the fixed parameter mu (frequentist coverage applies to the random interval procedure).",
    ),
    (
        "u_prob_pvalue_is_h0_true_prob",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"p\s*值[^，,；;。！？\n]{0,12}(?:是|等于|表示)[^，,；;。！？\n]{0,10}原假设(?:H_0)?为真的概率"),
        "The p-value is P(data as or more extreme | H_0), NEVER P(H_0 is true | data).",
    ),
    (
        "u_prob_s2_denom_n_unbiased",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"分母(?:为|是)\s*\$?n(?!\s*-)\$?[^，,；;。！？\n]{0,14}(?:是)?(?:方差的)?无偏估计"),
        "Unbiased sample variance S^2 requires denominator n-1 (dividing by n gives a biased estimator with E=(n-1)/n * sigma^2).",
    ),
    (
        "u_prob_edf_dup_jump_1_over_n",
        frozenset({"u_prob"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:(?<!无)(?<!不)(?<!非)重复(?:样本|观测)|相同(?:的)?(?:样本|观测值?))[^。！？\n]{0,26}跳跃(?:高度)?(?:应|仍)?(?:为|是)\s*\$?1/n\$?"
        ),
        "At a sample value repeated m times, the empirical CDF F_n(x) jumps by m/n (NOT 1/n).",
    ),
    (
        "u_prob_xbar_minus_mu_is_stat",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"\\bar\{X\}\s*-\s*\\mu\$?\s*(?:是一个|是|为)统计量"),
        "When population mean mu is unknown, X_bar - mu contains an unknown parameter and is NOT a statistic.",
    ),
    (
        "u_prob_unbiased_implies_consistent",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"无偏性是相合性的充分"),
        "Unbiasedness is NEITHER sufficient nor necessary for consistency (e.g. X_1 is unbiased for mu yet inconsistent).",
    ),
    (
        "u_prob_t_dist_num_div_df",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"t\$?\s*分布[^，,；;。！？\n]{0,22}分子除以自由度"),
        "In Student's t(n) = Z / sqrt(Y/n), the DENOMINATOR chi^2(n) is divided by n, NOT the numerator Z.",
    ),
    (
        "u_prob_min_cdf_product",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"最小值的\s*\$?(?:CDF|分布函数)\$?\s*(?:是|为|等于)[^，,；;。！？\n]{0,14}(?:所有|各)?\s*\$?(?:CDF|分布函数)\$?\s*的乘积"),
        "The product of CDFs [F(x)]^n is the CDF of the MAXIMUM X_(n); the MINIMUM X_(1) has CDF 1 - [1 - F(x)]^n.",
    ),
    (
        "u_prob_pdf_jump_cdf_discontinuous",
        frozenset({"u_prob"}),
        re.compile(_NEGATION_GUARD + r"分段(?:概率)?密度[^，,；;。！？\n]{0,18}跳跃[^，,；;。！？\n]{0,18}(?:导致|使得?)?(?:分布函数|CDF|\$?F\(x\)\$?)不连续"),
        "For a continuous RV with a piecewise/jumping PDF f(x), its integral CDF F(x) is ALWAYS everywhere continuous.",
    ),
    (
        "u_prob_linearity_exp_needs_indep",
        frozenset({"u_prob"}),
        re.compile(
            _NEGATION_GUARD
            + r"(?:(?:完全相关|不独立)[^，,；;。！？\n]{0,20}(?:不能|不可|无法)拆分期望"
            + r"|期望(?:的)?线性(?:可加)?性(?:要求|需要|必须)(?:两随机变量)?相互独立)"
        ),
        "Linearity of expectation E(aX+bY) = aE(X)+bE(Y) ALWAYS holds without requiring independence (unlike E(XY)=E(X)E(Y)).",
    ),
)

_CONSERVATIVE_FIELD_EXCEPTION_RE = re.compile(r"(?:保守(?:力)?场|有?势场|无旋场|单连通[^。！？\n]{0,20}Q_x\s*=\s*P_y)")
_JOINT_NORMAL_UNCORR_EXCEPTION_RE = re.compile(
    r"(?:对于联合多元正态|联合(?:多元|二维)正态|二维正态分布|多元正态分布|两个\s*0-1\s*分布|两点分布)"
)

_PITFALL_CONTEXT_RE = re.compile(
    r"(?:误区|错因|不能|不是|并非|错误|易错|切忌|切勿|绝不|而非|避免|反例|陷阱|不可|错以为|误以为|误认为|错认为|不成立|错误地|不要|切不可|误将|误把|把[^，。；！？\n]{0,18}误当|别把|不可将|禁止|某同学说|打破了|如果认为|你是否认为|旧方法认为)"
)
_SENTENCE_MISCONCEPTION_FRAME_RE = re.compile(
    r"(?:误区|错因|易错|切忌|切勿|绝不可|反例|陷阱|错以为|误以为|误认为|错认为|误将|误把|某同学说|错误地(?:认为|以为|把)|避免(?:认为|以为|把|出现)|你是否认为|如果认为|旧方法认为)"
)
_TRUTH_PIVOT_RE = re.compile(r"(?:实际上|事实上|但其实|而是|其实|正确(?:的)?(?:是|做法)|相反)")
_IN_SPAN_NEGATION_RE = re.compile(
    r"(?:误当成?|错当成?|误以为|错以为|误认为|错认为|而非|而不是|并非|绝非|绝不|并不|不会|不能|不可|不是|不一定|并不一定)"
)
_PITFALL_TRAILING_REJECTION_RE = re.compile(
    r"(?:是错的|是错误的|不对|不成立|的说法不准确|的说法是错的|是误区|这是错的|这是不对的|属(?:于)?错误|为错误|是典型的误区|是常见误区|并不正确|不正确|会导致(?:计算结果)?(?:不准确|错误|偏差)|吗\s*$|但定义明确排除)"
)


_SELF_NEGATING_REDLINE_IDS: frozenset[str] = frozenset(
    {
        "h_phys_vt_area_not_displacement",
        "u_linalg_eigvec_dir_unchanged_blanket",
        "u_linalg_row_op_preserves_eigenvalues",
        "u_prob_pdf_le_one",
        "u_prob_linearity_exp_needs_indep",
    }
)


def _is_in_pitfall_negation_context(txt: str, start: int, end: int, *, allow_in_span_negation: bool = True) -> bool:
    """Return True if match ``txt[start:end]`` is explicitly negated or rejected.

    Guards against three common bypasses:
    1. Trailing contrast clauses (``"，不是..."``) AFTER an affirmative false claim DO NOT pardon it.
    2. Unrelated negation in an earlier comma-separated clause (e.g. ``"轻绳不能维持形变，弹簧弹力突变至零"``)
       DOES NOT spill across ``，/；/：`` to pardon an affirmative false claim in the next clause.
    3. A misconception-framing intro in an earlier clause (``"切忌误以为..."``) stops applying once a
       contrastive truth pivot (``"实际上"``/``"而是"``/``"但其实"``) flips the sentence back to an
       affirmative truth statement.
    """
    if allow_in_span_negation and _IN_SPAN_NEGATION_RE.search(txt[start:end]):
        return True

    pre_start = max(0, start - 32)
    pre_sent = txt[pre_start:start]
    last_sent_sep = max((pre_sent.rfind(ch) for ch in "。！？\n"), default=-1)
    if last_sent_sep != -1:
        pre_sent = pre_sent[last_sent_sep + 1 :]

    last_clause_sep = max((pre_sent.rfind(ch) for ch in "，,；;：:"), default=-1)
    pre_clause = pre_sent[last_clause_sep + 1 :] if last_clause_sep != -1 else pre_sent
    if _PITFALL_CONTEXT_RE.search(pre_clause):
        return True

    if last_clause_sep != -1:
        earlier = pre_sent[:last_clause_sep]
        if _SENTENCE_MISCONCEPTION_FRAME_RE.search(earlier) and not _TRUTH_PIVOT_RE.search(pre_clause):
            return True

    post_segment = txt[end : min(len(txt), end + 24)]
    first_sep = min((idx for ch in "。！？\n" if (idx := post_segment.find(ch)) != -1), default=len(post_segment))
    post_segment = post_segment[:first_sep]
    return bool(_PITFALL_TRAILING_REJECTION_RE.search(post_segment))


def check_inv6_cross_unit_and_redlines(
    texts: Sequence[tuple[str, str]],
    *,
    subject_id: str,
    unit_id: str,
    item_id: str,
    check_cross_unit: bool = True,
) -> list[InvariantViolation]:
    """INV-6: Check 121-unit cross-unit keyword blacklists and subject axiom redlines."""
    violations: list[InvariantViolation] = []
    banned_kws = UNIT_CROSS_KEYWORD_BLACKLIST.get(unit_id, ()) if check_cross_unit else ()

    for label, txt in texts:
        if not txt:
            continue
        if banned_kws:
            for kw in banned_kws:
                if kw in txt:
                    violations.append(
                        InvariantViolation(
                            invariant="INV-6",
                            code="cross_unit_keyword_leak",
                            severity="high",
                            subject_id=subject_id,
                            item_id=item_id,
                            detail=f"[{label}] unit {unit_id} contains out-of-scope keyword {kw!r}",
                        )
                    )
                    break

        for rule_id, subjects, pattern, msg in SUBJECT_REDLINE_RULES:
            if subject_id and subject_id not in subjects:
                continue
            for m in pattern.finditer(txt):
                # Rule-specific exception: closed-loop work IS 0 for conservative/potential fields
                if rule_id == "u_calc_closed_loop_work_always_zero":
                    ctx_start = max(0, m.start() - 48)
                    pre_ctx = txt[ctx_start : m.start()]
                    last_brk = max((pre_ctx.rfind(ch) for ch in "。！？\n"), default=-1)
                    if last_brk != -1:
                        pre_ctx = pre_ctx[last_brk + 1 :]
                    if _CONSERVATIVE_FIELD_EXCEPTION_RE.search(pre_ctx):
                        continue
                # Rule-specific exception: uncorrelated <=> independent DOES hold for jointly normal / two Bernoulli RVs
                if rule_id == "u_prob_uncorr_implies_indep":
                    ctx_start = max(0, m.start() - 48)
                    pre_ctx = txt[ctx_start : m.start()]
                    last_brk = max((pre_ctx.rfind(ch) for ch in "。！？\n"), default=-1)
                    if last_brk != -1:
                        pre_ctx = pre_ctx[last_brk + 1 :]
                    if _JOINT_NORMAL_UNCORR_EXCEPTION_RE.search(pre_ctx):
                        continue
                # Skip if the immediate clause is explicitly warning against a misconception
                if _is_in_pitfall_negation_context(
                    txt,
                    m.start(),
                    m.end(),
                    allow_in_span_negation=(rule_id not in _SELF_NEGATING_REDLINE_IDS),
                ):
                    continue
                violations.append(
                    InvariantViolation(
                        invariant="INV-6",
                        code=rule_id,
                        severity="critical",
                        subject_id=subject_id,
                        item_id=item_id,
                        detail=f"[{label}] {msg} (matched: {m.group(0)!r})",
                    )
                )
    return violations


# ---------------------------------------------------------------------------
# INV-7: source_slices Book Whitelist Gate (Zero epmc_*, Zero gh_*, Zero Cross-Discipline)
# ---------------------------------------------------------------------------
def check_inv7_source_slices(
    source_slices_dir: Path | None = None,
    *,
    subjects: Sequence[str] = ALL_10_SUBJECTS,
) -> list[InvariantViolation]:
    """INV-7: Enforce per-subject ``book_id`` whitelist on all ``source_slices/*.jsonl.gz``."""
    violations: list[InvariantViolation] = []
    base_dir = (
        source_slices_dir
        if source_slices_dir is not None
        else Path(__file__).resolve().parent / "offline_packs" / "source_slices"
    )
    if not base_dir.is_dir():
        violations.append(
            InvariantViolation(
                invariant="INV-7",
                code="source_slices_dir_missing",
                severity="critical",
                subject_id="all",
                item_id="source_slices",
                detail=f"Directory not found: {base_dir}",
            )
        )
        return violations

    for sid in subjects:
        path = base_dir / f"{sid}.jsonl.gz"
        if not path.is_file():
            violations.append(
                InvariantViolation(
                    invariant="INV-7",
                    code="source_slice_file_missing",
                    severity="critical",
                    subject_id=sid,
                    item_id=path.name,
                    detail=f"Missing source_slices file: {path}",
                )
            )
            continue
        wl = SOURCE_SLICE_BOOK_WHITELIST.get(sid, frozenset())
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                row = json.loads(line)
                bid = str(row.get("book_id") or "").strip()
                kid = str(row.get("sub_kc_id") or f"line:{lineno}")
                if any(bid.startswith(pref) for pref in FORBIDDEN_SOURCE_BOOK_PREFIXES):
                    violations.append(
                        InvariantViolation(
                            invariant="INV-7",
                            code="forbidden_external_book_id",
                            severity="critical",
                            subject_id=sid,
                            item_id=kid,
                            detail=f"Contaminated book_id={bid!r} in {path.name}:{lineno}",
                        )
                    )
                elif wl and bid not in wl:
                    violations.append(
                        InvariantViolation(
                            invariant="INV-7",
                            code="non_whitelisted_book_id",
                            severity="critical",
                            subject_id=sid,
                            item_id=kid,
                            detail=f"Cross-discipline book_id={bid!r} not in whitelist {sorted(wl)} ({path.name}:{lineno})",
                        )
                    )
    return violations


__all__ = [
    "ALL_10_SUBJECTS",
    "FORBIDDEN_SOURCE_BOOK_PREFIXES",
    "INVARIANT_BASELINE_EXEMPTIONS",
    "SOURCE_SLICE_BOOK_WHITELIST",
    "STATUTORY_CONSTANT_REDLINES",
    "SUBJECT_REDLINE_RULES",
    "UNIT_CROSS_KEYWORD_BLACKLIST",
    "InvariantViolation",
    "audit_derived_ast",
    "audit_variant_pool_cartesian",
    "check_biology_conservation",
    "check_chemistry_equation_conservation",
    "check_inv1_independent_solver",
    "check_inv1_raw_bank_spec_cartesian",
    "check_inv2_conservation",
    "check_inv4_statutory_constants",
    "check_inv5_spec",
    "check_inv5_step1_repetition",
    "check_inv6_cross_unit_and_redlines",
    "check_inv7_source_slices",
    "check_math_domain_and_prob_conservation",
    "check_physics_dimension_consistency",
    "check_text_gibberish_and_placeholders",
    "evaluate_reference_solver",
    "is_bare_letter_answer",
    "is_invariant_exempt",
    "normalize_option_text",
    "options_equivalent",
]
