"""Lightweight isolated SymPy verification sandbox for Knowledge Sheet micro-examples.

Hard invariants:
- ZERO top-level ``import sympy`` (SymPy is imported ONLY inside the isolated ``-I`` subprocess).
- Single batched subprocess per deck (``sys.executable -I -c ...``, timeout <= 4.0s, zero network/file I/O).
- Strict Python AST whitelist before SymPy construction (zero ``eval`` / ``exec`` / ``sympify``).
"""

from __future__ import annotations

import ast
import json
import keyword
import logging
import math
import re
import subprocess
import sys
import threading
from typing import Any, Mapping, Sequence

logger = logging.getLogger(__name__)

MAX_EXPR_LENGTH = 200
SUBPROCESS_TIMEOUT_SECONDS = 4.0
MAX_PAIRS = 64
MAX_BATCH_CHARS = 8192
_WORKERS = threading.BoundedSemaphore(2)

_ALLOWED_CALLS: frozenset[str] = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "asin",
        "acos",
        "atan",
        "sinh",
        "cosh",
        "tanh",
        "sqrt",
        "abs",
        "log",
        "ln",
        "exp",
        "Rational",
    }
)

_FORBIDDEN_NAMES: frozenset[str] = frozenset(
    set(keyword.kwlist)
    | {
        "import",
        "__import__",
        "eval",
        "exec",
        "open",
        "os",
        "sys",
        "builtins",
        "__builtins__",
        "globals",
        "locals",
        "compile",
        "input",
        "breakpoint",
        "getattr",
        "setattr",
        "delattr",
        "type",
        "object",
        "True",
        "False",
        "None",
    }
)

_PROSE_SPLIT_RE = re.compile(r"(?:⇒|=>|→|\\Rightarrow|\\implies|[;；\n])")
_COMMA_SPLIT_RE = re.compile(r"[,，]")
_INEQUALITY_RE = re.compile(
    r"(?:!=|<=|>=|\\neq|\\leq|\\geq|\\le\b|\\ge\b|\\approx|\\equiv|:=|[<>])"
)
_PROSE_PREFIX_RE = re.compile(
    r"^(?:.*?(?:解|答|可得|代入(?:公式|数据)?得|计算得|由.*?得|Step\s*\d+|因此|所以|即|则|故|Thus|Hence|So|Then|Answer)\s*[:：]?\s*)",
    re.IGNORECASE,
)
_LEADING_COLON_PROSE_RE = re.compile(r"^[^=]*?[:：]\s*")
_LEADING_NON_ASCII_PROSE_RE = re.compile(r"^[\u4e00-\u9fff\s，、。；：]+")
_UNIT_TOKEN = (
    r"(?:m/s\^?2|m/s|s/m|km/h|cm/s|rad/s|kg|mg|mol|mL|L|Hz|Pa|kPa|MPa|GPa|eV|MeV|GeV|"
    r"kV|mV|mA|kW|MW|kJ|cal|kcal|mm|cm|dm|km|nm|um|μm|ms|us|min|hr|h|N|J|W|V|A|"
    r"C|F|H|T|K|s|m|g|Ω|°)(?:\^[23])?"
)
_UNIT_TEXT_RE = re.compile(rf"\\(?:text|mathrm|mathbf)\s*\{{\s*({_UNIT_TOKEN})\s*\}}")
_INLINE_UNIT_RE = re.compile(
    rf"(?:(?<=[\d}})π])|(?<=pi)(?<![a-zA-Z_]pi)|(?<=e)(?<![a-zA-Z_]e))\s+({_UNIT_TOKEN})(?=$|\s|[+\-*),;.$]|/(?![a-zA-Z]))"
)


_SECOND_UNIT_RE = re.compile(rf"\s+{_UNIT_TOKEN}(?=$|[\s).,;/])")


def _unit_markup(raw: str) -> str:
    """Unwrap only known units. Unrecognized TeX must still pass the AST guard."""
    raw = re.sub(r"(?<=[a-zA-Z])([²³])", lambda m: "^2" if m[1] == "²" else "^3", raw)
    raw = re.sub(r"\\(?:[,;:! ]|quad\b|qquad\b)|[  ]", " ", raw)
    raw = re.sub(
        r"\\(?:mathrm|text)\{([a-zA-Z]+)\}\s*/\s*\\(?:mathrm|text)\{([a-zA-Z]+)\}",
        r" \1/\2",
        raw,
    )
    raw = _UNIT_TEXT_RE.sub(r" \1", raw)
    raw = re.sub(r"\\mathrm\s*\{\s*e\s*\}", "e", raw)
    return re.sub(r"(?<=[a-zA-Z])\^\{([23])\}", r"^\1", raw)


def _common_units(
    segments: list[str], bound_units: dict[str, str]
) -> tuple[list[str], dict[str, str]] | None:
    """Rescale explicit measurements in simple sums before removing their units."""
    pieces = [_unit_markup(s) for s in segments]
    units = set()
    for piece in pieces:
        for match in _INLINE_UNIT_RE.finditer(piece):
            # Removing the first of two suffixes would turn the second into
            # a variable, allowing zero to erase a malformed measurement.
            if _SECOND_UNIT_RE.match(piece, match.end()):
                return None
            units.add(match[1])
    # Unit names and variables can coincide (e.g. m = 5 kg).
    names = {
        name
        for s in pieces
        for name in re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", _INLINE_UNIT_RE.sub("", s))
    }
    references = {key: unit for key, unit in bound_units.items() if key in names}
    units.update(references.values())
    if len(units) <= 1:
        return pieces, {}
    from deeptutor.services.practice.stem_verifiers.physics import _parse_unit_expr

    factors = {}
    expected = None
    for token in units:
        parsed = _parse_unit_expr(token)
        if parsed is None or (expected is not None and parsed[1:] != expected):
            # Mixed dimensions require a dimensional derivation. Comparing bare
            # numbers could approve e.g. 0 m = 0 s, even if both simplify to 0.
            return None
        expected = parsed[1:]
        factors[token] = parsed[0]

    def scale(match: re.Match[str]) -> str:
        factor = factors[match[1]]
        return "" if factor == 1 else f"*({factor})"

    adjustments = {
        key: str(factors[unit]) for key, unit in references.items() if factors[unit] != 1
    }
    return [_INLINE_UNIT_RE.sub(scale, s) for s in pieces], adjustments


_BARE_IDENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_FUNC_DEF_LHS_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]+)\)$")
_PARAM_LIST_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*$")


def _contains_pow(node: ast.AST) -> bool:
    return any(isinstance(child, ast.Pow) for child in ast.walk(node))


def _eval_simple_numeric_bound(node: ast.AST) -> float | None:
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        val = float(node.value)
        return val if math.isfinite(val) else None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = _eval_simple_numeric_bound(node.operand)
        if inner is None:
            return None
        return inner if isinstance(node.op, ast.UAdd) else -inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        num = _eval_simple_numeric_bound(node.left)
        den = _eval_simple_numeric_bound(node.right)
        if num is None or den is None or den == 0.0:
            return None
        return num / den
    return None


def _bounded_notation(raw: str, limit: int) -> bool:
    if not raw or len(raw) > limit:
        return False
    pairs = {")": "(", "]": "[", "}": "{", "）": "（"}
    stack = []
    for token in raw:
        if token in "({[（":
            stack.append(token)
            if len(stack) > 24:
                return False
        elif token in pairs:
            if not stack or pairs[token] != stack.pop():
                return False
    return not stack


def _safe_numeric_syntax(raw: str, tree: ast.Expression) -> bool:
    """Check discarded source tokens and bound AST depth before recursion."""
    if not raw.isascii() or "#" in raw or "\\" in raw:
        return False
    stack = [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 24:
            return False
        if isinstance(node, ast.Constant):
            literal = ast.get_source_segment(raw, node) or ""
            matched = re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?", literal)
            if not matched or (matched[1] and abs(int(matched[1])) > 300):
                return False
            if type(node.value) not in (int, float) or abs(node.value) > 1e12:
                return False
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return True


def validate_math_ast(expr: str) -> tuple[bool, str]:
    """Strictly validate *expr* against a pure-math Python AST whitelist.

    Returns ``(is_valid, reason)``. Performs zero execution and imports zero CAS libraries.
    """
    raw = str(expr or "").strip()
    if not raw:
        return False, "empty_expr"
    if not _bounded_notation(raw, MAX_EXPR_LENGTH):
        return False, "expr_too_long"

    try:
        tree = ast.parse(raw, mode="eval")
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        return False, "syntax_error"
    if not _safe_numeric_syntax(raw, tree):
        return False, "invalid_source"

    def _visit(node: ast.AST, pow_depth: int = 0) -> tuple[bool, str]:
        if isinstance(node, ast.Expression):
            return _visit(node.body, pow_depth)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                return False, "forbidden_constant"
            val = float(node.value)
            if not math.isfinite(val) or abs(val) > 1e12:
                return False, "constant_out_of_range"
            return True, "ok"
        if isinstance(node, ast.Name):
            ident = node.id
            if (
                not ident
                or ident.startswith("_")
                or "__" in ident
                or ident in _FORBIDDEN_NAMES
                or not ident.replace("_", "").isalnum()
            ):
                return False, "forbidden_name"
            return True, "ok"
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.UAdd, ast.USub)):
                return False, "forbidden_unary_op"
            return _visit(node.operand, pow_depth)
        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
                return False, "forbidden_bin_op"
            if isinstance(node.op, ast.Div) and _eval_simple_numeric_bound(node.right) == 0:
                return False, "zero_divisor"
            if isinstance(node.op, ast.Pow):
                if pow_depth >= 2 or _contains_pow(node.right):
                    return False, "nested_pow_tower"
                right_bound = _eval_simple_numeric_bound(node.right)
                if right_bound is None and not isinstance(node.right, ast.Name):
                    return False, "unsafe_exponent_form"
                if right_bound is not None:
                    if abs(right_bound) > 100 or (pow_depth and abs(right_bound) > 10):
                        return False, "exponent_too_large"
                    if _eval_simple_numeric_bound(node.left) == 0 and right_bound <= 0:
                        return False, "undefined_zero_power"
                pow_depth += 1
            ok_l, l_reason = _visit(node.left, pow_depth)
            if not ok_l:
                return False, l_reason
            return _visit(node.right, pow_depth)
        if isinstance(node, ast.Call):
            if node.keywords:
                return False, "forbidden_call_keywords"
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_CALLS:
                return False, "forbidden_call_target"
            fn = node.func.id
            if not (1 <= len(node.args) <= (2 if fn in {"log", "ln", "Rational"} else 1)):
                return False, "invalid_arg_count"
            arg = _eval_simple_numeric_bound(node.args[0])
            if arg is not None:
                if (fn in {"log", "ln"} and arg <= 0) or (fn == "sqrt" and arg < 0):
                    return False, "invalid_real_domain"
                if fn in {"exp", "sinh", "cosh", "tanh"} and abs(arg) > 300:
                    return False, "exponent_too_large"
            if len(node.args) == 2:
                other = _eval_simple_numeric_bound(node.args[1])
                if other == 0 or (
                    fn in {"log", "ln"} and other is not None and (other < 0 or other == 1)
                ):
                    return False, "invalid_denominator_or_base"
            for arg in node.args:
                ok_a, a_reason = _visit(arg, pow_depth)
                if not ok_a:
                    return False, a_reason
            return True, "ok"
        return False, f"forbidden_ast_node:{type(node).__name__}"

    return _visit(tree, 0)


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    depth_paren = 0
    depth_brace = 0
    start = 0
    for idx, ch in enumerate(text):
        if ch == "(":
            depth_paren += 1
        elif ch == ")" and depth_paren > 0:
            depth_paren -= 1
        elif ch == "{":
            depth_brace += 1
        elif ch == "}" and depth_brace > 0:
            depth_brace -= 1
        elif ch in (",", "，") and depth_paren == 0 and depth_brace == 0:
            parts.append(text[start:idx])
            start = idx + 1
    parts.append(text[start:])
    return parts


def _read_braced_arg(text: str, pos: int) -> tuple[str, int] | None:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n:
        return None
    if text[pos] == "{":
        depth = 0
        start = pos + 1
        i = pos
        while i < n:
            ch = text[i]
            if ch == "\\":
                i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i], i + 1
            i += 1
        return None
    return text[pos], pos + 1


def _replace_latex_frac_and_sqrt(text: str) -> str:
    out = text
    # Iteratively expand \frac{a}{b}, \dfrac{a}{b}, \tfrac{a}{b} from inside out
    for _ in range(12):
        m = re.search(r"\\(?:d|t)?frac(?![A-Za-z])", out)
        if not m:
            break
        arg1 = _read_braced_arg(out, m.end())
        if arg1 is None:
            break
        num, pos1 = arg1
        arg2 = _read_braced_arg(out, pos1)
        if arg2 is None:
            break
        den, pos2 = arg2
        out = out[: m.start()] + f"(({num})/({den}))" + out[pos2:]

    for _ in range(12):
        m = re.search(r"\\sqrt(?![A-Za-z])", out)
        if not m:
            break
        pos = m.end()
        while pos < len(out) and out[pos].isspace():
            pos += 1
        if pos < len(out) and out[pos] == "[":
            close_br = out.find("]", pos + 1)
            if close_br != -1:
                root_n = out[pos + 1 : close_br].strip()
                arg = _read_braced_arg(out, close_br + 1)
                if arg is not None and root_n:
                    body, pos_end = arg
                    out = out[: m.start()] + f"(({body})**(1/({root_n})))" + out[pos_end:]
                    continue
        arg = _read_braced_arg(out, pos)
        if arg is None:
            break
        body, pos_end = arg
        out = out[: m.start()] + f"sqrt({body})" + out[pos_end:]
    return out


_KNOWN_FUNCS_ALT = "|".join(sorted(_ALLOWED_CALLS, key=len, reverse=True))
_IMPLICIT_NUM_IDENT_RE = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*([A-Za-z(])")
_IMPLICIT_CLOSE_PAREN_RE = re.compile(r"\)\s*([A-Za-z0-9(])")
_IMPLICIT_IDENT_PAREN_RE = re.compile(rf"\b(?!{_KNOWN_FUNCS_ALT}\b)([A-Za-z][A-Za-z0-9_]*)\s*\(")


def normalize_latex_to_python_math(segment: str) -> str:
    """Normalize a LaTeX or plain-text arithmetic/algebraic expression to Python AST math."""
    s = str(segment or "").strip()
    if not _bounded_notation(s, MAX_EXPR_LENGTH * 4):
        return ""
    # Strip outer math delimiters
    for l_del, r_del in (("$$", "$$"), ("$", "$"), (r"\[", r"\]"), (r"\(", r"\)")):
        if s.startswith(l_del) and s.endswith(r_del) and len(s) > len(l_del) + len(r_del):
            s = s[len(l_del) : -len(r_del)].strip()
    s = s.replace("$", "")

    s = _unit_markup(s)
    # Strip trailing punctuation
    s = s.rstrip("。.，,;；")

    # Normalize Unicode & LaTeX operators
    s = (
        s.replace("×", "*")
        .replace("·", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("－", "-")
        .replace("＋", "+")
        .replace("（", "(")
        .replace("）", ")")
        .replace("π", "pi")
        .replace(r"\left", "")
        .replace(r"\right", "")
        .replace(r"\,", " ")
        .replace(r"\;", " ")
        .replace(r"\!", "")
        .replace(r"\cdot", "*")
        .replace(r"\times", "*")
        .replace(r"\div", "/")
        .replace(r"\pi", "pi")
        .replace(r"\arcsin", "asin")
        .replace(r"\arccos", "acos")
        .replace(r"\arctan", "atan")
    )
    # Strip inline space-separated physical unit tokens immediately following numeric literals
    s = _INLINE_UNIT_RE.sub("", s).strip()
    for fn in (
        "sinh",
        "cosh",
        "tanh",
        "asin",
        "acos",
        "atan",
        "sin",
        "cos",
        "tan",
        "log",
        "ln",
        "exp",
    ):
        s = re.sub(rf"\\{fn}(?![A-Za-z])", fn, s)

    s = _replace_latex_frac_and_sqrt(s)
    s = re.sub(r"_\{([A-Za-z0-9]+)\}", r"_\1", s)
    s = s.replace("{", "(").replace("}", ")")
    s = s.replace("^", "**")

    # Insert explicit multiplication, preserving scientific notation like 1e-3 / 2.5e4
    def _num_ident_repl(m: re.Match[str]) -> str:
        num, nxt = m.group(1), m.group(2)
        end_pos = m.end()
        if nxt in ("e", "E") and re.match(r"[+-]?\d", s[end_pos:]):
            return f"{num}{nxt}"
        return f"{num}*{nxt}"

    s = _IMPLICIT_NUM_IDENT_RE.sub(_num_ident_repl, s)
    s = _IMPLICIT_CLOSE_PAREN_RE.sub(r")*\1", s)
    s = _IMPLICIT_IDENT_PAREN_RE.sub(r"\1*(", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _strip_clause_prose(clause: str) -> str:
    s = str(clause or "").strip()
    if not s:
        return ""
    s = _PROSE_PREFIX_RE.sub("", s).strip()
    if ":" in s or "：" in s:
        # Only strip prefix before colon if it looks like prose (contains CJK or spaces before colon)
        m = _LEADING_COLON_PROSE_RE.match(s)
        if m and (" " in m.group(0) or re.search(r"[\u4e00-\u9fff]", m.group(0))):
            s = s[m.end() :].strip()
    s = _LEADING_NON_ASCII_PROSE_RE.sub("", s).strip()
    return s


def _is_function_definition_lhs(raw_lhs: str, other_norm_segs: Sequence[str]) -> bool:
    s = str(raw_lhs or "").strip()
    for l_del, r_del in (("$$", "$$"), ("$", "$"), (r"\[", r"\]"), (r"\(", r"\)")):
        if s.startswith(l_del) and s.endswith(r_del) and len(s) > len(l_del) + len(r_del):
            s = s[len(l_del) : -len(r_del)].strip()
    s = s.replace("$", "").replace(r"\left", "").replace(r"\right", "").strip()
    m = _FUNC_DEF_LHS_RE.fullmatch(s)
    if not m:
        return False
    fn_name = m.group(1)
    arg_body = m.group(2).strip()
    if fn_name in _ALLOWED_CALLS or not _PARAM_LIST_RE.fullmatch(arg_body):
        return False
    return not any(re.search(rf"\b{re.escape(fn_name)}\b", seg) for seg in other_norm_segs)


def _substitute(expr: str, bindings: dict[str, str]) -> str:
    # Replace whole names only. Substitutions are numeric literals, never executable input.
    return re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", lambda m: bindings.get(m[0], m[0]), expr)


def extract_equations_from_text(text: str) -> list[tuple[str, str]]:
    """Collect numeric comparisons and symbolic identities within one example."""
    if not text or len(text) > MAX_BATCH_CHARS:
        return []
    pairs: list[tuple[str, str]] = []
    bindings: dict[str, str] = {}
    bound_units: dict[str, str] = {}
    text = re.sub(r"\\[,;:! ]", " ", text).replace(r"\approx", "≈")
    for raw_clause in _PROSE_SPLIT_RE.split(text):
        for sub_clause in _split_top_level_commas(raw_clause):
            clause = _strip_clause_prose(sub_clause)
            if not clause or _INEQUALITY_RE.search(clause):
                continue
            parts = re.split(r"([=≈])", clause.replace("==", "="))
            if len(parts) < 3:
                continue
            raw = parts[::2]
            ops = parts[1::2]
            converted = _common_units(raw, bound_units)
            if converted is None:
                # Keep this comparison unverified. A separate invalid equation
                # in this example must still be allowed to contribute a flag.
                pairs.append(("", ""))
                continue
            segments, adjustments = converted
            values = [normalize_latex_to_python_math(v) for v in segments]
            if not all(values):
                continue
            name = values[0]
            if _is_function_definition_lhs(raw[0], values[1:]):
                continue
            if _BARE_IDENT_RE.fullmatch(name) and name not in {"pi", "e"} and name not in bindings:
                if (
                    len(values) == 2
                    and ops[0] == "="
                    and len(bindings) < 16
                    and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", values[1])
                    and validate_math_ast(values[1])[0]
                ):
                    bindings[name] = "(" + values[1] + ")"
                    measurement = _INLINE_UNIT_RE.search(_unit_markup(raw[1]))
                    if measurement is not None:
                        bound_units[name] = measurement[1]
                if not any(re.search(rf"\b{re.escape(name)}\b", s) for s in values[1:]):
                    values, ops = values[1:], ops[1:]
            local = {
                **bindings,
                **{k: f"({bindings[k]}*({scale}))" for k, scale in adjustments.items()},
            }
            values = [_substitute(expr, local) for expr in values]
            for i, op in enumerate(ops):
                lhs, rhs = values[i : i + 2]
                # An explicit numerical substitution starts the verifiable suffix of a chain.
                if (
                    i + 1 < len(ops)
                    and re.search(r"[a-zA-Z]", lhs)
                    and not re.search(r"[a-zA-Z]", rhs)
                ):
                    continue
                if _is_function_definition_lhs(raw[i], [rhs]) and len(raw) == len(values):
                    continue
                pairs.append((lhs, ("≈" if op == "≈" else "") + rhs))
    return pairs


def extract_micro_example_equations(micro_example: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Collect candidate ``(lhs, rhs)`` pairs from ``stem``, ``solutionSteps``, and ``keyResultLatex``."""
    texts: list[str] = []
    if micro_example.get("stem"):
        texts.append(str(micro_example["stem"]))
    for step in micro_example.get("solutionSteps") or ():
        if step:
            texts.append(str(step))
    if micro_example.get("keyResultLatex"):
        texts.append(str(micro_example["keyResultLatex"]))

    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for pair in extract_equations_from_text("\n".join(texts)):
        if pair not in seen:
            seen.add(pair)
            out.append(pair)
    return out


_SYMPY_SANDBOX_SCRIPT = r"""
import ast, json, keyword, math, re, sys
import sympy

ALLOWED_CALLS = {
    "sin": sympy.sin,
    "cos": sympy.cos,
    "tan": sympy.tan,
    "asin": sympy.asin,
    "acos": sympy.acos,
    "atan": sympy.atan,
    "sinh": sympy.sinh,
    "cosh": sympy.cosh,
    "tanh": sympy.tanh,
    "sqrt": sympy.sqrt,
    "abs": sympy.Abs,
    "log": sympy.log,
    "ln": sympy.log,
    "exp": sympy.exp,
    "Rational": sympy.Rational,
}

FORBIDDEN_NAMES = set(keyword.kwlist) | {
    "import", "__import__", "eval", "exec", "open", "os", "sys",
    "builtins", "__builtins__", "globals", "locals", "compile",
    "input", "breakpoint", "getattr", "setattr", "delattr",
    "type", "object", "True", "False", "None",
}

def contains_pow(node):
    return any(isinstance(ch, ast.Pow) for ch in ast.walk(node))

def eval_bound(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        v = float(node.value)
        return v if math.isfinite(v) else None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = eval_bound(node.operand)
        if inner is None:
            return None
        return inner if isinstance(node.op, ast.UAdd) else -inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        num = eval_bound(node.left)
        den = eval_bound(node.right)
        if num is None or den is None or den == 0.0:
            return None
        return num / den
    return None

def parse_tree(raw):
    if not raw.isascii() or "#" in raw or "\\" in raw or len(raw) > 200:
        raise ValueError("invalid_source")
    tree = ast.parse(raw, mode="eval")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            token = ast.get_source_segment(raw, node) or ""
            match = re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?", token)
            if not match or (match[1] and abs(int(match[1])) > 300):
                raise ValueError("invalid_number")
            node.literal = token
    return tree

def ast_to_sympy(node, pow_depth=0):
    result = interpret(node, pow_depth)
    if result.has(sympy.zoo, sympy.oo, -sympy.oo, sympy.nan, sympy.I) or result.is_real is False:
        raise ValueError("undefined_value")
    if result.is_Rational and max(int(result.p).bit_length(), int(result.q).bit_length()) > 4096:
        raise ValueError("result_too_large")
    return result

def interpret(node, pow_depth=0):
    if isinstance(node, ast.Expression):
        return ast_to_sympy(node.body, pow_depth)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("forbidden_constant")
        v = float(node.value)
        if not math.isfinite(v) or abs(v) > 1e12:
            raise ValueError("constant_out_of_range")
        if isinstance(node.value, int):
            return sympy.Integer(node.value)
        return sympy.Rational(node.literal)
    if isinstance(node, ast.Name):
        ident = node.id
        if (
            not ident
            or ident.startswith("_")
            or "__" in ident
            or ident in FORBIDDEN_NAMES
            or not ident.replace("_", "").isalnum()
        ):
            raise ValueError("forbidden_name")
        if ident == "pi":
            return sympy.pi
        if ident == "e":
            return sympy.E
        return sympy.Symbol(ident)
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.UAdd):
            return ast_to_sympy(node.operand, pow_depth)
        if isinstance(node.op, ast.USub):
            return -ast_to_sympy(node.operand, pow_depth)
        raise ValueError("forbidden_unary")
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add):
            return ast_to_sympy(node.left, pow_depth) + ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Sub):
            return ast_to_sympy(node.left, pow_depth) - ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Mult):
            return ast_to_sympy(node.left, pow_depth) * ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Div):
            return ast_to_sympy(node.left, pow_depth) / ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Pow):
            if pow_depth >= 2 or contains_pow(node.right):
                raise ValueError("nested_pow_tower")
            rb = eval_bound(node.right)
            if rb is not None:
                if abs(rb) > 100.0 or (pow_depth and abs(rb) > 10):
                    raise ValueError("exponent_too_large")
            elif not isinstance(node.right, ast.Name):
                raise ValueError("unsafe_exponent_form")
            base = ast_to_sympy(node.left, pow_depth + 1)
            exp = ast_to_sympy(node.right, pow_depth + 1)
            if base.is_zero and exp.is_nonpositive:
                raise ValueError("undefined_zero_power")
            return base ** exp
        raise ValueError("forbidden_binop")
    if isinstance(node, ast.Call):
        if node.keywords or not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_CALLS:
            raise ValueError("forbidden_call")
        if not (1 <= len(node.args) <= (2 if node.func.id in {"log", "ln", "Rational"} else 1)):
            raise ValueError("invalid_arg_count")
        args = [ast_to_sympy(a, pow_depth) for a in node.args]
        fn = node.func.id
        if fn in {"log", "ln"} and len(args) == 2 and (args[1] == 1 or args[1].is_positive is False):
            raise ValueError("invalid_base")
        if fn in {"exp", "sinh", "cosh", "tanh"} and args[0].is_number and abs(float(args[0])) > 300:
            raise ValueError("exponent_too_large")
        return ALLOWED_CALLS[fn](*args)
    raise ValueError("forbidden_node")

def check_pair(lhs_str, rhs_str, approximate):
    if len(lhs_str) > 200 or len(rhs_str) > 200:
        return "rejected_unsafe"
    try:
        l_tree = parse_tree(lhs_str)
        r_tree = parse_tree(rhs_str)
        l_sym = ast_to_sympy(l_tree)
        r_sym = ast_to_sympy(r_tree)
    except Exception:
        return "rejected_unsafe"

    try:
        diff = sympy.simplify(l_sym - r_sym)
        if diff == 0 or diff.is_zero is True:
            return "verified"
        if l_sym.free_symbols or r_sym.free_symbols:
            return "skipped"
        if not l_sym.is_real or not r_sym.is_real or not l_sym.is_finite or not r_sym.is_finite:
            return "not_applicable"
        if approximate:
            # Exact equality was handled above. Relative tolerance must not erase zero or a sign.
            return "verified" if 50 * sympy.Abs(diff) <= sympy.Abs(r_sym) else "flagged"
        return "flagged" if diff.is_zero is False else "not_applicable"
    except Exception:
        return "not_applicable"

payload = json.loads(sys.stdin.read() or "[]")
results = []
for item in payload:
    results.append({
        "idx": item["idx"],
        "status": check_pair(item["lhs"], item["rhs"], item["approximate"]),
    })
sys.stdout.write(json.dumps(results, ensure_ascii=False))
"""


def run_sympy_batch(pairs: Sequence[tuple[str, str]]) -> list[str]:
    """Verify a batch of ``(lhs, rhs)`` math strings in ONE isolated ``sys.executable -I`` subprocess.

    Returns a list of statuses aligned with *pairs*: ``"verified"``, ``"flagged"``,
    ``"rejected_unsafe"``, ``"skipped"`` (unresolved symbols), or ``"not_applicable"``.
    """
    if not pairs:
        return []

    statuses = ["not_applicable"] * len(pairs)
    if len(pairs) > MAX_PAIRS:
        return statuses
    safe_batch: list[dict[str, Any]] = []
    size = 0
    for idx, pair in enumerate(pairs):
        if (
            not isinstance(pair, (tuple, list))
            or len(pair) != 2
            or not all(isinstance(value, str) for value in pair)
        ):
            statuses[idx] = "rejected_unsafe"
            continue
        lhs, rhs = pair
        size += len(lhs) + len(rhs)
        if size > MAX_BATCH_CHARS:
            return ["not_applicable"] * len(pairs)
        approximate = rhs.startswith("≈")
        rhs = rhs.removeprefix("≈")
        ok_l, _ = validate_math_ast(lhs)
        ok_r, _ = validate_math_ast(rhs)
        if not ok_l or not ok_r:
            statuses[idx] = "rejected_unsafe"
            continue
        safe_batch.append({"idx": idx, "lhs": lhs, "rhs": rhs, "approximate": approximate})

    if not safe_batch:
        return statuses

    if not _WORKERS.acquire(blocking=False):
        return statuses
    # subprocess.run kills and waits for its child on TimeoutExpired before returning the slot.
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _SYMPY_SANDBOX_SCRIPT],
            input=json.dumps(safe_batch, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list):
                for row in parsed:
                    if isinstance(row, Mapping) and isinstance(row.get("idx"), int):
                        r_idx = row["idx"]
                        st = str(row.get("status") or "not_applicable")
                        if 0 <= r_idx < len(statuses) and st in {
                            "verified",
                            "flagged",
                            "rejected_unsafe",
                            "skipped",
                            "not_applicable",
                        }:
                            statuses[r_idx] = st
    except subprocess.TimeoutExpired:
        logger.warning("SymPy verification batch timed out after %.1fs", SUBPROCESS_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001
        logger.warning("SymPy verification batch failed: %s", exc)
    finally:
        _WORKERS.release()

    return statuses


def check_deck_sympy(deck: dict[str, Any]) -> dict[str, Any]:
    """Verify all ``microExample`` blocks in *deck* in a single isolated SymPy subprocess.

    Mutates ``microExample["sympyVerified"]`` in place and returns
    ``{"sympyCheckedCount": int, "sympyFlaggedIds": list[str]}``.
    """
    pending_examples: list[tuple[str, dict[str, Any], list[tuple[str, str]]]] = []
    flat_pairs: list[tuple[str, str]] = []
    pair_slices: list[tuple[int, int]] = []

    for page in deck.get("pages") or []:
        if not isinstance(page, dict):
            continue
        for node in page.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            ex = node.get("microExample")
            if not isinstance(ex, dict):
                continue
            nid = str(node.get("id") or "")
            eqs = extract_micro_example_equations(ex)
            if not eqs:
                ex["sympyVerified"] = "not_applicable"
                continue
            start = len(flat_pairs)
            flat_pairs.extend(eqs)
            end = len(flat_pairs)
            pending_examples.append((nid, ex, eqs))
            pair_slices.append((start, end))

    pair_statuses = run_sympy_batch(flat_pairs) if flat_pairs else []

    checked_count = 0
    flagged_ids: list[str] = []
    for (nid, ex, _eqs), (start, end) in zip(pending_examples, pair_slices):
        slice_st = pair_statuses[start:end]
        if "flagged" in slice_st:
            ex["sympyVerified"] = "flagged"
            checked_count += 1
            if nid and nid not in flagged_ids:
                flagged_ids.append(nid)
        elif slice_st and all(status == "verified" for status in slice_st):
            ex["sympyVerified"] = "verified"
            checked_count += 1
        elif "skipped" in slice_st:
            ex["sympyVerified"] = "skipped"
        else:
            ex["sympyVerified"] = "not_applicable"

    summary = deck.get("verificationSummary")
    if isinstance(summary, dict):
        summary["sympyCheckedCount"] = checked_count
        summary["sympyFlaggedIds"] = flagged_ids

    return {
        "sympyCheckedCount": checked_count,
        "sympyFlaggedIds": flagged_ids,
    }
