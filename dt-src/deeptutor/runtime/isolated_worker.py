"""Run memory-heavy, importable functions in short-lived subprocesses.

Unlike ``multiprocessing.spawn``, the fixed ``python -m`` entry point works
from Uvicorn, the CLI, notebooks, ``python -c``, and frozen test runners
without requiring callers to guard their own main module. Arguments and
results travel through authenticated JSON frames on anonymous pipes; callable paths are
fixed by DeepTutor code and are never accepted from an API request.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import os
from pathlib import Path
import secrets
import subprocess  # nosec B404 - fixed interpreter/module argv, no shell
import sys
import threading
from typing import Any

from deeptutor.runtime import worker_ipc
from deeptutor.utils.subprocess_env import build_sanitized_env

DEFAULT_ISOLATED_TIMEOUT_SECONDS = 120.0
_WORKER_SCRIPT = Path(__file__).with_name("worker_process.py")


def _worker_limit() -> int:
    try:
        return max(1, int(os.environ.get("DEEPTUTOR_ISOLATED_WORKERS", "2") or "2"))
    except ValueError:
        return 2


MAX_CONCURRENT_ISOLATED_WORKERS = _worker_limit()
_WORKER_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_ISOLATED_WORKERS)


class IsolatedWorkerError(RuntimeError):
    """A callable failed inside an isolated worker process."""

    def __init__(
        self,
        message: str,
        *,
        remote_module: str = "",
        remote_type: str = "",
        remote_traceback: str = "",
        remote_attrs: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.remote_module = remote_module
        self.remote_type = remote_type
        self.remote_traceback = remote_traceback
        self.remote_attrs = remote_attrs or {}


class IsolatedWorkerTimeout(TimeoutError):
    """An isolated call exceeded its wall-clock deadline."""


class IsolatedWorkerCrashed(IsolatedWorkerError):
    """The child exited without returning a protocol envelope."""


def _request(key, callable_path, args, kwargs):
    return key + worker_ipc.encode(
        key, {"callable_path": callable_path, "args": args, "kwargs": kwargs or {}}, b"request"
    )


def _read_envelope(key: bytes, frame: bytes, callable_path: str) -> Any:
    try:
        envelope = worker_ipc.decode(key, io.BytesIO(frame), b"response")
    except (ValueError, RecursionError) as exc:
        raise IsolatedWorkerCrashed(
            f"Isolated call {callable_path!r} returned an invalid result"
        ) from exc
    return _unwrap(envelope, callable_path)


def _unwrap(envelope: object, callable_path: str) -> Any:
    if not isinstance(envelope, dict):
        raise IsolatedWorkerCrashed(f"Isolated call {callable_path!r} returned an invalid envelope")
    if envelope.get("ok") is True:
        return envelope.get("result")
    raise IsolatedWorkerError(
        str(envelope.get("message") or f"Isolated call {callable_path!r} failed"),
        remote_module=str(envelope.get("module") or ""),
        remote_type=str(envelope.get("type") or ""),
        remote_traceback=str(envelope.get("traceback") or ""),
        remote_attrs=(
            dict(envelope.get("attrs")) if isinstance(envelope.get("attrs"), dict) else {}
        ),
    )


def run_in_isolated_process_sync(
    callable_path: str,
    *args: Any,
    timeout: float = DEFAULT_ISOLATED_TIMEOUT_SECONDS,
    kwargs: dict[str, Any] | None = None,
) -> Any:
    """Run an importable synchronous callable and block until it exits."""

    if timeout <= 0:
        raise ValueError("timeout must be greater than zero")
    with _WORKER_SLOTS:
        key = secrets.token_bytes(worker_ipc.KEY_SIZE)
        request = _request(key, callable_path, args, kwargs)
        with subprocess.Popen(
            [sys.executable, "-I", "-B", str(_WORKER_SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
            env=build_sanitized_env(),
        ) as process:
            try:
                response, _ = process.communicate(input=request, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                process.kill()
                process.communicate()
                raise IsolatedWorkerTimeout(
                    f"Isolated call {callable_path!r} exceeded {timeout:g} seconds"
                ) from exc
            except BaseException:
                # Popen closes the pipes and joins the child before the slot is free.
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                raise
        return _read_envelope(key, response, callable_path)


async def _stop_async_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        process.terminate()
    try:
        async with asyncio.timeout(1.0):
            await process.wait()
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()


async def run_in_isolated_process(
    callable_path: str,
    *args: Any,
    timeout: float = DEFAULT_ISOLATED_TIMEOUT_SECONDS,
    kwargs: dict[str, Any] | None = None,
) -> Any:
    """Run a synchronous callable without blocking the caller's event loop.

    Cancelling the coroutine terminates and joins the child before cancellation
    is re-raised, so a disconnected request cannot leave an orphan parser.
    """
    from deeptutor.runtime._task_timeout import wait_for_result

    if timeout <= 0:
        raise ValueError("timeout must be greater than zero")
    acquired = False
    try:
        while not acquired:
            acquired = _WORKER_SLOTS.acquire(blocking=False)
            if not acquired:
                await asyncio.sleep(0.02)
        key = secrets.token_bytes(worker_ipc.KEY_SIZE)
        request = _request(key, callable_path, args, kwargs)
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-B",
            str(_WORKER_SCRIPT),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=build_sanitized_env(),
        )
        try:
            response, _ = await wait_for_result(process.communicate(input=request), timeout=timeout)
        except BaseException as exc:
            from deeptutor.runtime._worker_cleanup import finish_worker_cleanup

            await finish_worker_cleanup(_stop_async_process(process))
            if isinstance(exc, asyncio.TimeoutError):
                raise IsolatedWorkerTimeout(
                    f"Isolated call {callable_path!r} exceeded {timeout:g} seconds"
                ) from exc
            raise
        return _read_envelope(key, response, callable_path)
    finally:
        if acquired:
            _WORKER_SLOTS.release()


__all__ = [
    "DEFAULT_ISOLATED_TIMEOUT_SECONDS",
    "IsolatedWorkerCrashed",
    "IsolatedWorkerError",
    "IsolatedWorkerTimeout",
    "MAX_CONCURRENT_ISOLATED_WORKERS",
    "run_in_isolated_process",
    "run_in_isolated_process_sync",
]
