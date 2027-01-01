"""Faults between spawning a parser and receiving its response."""

from __future__ import annotations

import asyncio
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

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


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.parametrize("error_type", [ConnectionResetError, MemoryError])
async def test_isolated_pipe_failure_keeps_slot_until_join(monkeypatch, mode, error_type):
    from deeptutor.runtime import isolated_worker as worker

    fault = error_type("reader failed")
    order = []

    def join(*args, **kwargs):
        assert not slots.acquire(blocking=False), "worker capacity advertised before exit"
        order.append("join")
        return 1

    def exit_and_join(*args):
        join()
        return False

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(worker, "_WORKER_SLOTS", slots)
    if mode == "sync":
        process = MagicMock(returncode=None)
        process.__enter__.return_value = process
        process.__exit__.side_effect = exit_and_join
        process.communicate.side_effect = fault
        process.kill.side_effect = lambda: order.append("stop")
        process.wait.side_effect = join
        monkeypatch.setattr(worker.subprocess, "Popen", Mock(return_value=process))
        with pytest.raises(error_type) as caught:
            worker.run_in_isolated_process_sync("time:sleep", 10)
    else:
        process = SimpleNamespace(
            returncode=None,
            communicate=AsyncMock(side_effect=fault),
            terminate=lambda: order.append("stop"),
            wait=AsyncMock(side_effect=join),
        )
        monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
        with pytest.raises(error_type) as caught:
            await worker.run_in_isolated_process("time:sleep", 10)

    assert caught.value is fault
    assert order == ["stop", "join"]
    assert slots.acquire(blocking=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["pdf", "isolated"])
@pytest.mark.parametrize("first", ["disconnect", "timeout", "scope"])
async def test_worker_shutdown_cannot_interrupt_reaping(monkeypatch, tmp_path, mode, first):
    from anyio import CancelScope

    from deeptutor.runtime import isolated_worker as worker

    monkeypatch.setattr(memory_reclaim, "_metrics", memory_reclaim._ReclaimDiagnosticsState())
    reading = asyncio.Event()
    joining = asyncio.Event()
    exited = asyncio.Event()
    release = asyncio.Event()
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(worker, "_WORKER_SLOTS", slots)

    async def communicate(**kwargs):
        reading.set()
        if first == "timeout":
            raise TimeoutError
        await asyncio.Event().wait()

    async def wait():
        joining.set()
        await release.wait()
        exited.set()
        return 1

    process, stop, job = _pdf_process(monkeypatch, communicate)
    process.terminate = Mock()
    process.wait.side_effect = wait
    call = (
        _read_pdf(tmp_path) if mode == "pdf" else worker.run_in_isolated_process("time:sleep", 10)
    )
    scope = CancelScope()

    async def request():
        with scope:
            await call

    owner = asyncio.create_task(request())
    try:
        await asyncio.wait_for(reading.wait(), timeout=2)
        if first == "disconnect":
            owner.cancel()
        elif first == "scope":
            scope.cancel()
        await asyncio.wait_for(joining.wait(), timeout=2)
        owner.cancel("shutdown")
        for _ in range(5):
            await asyncio.sleep(0)
        assert not owner.done()
        if mode == "isolated":
            assert not slots.acquire(blocking=False)
        elif sys.platform == "win32":
            job.close.assert_not_called()
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(owner, timeout=2)

    assert exited.is_set()
    process.wait.assert_awaited_once()
    if mode == "isolated":
        process.terminate.assert_called_once()
        assert slots.acquire(blocking=False)
    else:
        assert memory_reclaim._metrics.isolated_worker_timeouts == int(first == "timeout")
        stop.assert_awaited_once()
        if sys.platform == "win32":
            job.close.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["isolated", "pdf"])
@pytest.mark.parametrize("when", ["completed", "broken"])
async def test_worker_pipe_cannot_overwrite_a_concurrent_cancel(monkeypatch, tmp_path, mode, when):
    from deeptutor.runtime import isolated_worker as worker

    entered = asyncio.Event()
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(worker, "_WORKER_SLOTS", slots)

    async def communicate(**kwargs):
        if when == "completed":
            process.returncode = 0
            owner.cancel()
            # An incomplete reply would otherwise be reported as a worker crash.
            return b"", b""
        entered.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            await asyncio.sleep(0)
            raise BrokenPipeError("lost the worker while cancelling") from None

    process, stop, job = _pdf_process(monkeypatch, communicate)
    process.terminate = Mock()
    owner = asyncio.create_task(
        _read_pdf(tmp_path) if mode == "pdf" else worker.run_in_isolated_process("time:sleep", 10)
    )
    if when == "broken":
        await asyncio.wait_for(entered.wait(), 2)
        owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner

    if mode == "pdf":
        if sys.platform == "win32":
            job.close.assert_called_once()
        if when == "broken":
            stop.assert_awaited_once()
            process.wait.assert_awaited_once()
    else:
        if when == "broken":
            process.terminate.assert_called_once()
            process.wait.assert_awaited_once()
        else:
            process.terminate.assert_not_called()
        assert slots.acquire(blocking=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["isolated", "pdf"])
@pytest.mark.parametrize("failure", [MemoryError, RuntimeError])
async def test_worker_join_survives_rejected_cleanup_task(monkeypatch, tmp_path, mode, failure):
    from deeptutor.runtime import isolated_worker as worker

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(worker, "_WORKER_SLOTS", slots)
    fault = ConnectionResetError("reader disconnected")
    process, stop, job = _pdf_process(monkeypatch, AsyncMock(side_effect=fault))
    process.terminate = Mock()
    rejected = []

    def reject(coro):
        rejected.append(coro)
        raise failure("cannot start cleanup task")

    async def join():
        if mode == "isolated":
            assert not slots.acquire(blocking=False)
        elif sys.platform == "win32":
            job.close.assert_not_called()
        await asyncio.sleep(0)
        process.returncode = 1

    process.wait.side_effect = join
    try:
        with monkeypatch.context() as patch:
            # Deny fresh tasks for the whole drain, including implicit ones
            # that Python 3.11's wait_for would create for process.wait().
            patch.setattr(asyncio.get_running_loop(), "create_task", reject)
            with pytest.raises(ConnectionResetError) as caught:
                if mode == "isolated":
                    await worker.run_in_isolated_process("time:sleep", 10)
                else:
                    await _read_pdf(tmp_path)
        assert caught.value is fault
        assert len(rejected) == 1 and rejected[0].cr_frame is None
        process.wait.assert_awaited_once()
        if mode == "isolated":
            process.terminate.assert_called_once()
            assert slots.acquire(blocking=False)
        else:
            stop.assert_awaited_once()
            if sys.platform == "win32":
                job.close.assert_called_once()
    finally:
        for coro in rejected:
            coro.close()
