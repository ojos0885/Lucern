"""Tests for fail-closed pure-math AST verification, auto-approval, and built-in cross-env sandbox."""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.core.pure_math_sandbox import (
    inspect_pure_math_python,
    is_safe_pure_math_exec,
    run_pure_math_inprocess,
    run_pure_math_python_async,
)
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.runtime.agentic.tool_dispatch import dispatch_tool_calls
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.sandbox.spec import ExecResult
from deeptutor.tools.exec_tool import ExecTool


_TEXTBOOK_JOINT_PROB_SCRIPT = """
from fractions import Fraction

table = [
    [Fraction('0.840'), Fraction('0.030'), Fraction('0.020'), Fraction('0.010')],
    [Fraction('0.060'), Fraction('0.010'), Fraction('0.008'), Fraction('0.002')],
    [Fraction('0.010'), Fraction('0.005'), Fraction('0.004'), Fraction('0.001')],
]
row_sums = [sum(r) for r in table]
col_sums = [sum(table[y][x] for y in range(3)) for x in range(4)]
total = sum(row_sums)
p_x0_given_y0 = table[0][0] / row_sums[0]
print(f"total={total} p={p_x0_given_y0} fmt={'{:.4f}'.format(float(p_x0_given_y0))}")
"""


@pytest.mark.parametrize(
    "code",
    [
        _TEXTBOOK_JOINT_PROB_SCRIPT,
        "import math\nprint(round(math.sin(math.pi / 6), 6))",
        "from math import *\nprint(round(cos(0) + sqrt(9), 2))",
        "from decimal import Decimal\nprint(Decimal('0.1') + Decimal('0.2'))",
        "import statistics\nprint(statistics.mean([1, 2, 3, 4]))",
        "import sympy as sp\nx = sp.Symbol('x')\nprint(sp.integrate(x**2, x))",
        "import numpy as np\na = np.array([[1, 2], [3, 4]])\nprint(round(float(np.linalg.det(a)), 6))",
        "from scipy import stats\nprint(round(float(stats.norm.cdf(0)), 4))",
        "print('{:.3f}'.format(1 / 3))",
    ],
)
def test_inspect_pure_math_accepts_legitimate_math_scripts(code: str) -> None:
    check = inspect_pure_math_python(code)
    assert check.is_pure_math is True, check.reason
    assert is_safe_pure_math_exec({"code": code}) is True
    assert is_safe_pure_math_exec({"code": code, "language": "python"}) is True
    assert is_safe_pure_math_exec({"code": code, "language": "py"}) is True


@pytest.mark.parametrize(
    "code",
    [
        "import os\nprint(os.getcwd())",
        "import sys\nprint(sys.executable)",
        "import subprocess\nsubprocess.run(['echo', 'hi'])",
        "from pathlib import Path\nprint(Path('.').resolve())",
        "import socket",
        "open('secret.txt', 'r')",
        "eval('1+1')",
        "exec('x = 1')",
        "__import__('os')",
        "print((1).__class__.__bases__[0].__subclasses__())",
        "print('{0.__class__.__mro__}'.format(1))",
        "s = '{0.__class__}'\nprint(s.format(1))",
        "print('{0[__class__]}'.format(1))",
        "from sympy import sympify\nsympify('1+1')",
        "import sympy as sp\nsp.lambdify('x', 'x+1')",
        "import sympy as sp\nsp.plot(sp.Symbol('x'))",
        "from sympy import *",
        "import numpy as np\nnp.save('a.npy', [1])",
        "import numpy as np\nnp.array([1]).tofile('a.bin')",
        "import numpy.ctypeslib",
        "import scipy.io",
        "from scipy import io",
        "import scipy",
        "try:\n    1/0\nexcept Exception as e:\n    print(e)",
        "class Evil:\n    pass",
        "with open('x') as f:\n    pass",
        "import math\nmath.sin = lambda x: 0",
        "print(10 ** 100000)",
        "print('a' * 1000000)",
        "def f():\n    yield 1",
    ],
)
def test_inspect_pure_math_rejects_unsafe_or_non_math_scripts(code: str) -> None:
    check = inspect_pure_math_python(code)
    assert check.is_pure_math is False, f"unexpectedly accepted: {code}"
    assert is_safe_pure_math_exec({"code": code}) is False


def test_is_safe_pure_math_exec_rejects_non_python_languages() -> None:
    assert is_safe_pure_math_exec({"code": "echo 1", "language": "shell"}) is False
    assert is_safe_pure_math_exec({"code": "int main(){return 0;}", "language": "c"}) is False
    assert is_safe_pure_math_exec({"code": "int main(){return 0;}", "language": "cpp"}) is False


@pytest.mark.asyncio
async def test_builtin_pure_math_runs_subprocess_and_inprocess_identically() -> None:
    sub = await run_pure_math_python_async(_TEXTBOOK_JOINT_PROB_SCRIPT, timeout_s=10.0)
    assert sub.exit_code == 0, sub.stderr or sub.error
    assert sub.mode == "builtin_pure_math_subprocess"
    assert "total=1" in sub.stdout
    assert "p=14/15" in sub.stdout
    assert "fmt=0.9333" in sub.stdout

    inproc = run_pure_math_inprocess(_TEXTBOOK_JOINT_PROB_SCRIPT, timeout_s=10.0)
    assert inproc.exit_code == 0, inproc.stderr or inproc.error
    assert inproc.mode == "builtin_pure_math_inprocess"
    assert inproc.stdout == sub.stdout


@pytest.mark.asyncio
async def test_builtin_pure_math_runs_sympy_and_blocks_runtime_pow_bomb() -> None:
    sym_out = await run_pure_math_python_async(
        "import sympy as sp\nx = sp.Symbol('x')\nprint(sp.integrate(x**2, x))",
        timeout_s=10.0,
    )
    assert sym_out.exit_code == 0, sym_out.stderr or sym_out.error
    assert "x**3/3" in sym_out.stdout

    bomb_out = await run_pure_math_python_async(
        "n = 100000\nprint(2 ** n)",
        timeout_s=5.0,
    )
    assert bomb_out.exit_code != 0
    assert "OverflowError" in bomb_out.stderr


@pytest.mark.asyncio
async def test_builtin_pure_math_falls_back_to_inprocess_when_frozen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    outcome = await run_pure_math_python_async("from fractions import Fraction\nprint(Fraction(2, 6))")
    assert outcome.exit_code == 0
    assert outcome.mode == "builtin_pure_math_inprocess"
    assert outcome.stdout.strip() == "1/3"


@pytest.mark.asyncio
async def test_builtin_pure_math_times_out_infinite_loop_inprocess_and_subprocess() -> None:
    inproc = run_pure_math_inprocess("while True:\n    pass", timeout_s=0.6)
    assert inproc.timed_out is True
    assert inproc.exit_code == 124

    sub = await run_pure_math_python_async("while True:\n    pass", timeout_s=1.0)
    assert sub.timed_out is True
    assert sub.exit_code == 124


@pytest.mark.asyncio
async def test_dispatch_auto_approves_pure_math_exec_on_tainted_turn_and_gates_unsafe() -> None:
    class _ExecRegistry:
        def __init__(self) -> None:
            self.tool = ExecTool()
            self.calls: list[dict[str, Any]] = []

        def get(self, name: str):
            return self.tool if name == "exec" else None

        async def execute(self, name: str, **kwargs: Any) -> ToolResult:
            self.calls.append({"name": name, "kwargs": dict(kwargs)})
            return await self.tool.execute(**kwargs)

    ctx = UnifiedContext(session_id="s-math", user_message="verify")
    ctx.runtime.trust.turn_tainted_by_untrusted_data = True
    registry = _ExecRegistry()
    bus = StreamBus()
    try:
        # 1. Pure-math script on a tainted turn: NO confirmation popup, auto-runs in built-in sandbox!
        outcome_safe = await dispatch_tool_calls(
            tool_calls=[
                {
                    "id": "call_math_1",
                    "name": "exec",
                    "arguments": '{"code": "from fractions import Fraction\\nprint(Fraction(1, 3) + Fraction(1, 6))"}',
                }
            ],
            context=ctx,
            stream=bus,
            source="chat",
            stage="tool",
            iteration_index=1,
            registry=registry,
        )
        assert outcome_safe.pause is False
        assert len(registry.calls) == 1
        assert registry.calls[0]["kwargs"].get("_pure_math_verified") is True
        assert "1/2" in outcome_safe.tool_messages[0]["content"]

        # 2. Unsafe Python script on the same tainted turn: MUST still pause for user confirmation!
        outcome_unsafe = await dispatch_tool_calls(
            tool_calls=[
                {
                    "id": "call_unsafe_1",
                    "name": "exec",
                    "arguments": '{"code": "import os\\nprint(os.getcwd())"}',
                }
            ],
            context=ctx,
            stream=bus,
            source="chat",
            stage="tool",
            iteration_index=2,
            registry=registry,
        )
        assert outcome_unsafe.pause is True
        assert outcome_unsafe.pause_payload is not None
        assert len(registry.calls) == 1  # Not executed!

        # 3. Shell command on tainted turn: MUST still pause for user confirmation!
        outcome_shell = await dispatch_tool_calls(
            tool_calls=[
                {
                    "id": "call_shell_1",
                    "name": "exec",
                    "arguments": '{"code": "echo hi", "language": "shell"}',
                }
            ],
            context=ctx,
            stream=bus,
            source="chat",
            stage="tool",
            iteration_index=3,
            registry=registry,
        )
        assert outcome_shell.pause is True
        assert len(registry.calls) == 1
    finally:
        await bus.close()


@pytest.mark.asyncio
async def test_exec_tool_falls_back_to_builtin_pure_math_when_host_python_or_sympy_missing(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import deeptutor.services.sandbox as sandbox_pkg

    class MissingPythonSandbox:
        def uses_windows_commands(self) -> bool:
            return sys.platform == "win32"

        async def run(self, request, *, user_id: str) -> ExecResult:
            return ExecResult(error="Executable not available on the sandbox PATH: python")

    monkeypatch.setattr(sandbox_pkg, "get_sandbox_service", lambda: MissingPythonSandbox())
    res1 = await ExecTool().execute(
        code="from fractions import Fraction\nprint(Fraction(3, 4) * 2)",
        _sandbox_code_workdir=str(tmp_path / "run1"),
    )
    assert res1.success is True
    assert "3/2" in res1.content
    assert res1.metadata["execution_mode"].startswith("builtin_pure_math")

    # Non-pure-math script MUST NOT use built-in fallback even if host Python is missing.
    res_unsafe = await ExecTool().execute(
        code="import os\nprint(os.getcwd())",
        _sandbox_code_workdir=str(tmp_path / "run_unsafe"),
    )
    assert res_unsafe.success is False
    assert "Executable not available" in res_unsafe.content

    class NoSympyHostPythonSandbox:
        def uses_windows_commands(self) -> bool:
            return sys.platform == "win32"

        async def run(self, request, *, user_id: str) -> ExecResult:
            return ExecResult(
                stderr="Traceback:\nModuleNotFoundError: No module named 'sympy'\n",
                exit_code=1,
            )

    monkeypatch.setattr(sandbox_pkg, "get_sandbox_service", lambda: NoSympyHostPythonSandbox())
    res2 = await ExecTool().execute(
        code="import sympy as sp\nx = sp.Symbol('x')\nprint(sp.diff(x**3, x))",
        _sandbox_code_workdir=str(tmp_path / "run2"),
    )
    assert res2.success is True
    assert "3*x**2" in res2.content
    assert res2.metadata["execution_mode"].startswith("builtin_pure_math")


@pytest.mark.asyncio
async def test_windows_isolation_off_unlocks_pure_math_only_exec_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P0-1: On Windows default (IsolationLevel.OFF), pure-math SymPy exec runs
    in the built-in sandbox while shell, C/C++, non-pure-math Python, and
    non-admin / companion / exec_override=False stay fail-closed."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
    from deeptutor.core import request_context
    from deeptutor.core.context import UnifiedContext
    from deeptutor.multi_user import context as multi_user_ctx, tool_access
    from deeptutor.services import sandbox as sandbox_pkg
    from deeptutor.services.sandbox.spec import IsolationLevel

    run_mock = AsyncMock(side_effect=AssertionError("external sandbox.run must not be called"))

    class OffSandbox:
        async def isolation_level(self) -> IsolationLevel:
            return IsolationLevel.OFF

        async def run(self, request, *, user_id: str) -> ExecResult:
            return await run_mock(request, user_id=user_id)

    monkeypatch.setattr(sandbox_pkg, "get_sandbox_service", lambda: OffSandbox())
    monkeypatch.setattr(request_context, "get_lan_companion_device", lambda: None)
    monkeypatch.setattr(tool_access, "exec_override", lambda: None)
    monkeypatch.setattr(
        multi_user_ctx, "get_current_user", lambda: SimpleNamespace(is_admin=True)
    )

    pipeline = object.__new__(AgenticLoopPipeline)
    ctx = UnifiedContext(user_message="compute integral", metadata={})
    assert await pipeline._exec_allowed(ctx) is True
    assert ctx.metadata.get("_exec_pure_math_only") is True

    # Non-admin under IsolationLevel.OFF MUST remain denied.
    monkeypatch.setattr(
        multi_user_ctx, "get_current_user", lambda: SimpleNamespace(is_admin=False)
    )
    ctx_user = UnifiedContext(user_message="compute integral", metadata={})
    assert await pipeline._exec_allowed(ctx_user) is False
    assert "_exec_pure_math_only" not in ctx_user.metadata

    # Restore local admin and verify ExecTool fail-closed contract under IsolationLevel.OFF.
    monkeypatch.setattr(
        multi_user_ctx, "get_current_user", lambda: SimpleNamespace(is_admin=True)
    )

    ok_res = await ExecTool().execute(
        code="import sympy as sp\nx = sp.Symbol('x')\nprint(sp.integrate(x**2, (x, 0, 3)))",
        language="python",
    )
    assert ok_res.success is True
    assert "9" in ok_res.content
    assert ok_res.metadata["language"] == "python"
    assert ok_res.metadata["exit_code"] == 0
    assert ok_res.metadata["execution_mode"].startswith("builtin_pure_math")

    shell_res = await ExecTool().execute(code="echo pwned", language="shell")
    assert shell_res.success is False
    assert "Shell execution is disabled" in shell_res.content

    c_res = await ExecTool().execute(code="int main(){return 0;}", language="c")
    assert c_res.success is False
    assert "disabled" in c_res.content

    unsafe_py_res = await ExecTool().execute(
        code="import os\nprint(os.getcwd())",
        language="python",
    )
    assert unsafe_py_res.success is False
    assert "pure-math" in unsafe_py_res.content.lower()

    run_mock.assert_not_awaited()
