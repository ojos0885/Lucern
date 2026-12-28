"""Decoupled offline AST->SymPy verification & ResourceGuard status for Lab 2.0 (ADR-LAB-2.0).

Security & concurrency guarantees:
- ZERO imports of `SandboxService`, `RestrictedSubprocessBackend`, `subprocess`, `eval`, or `exec`.
- All CPU-bound SymPy verification offloaded via `asyncio.to_thread()` behind a concurrency
  semaphore (`Semaphore(2)`) so FastAPI `/health/live` stays <100ms P99 under load.
- AST complexity caps (`<=220` chars/expr, `<=16` steps, `<=120` AST nodes, `<=4` free symbols)
  plus per-user sliding-window rate limit (30 requests/min).
"""

from __future__ import annotations

import ast
import asyncio
from collections import deque
import importlib.util
from pathlib import Path
import re
import threading
import time
from typing import Any
from weakref import WeakKeyDictionary

from deeptutor.services.practice.math_verifier import (
    check_symbolic_equivalence,
    latex_to_python_expr,
)
from deeptutor.services.practice.step_verifier import (
    MAX_DERIVATION_STEPS,
    check_step_limit,
    is_step_number,
    split_derivation_steps,
    unverified_derivation,
    verify_derivation_steps,
)

MAX_EXPR_CHARS = 220
MAX_STEPS = MAX_DERIVATION_STEPS
MAX_AST_NODES = 120
MAX_FREE_SYMBOLS = 4
RATE_LIMIT_MAX_REQUESTS = 30
RATE_LIMIT_WINDOW_SECONDS = 60.0

_SAFE_SYMBOL_ALLOWLIST = frozenset(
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
        "exp",
        "ln",
        "log",
        "log10",
        "log2",
        "sqrt",
        "abs",
        "pi",
        "e",
        "inf",
        "oo",
        "I",
    }
)

_LOOP_SEMAPHORES: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    WeakKeyDictionary()
)
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = {}


class LabVerificationError(ValueError):
    """Structured error for Lab verification complexity or rate-limit guards."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _get_loop_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _LOOP_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(2)
        _LOOP_SEMAPHORES[loop] = sem
    return sem


def _enforce_rate_limit(user_key: str) -> None:
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS.setdefault(user_key or "anonymous", deque())
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT_MAX_REQUESTS:
            raise LabVerificationError(
                "Rate limit exceeded for offline symbolic verification (max 30/min).",
                status_code=429,
            )
        bucket.append(now)


def _check_expr_complexity(raw_expr: str, label: str = "expression") -> str:
    clean = re.sub(r"\\(?:text)?backslash\s*([A-Za-z]+)", r"\\\1", str(raw_expr or "")).strip()
    if not clean:
        raise LabVerificationError(f"{label} must not be empty.", status_code=400)
    if len(clean) > MAX_EXPR_CHARS:
        raise LabVerificationError(
            f"{label} exceeds {MAX_EXPR_CHARS} character complexity limit.",
            status_code=400,
        )
    py_expr = latex_to_python_expr(clean)
    # Only enforce AST complexity bounds when expression parses as a Python AST;
    # non-algebraic equation strings (e.g. prose steps with '=') are checked per side.
    parts = [p.strip() for p in py_expr.split("=") if p.strip()]
    free_syms: set[str] = set()
    total_nodes = 0
    for part in parts[:2]:
        try:
            tree = ast.parse(part, mode="eval")
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            total_nodes += 1
            if total_nodes > MAX_AST_NODES:
                raise LabVerificationError(
                    f"{label} exceeds maximum AST complexity ({MAX_AST_NODES} nodes).",
                    status_code=400,
                )
            if isinstance(node, ast.Name) and node.id not in _SAFE_SYMBOL_ALLOWLIST:
                free_syms.add(node.id)
    if len(free_syms) > MAX_FREE_SYMBOLS:
        raise LabVerificationError(
            f"{label} exceeds maximum free symbol budget ({MAX_FREE_SYMBOLS}).",
            status_code=400,
        )
    return clean


async def verify_lab_equation(
    expr_a: str,
    expr_b: str,
    *,
    user_key: str = "local",
) -> dict[str, Any]:
    """Offline AST->SymPy equivalence check decoupled from any material_id."""
    _enforce_rate_limit(user_key)
    clean_a = _check_expr_complexity(expr_a, "expr_a")
    clean_b = _check_expr_complexity(expr_b, "expr_b")

    sem = _get_loop_semaphore()
    async with sem:
        verdict, reason = await asyncio.to_thread(check_symbolic_equivalence, clean_a, clean_b)

    return {
        "equivalent": verdict,
        "reason": str(
            reason
            or (
                "equivalent"
                if verdict is True
                else ("inequivalent" if verdict is False else "inconclusive")
            )
        ),
        "normalized_a": latex_to_python_expr(clean_a) or clean_a,
        "normalized_b": latex_to_python_expr(clean_b) or clean_b,
    }


async def verify_lab_steps(
    steps_text: str,
    *,
    expected_answer: str = "",
    question: str = "",
    language: str = "zh",
    user_key: str = "local",
) -> dict[str, Any]:
    """Offline ProcessBench step-level deterministic verifier (`allow_llm=False`)."""
    _enforce_rate_limit(user_key)
    raw_text = str(steps_text or "").strip()
    if not raw_text:
        raise LabVerificationError("steps_text must not be empty.", status_code=400)

    steps = split_derivation_steps(raw_text)
    if not steps:
        raise LabVerificationError("Provide at least one derivation step.", status_code=400)
    zh = language.lower().startswith("zh")
    try:
        check_step_limit(steps, zh=zh)
    except ValueError as exc:
        raise LabVerificationError(str(exc), status_code=400) from exc
    for idx, step in enumerate(steps, start=1):
        _check_expr_complexity(step, f"step {idx}")
    if expected_answer.strip():
        _check_expr_complexity(expected_answer, "expected_answer")

    sem = _get_loop_semaphore()
    async with sem:
        if importlib.util.find_spec("sympy") is None:
            result = unverified_derivation(steps, zh=zh)
        else:
            result = await verify_derivation_steps(
                raw_text,
                expected_answer=expected_answer,
                question=question,
                language=language,
                allow_llm=False,
            )

    raw_steps = result.get("steps") or []
    typed_steps = []
    for idx, item in enumerate(raw_steps, start=1):
        if isinstance(item, dict):
            typed_steps.append(
                {
                    "index": int(item.get("index") or idx),
                    "text": str(item.get("text") or ""),
                    "status": str(item.get("status") or "unknown"),
                    "hint": str(item.get("hint") or ""),
                }
            )

    earliest = result.get("earliest_error_step")
    confirmed_error = (
        result.get("all_valid") is False
        and is_step_number(earliest, len(typed_steps))
        and typed_steps[earliest - 1]["status"] == "error"
    )
    complete = (
        result.get("all_valid") is True
        and earliest is None
        and len(typed_steps) == len(steps)
        and all(item["status"] == "valid" for item in typed_steps)
    )
    return {
        "steps": typed_steps,
        "earliest_error_step": earliest if confirmed_error else None,
        "error_category": str(result.get("error_category"))
        if confirmed_error or complete
        else "unverified",
        "socratic_followup": str(result.get("socratic_followup") or ""),
        "all_valid": complete,
        "verification_tier": str(result.get("verification_tier") or "deterministic_sympy"),
    }


def get_lab_runtime_status() -> dict[str, Any]:
    """Expose unified `ResourceGuard` pressure level & local offline capability hints."""
    level = "NORMAL"
    try:
        from deeptutor.runtime.resource_guard import get_resource_guard

        guard = get_resource_guard()
        # A released worker no longer contributes telemetry. Sample again, but
        # preserve the guard's recovery hold and never override power suspend.
        raw_level = str(guard.level or "NORMAL").upper()
        if raw_level in {"PRESSURE", "CRITICAL"}:
            try:
                raw_level = guard.evaluate()
            except (OSError, RuntimeError, ValueError):
                pass  # A failed probe cannot lift an existing restriction.
        if raw_level in {"NORMAL", "PRESSURE", "CRITICAL", "SUSPENDED"}:
            level = raw_level
    except Exception:
        level = "NORMAL"

    sympy_available = importlib.util.find_spec("sympy") is not None

    local_pyodide_hint = False
    try:
        core = Path(__file__).resolve().parents[3]
        # The packaged core/ and web/ are siblings. Development uses dt-src/web.
        root = core.parent if core.name == "core" else core
        dist = root / "web" / "public" / "pyodide"
        local_pyodide_hint = all(
            (dist / name).is_file()
            for name in ("pyodide-lock.json", "pyodide.js", "pyodide.asm.wasm")
        )
    except Exception:
        local_pyodide_hint = False

    return {
        "pressure_level": level,
        "sympy_available": sympy_available,
        "local_pyodide_hint": local_pyodide_hint,
    }
