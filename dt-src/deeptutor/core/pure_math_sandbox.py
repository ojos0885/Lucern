"""Fail-closed pure-math Python verifier and cross-environment built-in sandbox.

Design goals:
1. **Zero-prompt pure-math fast-path on tainted turns**: When a turn contains
   retrieved textbook / PDF / web content, arbitrary code execution must still
   require user confirmation. Pure read-only mathematical verification scripts
   (e.g. ``fractions``, ``decimal``, ``math``, ``statistics``, ``sympy``,
   ``mpmath``, safe ``numpy``/``scipy`` math) that pass the fail-closed AST
   verifier have zero filesystem, network, OS, or introspection capability and
   can safely auto-run inside this isolated built-in sandbox.
2. **Cross-environment built-in execution**: Runs directly on Lucern's own
   bundled Python interpreter in a zero-secret isolated child process (with
   strict wall-clock timeout and process-tree termination), and automatically
   falls back to an in-process ``sys.settrace``-bounded worker thread when
   running inside a frozen binary (``sys.frozen``) or when no external host
   ``python`` binary is installed on ``PATH``.
3. **Core purity**: Uses Python stdlib only at module import time (obeying
   ``.importlinter`` ``core-purity``). Optional scientific libraries installed
   in Lucern's runtime (``sympy``, ``mpmath``, ``numpy``, ``scipy``) are loaded
   lazily only when explicitly imported by verified math scripts.
"""

from __future__ import annotations

import ast
import asyncio
import builtins
from contextlib import suppress
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile
import threading
import time
import traceback
from typing import Any

# Hard static ceilings to prevent parser / AST / prompt-injection bombs.
MAX_PURE_MATH_CODE_CHARS = 12_000
MAX_PURE_MATH_AST_NODES = 1_500
MAX_PURE_MATH_STDIN_BYTES = 64 * 1024
MAX_PURE_MATH_AUTO_TIMEOUT_S = 15.0
MAX_PURE_MATH_TIMEOUT_S = 30.0
_MAX_INPROCESS_TRACE_STEPS = 1_000_000
_MAX_SAFE_RANGE_LEN = 2_000_000
_MAX_SAFE_INT_EXPONENT = 10_000
_MAX_SAFE_INT_RESULT_BITS = 100_000
_MAX_SAFE_REPEAT_LEN = 200_000

_PYTHON_LANG_ALIASES = frozenset({"", "python", "py", "python3"})

# Root modules whose entire public API is pure math / combinatorics / data.
_PURE_STDLIB_ROOTS = frozenset(
    {
        "math",
        "cmath",
        "fractions",
        "decimal",
        "statistics",
        "itertools",
        "functools",
        "collections",
        "operator",
        "bisect",
        "heapq",
        "numbers",
        "random",
        "mpmath",
    }
)

# Wildcard ``from mod import *`` is only allowed for these ultra-clean modules.
_WILDCARD_ALLOWED_MODULES = frozenset({"math", "cmath"})

# Curated scientific roots + allowed submodule prefixes (strictly excluding I/O,
# plotting, codegen, ctypes, eval/sympify, and testing harnesses).
_ALLOWED_SCIENTIFIC_MODULES = frozenset(
    {
        "sympy",
        "sympy.core",
        "sympy.functions",
        "sympy.matrices",
        "sympy.polys",
        "sympy.solvers",
        "sympy.calculus",
        "sympy.integrals",
        "sympy.series",
        "sympy.simplify",
        "sympy.ntheory",
        "sympy.combinatorics",
        "sympy.geometry",
        "sympy.logic",
        "sympy.sets",
        "sympy.stats",
        "sympy.concrete",
        "sympy.discrete",
        "sympy.physics.units",
        "sympy.physics.vector",
        "numpy",
        "numpy.linalg",
        "numpy.fft",
        "numpy.polynomial",
        "numpy.random",
        "numpy.ma",
        "scipy.stats",
        "scipy.linalg",
        "scipy.optimize",
        "scipy.integrate",
        "scipy.special",
        "scipy.interpolate",
        "scipy.fft",
        "scipy.spatial",
        "scipy.sparse",
        "scipy.signal",
        "scipy.constants",
    }
)

_FORBIDDEN_MODULE_PREFIXES = (
    "sympy.external",
    "sympy.plotting",
    "sympy.utilities",
    "sympy.parsing",
    "sympy.interactive",
    "sympy.printing.preview",
    "sympy.testing",
    "sympy.benchmarks",
    "numpy.ctypeslib",
    "numpy.f2py",
    "numpy.distutils",
    "numpy.testing",
    "numpy.lib.npyio",
    "numpy.compat",
    "scipy.io",
    "scipy.datasets",
    "scipy.misc",
    "scipy._lib",
)

# Identifiers and attribute names forbidden everywhere (AST + runtime import).
_FORBIDDEN_NAMES_AND_ATTRS = frozenset(
    {
        # Built-in escape hatches / dynamic execution / introspection
        "eval",
        "exec",
        "compile",
        "open",
        "input",
        "breakpoint",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "globals",
        "locals",
        "vars",
        "dir",
        "type",
        "object",
        "super",
        "memoryview",
        "bytearray",
        "help",
        "exit",
        "quit",
        "license",
        "credits",
        "copyright",
        "import_module",
        "reload",
        "find_spec",
        # Frame / generator / coroutine / traceback traversal
        "gi_frame",
        "gi_code",
        "gi_yieldfrom",
        "cr_frame",
        "cr_code",
        "ag_frame",
        "ag_code",
        "f_globals",
        "f_locals",
        "f_builtins",
        "f_back",
        "f_code",
        "tb_frame",
        "tb_next",
        "func_globals",
        "func_code",
        "im_func",
        "im_self",
        "mro",
        # SymPy dynamic eval / codegen / plotting / file helpers
        "sympify",
        "parse_expr",
        "parse_latex",
        "lambdify",
        "autowrap",
        "codegen",
        "ufuncify",
        "preview",
        "plot",
        "plot3d",
        "plot_implicit",
        "plot_parametric",
        "init_session",
        "init_printing",
        # NumPy / SciPy / generic file I/O, serialization & C-bridge
        "load",
        "loads",
        "save",
        "savez",
        "savez_compressed",
        "savetxt",
        "loadtxt",
        "genfromtxt",
        "fromfile",
        "tofile",
        "memmap",
        "ctypeslib",
        "f2py",
        "distutils",
        "testing",
        "dump",
        "dumps",
        "recfromtxt",
        "recfromcsv",
        "fromregex",
        # OS / filesystem / format-map escapes
        "system",
        "popen",
        "spawn",
        "fork",
        "kill",
        "remove",
        "unlink",
        "rmdir",
        "mkdir",
        "makedirs",
        "rename",
        "replace_file",
        "chmod",
        "chown",
        "chdir",
        "listdir",
        "scandir",
        "walk",
        "read_text",
        "write_text",
        "read_bytes",
        "write_bytes",
        "format_map",
    }
)

_ALLOWED_AST_NODES: tuple[type[ast.AST], ...] = (
    # Statements
    ast.Module,
    ast.Expr,
    ast.Assign,
    ast.AugAssign,
    ast.AnnAssign,
    ast.If,
    ast.For,
    ast.While,
    ast.Break,
    ast.Continue,
    ast.Pass,
    ast.Return,
    ast.FunctionDef,
    ast.Import,
    ast.ImportFrom,
    ast.Assert,
    ast.Delete,
    # Expressions & comprehensions
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Del,
    ast.List,
    ast.Tuple,
    ast.Set,
    ast.Dict,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.Subscript,
    ast.Slice,
    ast.Attribute,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.comprehension,
    ast.JoinedStr,
    ast.FormattedValue,
    ast.Lambda,
    ast.Starred,
    ast.NamedExpr,
    ast.arguments,
    ast.arg,
    ast.keyword,
    ast.alias,
    # Operators
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.MatMult,
    ast.LShift,
    ast.RShift,
    ast.BitOr,
    ast.BitXor,
    ast.BitAnd,
    ast.UAdd,
    ast.USub,
    ast.Not,
    ast.Invert,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.In,
    ast.NotIn,
)

# Inside str.format("..."), only bare positional or simple alphanumeric field
# names are permitted — never attribute (`.`) or index (`[`) traversal.
_SAFE_FORMAT_FIELD_NAME_RE = re.compile(r"^[0-9A-Za-z_]*$")


@dataclass(frozen=True)
class PureMathCheck:
    """Result of static AST inspection for pure-math auto-approval."""

    is_pure_math: bool
    reason: str = ""


@dataclass(frozen=True)
class PureMathExecOutcome:
    """Outcome from the built-in isolated pure-math sandbox."""

    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    timed_out: bool = False
    error: str = ""
    mode: str = "builtin_pure_math_subprocess"


def _is_allowed_module_path(module_name: str) -> bool:
    name = (module_name or "").strip()
    if not name or name.startswith(".") or ".." in name:
        return False
    parts = name.split(".")
    if any(not p or p.startswith("_") for p in parts):
        return False
    for forbidden in _FORBIDDEN_MODULE_PREFIXES:
        if name == forbidden or name.startswith(forbidden + "."):
            return False
    root = parts[0]
    if root in _PURE_STDLIB_ROOTS:
        return True
    for allowed in _ALLOWED_SCIENTIFIC_MODULES:
        if name == allowed or name.startswith(allowed + "."):
            return True
    return False


def _is_safe_format_literal(template: str) -> bool:
    """Verify a literal format string uses no attribute/subscript traversal."""
    import string as _string

    try:
        parsed = list(_string.Formatter().parse(template))
    except ValueError:
        return False
    for _literal_text, field_name, format_spec, _conversion in parsed:
        if field_name is not None:
            if not _SAFE_FORMAT_FIELD_NAME_RE.match(field_name) or "__" in field_name:
                return False
        if format_spec and ("{" in format_spec or "}" in format_spec):
            # Nested format specs can carry fields too; verify recursively.
            if not _is_safe_format_literal(format_spec):
                return False
    return True


def _literal_int(node: ast.AST) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _literal_int(node.operand)
        return -inner if inner is not None else None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _literal_int(node.operand)
    return None


def inspect_pure_math_python(code: str) -> PureMathCheck:
    """Fail-closed static AST check proving *code* is pure read-only math."""
    if not isinstance(code, str) or not code.strip():
        return PureMathCheck(False, "empty code")
    if len(code) > MAX_PURE_MATH_CODE_CHARS:
        return PureMathCheck(False, f"code length exceeds {MAX_PURE_MATH_CODE_CHARS} chars")
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        return PureMathCheck(False, f"syntax error: {exc.msg}")

    # Collect safe direct literal str.format(...) Attribute nodes so we can
    # allow ``"{:.4f}".format(x)`` while blocking arbitrary ``.format``.
    safe_format_attr_ids: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"
            and isinstance(node.func.value, ast.Constant)
            and isinstance(node.func.value.value, str)
            and _is_safe_format_literal(node.func.value.value)
        ):
            safe_format_attr_ids.add(id(node.func))

    node_count = 0
    for node in ast.walk(tree):
        node_count += 1
        if node_count > MAX_PURE_MATH_AST_NODES:
            return PureMathCheck(False, f"AST exceeds {MAX_PURE_MATH_AST_NODES} nodes")
        if not isinstance(node, _ALLOWED_AST_NODES):
            return PureMathCheck(False, f"disallowed syntax: {type(node).__name__}")

        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _is_allowed_module_path(alias.name):
                    return PureMathCheck(False, f"disallowed import: {alias.name}")
                if alias.asname and (
                    alias.asname.startswith("__") or alias.asname in _FORBIDDEN_NAMES_AND_ATTRS
                ):
                    return PureMathCheck(False, f"disallowed alias: {alias.asname}")

        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                return PureMathCheck(False, "relative import not allowed")
            mod = node.module or ""
            is_scipy_root = mod == "scipy"
            if not is_scipy_root and not _is_allowed_module_path(mod):
                return PureMathCheck(False, f"disallowed import: {mod}")
            for alias in node.names:
                if alias.name == "*":
                    if mod not in _WILDCARD_ALLOWED_MODULES:
                        return PureMathCheck(False, f"wildcard import not allowed from {mod}")
                    continue
                if alias.name.startswith("_") or alias.name in _FORBIDDEN_NAMES_AND_ATTRS:
                    return PureMathCheck(False, f"disallowed imported symbol: {mod}.{alias.name}")
                if not _is_allowed_module_path(f"{mod}.{alias.name}"):
                    return PureMathCheck(False, f"disallowed submodule: {mod}.{alias.name}")
                if alias.asname and (
                    alias.asname.startswith("__") or alias.asname in _FORBIDDEN_NAMES_AND_ATTRS
                ):
                    return PureMathCheck(False, f"disallowed alias: {alias.asname}")

        elif isinstance(node, ast.Attribute):
            if not isinstance(node.ctx, ast.Load):
                return PureMathCheck(False, "attribute mutation/deletion not allowed")
            if node.attr.startswith("_"):
                return PureMathCheck(False, f"private/dunder attribute not allowed: {node.attr}")
            if node.attr in _FORBIDDEN_NAMES_AND_ATTRS:
                return PureMathCheck(False, f"disallowed attribute: {node.attr}")
            if node.attr == "format" and id(node) not in safe_format_attr_ids:
                return PureMathCheck(False, "unsafe .format() usage not allowed")

        elif isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in _FORBIDDEN_NAMES_AND_ATTRS:
                return PureMathCheck(False, f"disallowed identifier: {node.id}")

        elif isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                return PureMathCheck(False, "function decorators not allowed")
            if node.name.startswith("__") or node.name in _FORBIDDEN_NAMES_AND_ATTRS:
                return PureMathCheck(False, f"disallowed function name: {node.name}")

        elif isinstance(node, ast.arg):
            if node.arg.startswith("__") or node.arg in _FORBIDDEN_NAMES_AND_ATTRS:
                return PureMathCheck(False, f"disallowed parameter name: {node.arg}")

        elif isinstance(node, ast.keyword):
            if node.arg and (
                node.arg.startswith("__") or node.arg in _FORBIDDEN_NAMES_AND_ATTRS
            ):
                return PureMathCheck(False, f"disallowed keyword arg: {node.arg}")

        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if not isinstance(target, (ast.Name, ast.Subscript)):
                    return PureMathCheck(False, "only local variable/item deletion is allowed")

        elif isinstance(node, ast.AugAssign):
            if isinstance(node.op, ast.Pow):
                exp_val = _literal_int(node.value)
                if exp_val is not None and abs(exp_val) > _MAX_SAFE_INT_EXPONENT:
                    return PureMathCheck(False, f"exponent too large: {exp_val}")
            elif isinstance(node.op, ast.LShift):
                shift_val = _literal_int(node.value)
                if shift_val is not None and shift_val > 1024:
                    return PureMathCheck(False, f"bit shift too large: {shift_val}")

        elif isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Pow):
                exp_val = _literal_int(node.right)
                if exp_val is not None and abs(exp_val) > _MAX_SAFE_INT_EXPONENT:
                    return PureMathCheck(False, f"exponent too large: {exp_val}")
            elif isinstance(node.op, ast.LShift):
                shift_val = _literal_int(node.right)
                if shift_val is not None and shift_val > 1024:
                    return PureMathCheck(False, f"bit shift too large: {shift_val}")
            elif isinstance(node.op, ast.Mult):
                # Guard obvious literal sequence repetition bombs like "a" * 10**8
                left_n = _literal_int(node.left)
                right_n = _literal_int(node.right)
                if (
                    isinstance(node.left, (ast.Constant, ast.List, ast.Tuple))
                    and not isinstance(getattr(node.left, "value", None), (int, float, complex))
                    and right_n is not None
                    and right_n > _MAX_SAFE_REPEAT_LEN
                ) or (
                    isinstance(node.right, (ast.Constant, ast.List, ast.Tuple))
                    and not isinstance(getattr(node.right, "value", None), (int, float, complex))
                    and left_n is not None
                    and left_n > _MAX_SAFE_REPEAT_LEN
                ):
                    return PureMathCheck(False, "sequence repetition too large")

    return PureMathCheck(True, "")


def is_safe_pure_math_exec(args: dict[str, Any] | None) -> bool:
    """Return True iff an ``exec`` tool call is verified read-only pure-math Python."""
    if not isinstance(args, dict):
        return False
    raw_lang = str(args.get("language") or "python").strip().lower()
    if raw_lang not in _PYTHON_LANG_ALIASES:
        return False
    code = args.get("code")
    if not isinstance(code, str) or not code.strip():
        return False
    stdin = args.get("stdin")
    if stdin is not None:
        if not isinstance(stdin, str) or len(stdin.encode("utf-8")) > MAX_PURE_MATH_STDIN_BYTES:
            return False
    return inspect_pure_math_python(code).is_pure_math


class _BoundedStringIO(io.StringIO):
    """In-memory text buffer capped at *max_chars* to bound stdout/stderr."""

    def __init__(self, max_chars: int) -> None:
        super().__init__()
        self._max_chars = max(256, int(max_chars))
        self._written = 0
        self._truncated = False

    def write(self, s: str) -> int:
        if not isinstance(s, str):
            s = str(s)
        remaining = self._max_chars - self._written
        if remaining <= 0:
            self._truncated = True
            return len(s)
        if len(s) > remaining:
            super().write(s[:remaining])
            self._written += remaining
            self._truncated = True
            return len(s)
        super().write(s)
        self._written += len(s)
        return len(s)

    def render(self) -> str:
        text = self.getvalue()
        if self._truncated:
            text += "\n... (output truncated)"
        return text


def _safe_pow(base: Any, exp: Any, mod: Any = None) -> Any:
    if mod is not None:
        return builtins.pow(base, exp, mod)
    if (
        isinstance(base, int)
        and not isinstance(base, bool)
        and isinstance(exp, int)
        and not isinstance(exp, bool)
    ):
        if abs(exp) > _MAX_SAFE_INT_EXPONENT:
            raise OverflowError("Exponent exceeds pure-math sandbox limit")
        if exp > 0 and abs(base) > 1 and base.bit_length() * exp > _MAX_SAFE_INT_RESULT_BITS:
            raise OverflowError("Integer power result exceeds pure-math sandbox bit limit")
    return builtins.pow(base, exp)


def _safe_range(*args: Any) -> range:
    r = builtins.range(*args)
    if len(r) > _MAX_SAFE_RANGE_LEN:
        raise OverflowError(f"range() size exceeds pure-math sandbox limit ({_MAX_SAFE_RANGE_LEN})")
    return r


def _safe_import(
    name: str,
    _globals: dict[str, Any] | None = None,
    _locals: dict[str, Any] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> Any:
    if level != 0:
        raise ImportError("Relative imports are not allowed in pure-math sandbox")
    is_scipy_from = name == "scipy" and bool(fromlist)
    if not is_scipy_from and not _is_allowed_module_path(name):
        raise ImportError(f"Module {name!r} is not allowed in pure-math sandbox")
    if fromlist:
        for item in fromlist:
            if item == "*":
                if name not in _WILDCARD_ALLOWED_MODULES:
                    raise ImportError(f"Wildcard import from {name!r} is not allowed")
                continue
            if not isinstance(item, str) or item.startswith("_") or item in _FORBIDDEN_NAMES_AND_ATTRS:
                raise ImportError(f"Symbol {name}.{item} is not allowed in pure-math sandbox")
            if not _is_allowed_module_path(f"{name}.{item}"):
                raise ImportError(f"Submodule {name}.{item} is not allowed in pure-math sandbox")
    return builtins.__import__(name, {}, {}, fromlist, 0)


class _SafePowTransformer(ast.NodeTransformer):
    """Route ``**`` through ``pow(...)`` so runtime int-exponent bombs fail fast."""

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, ast.Pow):
            return ast.copy_location(
                ast.Call(
                    func=ast.Name(id="pow", ctx=ast.Load()),
                    args=[node.left, node.right],
                    keywords=[],
                ),
                node,
            )
        return node


def build_restricted_builtins(stdout_buf: _BoundedStringIO) -> dict[str, Any]:
    """Construct the minimal pure-math ``__builtins__`` dictionary."""

    def _safe_print(*args: Any, sep: str = " ", end: str = "\n", file: Any = None, flush: bool = False) -> None:
        # Ignore any untrusted ``file=`` target — always write to captured stdout.
        text = sep.join(str(a) for a in args) + end
        stdout_buf.write(text)

    return {
        "__import__": _safe_import,
        "abs": builtins.abs,
        "all": builtins.all,
        "any": builtins.any,
        "bin": builtins.bin,
        "bool": builtins.bool,
        "chr": builtins.chr,
        "complex": builtins.complex,
        "dict": builtins.dict,
        "divmod": builtins.divmod,
        "enumerate": builtins.enumerate,
        "filter": builtins.filter,
        "float": builtins.float,
        "frozenset": builtins.frozenset,
        "hex": builtins.hex,
        "int": builtins.int,
        "isinstance": builtins.isinstance,
        "len": builtins.len,
        "list": builtins.list,
        "map": builtins.map,
        "max": builtins.max,
        "min": builtins.min,
        "next": builtins.next,
        "oct": builtins.oct,
        "ord": builtins.ord,
        "pow": _safe_pow,
        "print": _safe_print,
        "range": _safe_range,
        "repr": builtins.repr,
        "reversed": builtins.reversed,
        "round": builtins.round,
        "set": builtins.set,
        "slice": builtins.slice,
        "sorted": builtins.sorted,
        "str": builtins.str,
        "sum": builtins.sum,
        "tuple": builtins.tuple,
        "zip": builtins.zip,
        "True": True,
        "False": False,
        "None": None,
        # Safe exception classes for isinstance/assert diagnostics
        "ArithmeticError": ArithmeticError,
        "AssertionError": AssertionError,
        "OverflowError": OverflowError,
        "TypeError": TypeError,
        "ValueError": ValueError,
        "ZeroDivisionError": ZeroDivisionError,
    }


def _execute_verified_code_sync(
    code: str,
    *,
    timeout_s: float,
    max_output_chars: int,
    stdin: str = "",
    use_trace_guard: bool = True,
) -> PureMathExecOutcome:
    """Execute already-verified pure-math code synchronously in a restricted dict."""
    check = inspect_pure_math_python(code)
    if not check.is_pure_math:
        return PureMathExecOutcome(
            exit_code=1,
            error=f"Pure-math sandbox rejected code: {check.reason}",
            mode="builtin_pure_math_inprocess" if use_trace_guard else "builtin_pure_math_subprocess",
        )

    if hasattr(sys, "set_int_max_str_digits"):
        with suppress(ValueError):
            sys.set_int_max_str_digits(4300)

    stdout_buf = _BoundedStringIO(max_output_chars)
    stderr_buf = _BoundedStringIO(max_output_chars)
    tree = _SafePowTransformer().visit(ast.parse(code, mode="exec"))
    ast.fix_missing_locations(tree)
    compiled = compile(tree, "<pure_math>", "exec")
    namespace: dict[str, Any] = {
        "__builtins__": build_restricted_builtins(stdout_buf),
        "__name__": "__main__",
    }
    mode = "builtin_pure_math_inprocess" if use_trace_guard else "builtin_pure_math_subprocess"

    if not use_trace_guard:
        # Subprocess mode: child process owns sys.stdin/stdout/stderr and parent enforces hard kill.
        orig_stdin, orig_stdout, orig_stderr = sys.stdin, sys.stdout, sys.stderr
        try:
            sys.stdin = io.StringIO(stdin)
            sys.stdout = stdout_buf
            sys.stderr = stderr_buf
            builtins.exec(compiled, namespace, namespace)  # nosec B102 — AST-verified pure-math sandbox
            return PureMathExecOutcome(
                stdout=stdout_buf.render(),
                stderr=stderr_buf.render(),
                exit_code=0,
                mode=mode,
            )
        except Exception:
            tb = traceback.format_exc()
            stderr_buf.write(tb)
            return PureMathExecOutcome(
                stdout=stdout_buf.render(),
                stderr=stderr_buf.render(),
                exit_code=1,
                mode=mode,
            )
        finally:
            sys.stdin, sys.stdout, sys.stderr = orig_stdin, orig_stdout, orig_stderr

    # In-process fallback (frozen binary / no subprocess): bounded worker thread
    # with sys.settrace step & wall-clock guard.
    class _PureMathTimeout(BaseException):
        pass

    result_holder: list[PureMathExecOutcome] = []
    deadline = time.monotonic() + max(0.5, float(timeout_s))

    def _worker() -> None:
        steps = 0

        def _tracer(frame: Any, event: str, _arg: Any) -> Any:
            nonlocal steps
            if event == "line":
                steps += 1
                if steps > _MAX_INPROCESS_TRACE_STEPS or time.monotonic() > deadline:
                    raise _PureMathTimeout("Pure-math execution exceeded time/step limit")
            return _tracer

        sys.settrace(_tracer)
        try:
            builtins.exec(compiled, namespace, namespace)  # nosec B102 — AST-verified pure-math sandbox
            result_holder.append(
                PureMathExecOutcome(
                    stdout=stdout_buf.render(),
                    stderr=stderr_buf.render(),
                    exit_code=0,
                    mode=mode,
                )
            )
        except _PureMathTimeout:
            result_holder.append(
                PureMathExecOutcome(
                    stdout=stdout_buf.render(),
                    stderr=stderr_buf.render(),
                    exit_code=124,
                    timed_out=True,
                    mode=mode,
                )
            )
        except Exception:
            stderr_buf.write(traceback.format_exc())
            result_holder.append(
                PureMathExecOutcome(
                    stdout=stdout_buf.render(),
                    stderr=stderr_buf.render(),
                    exit_code=1,
                    mode=mode,
                )
            )
        finally:
            sys.settrace(None)

    thread = threading.Thread(target=_worker, name="pure-math-sandbox", daemon=True)
    thread.start()
    thread.join(timeout=max(0.5, float(timeout_s)) + 0.25)
    if thread.is_alive() or not result_holder:
        return PureMathExecOutcome(
            stdout=stdout_buf.render(),
            stderr=stderr_buf.render(),
            exit_code=124,
            timed_out=True,
            mode=mode,
        )
    return result_holder[0]


def run_pure_math_inprocess(
    code: str,
    *,
    timeout_s: float = 10.0,
    max_output_chars: int = 10_000,
    stdin: str = "",
) -> PureMathExecOutcome:
    """Run verified pure-math code in a trace-bounded worker thread (frozen fallback)."""
    return _execute_verified_code_sync(
        code,
        timeout_s=min(float(timeout_s), MAX_PURE_MATH_TIMEOUT_S),
        max_output_chars=max_output_chars,
        stdin=stdin,
        use_trace_guard=True,
    )


def _child_main_from_stdin() -> None:
    """Entry point invoked inside the isolated pure-math child process."""
    orig_stdout = sys.stdout
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw)
    except Exception as exc:
        orig_stdout.write(json.dumps({"exit_code": 1, "error": f"invalid payload: {exc}"}))
        return

    # Remove empty/cwd path entries so workspace files can never shadow stdlib/math libs.
    cwd = os.getcwd()
    sys.path = [p for p in sys.path if p and os.path.abspath(p) != os.path.abspath(cwd)]

    # Best-effort CPU rlimit on POSIX; parent also enforces hard wall-clock kill.
    if os.name != "nt":
        with suppress(Exception):
            import resource

            cpu_s = max(2, int(payload.get("timeout_s") or 15) + 1)
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 2))

    outcome = _execute_verified_code_sync(
        str(payload.get("code") or ""),
        timeout_s=float(payload.get("timeout_s") or 15.0),
        max_output_chars=int(payload.get("max_output_chars") or 10_000),
        stdin=str(payload.get("stdin") or ""),
        use_trace_guard=False,
    )
    orig_stdout.write(
        json.dumps(
            {
                "stdout": outcome.stdout,
                "stderr": outcome.stderr,
                "exit_code": outcome.exit_code,
                "timed_out": outcome.timed_out,
                "error": outcome.error,
            },
            ensure_ascii=False,
        )
    )
    orig_stdout.flush()


def _minimal_child_env() -> dict[str, str]:
    """Build a zero-secret minimal environment for the isolated child process."""
    env: dict[str, str] = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "MPLBACKEND": "Agg",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    }
    keep = (
        ("SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATH")
        if sys.platform == "win32"
        else ("PATH", "LANG", "LC_ALL", "TMPDIR")
    )
    for key in keep:
        val = os.environ.get(key)
        if val:
            env[key] = val
    return env


async def _kill_child_tree(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    if sys.platform != "win32":
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
        return
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/PID",
            str(process.pid),
            "/T",
            "/F",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(killer.wait(), timeout=5.0)
    except OSError:
        with suppress(ProcessLookupError):
            process.kill()


def _can_spawn_bundled_python() -> bool:
    if getattr(sys, "frozen", False):
        return False
    exe = getattr(sys, "executable", "")
    return bool(exe and Path(exe).is_file())


async def run_pure_math_python_async(
    code: str,
    *,
    timeout_s: float = MAX_PURE_MATH_AUTO_TIMEOUT_S,
    max_output_chars: int = 10_000,
    stdin: str = "",
) -> PureMathExecOutcome:
    """Run verified pure-math Python in an isolated built-in runtime.

    Prefers an isolated child process using Lucern's own bundled Python
    interpreter (so ``sympy``/``fractions``/``numpy``/``scipy`` always work
    even without host Python on ``PATH``, with hard OS kill on timeout and zero
    secrets in env). Automatically falls back to the trace-bounded in-process
    worker thread when running inside a frozen binary or if spawning fails.
    """
    check = inspect_pure_math_python(code)
    if not check.is_pure_math:
        return PureMathExecOutcome(
            exit_code=1,
            error=f"Pure-math sandbox rejected code: {check.reason}",
        )

    bounded_timeout = max(1.0, min(float(timeout_s), MAX_PURE_MATH_TIMEOUT_S))
    if not _can_spawn_bundled_python():
        return await asyncio.to_thread(
            run_pure_math_inprocess,
            code,
            timeout_s=bounded_timeout,
            max_output_chars=max_output_chars,
            stdin=stdin,
        )

    package_root = str(Path(__file__).resolve().parents[2])
    harness = (
        "import sys; "
        f"p = {package_root!r}; "
        "sys.path.insert(0, p) if p not in sys.path else None; "
        "from deeptutor.core.pure_math_sandbox import _child_main_from_stdin; "
        "_child_main_from_stdin()"
    )
    payload_bytes = json.dumps(
        {
            "code": code,
            "stdin": stdin,
            "timeout_s": bounded_timeout,
            "max_output_chars": max_output_chars,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    process: asyncio.subprocess.Process | None = None
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            harness,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tempfile.gettempdir(),
            env=_minimal_child_env(),
            start_new_session=sys.platform != "win32",
        )
    except OSError:
        return await asyncio.to_thread(
            run_pure_math_inprocess,
            code,
            timeout_s=bounded_timeout,
            max_output_chars=max_output_chars,
            stdin=stdin,
        )

    try:
        raw_out, raw_err = await asyncio.wait_for(
            process.communicate(input=payload_bytes),
            timeout=bounded_timeout,
        )
    except asyncio.TimeoutError:
        await _kill_child_tree(process)
        with suppress(Exception):
            await asyncio.wait_for(process.wait(), timeout=3.0)
        return PureMathExecOutcome(
            exit_code=124,
            timed_out=True,
            mode="builtin_pure_math_subprocess",
        )
    except asyncio.CancelledError:
        await _kill_child_tree(process)
        with suppress(Exception):
            await asyncio.wait_for(process.wait(), timeout=3.0)
        raise

    out_text = (raw_out or b"").decode("utf-8", errors="replace").strip()
    err_text = (raw_err or b"").decode("utf-8", errors="replace").strip()
    if out_text:
        try:
            data = json.loads(out_text)
            if isinstance(data, dict):
                return PureMathExecOutcome(
                    stdout=str(data.get("stdout") or ""),
                    stderr=str(data.get("stderr") or ""),
                    exit_code=int(data.get("exit_code") or 0),
                    timed_out=bool(data.get("timed_out", False)),
                    error=str(data.get("error") or ""),
                    mode="builtin_pure_math_subprocess",
                )
        except json.JSONDecodeError:
            pass
    return PureMathExecOutcome(
        stdout=out_text,
        stderr=err_text,
        exit_code=process.returncode if process.returncode is not None else 1,
        error="" if process.returncode == 0 else (err_text or "pure-math sandbox child failed"),
        mode="builtin_pure_math_subprocess",
    )


__all__ = [
    "MAX_PURE_MATH_AUTO_TIMEOUT_S",
    "MAX_PURE_MATH_CODE_CHARS",
    "PureMathCheck",
    "PureMathExecOutcome",
    "build_restricted_builtins",
    "inspect_pure_math_python",
    "is_safe_pure_math_exec",
    "run_pure_math_inprocess",
    "run_pure_math_python_async",
]
