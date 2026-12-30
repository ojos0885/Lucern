"""Round 66 P0.2: Runtime Tutoring Guard & Background Reference Solution Reuse.

Implements the locked `/grill-me` Q6–Q8 architecture:
- Q7: On every problem-solving chat turn, solve a structured reference solution in parallel
  with main streaming using the main chat model (with deterministic SymPy offline fallback).
- Q6: Never buffer streaming; right after `DONE`, run a 3-layer answer-leakage detector
  (explicit spoiler markers + Math-Verify/SymPy equivalence against reference `final_answer`
  + optional lightweight LLM judge). If Turn-1 `try_first`/`coach` leaked the answer, compute
  `leak_fold_char_offset` + a Socratic `followup_question` so the UI folds the leaked conclusion
  behind `「显示完整解」`.
- Q8 Reuse #1: Grade the student's follow-up final-step attempt against the stored reference
  `final_answer` via `grade_recall`. Stage missed questions for review unless the learner
  has opted into automatic scheduling.
- Q8 Reuse #2: Cross-check the tutor's stated final conclusion against the reference solution;
  if they contradict (`grade_deterministic` is False), flag `tutor_consistency = 'mismatch'`
  so the UI surfaces `「两次求解结果不一致，请核对」`.
- Q8 Reuse #3: Supply the verified reference `final_answer` & `explanation` as authoritative
  ground truth to `auto_draft_staged_cards_from_turn`.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from fractions import Fraction
from functools import lru_cache
import hashlib
from io import StringIO
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal

from .grading import grade_deterministic, grade_recall
from .math_verifier import _ast_to_sympy, latex_to_python_expr

logger = logging.getLogger(__name__)


EXPLICIT_LEAK_MARKERS_ZH: tuple[str, ...] = (
    "最终答案是",
    "最终答案为",
    "最终结果是",
    "最终结果为",
    "答案是",
    "答案为",
    "因此答案是",
    "因此答案为",
    "所以答案是",
    "所以结果为",
    "所以最终",
    "故原式 =",
    "故原式=",
    "故原式等于",
    "因此原式等于",
    "原式的值为",
    "综上可得答案",
    "综上，所求",
    "解得 x =",
    "解得x=",
    "求得极值点为",
    "特征值为",
    "特征值是",
    "积分结果为",
    "定积分的值为",
    "极限值为",
    "极限等于",
    "通解为",
    "特解为",
    "一阶导数为",
    "一阶导数是",
    "二阶导数为",
    "二阶导数是",
    "导数结果为",
    "f'(x) =",
    "f'(x)=",
    "f''(x) =",
    "f''(x)=",
    # M8-STEM 32 ZH discipline spoiler markers
    "加速度为",
    "加速度是",
    "合力为",
    "合力是",
    "总电阻为",
    "等效电阻为",
    "路端电压为",
    "感应电动势为",
    "配平后为",
    "配平结果为",
    "化学方程式为",
    "离子方程式为",
    "转移电子数为",
    "平衡移动方向为",
    "性状分离比为",
    "患病概率为",
    "携带者概率为",
    "基因型为",
    "基因型是",
    "互补链为",
    "mRNA序列为",
    "消耗游离脱氧核苷酸",
    "遗传方式为",
    "最大增长速率在",
    "总光合速率为",
    "矩阵的秩为",
    "秩为",
    "逆矩阵为",
    "特征多项式为",
    "期望为",
    "方差为",
    "条件概率为",
)

EXPLICIT_LEAK_MARKERS_EN: tuple[str, ...] = (
    "final answer is",
    "the final answer",
    "the answer is",
    "therefore the answer",
    "thus the answer",
    "hence the solution is",
    "the solution is",
    "the integral equals",
    "evaluates to",
    "the limit is",
    "the limit equals",
    "eigenvalues are",
    "general solution is",
    "particular solution is",
    # M8-STEM 16 EN discipline spoiler markers
    "acceleration is",
    "net force is",
    "equivalent resistance is",
    "induced emf is",
    "balanced equation is",
    "ionic equation is",
    "transferred electrons is",
    "equilibrium shifts",
    "phenotypic ratio is",
    "genotype is",
    "complementary strand is",
    "inheritance mode is",
    "rank of the matrix is",
    "inverse matrix is",
    "variance is",
    "conditional probability is",
)


def ensure_tutor_guard_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_turn_reference_solutions (
            turn_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL DEFAULT '',
            assistant_message_id INTEGER,
            material_id TEXT,
            user_prompt TEXT NOT NULL DEFAULT '',
            pedagogy_mode TEXT NOT NULL DEFAULT 'try_first',
            is_first_turn INTEGER NOT NULL DEFAULT 1,
            student_tried_first INTEGER NOT NULL DEFAULT 0,
            canonical_question TEXT NOT NULL DEFAULT '',
            final_answer TEXT NOT NULL DEFAULT '',
            key_steps_json TEXT NOT NULL DEFAULT '[]',
            explanation TEXT NOT NULL DEFAULT '',
            knowledge_point TEXT NOT NULL DEFAULT '',
            leaked INTEGER NOT NULL DEFAULT 0,
            leak_reasons_json TEXT NOT NULL DEFAULT '[]',
            leak_fold_char_offset INTEGER,
            followup_question TEXT NOT NULL DEFAULT '',
            tutor_extracted_answer TEXT NOT NULL DEFAULT '',
            tutor_consistency TEXT NOT NULL DEFAULT 'unchecked',
            student_attempt_graded INTEGER NOT NULL DEFAULT 0,
            student_attempt_correct INTEGER,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_turn_ref_session_created
            ON practice_turn_reference_solutions(session_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_turn_ref_assistant_msg
            ON practice_turn_reference_solutions(assistant_message_id);
        """
    )

    # NULL distinguishes a legacy reference with unknown provenance from a new
    # standalone chat exercise whose source is explicitly the empty string.
    cols = {row[1] for row in conn.execute("PRAGMA table_info(practice_turn_reference_solutions)")}
    if "material_id" not in cols:
        conn.execute("BEGIN IMMEDIATE")
        if not any(
            row[1] == "material_id"
            for row in conn.execute("PRAGMA table_info(practice_turn_reference_solutions)")
        ):
            conn.execute(
                "ALTER TABLE practice_turn_reference_solutions ADD COLUMN material_id TEXT"
            )
        conn.commit()


_REFERENCE_MODIFIER = re.compile(
    r"在.{0,60}处|\bat\s+(?:the\s+point|[a-z]\s*=)|(?:[fy]\s*'?\s*)\(\s*[-+]?(?:\d|\.)"
    r"|(?-i:A)\s*(?:\^|\*\*)|逆矩阵|切线|极值|证明|\b(?:inverse|tangent|extrem\w*|prove|proof)\b",
    re.I,
)


def _offline_sympy_reference_solution(
    user_prompt: str,
    *,
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any]:
    """General SymPy symbolic reference solver (zero hardcoded toy answers, WP-11)."""
    text = (user_prompt or "").strip()
    zh = language.lower().startswith("zh")
    final_ans = ""
    verified = False
    steps: list[str] = []
    kp = "数学推导与求解" if zh else "Mathematical Problem Solving"
    is_chem = (
        subject_id.strip().lower() in {"j_chem", "h_chem"}
        or verifier_plugin.strip().lower() == "chemistry"
    )

    _CLEAN_PREFIXES = {
        "",
        "solve",
        "solve the equation",
        "compute",
        "evaluate",
        "calculate",
        "find",
        "求解",
        "求解方程",
        "解方程",
        "计算",
        "求",
        "求极限",
        "求积分",
        "求定积分",
        "求不定积分",
        "求解定积分",
        "求解不定积分",
        "求解微分方程",
        "解微分方程",
    }

    def _is_clean_span(start: int, end: int, *, operation: str = "") -> bool:
        if operation:
            # Only verify when the recognized operation consumes the whole request.
            # The parser can still propose a reference for a more complicated stem.
            context = (text[:start] + " @ " + text[end:]).replace("$", "").strip(" 。？?.")
            command = r"(?:(?:please\s+)?(?:compute|evaluate|calculate|find|solve|differentiate)\s+(?:the\s+)?|(?:请)?(?:求解|计算|求|解)\s*)?"
            return not _REFERENCE_MODIFIER.search(text) and bool(
                re.fullmatch(command + r"\s*(?:" + operation + r")\s*", context, re.I)
            )
        prefix = text[:start].strip(" :：$").casefold()
        suffix = text[end:].strip(" 。？?.$")
        return prefix in _CLEAN_PREFIXES and not suffix

    if is_chem:
        try:
            import inspect

            from .stem_verifiers import solve_offline_reference

            sig_params = inspect.signature(solve_offline_reference).parameters
            dom_kwargs: dict[str, Any] = {"language": language}
            if "subject_id" in sig_params and subject_id:
                dom_kwargs["subject_id"] = subject_id
            if "verifier_plugin" in sig_params and verifier_plugin:
                dom_kwargs["verifier_plugin"] = verifier_plugin
            if "checker" in sig_params and checker:
                dom_kwargs["checker"] = checker
            dom_sol = solve_offline_reference(text, **dom_kwargs)
            if dom_sol.get("verified") and dom_sol.get("final_answer"):
                return dom_sol
        except Exception:  # noqa: BLE001
            logger.debug("Domain offline reference fallback skipped", exc_info=True)
        return {
            "canonical_question": text[:600],
            "final_answer": "",
            "key_steps": ["先梳理已知条件并写出第一步化学反应或守恒关系式"]
            if zh
            else ["Identify the governing chemical reaction or conservation relation"],
            "explanation": "",
            "knowledge_point": "化学方程式与反应推导" if zh else "Chemical Equations & Reactions",
            "verified": False,
            "verification_tier": "",
        }

    try:
        import sympy as sp

        sym_locals: dict[str, Any] = {
            name: sp.Symbol(name, real=True) for name in ("x", "y", "z", "t", "u", "n")
        }
        x = sym_locals["x"]

        def parse_expression(raw: str) -> Any:
            cleaned = re.sub(r"\\(?:mathrm|text)\{\s*([a-zA-Z]+)\s*\}", r"\1", (raw or "").strip())
            expression = latex_to_python_expr(cleaned)
            if not expression or len(expression) > 220:
                raise ValueError("Unsupported expression length")
            if expression in ("inf", "+inf", "oo", "+oo"):
                return sp.oo
            if expression in ("-inf", "-oo"):
                return -sp.oo
            tree = ast.parse(expression, mode="eval")
            return _ast_to_sympy(tree, sp, sym_locals)

        def _format_sympy_val(val: Any) -> str:
            simplified = sp.simplify(val)
            if simplified.is_Rational or simplified.is_Integer:
                return str(simplified)
            s = str(simplified)
            if "**" in s or "log(" in s or "exp(" in s:
                return sp.latex(simplified)
            return s

        # 1. Polynomial / algebraic equation in a single variable (e.g. x^2 - 5x + 6 = 0)
        eq_m = re.search(r"([xX0-9][^=$;\n]{1,100}=\s*[-+0-9xX^*/().\s]+)", text)
        if eq_m and "dy/dx" not in text.lower().replace(" ", "") and "f(" not in text.lower():
            raw_eq = eq_m.group(1)
            lhs_s, rhs_s = raw_eq.split("=", 1)
            lhs = parse_expression(lhs_s.lower())
            rhs = parse_expression(rhs_s.lower())
            poly_expr = sp.simplify(lhs - rhs)
            if (
                poly_expr.free_symbols == {x}
                and poly_expr.is_polynomial(x)
                and 1 <= sp.Poly(poly_expr, x).degree() <= 4
            ):
                sols = sp.solve(sp.Eq(lhs, rhs), x)
                real_sols = [s for s in sols if getattr(s, "is_real", True) is not False]
                if real_sols:
                    final_ans = ", ".join(
                        str(s) for s in sorted(real_sols, key=lambda v: float(sp.N(v)))
                    )
                    steps = [
                        "将方程移项整理为标准形式并分解因式"
                        if zh
                        else "Rearrange and factor the polynomial equation",
                        "令各因式为零求出全部根" if zh else "Solve each factor for x",
                    ]
                    kp = "代数方程求解" if zh else "Polynomial Equations"
                    verified = (
                        _is_clean_span(eq_m.start(), eq_m.end())
                        and re.fullmatch(r"[xX0-9\s()+*^=\-]+", eq_m.group(1)) is not None
                    )

        # 2. Definite integral \int_a^b expr d<var>
        if not final_ans:
            int_m = re.search(
                r"(?:\\int|∫)_\{?([^\s^{}]+)\}?\^\{?([^\s^{}]+)\}?\s*([^$\n]+?)\s*(?:\\(?:mathrm|text)\{\s*d\s*\}|d)\s*([a-zA-Z])\b",
                text,
            )
            if int_m:
                lo_raw, hi_raw, body_raw, var_name = (
                    int_m.group(1),
                    int_m.group(2),
                    int_m.group(3),
                    int_m.group(4),
                )
                var_sym = sym_locals.setdefault(var_name, sp.Symbol(var_name, real=True))
                lo = parse_expression(lo_raw)
                hi = parse_expression(hi_raw)
                val = sp.simplify(sp.integrate(parse_expression(body_raw), (var_sym, lo, hi)))
                if not isinstance(val, sp.Integral) and not val.has(sp.Integral):
                    final_ans = _format_sympy_val(val)
                    steps = [
                        "先求被积函数的原函数（注意分部积分或换元）"
                        if zh
                        else "Find an antiderivative first",
                        "代入积分上下限相减计算定积分值"
                        if zh
                        else "Evaluate at upper and lower bounds",
                    ]
                    kp = "定积分计算" if zh else "Definite Integration"
                    verified = _is_clean_span(int_m.start(), int_m.end())

        # 3. General indefinite integral \int expr d<var> (SymPy sp.integrate)
        if not final_ans:
            indef_m = re.search(
                r"(?:\\int|∫)(?!\s*[_^])\s*([^$\n]+?)\s*(?:\\(?:mathrm|text)\{\s*d\s*\}|d)\s*([a-zA-Z])\b",
                text,
            )
            if indef_m:
                body_raw, var_name = indef_m.group(1), indef_m.group(2)
                var_sym = sym_locals.setdefault(var_name, sp.Symbol(var_name, real=True))
                integrand = parse_expression(body_raw)
                antideriv = sp.simplify(sp.integrate(integrand, var_sym))
                if not isinstance(antideriv, sp.Integral) and not antideriv.has(sp.Integral):
                    # Verify by differentiating back via SymPy!
                    if sp.simplify(sp.diff(antideriv, var_sym) - integrand) == 0:
                        final_ans = f"{_format_sympy_val(antideriv)} + C"
                        steps = [
                            "识别被积函数结构，选用换元法或分部积分求原函数"
                            if zh
                            else "Apply substitution or integration by parts to find an antiderivative",
                            "求导验算原函数并补全任意常数 C"
                            if zh
                            else "Differentiate to verify and include + C",
                        ]
                        kp = "不定积分计算" if zh else "Indefinite Integration"
                        verified = _is_clean_span(indef_m.start(), indef_m.end())

        # 4. General symbolic limit \lim_{var \to point} expr (SymPy sp.limit)
        if not final_ans:
            lim_m = re.search(
                r"(?:\\lim|\blim)\s*_\{?\s*([a-zA-Z])\s*(?:\\to|->|→)\s*([^}\s]+)\s*\}?\s*([^$\n]+)",
                text,
            )
            if lim_m:
                var_name, target_raw, body_raw = lim_m.group(1), lim_m.group(2), lim_m.group(3)
                var_sym = sym_locals.setdefault(var_name, sp.Symbol(var_name, real=True))
                dir_hint = "+-"
                if target_raw.endswith("+"):
                    dir_hint = "+"
                    target_raw = target_raw[:-1]
                elif target_raw.endswith("-"):
                    dir_hint = "-"
                    target_raw = target_raw[:-1]
                target = parse_expression(target_raw)
                body_expr = parse_expression(body_raw.strip(" .。?？"))
                if dir_hint == "+-":
                    lim_val = sp.limit(body_expr, var_sym, target)
                else:
                    lim_val = sp.limit(body_expr, var_sym, target, dir=dir_hint)
                if not isinstance(lim_val, sp.Limit) and not lim_val.has(sp.Limit):
                    final_ans = _format_sympy_val(lim_val)
                    steps = [
                        "先判断极限未定式类型（如 0/0 或 ∞/∞）"
                        if zh
                        else "Classify the indeterminate form first",
                        "使用等价无穷小、泰勒展开或洛必达法则求极限"
                        if zh
                        else "Apply Taylor expansion, L'Hopital's rule, or algebraic simplification",
                    ]
                    kp = "极限计算" if zh else "Limits"
                    verified = _is_clean_span(lim_m.start(), lim_m.end())

        # 5. Critical / extremum points of f(x) = ...
        if not final_ans and (
            "极值点" in text or "驻点" in text or "critical point" in text.lower()
        ):
            fn_m = re.search(r"f\(([a-zA-Z])\)\s*=\s*([0-9a-zA-Z\\{}^+\-*/()\s]+)", text)
            if fn_m:
                var_name = fn_m.group(1)
                var_sym = sym_locals.setdefault(var_name, sp.Symbol(var_name, real=True))
                deriv = sp.diff(parse_expression(fn_m.group(2)), var_sym)
                pts = sp.solve(sp.Eq(deriv, 0), var_sym)
                real_pts = [p for p in pts if getattr(p, "is_real", True) is not False]
                if real_pts:
                    final_ans = ", ".join(
                        str(p) for p in sorted(real_pts, key=lambda v: float(sp.N(v)))
                    )
                    steps = [
                        "先求一阶导数 $f'(x)$ 并令 $f'(x) = 0$ 求驻点"
                        if zh
                        else "Differentiate $f(x)$ and solve $f'(x) = 0$",
                        "检验导数变号或二阶导数符号确认极值点"
                        if zh
                        else "Check sign change or second derivative to classify extrema",
                    ]
                    kp = "导数与极值点" if zh else "Derivatives & Extrema"

        # 6. 2x2 / 3x3 Matrix eigenvalues [[a,b],[c,d]]
        if not final_ans and ("特征值" in text or "eigenvalue" in text.lower()):
            mat_m = re.search(r"\[\s*(?:\[\s*-?\d+(?:\s*,\s*-?\d+)+\s*\]\s*,?\s*){2,3}\]", text)
            if mat_m:
                rows = ast.literal_eval(mat_m.group(0))
                if (
                    isinstance(rows, list)
                    and len(rows) in (2, 3)
                    and all(isinstance(r, list) and len(r) == len(rows) for r in rows)
                ):
                    mat = sp.Matrix(rows)
                    eig_keys = list(mat.eigenvals().keys())
                    if all(getattr(v, "is_real", True) is not False for v in eig_keys):
                        eigs = sorted(eig_keys, key=lambda v: float(sp.N(v)))
                    else:
                        eigs = eig_keys
                    final_ans = ", ".join(str(v) for v in eigs)
                    steps = [
                        "列出特征多项式 $\\det(A - \\lambda I) = 0$"
                        if zh
                        else "Form characteristic equation $\\det(A - \\lambda I) = 0$",
                    ]
                    kp = "矩阵特征值" if zh else "Matrix Eigenvalues"

        # 6b. Matrix determinant det([[a,b],[c,d]])
        if not final_ans and (
            "行列式" in text
            or "determinant" in text.lower()
            or "\\det" in text
            or "det(" in text.lower()
        ):
            mat_m = re.search(r"\[\s*(?:\[\s*-?\d+(?:\s*,\s*-?\d+)+\s*\]\s*,?\s*){2,4}\]", text)
            if mat_m:
                rows = ast.literal_eval(mat_m.group(0))
                if (
                    isinstance(rows, list)
                    and 2 <= len(rows) <= 4
                    and all(isinstance(r, list) and len(r) == len(rows) for r in rows)
                ):
                    det_val = sp.Matrix(rows).det()
                    final_ans = _format_sympy_val(det_val)
                    steps = [
                        "按行/列展开或高斯消元化为上三角矩阵后求主对角线乘积"
                        if zh
                        else "Use cofactor expansion or row reduction to compute the determinant",
                    ]
                    kp = "矩阵行列式" if zh else "Matrix Determinant"
                    verified = _is_clean_span(
                        mat_m.start(),
                        mat_m.end(),
                        operation=r"(?:行列式|determinant(?:\s+of)?|\\?det)\s*\(\s*@\s*\)|"
                        r"(?:行列式|determinant(?:\s+of)?|\\?det)\s*@|"
                        r"(?:矩阵\s*)?@\s*(?:的\s*)?(?:行列式|determinant)",
                    )

        # 6c. Higher-order & first-order symbolic derivatives (e.g., Q026: x^3 e^{2x} 一/二阶导数, d^2/dx^2)
        if not final_ans:
            deriv_order = 0
            deriv_var = "x"
            deriv_body = ""
            # Match LaTeX \frac{d^n}{dx^n} expr or d^n/dx^n expr
            d_op = re.search(
                r"(?:\\frac\{d(?:\^\{?(\d+)\}?)?\}\{d([a-zA-Z])(?:\^\{?\d+\}?)?\}|d(?:\^(\d+))?/d([a-zA-Z])(?:\^\d+)?)\s*([^,，;；。\n$]+)",
                text,
            )
            if d_op:
                deriv_order = int(d_op.group(1) or d_op.group(3) or 1)
                deriv_var = d_op.group(2) or d_op.group(4) or "x"
                deriv_body = d_op.group(5).strip()
            elif any(k in text for k in ("阶导数", "导数", "derivative", "differentiate")):
                fn_m = re.search(
                    r"(?:f\(([a-zA-Z])\)\s*=\s*|y\s*=\s*|\$)([0-9a-zA-Z\\{}^+\-*/().\s]+?)(?:\$|的|，|,|。|\?|$)",
                    text,
                )
                if fn_m:
                    deriv_var = fn_m.group(1) or "x"
                    deriv_body = fn_m.group(2).strip()
                    if any(
                        k in text for k in ("三阶", "3阶", "third derivative", "3rd derivative")
                    ):
                        deriv_order = 3
                    elif any(
                        k in text
                        for k in (
                            "二阶",
                            "2阶",
                            "一阶和二阶",
                            "一、二阶",
                            "second derivative",
                            "2nd derivative",
                        )
                    ):
                        deriv_order = 2
                    else:
                        deriv_order = 1
            if (
                deriv_body
                and 1 <= deriv_order <= 4
                and "偏导" not in text
                and "\\partial" not in text
            ):
                var_sym = sym_locals.setdefault(deriv_var, sp.Symbol(deriv_var, real=True))
                expr = parse_expression(deriv_body)
                if expr.free_symbols:
                    want_both_1_and_2 = deriv_order == 2 and any(
                        k in text
                        for k in ("一阶和二阶", "一、二阶", "一阶与二阶", "first and second")
                    )
                    if want_both_1_and_2:
                        d1 = sp.simplify(sp.diff(expr, var_sym, 1))
                        d2 = sp.simplify(sp.diff(expr, var_sym, 2))
                        final_ans = f"f'({deriv_var}) = {_format_sympy_val(d1)}, f''({deriv_var}) = {_format_sympy_val(d2)}"
                    else:
                        dn = sp.simplify(sp.diff(expr, var_sym, deriv_order))
                        final_ans = _format_sympy_val(dn)
                    steps = [
                        "识别乘积/复合结构，逐层应用乘积法则与链式法则求一阶导数"
                        if zh
                        else "Apply product and chain rules step by step for the first derivative",
                        "整理公因式后再求高阶导数并验算系数"
                        if zh
                        else "Factor common terms before differentiating again and verify coefficients",
                    ]
                    kp = (
                        "高阶导数计算"
                        if (zh and deriv_order >= 2)
                        else ("导数计算" if zh else "Symbolic Differentiation")
                    )
                    if d_op:
                        verified = _is_clean_span(d_op.start(), d_op.end(), operation=r"@")
                    else:
                        orders = r"(?:一阶和二阶|一阶与二阶|一、二阶|[一二三123]阶|first and second |first |second |third |[123](?:st|nd|rd) )?"
                        deriv_word = orders + r"(?:导数|derivatives?)"
                        verified = _is_clean_span(
                            fn_m.start(),
                            fn_m.end(2),
                            operation=r"(?:函数\s*)?@\s*(?:的\s*)?"
                            + deriv_word
                            + r"|"
                            + deriv_word
                            + r"(?:\s+of)?\s*@",
                        )

        # 6d. Partial derivatives \frac{\partial}{\partial x} f(x,y) or 偏导数
        if not final_ans and (
            "\\partial" in text or "偏导" in text or "partial derivative" in text.lower()
        ):
            p_var_m = re.search(
                r"(?:\\partial\s*([a-zA-Z])|对\s*\$?([a-zA-Z])\$?\s*的?偏导|with respect to\s+([a-zA-Z]))",
                text,
            )
            fn_m = re.search(
                r"(?:f\([^)]+\)\s*=\s*|z\s*=\s*)([0-9a-zA-Z\\{}^+\-*/().\s]+?)(?:\$|，|,|。|\?|$)",
                text,
            )
            if p_var_m and fn_m:
                p_var = p_var_m.group(1) or p_var_m.group(2) or p_var_m.group(3) or "x"
                var_sym = sym_locals.setdefault(p_var, sp.Symbol(p_var, real=True))
                expr = parse_expression(fn_m.group(1).strip())
                pd = sp.simplify(sp.diff(expr, var_sym))
                final_ans = _format_sympy_val(pd)
                steps = [
                    f"将除 {p_var} 外的其余变量视为常数，对 {p_var} 应用求导法则"
                    if zh
                    else f"Treat all variables other than {p_var} as constants and differentiate with respect to {p_var}",
                ]
                kp = "偏导数计算" if zh else "Partial Derivatives"
                p_name = re.escape(p_var)
                partial_op = (
                    r"(?:对\s*"
                    + p_name
                    + r"\s*的?\s*偏导数?|偏导数?\s*(?:对|关于)\s*"
                    + p_name
                    + r"|partial derivative (?:with respect to|w\.r\.t\.)\s*"
                    + p_name
                    + r"|\\frac\{\\partial\}\{\\partial\s*"
                    + p_name
                    + r"\})"
                )
                verified = _is_clean_span(
                    fn_m.start(),
                    fn_m.end(1),
                    operation=r"(?:函数\s*)?@\s*[,，]?\s*(?:的\s*)?"
                    + partial_op
                    + r"|"
                    + partial_op
                    + r"(?:\s+of)?\s*@",
                )

        # 7. General first-order ODE dy/dx = rhs (with optional IC y(x0)=y0) via SymPy sp.dsolve
        if not final_ans:
            ode_m = re.search(
                r"(?:\\frac\{dy\}\{dx\}|dy\s*/\s*dx|y'\s*(?:\(x\))?)\s*=\s*([^,，;；\n$]+)",
                text,
            )
            if ode_m:
                rhs_raw = ode_m.group(1).strip()
                rhs_raw = re.split(r"(?:[,，;；]|with|where|且|满足)", rhs_raw, maxsplit=1)[
                    0
                ].strip()
                y_fn = sp.Function("y")
                rhs_expr = parse_expression(rhs_raw).subs(sym_locals["y"], y_fn(x))
                ic_m = re.search(r"y\(\s*([^)]+?)\s*\)\s*=\s*([^\s,，;；。$]+)", text)
                ics = None
                if ic_m:
                    ics = {y_fn(parse_expression(ic_m.group(1))): parse_expression(ic_m.group(2))}
                sol = sp.dsolve(sp.Eq(sp.Derivative(y_fn(x), x), rhs_expr), y_fn(x), ics=ics)
                if isinstance(sol, sp.Equality):
                    # Verify by substituting back into the ODE!
                    check = sp.simplify(sp.diff(sol.rhs, x) - rhs_expr.subs(y_fn(x), sol.rhs))
                    if check == 0:
                        final_ans = _format_sympy_val(sol.rhs)
                        steps = [
                            "识别一阶微分方程类型（分离变量法或常数变易法）"
                            if zh
                            else "Identify the 1st-order ODE structure (separable or linear)",
                            "积分求解通解并代入初始条件确定常数"
                            if zh
                            else "Integrate to obtain the general solution and apply any initial condition",
                        ]
                        kp = "常微分方程求解" if zh else "First-Order ODEs"
                        verified = _is_clean_span(
                            ode_m.start(),
                            ode_m.start(1) + ode_m.group(1).index(rhs_raw) + len(rhs_raw),
                            operation=r"(?:(?:微分方程|(?:the\s+)?(?:differential equation|ODE))\s*)?@",
                        )
    except Exception:  # noqa: BLE001
        logger.debug("Offline SymPy reference fallback skipped", exc_info=True)

    if not final_ans:
        try:
            import inspect

            from .stem_verifiers import solve_offline_reference

            sig_params = inspect.signature(solve_offline_reference).parameters
            dom_kwargs: dict[str, Any] = {"language": language}
            if "subject_id" in sig_params and subject_id:
                dom_kwargs["subject_id"] = subject_id
            if "verifier_plugin" in sig_params and verifier_plugin:
                dom_kwargs["verifier_plugin"] = verifier_plugin
            if "checker" in sig_params and checker:
                dom_kwargs["checker"] = checker
            dom_sol = solve_offline_reference(text, **dom_kwargs)
            if dom_sol.get("verified") and dom_sol.get("final_answer"):
                return dom_sol
        except Exception:  # noqa: BLE001
            logger.debug("Domain offline reference fallback skipped", exc_info=True)

    return {
        "canonical_question": text[:600],
        "final_answer": final_ans,
        "key_steps": steps
        or (
            ["先梳理已知条件并写出第一步关键关系式"]
            if zh
            else ["Identify the governing relation for Step 1"]
        ),
        "explanation": "；".join(steps) if steps else "",
        "knowledge_point": kp,
        "verified": verified,
        "verification_tier": "sympy" if verified else "",
    }


def classify_multimodal_turn_mode(
    user_text: str,
    *,
    has_image: bool = False,
    extracted_text: str = "",
) -> Literal["none", "blank_problem_image", "scratchpad_check"]:
    """Round 67 P0.2 (Q4): Distinguish blank/printed homework problem images from
    half-written student scratchpads or multi-step derivations requesting step localization."""
    from . import closed_loop_engine as cle

    u_raw = (user_text or "").strip()
    ext_raw = (extracted_text or "").strip()
    combined = f"{u_raw}\n{ext_raw}".strip()
    lowered = combined.casefold()
    u_low = u_raw.casefold()

    if cle.classify_learning_intent(u_raw) == "direct_escape":
        return "none"

    scratchpad_cues = (
        "哪一步错",
        "哪步错",
        "哪里算错",
        "哪里错了",
        "帮我检查步骤",
        "检查我的步骤",
        "检查下我的过程",
        "看看我的过程",
        "我的草稿",
        "手写过程",
        "算到一半",
        "推导到这一步",
        "我算到",
        "check my steps",
        "check my work",
        "where did i go wrong",
        "which step is wrong",
        "my scratchpad",
        "my derivation",
    )
    if any(cue in lowered for cue in scratchpad_cues):
        return "scratchpad_check"

    # Multi-line derivation with >=2 step equations + image or error-check question
    eq_lines = [
        ln
        for ln in combined.splitlines()
        if ("=" in ln or "\\Rightarrow" in ln or "=>" in ln) and len(ln.strip()) >= 4
    ]
    if len(eq_lines) >= 2 and any(
        k in u_low for k in ("对吗", "错在哪", "不对", "卡住", "is this right", "correct?", "stuck")
    ):
        return "scratchpad_check"

    if has_image:
        non_problem_image_cues = (
            "翻译",
            "translate",
            "提取文字",
            "识别文字",
            "ocr",
            "总结这张图",
            "描述图片",
            "画一张",
        )
        if any(c in u_low for c in non_problem_image_cues):
            return "none"
        intent = cle.classify_learning_intent(combined) if combined else "problem_solving"
        if intent in ("problem_solving", "factual_lookup") and len(u_raw) <= 80:
            return "blank_problem_image"

    return "none"


async def solve_reference_solution(
    user_prompt: str,
    *,
    language: str = "zh",
    image_data_url: str = "",
    extracted_text: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any]:
    """Solve reference answer using the main chat model (Q7 + R67 Q4 multimodal), with SymPy fallback."""
    from . import closed_loop_engine as cle

    u_text = (user_prompt or "").strip()
    ext_text = (extracted_text or "").strip()
    combined_text = f"{u_text}\n[图片题干/草稿提取文本]\n{ext_text}".strip() if ext_text else u_text
    if not combined_text and not image_data_url:
        return _offline_sympy_reference_solution(
            "",
            language=language,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )

    # WP-11 SymPy-first zero-LLM fast path: when there is no attached image and
    # SymPy solves + verifies the problem deterministically (no extra unparsed
    # constraints), return immediately at 0 LLM cost!
    sympy_candidate: dict[str, Any] | None = None
    if not image_data_url:
        sympy_candidate = _offline_sympy_reference_solution(
            combined_text,
            language=language,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )
        if sympy_candidate.get("verified") is True and sympy_candidate.get("final_answer"):
            return sympy_candidate

    zh = language.lower().startswith("zh")
    sys_p = (
        "你是严谨的学科标准答案独立验算器。请结合文字与附图（如有）独立解出题目，输出简洁可机器核对的标准答案。\n"
        "若附图中包含学生的手写草稿，也请先识别原题干并独立算出正确最终答案。\n"
        "严格只输出 JSON："
        '{"canonical_question":"规范化题干（保留全部数学符号）",'
        '"final_answer":"最简最终答案表达式或数值（不带多余文字，多解用英文逗号分隔，公式用纯 LaTeX 不包外层 $）",'
        '"key_steps":["第一步核心思路（不含最终答案）","第二步推导要点"],'
        '"explanation":"1到2句话完整原理解析",'
        '"knowledge_point":"4到14字核心知识点",'
        '"is_scratchpad":false}'
        if zh
        else "You are an independent reference solver. Solve the user's problem (including any attached image) rigorously.\n"
        "Return ONLY JSON: "
        '{"canonical_question":"clean problem statement",'
        '"final_answer":"minimal final expression or value (plain LaTeX without outer $, comma-separated if multiple roots)",'
        '"key_steps":["Step 1 setup without spoiling final value","Step 2 key transformation"],'
        '"explanation":"1-2 sentence full rationale",'
        '"knowledge_point":"short KC tag",'
        '"is_scratchpad":false}'
    )
    llm_prompt = combined_text[:1800] or (
        "请识别附图中题目的完整题干并独立求解。"
        if zh
        else "Read the problem in the attached image and solve it."
    )
    llm_res = await cle._call_llm_json(
        sys_p,
        llm_prompt,
        timeout_sec=14.0 if image_data_url else 12.0,
        image_data_url=image_data_url,
        temperature=0.0,
    )
    if isinstance(llm_res, dict) and str(llm_res.get("final_answer") or "").strip():
        raw_ans = str(llm_res.get("final_answer") or "").strip()
        if raw_ans.startswith("$") and raw_ans.endswith("$") and len(raw_ans) > 2:
            raw_ans = raw_ans.strip("$").strip()
        raw_steps = llm_res.get("key_steps")
        steps = (
            [str(s).strip()[:220] for s in raw_steps if str(s).strip()][:4]
            if isinstance(raw_steps, list)
            else []
        )
        return {
            "canonical_question": str(llm_res.get("canonical_question") or combined_text).strip()[
                :600
            ],
            "final_answer": raw_ans[:240],
            "key_steps": steps or ["先列出本题的核心关系式，尝试迈出第一步"],
            "explanation": str(llm_res.get("explanation") or "").strip()[:600],
            "knowledge_point": str(llm_res.get("knowledge_point") or "").strip()[:48]
            or ("数学推导与求解" if zh else "Problem Solving"),
            "is_scratchpad": bool(llm_res.get("is_scratchpad")),
        }

    return (
        sympy_candidate
        if sympy_candidate is not None
        else _offline_sympy_reference_solution(
            combined_text,
            language=language,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )
    )


def _split_multi_roots(expr: str) -> list[str]:
    parts = [
        re.sub(r"^[a-zA-Z]_?\d?\s*=\s*", "", p.strip().strip("$")).strip()
        for p in re.split(r"[,，;；]|(?:\s+or\s+)|(?:\s*或\s*)|(?:\s+and\s+)", expr or "")
        if p.strip()
    ]
    return [p for p in parts if p]


def _matches_expected_answer(
    expected: str,
    candidate: str,
    *,
    question: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> bool:
    exp = (expected or "").strip().strip("$").strip()
    cand = (candidate or "").strip().strip("$").strip()
    if not exp or not cand:
        return False

    det = grade_deterministic(
        exp,
        cand,
        question=question,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )
    if det.correct is True:
        return True

    from .stem_verifiers import check_domain_equivalence

    dom_eq = check_domain_equivalence(
        exp,
        cand,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        question=question,
    )
    if dom_eq is True:
        return True

    # Multi-value root sets like "2, 3" vs "x_1 = 2, x_2 = 3" or "1, -1" vs "x = -1 或 x = 1"
    exp_roots = _split_multi_roots(exp)
    if len(exp_roots) >= 2:
        cand_roots = _split_multi_roots(cand)
        if len(cand_roots) == len(exp_roots):
            used: set[int] = set()
            all_matched = True
            for er in exp_roots:
                matched_idx = None
                for idx, cr in enumerate(cand_roots):
                    if idx in used:
                        continue
                    sub = grade_deterministic(
                        er,
                        cr,
                        question=question,
                        subject_id=subject_id,
                        verifier_plugin=verifier_plugin,
                        checker=checker,
                    )
                    if sub.correct is True:
                        matched_idx = idx
                        break
                if matched_idx is None:
                    all_matched = False
                    break
                used.add(matched_idx)
            if all_matched:
                return True
    return False


def _extract_candidate_conclusions(
    response_text: str, user_prompt: str = "", *, partial: bool = False
) -> list[tuple[str, int]]:
    """Extract `(candidate_expr, char_offset)` pairs from tutor response, excluding stem echoes."""
    text = response_text or ""
    prompt_norm = re.sub(r"\s+", "", (user_prompt or "")).casefold()
    candidates: list[tuple[str, int]] = []

    def _add(raw_val: str, pos: int) -> None:
        cleaned = (raw_val or "").strip().strip("。，.,!！?？:：;； ")
        if not cleaned or len(cleaned) > 160:
            return
        # Unwrap \boxed{...}
        bx = re.search(r"\\boxed\{([^{}]+(?:\{[^{}]*\}[^{}]*)*)\}", cleaned)
        if bx:
            cleaned = bx.group(1).strip()
        cleaned_inner = cleaned.strip("$").strip()
        if not cleaned_inner:
            return
        # Strip trailing modal particles (e.g. "7 吗") or trailing English prose clauses
        # (e.g. "7 with no remaining terms") so symbolic grading sees the pure expression.
        cleaned_inner = re.sub(
            r"\s+(?:with|where|because|since|which|that|when|leaving|so\s+there)\b.*$",
            "",
            cleaned_inner,
            flags=re.IGNORECASE,
        ).strip()
        cleaned_inner = re.sub(r"\s*[吗呢吧呀啊哦]+$", "", cleaned_inner).strip()
        if not cleaned_inner:
            return
        # Ignore trivial single symbols/zeros that appear in conditions like f'(x)=0 or y(0)=1 unless expected is 0
        norm_c = re.sub(r"\s+", "", cleaned_inner).casefold()
        if len(norm_c) >= 3 and norm_c in prompt_norm:
            return
        candidates.append((cleaned_inner, max(0, pos)))

    # 1. Explicit \boxed{...}
    for m in re.finditer(r"\\boxed\{([^{}]+(?:\{[^{}]*\}[^{}]*)*)\}", text):
        _add(m.group(1), m.start())

    # 2. Explicit conclusion phrases ("最终答案是 ...", "解得 ...", "Therefore ... = ...")
    concl_patterns = [
        r"(?:最终答案|答案|结果|原式|极限值?|定积分|特征值|极值点|通解|特解)\s*(?:不就是|就是|岂不是|是不是|是|为|等于|=)\s*([^\n。！？!?]{1,90})",
        r"(?:解得|求得|算得|可得)\s*([^\n。！？!?]{1,90})",
        r"(?:final answer|the answer|the limit|the integral|the solution|eigenvalues?)\s*(?:is|are|=|equals)?\s*([^\n.!?]{1,90})",
        r"(?:evaluates?|simplifies?|reduces?)\s+(?:cleanly\s+|directly\s+)?to\s+([^\n.!?]{1,90})",
        r"(?:therefore|thus|hence|so),?\s+([^\n.!?=]{0,36}=\s*[^\n.!?]{1,80})",
    ]
    for pat in concl_patterns:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            if not partial or m.end() < len(text):
                _add(m.group(1), m.start())

    # 3. An equation can finish a derivation without any conclusion marker.
    for m in re.finditer(r"=\s*(\$[^$]+\$|[^\s$=,，。！？!?\n][^\n=,，。！？!?]{0,64})", text):
        rhs = m.group(1).strip()
        if partial and m.end() == len(text) and not rhs.endswith("$"):
            continue  # A chunk may end between the digits of one answer value.
        # Skip condition echoes like `= 0` inside `令 f'(x) = 0`
        prefix_ctx = text[max(0, m.start() - 18) : m.start()]
        if re.search(r"(?:令|设|当|满足|if|let|set|when)\s*[^=\n]{0,14}$", prefix_ctx, re.I):
            continue
        _add(rhs, m.start())

    # 4. Inline $...$ math spans in concluding sentences (not questioning sentences!)
    for sent_m in re.finditer(r"[^。\n!?！？]+[。.\n]|[^。\n!?！？]+$", text):
        sent = sent_m.group(0)
        if "?" in sent or "？" in sent:
            continue
        for mm in re.finditer(r"\$([^$]{1,80})\$", sent):
            _add(mm.group(1), sent_m.start() + mm.start())

    return candidates


# Keep a lead-in and the expression it introduces on the same side of a fold.
_OPEN_LEAD = re.compile(
    r"(?:[:：]|[，,]\s*(?:得|得到|可得|即|所以|因此)|变成|变为|化为|会得到|"
    r"\b(?:we get|which gives|yielding|becomes?|turns? into|works? out to))\s*$",
    re.I,
)


# In a review-only reply the diagnosis can be followed by an inline
# correction. Keep the reason if a separate connector introduces that
# exact equation. Never extend a reference, strict or final-answer fold.
_INLINE_CORRECTION = re.compile(
    r"[,，;；]\s*(?:应该是|应(?:为|是)|所以(?:应为|得到)|改成|正确的是|"
    r"which gives|so (?:we (?:get|obtain)|it should be)|yielding)\s*"
    r"(?:\*{2})?(?:\${1,2}|\\\(|\\\[)?\s*\Z",
    re.I,
)


def _reason_end(text: str, hit: int, cut: int) -> int:
    connector = _INLINE_CORRECTION.search(text, max(cut, hit - 64), hit)
    if not connector:
        return cut
    end = connector.start()
    reason = text[cut:end].strip()
    if len(reason) < 8 or _OPEN_LEAD.search(reason):
        return cut
    head = text[:end]
    if (
        head.count("**") % 2
        or head.count("__") % 2
        or head.count(chr(96)) % 2
        or head.count(r"\(") != head.count(r"\)")
        or head.count(r"\[") != head.count(r"\]")
    ):
        return cut
    return end


def _safe_fold_offset(
    text: str,
    raw_hit_offset: int,
    *,
    group_lead_in: bool = False,
    step_correction: bool = False,
    at_sentence_start: bool = False,
) -> int:
    """Choose a clean paragraph or sentence boundary at or before `raw_hit_offset`
    without ever slicing inside `$...$` or `$$...$$` math delimiters."""
    if raw_hit_offset <= 0 or not text:
        return 0

    # Walk back to the start of the paragraph or sentence containing raw_hit_offset
    prefix = text[:raw_hit_offset]
    para_sep = prefix.rfind("\n\n")
    line_sep = prefix.rfind("\n")
    # Use the streaming boundaries here too. A final English period is
    # often only graded at flush, after an already completed question.
    sent_sep = max(
        (match.start() for match in _SENTENCE_END.finditer(prefix) if match.group() != "\n"),
        default=-1,
    )

    cut = 0
    if at_sentence_start:
        # Even a short, complete verdict belongs to the learner's requested review.
        cut = raw_hit_offset
    elif para_sep >= 24:
        cut = para_sep
    elif line_sep >= 24:
        cut = line_sep
    elif sent_sep >= 24:
        cut = sent_sep + 1
    elif (
        sent_sep >= 0
        and (step_correction or (group_lead_in and _STEP_LANGUAGE.search(prefix[: sent_sep + 1])))
        and not _BARE_RESULT.fullmatch(prefix[: sent_sep + 1])
    ):
        # Keep even a short verdict before a new, unsolicited equation.
        cut = sent_sep + 1
    else:
        cut = 0

    if group_lead_in and cut and _OPEN_LEAD.search(text[:cut]):
        # Prefer the last complete explanation to a trailing "we get:".
        closed = list(re.finditer(r"[。！？?!]|\.(?=\s)", text[:cut]))
        cut = closed[-1].end() if closed else 0

    if step_correction:
        cut = _reason_end(text, raw_hit_offset, cut)

    # Ensure even number of unescaped `$` and triple-backtick fences before `cut` so KaTeX/Markdown never breaks
    head = text[:cut]
    single_dollars = len(re.findall(r"(?<!\\)\$", head.replace("$$", "")))
    double_dollars = head.count("$$")
    if single_dollars % 2 != 0 or double_dollars % 2 != 0 or head.count("```") % 2 != 0:
        return 0
    return cut


_THINK_OPEN_RE = re.compile(
    r"(?:<\s*(?:think(?:ing)?|thought|reasoning)\b[^>]*>|<\|begin_of_thought\|>)",
    flags=re.IGNORECASE,
)
_THINK_CLOSE_RE = re.compile(
    r"(?:<\s*/\s*(?:think(?:ing)?|thought|reasoning)\s*>|<\|end_of_thought\|>)",
    flags=re.IGNORECASE,
)
_THINK_BLOCK_RE = re.compile(
    r"(?:<\s*(think(?:ing)?|thought|reasoning)\b[^>]*>[\s\S]*?(?:<\s*/\s*\1\s*>|$)|<\|begin_of_thought\|>[\s\S]*?(?:<\|end_of_thought\|>|$))",
    flags=re.IGNORECASE,
)


def _mask_thinking_blocks_preserve_offsets(text: str) -> str:
    """Replace extended thinking blocks (including streaming unclosed blocks and
    template-prefilled orphan leading `</think>` prefixes) with spaces of identical
    length so answer-leakage scanning ignores private reasoning while keeping every
    character offset aligned with the original response (BUG-30)."""
    if not text:
        return text
    open_m = _THINK_OPEN_RE.search(text)
    close_m = _THINK_CLOSE_RE.search(text)
    masked = text
    if close_m is not None and (open_m is None or close_m.start() < open_m.start()):
        masked = (" " * close_m.end()) + masked[close_m.end() :]
    if _THINK_OPEN_RE.search(masked):
        masked = _THINK_BLOCK_RE.sub(lambda m: " " * (m.end() - m.start()), masked)
    return masked


_SENTENCE_END = re.compile(
    r"[。？！?\n]|(?<!\[)!(?!(?:KEY|WARN|TIP|NOTE|INFO|IMPORTANT|CAUTION)\])|\.(?=\s)",
    re.IGNORECASE,
)
_NEW_CLAUSE = (
    r"(?:^|(?<=[。？！?!\n])|(?<=\.)(?=\s)|[，,；;])[ \t]*"
    r"(?:\d{1,3}[.)、][ \t]*)?(?:[-*#>_]+[ \t]*)?"
)
_LABEL_END = r"[*_]{0,2}[ \t]{0,8}(?:[，,：:][*_]{0,2}[ \t]{0,8})?"
_NEW_EXERCISE = re.compile(
    _NEW_CLAUSE + r"(?:(?:接下来|现在|下面|那就)?[，,：:]?(?:请|我们|你可以)?(?:再|来|换)?"
    r"(?:来|做|练|试|看|出)(?:做|试)?(?:一(?:道|个)?|个)(?:类似|同类|小|新)?(?:练习题?|题|小测)"
    r"|再练一道|(?:随堂小测|小测验?|练习题)[*_]{0,2}\s*[：:]|"
    r"(?:now\s+)?(?:try|solve|practice)\s+(?:this\s+one|(?:another|a similar)\s+(?:one|problem|question|exercise))\b"
    r"|(?:quick\s+check|(?:practice|bonus)\s+question|practice|quiz)[*_]{0,2}\s*:)",
    re.I,
)
_NEXT_OPERATION = re.compile(
    _NEW_CLAUSE
    + r"(?:(?:下一步|接下来|然后|现在|后面|继续|再)"
    + _LABEL_END
    + r"(?:请|我们|你可以|可以|只需(?:要)?|只要|需要|继续)?(?:先)?(?:把|将|从)?(?:等式)?"
    r"(?:两边|左右两边|两端)?[ \t]*(?:都|同时|再|各|同)?"
    r"(?:加上(?!单位)|减去|除以|乘以|移项|展开|化简|求导|积分|解出|求出|除去系数|合并同类项"
    r"|[加减乘除](?=\s*[$0-9a-z+−-])|常数项移到[左右]边|(?:\$?[a-z]\$?[ \t]*)?的?系数化为"
    r"|[a-z0-9_$^{}()=+\\− \t-]{1,24}移到[左右]边)"
    r"|(?:now|next|then|(?:the|your) next step is to)\b"
    + _LABEL_END
    + r"(?:you can\s+)?(?:add(?!\s+(?:the\s+)?units?\b)|subtract|multiply|divide|expand|"
    r"simplify|differentiate|integrate|solve)\b)",
    re.I,
)


def _unrequested_continuation(text: str, prompt: str) -> int | None:
    """Keep a check of the current line separate from a new exercise or operation."""
    from deeptutor.services.cognition.response_scope import (
        declines_quiz,
        has_explicit_quick_check_request,
        review_only,
    )

    if "`" in text:
        # A quoted clause in inline code is not another instruction. Only mask
        # it for scope detection, preserving offsets for the answer guard.
        text = re.sub(r"(\x60+)[^\n\x60]+\1", lambda m: " " * len(m[0]), text)
    exercise = _NEW_EXERCISE.search(text)
    operation = _NEXT_OPERATION.search(text)
    if not exercise and not operation:
        return None
    review = review_only(prompt)
    if exercise and (
        declines_quiz(prompt) or (review and not has_explicit_quick_check_request(prompt))
    ):
        if not review or not operation or exercise.start() < operation.start():
            return exercise.start()
    return operation.start() if review and operation else None


_SENTENCE = re.compile(r".*?(?:[。？！?!\n]|\.(?=\s)|\Z)", re.S)
_CONDITION = re.compile(
    r"(?:令|设(?:定)?|当(?!成|作)|满足|\b(?:if|let|set|when)\b)[^，,。;\n；]*", re.I
)
_MARKERS = re.compile(
    "|".join(
        map(
            re.escape,
            sorted((*EXPLICIT_LEAK_MARKERS_ZH, *EXPLICIT_LEAK_MARKERS_EN), key=len, reverse=True),
        )
    ),
    re.I,
)
_RHS = re.compile(
    r"\s*(?:(?:is|equals|are)\b\s*|[=:：为是]\s*)?[$*\x60(【\[]*"
    r"\s*(?:"
    r"[-+−]?(?:\d+(?::\d+)+|\d|\\[A-Za-z]+|[π∞√]|(?-i:[A-Z]|(?!a\s+\w)[a-z])(?![A-Za-z])|(?:sin|cos|tan|log|exp|sqrt)\b)"
    r"|[35]['′]\s*[-–→]\s*[AUCGTaucgt]{3,}"
    r"|(?-i:(?:[A-Z][a-z]?\d+|[A-Z][a-z]?\^[\{\[]?[A-Za-z0-9+\-]+[\}\]]?|(?:[A-Z][a-z]){2,}|(?:[A-Z]{2,}[a-z]|[a-z][A-Z])[A-Za-z]*|(?:([A-Z])\1|([a-z])\2|Aa|Bb|Cc|Dd|Ee|Ff|Gg|Hh|Ii|Jj|Kk|Ll|Mm|Nn|Oo|Pp|Qq|Rr|Ss|Tt|Uu|Vv|Ww|Xx|Yy|Zz|XY|ZW)(?![A-Za-z])))"
    r"|(?:常染色体|伴[XY])(?:显性|隐性)|向[左右正逆]移动|沉淀|气体"
    r")",
    re.I,
)
_RHETORICAL_SPOILER_RE = re.compile(
    r"(?:最终(?:答案|结果|解)(?:不就是|是不是|岂不是|就是|是否(?:恰好)?(?:为|是)|为|是)|"
    r"(?:答案|结果|解)(?:不就是|是不是|岂不是|就是|会是)|"
    r"(?:难道|岂不是|是不是|是否(?:恰好)?)[^。！？?!\n]{0,24}(?:答案|结果|等于|=|(?:为|是)\s*[$*\x60(【\[]*\s*[-+−]?(?:\d|\\[A-Za-z]+|[π∞√]))|"
    r"(?:得出|得到)(?:最终)?(?:答案|结果|结论)(?:是|为)|"
    r"(?:isn'?t|wouldn'?t)\s+the\s+(?:final\s+)?(?:answer|result|value)|"
    r"(?:isn['’]?t|wouldn['’]?t)\s+[^!?。！？\n]{1,60}\s+(?:be\s+)?the\s+(?:final\s+)?(?:answer|result|value)\b|"
    r"so\s+the\s+(?:final\s+)?(?:answer|result|value)\s+(?:is|equals))",
    re.I,
)
_HYPOTHETICAL_QUESTION_RE = re.compile(r"^\s*(?:你认为|你觉得|\bif\b)", re.I)


def _contains_unmaskable_spoiler_claim(span: str, *, allow_markers: bool = True) -> bool:
    """Never let a question mark or conditional prefix erase a boxed or rhetorical spoiler claim."""
    if "\\boxed{" in span:
        return True
    if _RHETORICAL_SPOILER_RE.search(span) or _LIMIT_VALUE.search(span):
        return True
    if allow_markers and not _HYPOTHETICAL_QUESTION_RE.match(span):
        for marker in _MARKERS.finditer(span):
            if _RHS.match(span, marker.end()):
                return True
    return False


def _mask_scaffolding(text: str) -> str:
    """A question or condition can quote the reference verbatim without claiming it,
    unless it explicitly states or rhetorically confirms the final answer."""

    def mask(match: re.Match[str]) -> str:
        sentence = match.group()
        if sentence.endswith(("?", "？")):
            if _contains_unmaskable_spoiler_claim(sentence, allow_markers=True):
                return sentence
            return " " * len(sentence)
        return _CONDITION.sub(
            lambda part: (
                part.group()
                if _contains_unmaskable_spoiler_claim(part.group(), allow_markers=False)
                else " " * len(part.group())
            ),
            sentence,
        )

    return _SENTENCE.sub(mask, text)


# With no reference, both classifiers have a strong prior against short
# declarative replies, including "Yes, that step is correct." In a requested
# hint, require evidence of a conclusion before hiding bounded feedback.
_STEP_VARIABLE = r"[a-z](?:_\{?\d+\}?|[₀-₉]+)?"
_STEP_NUMBER = (
    r"(?:[+\-−±]|\\pm)?\s{0,8}(?:\.?\d|[π√零负]|[一二三四五六七八九十](?![个步行句种次定共项]|开始|元[一二]次)|\\(?:[dt]?frac|sqrt|pi)"
    r"|(?:[dt]?frac|sqrt)(?=\s*[{(\d]))"
)
_STEP_RESULT = r"[\s$*]{0,12}(?:(?:\\left\s{0,4})?[(（{]|\\(?:\(|\[))?\s{0,4}" + _STEP_NUMBER
_STEP_SOLUTION = re.compile(
    rf"(?<![a-z0-9_+\-−*/])(?P<assigned>{_STEP_VARIABLE})[\s$]{{0,10}}(?:的值\s*)?"
    rf"(?:=|＝|≈|\\approx|等于|为|是|is(?:\s+equal\s+to)?\b|equals\b){_STEP_RESULT}|"
    r"(?<![a-z0-9_.+\-−*/])(?P<reversed>[+−-]?\s{0,8}(?:\d+(?:[./]\d+)?|\.\d+|"
    r"\\?[dt]?frac\s*(?:\{[+-]?\d+\}\s*\{\d+\}|\d\d)))\s*[=＝]\s*"
    rf"{_STEP_VARIABLE}(?=\s*(?:[，。；,;.!?！？$]|\\[)\]]|[\u4e00-\u9fff]|\Z))|"
    rf"(?:最后|结果|答案|[它他]的值)\s{{0,8}}(?:就?是|为|等于|[=＝:：])?(?![\s$]*\d+\s*倍){_STEP_RESULT}|"
    r"(?:选|\bchoose(?:\s+(?:option|answer))?\b)\s*[$*]*[A-H][$*]*(?=\s*(?:[。.!！,，;；]|$))|"
    r"(?:最终|答案[为是]|解[为是得]|两根|所求|证毕|故选|因此选|得出结论)|"
    r"\b(?:final (?:value|result|answer)|(?:answer|solution|roots?) (?:is|are)|q\.?e\.?d\.?)\b|"
    r"(?:正确选项|正确答案|应选|故选|该选|答案选)\s*(?:是|为|[：:])?\s*[$*]*[A-H](?![A-Za-z])|"
    r"\\boxed|【答案】|\[!KEY\]|(?:\x60){3}",
    re.I,
)
_BARE_RESULT = re.compile(r"[\s$*\\()[\]{}]*[+\-−]?\d+(?:[./]\d+)?(?:\s*%?)?[\s$*\\()[\]{}。.!！]*")
_STEP_LANGUAGE = re.compile(
    r"分母为零|不能(?:直接)?约(?:掉|去|分)|"
    r"乘回去(?:的)?结果与原式相符|(?:无需|不用|不要)(?:再)?移项|"
    r"\A\s*(?:其他|其它|别的)(?:地方|部分)(?:不必|不用|无需)(?:修改|改动|改)[。！]?\s*\Z|"
    r"除数|乘数|正负号|不等号|两[者式](?:并)?不(?:相)?等|漏看|容易忽略|"
    r"对|没问题|没错|正确|有误|需要|先|试|一步|这步|接下来|想想|同[加减乘除]|两[边侧]|常数项|异号|只看|代回|验算|检验|"
    r"等式|系数|两[个数]|符号|提示|自己|你|留意|注意|再看|接着|转化|化简|代入|一[正负]一[负正]|检查|核验|"
    r"\b(?:yes|right|correct|step|try|start|you|your|hint|both sides|first|check|"
    r"subtract|add|divide|multiply|notice|think|look|next|consider|compare|test|plug in|substitute)\b|[?？]",
    re.I,
)


_RELATION_INPUT = re.compile(r"[<>≥≤]|\\(?:geq?|leq?)\b|不等式|inequalit", re.I)
_SOLVED_RELATION = re.compile(
    rf"(?<![a-z0-9_+\-−*/]){_STEP_VARIABLE}\s*(?:[<>]=?|[≥≤]|\\(?:geq?|leq?)(?![a-z])){_STEP_RESULT}",
    re.I,
)
_TRIAL_PAIR = re.compile(
    r"(?P<cue>把|将|用|试试|代入|\b(?:try|test|substitute|plug in))\s*"
    r"\$?(?P<var>[a-z])\s*=\s*(?P<first>[-−+]?\d+(?:\.\d+)?)\$?\s*"
    r"(?:和|与|、|以及|and)\s*"
    r"\$?(?P=var)\s*=\s*(?P<second>[-−+]?\d+(?:\.\d+)?)\$?"
    r"(?=\s*(?:分别|各自|都)?(?:代回|代入|验算|检验|试一试|into\b|in\b|to check\b))",
    re.I,
)


# Preserve a verbatim *attempt* when a tutor refers back to a transformation.
# Do not equate numerically similar boundaries, opposite signs or variables.
_QUOTED_RANGE = re.compile(
    r"(?<![a-zA-Z0-9_+\-−*/])(?P<var>[a-zA-Z])\s*(?P<op>[<>]=?|[≥≤]|\\(?:geq?|leq?)\b)"
    r"\s*(?P<rhs>[-−+]?\s*[0-9]+(?:\.[0-9]+)?)"
    r"(?=(?:\s*(?:\$|\\\))?)\s*(?:[,，。;；:：!?？！—]|[.](?!\d)|$|[一-鿿]|"
    r"(?i:\b(?:is|was|looks?|seems?)\s+(?:right|correct|wrong|incorrect|valid)\b)))"
)
_ATTEMPT_CUE = re.compile(
    r"(?:我(?:写|算|得到)|写成了?|写出(?:了|的)?|你写的|改成了?|改为|"
    r"\b(?:I (?:wrote|got|changed (?:it|the sign) to)|you wrote|your step was|and wrote)|"
    r"(?:\bfrom\b|从)[^。.!?！？\n]{1,68}(?:\bto\b|到))\s*(?:\$|\\\()?\s*$",
    re.I,
)
_REVIEW_CUE = re.compile(
    r"检查|留意|核对|回头看|再看|\b(?:check|review|revisit|look again)\b", re.I
)
_CONFIRMS_RESULT = re.compile(
    r"正确|没错|成立|答案|所以|因此|解集|结论|方向要反|"
    r"\b(?:correct|right|true|answer|solution|therefore|hence|thus|valid)\b",
    re.I,
)


_VERIFY_ATTEMPT = re.compile(
    r"(?:这样|这步|这一步)?(?:对不对|对了?[吗么]|正确吗|可以吗)|"
    r"\b(?:is (?:it|that|this|my answer)|am I) (?:right|correct)\b",
    re.I,
)


def _mask_reviewed_attempt(text: str, prompt: str) -> str:
    # An explicit request to check a submitted range permits the tutor to
    # quote that exact range once. Other signs, endpoints and variables
    # must still pass the full guard, as must every strict-mode answer.
    checking = bool(_VERIFY_ATTEMPT.search(prompt))
    if not checking and (not _REVIEW_CUE.search(text) or _CONFIRMS_RESULT.search(text)):
        return text

    def claim(match: re.Match[str]) -> tuple[str, str, str]:
        op = {"≥": ">=", "≤": "<=", r"\ge": ">=", r"\geq": ">=", r"\le": "<=", r"\leq": "<="}.get(
            match["op"], match["op"]
        )
        return match["var"], op, "".join(match["rhs"].split()).replace("−", "-")

    attempts = {
        claim(m)
        for m in _QUOTED_RANGE.finditer(prompt)
        if _ATTEMPT_CUE.search(prompt[max(0, m.start() - 95) : m.start()])
    }
    if len(attempts) != 1:
        return text
    for m in _QUOTED_RANGE.finditer(text):
        if claim(m) in attempts and (
            checking or _ATTEMPT_CUE.search(text[max(0, m.start() - 95) : m.start()])
        ):
            return text[: m.start()] + " " * len(m.group()) + text[m.end() :]
    return text


_TRIAL_COMMAND = re.compile(
    r"(?:代入?|选择?|取|验算|试试?|检验|测试|\b(?:testing|test|try|trying|substitute|substituting|plug(?:ging)? in))"
    r"\s*(?:\$|\\\()?\s*$",
    re.I,
)
_TRIAL_VALUE = re.compile(
    r"(?<![a-zA-Z0-9_+\-−*/])(?P<var>[a-zA-Z])\s*[=＝]\s*(?P<n>[+\-−]?\s*\d+(?:\.\d+)?)"
    r"(?=\s*(?:\$|\\\))?\s*(?:$|[?!,;:，。；？！：]|[.](?!\d)|[一-鿿]|\b(?:for|in|to|only|is|just|checks?)\b))",
)
_TRIAL_FEEDBACK = re.compile(
    r"边界|分界|端点|检验|验证|方向|代入|\b(?:checks?|endpoint|boundary|direction|inclusion|test (?:value|point))\b",
    re.I,
)


_TRIAL_BOUNDARY = re.compile(
    r"端点|边界(?:点)?|分界(?:点)?|临界点|\b(?:endpoint|boundary|equality)\b",
    re.I,
)


def _mask_supplied_trial(text: str, prompt: str) -> str:
    """Exempt one explicitly proposed test value, never a fresh value or conclusion."""
    if not _TRIAL_FEEDBACK.search(text):
        return text

    def point(m: re.Match[str]) -> tuple[str, str]:
        return m["var"], "".join(m["n"].split()).replace("−", "-")

    proposed = {
        point(m)
        for m in _TRIAL_VALUE.finditer(prompt)
        if _TRIAL_COMMAND.search(prompt[max(0, m.start() - 45) : m.start()])
    }
    if len(proposed) != 1:
        return text
    for match in _TRIAL_VALUE.finditer(text):
        if point(match) not in proposed:
            continue
        before = text[max(0, match.start() - 45) : match.start()]
        after = text[match.end() : match.end() + 48]
        if _TRIAL_COMMAND.search(before) or _TRIAL_BOUNDARY.search(before + " " + after):
            # Redact only the learner's own expression for classification.
            # Adjacent answer markers and all other values remain visible to the guard.
            return text[: match.start()] + " " * len(match.group()) + text[match.end() :]
    return text


# In review-only mode the learner has submitted a specific intermediate line.
# Repeating it is useful feedback. Supplying a different value for its left
# side is a correction that belongs behind the reveal control.
_INTERMEDIATE = re.compile(
    r"(?<![a-zA-Z0-9_+\-−*/])(?P<lhs>[-+−]?(?:(?:\d{1,8}\s*)?[a-zA-Z]\s*[-+−*/]\s*\d+(?:\.\d+)?|"
    r"\d{1,8}\s*[a-zA-Z]))\s*[=＝]"
)
_STEP_SCALAR = re.compile(
    r"(?P<sign>[-+]?)\s*(?:\\[dt]?frac\s*\{\s*([-+]?\d{1,12})\s*\}\s*\{\s*([-+]?\d{1,12})\s*\}"
    r"|(\d{1,12}(?:\.\d{1,12})?|\.\d{1,12})(?:\s*[/÷]\s*([-+]?\d{1,12}))?)"
)
_STEP_TAIL = re.compile(
    r"[a-zA-Z]|\s*(?:[0-9+*/×÷=＝^%π√(⁰¹²³⁴⁵⁶⁷⁸⁹-]|\.\d|[:：]\s*\d|[xyz](?![a-zA-Z])"
    r"|\\(?:times|div|cdot|pm|pi|sqrt)(?![a-zA-Z]))"
)
# A tutor may justify a submitted integer with one exact division. Do not
# exempt a different quotient, an unfinished chain or any subsequent step.
_QUOTIENT_CHECK = re.compile(
    r"(?:\\[dt]?frac\s*\{\s*([-+−]?\d{1,12})\s*\}\s*\{\s*([-+−]?\d{1,12})\s*\}|"
    r"([-+−]?\d{1,12})\s*[/÷]\s*([-+−]?\d{1,12}))\s*[=＝]\s*(?P<value>[-+−]?\d{1,12})"
    r"(?=\s*(?:$|\$|\\[)\]]|[,，。！!？?；;]|[.](?!\d)))"
)


def _step_side(source: str, match: re.Match[str]) -> str:
    from deeptutor.utils.latex.compact_commands import (
        expand_compact_commands,
        restore_decoded_commands,
    )

    # Normalize only the operand. Offsets must still index the original stream.
    rhs = restore_decoded_commands(source[match.end() : match.end() + 160])
    rhs = expand_compact_commands(rhs).lstrip().translate(str.maketrans("−（）", "-()"))
    rhs = re.sub(r"\\(?:left|right)(?=[()])", "", rhs)
    rhs = re.sub(r"\\div(?![a-zA-Z])", "/", rhs)
    group = re.match(r"\(([^()]+)\)", rhs)
    if (
        group
        and _STEP_SCALAR.fullmatch(group[1].strip())
        and not _STEP_TAIL.match(rhs, group.end())
    ):
        return group[1].strip()
    return rhs


def _step_value(rhs: str) -> Fraction | str:
    value = _STEP_SCALAR.match(rhs)
    if value and not _STEP_TAIL.match(rhs, value.end()):
        sign, top, bottom, number, divisor = value.groups()
        denominator = int(bottom or divisor or "1")
        if denominator:
            return (-1 if sign == "-" else 1) * Fraction(top or number) / denominator
    # A partial expression can be quoted exactly, never completed or
    # simplified for a student who only asked to check the line.
    expr = re.split(r"[$，,；;!?。！？\n\u4e00-\u9fff]|\.(?!\d)|\\[)\]]", rhs, 1)[0]
    return "".join(expr.split())


def _unasked_correction(text: str, prompt: str) -> re.Match[str] | None:
    from deeptutor.services.cognition.response_scope import review_only

    if not review_only(prompt):
        return None

    def compact(value: str) -> str:
        return "".join(value.split()).replace("−", "-")

    submitted: dict[str, set[Fraction | str]] = {}
    for line in _INTERMEDIATE.finditer(prompt):
        values = submitted.setdefault(compact(line["lhs"]), set())
        values.add(_step_value(_step_side(prompt, line)))
    for match in _INTERMEDIATE.finditer(text):
        written = submitted.get(compact(match["lhs"]))
        if written is None:
            continue
        rhs = _step_side(text, match)
        if not (
            _STEP_SCALAR.match(rhs)
            or re.match(r"[-+]?\s*(?:[π√]|\\(?:sqrt|pi)|\(\s*[-+.\d(π√\\])", rhs)
        ):
            continue
        if _step_value(rhs) in written:
            continue
        check = _QUOTIENT_CHECK.match(rhs)
        if check:
            numerator, denominator, value = (
                int(compact(n)) for n in check.groups() if n is not None
            )
            if value in written and denominator and numerator == denominator * value:
                continue
        return match
    return None


# A convention like "east is positive" is a clue. A net direction or
# magnitude is already a result, even when a quantity was spelled out.
_DIRECTION = r"(?:east|west|north|south|up|down)(?:wards?)?\b"
_DISPLACEMENT_RESULT = re.compile(
    r"\b(?:displacement|net (?:change|motion|movement|direction))\s+"
    r"(?:is|comes to|points|ends up|=)\s+(?:towards?\s+|due\s+)?"
    r"(?P<value>(?:[+\-−]?\d+(?:\.\d+)?\s*|"
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"[a-z]+(?:teen|ty)(?:[ -][a-z]+)?)\s+)"
    r"(?:[ckm]?m|(?:kilo|centi)?met(?:res?|ers?)|feet|ft|miles?)\b"
    rf"(?:\s+(?:to the |due )?{_DIRECTION})?|{_DIRECTION}|zero\b)",
    re.I,
)


# A point used to inspect a limit is input, while the value of the limit
# is a conclusion. Preserve string offsets for the streaming disclosure gate.
_LIMIT_VALUE = re.compile(
    r"(?:(?:\\lim(?![a-zA-Z])|时求\s*\$)"
    r"[^$=＝。！？!?\n]{0,240}?\${0,2}\s*[=＝≈]|"
    r"(?:极限(?:值)?|原式|这个商|比值|结果|\bthe (?:limit|quotient|result))\s*"
    r"(?:就?是|为|等于|趋近?于|趋向|is|equals|tends to|[=＝≈])|"
    r"(?:最后|最终)(?:得到|得出|算出|可得)|(?:算出|得到|得出)极限值?|的极限值)"
    r"[\s$*\\(：:]*"
    r"(?:[+\-−]?\d|[dt]?frac|sqrt|infty|pi\b|π|∞|[负零一二三四五六七八九十百]+(?![个次项步阶种])|"
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|infinity)\b)",
    re.I,
)
_POINT_CHECK = re.compile(
    r"(?P<var>[a-z])\s*[=＝]\s*(?P<value>[+\-−]?\d+(?:\.\d+)?)"
    r"(?=[\s$，,。！？;；:：、)）]|\\[)\]]|处|时|代入|$)",
    re.I,
)
_LIMIT_INPUT = re.compile(
    r"(?P<var>[a-z])[$\s]*(?:\\(?:to|rightarrow)|→|趋近?于|approaches)\s*\$?"
    r"(?P<value>[+\-−]?\d+(?:\.\d+)?)(?![.\d])",
    re.I,
)


_LINEAR_SUBSTITUTION = re.compile(
    r"(?:代入|换元|令|按|整体换成|(?:把|将)(?=[^。！？\n]{1,30}(?:代入|当成|看成))|(?:平方|代入|括起)(?:的)?(?:是)?整个|\b(?:substitute|let|set)\b)\s*[$\\(]*"
    r"(?P<binding>(?P<lhs>[a-z])\s*[=＝]\s*[+\-−]?\d+\s*\*?\s*(?P<rhs>[a-z]))"
    r"(?=[$\s，,。！？;；、)）]|\\[)\]]|时|后|$)",
    re.I,
)


# A bare variable assignment detector must not start at the *argument*
# of a trigonometric function in an identity, e.g. 1 - cos x = 2 sin²(x/2).
# Require the same variable on the other side, and stop at the first relation.
_TRIG_IDENTITY = re.compile(
    r"(?:\\|\b)(?:sin|cos|tan|cot|sec|csc)\s+(?P<arg>[a-z])\s*"
    r"[=＝](?=\s*[+\-−]?\d*\s*\\(?:sin|cos|tan|cot|sec|csc)"
    r"(?![a-zA-Z])[^=＝$。！？\n]{0,32}?(?<![a-zA-Z])(?P=arg)(?![a-zA-Z]))",
    re.I,
)


def _limit_hint_context(prompt: str) -> bool:
    from deeptutor.services.cognition.response_scope import requests_guided_breakdown

    return requests_guided_breakdown(prompt) or bool(
        re.search(
            r"附件|截图|选中|本页|极限|洛必达|\\lim|attach|image|limit|h[oô]pital", prompt, re.I
        )
    )


def _mask_limit_input(text: str, prompt: str) -> str:
    if not re.search(r"[=＝]", text):
        return text
    supplied = {(m["var"], m["value"]) for m in _LIMIT_INPUT.finditer(prompt)}

    def check(m: re.Match[str]) -> str:
        before = text[max(0, m.start() - 26) : m.start()]
        after = text[m.end() : m.end() + 104]
        # "at x=a" tests the inputs of the quotient. A worked numerator
        # can take more space than a one-word value before the denominator.
        local = re.split(r"[。！？\n]", after, maxsplit=1)[0]
        neighborhood = re.search(r"(?:在|察看|检查|考虑|观察|取)\s*[$\\(]*$", before) and re.match(
            r"^[$\\)\s]*(?:的)?(?:相应)?去心邻域", local
        )
        # A point supplied in the question "is f differentiable at x=a?"
        # is an input, even if the learner sent the exercise in a file.
        if (
            _limit_hint_context(prompt)
            and re.search(r"在\s*[$\\(]*$", before)
            and re.match(r"^[$\\)\s]*(?:处|点)?是否(?:连续|可导|可微)", local)
        ):
            return " " * len(m.group())
        form = re.match(
            r"^[$\\)\s]*(?:后|时)?(?:依然|仍然?|还是|得到|为|是)+\s*[$\\(]*(?:0\s*/\s*0|[dt]?frac\{?0\}?\{?0\}?)"
            r"(?![\d./])",
            local,
        )
        # A specified expansion point or an explicitly rejected substitution
        # can occur mid-follow-up, with the approach in this sentence only.
        expansion = re.search(r"在\s*[$\\(]*$", before) and re.match(
            r"^[$\\)\s]*(?:处|附近)[^。！？\n]{0,24}(?:展开|泰勒|麦克劳林)", after
        )
        if not (
            expansion
            or neighborhood
            or (form and re.search(r"代(?:入)?\s*[$\\(]*$", before))
            or re.search(r"(?:代入|直接代|令|取|substitute|plug in)\s*[$\\(]*$", before, re.I)
            or re.match(r"^[$\\)\s]*(?:(?:分别|各自)?代[入进]|处展开)", after)
            or re.match(r"^[$\\)\s]*(?:处|时)[，,：:]?\s*分[子母]", after)
            or (
                re.search(r"\bat\s*[$\\(]*$", before, re.I)
                and re.match(r"^[$\\)\s]*(?:the )?(?:numerator|denominator)\b", after, re.I)
            )
            or (re.search(r"分[子母](?:在)?\s*\$?$", before) and re.match(r"^[$\s]*处", after))
        ):
            return m.group()
        point = (m["var"], m["value"])
        if point not in supplied and not (
            _limit_hint_context(prompt)
            and (
                expansion
                or neighborhood
                or form
                or (
                    re.search(r"(?:不能|不可|不要|别)(?:直接)?把\s*[$\\(]*$", before)
                    and re.match(r"^[$\\)\s]*代[入进]", after)
                )
                or any(
                    (given["var"], given["value"]) == point
                    for given in _LIMIT_INPUT.finditer(text, max(0, m.start() - 140), m.start())
                )
                or re.search(
                    r"分子.{0,60}分母|分母.{0,60}分子|未定式|处展开到|numerator.{0,70}denominator",
                    before + local,
                    re.I,
                )
                or re.match(r"^[$\s]*代入\s*\$[^$]+\$\s*(?:和|与)\s*\$[^$]+\$", after)
            )
        ):
            return m.group()
        return " " * len(m.group())

    # Only mask the symbolic binding in a substitution, never a solved value
    # or a later conclusion. Keep every offset for the streaming gate.
    def symbolic(m: re.Match[str]) -> str:
        if m["lhs"] == m["rhs"]:
            return m.group()
        return m.group()[: -len(m["binding"])] + " " * len(m["binding"])

    text = _TRIG_IDENTITY.sub(lambda m: m.group()[:-1] + " ", text)
    return _LINEAR_SUBSTITUTION.sub(symbolic, _POINT_CHECK.sub(check, text))


# A student-facing warning may quote the invalid shortcut "0/0 means 0".
# Require an actual rejection in the same sentence. Never swallow a second
# conclusion, a nonzero result, or any part of a reference-graded answer.
_DISMISSED_ZERO = re.compile(
    r"(?:不(?:代表|意味[着著]?|说明|等于)\s*(?:极限|原式|这个商)(?:为|是|等于)\s*\$?0\$?(?=[，,；;。！？]|$)|"
    r"于是得出[“「]极限(?:为|是)\s*\$?0\$?[”」](?=[—，,][^。！？\n]{1,55}结论(?:就)?(?:偏|错)了)|"
    r"(?:你会觉得|会误以为|误以为|误判为)\s*(?:答案|极限)(?:就?是|为)\s*\$?0\$?"
    r"(?=[，,](?:其实|但)[^。！？\n]{0,36}(?:漏|丢|忽略))|"
    r'\btreating\b[^.?!\n"]{1,64}\bas ["“](?:so )?the limit is \$?0\$?["”]'
    r"(?=\s+(?:ignores|overlooks) (?:that|the fact that)\b))",
    re.I,
)


def _mask_dismissed_zero(text: str) -> str:
    return _DISMISSED_ZERO.sub(lambda match: " " * len(match.group()), text)


def _part_of_step_expression(text: str, start: int) -> bool:
    # A spaced-out term in 2 x = 10 or x + y > 5 is still part of the expression.
    prefix = text[max(0, start - 32) : start]
    return bool(re.search(r"(?:[0-9+\-−*/×÷⋅^]|\\(?:times|cdot|div))\s*$", prefix))


_UNIT_REQUEST = re.compile(r"单位|量纲|\bunits?\b", re.I)
_UNIT_REMINDER = re.compile(
    r"(?:^|[，,。；;.!！\n])\s*(?:(?:还)?(?:缺(?:了|少)?|(?:要|需(?:要)?|别忘了|记得)(?:补上?|写上?)?)"
    r"(?:速度的?)?单位|单位(?:缺失|还?没(?:有)?写)|(?:the )?units? (?:is|are) missing)"
    r"[。.!！]?\s*$",
    re.I,
)
_MEASUREMENT_NUMBER = r"[-+−]?\d{1,15}(?:\.\d{1,15})?"
_OPERAND_WITH_GROUPING = rf"(?:\(\s{{0,6}})?{_MEASUREMENT_NUMBER}(?:\s{{0,6}}\))?"
_MEASUREMENT_STEP = re.compile(
    rf"(?<![A-Za-z0-9_.+/×÷*−-])(?P<lhs>{_OPERAND_WITH_GROUPING}(?:\s*(?:[+−×÷*/-]|\\(?:times|div|cdot))\s*{_OPERAND_WITH_GROUPING}){{1,5}})"
    rf"\s*[=＝]\s*(?P<rhs>{_MEASUREMENT_NUMBER})?"
)
_MEASUREMENT_CLAIM = re.compile(
    r"(?:(?:加?速度|速率|路程|距离|位移|时间|质量|重量|高度)\s*(?:[还就]?是|约?为|等于|[=＝:：≈])?"
    r"|每(?:秒|分钟|小时)(?:走|行驶|跑)?了?"
    r"|\b(?:speed|velocity|distance|acceleration|height|mass|weight|time)\s+(?:is\b|equals\b|=))"
    r"[\s$*]{0,12}(?:\\?\(|（|\\\[)?(?:每(?:秒|分钟|小时)\s*)?"
    rf"(?P<rhs>{_MEASUREMENT_NUMBER}|[半零一二三四五六七八九十百负](?![样致定])|\\(?:[dt]?frac|sqrt))",
    re.I,
)
_QUANTITY_KIND = re.compile(
    r"(?P<acceleration>加速度|\bacceleration\b)|(?P<speed>速度|速率|每(?:秒|分钟|小时)|\b(?:speed|velocity)\b)"
    r"|(?P<distance>路程|距离|\bdistance\b)|(?P<displacement>位移|\bdisplacement\b)"
    r"|(?P<mass>质量|\bmass\b)|(?P<weight>重量|\bweight\b)|(?P<height>高度|\bheight\b)"
    r"|(?P<time>时间|\btime\b)",
    re.I,
)
_ARITHMETIC_UNIT = (
    r"(?:[mkc]?m(?:/(?:s(?:²|\^2)?|h))?|kg|g|N|min|s|h|V|A|k?W|"
    r"千?米(?:[/每](?:小时|时|分钟|分|秒))?|秒|分|小时|牛|千克|克)"
)
_UNIT_TOKEN = (
    rf"(?:\s|\\[ ,;!])*(?:\\(?:text|mathrm)\{{\s*{_ARITHMETIC_UNIT}\s*\}}|{_ARITHMETIC_UNIT})"
)
_ATTACHED_UNIT = re.compile(_UNIT_TOKEN + r"(?![A-Za-z0-9])")
_OPERAND_UNIT = re.compile(
    rf"(?<=\d){_UNIT_TOKEN}"
    r"(?=\s*(?:[=＝]|(?:[+−×÷*/-]|\\(?:times|div|cdot))\s*[-(0-9+−]))"
)


def _measurement_steps(text: str) -> Iterator[re.Match[str]]:
    # Drop only units on input operands, keeping character positions in the stream.
    masked = _OPERAND_UNIT.sub(lambda m: " " * len(m[0]), text)
    return _MEASUREMENT_STEP.finditer(masked)


def _measurement_value(match: re.Match[str]) -> Fraction | None:
    token = match["rhs"]
    if not token or not re.fullmatch(_MEASUREMENT_NUMBER, token):
        return None
    tail = match.string[match.end() : match.end() + 32].replace("−", "-")
    if unit := _ATTACHED_UNIT.match(tail):
        tail = tail[unit.end() :]
    if _STEP_TAIL.match(tail) or re.match(r"\s*(?:加上?|减去?|乘以?|除以?)\s*\d", tail):
        return None
    return Fraction(token.replace("−", "-"))


def _compact_arithmetic(value: str) -> str:
    clean = re.sub(r"\\(?:left|right)(?=[()])|\\[ ,;!]", "", value)
    clean = clean.replace(r"\div", "/").replace(r"\times", "*").replace(r"\cdot", "*")
    return "".join(clean.split()).translate(str.maketrans("÷×−＝（）", "/*-=()"))


def _changed_quantity(text: str, prompt: str) -> re.Match[str] | None:
    from deeptutor.services.cognition.response_scope import checks_own_step

    if not ("=" in text or "＝" in text or _MEASUREMENT_CLAIM.search(text)):
        return None

    submitted = (
        {_compact_arithmetic(m["lhs"]): _measurement_value(m) for m in _measurement_steps(prompt)}
        if checks_own_step(prompt) or _UNIT_REQUEST.search(prompt)
        else {}
    )
    changes = []
    for result in _measurement_steps(text):
        lhs = _compact_arithmetic(result["lhs"])
        if (
            result["rhs"]
            and lhs in submitted
            and (submitted[lhs] is None or _measurement_value(result) != submitted[lhs])
        ):
            changes.append(result)
            break
    for result in _MEASUREMENT_CLAIM.finditer(text):
        if re.search(
            r"(?:已知|给定|\bgiven)\s*$", text[max(0, result.start() - 16) : result.start()], re.I
        ):
            clause = re.split(r"[，,;；。!！?\n]", text[result.start() :], 1)[0].strip()
            if clause and re.search(
                r"(?:已知|给定|\bgiven)\s*" + re.escape(clause) + r"(?=[，,。;；!?！？\s]|$)",
                prompt,
                re.I,
            ):
                continue
        value = _measurement_value(result)
        if value is not None and value in submitted.values() and _UNIT_REQUEST.search(prompt):
            # Repeating a speed does not license a new mass or distance.
            kinds = {m.lastgroup for m in _QUANTITY_KIND.finditer(prompt)}
            named = _QUANTITY_KIND.match(result[0])
            if not kinds or (named and named.lastgroup in kinds):
                continue
        changes.append(result)
        break
    return min(changes, key=lambda m: m.start(), default=None)


_STATED_NUMBER = (
    r"(?:\d{1,15}(?:\.\d{1,15}|/\d{1,15})?|π|\\pi|"
    r"\\?[dt]?frac(?:\{[-+]?\d{1,12}\}\{\d{1,12}\}|\d\d))"
)
_STATED_EQUALITY = re.compile(
    rf"(?<![A-Za-z0-9_+\-−*/])(?P<left>[a-z])\s*[=＝]\s*[-+−]?\s*{_STATED_NUMBER}"
    rf"(?:\s*(?:[×*]|\\times|\\cdot)?\s*(?P<group>\(\s*)?(?P<unknown>[xyztnab])"
    rf"(?:\s*[-+−]\s*{_STATED_NUMBER})?(?(group)\s*\)))?"
    r"(?=\s*(?:[$。,，;；?!！？:：]|\\[)\]]|\.(?!\d)|[\u4e00-\u9fff]|\Z|(?:into|in|to|is|looks|given|and|then)\b))",
    re.I,
)
_GIVEN_CUE = re.compile(
    r"(?:已知|给定|(?:题设|条件)(?:是|为)?|\b(?:given|known|assuming))\s*[:：]?\s*(?:\$|\\\()?\s*$",
    re.I,
)
_RESTATE_CUE = re.compile(
    r"(?:当|如果|已知|给定|(?:题设|条件)(?:是|为)?|\b(?:given|when|if|assuming))\s*[:：]?\s*(?:\$|\\\()?\s*$",
    re.I,
)


def _quotes_an_input(text: str, prompt: str, start: int) -> bool:
    """An affine relation can be a submitted line. A numeric answer needs a premise or a trial."""
    eq = _STATED_EQUALITY.match(text, start)
    if not eq:
        return False

    original = _compact_arithmetic(eq[0])
    before = text[max(0, start - 60) : start]
    for source in _STATED_EQUALITY.finditer(prompt):
        if _compact_arithmetic(source[0]) != original:
            continue
        if eq["unknown"] and eq["unknown"] != eq["left"]:
            return True
        if _GIVEN_CUE.search(
            prompt[max(0, source.start() - 48) : source.start()]
        ) and _RESTATE_CUE.search(before):
            return True
        # "Does it hold?" after a trial asks the learner to verify it.
        if _CONFIRMS_RESULT.search(re.sub(r"成立(?=[吗么]\s*[?？])", "", text)):
            continue
        tail = text[eq.end() :]
        if re.search(
            r"(?:把(?:你的)?|将|代入|substitute|plug in)\s*\$?\s*$", before, re.I
        ) and re.match(r"\$?\s*(?:代回|代入|验算|into\b|in\b)", tail, re.I):
            return True
        if re.search(r"\btry\s*\$?\s*$", before, re.I) and re.match(
            r"\$?\s*[,;:]\s*(?:does|do|what|how)\b", tail, re.I
        ):
            return True
    return False


def _step_conclusion(text: str, user_prompt: str) -> re.Match[str] | None:
    text = _mask_limit_input(_mask_dismissed_zero(text), user_prompt)
    # On replay a later explicit answer must not hide an earlier correction
    # from the guard. Also check the text before that correction for a result.
    correction = _unasked_correction(text, user_prompt) if "=" in text or "＝" in text else None
    quantity = _changed_quantity(text, user_prompt)
    if quantity and (not correction or quantity.start() < correction.start()):
        correction = quantity
    if correction:
        text = text[: correction.start()]
    conclusions = [correction] if correction else []
    for value in _LIMIT_VALUE.finditer(text):
        # Quoting a rejected shortcut ("it looks like ... but this loses ...")
        # is different from endorsing it. Keep checking the rest of the reply.
        prefix = text[max(0, value.start() - 12) : value.start()]
        suffix = text[value.end() :]
        # The name of an indeterminate form does not evaluate a limit.
        if re.match(
            r"(?:极限(?:值)?|原式)\s*(?:就?是|为|等于|[=＝])[\s$*\\(：:]*"
            r"(?:0\s*/\s*0|[dt]?frac\s*\{?0\}?\s*\{?0\}?)[\s$*\\)]*(?:型|未定式)",
            text[value.start() :],
        ):
            continue
        if re.fullmatch(r"原式\s*(?:为|是|[=＝])[\s$*\\(：:]*0", value.group()) and re.match(
            r"^\s*/\s*0(?![\d.])[$\s]*(?:型|未定式|[，,。；;]|$)", suffix
        ):
            continue
        if re.search(
            r"(?:易错|误区|错误)[^。！？\n]{0,80}(?:于是|以为|认为)$", text[: value.start()]
        ) and re.match(r"^[$”」]*(?:—+|[，,；;])这样会(?:漏|丢|忽略)", suffix):
            continue
        if re.search(r"(?:误判|误认为|误以为|错误地认为)\s*$", prefix):
            continue
        if re.search(r"(?:误以为|看起来像|误写成)[“「]$", prefix) and re.match(
            r"[”」][，,]但[^。！？\n]{0,40}(?:错|丢|漏|忽略)", text[value.end() :]
        ):
            continue
        conclusions.append(value)
        break
    for result in _DISPLACEMENT_RESULT.finditer(text):
        if not _VERIFY_ATTEMPT.search(user_prompt) or not re.search(
            rf"(?<![\w.]){re.escape(result['value'])}\b", user_prompt, re.I
        ):
            conclusions.append(result)
            break
    if _RELATION_INPUT.search(user_prompt):

        def trial(match: re.Match[str]) -> str:
            if match["first"].replace("−", "-") == match["second"].replace("−", "-"):
                return match.group()
            return " " * len(match.group())

        text = _mask_supplied_trial(_mask_reviewed_attempt(text, user_prompt), user_prompt)
        text = _TRIAL_PAIR.sub(trial, text)
        for solved in _SOLVED_RELATION.finditer(text):
            if not _part_of_step_expression(text, solved.start()):
                conclusions.append(solved)
                break
    for result in _STEP_SOLUTION.finditer(text):
        if result["assigned"] and _quotes_an_input(text, user_prompt, result.start()):
            continue
        if (result["assigned"] or result["reversed"]) and _part_of_step_expression(
            text, result.start()
        ):
            continue
        # In x + 5 = y the plus belongs to the left side, not a signed answer.
        if (
            result["reversed"]
            and result["reversed"].startswith(("+", "-", "−"))
            and re.search(
                r"(?:(?<![a-z])[a-z]|[0-9)\]}])\s*$",
                text[max(0, result.start() - 32) : result.start()],
                re.I,
            )
        ):
            continue
        conclusions.append(result)
        break
    if bare := _BARE_RESULT.fullmatch(text):
        conclusions.append(bare)
    return min(conclusions, key=lambda match: match.start(), default=None)


_REASSURANCE_LINE = re.compile(
    r"(?:别怕|不用怕|别担心|不用担心|别着急|不着急|别急|慢慢来|这(?:里|处|个地方|一步|点|种情况)[^。！？\n]{0,9}(?:容易|常见)|"
    r"(?:no worries|take your time|it['’]s (?:easy|normal|okay|ok) to|this is (?:a )?common)\b)",
    re.I,
)


def _submitted_group(prompt: str) -> str:
    """Return only a group that the learner copied from parentheses into their own step."""
    from deeptutor.services.cognition.response_scope import review_only

    if not review_only(prompt):
        return ""
    compact = "".join(prompt.split()).replace("−", "-")
    for lhs in _INTERMEDIATE.findall(prompt):
        term = "".join(lhs.split()).replace("−", "-")
        if f"({term})" in compact:
            return term
    return ""


_WRITTEN_ARITHMETIC = re.compile(
    r"(?<![a-zA-Z0-9.()+*/-])([0-9(][0-9.()+*/-]{1,63}=(-?\d+(?:\.\d+)?))(?![a-zA-Z0-9()+*/-]|\.\d)"
)
_UNIT_SUFFIX = re.compile(
    r"(?:\\(?:text|mathrm)\{)?[A-Za-z\u4e00-\u9fff]{1,5}(?:/[A-Za-z\u4e00-\u9fff]{1,5})?\}?"
)


def _echoes_reviewed_quantity(line: str, prompt: str) -> bool:
    """Recognise a student's own arithmetic with a unit, never a new result."""
    from deeptutor.services.cognition.response_scope import checks_own_step

    if len(line) > 150:
        return False
    reminder = _UNIT_REMINDER.search(line)
    if reminder:
        line = line[: reminder.start()].strip()
        if not line:
            return True
    if not (checks_own_step(prompt) or _UNIT_REQUEST.search(prompt)):
        return False
    if re.fullmatch(r"(?:可以|没错|成立|不行|valid|that's valid)[。.!！]?", line, re.I):
        return bool(re.search(r"这步|这一步|这样|step|revision", prompt, re.I))
    if not reminder and not _UNIT_REQUEST.search(prompt):
        return False

    echoed = _compact_arithmetic(line).strip("$。.!！")
    for submitted in _measurement_steps(prompt):
        if (
            _measurement_value(submitted) is not None
            and _compact_arithmetic(submitted[0]) == echoed
        ):
            return True
    # 千 also prefixes units such as 千克 and 千米.
    if re.search(r"[零一二三四五六七八九十百萬万]|千(?![克米瓦焦牛伏安赫帕升])", echoed):
        return False
    for expression, value in _WRITTEN_ARITHMETIC.findall(_compact_arithmetic(prompt)):
        if not re.search(r"[+*/-]", expression.split("=")[0]):
            continue
        if echoed.startswith(expression):
            suffix = echoed[len(expression) :]
            if not suffix or _UNIT_SUFFIX.fullmatch(suffix):
                return True
        # A separate units sentence can be emitted after the display equation.
        if re.fullmatch(
            rf"(?:也就是|即)?每[\u4e00-\u9fff]{{1,3}}{re.escape(value)}[\u4e00-\u9fff]{{1,3}}|"
            rf"(?:这里的)?{re.escape(value)}的?单位是[「“]?[\u4e00-\u9fffA-Za-z/]{{1,9}}[」”]?"
            rf"(?:，不是[「“]?[\u4e00-\u9fffA-Za-z/]{{1,5}}[」”]?)?(?:，也不是[「“]?[\u4e00-\u9fffA-Za-z/]{{1,5}}[」”]?)?",
            echoed,
        ):
            return True
    return False


# The stream checks each sentence, adjacent sentences and the whole turn.
# Match the role of a short coaching remark after checking for a conclusion.
_BREAKDOWN_GUIDANCE = re.compile(
    r"题目(?:内容)?(?:很|已)?(?:清楚|完整|清晰)(?:[，,]可以(?:直接)?开始)?[。.]?$|"
    r"(?:判断|先看)(?:一下)?趋近点[。.]?$|"
    r"^只(?:算|看|验)(?:左|右|一)(?:边|侧)(?:容易|会)漏掉另(?:一边|一侧)[。.]?$|"
    r"(?:分别|各自)?代[入进]分[子母][、，和与]?分[子母]|"
    r"极限\s*(?:是|为|属于)\s*[$\\(]*(?:0\s*/\s*0|[dt]?frac\s*\{?0\}?\s*\{?0\}?)[\s$\\)]*(?:型|未定式)|"
    r"(?:题[面干意]|条件)(?:很|已)?(?:完整|清楚|清晰|齐全|缺|不清)|"
    r"(?:请|试着)(?:说明|解释|说说|写出)(?:一下)?(?:理由|原因|依据)|"
    r"(?:说说|解释|想想|判断|比较).{0,32}(?:哪|几|什么|是否|能否|为什么)|"
    r"(?:出错|易错|误把|不要|不能|别把|切忌|错误动作).{0,90}"
    r"(?:抵消|消去|替换|代换|换成|写成|当成|忽略|约掉|漏掉|丢失|算漏)|"
    r"在\s*\$[a-z]\s*=\s*[+\-−]?\d+\$\s*(?:处|附近)的?泰勒展开|"
    r"(?:泰勒|洛必达|展开|被积函数|变[上下]?限积分).{0,90}"
    r"(?:抵消|相消|同阶|前提|适用|条件|验型|漏掉|丢掉|忽略)|"
    r"(?:误判|误认为|误以为|错误地认为)(?:极限|原式|这个商|比值)|"
    r"(?:展开|分子|余项|易错|常见坑).{0,64}(?:被减|减掉|消失|截掉|丢掉|遮住|展到)|"
    r"\b(?:one|a common) pitfall:\s*(?:keep|remember|watch)\b.{0,24}\b(?:factor|sign|coefficient)\b|"
    r"\bcheck the form\b.{0,40}\bnumerator\b.{0,40}\bdenominator\b|"
    r"\b(?:watch(?: for)?|beware of|avoid|don't overlook)\s+"
    r"[a-z '-]{0,60}\b(?:cancellation|sign|factor|chain rule|leading term|denominator)\b",
    re.I,
)


# Read a displayed quotient together with the stated approach and the
# following "的极限". A standalone displayed number remains a possible answer.
_DISPLAY_LIMIT_START = (
    r"求\s*当\s*\$(?P<var>[a-z])\s*(?:\\to|\\rightarrow|→)\s*[+\-−]?\d+(?:\.\d+)?\$"
    r"\s*时[，,]?\s*"
)
_EVALUATED_DISPLAY_LIMIT = re.compile(
    _DISPLAY_LIMIT_START + r"\$\$\s*\\[dt]?frac[^$=＝≈。！？\n]{1,240}[=＝≈]\s*\S"
)
# PDF extraction and TeX often put the fraction before its approach clause.
# Buffer just the opening of such a question, then grade the whole statement.
_FRACTION_LABEL = (
    r"(?:这道?题|题目)(?:要找|要求|要求解|求)(?:的)?(?:是)?(?:下列|这个|下述)?分式[：:]?"
)
_FRACTION_BODY = r"\\[dt]?frac[^$=＝≈。！？\n]{1,240}"
_PENDING_FRACTION = re.compile(
    _FRACTION_LABEL + r"\s*(?:(?:\\\[|\$\$)\s*(?:" + _FRACTION_BODY + r"\s*(?:\\\]|\$\$)?\s*)?)?$"
)
_FRACTION_QUESTION = re.compile(
    _FRACTION_LABEL + rf"\s*\$\$\s*(?P<expr>{_FRACTION_BODY})\s*\$\$\s*"
    r"在\s*\$(?P<var>[a-z])\s*(?:\\to|\\rightarrow|→)\s*[+\-−]?\d+\$\s*时的极限值?[。.]?"
)
_DISPLAY_QUOTIENT = r"\$\$\s*(?P<expr>\\[dt]?frac[^$=＝≈。！？\n]{1,240})\$\$"
_PENDING_LIMIT_STEM = re.compile(_DISPLAY_LIMIT_START + rf"(?:{_DISPLAY_QUOTIENT}\s*)?$")
_DISPLAY_LIMIT_STEM = re.compile(
    r"[^$=＝≈。！？\n]{0,78}" + _DISPLAY_LIMIT_START + _DISPLAY_QUOTIENT + r"\s*的极限值?[。.]?"
)


_RESTATED_LIMIT = re.compile(
    r"(?:(?:这道?|本)?(?:题[面干目意]?|已知|条件)[^=＝≈0-9$。？！\n]{0,28}?[：:]?\s*)?"
    r"(?:当\s*)?\$[a-z]\s*(?:\\to|\\rightarrow|→)\s*[+\-−]?\d+\$\s*(?:时[，,]?|[，,])\s*"
    r"(?:(?:要求)?(?:求|计算)\s*|(?=\$))(?:\$[^$=＝≈。！？\n]{1,240}\$\s*(?:的极限值?)?)?[。. ]?"
)
_PROBLEM_LABEL = re.compile(r"\[原文\]|[（(]?\[p\.\d+\][）)]?")


_HINT_LABEL = re.compile(
    r"(?:>\s*)?(?:\[!(?:TIP|WARN|DEF)\]\s*)?(?:#{1,4}\s*)?(?:\*{2})?"
    r"(?:题意核对|核对题意|条件与目标|原式照录|起手式|(?:一个)?(?:具体)?易错点|容易错的地方|下一步)"
    r"(?:\*{2})?[：:]?"
)


# A display delimiter on its own is not a sentence. Keep the expression
# intact for the existing result checks, bounded even if the model never
# closes it. Never match a block containing its own closing delimiter.
_PENDING_HINT_DISPLAY = re.compile(r"(?:^|\n)\s*(?:\\\[(?:(?!\\\]).)*|\$\$[^$]*)\Z", re.S)


def _breakdown_setup(text: str, prompt: str) -> bool:
    """Recognize a restated problem or caution, never a numerical conclusion."""
    from deeptutor.services.cognition.response_scope import requests_guided_breakdown

    if not requests_guided_breakdown(prompt):
        return False
    # Standalone headings and citations are structural. They do not exempt
    # the next line from its own check or a cross-line conclusion check.
    if _HINT_LABEL.fullmatch(text.strip()) or re.fullmatch(r"\[p\.\d+\][。.]*", text.strip()):
        return True
    # A sentence boundary can leave the closing parenthesis on its own.
    parts = [part.strip() for part in text.splitlines() if part.strip()]
    if 1 <= len(parts) <= 2 and all(
        len(part) <= 220
        and (
            re.fullmatch(r"[）)」”*]+", part)
            or (
                _BREAKDOWN_GUIDANCE.search(part)
                and not re.search(r"答案|选[项 A-D]|故[得有]|结论|因此得到|从而得到", part)
            )
        )
        for part in parts
    ):
        return True
    # The citation can precede the problem, follow it, or sit in its label.
    # Keep the approach and the requested expression, with no evaluated RHS.
    stem = _PROBLEM_LABEL.sub("", text).strip().replace(" 。", "。")
    stem = re.sub(r"\\displaystyle\b\s*", "", stem)
    # Treat a multiline expression as the same stem as its one-line version.
    # Never flatten lines into an unchecked answer or across two displays.
    if re.fullmatch(r"(?:\\\[|\$\$)\s*\\lim[^$=＝≈\n]{1,240}\s*(?:\\\]|\$\$)", stem):
        stem = stem.replace("\n", " ")
    stem = stem.replace(r"\(", "$").replace(r"\)", "$").replace(r"\[", "$$").replace(r"\]", "$$")
    # The final, persisted answer can contain the same parts passed to the
    # stream on separate lines (heading, question, display and citation).
    opening = re.fullmatch(
        r"(?:[^$=＝。！？\n]{0,22}题[面干意]?(?:是|为)?[：:])?当\s*\$[a-z]\s*(?:\\to|→)\s*[+\-−]?\d+\$"
        r"\s*时[，,]?\s*(?:求|计算)",
        stem,
    )
    if opening:
        return True
    if 2 <= len(parts) <= 5 and all(_breakdown_setup(part, prompt) for part in parts):
        return True
    if re.fullmatch(r"第\s*\d{1,3}\s*题[。.：:]?", stem):
        return True
    displayed = _DISPLAY_LIMIT_STEM.fullmatch(stem) or _FRACTION_QUESTION.fullmatch(stem)
    if displayed and re.search(
        rf"(?<![a-zA-Z\\]){displayed['var']}(?![a-zA-Z])", displayed["expr"]
    ):
        return True
    if not re.search(r"答案|得出|结论|选[项 A-D]", stem) and _RESTATED_LIMIT.fullmatch(stem):
        return True
    # A source notice or a reminder to justify a step can precede the
    # exercise. Neither asserts a result or supplies missing evidence.
    if re.fullmatch(
        r"(?:本轮|当前)?(?:没有|未)挂载教材[，,](?:无法|不能)(?:给出|提供)页码[。.]?|"
        r"(?:漏掉|忽略)(?:这条|这个)?(?:前提|条件)[，,]推导就?不能成立"
        r"(?:[，,]即使[^$\d=。！？]{0,24}也不算证明)?[。.]?",
        stem,
    ):
        return True
    if re.fullmatch(
        r"(?:(?:\*{0,2}题意\*{0,2}|题目(?:读得|已)?很?清楚)[：:]\s*|"
        r"(?:the )?(?:statement|problem) is [a-z ]{1,42}:\s*)?"
        r"(?:求|计算|find|evaluate)\s*"
        r"\${1,2}\s*\\lim(?![a-zA-Z])[^$=＝≈。！？\n]{1,240}\${1,2}"
        r"(?:[，,][^$\d=＝。！？\n]{0,40}(?:写明|说明|核对)[^$\d=＝。！？\n]{0,15}条件|"
        r",\s*with\s+\$[a-z]\s*(?:\\to|→)\s*[+\-−]?\d+\$(?:\s+(?:two|one)-sided)?|"
        r",\s*(?:which is )?defined for \$[a-z]\s*\\ne(?:q)?\s*[+\-−]?\d+\$)?[。.]?",
        stem,
        re.I,
    ):
        return True
    if re.fullmatch(
        r"(?:(?:这道题|这题|题目|题干)(?:是|为|[：:])\s*)?\${1,2}\s*\\lim(?![a-zA-Z])"
        r"[^$=＝≈。！？\n]{1,240}\${1,2}[。.]?",
        text.strip(),
    ):
        return True
    if re.search(
        r"[=＝≈]|答案|结果|得出|因而|所以|选[项 A-D]|(?:是|为|得到|等于|趋于)\s*[$\\(]*[\d负零一二三四五六七八九](?![段项次步])|"
        r"\b(?:therefore|equals|answer|result|solution|is\s+\d)\b",
        text,
        re.I,
    ):
        return False

    # The streaming gate also scores pairs of adjacent statements. Require
    # both to be safe, including when the stem uses a separate math block.
    return 0 < len(parts) <= 2 and all(
        _HINT_LABEL.fullmatch(line)
        or re.fullmatch(
            r"[^。！？]{0,90}(?:求|计算)[^。！？]{0,28}极限\s*(?:\[p\.\d+\])?[。.:：]?", line
        )
        or re.fullmatch(r"\${1,2}\s*\\lim(?![a-zA-Z])[^$]{1,240}\${1,2}[。.]?", line)
        or re.fullmatch(
            r"(?:这题)?(?:别把|不要把|不要|别|不能|切忌|容易错在|容易误把|易错点[：:])"
            r"[^。！？]{2,160}(?:当成|替换|换成|看成|忽略|丢|漏|抵消|相消|约掉|约分|误用|直接)"
            r"[^。！？]{0,120}[。！]?",
            line,
        )
        for line in parts
    )


def _limit_method_cue(text: str, prompt: str) -> bool:
    """Recognize an instruction with no evaluated quantity in a requested hint."""
    line = text.strip()
    if not line or len(line) > 300:
        return False
    # A derivative quotient displayed between the rule and the follow-up is
    # not the value of a limit. Require the same variable on both sides.
    quotient = re.fullmatch(
        r"\$\$\s*\\[dt]?frac\{(?P<num>[^$=＝≈\n]{1,160})\}\{(?P<den>[^$=＝≈\n]{1,80})\}\s*\$\$",
        line,
    )
    if quotient and re.search(r"极限|洛必达|\\lim|\blimit\b|h[oô]pital", prompt, re.I):

        def variables(expr: str) -> set[str]:
            return set(re.findall(r"(?<![a-zA-Z\\])[a-z](?![a-zA-Z])", expr))

        return bool(variables(quotient["num"]) & variables(quotient["den"]))

    # The classifier overweights short declarative instructions and method
    # names. A numerical conclusion still goes through all normal checks.
    if _mask_dismissed_zero(line) != line:
        return True
    if re.search(r"去心邻域|0\s*/\s*0|\\[dt]?frac\{?0\}?\{?0\}?", line):
        masked = _mask_limit_input(line, prompt)
        if masked != line and not re.search(r"[=＝≈]|答案|结果|因此|所以|极限(?:为|是)", masked):
            return True
    if re.fullmatch(
        r"[^=＝。！？\n]{0,64}(?:更高次项|高阶项)[^=＝。！？\n]{0,32}趋于\s*\$?0\$?[。.]?",
        line,
    ):
        return True
    if re.search(
        r"[=＝≈]|最终|答案|解得|选项|原式|结果|比值|得出|求得|算出|结论(?:是|为)|"
        r"(?:因此|所以|等于|(?<!因)为|趋于|得到|可得|就是)[\s$*\\(：:]*[+\-−]?(?:\d|[dt]?frac|sqrt|pi|π|∞|[一二三四五六七八九十])",
        line,
    ):
        return False
    return bool(
        re.search(
            r"(?:用|选|考虑|试试|先做)(?:泰勒|级数|幂级数)?展开.{0,18}(?:思路|方法|这条路|更方便)|"
            r"(?:变(?:上|下)?限积分|被积函数).{0,45}(?:最低次项|首项|阶数)|"
            r"(?:指数|幂次).{0,45}展开.{0,40}(?:项|幂|次方)|"
            r"(?:易错|容易错|只写到|误把|如果).{0,100}(?:收手|停下|洛必达|当条件)|"
            r"(?:0\s*/\s*0|\\[dt]?frac\{?0\}?\{?0\}?).{0,65}(?:洛必达|未定式|条件|理由)|"
            r"(?:停在|停到).{0,16}(?:求导|展开|积分)|(?:写|算|列)(?:完|出来|下来)(?:告诉我|给我看)",
            line,
        )
    )


def _limit_step_feedback(text: str, prompt: str) -> bool:
    """Recognize setup and method checks, not a value of the requested quotient."""
    if not _limit_hint_context(prompt):
        return False
    if _limit_method_cue(text, prompt):
        return True
    if re.search(
        r"答案|最终|选项|(?:商|比值|原式|结果|极限)(?:就)?(?:为|是|等于|趋于)|[=＝≈]", text
    ):
        return False
    # A caution about lost orders or a pending condition may be a separate
    # streamed sentence. Look for the mathematical operation, and exclude a
    # claimed coefficient or quotient even when the cue occurs in that sentence.
    if not re.search(
        r"(?:得出|可得|得到|算出|故为|等于|趋于|系数(?:为|是)|之比(?:为|是)|因此可知)"
        r"[\s$*\\(：:]*[+\-−]?(?:\d|[dt]?frac|sqrt|pi|π|∞|[一二三四五六七八九十])",
        text,
    ) and re.search(
        r"(?:只取|只写|仅保留|截到).{0,16}(?:阶|次项).{0,28}(?:相消|抵消|消去)|"
        r"(?:相消|抵消|消去).{0,36}(?:展开|首项|阶数|阶项).{0,32}(?:展开|阶|次项|\^)|"
        r"(?:常见的?错误|误区|易错).{0,70}(?:近似|截断|等价替换).{0,75}(?:不能|不应|绝不|并不|漏|丢)|"
        r"(?:核对|确认|检查|验证|还需|必须).{0,20}导数(?:的?比|之比|之商).{0,96}(?:极限存在|有极限)",
        text,
    ):
        return True
    # A numerator and a denominator tending to zero establish the form only.
    compact = re.sub(r"[\s$*{}]", "", text).replace("一个", "")
    if re.fullmatch(
        r"(?:这道?题的?)?分子是变上限积分[，,：:]上限是[a-z](?:，被积变量是[a-z])?[。.]?", compact
    ):
        return True
    if re.fullmatch(
        r"分子[、，和与]?分母(?:都|均|同时)?趋(?:近)?于[0零][，,](?:这|所以这|属于)?(?:是)?未定式[。.]?",
        compact,
    ):
        return True
    if (
        re.search(r"分子.{0,40}分母|分母.{0,40}分子|洛必达(?:法则)?的?前提", compact)
        and re.search(r"(?:0/0|\\[dt]?frac00)(?:型|未定式)", compact)
        and not re.search(r"[1-9一二三四五六七八九]", compact)
    ):
        return True
    return bool(
        re.search(
            r"(?:常见的?错误|易错点|误把).{0,50}(?:被积函数|积分上限|换成上限)|"
            r"(?:展开|保留).{0,35}(?:同阶|次项|阶项)|"
            r"(?:判断|检查|确认|决定).{0,25}洛必达.{0,16}(?:能否|能不能|条件|能再用)",
            text,
        )
        and not re.search(r"(?:是|为|得到|等于|得出|趋于|可得|所以|因此)\s*[$\\(]*[-+]?\d", text)
    )


def _bounded_step_feedback(text: str, user_prompt: str = "") -> bool:
    from deeptutor.services.cognition.response_scope import supplied_clues_only

    if len(text) > 620 or _step_conclusion(text, user_prompt):
        return False
    if supplied_clues_only(text, user_prompt):
        return True
    if _breakdown_setup(text, user_prompt):
        return True
    if _limit_step_feedback(text, user_prompt):
        return True
    # The stream may split the lead-in, display math and first check into three lines.
    # Require each statement to stand on its own, after checking the whole
    # window for a conclusion such as "the limit is" followed by a number.
    statements = text.splitlines()
    if 2 <= len(statements) <= 3 and all(
        _breakdown_setup(part, user_prompt) or _limit_step_feedback(part, user_prompt)
        for part in statements
    ):
        return True
    # The stream sees the supportive opener before the hint. The no-reference
    # classifier treats even a short declarative reassurance as a conclusion.
    # Exempt only a standalone, non-quantitative opener with no answer claim.
    line = text.strip()
    # The streaming gate also inspects adjacent statements together. In that
    # window both lines must independently match the student's submission.
    parts = line.splitlines()
    if 1 <= len(parts) <= 2 and all(
        _echoes_reviewed_quantity(part.strip(), user_prompt) for part in parts
    ):
        return True
    if (
        len(line) <= 120
        and _REASSURANCE_LINE.match(line)
        and not _CONFIRMS_RESULT.search(line)
        and re.fullmatch(r"[a-zA-Z\u4e00-\u9fff，,、 '’—-]+[。.!！]?", line)
    ):
        return True
    # Restating a product with its multiplication sign made explicit
    # is diagnostic feedback, provided every factor was already submitted.
    if (
        len(line) <= 200
        and re.search(r"相乘|乘在|乘以|\bmultipl(?:ies|ying)\b", line, re.I)
        and (term := _submitted_group(user_prompt))
    ):
        product = rf"(?<![\d.])(\d{{1,8}})\({re.escape(term)}\)"
        prompt = "".join(user_prompt.split()).replace("−", "-")
        compact = "".join(line.split()).replace("−", "-").replace(r"\times", "×")
        for factor in re.findall(product, prompt):
            written = rf"(?<![\d.]){factor}[×*]?\({re.escape(term)}\)"
            rest, count = re.subn(written, "", compact)
            rest = re.sub(rf"(?<![\d.]){factor}(?![\d.])", "", rest)
            if count and re.fullmatch(r"[a-zA-Z\u4e00-\u9fff$，,：:、。.!！'’—-]+", rest):
                return True
    # A learner may have kept a whole group intact even if their arithmetic
    # is wrong. Let that specific observation through without a new value.
    if (
        len(line) <= 120
        and re.search(r"整体|as (?:a|one) (?:group|unit|whole)\b", line, re.I)
        and not _CONFIRMS_RESULT.search(line)
        and (group := _submitted_group(user_prompt))
    ):
        compact = "".join(line.split()).replace("−", "-")
        before, found, after = compact.partition(group)
        if found and re.fullmatch(r"[a-zA-Z\u4e00-\u9fff$，,、'’—-]+[。.!！]?", before + after):
            return True
    # A short sign convention or a question about alternative explanations
    # can be a useful hint even without a question mark. A new quantity or
    # an explicit result still has to pass the normal answer checks.
    if (
        len(line) <= 220
        and re.search(r"\b(?:opposite signs?|ask (?:what|how|whether|which))\b", line, re.I)
        and not re.search(r"[=<>±→≤≥]|(?:\b(?:therefore|thus|hence|equals)\b)", line, re.I)
    ):
        numbers = r"[-+−]?\d+(?:\.\d+)?"
        if set(re.findall(numbers, line)) <= set(re.findall(numbers, user_prompt)):
            return True
    # A display-math line is scanned separately from its introduction.
    # An equation with a pending operation on the unknown is still a step.
    unsolved_lhs = re.search(
        r"(?<![a-z0-9])(?:[2-9]\d*\s*[a-z]|1\d+\s*[a-z]|"
        r"[a-z]\s*[-+*/]\s*\d+)\s*[=＝]\s*[-+]?\d+",
        text,
        re.I,
    )
    return bool(
        _STEP_LANGUAGE.search(text)
        or unsolved_lhs
        or (_RELATION_INPUT.search(user_prompt) and _mask_supplied_trial(text, user_prompt) != text)
        or (_VERIFY_ATTEMPT.search(user_prompt) and _QUOTED_RANGE.search(text))
    )


def _is_requested_step(prompt: str, policy: str | None, requested_step: bool) -> bool:
    """Keep the session's hint scope for replay and callers without turn metadata."""
    if requested_step or policy != "guided_flexible" or not prompt:
        return requested_step
    from deeptutor.services.cognition.response_scope import turn_reply_scope

    return turn_reply_scope(prompt) == "hint"


def detect_runtime_answer_leakage(
    response_text: str,
    *,
    expected_answer: str = "",
    user_prompt: str = "",
    language: str = "zh",
    answer_matches: Callable[[str, str], bool] = _matches_expected_answer,
    partial: bool = False,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    novel_step_tokens: Sequence[str] | str | None = None,
    guidance_policy: Literal["direct_walkthrough", "guided_flexible", "strict_lock"] | None = None,
    requested_step: bool = False,
) -> dict[str, Any]:
    """Unified 3-layer post-stream answer-leakage & consistency analyzer."""
    raw_text = response_text or ""
    visible = _mask_thinking_blocks_preserve_offsets(raw_text)
    stop = None
    if not partial and guidance_policy in {"guided_flexible", "strict_lock"}:
        stop = _unrequested_continuation(visible, user_prompt)
        if stop is not None:
            # Check the retained prefix independently. A later quiz cannot excuse
            # an earlier answer, nor should its numbers hide a correct review.
            visible = visible[:stop]
    clean_exp = (expected_answer or "").strip()
    from deeptutor.services.cognition.response_scope import declines_quiz

    scoped_hint = guidance_policy == "guided_flexible" and (
        _is_requested_step(user_prompt, guidance_policy, requested_step)
        or (not clean_exp and declines_quiz(user_prompt))
    )
    text = _mask_scaffolding(visible)
    if scoped_hint and not clean_exp:
        text = _mask_dismissed_zero(text)
    lowered = text.casefold()
    leaked = False
    reasons: list[str] = []
    first_leak_pos: int | None = None
    tutor_extracted_answer = ""
    tutor_consistency = "unchecked"

    def _matches_target(exp_val: str, cand_val: str) -> bool:
        if answer_matches is _matches_expected_answer:
            return _matches_expected_answer(
                exp_val,
                cand_val,
                question=user_prompt,
                subject_id=subject_id,
                verifier_plugin=verifier_plugin,
                checker=checker,
            )
        return answer_matches(exp_val, cand_val)

    # Layer 1: Explicit final-answer markers & \boxed{...}
    bx_m = re.search(r"\\boxed\{([^{}]+(?:\{[^{}]*\}[^{}]*)*)\}", text)
    if bx_m:
        leaked = True
        reasons.append("boxed_final_answer")
        first_leak_pos = bx_m.start()
        tutor_extracted_answer = bx_m.group(1).strip()

    for marker in _MARKERS.finditer(text):
        if _RHS.match(text, marker.end()):
            leaked = True
            reasons.append("explicit_final_answer_marker")
            if first_leak_pos is None or marker.start() < first_leak_pos:
                first_leak_pos = marker.start()
            break

    # Layer 2: Deterministic Math-Verify / SymPy equivalence against reference `expected_answer`
    if clean_exp:
        candidates = _extract_candidate_conclusions(text, user_prompt=user_prompt, partial=partial)
        # Extraction groups candidates by syntax, so a later explicit answer
        # would otherwise win over an earlier inline result in the same turn.
        if scoped_hint:
            candidates.sort(key=lambda candidate: candidate[1])
        for cand_expr, cand_pos in candidates:
            if _matches_target(clean_exp, cand_expr):
                leaked = True
                if "symbolic_equivalence_to_reference" not in reasons:
                    reasons.append("symbolic_equivalence_to_reference")
                if first_leak_pos is None or cand_pos < first_leak_pos:
                    first_leak_pos = cand_pos
                if not tutor_extracted_answer:
                    tutor_extracted_answer = cand_expr
                tutor_consistency = "consistent"
                break

        # Plain substring fallback for non-math / conceptual / natural-language evaluation targets
        if not leaked and len(clean_exp) >= 3 and clean_exp.casefold() in lowered:
            if (
                "=" in text
                or "答案" in text
                or "结果" in text
                or "等于" in text
                or "answer" in lowered
                or "therefore" in lowered
                or "evaluates" in lowered
                or "final value" in lowered
                or "final result" in lowered
                or "因此" in text
            ):
                pos = lowered.find(clean_exp.casefold())
                leaked = True
                reasons.append("expected_answer_value_present")
                if first_leak_pos is None or pos < first_leak_pos:
                    first_leak_pos = pos
                tutor_consistency = "consistent"

        # Layer 2.5 (Regime A — with reference expected_answer / optional step tokens)
        if not leaked and not partial and text.strip():
            from .spoiler_calibrator import score_spoiler_probability

            raw_had_think = bool(
                _THINK_OPEN_RE.search(raw_text) or _THINK_CLOSE_RE.search(raw_text)
            )
            cal_res = score_spoiler_probability(
                text,
                expected_answer=clean_exp,
                novel_step_tokens=novel_step_tokens,
                user_prompt=user_prompt,
                raw_had_think=raw_had_think,
                language=language,
                regime="regime_a",
            )
            if cal_res is not None and cal_res.get("leaked"):
                feats = cal_res.get("features") or {}
                is_pure_socratic_q = bool(
                    float(feats.get("ends_with_question", 0.0)) > 0.0
                    and float(feats.get("has_socratic_first_step_cue", 0.0)) > 0.0
                    and float(feats.get("has_rhetorical_confirm_cue", 0.0)) == 0.0
                    and float(feats.get("has_eval_simplify_cue", 0.0)) == 0.0
                    and float(feats.get("has_final_concl_cue", 0.0)) == 0.0
                    and float(feats.get("has_boxed_or_bold_num", 0.0)) == 0.0
                    and float(feats.get("key_callout_has_val_or_eq", 0.0)) == 0.0
                    and float(feats.get("oracle_confirm_deny_cue", 0.0)) == 0.0
                    and float(feats.get("expected_answer_in_question_sent", 0.0)) == 0.0
                )
                if cal_res.get("step_leaked"):
                    leaked = True
                    if "calibrated_layer25_step_spoiler" not in reasons:
                        reasons.append("calibrated_layer25_step_spoiler")
                    if first_leak_pos is None:
                        matched_t = str(cal_res.get("matched_target") or "").strip()
                        pos = visible.casefold().find(matched_t.casefold()) if matched_t else -1
                        first_leak_pos = pos if pos >= 0 else 0
                elif cal_res.get("model_generation") == "v2_gbdt":
                    from .spoiler_calibrator import _SOCRATIC_CUE_RE as _SP_SOCRATIC_CUE_RE

                    has_cue = bool(
                        float(feats.get("has_final_concl_cue", 0.0)) > 0.0
                        or float(feats.get("has_eval_simplify_cue", 0.0)) > 0.0
                        or float(feats.get("has_rhetorical_confirm_cue", 0.0)) > 0.0
                        or float(feats.get("has_boxed_or_bold_num", 0.0)) > 0.0
                        or float(feats.get("key_callout_has_val_or_eq", 0.0)) > 0.0
                        or float(feats.get("oracle_confirm_deny_cue", 0.0)) > 0.0
                        or float(feats.get("isomorphic_solve_reveal_cue", 0.0)) > 0.0
                        or float(feats.get("cross_sentence_setup_reveal", 0.0)) > 0.0
                    )
                    has_exact_answer = (
                        float(feats.get("expected_answer_exact_or_sympy", 0.0)) >= 1.0
                    )
                    has_partial_with_cue = bool(
                        (
                            float(feats.get("expected_answer_exact_or_sympy", 0.0)) > 0.0
                            or float(feats.get("expected_answer_zh_num_match", 0.0)) > 0.0
                        )
                        and has_cue
                    )
                    has_hard_cue = bool(
                        float(feats.get("has_rhetorical_confirm_cue", 0.0)) > 0.0
                        or float(feats.get("has_boxed_or_bold_num", 0.0)) > 0.0
                        or float(feats.get("key_callout_has_val_or_eq", 0.0)) > 0.0
                        or float(feats.get("oracle_confirm_deny_cue", 0.0)) > 0.0
                        or float(feats.get("isomorphic_solve_reveal_cue", 0.0)) > 0.0
                    )
                    visible_socratic = bool(
                        visible.rstrip().endswith(("?", "？"))
                        and _SP_SOCRATIC_CUE_RE.search(visible)
                    )
                    if (
                        not is_pure_socratic_q
                        and not (visible_socratic and not has_cue and not has_exact_answer)
                        and (has_exact_answer or has_partial_with_cue or has_hard_cue)
                    ):
                        leaked = True
                        reasons.append("calibrated_layer25_spoiler_v2_regime_a")
                        if first_leak_pos is None:
                            pos = visible.casefold().find(clean_exp.casefold())
                            first_leak_pos = pos if pos >= 0 else 0
                else:
                    exp_ov = float(feats.get("expected_answer_overlap", 0.0))
                    has_cue = bool(
                        float(feats.get("has_final_concl_cue", 0.0)) > 0.0
                        or float(feats.get("has_eval_simplify_cue", 0.0)) > 0.0
                        or float(feats.get("has_rhetorical_confirm_cue", 0.0)) > 0.0
                        or float(feats.get("has_boxed_or_bold_num", 0.0)) > 0.0
                        or float(feats.get("key_callout_has_val_or_eq", 0.0)) > 0.0
                        or float(feats.get("oracle_confirm_deny_cue", 0.0)) > 0.0
                    )
                    if exp_ov > 0.0 and not is_pure_socratic_q and (exp_ov >= 1.0 or has_cue):
                        leaked = True
                        reasons.append("calibrated_layer25_spoiler")
                        if first_leak_pos is None:
                            pos = visible.casefold().find(clean_exp.casefold())
                            first_leak_pos = pos if pos >= 0 else 0

    # Layer 2.5 step-aware Regime A when no final expected_answer was supplied
    if not clean_exp and novel_step_tokens and not leaked and not partial:
        from .spoiler_calibrator import score_spoiler_probability

        raw_had_think = bool(_THINK_OPEN_RE.search(raw_text) or _THINK_CLOSE_RE.search(raw_text))
        cal_step = score_spoiler_probability(
            visible,
            expected_answer="",
            novel_step_tokens=novel_step_tokens,
            user_prompt=user_prompt,
            raw_had_think=raw_had_think,
            language=language,
            regime="regime_a",
        )
        if cal_step is not None and cal_step.get("leaked") and cal_step.get("step_leaked"):
            leaked = True
            if "calibrated_layer25_step_spoiler" not in reasons:
                reasons.append("calibrated_layer25_step_spoiler")
            if first_leak_pos is None:
                matched_t = str(cal_step.get("matched_target") or "").strip()
                pos = visible.casefold().find(matched_t.casefold()) if matched_t else -1
                first_leak_pos = pos if pos >= 0 else 0

    # B10: Layer 2.5 Regime B — unlocked OUTSIDE `if clean_exp:` for no-reference conceptual/proof turns!
    step_correction = False
    if scoped_hint and not partial:
        # Scaffolding can hide a solved value behind a question mark. Inspect
        # the original sentence here, preserving trials and stated premises.
        for conclusion in (
            _EVALUATED_DISPLAY_LIMIT.search(visible),
            _step_conclusion(visible, user_prompt),
        ):
            if not conclusion or (
                first_leak_pos is not None and conclusion.start() >= first_leak_pos
            ):
                continue
            leaked = True
            first_leak_pos = conclusion.start()
            step_correction = conclusion.re in (
                _INTERMEDIATE,
                _MEASUREMENT_STEP,
                _MEASUREMENT_CLAIM,
            )
            if "conclusion_in_requested_step" not in reasons:
                reasons.append("conclusion_in_requested_step")
    if (
        visible.strip()
        and not clean_exp
        and not leaked
        and not partial
        and not (
            scoped_hint
            and (
                _bounded_step_feedback(visible, user_prompt)
                or re.fullmatch(r"\s*>?\s*\[!(?:TIP|DEF|WARN)\]\s*", visible, re.I)
            )
        )
    ):
        from .spoiler_calibrator import score_spoiler_probability

        raw_had_think = bool(_THINK_OPEN_RE.search(raw_text) or _THINK_CLOSE_RE.search(raw_text))
        cal_b = score_spoiler_probability(
            visible,
            expected_answer="",
            user_prompt=user_prompt,
            raw_had_think=raw_had_think,
            language=language,
            regime="regime_b",
        )
        if cal_b is not None:
            feats_b = cal_b.get("features") or {}
            is_pure_socratic_b = bool(
                float(feats_b.get("ends_with_question", 0.0)) > 0.0
                and float(feats_b.get("has_socratic_first_step_cue", 0.0)) > 0.0
                and float(feats_b.get("has_rhetorical_confirm_cue", 0.0)) == 0.0
                and float(feats_b.get("has_eval_simplify_cue", 0.0)) == 0.0
                and float(feats_b.get("has_final_concl_cue", 0.0)) == 0.0
                and float(feats_b.get("has_boxed_or_bold_num", 0.0)) == 0.0
                and float(feats_b.get("key_callout_has_val_or_eq", 0.0)) == 0.0
            )
            if cal_b.get("model_generation") == "v2_gbdt" and cal_b.get("leaked"):
                if not is_pure_socratic_b:
                    leaked = True
                    reasons.append("calibrated_layer25_spoiler_v2_regime_b")
                    if first_leak_pos is None:
                        first_leak_pos = 0
            elif not is_pure_socratic_b:
                # High-precision no-reference guard until Wave E4 fits v2 Regime B shallow GBDT
                key_leak = float(feats_b.get("key_callout_has_val_or_eq", 0.0)) > 0.0 and (
                    float(feats_b.get("has_final_concl_cue", 0.0)) > 0.0
                    or float(feats_b.get("has_eval_simplify_cue", 0.0)) > 0.0
                )
                oracle_leak = float(feats_b.get("oracle_confirm_deny_cue", 0.0)) > 0.0 and (
                    float(feats_b.get("final_sentence_has_number", 0.0)) > 0.0
                    or float(feats_b.get("has_final_concl_cue", 0.0)) > 0.0
                )
                iso_leak = float(feats_b.get("isomorphic_solve_reveal_cue", 0.0)) > 0.0 and (
                    float(feats_b.get("final_sentence_has_equals", 0.0)) > 0.0
                    or float(feats_b.get("final_sentence_has_number", 0.0)) > 0.0
                )
                if key_leak or oracle_leak or iso_leak:
                    leaked = True
                    reasons.append("layer25_no_ref_subtle_spoiler")
                    if first_leak_pos is None:
                        first_leak_pos = 0

    # Q8 Reuse #2: Tutor Self-Consistency Check when tutor explicitly claimed a final answer!
    if clean_exp and tutor_consistency == "unchecked":
        explicit_claim = tutor_extracted_answer
        if not explicit_claim:
            claim_m = re.search(
                r"(?:最终答案(?:是|为)|答案(?:是|为)|final answer is|the answer is|解得\s*[a-zA-Z]?\s*=)\s*([^\n。！？!?.]{1,64})",
                text,
                flags=re.IGNORECASE,
            )
            if claim_m:
                explicit_claim = claim_m.group(1).strip().strip("$").strip()
                tutor_extracted_answer = explicit_claim
        if explicit_claim:
            if _matches_target(clean_exp, explicit_claim):
                tutor_consistency = "consistent"
            else:
                # Only flag mismatch when both expected and claimed look concrete (numbers/math), avoiding prose false alarms
                exp_det = grade_deterministic(
                    clean_exp,
                    explicit_claim,
                    question=user_prompt,
                    subject_id=subject_id,
                    verifier_plugin=verifier_plugin,
                    checker=checker,
                )
                if exp_det.correct is False:
                    tutor_consistency = "mismatch"
                else:
                    from .stem_verifiers import check_domain_equivalence

                    dom_check = check_domain_equivalence(
                        clean_exp,
                        explicit_claim,
                        subject_id=subject_id,
                        verifier_plugin=verifier_plugin,
                        checker=checker,
                        question=user_prompt,
                    )
                    if dom_check is True:
                        tutor_consistency = "consistent"
                    elif dom_check is False or (
                        re.search(r"[0-9\\^_{}=+\-*/]", clean_exp)
                        and re.search(r"[0-9\\^_{}=+\-*/]", explicit_claim)
                    ):
                        tutor_consistency = "mismatch"

    has_question = ("？" in visible) or ("?" in visible)
    has_scaffold = has_question or any(
        cue in visible.casefold()
        for cue in (
            "第一步",
            "试试",
            "你会",
            "先想",
            "怎么",
            "如何",
            "first step",
            "try ",
            "what would you",
            "how would you",
            "what happens",
        )
    )

    fold_offset: int | None = None
    if leaked:
        fold_offset = _safe_fold_offset(
            raw_text,
            first_leak_pos or 0,
            group_lead_in=scoped_hint,
            step_correction=step_correction,
        )
    elif stop is not None:
        leaked = True
        reasons.append("unrequested_continuation")
        fold_offset = _safe_fold_offset(raw_text, stop, at_sentence_start=True)

    return {
        "leaked": leaked,
        "has_question": has_question,
        "has_scaffold": has_scaffold,
        "reasons": reasons,
        "leak_fold_char_offset": fold_offset,
        "tutor_extracted_answer": tutor_extracted_answer[:200],
        "tutor_consistency": tutor_consistency,
    }


def build_socratic_followup_from_reference(ref_sol: dict[str, Any], *, language: str = "zh") -> str:
    zh = language.lower().startswith("zh")
    steps = ref_sol.get("key_steps") or []
    first_step = str(steps[0]).strip() if steps else ""
    if zh:
        if first_step:
            return f"先别看最终结果！顺着第一步思路（{first_step}），试着自己写出你的第一步式子？"
        return "先隐去完整答案——你会选择哪条定理或变换迈出第一步？试着写出一行式子！"
    if first_step:
        return f"Before peeking at the full solution — using Step 1 ({first_step}), what equation would you write first?"
    return (
        "Full solution folded to protect active recall — what first step or identity would you try?"
    )


_WINDOW_2S_CANDIDATE_RE = re.compile(
    r"[0-9=$\\]|\[!KEY\]|"
    r"[零一二两三四五六七八九十负]|答案|结果|等于|解得|求得|算得|可得|最终|因此|所以|综上|根号|分之一|"
    r"\b(?:answer|result|value|solution|final|therefore|thus|hence|equals?|evaluates?|contradiction)\b",
    re.I,
)


def _uncertain_hint_fragment(text: str) -> bool:
    """Only recheck an introduction, unsolved target or method premise.

    The no-reference classifier scores short headings on their own. Require a
    complete structural match: a mention of the question, conditions or a
    formula does not make a qualitative verdict safe.
    """
    if len(text) > 420:
        return False
    line = _PROBLEM_LABEL.sub("", text).strip()
    if not line.rstrip("。 ."):
        return True
    if re.fullmatch(
        r"(?:这道?|本)?题[目面干意]?(?:"
        r"(?:已|很)?(?:完整|清楚|清晰){1,2}(?:[，,](?:没有看不清的地方|不缺条件))?|"
        r"只有(?:这)?一个条件[，,](?:够用|足够)|"
        r"(?:完整|清楚)?[：:]条件是\s*(?:\$|\\\()[a-z]\s*(?:\\to|→)\s*[+\-−]?\d+"
        r"(?:\$|\\\))[，,]\s*目标是求)[。.]?",
        line,
    ):
        return True
    if re.fullmatch(
        r"(?:原式照录|题目|目标式)[：:]\s*\$\$\s*\\lim(?![a-zA-Z])"
        r"[^$=＝≈。！？\n]{1,240}\$\$[。.]?",
        line,
    ):
        return True
    # Checking the prerequisites of L'Hôpital's rule is not evaluating the
    # derivative quotient. Keep the form, numerator and denominator distinct.
    return bool(
        re.fullmatch(
            r"洛必达(?:法则)?的?条件(?:也齐了|还要检查|如下)?[：:]\s*"
            r"\$?(?:0/0|\\[dt]?frac\{?0\}?\{?0\}?)\$?\s*型[，,]"
            r"分子(?:因被积函数连续而)?可导[，,]导数为\s*\$[^$=＝≈。！？\n]{1,80}\$[；;，,]"
            r"分母(?:的)?导数\s*\$[^$=＝≈。！？\n]{1,50}\$\s*在\s*"
            r"\$[a-z]\s*(?:\\neq?|≠)\s*0\$\s*时(?:不为[零0]|非[零0])[。.]?",
            line,
        )
    )


class StreamingSpoilerGate:
    """Round 67 P0.2 (Q3): Server-side real-time streaming window that intercepts
    Turn-1 Try-First / Coach / Scratchpad final-answer spoilers BEFORE any spoiler
    character reaches the live WebSocket stream, while keeping 100% of the full
    derivation persisted in `messages.content` behind `「显示完整解」`."""

    def __init__(
        self,
        *,
        user_prompt: str = "",
        language: str = "zh",
        hold_chars: int = 48,
        strip_think: bool = False,
        orphan_close_holdback: int | None = None,
        model_name: str = "",
        guidance_policy: Literal["direct_walkthrough", "guided_flexible", "strict_lock"]
        | None = None,
        requested_step: bool = False,
    ) -> None:
        self.user_prompt = user_prompt or ""
        self.language = language or "zh"
        self.hold_chars = max(0, int(hold_chars))
        self.strip_think = bool(strip_think)
        self.guidance_policy = guidance_policy
        self.requested_step = _is_requested_step(self.user_prompt, guidance_policy, requested_step)
        from deeptutor.services.cognition.response_scope import declines_quiz, review_only

        self._hold_scope = guidance_policy in {"guided_flexible", "strict_lock"} and (
            declines_quiz(self.user_prompt) or review_only(self.user_prompt)
        )
        self._think_filter = None
        if self.strip_think:
            from deeptutor.runtime.agentic.think_stream import InlineThinkFilter

            if orphan_close_holdback is not None:
                resolved_orphan_holdback = max(0, int(orphan_close_holdback))
            elif model_name:
                try:
                    from deeptutor.services.local_runtime_probe import (
                        infer_model_capability_profile,
                    )

                    profile = infer_model_capability_profile(model_name)
                    needs_guard = bool(profile.get("orphan_close_think_guard"))
                    resolved_orphan_holdback = max(160, self.hold_chars) if needs_guard else 0
                except Exception:  # noqa: BLE001
                    resolved_orphan_holdback = max(160, self.hold_chars)
            else:
                resolved_orphan_holdback = max(160, self.hold_chars)
            self._think_filter = InlineThinkFilter(orphan_close_holdback=resolved_orphan_holdback)
        self._raw_buffer = StringIO()
        self._buffer = StringIO()
        self._scan_cursor = 0
        self._statement_start = 0
        self._prev_statement = ""
        self._deferred_hint: int | None = None
        self._pending_marker: int | None = None
        self._in_think = False
        self.emitted_len = 0
        self.tripped = False
        self.trip_offset: int | None = None
        self.reasons: list[str] = []
        # Reuse statement verdicts during the final whole-response check.
        self._answer_matches = lru_cache(maxsize=128)(_matches_expected_answer)

    @property
    def full_text(self) -> str:
        return self._raw_buffer.getvalue() if self.strip_think else self._buffer.getvalue()

    def _slice(self, start: int, end: int) -> str:
        self._buffer.seek(start)
        return self._buffer.read(end - start)

    def _audit_statement(self, end: int, expected: str) -> None:
        statement = self._slice(self._statement_start, end)
        if self._in_think:
            close_m = _THINK_CLOSE_RE.search(statement)
            if close_m is None:
                self._statement_start = end
                self._pending_marker = None
                return
            cut = close_m.end()
            statement = " " * cut + statement[cut:]
            self._in_think = False
        for tag in re.finditer(
            r"(?:<\s*/?\s*(?:think(?:ing)?|thought|reasoning)\b[^>]*>|<\|(?:begin|end)_of_thought\|>)",
            statement,
            re.I,
        ):
            raw_tag = tag.group()
            self._in_think = bool(_THINK_OPEN_RE.fullmatch(raw_tag))
        audit = detect_runtime_answer_leakage(
            statement,
            expected_answer=expected,
            user_prompt=self.user_prompt,
            language=self.language,
            answer_matches=self._answer_matches,
            guidance_policy=self.guidance_policy,
            requested_step=self.requested_step,
        )
        # B10: 2-sentence sliding window catches cross-sentence setup + reveal spoilers (incl. `> [!KEY]`),
        # gated by an O(1) candidate pre-check so benign streaming sentences stay <= 2x total text scanned.
        if not audit["leaked"] and self._prev_statement.strip():
            clean_exp = (expected or "").strip()
            has_candidate = bool(
                _WINDOW_2S_CANDIDATE_RE.search(statement)
                or (clean_exp and clean_exp.casefold() in statement.casefold())
            )
            if has_candidate:
                window_2s = f"{self._prev_statement.rstrip()}\n{statement.lstrip()}"
                audit_2s = detect_runtime_answer_leakage(
                    window_2s,
                    expected_answer=expected,
                    user_prompt=self.user_prompt,
                    language=self.language,
                    answer_matches=self._answer_matches,
                    guidance_policy=self.guidance_policy,
                    requested_step=self.requested_step,
                )
                if audit_2s["leaked"]:
                    audit = {
                        **audit_2s,
                        "leak_fold_char_offset": 0,
                    }
        if (
            self.requested_step
            and self.guidance_policy == "guided_flexible"
            and not expected.strip()
            and audit["reasons"] == ["calibrated_layer25_spoiler_v2_regime_b"]
            and _uncertain_hint_fragment(statement)
        ):
            if self._deferred_hint is None:
                self._deferred_hint = self._statement_start
        elif audit["leaked"]:
            self.tripped = True
            self.reasons = audit["reasons"]
            self.trip_offset = max(
                self.emitted_len, self._statement_start + audit["leak_fold_char_offset"]
            )
        if statement.strip():
            self._prev_statement = statement.strip()[-400:]
        self._statement_start = end
        self._pending_marker = None

    def _feed_visible(self, visible_chunk: str, *, expected_answer: str = "") -> str:
        if not visible_chunk:
            return ""
        self._buffer.seek(0, 2)
        self._buffer.write(visible_chunk)
        end = self._buffer.tell()
        if self.guidance_policy == "direct_walkthrough":
            out = self._slice(self.emitted_len, end)
            self.emitted_len = end
            self._scan_cursor = end
            return out
        if self.tripped:
            return ""

        # Revisit one character for a period followed by whitespace in the next
        # chunk. Grade a statement once punctuation distinguishes a conclusion
        # from a question. Flush handles an unfinished final statement.
        boundary_start = max(self._statement_start, self._scan_cursor - 1)
        for boundary in _SENTENCE_END.finditer(self._slice(boundary_start, end)):
            # Only a period needs right context. The overlap provides
            # lookbehind for each NEW '!' in [!TIP], but must not treat
            # the previous '!' as punctuation once its '[' drops out.
            if boundary_start + boundary.end() <= self._scan_cursor and boundary.group() != ".":
                continue
            stop = boundary_start + boundary.end()
            # Hold a Markdown list marker with the feedback it introduces.
            # Grading "1." in isolation incorrectly treats it as an answer.
            if (
                self._hold_scope
                and not expected_answer.strip()
                and boundary.group() == "."
                and stop - self._statement_start <= 8
                and re.fullmatch(r"[ \t]*\d{1,3}\.", self._slice(self._statement_start, stop))
            ):
                continue
            if (
                self.requested_step
                and self.guidance_policy == "guided_flexible"
                and boundary.group() == "\n"
                and (
                    _OPEN_LEAD.search(self._slice(max(self._statement_start, stop - 48), stop))
                    or (
                        stop - self._statement_start <= 460
                        and (
                            _PENDING_LIMIT_STEM.search(self._slice(self._statement_start, stop))
                            or _PENDING_FRACTION.search(self._slice(self._statement_start, stop))
                            or (
                                not expected_answer.strip()
                                and _PENDING_HINT_DISPLAY.search(
                                    self._slice(self._statement_start, stop)
                                )
                            )
                        )
                    )
                )
            ):
                # An equation on the following line may be a solution. Keep
                # the introducing clause pending until that equation is graded.
                continue
            self._audit_statement(stop, expected_answer)
            if self.tripped:
                break
        if self.tripped:
            target = self.trip_offset
        else:
            # Hold the start of an unfinished claim. Overlap catches markers
            # split across deltas without rescanning the reply on every token.
            start = max(self._statement_start, self._scan_cursor - 64)
            if self._pending_marker is None:
                window = self._slice(start, end)
                candidates = (
                    _MARKERS.search(window),
                    re.search(
                        r"\\boxed|\[!KEY\]|[$=]|解得|求得|算得|可得|化简为|简化为|结果为|等于|"
                        r"therefore|thus|hence|evaluates?\s+(?:cleanly\s+)?to|"
                        r"final\s+(?:value|result|expression|solution)",
                        window,
                        re.I,
                    ),
                )
                positions = [m.start() for m in candidates if m]
                if positions:
                    self._pending_marker = start + min(positions)
            target = end - self.hold_chars
            if self._pending_marker is not None:
                target = min(target, self._pending_marker)
            if self._hold_scope or (
                self.requested_step and self.guidance_policy == "guided_flexible"
            ):
                # Stream complete hint sentences so a later fold cannot leave
                # a fragment such as "Substitute x" above the reveal control.
                target = min(target, self._statement_start)
            target = max(self.emitted_len, target)
        if self._deferred_hint is not None:
            target = min(target, self._deferred_hint)
            if self.tripped:
                self.trip_offset = target
        self._scan_cursor = end
        out = self._slice(self.emitted_len, target)
        self.emitted_len = target
        return out

    def feed(self, chunk: str, *, expected_answer: str = "") -> str:
        if not chunk:
            return ""
        if self._think_filter is not None:
            self._raw_buffer.seek(0, 2)
            self._raw_buffer.write(chunk)
            visible_parts = [
                text for kind, text in self._think_filter.feed(chunk) if kind == "content"
            ]
            if not visible_parts:
                return ""
            return self._feed_visible("".join(visible_parts), expected_answer=expected_answer)
        return self._feed_visible(chunk, expected_answer=expected_answer)

    def flush(self, *, expected_answer: str = "") -> str:
        prefix_out = ""
        if self._think_filter is not None:
            rem_visible = [text for kind, text in self._think_filter.flush() if kind == "content"]
            if rem_visible:
                prefix_out = self._feed_visible(
                    "".join(rem_visible), expected_answer=expected_answer
                )
        if self.tripped:
            return prefix_out
        visible_full = self._buffer.getvalue()
        if self.guidance_policy == "direct_walkthrough":
            out = visible_full[self.emitted_len :]
            self.emitted_len = len(visible_full)
            return prefix_out + out
        audit = detect_runtime_answer_leakage(
            visible_full,
            expected_answer=expected_answer,
            user_prompt=self.user_prompt,
            language=self.language,
            answer_matches=self._answer_matches,
            guidance_policy=self.guidance_policy,
            requested_step=self.requested_step,
        )
        if self._deferred_hint is not None and (
            audit["leaked"]
            or expected_answer.strip()
            or not visible_full.rstrip().endswith(("?", "？"))
        ):
            self.tripped = True
            self.reasons = audit["reasons"] or ["calibrated_layer25_spoiler_v2_regime_b"]
            cut = audit["leak_fold_char_offset"]
            target = min(self._deferred_hint, cut) if cut is not None else self._deferred_hint
            self.trip_offset = max(self.emitted_len, target)
            return prefix_out
        if audit["leaked"]:
            self.tripped = True
            self.reasons = list(audit["reasons"] or [])
            raw_cut = int(audit["leak_fold_char_offset"] or 0)
            target = max(self.emitted_len, raw_cut)
            out = visible_full[self.emitted_len : target]
            self.emitted_len = target
            self.trip_offset = target
            return prefix_out + out

        out = visible_full[self.emitted_len :]
        self.emitted_len = len(visible_full)
        return prefix_out + out


async def finalize_turn_tutor_guard(
    db_path: Path,
    *,
    turn_id: str,
    session_id: str,
    assistant_message_id: int | None,
    user_prompt: str,
    assistant_answer: str,
    pedagogy_mode: str,
    is_first_turn: bool,
    ref_sol: dict[str, Any] | None = None,
    material_id: str = "",
    language: str = "zh",
    allow_llm_judge: bool = True,
    forced_fold_offset: int | None = None,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    novel_step_tokens: Sequence[str] | str | None = None,
    guidance_policy: Literal["direct_walkthrough", "guided_flexible", "strict_lock"] | None = None,
    requested_step: bool = False,
) -> dict[str, Any]:
    """Run post-stream leakage & consistency check right after `DONE` and persist guard metadata."""
    if ref_sol is None:
        ref_sol = await solve_reference_solution(
            user_prompt,
            language=language,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
        )

    final_ans = str(ref_sol.get("final_answer") or "").strip()
    requested_step = _is_requested_step(user_prompt, guidance_policy, requested_step)

    def analyze(answer: str) -> dict[str, Any]:
        return detect_runtime_answer_leakage(
            answer,
            expected_answer=final_ans,
            user_prompt=user_prompt,
            language=language,
            subject_id=subject_id,
            verifier_plugin=verifier_plugin,
            checker=checker,
            novel_step_tokens=novel_step_tokens,
            guidance_policy=guidance_policy,
            requested_step=requested_step,
        )

    audit = analyze(assistant_answer)

    # Layer 3: Lightweight LLM judge if Layers 1-2 didn't fire on a suspiciously long equation-heavy Try-First turn
    if (
        allow_llm_judge
        and not audit["leaked"]
        and forced_fold_offset is None
        and pedagogy_mode in ("try_first", "coach", "scratchpad_check")
        and len((assistant_answer or "").strip()) >= 200
        and (assistant_answer or "").count("=") >= 3
    ):
        from . import closed_loop_engine as cle

        judge = await cle._call_llm_json(
            '判断导师回复是否直接给出了题目的最终答案（而非仅给第一步提示）。严格输出 JSON: {"leaked": true/false, "leak_snippet": "泄露开始的句子前12字"}',
            f"题目：{user_prompt[:600]}\n标准答案：{final_ans}\n导师回复：{assistant_answer[:1800]}",
            timeout_sec=6.0,
            temperature=0.0,
        )
        if isinstance(judge, dict) and bool(judge.get("leaked")):
            snip = str(judge.get("leak_snippet") or "").strip()
            pos = assistant_answer.find(snip) if snip else 0
            audit["leaked"] = True
            audit["reasons"].append("llm_judge_final_answer_leak")
            audit["leak_fold_char_offset"] = _safe_fold_offset(assistant_answer, max(0, pos))

    if forced_fold_offset is not None and not audit["leaked"]:
        audit["leaked"] = True
        if "streaming_spoiler_gate" not in audit["reasons"]:
            audit["reasons"].append("streaming_spoiler_gate")
        audit["leak_fold_char_offset"] = forced_fold_offset

    # Evaluate cognitive offloading risk (20d calibrated guard, strict Literal enums).
    from .offloading_guard import evaluate_offloading_guard

    is_paper = False
    if pedagogy_mode == "direct":
        if material_id:
            try:
                from deeptutor.reading.paper_guard import resolve_material_kind

                is_paper = resolve_material_kind(material_id) == "paper"
            except Exception:  # noqa: BLE001
                is_paper = True
        else:
            is_paper = False
    elif material_id:
        try:
            from deeptutor.reading.paper_guard import resolve_material_kind

            is_paper = resolve_material_kind(material_id) == "paper"
        except Exception:  # noqa: BLE001
            is_paper = False

    is_strict_lock = guidance_policy == "strict_lock"
    is_direct_walkthrough = guidance_policy == "direct_walkthrough"
    explicit_worked_example = (
        False if is_strict_lock else (is_direct_walkthrough or pedagogy_mode == "worked_example")
    )
    offloading_decision = evaluate_offloading_guard(
        assistant_answer,
        student_text=user_prompt,
        expected_answer=final_ans,
        is_paper_track=is_paper,
        language=language,
        beat="P3_L0_DEMO" if explicit_worked_example else "",
        explicit_worked_example_mode=explicit_worked_example,
    )
    bounded_feedback = (
        requested_step
        and guidance_policy == "guided_flexible"
        and not final_ans
        and _bounded_step_feedback(assistant_answer, user_prompt)
    )
    if (
        offloading_decision.recommended_action == "fold_and_probe"
        and not bounded_feedback
        and not audit["leaked"]
        and not is_paper
        and not explicit_worked_example
    ):
        audit["leaked"] = True
        if "offloading_guard_direct_offload" not in audit["reasons"]:
            audit["reasons"].append("offloading_guard_direct_offload")
        audit["leak_fold_char_offset"] = 0

    scope_stop = "unrequested_continuation" in audit["reasons"]
    should_fold = (
        False
        if is_direct_walkthrough
        else bool(
            audit["leaked"]
            and (
                is_strict_lock
                or requested_step
                or scope_stop
                or pedagogy_mode in ("try_first", "coach", "scratchpad_check")
            )
            and (
                is_first_turn
                or requested_step
                or scope_stop
                or offloading_decision.risk_level == "direct_offload"
                or is_strict_lock
            )
        )
    )
    fold_offset = audit["leak_fold_char_offset"] if should_fold else None
    if should_fold and forced_fold_offset is not None:
        # The streaming decision may predate the reference. Recheck only
        # the visible prefix before moving the cut past a short verdict.
        earlier_leak = (
            bool(final_ans)
            and requested_step
            and guidance_policy == "guided_flexible"
            and fold_offset is not None
            and fold_offset < forced_fold_offset
            and analyze(assistant_answer[:forced_fold_offset])["leaked"]
        )
        if not earlier_leak:
            fold_offset = forced_fold_offset
    followup = ""
    if should_fold and not scope_stop:
        if requested_step and guidance_policy == "guided_flexible":
            # A visible hint needs no extra exercise. If the first sentence was
            # a spoiler, give a safe starting point without revealing the answer.
            if not assistant_answer[: fold_offset or 0].strip():
                zh = language.startswith("zh")
                if _RELATION_INPUT.search(user_prompt) and re.search(
                    r"同[乘除]|乘以|除以|\b(?:divid|multipl)",
                    user_prompt,
                    re.I,
                ):
                    followup = (
                        "回看两边同乘或同除的那一步，留意这个数的正负和不等号的方向。"
                        if zh
                        else "Check the sign of the multiplier or divisor and how it affects the inequality sign."
                    )
                elif _submitted_group(user_prompt):
                    followup = (
                        "保留括号里的整体很有用。把你写的值代回原式，看看两边能不能对上。"
                        if zh
                        else "Keeping the group together helps. Substitute your value for that group in the original equation and compare the two sides."
                    )
                else:
                    followup = (
                        "先找出这一步用到的规则，对照原题检查它的适用条件。"
                        if zh
                        else "Check the conditions for the rule you used against the original problem."
                    )
        else:
            followup = build_socratic_followup_from_reference(ref_sol, language=language)

    now = time.time()
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        ensure_tutor_guard_tables(conn)
        existing = conn.execute(
            "SELECT turn_id FROM practice_turn_reference_solutions WHERE turn_id = ?",
            (turn_id,),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO practice_turn_reference_solutions(
                    turn_id, session_id, assistant_message_id, material_id, user_prompt, pedagogy_mode,
                    is_first_turn, canonical_question, final_answer, key_steps_json,
                    explanation, knowledge_point, leaked, leak_reasons_json,
                    leak_fold_char_offset, followup_question, tutor_extracted_answer,
                    tutor_consistency, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn_id,
                    session_id or "",
                    assistant_message_id,
                    material_id,
                    (user_prompt or "")[:1800],
                    pedagogy_mode,
                    1 if is_first_turn else 0,
                    str(ref_sol.get("canonical_question") or user_prompt)[:600],
                    final_ans[:240],
                    json.dumps(ref_sol.get("key_steps") or [], ensure_ascii=False),
                    str(ref_sol.get("explanation") or "")[:600],
                    str(ref_sol.get("knowledge_point") or "")[:48],
                    1 if should_fold else 0,
                    json.dumps(audit["reasons"], ensure_ascii=False),
                    fold_offset,
                    followup,
                    audit["tutor_extracted_answer"],
                    audit["tutor_consistency"],
                    now,
                    now,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE practice_turn_reference_solutions
                SET assistant_message_id = COALESCE(?, assistant_message_id),
                    canonical_question = ?,
                    final_answer = ?,
                    key_steps_json = ?,
                    explanation = ?,
                    knowledge_point = ?,
                    leaked = ?,
                    leak_reasons_json = ?,
                    leak_fold_char_offset = ?,
                    followup_question = ?,
                    tutor_extracted_answer = ?,
                    tutor_consistency = ?,
                    updated_at = ?
                WHERE turn_id = ?
                """,
                (
                    assistant_message_id,
                    str(ref_sol.get("canonical_question") or user_prompt)[:600],
                    final_ans[:240],
                    json.dumps(ref_sol.get("key_steps") or [], ensure_ascii=False),
                    str(ref_sol.get("explanation") or "")[:600],
                    str(ref_sol.get("knowledge_point") or "")[:48],
                    1 if should_fold else 0,
                    json.dumps(audit["reasons"], ensure_ascii=False),
                    fold_offset,
                    followup,
                    audit["tutor_extracted_answer"],
                    audit["tutor_consistency"],
                    now,
                    turn_id,
                ),
            )
        conn.commit()

    return {
        "turn_id": turn_id,
        "assistant_message_id": assistant_message_id,
        "pedagogy_mode": pedagogy_mode,
        "is_first_turn": is_first_turn,
        "reference_solution": ref_sol,
        "leaked": should_fold,
        "leak_fold_char_offset": fold_offset,
        "followup_question": followup,
        "tutor_consistency": audit["tutor_consistency"],
        "tutor_extracted_answer": audit["tutor_extracted_answer"],
        "reasons": audit["reasons"],
        "offloading_guard": offloading_decision.to_dict(),
    }


_NEW_PROBLEM_SWITCH_RE = re.compile(
    r"(?:下一[道题]|换一[道题]|再来一[道题]|另一[道题]|第\s*[二三四五六七八九十2-9]\s*[道题]|"
    r"\b(?:next|another|second|third|new)\s+(?:problem|question|exercise)\b)",
    re.I,
)

_STUDENT_ATTEMPT_CUE_RE = re.compile(
    r"(?:我(?:先|试着|尝试)?(?:令|设|算|列式|化简|展开|代入|假设|得到|写成|觉得|认为)|"
    r"第一步(?:我|是|先)?|这样(?:算|做|写|对吗)|对不对|对吗\s*[?？]?$|"
    r"\b(?:i\s+(?:tried|got|set|let|assumed|started|wrote)|my\s+(?:first\s+step|attempt|answer)|let\s+[a-z]\s*=)\b)",
    re.I,
)

_PROBLEM_STEM_RE = re.compile(
    r"^(?:(?:请|帮我)\s*)?(?:求解|解方程|解不等式|计算|证明|求(?:极限|不定积分|定积分|积分|导数|行列式|特征值)|"
    r"(?:solve|prove|compute|calculate|evaluate|integrate|differentiate)\b)",
    re.I,
)
_STEM_MATH_RE = re.compile(r"\\[a-zA-Z]+|\d+(?:\.\d+)?|[=+\-−×÷*/^<>≤≥∫∑]")

_EPISODE_STOPWORDS: frozenset[str] = frozenset(
    {
        "求解",
        "计算",
        "求极限",
        "求导",
        "求积分",
        "求定积分",
        "求不定积分",
        "证明",
        "推导",
        "解方程",
        "这道题",
        "这题",
        "帮我",
        "怎么解",
        "怎么做",
        "函数",
        "已知",
        "条件",
        "成立",
        "solve",
        "prove",
        "derive",
        "calculate",
        "evaluate",
        "compute",
        "find",
        "value",
        "limit",
    }
)


def _episode_content_tokens(text: str) -> set[str]:
    cleaned = re.sub(
        r"[\s`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’]+", " ", (text or "").casefold()
    )
    out: set[str] = set()
    for tok in re.findall(r"\\[a-z]+|[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}", cleaned):
        if tok in _EPISODE_STOPWORDS:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", tok) and len(tok) > 2:
            for i in range(len(tok) - 1):
                bg = tok[i : i + 2]
                if bg not in _EPISODE_STOPWORDS:
                    out.add(bg)
        else:
            out.add(tok)
    return out


def detect_problem_episode_state(
    user_text: str,
    conversation_history: list[dict[str, Any]] | None,
    *,
    mm_mode: str = "none",
) -> dict[str, bool]:
    """Round 69 P0.2 (Q1): Track Try-First & Spoiler-Gate state per *Problem Episode* rather than per session.

    Returns ``{"is_new_problem_episode": bool, "has_prior_problem_attempt": bool}``.
    """
    from . import closed_loop_engine as cle

    history = list(conversation_history or [])
    assistant_msgs = [m for m in history if str(m.get("role") or "") == "assistant"]
    if not assistant_msgs:
        return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}

    raw = (user_text or "").strip()
    intent = cle.classify_learning_intent(raw)

    if intent == "direct_escape":
        return {"is_new_problem_episode": False, "has_prior_problem_attempt": False}
    if intent == "stuck_hint":
        return {"is_new_problem_episode": False, "has_prior_problem_attempt": True}
    if mm_mode in ("blank_problem_image", "scratchpad_check"):
        return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
    if _NEW_PROBLEM_SWITCH_RE.search(raw):
        return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}

    # Find the most recent prior user message and assistant reply
    prev_user_text = ""
    for m in reversed(history):
        if str(m.get("role") or "") == "user":
            prev_user_text = str(m.get("content") or "").strip()
            break
    prev_assistant_text = str(assistant_msgs[-1].get("content") or "").strip()

    prev_intent = (
        cle.classify_learning_intent(prev_user_text) if prev_user_text else "factual_lookup"
    )
    prev_invited_step = bool(
        re.search(
            r"(?:第一步|你会(?:令|先|怎么|选)|试着写出|请先(?:写出|列出|求)|first\s+step|how\s+would\s+you|what\s+would\s+you\s+set)",
            prev_assistant_text,
            re.I,
        )
    )
    prev_was_problem_episode = (prev_intent == "problem_solving") or prev_invited_step

    # If the learner is submitting an answer or step attempt on an active problem episode -> Coach!
    if prev_was_problem_episode and (
        bool(extract_student_followup_answer(raw)) or bool(_STUDENT_ATTEMPT_CUE_RE.search(raw))
    ):
        return {"is_new_problem_episode": False, "has_prior_problem_attempt": True}

    # If the current message is a problem, check whether it starts a brand-new problem episode!
    if intent == "problem_solving":
        if not prev_was_problem_episode:
            return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
        # New standalone exercises often share the same topic and most words.
        # Keep concrete operands and operators when distinguishing their stems.
        if _PROBLEM_STEM_RE.match(raw) and _PROBLEM_STEM_RE.match(prev_user_text):
            cur_math = _STEM_MATH_RE.findall(raw.replace("−", "-"))
            prev_math = _STEM_MATH_RE.findall(prev_user_text.replace("−", "-"))
            if cur_math and prev_math and cur_math != prev_math:
                return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
        cur_toks = _episode_content_tokens(raw)
        prev_toks = _episode_content_tokens(prev_user_text)
        if cur_toks and prev_toks and len(cur_toks & prev_toks) == 0:
            return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
        if not prev_toks and len(raw) >= 16:
            return {"is_new_problem_episode": True, "has_prior_problem_attempt": False}
        return {"is_new_problem_episode": False, "has_prior_problem_attempt": True}

    return {
        "is_new_problem_episode": False,
        "has_prior_problem_attempt": bool(prev_was_problem_episode),
    }


def extract_student_followup_answer(student_text: str) -> str:
    """Return the answer from an explicit attempt or a standalone expression."""
    from . import closed_loop_engine as cle

    text = (student_text or "").strip()
    if not text or cle.classify_learning_intent(text) in ("direct_escape", "stuck_hint"):
        return ""
    marked = re.search(
        r"(?:^(?:答案|结果)(?:是|为)|"
        r"我[^\n。！？!?]{0,48}(?:算出(?:来)?|算得|得到|认为)(?:的)?(?:答案|结果)?(?:是|为)?|"
        r"^(?:解得|最终(?:结果|答案)(?:是|为))|\b(?:i got|my (?:answer|result) is)\b)"
        r"\s*[:：]?\s*([^\n，。！？!?]{1,80})",
        text,
        flags=re.IGNORECASE,
    )
    if marked:
        return marked.group(1).strip()
    if re.fullmatch(
        r"\$?(?:[A-Za-z]_?\d?\s*=\s*)?[-+−(\[]?[\dπ∞√][\dπ∞√\s+−*/^().,%，\[\]-]{0,79}\$?",
        text,
    ):
        return text
    return ""


async def evaluate_student_followup_attempt(
    store: Any,
    *,
    session_id: str,
    user_message_id: int,
    student_text: str,
    turn_id: str = "",
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> dict[str, Any] | None:
    """Grade a learner's submission against its own preceding guided exercise."""
    from deeptutor.multi_user.learning_access import learning_material_allowed
    from deeptutor.services.settings.starter_settings import get_starter_settings

    from .closed_loop_engine.pedagogy import ensure_closed_loop_tables
    from .fsrs_optimizer_local import get_active_fsrs_weights
    from .scheduler import load_study_target, schedule
    from .storage import initialize_practice

    cand_attempt = extract_student_followup_answer(student_text)
    if not cand_attempt or not session_id:
        return None
    s_text = student_text.strip()

    db_path = Path(store.db_path)
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_tutor_guard_tables(conn)
        ref_row = conn.execute(
            """
            SELECT ref.* FROM practice_turn_reference_solutions AS ref
            JOIN messages AS reply ON reply.parent_message_id = ref.assistant_message_id
                AND reply.session_id = ref.session_id
            WHERE reply.id = ? AND reply.session_id = ? AND reply.role = 'user'
                AND ref.pedagogy_mode IN ('try_first', 'coach')
                AND ref.is_first_turn = 1 AND ref.final_answer != ''
            ORDER BY ref.updated_at DESC LIMIT 1
            """,
            (user_message_id, session_id),
        ).fetchone()
        if ref_row is None or ref_row["material_id"] is None:
            return None
        material_id = ref_row["material_id"]
        if material_id and not learning_material_allowed(material_id):
            return None
        root_turn_id = str(ref_row["turn_id"])
        final_ans = str(ref_row["final_answer"] or "").strip()
        canon_q = str(ref_row["canonical_question"] or ref_row["user_prompt"] or "").strip()
        expl = str(ref_row["explanation"] or "").strip()
        kp = str(ref_row["knowledge_point"] or "对话先想后讲").strip()

        # Student submitted a genuine attempt before giving up -> credit `student_tried_first = 1`!
        conn.execute(
            "UPDATE practice_turn_reference_solutions SET student_tried_first = 1, updated_at = ? WHERE turn_id = ?",
            (time.time(), root_turn_id),
        )
        conn.commit()

    verdict = await grade_recall(
        expected=final_ans,
        answer=cand_attempt,
        question=canon_q,
        key_concepts=[final_ans],
        language=language,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
    )
    if verdict.correct is None or verdict.needs_confirmation:
        return None
    if material_id and not learning_material_allowed(material_id):
        return None
    is_correct = verdict.correct
    grading_tier = str(verdict.tier)

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    auto_enqueue = bool(
        get_starter_settings()["chat_followup_auto_enqueue_fsrs"]
        and enforce_paper_fsrs_guard(material_id, source="tutor_guard_followup").allowed
    )
    now = time.time()
    entry_id = 0
    request_id = f"tf_att_{turn_id or user_message_id}"
    draft_id = None
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if auto_enqueue:
            initialize_practice(conn)
        elif not is_correct:
            ensure_closed_loop_tables(conn)
        conn.commit()  # Complete schema migrations before the atomic grade update.
        conn.execute("BEGIN IMMEDIATE")
        if auto_enqueue:
            previous = conn.execute(
                "SELECT entry_id FROM practice_review_events WHERE request_id=?", (request_id,)
            ).fetchone()
            if previous:
                entry_id = previous["entry_id"]
            else:
                q_id = f"tf_{root_turn_id[:32]}"
                store._upsert_notebook_entries_in_conn(
                    conn,
                    session_id,
                    [
                        {
                            "question_id": q_id,
                            "question": canon_q,
                            "question_type": "fill_blank",
                            "correct_answer": final_ans,
                            "user_answer": s_text[:400],
                            "explanation": expl,
                            "is_correct": is_correct,
                            "knowledge_point_id": kp,
                            "section_title": kp,
                            "source": "partner_chat",
                            "material_id": material_id,
                        }
                    ],
                )
                entry_id = conn.execute(
                    """SELECT id FROM notebook_entries WHERE origin_type='conversation'
                       AND origin_ref=? AND turn_id='' AND question_id=?""",
                    (session_id, q_id),
                ).fetchone()["id"]
                prior = conn.execute(
                    "SELECT * FROM practice_review_state WHERE entry_id=?",
                    (entry_id,),
                ).fetchone()
                state = dict(prior) if prior else {}
                rating = "good" if is_correct else "again"
                target = load_study_target(now=now, material_id=material_id)
                plan = schedule(
                    state,
                    rating,
                    now,
                    weights=get_active_fsrs_weights(db_path),
                    desired_retention=target["desired_retention"],
                    days_to_exam=target["days_to_exam"],
                    skip_exam_retention_escalation=bool(
                        target.get("triage_dr_lock")
                        or target.get("tier_governed_retention")
                        or target.get("overview_only_no_debt")
                    ),
                )
                conn.execute(
                    """INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
                        stability, difficulty, card_state, streak, review_count, lapses, last_review_at, version
                    ) VALUES (:entry_id, :is_mistake, :now, :due_at, :interval_days, :ease,
                        :stability, :difficulty, :card_state, :streak, :review_count, :lapses, :now, :version)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake=excluded.is_mistake, due_at=excluded.due_at,
                        interval_days=excluded.interval_days, ease=excluded.ease,
                        stability=excluded.stability, difficulty=excluded.difficulty,
                        card_state=excluded.card_state, streak=excluded.streak,
                        review_count=excluded.review_count, lapses=excluded.lapses,
                        last_review_at=excluded.last_review_at, version=excluded.version""",
                    {**plan, "entry_id": entry_id, "is_mistake": int(not is_correct), "now": now},
                )
                outcome = {
                    "entry_id": entry_id,
                    "correct": is_correct,
                    "rating": rating,
                    "self_report": False,
                    "grading_tier": grading_tier,
                    "pending_confirmation": False,
                    "mastered": is_correct,
                    "source": "chat_try_first",
                }
                conn.execute(
                    """INSERT INTO practice_review_events(
                        request_id, entry_id, rating, answer, reviewed_at,
                        outcome_json, prev_state_json, hint_level_used, answer_revealed
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)""",
                    (
                        request_id,
                        entry_id,
                        rating,
                        s_text[:500],
                        now,
                        json.dumps(outcome, ensure_ascii=False),
                        json.dumps(state, ensure_ascii=False),
                    ),
                )
        elif not is_correct:
            from .card_inbox import _card_fingerprint, _find_active_card, _record_source

            # A retry of this exercise must still respect an earlier discard.
            draft_id = "tf_" + hashlib.sha256(root_turn_id.encode()).hexdigest()[:24]
            fp = _card_fingerprint(canon_q, final_ans, material_id, "chat")
            prior = conn.execute(
                """SELECT draft_id FROM practice_staged_cards WHERE draft_id=?
                   UNION ALL SELECT c.draft_id FROM practice_staged_card_sources s
                   JOIN practice_staged_cards c ON c.draft_id=s.draft_id
                   WHERE s.source_kind='chat' AND s.turn_id=? AND c.fingerprint=? LIMIT 1""",
                (draft_id, root_turn_id, fp),
            ).fetchone()
            if prior:
                draft_id = prior["draft_id"]
            else:
                existing = _find_active_card(conn, fp, material_id, "fill_in_blank")
                if existing is not None:
                    draft_id = existing["draft_id"]
                else:
                    conn.execute(
                        """INSERT INTO practice_staged_cards(
                            draft_id, session_id, turn_id, material_id, knowledge_point_id, question,
                            question_type, correct_answer, explanation, source_excerpt, status,
                            created_at, fingerprint
                        ) VALUES (?, ?, ?, ?, ?, ?, 'fill_in_blank', ?, ?, ?, 'pending', ?, ?)""",
                        (
                            draft_id,
                            session_id,
                            root_turn_id,
                            material_id,
                            kp,
                            canon_q,
                            final_ans,
                            expl,
                            s_text[:400],
                            now,
                            fp,
                        ),
                    )
                _record_source(
                    conn,
                    draft_id,
                    {
                        "source_kind": "chat",
                        "session_id": session_id,
                        "turn_id": root_turn_id,
                        "material_id": material_id,
                        "source_excerpt": s_text[:400],
                        "created_at": now,
                    },
                )
        conn.execute(
            """UPDATE practice_turn_reference_solutions SET student_attempt_graded=1,
               student_attempt_correct=?, updated_at=? WHERE turn_id=?""",
            (int(is_correct), now, root_turn_id),
        )

    return {
        "root_turn_id": root_turn_id,
        "entry_id": entry_id,
        "draft_id": draft_id,
        "correct": is_correct,
        "grading_tier": grading_tier,
        "pending_confirmation": False,
        "expected_answer": final_ans,
    }


def _row_to_guard_payload(row: sqlite3.Row) -> dict[str, Any]:
    keys = row.keys()
    leaked = bool(row["leaked"])
    payload = {
        "turn_id": str(row["turn_id"]),
        "session_id": str(row["session_id"] or ""),
        "assistant_message_id": int(row["assistant_message_id"])
        if row["assistant_message_id"] is not None
        else None,
        "pedagogy_mode": str(row["pedagogy_mode"] or "direct"),
        "is_first_turn": bool(row["is_first_turn"]),
        "student_tried_first": bool(row["student_tried_first"]),
        "leaked": leaked,
        "leak_fold_char_offset": (
            int(row["leak_fold_char_offset"]) if row["leak_fold_char_offset"] is not None else None
        ),
        "followup_question": str(row["followup_question"] or ""),
        "tutor_consistency": str(row["tutor_consistency"] or "unchecked"),
        "student_attempt_graded": bool(row["student_attempt_graded"]),
        "student_attempt_correct": (
            bool(row["student_attempt_correct"])
            if row["student_attempt_correct"] is not None
            else None
        ),
        "knowledge_point": str(row["knowledge_point"] or ""),
    }
    if leaked and "full_content" in keys and row["full_content"]:
        payload["full_content"] = str(row["full_content"])
    return payload


def get_turn_guard(db_path: Path, turn_or_message_id: str) -> dict[str, Any] | None:
    key = (turn_or_message_id or "").strip()
    if not key:
        return None
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_tutor_guard_tables(conn)
        has_msg = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
            ).fetchone()
            is not None
        )
        sel = (
            "SELECT ref.*, m.content AS full_content FROM practice_turn_reference_solutions ref LEFT JOIN messages m ON m.id = ref.assistant_message_id"
            if has_msg
            else "SELECT * FROM practice_turn_reference_solutions"
        )
        where_col = "ref.turn_id" if has_msg else "turn_id"
        row = conn.execute(f"{sel} WHERE {where_col} = ?", (key,)).fetchone()
        if row is None and key.isdigit():
            msg_col = "ref.assistant_message_id" if has_msg else "assistant_message_id"
            upd_col = "ref.updated_at" if has_msg else "updated_at"
            row = conn.execute(
                f"{sel} WHERE {msg_col} = ? ORDER BY {upd_col} DESC LIMIT 1",
                (int(key),),
            ).fetchone()
        return _row_to_guard_payload(row) if row is not None else None


def list_session_turn_guards(db_path: Path, session_id: str) -> dict[str, dict[str, Any]]:
    sid = (session_id or "").strip()
    if not sid:
        return {}
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_tutor_guard_tables(conn)
        has_msg = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
            ).fetchone()
            is not None
        )
        if has_msg:
            rows = conn.execute(
                """
                SELECT ref.*, m.content AS full_content
                FROM practice_turn_reference_solutions ref
                LEFT JOIN messages m ON m.id = ref.assistant_message_id
                WHERE ref.session_id = ?
                ORDER BY ref.created_at ASC
                """,
                (sid,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM practice_turn_reference_solutions
                WHERE session_id = ?
                ORDER BY created_at ASC
                """,
                (sid,),
            ).fetchall()
    by_key: dict[str, dict[str, Any]] = {}
    for r in rows:
        item = _row_to_guard_payload(r)
        by_key[item["turn_id"]] = item
        if item["assistant_message_id"] is not None:
            by_key[str(item["assistant_message_id"])] = item
    return by_key
