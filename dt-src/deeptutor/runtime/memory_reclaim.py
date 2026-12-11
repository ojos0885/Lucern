"""Best-effort memory reclamation after infrequent, allocation-heavy jobs."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import gc
import logging
import os
import sys
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)
_reclaim_tasks: dict[asyncio.AbstractEventLoop, asyncio.Task[tuple[int, bool]]] = {}
_reclaim_tasks_lock = threading.Lock()
_IDLE_SECONDS = 5.0
_MIN_IDLE_COLLECTION_INTERVAL = 30.0
_activity_lock = threading.Lock()
_active_turns = 0
_activity_generation = 0
_idle_handle: asyncio.TimerHandle | None = None
_idle_loop: asyncio.AbstractEventLoop | None = None
_last_idle_collection = 0.0
_last_working_set_trim = 0.0


def active_turn_count() -> int:
    with _activity_lock:
        return _active_turns


def cancel_idle_reclaim() -> None:
    """Invalidate scheduled idle work, including during application shutdown."""
    global _idle_handle, _idle_loop, _activity_generation
    with _activity_lock:
        _activity_generation += 1
        handle, loop = _idle_handle, _idle_loop
        _idle_handle = _idle_loop = None
    if handle is not None and loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(handle.cancel)


def _release_if_idle(generation: int) -> tuple[int, bool]:
    global _last_idle_collection
    # Check again in the worker, not just before to_thread: a new turn can
    # arrive while the executor is queuing this maintenance job.
    with _activity_lock:
        if _active_turns or generation != _activity_generation:
            return 0, False
        _last_idle_collection = time.monotonic()
    return release_unused_memory()


def _collect_when_idle(generation: int) -> None:
    global _idle_handle, _idle_loop
    with _activity_lock:
        if _active_turns or generation != _activity_generation:
            return
        _idle_handle = _idle_loop = None
    task = asyncio.create_task(asyncio.to_thread(_release_if_idle, generation))

    def observe(completed: asyncio.Task[Any]) -> None:
        if not completed.cancelled() and completed.exception() is not None:
            logger.debug("Idle memory reclamation failed", exc_info=completed.exception())

    task.add_done_callback(observe)


@contextmanager
def interactive_memory_scope():
    """Coalesce full GC after quiet time across chat, partner and capabilities.

    Generational GC stays enabled throughout. Full collection still takes the
    GIL; this policy moves it away from active turns rather than claiming a
    thread makes it non-blocking. A request arriving during collection can
    still briefly wait, so collections are also rate limited.
    """
    global _active_turns, _activity_generation, _idle_handle, _idle_loop
    cancel_idle_reclaim()
    with _activity_lock:
        _active_turns += 1
    try:
        yield
    finally:
        with _activity_lock:
            _active_turns -= 1
            _activity_generation += 1
            if _active_turns == 0:
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    loop = None  # An abandoned async generator can close at shutdown.
                if loop is not None:
                    delay = max(
                        _IDLE_SECONDS,
                        _MIN_IDLE_COLLECTION_INTERVAL - (time.monotonic() - _last_idle_collection),
                    )
                    _idle_loop = loop
                    _idle_handle = loop.call_later(delay, _collect_when_idle, _activity_generation)


def release_unused_memory(*, aggressive: bool = False) -> tuple[int, bool]:
    """Collect cycles and ask the OS allocator to return free heap pages (ADR-A2 §2.3)."""
    global _last_working_set_trim
    collected = gc.collect(2 if aggressive else 1)
    trimmed = False
    try:
        import ctypes

        if sys.platform.startswith("linux"):
            libc = ctypes.CDLL(None)
            malloc_trim = getattr(libc, "malloc_trim", None)
            if malloc_trim is not None:
                malloc_trim.argtypes = [ctypes.c_size_t]
                malloc_trim.restype = ctypes.c_int
                trimmed = bool(malloc_trim(0))
        elif sys.platform == "darwin":
            libc = ctypes.CDLL("libc.dylib")
            relief = getattr(libc, "malloc_zone_pressure_relief", None)
            if relief is not None:
                relief.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
                relief.restype = ctypes.c_size_t
                relief(None, 0)
                trimmed = True
        elif os.name == "nt":
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            get_process_heap = kernel32.GetProcessHeap
            get_process_heap.argtypes = []
            get_process_heap.restype = wintypes.HANDLE
            heap_compact = kernel32.HeapCompact
            heap_compact.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            heap_compact.restype = ctypes.c_size_t
            heap = get_process_heap()
            if heap:
                heap_compact(heap, 0)
                trimmed = True
            if aggressive:
                now = time.monotonic()
                with _activity_lock:
                    can_trim_ws = (_active_turns == 0) or ((now - _last_working_set_trim) >= 60.0)
                    if can_trim_ws:
                        _last_working_set_trim = now
                if can_trim_ws:
                    get_current_process = kernel32.GetCurrentProcess
                    get_current_process.argtypes = []
                    get_current_process.restype = wintypes.HANDLE
                    set_ws = kernel32.SetProcessWorkingSetSize
                    set_ws.argtypes = [
                        wintypes.HANDLE,
                        ctypes.c_size_t,
                        ctypes.c_size_t,
                    ]
                    set_ws.restype = wintypes.BOOL
                    proc = get_current_process()
                    size_max = ctypes.c_size_t(-1).value
                    set_ws(proc, size_max, size_max)
                    trimmed = True
    except Exception:
        logger.debug("OS heap reclaim unavailable", exc_info=True)
    return collected, trimmed


def schedule_memory_reclaim() -> asyncio.Task[tuple[int, bool]] | None:
    """Coalesce reclamation after the current coroutine releases its locals."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    with _reclaim_tasks_lock:
        pending = _reclaim_tasks.get(loop)
        if pending is not None and not pending.done():
            return pending

    async def _reclaim() -> tuple[int, bool]:
        await asyncio.sleep(0)
        return await asyncio.to_thread(release_unused_memory)

    task = loop.create_task(_reclaim())
    with _reclaim_tasks_lock:
        _reclaim_tasks[loop] = task

    def _forget(completed: asyncio.Task[Any]) -> None:
        with _reclaim_tasks_lock:
            if _reclaim_tasks.get(loop) is completed:
                _reclaim_tasks.pop(loop, None)

    task.add_done_callback(_forget)
    return task


__all__ = [
    "active_turn_count",
    "cancel_idle_reclaim",
    "interactive_memory_scope",
    "release_unused_memory",
    "schedule_memory_reclaim",
]
