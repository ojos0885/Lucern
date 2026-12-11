"""Round 67 P1.1 (Q7): Deterministic Sandboxed Python Code Grader (`code_unit_test`).

Grades Python algorithm / CS coding exercises deterministically by:
1. Stripping optional markdown code fences and parsing student code with ``ast.parse``.
2. Enforcing a strict AST security policy blocking OS/network/filesystem/process imports,
   dangerous builtins (``open``, ``eval``, ``exec``, ``compile``, ``__import__``, etc.),
   and dunder reflection attributes (``__subclasses__``, ``__globals__``, ``__builtins__``).
3. Executing student code only in a system sandbox, using isolated Python with
   private temporary storage and a hard ``2.0s`` timeout, running explicit ``assert`` tests
   and/or comparing against the reference ``def`` across deterministic edge + sample inputs.
4. Returning ``GradeResult(True, "code_unit_test")`` (deterministic verified mastery!) when
   all tests pass, or ``GradeResult(False, "code_unit_test", details={"counterexample": ...})``
   with the exact failing input, expected output, and actual output / exception.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from threading import BoundedSemaphore
from typing import Any

from deeptutor.services.sandbox.backends import BwrapBackend
from deeptutor.services.sandbox.spec import ExecRequest, Mount

from .grading import GradeResult

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        "bisect",
        "collections",
        "copy",
        "dataclasses",
        "decimal",
        "fractions",
        "functools",
        "heapq",
        "itertools",
        "math",
        "operator",
        "re",
        "statistics",
        "string",
        "typing",
    }
)

BLOCKED_CALLS: frozenset[str] = frozenset(
    {
        "__import__",
        "breakpoint",
        "compile",
        "delattr",
        "eval",
        "exec",
        "getattr",
        "globals",
        "input",
        "locals",
        "memoryview",
        "open",
        "setattr",
        "vars",
    }
)

ALLOWED_DUNDERS: frozenset[str] = frozenset(
    {
        "__ge__",
        "__gt__",
        "__hash__",
        "__init__",
        "__iter__",
        "__le__",
        "__len__",
        "__lt__",
        "__next__",
        "__repr__",
        "__str__",
    }
)

_FENCE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_CODE_HINT_RE = re.compile(r"(?:^\s*def\s+[A-Za-z_]\w*\s*\(|^\s*class\s+[A-Za-z_]\w*|^\s*assert\s+|\blambda\b)", re.MULTILINE)
_QUESTION_CODE_RE = re.compile(
    r"(?:\bpython\b|\bdef\s+[A-Za-z_]\w*\s*\(|编写.*函数|实现.*函数|implement\s+(?:a\s+)?function)",
    re.IGNORECASE,
)
_MAX_AST_NODES = 2200
_GRADING_SLOTS = BoundedSemaphore(2)


class _GraderSandbox(BwrapBackend):
    _RO_SYSTEM_DIRS = ("/usr", "/usr/local", "/bin", "/lib", "/lib64")


def _sandbox_argv(payload_dir: Path) -> list[str] | None:
    if not sys.platform.startswith("linux"):
        return None
    bwrap = shutil.which("bwrap")
    python = shutil.which("python3", path=BwrapBackend._DEFAULT_PATH)
    if not bwrap or not python:
        return None
    backend = _GraderSandbox(bwrap_path=bwrap, inherit_virtualenv=False)
    request = ExecRequest.of_argv(
        [python, "-I", "-S", "-B", "/grade/_runner.py", "/grade/_payload.json"],
        workdir="/tmp",  # inside the private sandbox mount
        mounts=(Mount(str(payload_dir), "/grade"),),
    )
    return backend._build_argv(request)


def extract_python_code(raw: str) -> str:
    """Extract Python code from optional fenced markdown or raw source."""
    text = (raw or "").strip()
    if not text:
        return ""
    matches = _FENCE_RE.findall(text)
    if matches:
        return "\n\n".join(m.strip() for m in matches if m.strip()).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


def looks_like_python_code_task(expected: str, student_code: str, question: str = "") -> bool:
    """Return True only when the submission and task clearly represent Python code."""
    stu = extract_python_code(student_code)
    exp = extract_python_code(expected)
    if not stu:
        return False
    stu_has_code = bool(
        re.search(r"^\s*(?:def|class)\s+[A-Za-z_]\w*", stu, re.MULTILINE)
        or ("```python" in (student_code or "").lower())
        or re.search(r"^\s*return\b", stu, re.MULTILINE)
        or re.search(r"\blambda\b\s*[^:]*:", stu)
    )
    if not stu_has_code:
        return False
    exp_has_code = bool(_CODE_HINT_RE.search(exp) or "```python" in (expected or "").lower())
    q_has_code = bool(_QUESTION_CODE_RE.search(question or ""))
    return exp_has_code or q_has_code


def audit_python_ast(source: str, *, allow_assert: bool = True) -> str | None:
    """Validate syntax and block sandbox-escaping imports, calls, and dunder reflection."""
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        line_info = f" (line {exc.lineno})" if exc.lineno else ""
        return f"SyntaxError{line_info}: {exc.msg}"

    node_count = 0
    for node in ast.walk(tree):
        node_count += 1
        if node_count > _MAX_AST_NODES:
            return "PolicyViolation: code exceeds maximum AST complexity limit"

        if isinstance(node, ast.Import):
            for alias in node.names:
                root = (alias.name or "").split(".", 1)[0]
                if root not in ALLOWED_IMPORTS:
                    return f"PolicyViolation: import '{alias.name}' is blocked in sandbox"
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                return "PolicyViolation: relative imports are blocked in sandbox"
            root = (node.module or "").split(".", 1)[0]
            if root not in ALLOWED_IMPORTS:
                return f"PolicyViolation: import from '{node.module}' is blocked in sandbox"
        elif isinstance(node, ast.Assert) and not allow_assert:
            return "PolicyViolation: assert not permitted here"
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in {
            "__eq__",
            "__ne__",
            "__format__",
        }:
            return f"PolicyViolation: custom {node.name} is unavailable in the code grader"
        elif isinstance(node, ast.Attribute) and node.attr in {
            "format",
            "format_map",
            "__eq__",
            "__ne__",
        }:
            return (
                "PolicyViolation: string formatting methods and custom comparators are unavailable"
            )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
                return f"PolicyViolation: call to builtin '{node.func.id}()' is blocked in sandbox"
            if isinstance(node.func, ast.Attribute) and node.func.attr in BLOCKED_CALLS:
                return f"PolicyViolation: call to '{node.func.attr}()' is blocked in sandbox"
        elif isinstance(node, ast.Attribute):
            attr = node.attr or ""
            if attr.startswith("__") and attr.endswith("__") and attr not in ALLOWED_DUNDERS:
                return f"PolicyViolation: dunder attribute '{attr}' is blocked in sandbox"
        elif isinstance(node, ast.Name):
            if node.id in {"__builtins__", "__loader__", "__spec__", "__package__", "__file__"}:
                return f"PolicyViolation: identifier '{node.id}' is blocked in sandbox"

    return None


def _split_reference_code(expected_src: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Split reference code into definitions and structured assertions ``(full_src, lhs_src, rhs_src)``."""
    try:
        tree = ast.parse(expected_src, mode="exec")
    except SyntaxError:
        return "", []

    def_nodes: list[ast.stmt] = []
    assert_specs: list[tuple[str, str, str]] = []
    for stmt in tree.body:
        if isinstance(stmt, ast.Assert):
            full_s = ast.get_source_segment(expected_src, stmt) or ast.unparse(stmt)
            test = stmt.test
            if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq) and len(test.comparators) == 1:
                lhs_s = ast.get_source_segment(expected_src, test.left) or ast.unparse(test.left)
                rhs_s = ast.get_source_segment(expected_src, test.comparators[0]) or ast.unparse(test.comparators[0])
                assert_specs.append((full_s, lhs_s, rhs_s))
            else:
                expr_s = ast.get_source_segment(expected_src, test) or ast.unparse(test)
                assert_specs.append((full_s, expr_s, "True"))
        else:
            def_nodes.append(stmt)

    mod = ast.Module(body=def_nodes, type_ignores=[])
    defs_src = ast.unparse(mod) if def_nodes else ""
    return defs_src, assert_specs


def _candidate_arg_pools(param_names):
    pools = []
    for raw_name in param_names:
        name = raw_name.lower()
        if any(
            tok in name
            for tok in (
                "nums",
                "arr",
                "items",
                "lst",
                "seq",
                "values",
                "scores",
                "prices",
                "weights",
            )
        ):
            pools.append(
                [[], [0], [1], [-1], [3, 1, 2], [-2, 0, 4, -1], [2, 2, 2], [1, 2, 3, 4, 5]]
            )
        elif (
            any(tok in name for tok in ("s", "str", "text", "word", "chars", "pattern"))
            and name != "start"
        ):
            pools.append(["", "a", "ab", "aba", "abba", "racecar", "hello world", "a1b2"])
        elif any(tok in name for tok in ("grid", "matrix", "board")):
            pools.append([[[1]], [[1, 2], [3, 4]], [[0, 1], [1, 0]]])
        else:
            pools.append([0, 1, -1, 2, 3, 5, 10, -4, [1, 2, 3], "aba"])
    return pools


def _build_arg_tuples(names):
    arity = len(names)
    if not arity:
        return [()]
    pools = _candidate_arg_pools(names)
    if arity == 1:
        return [(v,) for v in pools[0]]
    if arity == 2:
        cases = []
        p0, p1 = pools[0][:6], pools[1][:6]
        for a in p0:
            for b in p1[:3]:
                cases.append((a, b))
        return cases[:16]
    if arity == 3:
        cases = []
        for i in range(min(6, len(pools[0]))):
            cases.append((pools[0][i], pools[1][i % len(pools[1])], pools[2][i % len(pools[2])]))
        return cases
    return [tuple(p[0] for p in pools)]


_CASE_RUNNER = r"""
import builtins
import json
import sys

ALLOWED_IMPORTS = {
    "bisect", "collections", "copy", "dataclasses", "decimal", "fractions",
    "functools", "heapq", "itertools", "math", "operator", "re",
    "statistics", "string", "typing",
}
_ORIG_IMPORT = builtins.__import__

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = (name or "").split(".", 1)[0]
    if level or root not in ALLOWED_IMPORTS:
        raise ImportError(f"Import '{name}' is blocked in sandbox")
    return _ORIG_IMPORT(name, globals, locals, fromlist, level)

SAFE_BUILTINS = {
    k: getattr(builtins, k)
    for k in (
        "abs", "all", "any", "ascii", "bin", "bool", "bytes", "callable", "chr",
        "complex", "dict", "divmod", "enumerate", "filter", "float", "format",
        "frozenset", "hash", "hex", "int", "isinstance", "issubclass", "iter",
        "len", "list", "map", "max", "min", "next", "object", "oct", "ord",
        "pow", "property", "range", "repr", "reversed", "round", "set",
        "slice", "sorted", "str", "sum", "super", "tuple", "type", "zip",
        "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
        "ZeroDivisionError", "RuntimeError", "StopIteration", "AssertionError",
        "True", "False", "None",
    )
    if hasattr(builtins, k.strip())
}
SAFE_BUILTINS["__import__"] = _safe_import
SAFE_BUILTINS["print"] = lambda *args, **kwargs: None


def _plain(value, depth=0):
    if depth > 12:
        raise ValueError("Result nesting exceeds the grading limit")
    kind = type(value)
    if kind in (bool, int, float, str, type(None)):
        if kind is str and len(value) > 1000:
            raise ValueError("Result string exceeds the grading limit")
        return int(value) if kind is float and value.is_integer() else value
    if kind in (list, tuple, set, frozenset, dict) and len(value) <= 150:
        if kind is dict:
            items = [[_plain(k, depth+1), _plain(v, depth+1)] for k,v in value.items()]
            return {"dict": sorted(items, key=lambda kv: json.dumps(kv[0], sort_keys=True))}
        items = [_plain(v, depth+1) for v in value]
        if kind in (set, frozenset):
            items.sort(key=lambda v: json.dumps(v, sort_keys=True))
            return {"set": items}
        return items if kind is list else {"tuple": items}
    raise ValueError("Only bounded plain result values can be compared")

def run_cases(payload):
    namespace = {"__builtins__": dict(SAFE_BUILTINS)}
    expressions = payload["expressions"]
    try:
        exec(compile(payload["source"], "<exercise>", "exec"), namespace, namespace)
    except Exception as exc:
        return [{"error": type(exc).__name__}] * len(expressions)
    outputs = []
    for expression in expressions:
        try:
            plain = _plain(eval(compile(expression, "<case>", "eval"), namespace, namespace))
            canonical = json.dumps(plain, ensure_ascii=False, allow_nan=False, sort_keys=True)
            if len(canonical) > 2048:
                raise ValueError("Result is too large for grading")
            outputs.append({"value": canonical})
        except Exception as exc:
            outputs.append({"error": type(exc).__name__})
    return outputs
"""

_RUNNER_SCRIPT = (
    _CASE_RUNNER
    + """
import resource
import sys

def main():
    resource.setrlimit(resource.RLIMIT_AS, (128 * 1024**2, 128 * 1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024**2, 1024**2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with open(sys.argv[1], encoding="utf-8") as payload:
        print(json.dumps(run_cases(json.load(payload)), ensure_ascii=True))

if __name__ == "__main__":
    main()
"""
)


def _case_plan(reference, student, assertions):
    labels, expected, actual, optional = [], [], [], []

    def add(label, ref, submitted, can_skip):
        if len(labels) < 100:
            labels.append(label)
            expected.append(ref)
            actual.append(submitted)
            optional.append(can_skip)

    for _, lhs, rhs in assertions:
        add(lhs, rhs, lhs, False)

    def functions(source):
        return {
            item.name: item
            for item in ast.parse(source).body
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_")
        }

    ref_functions, student_functions = functions(reference), functions(student)
    for name, fn in ref_functions.items():
        student_name = name
        if name not in student_functions and len(ref_functions) == len(student_functions) == 1:
            student_name = next(iter(student_functions))
        for sample in _build_arg_tuples([arg.arg for arg in [*fn.args.posonlyargs, *fn.args.args]]):
            arg_text = ", ".join(repr(value) for value in sample)
            ref_expr, student_expr = f"{name}({arg_text})", f"{student_name}({arg_text})"
            add(student_expr, ref_expr, student_expr, True)
    return {
        "labels": labels,
        "optional": optional,
        "reference": {"source": reference, "expressions": expected},
        "student": {"source": student, "expressions": actual},
    }


def compare_case_results(plan, expected, actual):
    if (
        not isinstance(expected, list)
        or not isinstance(actual, list)
        or len(expected) != len(actual)
        or len(expected) != len(plan["labels"])
    ):
        return {"passed": None, "tests_run": 0, "error": "invalid_grading_output"}
    checked = 0
    for index, (wanted, got) in enumerate(zip(expected, actual, strict=True)):
        if not isinstance(wanted, dict) or "value" not in wanted:
            if plan["optional"][index]:
                continue
            return {"passed": None, "tests_run": checked, "error": "invalid_reference_assertion"}
        checked += 1
        if not isinstance(got, dict) or got.get("value") != wanted["value"]:
            value = got.get("value", got.get("error", "")) if isinstance(got, dict) else ""
            return {
                "passed": False,
                "tests_run": checked,
                "counterexample": {
                    "input": plan["labels"][index],
                    "expected": wanted["value"],
                    "actual": value,
                },
            }
    return {"passed": True if checked else None, "tests_run": checked}


def grade_python_code(
    expected: str,
    student_code: str,
    *,
    question: str = "",
    timeout_sec: float = 2.0,
    language: str = "zh",
) -> GradeResult | None:
    """Grade Python with OS isolation, or return None for ordinary rubric grading."""
    zh = (language or "zh").lower().startswith("zh")
    if not looks_like_python_code_task(expected, student_code, question=question):
        return None

    stu_src = extract_python_code(student_code)
    exp_src = extract_python_code(expected)

    policy_err = audit_python_ast(stu_src, allow_assert=True)
    if policy_err is not None:
        msg = (
            f"代码静态安全/语法检查未通过：{policy_err}"
            if zh
            else f"Code syntax or sandbox policy check failed: {policy_err}"
        )
        return GradeResult(
            False,
            "code_unit_test",
            feedback=msg,
            details={
                "policy_or_syntax_error": policy_err,
                "counterexample": {
                    "input": "<AST static check>",
                    "expected": "valid sandboxed Python",
                    "actual": policy_err,
                },
            },
        )

    ref_defs_src, assert_specs = _split_reference_code(exp_src)
    if not ref_defs_src and not assert_specs:
        return None

    ref_policy_err = audit_python_ast(exp_src, allow_assert=True)
    if ref_policy_err is not None:
        return None

    with tempfile.TemporaryDirectory(prefix="dt_py_sbx_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        argv = _sandbox_argv(tmp_path)
        if argv is None or not _GRADING_SLOTS.acquire(blocking=False):
            return None
        plan = _case_plan(ref_defs_src, stu_src, assert_specs)
        if not plan["labels"]:
            _GRADING_SLOTS.release()
            return None
        try:
            import time

            deadline = time.monotonic() + timeout_sec
            outputs = []
            # Each invocation receives only its own source and expressions. Each has a distinct mount.
            for role in ("reference", "student"):
                directory = tmp_path / role
                directory.mkdir()
                args = _sandbox_argv(directory)
                if not args:
                    return None
                (directory / "_runner.py").write_text(_RUNNER_SCRIPT, encoding="utf-8")
                (directory / "_payload.json").write_text(
                    json.dumps(plan[role], ensure_ascii=False), encoding="utf-8"
                )
                proc = subprocess.run(
                    args,
                    cwd=directory,
                    env={},
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=max(0.001, deadline - time.monotonic()),
                    check=False,
                )
                if proc.returncode:
                    return None
                outputs.append(json.loads(proc.stdout))
            parsed = compare_case_results(plan, *outputs)
        except (TypeError, ValueError):
            return None
        except subprocess.TimeoutExpired:
            msg = (
                f"代码运行超时（>{timeout_sec:.1f}s），请检查循环终止条件或是否存在死循环。"
                if zh
                else f"Code execution timed out (>{timeout_sec:.1f}s). Check loop termination conditions."
            )
            return GradeResult(
                False,
                "code_unit_test",
                feedback=msg,
                details={
                    "timeout": True,
                    "counterexample": {
                        "input": f"<execution > {timeout_sec:.1f}s>",
                        "expected": f"terminates within {timeout_sec:.1f}s",
                        "actual": "TimeoutExpired",
                    },
                },
            )
        except OSError:
            return None
        finally:
            _GRADING_SLOTS.release()

    if not isinstance(parsed, dict) or type(parsed.get("passed")) is not bool:
        return None

    tests_run = parsed.get("tests_run")
    if type(tests_run) is not int or tests_run < 0 or (parsed["passed"] and tests_run == 0):
        return None
    if parsed.get("passed") is True:
        fb = (
            f"Python 沙盒单元测试全部通过（共通过 {tests_run} 组边界与样本用例）！"
            if zh
            else f"All {tests_run} sandboxed Python unit test cases passed!"
        )
        return GradeResult(
            True,
            "code_unit_test",
            feedback=fb,
            details={"tests_run": tests_run, "counterexample": None},
        )

    ce = parsed.get("counterexample") if isinstance(parsed.get("counterexample"), dict) else None
    if ce:
        fb = (
            f"单元测试未通过：输入 `{ce.get('input')}` 时，期望输出 `{ce.get('expected')}`，实际得到 `{ce.get('actual')}`。"
            if zh
            else f"Unit test failed on `{ce.get('input')}`: expected `{ce.get('expected')}`, got `{ce.get('actual')}`."
        )
    else:
        fb = str(parsed.get("error") or ("单元测试未通过" if zh else "Unit test failed"))

    return GradeResult(
        False,
        "code_unit_test",
        feedback=fb,
        details={
            "tests_run": tests_run,
            "error": str(parsed.get("error") or ""),
            "counterexample": ce,
        },
    )


def build_pyodide_grading_harness(
    expected: str,
    student_code: str,
    *,
    question: str = "",
) -> dict[str, Any] | None:
    """WP-C2: Build an AST-audited, POSIX-free deterministic Python grading script
    for Windows/macOS execution inside the browser's opaque-origin Pyodide WASM iframe."""
    if not looks_like_python_code_task(expected, student_code, question=question):
        return None
    stu_src = extract_python_code(student_code)
    exp_src = extract_python_code(expected)
    if audit_python_ast(stu_src, allow_assert=True) is not None:
        return None
    if audit_python_ast(exp_src, allow_assert=True) is not None:
        return None
    ref_defs_src, assert_specs = _split_reference_code(exp_src)
    if not ref_defs_src and not assert_specs:
        return None
    plan = _case_plan(ref_defs_src, stu_src, assert_specs)
    if not plan["labels"]:
        return None
    plan["runner"] = _CASE_RUNNER
    plan["format"] = "lucern.grade.v2"
    harness_code = json.dumps(plan, ensure_ascii=False)
    return {
        "engine": "pyodide_opaque_iframe",
        "assert_count": len(assert_specs),
        "has_reference_defs": bool(ref_defs_src.strip()),
        "harness_code": harness_code,
    }


def parse_pyodide_grading_output(stdout: str, *, language: str = "zh") -> GradeResult | None:
    """Parse JSON verdict emitted by ``build_pyodide_grading_harness`` into a canonical ``GradeResult``."""
    zh = (language or "zh").lower().startswith("zh")
    lines = [ln.strip() for ln in (stdout or "").splitlines() if ln.strip()]
    if not lines:
        return None
    try:
        parsed = json.loads(lines[-1])
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict) or type(parsed.get("passed")) is not bool:
        return None
    tests_run = parsed.get("tests_run")
    if type(tests_run) is not int or tests_run < 0 or (parsed["passed"] and tests_run == 0):
        return None
    if parsed["passed"] is True:
        fb = (
            f"浏览器隔离沙盒单元测试全部通过（共通过 {tests_run} 组用例）！"
            if zh
            else f"All {tests_run} browser-sandboxed Python unit tests passed!"
        )
        return GradeResult(
            True,
            "code_unit_test",
            feedback=fb,
            details={"tests_run": tests_run, "engine": "pyodide_opaque_iframe", "counterexample": None},
        )
    ce = parsed.get("counterexample") if isinstance(parsed.get("counterexample"), dict) else None
    if ce:
        fb = (
            f"单元测试未通过：输入 `{ce.get('input')}` 时，期望输出 `{ce.get('expected')}`，实际得到 `{ce.get('actual')}`。"
            if zh
            else f"Unit test failed on `{ce.get('input')}`: expected `{ce.get('expected')}`, got `{ce.get('actual')}`."
        )
    else:
        fb = str(parsed.get("error") or ("单元测试未通过" if zh else "Unit test failed"))
    return GradeResult(
        False,
        "code_unit_test",
        feedback=fb,
        details={
            "tests_run": tests_run,
            "engine": "pyodide_opaque_iframe",
            "error": str(parsed.get("error") or ""),
            "counterexample": ce,
        },
    )
