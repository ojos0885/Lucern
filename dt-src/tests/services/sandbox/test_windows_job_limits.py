import asyncio
import os
import sys

import pytest

from deeptutor.services.sandbox.backends import RestrictedSubprocessBackend
from deeptutor.services.sandbox.spec import ExecRequest, ResourceLimits


@pytest.mark.skipif(os.name != "nt", reason="Native Windows Job Object")
@pytest.mark.asyncio
async def test_normal_windows_command_reports_job_limits_and_accepts_utf8_stdin(tmp_path):
    # The sample reads its own native job properties and performs ordinary bounded I/O.
    import textwrap

    program = textwrap.dedent("""
        import ctypes, json, sys
        from ctypes import wintypes as w
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        buf = ctypes.create_string_buffer(144)
        kernel.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
        assert kernel.QueryInformationJobObject(None, 9, buf, len(buf), None)
        from struct import unpack_from
        print(json.dumps([unpack_from("Q",buf,8)[0],unpack_from("I",buf,40)[0],unpack_from("Q",buf,112)[0],unpack_from("Q",buf,120)[0],sys.stdin.buffer.read().decode()]))
    """)
    limits = ResourceLimits(memory_mb=128, cpu_seconds=6, timeout_s=5)
    request = ExecRequest.of_argv(
        [sys._base_executable, "-I", "-S", "-c", program],
        stdin="中文样例",
        workdir=str(tmp_path),
        limits=limits,
    )
    result = await RestrictedSubprocessBackend().exec(request)
    import json

    assert result.exit_code == 0 and not result.error, (result.error, result.stderr)
    assert json.loads(result.stdout) == [
        60_000_000,
        16,
        128 * 1024 * 1024,
        128 * 1024 * 1024,
        "中文样例",
    ]


@pytest.mark.skipif(os.name != "nt", reason="Native Windows Job Object")
@pytest.mark.asyncio
async def test_sleeping_command_times_out_and_stays_within_resource_bound(tmp_path):
    backend = RestrictedSubprocessBackend()
    result = await backend.exec(
        ExecRequest.of_argv(
            [sys._base_executable, "-I", "-S", "-c", "import time; time.sleep(3)"],
            workdir=str(tmp_path),
            limits=ResourceLimits(timeout_s=1, memory_mb=128),
        )
    )
    assert result.timed_out and result.exit_code == 124
