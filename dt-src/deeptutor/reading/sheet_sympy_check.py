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
from typing import Any, Mapping, Sequence

logger = logging.getLogger(__name__)

MAX_EXPR_LENGTH = 200
SUBPROCESS_TIMEOUT_SECONDS = 4.0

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
_INEQUALITY_RE = re.compile(r"(?:!=|<=|>=|\\neq|\\leq|\\geq|\\le\b|\\ge\b|\\approx|\\equiv|:=|[<>])")
_PROSE_PREFIX_RE = re.compile(
    r"^(?:.*?(?:解|答|可得|代入(?:公式|数据)?得|计算得|由.*?得|Step\s*\d+|因此|所以|即|则|故|Thus|Hence|So|Then|Answer)\s*[:：]?\s*)",
    re.IGNORECASE,
)
_LEADING_COLON_PROSE_RE = re.compile(r"^[^=]*?[:：]\s*")
_LEADING_NON_ASCII_PROSE_RE = re.compile(r"^[\u4e00-\u9fff\s，、。；：]+")
_UNIT_TEXT_RE = re.compile(
    r"\\(?:text|mathrm|operatorname|mathbf)\s*\{[A-Za-z0-9\s/^\-*·°℃%Ωμ]+\}"
)
_INLINE_UNIT_RE = re.compile(
    r"(?<=\d)\s+(?:m/s\^?2|m/s|km/h|cm/s|rad/s|kg|mg|mol|Hz|Pa|kPa|MPa|GPa|eV|MeV|GeV|kV|mV|mA|kW|MW|kJ|cal|kcal|mm|cm|dm|km|nm|um|μm|ms|us|min|hr|h|N|J|W|V|A|C|F|H|T|K|s|m|g|Ω|°)(?=$|\s|[+\-*/^),;])"
)
_BARE_IDENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_FUNC_DEF_LHS_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]+)\)$")
_PARAM_LIST_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*$")


def _contains_pow(node: ast.AST) -> bool:
    return any(isinstance(child, ast.Pow) for child in ast.walk(node))


def _eval_simple_numeric_bound(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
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


def validate_math_ast(expr: str) -> tuple[bool, str]:
    """Strictly validate *expr* against a pure-math Python AST whitelist.

    Returns ``(is_valid, reason)``. Performs zero execution and imports zero CAS libraries.
    """
    raw = str(expr or "").strip()
    if not raw:
        return False, "empty_expr"
    if len(raw) > MAX_EXPR_LENGTH:
        return False, "expr_too_long"

    try:
        tree = ast.parse(raw, mode="eval")
    except SyntaxError:
        return False, "syntax_error"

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
            if isinstance(node.op, ast.Pow):
                if pow_depth >= 2:
                    return False, "nested_pow_tower"
                if _contains_pow(node.right):
                    return False, "nested_pow_tower"
                right_bound = _eval_simple_numeric_bound(node.right)
                if right_bound is not None:
                    if abs(right_bound) > 100.0:
                        return False, "exponent_too_large"
                elif isinstance(node.right, ast.Name):
                    ok_r, r_reason = _visit(node.right, pow_depth + 1)
                    if not ok_r:
                        return False, r_reason
                else:
                    return False, "unsafe_exponent_form"
                return _visit(node.left, pow_depth + 1)
            ok_l, l_reason = _visit(node.left, pow_depth)
            if not ok_l:
                return False, l_reason
            return _visit(node.right, pow_depth)
        if isinstance(node, ast.Call):
            if node.keywords:
                return False, "forbidden_call_keywords"
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_CALLS:
                return False, "forbidden_call_target"
            if not (1 <= len(node.args) <= 2):
                return False, "invalid_arg_count"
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
    if not s:
        return ""
    # Strip outer math delimiters
    for l_del, r_del in (("$$", "$$"), ("$", "$"), (r"\[", r"\]"), (r"\(", r"\)")):
        if s.startswith(l_del) and s.endswith(r_del) and len(s) > len(l_del) + len(r_del):
            s = s[len(l_del) : -len(r_del)].strip()
    s = s.replace("$", "")

    # Strip \text{...} / \mathrm{...} unit wrappers
    s = _UNIT_TEXT_RE.sub("", s)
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
    for fn in ("sinh", "cosh", "tanh", "asin", "acos", "atan", "sin", "cos", "tan", "log", "ln", "exp"):
        s = re.sub(rf"\\{fn}(?![A-Za-z])", fn, s)

    s = _replace_latex_frac_and_sqrt(s)
    s = re.sub(r"_\{([A-Za-z0-9]+)\}", r"_\1", s)
    s = s.replace("{", "(").replace("}", ")")
    s = s.replace("^", "**")

    # Insert explicit multiplication, preserving scientific notation like 1e-3 / 2.5e4
    def _num_ident_repl(m: re.Match[str]) -> str:
        num, nxt = m.group(1), m.group(2)
        end_pos = m.end()
        if nxt in ("e", "E") and end_pos < len(s) and (s[end_pos].isdigit() or s[end_pos] in "+-"):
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


def extract_equations_from_text(text: str) -> list[tuple[str, str]]:
    """Extract verifiable ``(lhs, rhs)`` Python-math pairs from a microExample string."""
    if not text or "=" not in text:
        return []

    pairs: list[tuple[str, str]] = []
    for raw_clause in _PROSE_SPLIT_RE.split(str(text)):
        for sub_clause in _split_top_level_commas(raw_clause):
            clause = _strip_clause_prose(sub_clause)
            if not clause or "=" not in clause:
                continue
            if _INEQUALITY_RE.search(clause):
                continue
            norm_eq = clause.replace("==", "=")
            raw_segs = [seg.strip() for seg in norm_eq.split("=")]
            if len(raw_segs) < 2 or any(not seg for seg in raw_segs):
                continue

            norm_segs = [normalize_latex_to_python_math(seg) for seg in raw_segs]
            if any(not seg for seg in norm_segs):
                continue

            # Drop leading bare identifier or function definition (e.g. "f = ... = 1300" or "f(x) = x^2 = 9")
            if len(norm_segs) >= 3:
                if _BARE_IDENT_RE.fullmatch(norm_segs[0]):
                    ident = norm_segs[0]
                    if not any(re.search(rf"\b{re.escape(ident)}\b", seg) for seg in norm_segs[1:]):
                        raw_segs = raw_segs[1:]
                        norm_segs = norm_segs[1:]
                elif _is_function_definition_lhs(raw_segs[0], norm_segs[1:]):
                    raw_segs = raw_segs[1:]
                    norm_segs = norm_segs[1:]

            if len(norm_segs) == 2:
                lhs, rhs = norm_segs[0], norm_segs[1]
                # Skip simple variable definitions/assignments like "t = 0.04" or "F = m*a"
                if _BARE_IDENT_RE.fullmatch(lhs) and not re.search(rf"\b{re.escape(lhs)}\b", rhs):
                    continue
                if _BARE_IDENT_RE.fullmatch(rhs) and not re.search(rf"\b{re.escape(rhs)}\b", lhs):
                    continue
                # Skip function definitions like "f(x) = x^2" or "g(t) = 2*t"
                if _is_function_definition_lhs(raw_segs[0], [rhs]):
                    continue
                pairs.append((lhs, rhs))
            else:
                for i in range(len(norm_segs) - 1):
                    lhs, rhs = norm_segs[i], norm_segs[i + 1]
                    if _BARE_IDENT_RE.fullmatch(lhs) and not re.search(rf"\b{re.escape(lhs)}\b", rhs):
                        continue
                    if _is_function_definition_lhs(raw_segs[i], [rhs]):
                        continue
                    pairs.append((lhs, rhs))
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
    for txt in texts:
        for pair in extract_equations_from_text(txt):
            if pair not in seen:
                seen.add(pair)
                out.append(pair)
    return out


_SYMPY_SANDBOX_SCRIPT = r"""
import ast, json, keyword, math, sys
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

def ast_to_sympy(node, pow_depth=0):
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
        try:
            return sympy.Rational(str(node.value))
        except Exception:
            return sympy.Float(node.value)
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
                if abs(rb) > 100.0:
                    raise ValueError("exponent_too_large")
            elif not isinstance(node.right, ast.Name):
                raise ValueError("unsafe_exponent_form")
            return ast_to_sympy(node.left, pow_depth + 1) ** ast_to_sympy(node.right, pow_depth + 1)
        raise ValueError("forbidden_binop")
    if isinstance(node, ast.Call):
        if node.keywords or not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_CALLS:
            raise ValueError("forbidden_call")
        if not (1 <= len(node.args) <= 2):
            raise ValueError("invalid_arg_count")
        args = [ast_to_sympy(a, pow_depth) for a in node.args]
        return ALLOWED_CALLS[node.func.id](*args)
    raise ValueError("forbidden_node")

def check_pair(lhs_str, rhs_str):
    if len(lhs_str) > 200 or len(rhs_str) > 200:
        return "rejected_unsafe"
    try:
        l_tree = ast.parse(lhs_str, mode="eval")
        r_tree = ast.parse(rhs_str, mode="eval")
        l_sym = ast_to_sympy(l_tree)
        r_sym = ast_to_sympy(r_tree)
    except Exception:
        return "rejected_unsafe"

    try:
        if not l_sym.free_symbols and not r_sym.free_symbols:
            l_num = sympy.N(l_sym)
            r_num = sympy.N(r_sym)
            if l_num.is_number and r_num.is_number:
                lc = complex(l_num)
                rc = complex(r_num)
                if (
                    math.isfinite(lc.real) and math.isfinite(rc.real)
                    and abs(lc.imag) <= 1e-9 and abs(rc.imag) <= 1e-9
                ):
                    tol = max(1e-6, 0.02 * abs(rc.real))
                    return "verified" if abs(lc.real - rc.real) <= tol else "flagged"
        diff = sympy.simplify(l_sym - r_sym)
        if diff == 0 or bool(diff.equals(0)):
            return "verified"
        return "flagged"
    except Exception:
        return "not_applicable"

payload = json.loads(sys.stdin.read() or "[]")
results = []
for item in payload:
    results.append({
        "idx": item["idx"],
        "status": check_pair(str(item.get("lhs") or ""), str(item.get("rhs") or "")),
    })
sys.stdout.write(json.dumps(results, ensure_ascii=False))
"""


def run_sympy_batch(pairs: Sequence[tuple[str, str]]) -> list[str]:
    """Verify a batch of ``(lhs, rhs)`` math strings in ONE isolated ``sys.executable -I`` subprocess.

    Returns a list of statuses aligned with *pairs*: ``"verified"``, ``"flagged"``,
    ``"rejected_unsafe"``, or ``"not_applicable"``.
    """
    if not pairs:
        return []

    statuses = ["not_applicable"] * len(pairs)
    safe_batch: list[dict[str, Any]] = []
    for idx, (lhs, rhs) in enumerate(pairs):
        ok_l, _ = validate_math_ast(lhs)
        ok_r, _ = validate_math_ast(rhs)
        if not ok_l or not ok_r:
            statuses[idx] = "rejected_unsafe"
            continue
        safe_batch.append({"idx": idx, "lhs": lhs, "rhs": rhs})

    if not safe_batch:
        return statuses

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
                            "not_applicable",
                        }:
                            statuses[r_idx] = st
    except subprocess.TimeoutExpired:
        logger.warning("SymPy verification batch timed out after %.1fs", SUBPROCESS_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001
        logger.warning("SymPy verification batch failed: %s", exc)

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
        elif "verified" in slice_st:
            ex["sympyVerified"] = "verified"
            checked_count += 1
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
