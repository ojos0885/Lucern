"""Faults between spawning a parser and receiving its response."""

from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from deeptutor.runtime import memory_reclaim


def _pdf_process(monkeypatch, communicate):
    from deeptutor.core import pure_math_sandbox as sandbox

    process = SimpleNamespace(
        pid=object(), returncode=None, communicate=communicate, wait=AsyncMock()
    )
    job = Mock()
    job.assign_pid.return_value = False  # Nested jobs may be unavailable on Windows.
    stop = AsyncMock()
    monkeypatch.setattr(sandbox, "WindowsJobObject", Mock(return_value=job))
    monkeypatch.setattr(sandbox, "_kill_child_tree", stop)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    return process, stop, job


async def _read_pdf(tmp_path, timeout=5.0):
    return await memory_reclaim._run_pdf_batch_subprocess(
        tmp_path / "test.pdf", page_numbers=[1], start_page=1, batch_size=1, timeout_s=timeout
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [ConnectionResetError("pipe closed"), MemoryError("allocation")])
async def test_pdf_pipe_failure_stops_and_reaps_child_before_propagation(
    monkeypatch, tmp_path, fault
):
    process, stop, job = _pdf_process(monkeypatch, AsyncMock(side_effect=fault))

    with pytest.raises(type(fault)) as caught:
        await _read_pdf(tmp_path)

    assert caught.value is fault
    stop.assert_awaited_once_with(process, job=job if sys.platform == "win32" else None)
    process.wait.assert_awaited_once()
    if sys.platform == "win32":
        job.close.assert_called_once()
