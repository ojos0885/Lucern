#!/usr/bin/env python3
"""Read-only exporter for the $0 static Lucern Playground bundle.

Reads AtlasRegistry, offline_tutor_store, html_templates (Kit v2 & geom_v1),
and unit banks to emit:
  - <out>/index.json
  - <out>/shards/<subject_id>.json

Supports:
  --out <dir>   Write bundle to <dir>
  --check       Validate all 14 flagship units (determinism, 0 XSS, 0 NaN/empty)
                and, if --out is also provided, verify on-disk files match.
"""

from __future__ import annotations

import argparse
import ast
import copy
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Mapping

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DT_SRC = _REPO_ROOT / "dt-src"
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas import (  # noqa: E402
    get_atlas_registry,
    html_templates,
    offline_tutor_store,
)
from deeptutor.learning.atlas._svg_sanitize import (  # noqa: E402
    audit_html_or_svg_fallback,
    sanitize_diagram_svg,
)
from deeptutor.services.practice.misconceptions import (  # noqa: E402
    MISCONCEPTION_TAXONOMY,
)

FLAGSHIP_UNITS: tuple[dict[str, str], ...] = (
    # 10 CN STEM subjects
    {
        "unit_id": "j_math.u01",
        "subject_id": "j_math",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Rational Numbers, Polynomials & Linear Equations",
    },
    {
        "unit_id": "j_phys.u01",
        "subject_id": "j_phys",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Mechanical Motion & Basic Measurement",
    },
    {
        "unit_id": "j_chem.u01",
        "subject_id": "j_chem",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Introduction to Chemistry & Lab Operations",
    },
    {
        "unit_id": "h_math.u02",
        "subject_id": "h_math",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Functions, Properties & Power Functions",
    },
    {
        "unit_id": "h_phys.u02",
        "subject_id": "h_phys",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Interactions & Concurrent Force Equilibrium",
    },
    {
        "unit_id": "h_chem.u01",
        "subject_id": "h_chem",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Substance Classification, Ionic & Redox Reactions",
    },
    {
        "unit_id": "h_bio.u03",
        "subject_id": "h_bio",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Cellular Respiration & Photosynthesis",
    },
    {
        "unit_id": "u_calc.u01",
        "subject_id": "u_calc",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Functions, Limits & Continuity",
    },
    {
        "unit_id": "u_linalg.u01",
        "subject_id": "u_linalg",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Determinants: Definition, Properties & Expansion",
    },
    {
        "unit_id": "u_prob.u01",
        "subject_id": "u_prob",
        "track": "cn",
        "license": "Lucern-Dual-License",
        "title_en": "Random Events, Conditional Probability & Bayes",
    },
    # 4 International Open-Core courses (Apache-2.0)
    {
        "unit_id": "intl_ap_calc_bc.u01",
        "subject_id": "intl_ap_calc_bc",
        "track": "intl",
        "license": "Apache-2.0",
        "title_en": "Limits and Continuity",
    },
    {
        "unit_id": "intl_ap_phys_c.u01",
        "subject_id": "intl_ap_phys_c",
        "track": "intl",
        "license": "Apache-2.0",
        "title_en": "Kinematics in 1D and 2D",
    },
    {
        "unit_id": "intl_mit_linalg.u01",
        "subject_id": "intl_mit_linalg",
        "track": "intl",
        "license": "Apache-2.0",
        "title_en": "Vectors, Dot Products & Linear Combinations",
    },
    {
        "unit_id": "intl_mit_prob.u01",
        "subject_id": "intl_mit_prob",
        "track": "intl",
        "license": "Apache-2.0",
        "title_en": "Probability Spaces & Counting",
    },
)

_TEXT_XSS_RE = re.compile(
    r"<script\b|<iframe\b|<foreignObject\b|\bon[a-z]+\s*=|javascript:|vbscript:|data:image/svg\+xml",
    re.IGNORECASE,
)
_SRCDOC_FORBIDDEN_RE = re.compile(
    r"allow-same-origin|<foreignObject\b|\beval\s*\(|\bnew\s+Function\b|javascript:|vbscript:|https?://",
    re.IGNORECASE,
)
_NON_FINITE_RE = re.compile(r"(?<![A-Za-z0-9_])(?:NaN|-?Infinity)(?![A-Za-z0-9_])")
_JS_UNDEFINED_RE = re.compile(r"(?:^\s*undefined\s*$|\{\s*undefined\s*\}|[=:]\s*undefined\b)")
_W3C_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_INTL_TEXT_ELEM_RE = re.compile(r"(<text\b[^>]*>)([\s\S]*?)(</text>)", re.IGNORECASE)
_INTL_TEXT_ARITH_RE = re.compile(
    r"(?<![A-Za-z0-9_.^])(\d+(?:\.\d+)?(?:\s*[+\-*/]\s*\d+(?:\.\d+)?)+)(?![A-Za-z0-9_.])"
)
_IDENT_BRACE_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_EXPR_BRACE_RE = re.compile(r"\{([A-Za-z0-9_+\-*/\s]+)\}")
_SVG_PATH_TAG_RE = re.compile(r"<path\b([^>]*?)(\s*/?)>", re.IGNORECASE)
_NAKED_LATEX_RE = re.compile(
    r"\\(?:lim|frac|quad|text|infty|to|implies|left|right|sin|cos|tan|Omega|sqrt|cdot|times|sum|int|approx|neq|le|ge|pm|alpha|beta|theta|pi|sigma|mu|lambda|det|begin|end)\b"
    r"|\\\{|\\\}|\b[A-Za-z0-9_]+\^\{?[A-Za-z0-9_+\-]+\}?"
)

_SAFE_MATH_FUNCS: dict[str, Any] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sqrt": math.sqrt,
    "log": math.log,
    "ln": math.log,
    "exp": math.exp,
    "abs": abs,
    "factorial": lambda x: math.factorial(int(round(x))),
    "comb": lambda n, k: math.comb(int(round(n)), int(round(k))),
    "binomial": lambda n, k: math.comb(int(round(n)), int(round(k))),
    "round": round,
    "min": min,
    "max": max,
}
_SAFE_MATH_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}


def _assert_clean_text(value: str, context: str) -> str:
    text = str(value or "")
    if _TEXT_XSS_RE.search(text):
        raise ValueError(f"XSS pattern detected in {context}")
    if _NON_FINITE_RE.search(text) or _JS_UNDEFINED_RE.search(text):
        raise ValueError(f"Non-finite token detected in {context}: {text[:80]!r}")
    return text


def _assert_clean_nested(obj: Any, context: str) -> None:
    if isinstance(obj, str):
        _assert_clean_text(obj, context)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_clean_nested(item, f"{context}[{idx}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_clean_text(str(k), f"{context}.key")
            _assert_clean_nested(v, f"{context}.{k}")


def _misconception_detail(code: str | None) -> dict[str, str]:
    clean = str(code or "").strip()
    if not clean:
        return {}
    entry = MISCONCEPTION_TAXONOMY.get(clean)
    if not isinstance(entry, Mapping):
        return {"code": clean, "tag_zh": clean, "tag_en": clean, "reason_zh": "", "reason_en": "", "bridge_zh": "", "bridge_en": ""}
    return {
        "code": clean,
        "tag_zh": str(entry.get("tag_zh") or clean),
        "tag_en": str(entry.get("tag_en") or clean),
        "reason_zh": str(entry.get("reason_zh") or ""),
        "reason_en": str(entry.get("reason_en") or ""),
        "bridge_zh": str(entry.get("bridge_zh") or ""),
        "bridge_en": str(entry.get("bridge_en") or ""),
    }


def _resolve_intl_params(param_spec: Mapping[str, Any] | None) -> dict[str, int | float]:
    resolved: dict[str, int | float] = {}
    if not isinstance(param_spec, Mapping):
        return resolved
    for raw_key, raw_spec in param_spec.items():
        key = str(raw_key or "").strip()
        if not key or not isinstance(raw_spec, Mapping):
            continue
        raw_excl = raw_spec.get("exclude")
        excl = set(raw_excl) if isinstance(raw_excl, (list, tuple, set)) else set()
        lo = raw_spec.get("min")
        hi = raw_spec.get("max")
        picked: int | float | None = None
        for cand in (hi, lo):
            if (
                isinstance(cand, (int, float))
                and not isinstance(cand, bool)
                and math.isfinite(float(cand))
                and cand not in excl
            ):
                picked = cand
                break
        if (
            picked is None
            and isinstance(lo, int)
            and isinstance(hi, int)
            and not isinstance(lo, bool)
            and not isinstance(hi, bool)
        ):
            for step in range(hi, lo - 1, -1):
                if step not in excl:
                    picked = step
                    break
        if picked is not None:
            resolved[key] = picked if isinstance(picked, int) else round(float(picked), 4)
    return resolved


def _substitute_intl_text(text: str, params: Mapping[str, Any]) -> str:
    if not text:
        return ""
    env = {str(k): float(v) for k, v in params.items()}

    def _replace_expr(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        if inner in params:
            return str(params[inner])
        if not re.search(r"[+\-*/]", inner):
            return m.group(0)
        idents = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", inner)
        if not idents or not all(name in params for name in idents):
            return m.group(0)
        try:
            val = _safe_eval_expr_ast(ast.parse(inner, mode="eval"), env)
        except Exception:
            return m.group(0)
        if abs(val - round(val)) < 1e-9:
            return str(int(round(val)))
        return f"{val:.4g}"

    step1 = _IDENT_BRACE_RE.sub(
        lambda m: str(params[m.group(1)]) if m.group(1) in params else m.group(0),
        str(text),
    )
    step2 = _EXPR_BRACE_RE.sub(_replace_expr, step1)
    return step2.replace("{{", "{").replace("}}", "}")


def _fix_svg_unclosed_path_fills(svg_text: str) -> str:
    def _patch_path(m: re.Match[str]) -> str:
        attrs, closing = m.group(1), m.group(2)
        if re.search(r"\bstroke\s*=", attrs, re.IGNORECASE) and not re.search(r"\bfill\s*=", attrs, re.IGNORECASE):
            return f'<path{attrs} fill="none"{closing}>'
        return m.group(0)

    return _SVG_PATH_TAG_RE.sub(_patch_path, svg_text)


def _wrap_naked_latex(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    if "$" in s or "\\(" in s or "\\[" in s:
        return s
    if _NAKED_LATEX_RE.search(s):
        return f"$${s}$$"
    return s


def _unescape_frame_markdown(raw: str) -> str:
    s = str(raw or "")
    if "{{" in s:
        s = s.replace("{{", "{").replace("}}", "}")
    return _wrap_naked_latex(s)


def _build_k04_squeeze_theorem_svg() -> str:
    """Deterministic warm-paper Squeeze Theorem SVG for intl_ap_calc_bc.u01.k04."""
    cx, cy = 180.0, 110.0
    sx, sy = 45.0, 48.0
    n_samples = 160
    pts: list[str] = []
    for i in range(n_samples):
        x = -3.0 + (6.0 * i) / (n_samples - 1)
        px = cx + x * sx
        y_val = 0.0 if abs(x) < 1e-9 else (x * x / 6.0) * math.sin(7.0 / x)
        py = cy - y_val * sy
        pts.append(f"{px:.1f},{py:.1f}")
    poly_points = " ".join(pts)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 220" role="img" '
        'aria-label="Illustration of the Squeeze Theorem for f(x) = x^2 sin(7/x) / 6 bounded by -x^2/6 and +x^2/6 as x approaches 0.">'
        '\n  <rect width="100%" height="100%" fill="#faf8f5" stroke="none"/>'
        '\n  <line x1="28" y1="110" x2="334" y2="110" stroke="#57534e" stroke-width="1.4"/>'
        '\n  <polygon points="340,110 331,106 331,114" fill="#57534e" stroke="none"/>'
        '\n  <line x1="180" y1="194" x2="180" y2="24" stroke="#57534e" stroke-width="1.4"/>'
        '\n  <polygon points="180,18 176,27 184,27" fill="#57534e" stroke="none"/>'
        '\n  <path d="M45,38 Q180,182 315,38" stroke="#2c6a9e" stroke-width="1.9" stroke-dasharray="5,3" fill="none"/>'
        '\n  <path d="M45,182 Q180,38 315,182" stroke="#a84b18" stroke-width="1.9" stroke-dasharray="5,3" fill="none"/>'
        f'\n  <polyline points="{poly_points}" stroke="#1e6f43" stroke-width="1.8" stroke-linejoin="round" fill="none"/>'
        '\n  <circle cx="180" cy="110" r="2.8" fill="#1e6f43" stroke="#faf8f5" stroke-width="1"/>'
        '\n  <text x="344" y="114" font-family="Arial, sans-serif" font-size="13" stroke="none" fill="#1c1917">x</text>'
        '\n  <text x="188" y="26" font-family="Arial, sans-serif" font-size="13" stroke="none" fill="#1c1917">y</text>'
        '\n  <text x="172" y="124" text-anchor="end" font-family="Arial, sans-serif" font-size="12" stroke="none" fill="#57534e">0</text>'
        '\n  <text x="350" y="28" text-anchor="end" font-family="Arial, sans-serif" font-size="13" stroke="none" fill="#2c6a9e">y = x^2 / 6</text>'
        '\n  <text x="350" y="196" text-anchor="end" font-family="Arial, sans-serif" font-size="13" stroke="none" fill="#a84b18">y = -x^2 / 6</text>'
        '\n  <text x="180" y="212" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" stroke="none" fill="#1e6f43">f(x) = x^2 sin(7/x) / 6</text>'
        '\n</svg>'
    )


def _patch_intl_whiteboard(kid: str, raw_wb: Mapping[str, Any]) -> dict[str, Any]:
    wb = copy.deepcopy(dict(raw_wb))
    ps = wb.setdefault("problem_spec", {})
    steps = list(ps.get("steps") or ())

    if kid == "intl_ap_calc_bc.u01.k01":
        # Make numerator divisible by (x - 2): x^2 - ax + (2a - 4) = (x - 2)(x - (a - 2))
        ps["param_spec"] = {"a": {"min": 2, "max": 7, "exclude": [0]}, "b": {"min": 10, "max": 10}}
        ps["stem_en"] = (
            "Consider the function $f(x) = \\frac{x^2 - {a}x + {b}}{x - 2}$. "
            "Determine the limit $\\lim_{{x \\to 2}} f(x)$ and the value of $f(2)$ if it exists."
        )
        ps["stem_zh"] = (
            "考虑函数 $f(x) = \\frac{x^2 - {a}x + {b}}{x - 2}$。"
            "确定极限 $\\lim_{{x \\to 2}} f(x)$ 以及 $f(2)$ 的值（若不存在请填 DNE）。"
        )
        if len(steps) >= 2:
            steps[0]["answer_expr"] = "4 - a"
            steps[0]["distractors"] = [
                {"expr": "a - 2", "misconception_code": "sign_error", "why_wrong_en": "Reversed the subtraction when evaluating $x - (a - 2)$ at $x = 2$.", "why_wrong_zh": "代入 $x=2$ 计算 $x-(a-2)$ 时符号相反。"},
                {"expr": "a + 2", "misconception_code": "sign_error", "why_wrong_en": "Incorrect sign in the simplified linear factor.", "why_wrong_zh": "约分后的线性因子符号有误。"},
                {"expr": "2 - a", "misconception_code": "conceptual_misstep", "why_wrong_en": "Dropped the constant $+2$ from $(x - 2)$.", "why_wrong_zh": "遗漏了 $(x-2)$ 中的常数 $+2$。"},
            ]
            steps[1]["prompt_en"] = "Determine the value of $f(2)$ (enter DNE if it does not exist)."
            steps[1]["prompt_zh"] = "确定 $f(2)$ 的值（若不存在请填 DNE）。"
            steps[1]["answer_expr"] = "DNE"
            steps[1]["answer_type_override"] = "symbolic"
            steps[1]["distractors"] = []
            steps[1]["hint_en"] = "Check the denominator of the original function $f(x)$ at $x = 2$: division by zero means $f(2)$ does not exist (DNE)."
            steps[1]["hint_zh"] = "检查原函数 $f(x)$ 在 $x = 2$ 处的分母：分母为 $0$ 故 $f(2)$ 不存在（填 DNE）。"
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace("f(x) = (x^2 - 5x + 3) / (x - 2)", "f(x) = (x^2 - 7x + 10) / (x - 2)")
            svg = svg.replace("lim f(x) = 1", "lim f(x) = -3")
            wb["diagram_svg"] = svg

    elif kid == "intl_ap_calc_bc.u01.k02":
        if len(steps) >= 2:
            steps[1]["prompt_en"] = "Evaluate the limit of $f(x)$ as $x$ approaches the vertical asymptote from the left (enter -inf or +inf)."
            steps[1]["prompt_zh"] = "计算 $x$ 从左侧接近铅直渐近线时 $f(x)$ 的极限（负无穷请填 -inf）。"
            steps[1]["answer_expr"] = "-inf"
            steps[1]["answer_type_override"] = "numeric"
            steps[1]["distractors"] = [
                {"expr": "+inf", "misconception_code": "sign_error", "why_wrong_en": "For $x < {b}$, $x - {b} < 0$, so $\\frac{{{a}}}{{x - {b}}} \\to -\\infty$, not $+\\infty$.", "why_wrong_zh": "当 $x < {b}$ 时 $x - {b} < 0$，故极限为 $-\\infty$。"},
                {"expr": "-a / b", "misconception_code": "conceptual_misstep", "why_wrong_en": "That is $f(0)$, not the one-sided limit at $x = {b}$.", "why_wrong_zh": "这是 $f(0)$，而非 $x = {b}$ 处的左极限。"},
                {"expr": "0", "misconception_code": "conceptual_misstep", "why_wrong_en": "$0$ is the horizontal asymptote as $x \\to \\pm\\infty$, not at $x = {b}$.", "why_wrong_zh": "$0$ 是水平渐近线，而非 $x = {b}$ 处的极限。"},
            ]
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace(
                '<path d="M142,34 C142,34 142,186 320,186" stroke="currentColor" stroke-width="2.1"/>',
                '<path d="M146,34 C150,95 200,106 320,108" stroke="#a84b18" stroke-width="2.1" fill="none"/>',
            )
            svg = svg.replace(
                '<path d="M138,34 C138,34 138,186 40,186" stroke="currentColor" stroke-width="2.1"/>',
                '<path d="M40,112 C95,114 130,125 134,186" stroke="#2c6a9e" stroke-width="2.1" fill="none"/>',
            )
            svg = svg.replace('<path d="M140,34 C140,34 140,186 320,186" stroke="#a84b18" stroke-width="2.1"/>', "")
            svg = svg.replace('<path d="M140,34 C140,34 140,186 40,186" stroke="#2c6a9e" stroke-width="2.1"/>', "")
            wb["diagram_svg"] = svg

    elif kid == "intl_ap_calc_bc.u01.k04":
        ps["stem_en"] = (
            "Consider the function $f(x) = \\frac{{x^2 \\sin({{a}}/x)}}{{{b}}}$ for $x \\neq 0$. "
            "Use the Squeeze Theorem to find the limit of $f(x)$ as $x$ approaches $0$."
        ).replace("{{a}}", "{a}").replace("{{b}}", "{b}")
        ps["stem_zh"] = (
            "考虑函数 $f(x) = \\frac{x^2 \\sin({a}/x)}{{b}}$（$x \\neq 0$）。"
            "使用夹逼定理求 $x$ 趋向于 $0$ 时 $f(x)$ 的极限。"
        )
        if len(steps) >= 2:
            steps[0]["prompt_en"] = "For $x \\neq 0$, find the upper bound of $\\sin({a}/x)$."
            steps[0]["prompt_zh"] = "当 $x \\neq 0$ 时，求 $\\sin({a}/x)$ 的上界。"
            steps[0]["answer_expr"] = "1"
            steps[1]["prompt_en"] = "Since $-\\frac{x^2}{{b}} \\leq f(x) \\leq \\frac{x^2}{{b}}$, use the Squeeze Theorem to find $\\lim_{{x \\to 0}} f(x)$."
            steps[1]["prompt_zh"] = "由 $-\\frac{x^2}{{b}} \\leq f(x) \\leq \\frac{x^2}{{b}}$，用夹逼定理求 $\\lim_{{x \\to 0}} f(x)$。"
            steps[1]["answer_expr"] = "0"
            steps[1]["hint_en"] = "Both $-x^2/{b}$ and $x^2/{b}$ approach $0$ as $x \\to 0$."
            steps[1]["hint_zh"] = "当 $x \\to 0$ 时，$-x^2/{b}$ 与 $x^2/{b}$ 均趋近于 $0$。"
        wb["diagram_svg"] = _build_k04_squeeze_theorem_svg()
        patched_frames = []
        for fr in wb.get("frames") or ():
            if not isinstance(fr, Mapping):
                continue
            fr_copy = dict(fr)
            bm = str(fr_copy.get("board_markdown_en") or "")
            bm = bm.replace(r"g(x) = x \sin(\frac{1}{x})", r"g(x) = x^2 \sin(\frac{1}{x})")
            fr_copy["board_markdown_en"] = bm
            sn = str(fr_copy.get("spoken_narration_en") or "")
            sn = sn.replace("x times sine of one over x", "x squared times sine of one over x")
            fr_copy["spoken_narration_en"] = sn
            patched_frames.append(fr_copy)
        wb["frames"] = patched_frames

    elif kid == "intl_ap_calc_bc.u01.k05":
        ps["stem_en"] = (
            "Consider the continuous function $f(x) = {a}x^3 - {b}x + 1$ on the interval $[-2, 0]$. "
            "Use the Intermediate Value Theorem to show that $f(x)$ has at least one root in this interval. Then, find the value of $f(1)$."
        )
        ps["stem_zh"] = (
            "考虑连续函数 $f(x) = {a}x^3 - {b}x + 1$ 在区间 $[-2, 0]$ 上。"
            "使用介值定理证明 $f(x)$ 在该区间内至少有一个根，然后求 $f(1)$ 的值。"
        )
        if len(steps) >= 1:
            steps[0]["prompt_en"] = "Evaluate $f(0)$ (note $f(-2) = -8({a}) + 2({b}) + 1 < 0$) to show that $f(x)$ changes sign over $[-2, 0]$."
            steps[0]["prompt_zh"] = "计算 $f(0)$（注意 $f(-2) = -8({a}) + 2({b}) + 1 < 0$）以证明 $f(x)$ 在 $[-2, 0]$ 上变号。"
            steps[0]["hint_en"] = "Recall $f(0) = 1 > 0$, which has opposite sign to $f(-2) < 0$."
            steps[0]["hint_zh"] = "代入 $x=0$ 得 $f(0) = 1 > 0$，与 $f(-2) < 0$ 异号。"
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace("[0, 2]", "[-2, 0]")
            wb["diagram_svg"] = svg

    elif kid == "intl_ap_calc_bc.u01.k06":
        ps["stem_en"] = (
            "Consider the piecewise function $f(x) = \\begin{{cases}} a x^2 + {b}, & x \\leq 2 \\\\ 3x + 4, & x > 2 \\end{{cases}}$. "
            "Determine the value of $a$ that makes $f(x)$ continuous at $x = 2$."
        )
        ps["stem_zh"] = (
            "考虑分段函数 $f(x) = \\begin{{cases}} a x^2 + {b}, & x \\leq 2 \\\\ 3x + 4, & x > 2 \\end{{cases}}$。"
            "确定使 $f(x)$ 在 $x = 2$ 处连续的 $a$ 值。"
        )
        if len(steps) >= 2:
            steps[0]["prompt_en"] = "Find the right-hand limit $\\lim_{{x \\to 2^+}} f(x)$ using the second piece of the function."
            steps[0]["prompt_zh"] = "利用函数的第二段求右极限 $\\lim_{{x \\to 2^+}} f(x)$。"
            steps[0]["answer_expr"] = "3*2 + 4"
            steps[0]["distractors"] = [
                {"expr": "3*2 - 4", "misconception_code": "sign_error", "why_wrong_en": "Subtracted $4$ instead of adding $4$.", "why_wrong_zh": "错误地减去而非加上 $4$。"},
                {"expr": "2*2 + 4", "misconception_code": "conceptual_misstep", "why_wrong_en": "Used coefficient $2$ instead of $3$.", "why_wrong_zh": "错误使用了系数 $2$ 而非 $3$。"},
                {"expr": "3*2 + b", "misconception_code": "conceptual_misstep", "why_wrong_en": "Mixed constants from the two pieces.", "why_wrong_zh": "混淆了两段函数的常数项。"},
            ]
            steps[0]["hint_en"] = "Substitute $x = 2$ into $3x + 4$."
            steps[0]["hint_zh"] = "将 $x = 2$ 代入 $3x + 4$。"
            steps[1]["prompt_en"] = "Set $f(2) = 4a + {b}$ equal to $\\lim_{{x \\to 2^+}} f(x)$ and solve for $a$."
            steps[1]["prompt_zh"] = "令 $f(2) = 4a + {b}$ 等于 $\\lim_{{x \\to 2^+}} f(x)$，解出 $a$。"
            steps[1]["answer_expr"] = "(3*2 + 4 - b) / 4"

    elif kid == "intl_ap_phys_c.u01.k01":
        if len(steps) >= 2:
            steps[0]["answer_expr"] = "12*a + 4*b + 4"
            steps[0]["distractors"] = [
                {"expr": "12*a + 4*b", "misconception_code": "conceptual_misstep", "why_wrong_en": "Forgot the $+4$ from differentiating $4t$.", "why_wrong_zh": "对 $4t$ 求导时遗漏了常数 $+4$。"},
                {"expr": "6*a + 4*b + 4", "misconception_code": "conceptual_misstep", "why_wrong_en": "Used $3a t$ instead of $3a t^2$ at $t=2$.", "why_wrong_zh": "求导时误将 $3at^2$ 算成 $3at$。"},
                {"expr": "3*a + 2*b + 4", "misconception_code": "conceptual_misstep", "why_wrong_en": "Evaluated at $t=1$ instead of $t=2$.", "why_wrong_zh": "代入了 $t=1$ 而非 $t=2$。"},
            ]
            steps[1]["answer_expr"] = "12*a + 2*b"
            steps[1]["distractors"] = [
                {"expr": "12*a + 2*b + 4", "misconception_code": "conceptual_misstep", "why_wrong_en": "Included the derivative of $4t$ in acceleration, which vanishes on the second derivative.", "why_wrong_zh": "加速度是二阶导数，$4t$ 的二阶导数为 $0$。"},
                {"expr": "6*a + 4*b", "misconception_code": "conceptual_misstep", "why_wrong_en": "Swapped the factors on $a$ and $b$ in $a(t) = 6at + 2b$.", "why_wrong_zh": "二阶导数 $6at + 2b$ 代入 $t=2$ 系数有误。"},
                {"expr": "3*a + 2*b", "misconception_code": "conceptual_misstep", "why_wrong_en": "Used incorrect coefficients for $s''(2)$.", "why_wrong_zh": "二阶导数系数有误。"},
            ]
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace('<text x="280" y="164" stroke="none">32</text>', '<text x="295" y="164" text-anchor="end" stroke="none">v(2)=112</text>')
            svg = svg.replace('<text x="280" y="134" stroke="none">40</text>', '<text x="295" y="134" text-anchor="end" stroke="none">a(2)=96</text>')
            wb["diagram_svg"] = svg

    elif kid == "intl_ap_phys_c.u01.k02":
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace("at time t = 3 seconds", "at time t = 5 seconds")
            svg = svg.replace('<text x="340" y="180" font-size="14" stroke="none">t = 3 s</text>', '<text x="352" y="180" text-anchor="end" font-size="14" stroke="none">t = 5 s</text>')
            svg = svg.replace('<text x="340" y="100" font-size="14" stroke="none">v(t)</text>', '<text x="352" y="100" text-anchor="end" font-size="14" stroke="none">v(t)</text>')
            svg = svg.replace(">1.5<", ">2.5<").replace(">3<", ">5<")
            svg = svg.replace(">24 m/s<", ">110 m/s<").replace(">54 m<", ">212.5 m<")
            wb["diagram_svg"] = svg

    elif kid == "intl_ap_phys_c.u01.k07":
        # v = 2x at x = 5 => v = 10 m/s
        ps["param_spec"] = {"v": {"min": 10, "max": 10}, "x": {"min": 5, "max": 5}}

    elif kid == "intl_ap_phys_c.u01.k08":
        # Ensure v^2 / r == a (6^2 / 4 = 9) and keep SVG labels aligned
        ps["param_spec"] = {
            "r": {"min": 4, "max": 4},
            "theta": {"min": 0.5, "max": 0.5},
            "v": {"min": 6, "max": 6},
            "a": {"min": 9, "max": 9},
        }
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace(">v = 4 m/s<", ">v = 6 m/s<").replace(">a = 5 m/s²<", ">a = 9 m/s²<")
            wb["diagram_svg"] = svg

    elif kid == "intl_mit_linalg.u01.k02":
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace("u = [6, 1], v = [1, 2]", "u = [{a}, 1], v = [1, {b}]")
            svg = svg.replace("u · v = 6*1 + 1*2 = 8", "u · v = 13")
            wb["diagram_svg"] = svg

    elif kid == "intl_mit_linalg.u01.k03":
        if len(steps) >= 2:
            steps[1]["answer_expr"] = "a**2 - b**2"
            steps[1]["distractors"] = [
                {"expr": "a * (a - b) - b * b", "misconception_code": "conceptual_misstep", "why_wrong_en": "Row replacement preserves the determinant; subtracting rows does not alter $\\det(A) = a^2 - b^2$.", "why_wrong_zh": "倍加行变换不改变行列式，结果仍为 $a^2 - b^2$。"},
                {"expr": "a**2 + b**2", "misconception_code": "sign_error", "why_wrong_en": "Added instead of subtracting the off-diagonal product.", "why_wrong_zh": "副对角线乘积应相减而非相加。"},
                {"expr": "a * (a + b) - b**2", "misconception_code": "conceptual_misstep", "why_wrong_en": "Incorrect diagonal entry after row replacement.", "why_wrong_zh": "消元后对角元计算有误。"},
            ]

    elif kid == "intl_mit_linalg.u01.k04":
        if len(steps) >= 1:
            steps[0]["prompt_en"] = "Apply the elimination matrix $E$ to eliminate the $(2,1)$ entry of $A$. What is the $(2,2)$ pivot entry of the resulting upper triangular matrix $U$?"
            steps[0]["prompt_zh"] = "用消元矩阵 $E$ 消去 $A$ 的 $(2,1)$ 元后，所得上三角矩阵 $U$ 的 $(2,2)$ 主元值是多少？"

    elif kid == "intl_mit_linalg.u01.k05":
        if len(steps) >= 2:
            steps[1]["answer_expr"] = "(a*b - 1)**2"
            steps[1]["distractors"] = [
                {"expr": "a*b*(a*b - 1) - 1", "misconception_code": "conceptual_misstep", "why_wrong_en": "By $\\det(AB) = \\det(A)\\det(B) = (ab - 1)^2$.", "why_wrong_zh": "应由 $\\det(AB)=\\det(A)\\det(B)=(ab-1)^2$ 计算。"},
                {"expr": "a*b*(a*b + 1) - 1", "misconception_code": "sign_error", "why_wrong_en": "Incorrect determinant product formula.", "why_wrong_zh": "行列式乘积公式符号有误。"},
                {"expr": "(a*b + 1)**2", "misconception_code": "sign_error", "why_wrong_en": "Added $1$ instead of subtracting $1$ in $\\det(A) = ab - 1$.", "why_wrong_zh": "$\\det(A)=ab-1$ 中误加为 $+1$。"},
            ]

    elif kid == "intl_mit_linalg.u01.k07":
        if len(steps) >= 2:
            steps[1]["answer_expr"] = "a**2 - b**2"
            steps[1]["distractors"] = [
                {"expr": "a", "misconception_code": "conceptual_misstep", "why_wrong_en": "That is only the first pivot $U_{11}$; $\\det(U) = \\det(A) = a^2 - b^2$ because $\\det(L) = 1$.", "why_wrong_zh": "$a$ 只是第一个主元 $U_{11}$；因 $\\det(L)=1$，故 $\\det(U)=\\det(A)=a^2-b^2$。"},
                {"expr": "b", "misconception_code": "conceptual_misstep", "why_wrong_en": "$b$ is an off-diagonal entry of $A$, not $\\det(U)$.", "why_wrong_zh": "$b$ 是非对角元素，并非 $\\det(U)$。"},
                {"expr": "a - b", "misconception_code": "conceptual_misstep", "why_wrong_en": "Missing factor $(a + b)$ in $\\det(U) = a^2 - b^2$.", "why_wrong_zh": "遗漏了因子 $(a+b)$。"},
            ]

    elif kid == "intl_mit_prob.u01.k01":
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace("n=4 distinct outcomes", "n={n} distinct outcomes")
            svg = svg.replace("k=3 specific outcomes", "k={k} specific outcomes")
            svg = svg.replace(">n=4, k=3<", ">n={n}, k={k}<")
            wb["diagram_svg"] = svg

    elif kid == "intl_mit_prob.u01.k02":
        ps["stem_en"] = (
            "In a survey, {a} people like apples, {b} people like bananas, and {c} people like cherries. "
            "If {a + b + c - 4} people were surveyed in total, every person likes at least one of these fruits, "
            "and 1 person likes all three, find the number of people who like exactly two types of fruits."
        )
        ps["stem_zh"] = (
            "一项调查中，有 {a} 人喜欢苹果，{b} 人喜欢香蕉，{c} 人喜欢樱桃。"
            "若共调查了 {a + b + c - 4} 人，每人都至少喜欢一种水果，且有 1 人同时喜欢三种水果，求恰好喜欢两种水果的人数。"
        )
        if len(steps) >= 2:
            steps[0]["answer_expr"] = "a + b + c - 4"
            steps[0]["distractors"] = [
                {"expr": "a + b + c", "misconception_code": "conceptual_misstep", "why_wrong_en": "That sums individual counts with overlap instead of the surveyed total.", "why_wrong_zh": "这是未去重的喜欢人数之和，并非被调查总人数。"},
                {"expr": "a + b - c", "misconception_code": "conceptual_misstep", "why_wrong_en": "Incorrectly subtracted cherry lovers.", "why_wrong_zh": "错误地减去了喜欢樱桃的人数。"},
                {"expr": "a * b + c", "misconception_code": "conceptual_misstep", "why_wrong_en": "Multiplied instead of summing.", "why_wrong_zh": "错误地使用了乘法。"},
            ]
            steps[1]["answer_expr"] = "(a + b + c) - (a + b + c - 4) - 2"
            steps[1]["hint_en"] = "Use $|A\\cup B\\cup C| = |A|+|B|+|C| - (\\text{exactly two}) - 2|A\\cap B\\cap C|$."
            steps[1]["hint_zh"] = "利用 $|A\\cup B\\cup C| = |A|+|B|+|C| - (\\text{恰好两种}) - 2|A\\cap B\\cap C|$。"

    elif kid == "intl_mit_prob.u01.k03":
        # Make n divisible by k = 4
        ps["param_spec"] = {"n": {"min": 12, "max": 12}, "k": {"min": 4, "max": 4}}

    elif kid == "intl_mit_prob.u01.k06":
        # Ensure n <= k (no Pigeonhole collapse) and exact birthday-problem formula
        ps["param_spec"] = {"n": {"min": 4, "max": 4}, "k": {"min": 6, "max": 6}}
        if len(steps) >= 2:
            steps[0]["answer_expr"] = "factorial(k) / (factorial(k - n) * k**n)"
            steps[0]["distractors"] = [
                {"expr": "1 - factorial(k) / (factorial(k - n) * k**n)", "misconception_code": "conceptual_misstep", "why_wrong_en": "That is the probability that at least two share a birthday.", "why_wrong_zh": "这是至少两人生日相同的概率。"},
                {"expr": "(1 - 1/k)**n", "misconception_code": "conceptual_misstep", "why_wrong_en": "Assumes independence against a fixed single day rather than sequential distinct choices.", "why_wrong_zh": "误将条件概率当作独立同分布幂次。"},
                {"expr": "(1 - 1/k)**(n*(n-1)/2)", "misconception_code": "conceptual_misstep", "why_wrong_en": "Pairwise approximation is not exact here; use $\\frac{k!}{(k-n)!k^n}$.", "why_wrong_zh": "成对近似非精确值，应使用精确排列公式 $\\frac{k!}{(k-n)!k^n}$。"},
            ]
            steps[1]["answer_expr"] = "1 - factorial(k) / (factorial(k - n) * k**n)"
            steps[1]["distractors"] = [
                {"expr": "factorial(k) / (factorial(k - n) * k**n)", "misconception_code": "conceptual_misstep", "why_wrong_en": "That is the probability that all {n} birthdays are distinct.", "why_wrong_zh": "这是所有人生日均不同的概率。"},
                {"expr": "1 - (1 - 1/k)**n", "misconception_code": "conceptual_misstep", "why_wrong_en": "Incorrect complement of independent approximation.", "why_wrong_zh": "补集公式有误。"},
                {"expr": "1 - (1 - 1/k)**(n*(n-1)/2)", "misconception_code": "conceptual_misstep", "why_wrong_en": "Uses pairwise approximation instead of exact $1 - \\frac{k!}{(k-n)!k^n}$.", "why_wrong_zh": "使用了近似而非精确公式。"},
            ]

    elif kid == "intl_mit_prob.u01.k07":
        svg = str(wb.get("diagram_svg") or "")
        if svg:
            svg = svg.replace('<text x="325" y="210" font-size="14" stroke="none" fill="#2c6a9e">a km</text>', '<text x="352" y="210" text-anchor="end" font-size="14" stroke="none" fill="#2c6a9e">{a} km</text>')
            svg = svg.replace(">b km<", ">{b} km<")
            wb["diagram_svg"] = svg

    ps["steps"] = steps
    return wb


def _safe_eval_expr_ast(node: ast.AST, env: Mapping[str, float], depth: int = 0) -> float:
    if depth > 20:
        raise ValueError("AST depth exceeded")
    if isinstance(node, ast.Expression):
        return _safe_eval_expr_ast(node.body, env, depth + 1)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        val = float(node.value)
        if not math.isfinite(val):
            raise ValueError("Non-finite constant")
        return val
    if isinstance(node, ast.Name):
        if node.id in env:
            return float(env[node.id])
        if node.id in _SAFE_MATH_CONSTS:
            return _SAFE_MATH_CONSTS[node.id]
        raise ValueError(f"Unknown symbol: {node.id}")
    if isinstance(node, ast.UnaryOp):
        operand = _safe_eval_expr_ast(node.operand, env, depth + 1)
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise ValueError("Unsupported unary op")
    if isinstance(node, ast.BinOp):
        left = _safe_eval_expr_ast(node.left, env, depth + 1)
        right = _safe_eval_expr_ast(node.right, env, depth + 1)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if abs(right) < 1e-12:
                raise ValueError("Division by zero")
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            if abs(right) < 1e-12:
                raise ValueError("Floor division by zero")
            return float(int(left) // int(right))
        if isinstance(node.op, ast.Pow):
            return left ** right
        raise ValueError("Unsupported binary op")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn_name = node.func.id
        if fn_name == "integrate" and len(node.args) == 2 and isinstance(node.args[1], ast.Tuple):
            tup = node.args[1].elts
            if len(tup) == 3 and isinstance(tup[0], ast.Name):
                var_name = tup[0].id
                lo = _safe_eval_expr_ast(tup[1], env, depth + 1)
                hi = _safe_eval_expr_ast(tup[2], env, depth + 1)
                n_steps = 128
                h = (hi - lo) / n_steps
                total = 0.0
                for i in range(n_steps + 1):
                    x = lo + i * h
                    local_env = dict(env)
                    local_env[var_name] = x
                    w = 1.0 if (i == 0 or i == n_steps) else (4.0 if i % 2 == 1 else 2.0)
                    total += w * _safe_eval_expr_ast(node.args[0], local_env, depth + 1)
                return total * h / 3.0
        fn = _SAFE_MATH_FUNCS.get(fn_name)
        if fn is None:
            raise ValueError(f"Unsupported function: {fn_name}")
        args = [_safe_eval_expr_ast(a, env, depth + 1) for a in node.args]
        val = float(fn(*args))
        if not math.isfinite(val):
            raise ValueError("Non-finite function result")
        return val
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


def _eval_intl_expr(raw_expr: str, params: Mapping[str, Any]) -> tuple[float | None, str]:
    expr = _substitute_intl_text(str(raw_expr or "").strip(), params)
    if not expr:
        return None, ""
    env = {str(k): float(v) for k, v in params.items()}
    try:
        tree = ast.parse(expr, mode="eval")
        val = _safe_eval_expr_ast(tree, env)
    except Exception:
        return None, expr
    if abs(val - round(val)) < 1e-9:
        return val, str(int(round(val)))
    # Check for clean small fraction
    frac = Fraction(val).limit_denominator(24)
    if abs(float(frac) - val) < 1e-9 and frac.denominator > 1:
        return val, f"{frac.numerator}/{frac.denominator}"
    return val, f"{val:.4g}"


def _instantiate_intl_svg(raw_svg: str, param_spec: Mapping[str, Any] | None) -> str:
    if not raw_svg:
        return ""
    params = _resolve_intl_params(param_spec)
    env = {str(k): float(v) for k, v in params.items()}
    prepared = str(raw_svg)

    def _replace_param_brace(m: re.Match[str]) -> str:
        inner = re.sub(r"\bparam\.", "", m.group(1)).strip()
        try:
            val = _safe_eval_expr_ast(ast.parse(inner, mode="eval"), env)
            if abs(val - round(val)) < 1e-9:
                return str(int(round(val)))
            return f"{val:.4g}"
        except Exception:
            return m.group(0)

    prepared = re.sub(r"\{param\.([^}]+)\}", _replace_param_brace, prepared)
    for key in params:
        prepared = re.sub(rf"(?<=\d)\{{{re.escape(key)}\}}", f"*{{{key}}}", prepared)
    try:
        rendered = offline_tutor_store.instantiate_diagram_v2_svg(prepared, params=params or None)
    except ValueError:
        return ""
    if not rendered:
        return ""

    def _eval_svg_coord_attr(m: re.Match[str]) -> str:
        attr_name, quote, expr_str = m.group(1), m.group(2), m.group(3)
        if not re.search(r"\b(?:cos|sin|tan|sqrt)\s*\(", expr_str):
            return m.group(0)
        try:
            val = _safe_eval_expr_ast(ast.parse(expr_str.strip(), mode="eval"), env)
            num_s = str(int(round(val))) if abs(val - round(val)) < 1e-9 else f"{val:.2f}"
            return f"{attr_name}={quote}{num_s}{quote}"
        except Exception:
            return m.group(0)

    rendered = re.sub(
        r'\b(x1|y1|x2|y2|cx|cy|x|y|r|width|height)\s*=\s*(["\'])([^"\']+)\2',
        _eval_svg_coord_attr,
        rendered,
    )

    def _eval_text(m: re.Match[str]) -> str:
        def _rep(am: re.Match[str]) -> str:
            try:
                val = _safe_eval_expr_ast(ast.parse(am.group(1).strip(), mode="eval"), {})
                if abs(val - round(val)) < 1e-9:
                    return str(int(round(val)))
                return f"{val:.4g}"
            except Exception:
                return am.group(0)

        return f"{m.group(1)}{_INTL_TEXT_ARITH_RE.sub(_rep, m.group(2))}{m.group(3)}"

    rendered = _INTL_TEXT_ELEM_RE.sub(_eval_text, rendered)
    rendered = _fix_svg_unclosed_path_fills(rendered)
    return sanitize_diagram_svg(rendered)


def _format_cn_feynman(raw_card: Mapping[str, Any] | None, kc_name_zh: str) -> dict[str, Any]:
    card = dict(raw_card or {})
    pitfalls: list[str] = []
    for p in card.get("top3_pitfalls_zh") or ():
        if isinstance(p, Mapping):
            tip = str(p.get("tip_zh") or "").strip()
            if tip:
                pitfalls.append(tip)
        elif isinstance(p, str) and p.strip():
            pitfalls.append(p.strip())
    return {
        "intuition_zh": str(card.get("intuition_30s_zh") or f"掌握「{kc_name_zh}」的核心条件与边界。").strip(),
        "intuition_en": str(card.get("intuition_30s_en") or "").strip(),
        "why_invent_zh": str(card.get("why_invent_zh") or "").strip(),
        "boundary_zh": str(card.get("boundary_counterexample_zh") or "").strip(),
        "pitfalls_zh": pitfalls,
    }


def _format_cn_followup_tree(raw_tree: Mapping[str, Any] | None) -> list[dict[str, str]]:
    tree = dict(raw_tree or {})
    items: list[dict[str, str]] = []
    for sb in (tree.get("step_branches") or ())[:4]:
        if not isinstance(sb, Mapping):
            continue
        step_id = str(sb.get("step_id") or "s1").strip()
        why = str(sb.get("why_this_step_zh") or "").strip()
        analogy = str(sb.get("everyday_analogy_zh") or "").strip()
        if why:
            items.append({
                "branch_type": f"why_step_{step_id}",
                "question_zh": f"为什么步骤 {step_id} 要这样做？",
                "question_en": f"Why take step {step_id} this way?",
                "answer_zh": why,
                "answer_en": "",
            })
        if analogy:
            items.append({
                "branch_type": f"analogy_{step_id}",
                "question_zh": f"换个生活类比理解（{step_id}）",
                "question_en": f"Everyday analogy ({step_id})",
                "answer_zh": analogy,
                "answer_en": "",
            })
    for mb in (tree.get("misconception_socratic_branches") or ())[:3]:
        if not isinstance(mb, Mapping):
            continue
        code = str(mb.get("code") or "").strip()
        socratic = str(mb.get("socratic_zh") or "").strip()
        if socratic:
            detail = _misconception_detail(code)
            items.append({
                "branch_type": f"misconception_{code}" if code else "misconception",
                "question_zh": f"易错排查：{detail.get('tag_zh') or code}",
                "question_en": f"Pitfall check: {detail.get('tag_en') or code}",
                "answer_zh": socratic,
                "answer_en": "",
            })
    return items


def _render_cn_srcdoc(kc: Any) -> tuple[str, str]:
    vb = kc.visualizer_binding or {}
    tid = str(vb.get("template_id") or "").strip()
    scid = str(vb.get("scene_id") or "").strip()
    params = dict(vb.get("default_params") or {})
    rendered = ""
    template_id = ""
    if tid and tid in html_templates.TEMPLATE_BUILDERS:
        rendered = html_templates.render_visualizer_template(tid, params, kc_id=kc.atlas_kc_id, lang="zh")
        template_id = tid
    elif scid and html_templates.has_geom_scene(scid):
        rendered = html_templates.render_geom_scene_by_id(scid, params, kc_id=kc.atlas_kc_id, lang="zh")
        template_id = scid
    if not rendered:
        return "", ""
    rep = audit_html_or_svg_fallback("html", rendered)
    if not rep.ok:
        raise ValueError(f"Kit v2 HTML audit failed for {kc.atlas_kc_id}: {rep.error}")
    url_probe = _W3C_XMLNS_RE.sub("", rendered)
    if _SRCDOC_FORBIDDEN_RE.search(url_probe):
        raise ValueError(f"Forbidden token in srcdoc for {kc.atlas_kc_id}")
    return rendered, template_id


def _normalize_step_options(raw_options: Any, expected: str) -> tuple[dict[str, str], str]:
    if isinstance(raw_options, Mapping):
        opts = {str(k): str(v) for k, v in raw_options.items()}
        return opts, expected
    if isinstance(raw_options, list) and raw_options:
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        opts: dict[str, str] = {}
        mapped_expected = expected
        for idx, val in enumerate(raw_options):
            key = letters[idx] if idx < len(letters) else f"O{idx + 1}"
            text = str(val)
            opts[key] = text
            if text.strip() == expected.strip():
                mapped_expected = key
        return opts, mapped_expected
    return {}, expected


def _export_cn_unit(reg: Any, spec_meta: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    unit_id = spec_meta["unit_id"]
    subject_id = spec_meta["subject_id"]
    plan = reg.get_v2_plan(subject_id)
    subj_spec = reg.get_subject(subject_id)
    unit_obj = next((u for u in (plan.units if plan else ()) if u.unit_id == unit_id), None)
    title_zh = str(unit_obj.name_zh if unit_obj is not None else unit_id)
    title_en = spec_meta["title_en"]

    kcs = [k for k in reg.iter_subject_kcs(subject_id) if k.unit_id == unit_id]
    if not kcs:
        raise ValueError(f"No KCs found for flagship unit {unit_id}")

    exported_kcs: list[dict[str, Any]] = []
    template_ids: list[str] = []
    seen_tids: set[str] = set()

    for kc in kcs:
        bank_spec = reg.get_sub_kc_bank_spec(kc.atlas_kc_id, seed=42)
        if bank_spec is None or not str(bank_spec.stem_zh or "").strip() or not bank_spec.steps:
            raise ValueError(f"Empty/missing bank spec for {kc.atlas_kc_id}")

        srcdoc, tpl_id = _render_cn_srcdoc(kc)
        if tpl_id and tpl_id not in seen_tids:
            seen_tids.add(tpl_id)
            template_ids.append(tpl_id)

        diag_rec = offline_tutor_store.get_diagram_v2(kc.atlas_kc_id)
        raw_cn_svg = str(diag_rec.get("rendered_svg") or "") if diag_rec else ""
        diagram_svg = sanitize_diagram_svg(_fix_svg_unclosed_path_fills(raw_cn_svg)) if raw_cn_svg else ""

        feynman_card = _format_cn_feynman(offline_tutor_store.get_feynman_card(kc.atlas_kc_id), kc.name_zh)
        followup_tree = _format_cn_followup_tree(offline_tutor_store.get_tutor_tree(kc.atlas_kc_id))

        steps_out: list[dict[str, Any]] = []
        for st in bank_spec.steps:
            expected = str(st.expected_answer or "").strip()
            prompt_zh = str(st.prompt_zh or "").strip()
            if not prompt_zh or not expected:
                raise ValueError(f"Empty step prompt/answer in {kc.atlas_kc_id}.{st.step_id}")

            raw_misc_map = st.distractor_misconceptions if isinstance(st.distractor_misconceptions, Mapping) else {}
            misc_feedback: dict[str, dict[str, str]] = {}
            for opt_key, mcode in raw_misc_map.items():
                misc_feedback[str(opt_key)] = _misconception_detail(mcode)

            hints_out: list[dict[str, Any]] = []
            for h in st.hints or ():
                hints_out.append({
                    "level": int(h.level),
                    "kind": str(h.kind),
                    "prompt_zh": str(h.prompt_zh or ""),
                    "prompt_en": str(h.prompt_en or ""),
                    "sub_expected": str(h.sub_expected or ""),
                    "sub_options": list(h.sub_options or ()),
                })

            norm_options, norm_expected = _normalize_step_options(st.options, expected)

            steps_out.append({
                "step_id": str(st.step_id),
                "step_index": int(st.step_index),
                "prompt_zh": prompt_zh,
                "prompt_en": str(st.prompt_en or ""),
                "action_zh": str(st.action_zh or ""),
                "why_zh": str(st.why_zh or ""),
                "answer_type": str(st.answer_type or ("choice" if norm_options else "numeric")),
                "expected_answer": norm_expected,
                "options": norm_options,
                "unit_suffix": str(st.unit_suffix or ""),
                "distractor_misconceptions": {str(k): str(v) for k, v in raw_misc_map.items()},
                "misconception_feedback": misc_feedback,
                "hints": hints_out,
            })

        kc_entry = {
            "kc_id": kc.atlas_kc_id,
            "title_zh": kc.name_zh,
            "title_en": kc.name_zh,
            "difficulty_tier": int(kc.difficulty_tier),
            "est_minutes": int(kc.est_minutes),
            "template_id": tpl_id,
            "srcdoc": srcdoc,
            "diagram_svg": diagram_svg,
            "stem_zh": str(bank_spec.stem_zh),
            "stem_en": str(bank_spec.stem_en or ""),
            "final_answer": str(bank_spec.final_answer or steps_out[-1]["expected_answer"]),
            "steps": steps_out,
            "feynman_card": feynman_card,
            "followup_tree": followup_tree,
        }
        _assert_clean_nested(
            {k: v for k, v in kc_entry.items() if k not in {"srcdoc", "diagram_svg"}},
            f"cn:{kc.atlas_kc_id}",
        )
        exported_kcs.append(kc_entry)

    index_entry = {
        "unit_id": unit_id,
        "subject_id": subject_id,
        "track": "cn",
        "license": spec_meta["license"],
        "subject_zh": subj_spec.name_zh,
        "subject_en": subj_spec.name_en,
        "title_zh": title_zh,
        "title_en": title_en,
        "shard_path": f"shards/{subject_id}.json",
        "kc_count": len(exported_kcs),
        "template_ids": template_ids,
        "has_kit_v2": any(bool(x["srcdoc"]) for x in exported_kcs),
        "has_diagram_svg": any(bool(x["diagram_svg"]) for x in exported_kcs),
    }
    shard_payload = {
        "schema_version": "lucern.playground_shard.v1",
        "unit_id": unit_id,
        "subject_id": subject_id,
        "track": "cn",
        "license": spec_meta["license"],
        "subject_zh": subj_spec.name_zh,
        "subject_en": subj_spec.name_en,
        "title_zh": title_zh,
        "title_en": title_en,
        "kcs": exported_kcs,
    }
    return index_entry, shard_payload


def _export_intl_unit(spec_meta: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    unit_id = spec_meta["unit_id"]
    course_id = spec_meta["subject_id"]
    kcs_meta = [
        k
        for k in offline_tutor_store.get_international_kcs(course_id)
        if k.get("unit_id") == unit_id or str(k.get("kc_id") or "").startswith(unit_id + ".")
    ]
    if not kcs_meta:
        raise ValueError(f"No KCs found for international flagship unit {unit_id}")

    exported_kcs: list[dict[str, Any]] = []
    course_en = course_id
    course_zh = course_id
    title_zh = spec_meta["title_en"]
    title_en = spec_meta["title_en"]

    for item in kcs_meta:
        kid = str(item["kc_id"])
        raw_wb = offline_tutor_store.get_international_whiteboard(kid)
        if not raw_wb:
            raise ValueError(f"Missing international whiteboard for {kid}")
        wb = _patch_intl_whiteboard(kid, raw_wb)
        course_en = str(wb.get("course_en") or course_en)
        course_zh = str(wb.get("course_zh") or course_zh)
        title_en = str(wb.get("unit_en") or title_en)
        title_zh = str(wb.get("unit_zh") or title_zh)

        ps = dict(wb.get("problem_spec") or {})
        params = _resolve_intl_params(ps.get("param_spec"))
        stem_en = _substitute_intl_text(str(ps.get("stem_en") or ""), params).strip()
        stem_zh = _substitute_intl_text(str(ps.get("stem_zh") or ""), params).strip()
        if not stem_en:
            raise ValueError(f"Empty stem_en for {kid}")

        diagram_svg = _instantiate_intl_svg(str(wb.get("diagram_svg") or ""), ps.get("param_spec"))

        raw_steps = list(ps.get("steps") or ())
        if not raw_steps:
            raise ValueError(f"Empty steps for {kid}")

        steps_out: list[dict[str, Any]] = []
        for s_idx, st in enumerate(raw_steps, start=1):
            prompt_en = _substitute_intl_text(str(st.get("prompt_en") or ""), params).strip()
            prompt_zh = _substitute_intl_text(str(st.get("prompt_zh") or prompt_en), params).strip()
            ans_num, ans_str = _eval_intl_expr(str(st.get("answer_expr") or ""), params)
            if not prompt_en or not ans_str:
                raise ValueError(f"Empty prompt/answer in {kid} step {s_idx}")

            unit_suffix = str(st.get("answer_unit") or "").strip()
            raw_distractors = list(st.get("distractors") or ())
            # Build unique distractor choices when possible
            seen_vals: set[str] = {ans_str}
            seen_nums: list[float] = [ans_num] if ans_num is not None else []
            unique_distractors: list[dict[str, str]] = []
            for d in raw_distractors:
                d_num, d_str = _eval_intl_expr(str(d.get("expr") or ""), params)
                if not d_str or d_str in seen_vals:
                    continue
                if d_num is not None and any(abs(d_num - x) < 1e-6 for x in seen_nums):
                    continue
                seen_vals.add(d_str)
                if d_num is not None:
                    seen_nums.append(d_num)
                unique_distractors.append({
                    "value": d_str,
                    "misconception_code": str(d.get("misconception_code") or "conceptual_misstep"),
                    "why_wrong_en": _substitute_intl_text(str(d.get("why_wrong_en") or ""), params),
                    "why_wrong_zh": _substitute_intl_text(str(d.get("why_wrong_zh") or ""), params),
                })

            # Alternate step 1 as MCQ (when 2+ distinct distractors exist) and step 2 as numeric
            # so students experience both misconception-mapped MCQ and numeric grading.
            override_type = str(st.get("answer_type_override") or "").strip().lower()
            if override_type in {"choice", "numeric", "symbolic"}:
                use_numeric = override_type != "choice"
            else:
                use_numeric = (s_idx % 2 == 0 and ans_num is not None) or len(unique_distractors) < 2
            options: dict[str, str] = {}
            distractor_misc: dict[str, str] = {}
            misc_feedback: dict[str, dict[str, str]] = {}

            if not use_numeric:
                candidates = [{"value": ans_str, "correct": True}] + [
                    {"value": d["value"], "correct": False, "d": d}
                    for d in unique_distractors[:3]
                ]
                # Deterministic seeded permutation
                order_scores = [
                    (
                        hashlib.sha256(f"{kid}:{s_idx}:{c['value']}".encode("utf-8")).digest(),
                        c,
                    )
                    for c in candidates
                ]
                order_scores.sort(key=lambda pair: pair[0])
                letters = ("A", "B", "C", "D")
                expected_answer = "A"
                for letter, (_, cand) in zip(letters, order_scores):
                    options[letter] = cand["value"] + (f" {unit_suffix}" if unit_suffix else "")
                    if cand["correct"]:
                        expected_answer = letter
                    else:
                        d_info = cand["d"]
                        mcode = d_info["misconception_code"]
                        distractor_misc[letter] = mcode
                        base = _misconception_detail(mcode)
                        misc_feedback[letter] = {
                            "code": mcode,
                            "tag_zh": base.get("tag_zh") or mcode,
                            "tag_en": base.get("tag_en") or mcode,
                            "reason_zh": d_info["why_wrong_zh"] or base.get("reason_zh") or "",
                            "reason_en": d_info["why_wrong_en"] or base.get("reason_en") or "",
                            "bridge_zh": base.get("bridge_zh") or "",
                            "bridge_en": base.get("bridge_en") or "",
                        }
                answer_type = "choice"
            else:
                expected_answer = ans_str
                answer_type = override_type if override_type in {"numeric", "symbolic"} else ("numeric" if ans_num is not None else "symbolic")
                for d in unique_distractors:
                    mcode = d["misconception_code"]
                    base = _misconception_detail(mcode)
                    misc_feedback[d["value"]] = {
                        "code": mcode,
                        "tag_zh": base.get("tag_zh") or mcode,
                        "tag_en": base.get("tag_en") or mcode,
                        "reason_zh": d["why_wrong_zh"] or base.get("reason_zh") or "",
                        "reason_en": d["why_wrong_en"] or base.get("reason_en") or "",
                        "bridge_zh": base.get("bridge_zh") or "",
                        "bridge_en": base.get("bridge_en") or "",
                    }

            hint_en = _substitute_intl_text(str(st.get("hint_en") or ""), params)
            hint_zh = _substitute_intl_text(str(st.get("hint_zh") or hint_en), params)
            hints_out = [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "prompt_en": hint_en,
                    "prompt_zh": hint_zh,
                    "sub_expected": "",
                    "sub_options": [],
                }
            ] if (hint_en or hint_zh) else []

            steps_out.append({
                "step_id": f"s{s_idx}",
                "step_index": int(st.get("step_index") or s_idx),
                "prompt_en": prompt_en,
                "prompt_zh": prompt_zh,
                "action_zh": "",
                "why_zh": "",
                "answer_type": answer_type,
                "expected_answer": expected_answer,
                "options": options,
                "unit_suffix": unit_suffix,
                "distractor_misconceptions": distractor_misc,
                "misconception_feedback": misc_feedback,
                "hints": hints_out,
            })

        raw_fc = dict(wb.get("feynman_card") or {})
        pitfall_script = str(raw_fc.get("spoken_english_pitfall_script") or "").strip()
        feynman_card = {
            "intuition_en": str(raw_fc.get("intuition_en") or "").strip(),
            "intuition_zh": str(raw_fc.get("intuition_zh") or "").strip(),
            "why_invent_en": str(raw_fc.get("everyday_analogy_en") or "").strip(),
            "why_invent_zh": str(raw_fc.get("everyday_analogy_zh") or "").strip(),
            "boundary_en": str(raw_fc.get("analogy_boundary_en") or "").strip(),
            "boundary_zh": str(raw_fc.get("analogy_boundary_zh") or "").strip(),
            "pitfalls_en": [pitfall_script] if pitfall_script else [],
            "pitfalls_zh": [pitfall_script] if pitfall_script else [],
        }

        followup_tree = [
            {
                "branch_type": str(ft.get("branch_type") or "followup"),
                "question_en": str(ft.get("question_en") or "").strip(),
                "question_zh": str(ft.get("question_zh") or "").strip(),
                "answer_en": str(ft.get("answer_en") or "").strip(),
                "answer_zh": str(ft.get("answer_zh") or "").strip(),
            }
            for ft in (wb.get("followup_tree") or ())
            if isinstance(ft, Mapping)
        ]

        frames = [
            {
                "frame_index": int(fr.get("frame_index") or idx),
                "keypoint_en": str(fr.get("keypoint_en") or "").strip(),
                "board_markdown_en": _unescape_frame_markdown(fr.get("board_markdown_en") or ""),
                "spoken_narration_en": str(fr.get("spoken_narration_en") or "").strip(),
            }
            for idx, fr in enumerate(wb.get("frames") or (), start=1)
            if isinstance(fr, Mapping)
        ]

        kc_entry = {
            "kc_id": kid,
            "title_en": str(wb.get("kc_en") or item.get("kc_en") or kid),
            "title_zh": str(wb.get("kc_zh") or item.get("kc_zh") or kid),
            "difficulty_tier": 3,
            "est_minutes": 8,
            "template_id": "",
            "srcdoc": "",
            "diagram_svg": diagram_svg,
            "frames": frames,
            "stem_en": stem_en,
            "stem_zh": stem_zh,
            "final_answer": steps_out[-1]["expected_answer"],
            "steps": steps_out,
            "feynman_card": feynman_card,
            "followup_tree": followup_tree,
        }
        _assert_clean_nested(
            {k: v for k, v in kc_entry.items() if k not in {"srcdoc", "diagram_svg"}},
            f"intl:{kid}",
        )
        exported_kcs.append(kc_entry)

    index_entry = {
        "unit_id": unit_id,
        "subject_id": course_id,
        "track": "intl",
        "license": spec_meta["license"],
        "subject_zh": course_zh,
        "subject_en": course_en,
        "title_zh": title_zh,
        "title_en": title_en,
        "shard_path": f"shards/{course_id}.json",
        "kc_count": len(exported_kcs),
        "template_ids": [],
        "has_kit_v2": False,
        "has_diagram_svg": any(bool(x["diagram_svg"]) for x in exported_kcs),
    }
    shard_payload = {
        "schema_version": "lucern.playground_shard.v1",
        "unit_id": unit_id,
        "subject_id": course_id,
        "track": "intl",
        "license": spec_meta["license"],
        "subject_zh": course_zh,
        "subject_en": course_en,
        "title_zh": title_zh,
        "title_en": title_en,
        "kcs": exported_kcs,
    }
    return index_entry, shard_payload


def build_playground_bundle_payloads() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Generate the complete index + per-subject shard payloads in memory."""
    reg = get_atlas_registry()
    index_units: list[dict[str, Any]] = []
    shards: dict[str, dict[str, Any]] = {}

    for spec_meta in FLAGSHIP_UNITS:
        if spec_meta["track"] == "cn":
            idx_entry, shard_payload = _export_cn_unit(reg, spec_meta)
        else:
            idx_entry, shard_payload = _export_intl_unit(spec_meta)
        index_units.append(idx_entry)
        shards[idx_entry["shard_path"]] = shard_payload

    index_payload = {
        "schema_version": "lucern.playground_bundle.v1",
        "unit_count": len(index_units),
        "units": index_units,
    }
    return index_payload, shards


def _canonical_json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def write_bundle(out_dir: Path) -> dict[str, Any]:
    index_payload, shards = build_playground_bundle_payloads()
    out_dir.mkdir(parents=True, exist_ok=True)
    shards_dir = out_dir / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)

    index_bytes = _canonical_json_bytes(index_payload)
    (out_dir / "index.json").write_bytes(index_bytes)

    total_kcs = 0
    for rel_path, shard in shards.items():
        target = out_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_canonical_json_bytes(shard))
        total_kcs += len(shard["kcs"])

    return {
        "out_dir": str(out_dir),
        "unit_count": len(index_payload["units"]),
        "total_kcs": total_kcs,
        "index_bytes": len(index_bytes),
    }


def check_bundle(out_dir: Path | None = None) -> dict[str, Any]:
    """Verify deterministic export, 14 flagship units, 0 XSS, 0 NaN/empty shells."""
    idx_a, shards_a = build_playground_bundle_payloads()
    idx_b, shards_b = build_playground_bundle_payloads()

    if len(idx_a["units"]) != 14:
        raise ValueError(f"Expected 14 flagship units, got {len(idx_a['units'])}")

    bytes_idx_a = _canonical_json_bytes(idx_a)
    bytes_idx_b = _canonical_json_bytes(idx_b)
    if bytes_idx_a != bytes_idx_b:
        raise ValueError("Non-deterministic index.json export")

    for rel_path, shard_a in shards_a.items():
        if _canonical_json_bytes(shard_a) != _canonical_json_bytes(shards_b[rel_path]):
            raise ValueError(f"Non-deterministic shard export for {rel_path}")

    if out_dir is not None:
        idx_file = out_dir / "index.json"
        if not idx_file.is_file() or idx_file.read_bytes() != bytes_idx_a:
            raise ValueError(f"Bundle drift detected at {idx_file}")
        for rel_path, shard_a in shards_a.items():
            shard_file = out_dir / rel_path
            if not shard_file.is_file() or shard_file.read_bytes() != _canonical_json_bytes(shard_a):
                raise ValueError(f"Shard drift detected at {shard_file}")

    return {
        "ok": True,
        "unit_count": len(idx_a["units"]),
        "total_kcs": sum(len(s["kcs"]) for s in shards_a.values()),
        "index_bytes": len(bytes_idx_a),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export Lucern static Playground JSON bundle.")
    parser.add_argument("--out", type=Path, default=None, help="Target output directory for index.json + shards/")
    parser.add_argument("--check", action="store_true", help="Verify deterministic clean export (and match --out if provided)")
    args = parser.parse_args(argv)

    if not args.check and args.out is None:
        parser.error("Provide --out <dir> and/or --check")

    if args.check:
        summary = check_bundle(args.out)
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    summary = write_bundle(args.out)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
