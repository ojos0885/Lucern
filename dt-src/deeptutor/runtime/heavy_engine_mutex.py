"""Process-wide mutual-exclusion arbiter for heavy local inference engines.

Ensures mutually exclusive heavy in-memory / local-process engines
(e.g., ``Lucern-Tutor-4B-v2``, ``Lucern-VL-8B-v1``, ``X1 SenseVoice``) never
co-reside in RAM/VRAM simultaneously on 16 GiB desktops.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from contextvars import copy_context
from dataclasses import dataclass
import inspect
import threading
from typing import TypeVar

EvictCallback = Callable[[], Awaitable[None] | None]


T = TypeVar("T")


@dataclass(frozen=True, eq=False)
class EngineLease:
    """Unique capability for one acquisition, even across same-name reloads."""

    engine_id: str
    generation: int


class LocalHeavyEngineMutex:
    """An idle resident may be evicted. An active reference pins it until return."""

    def __init__(self) -> None:
        self._state_lock = threading.Lock()
        self._generation = 0
        self._owner: str | None = None
        self._est_ram_mb = 0
        self._on_evict: EvictCallback | None = None
        self._leases: dict[EngineLease, tuple[int, EvictCallback]] = {}
        self._active: set[EngineLease] = set()
        self._drain: Future[None] | None = None
        self._cached = False
        self._switch: Future[BaseException | None] | None = None
        self._eviction_task: asyncio.Task | None = None

    def current_owner(self) -> str | None:
        with self._state_lock:
            return self._owner

    def current_est_ram_mb(self) -> int:
        with self._state_lock:
            return self._est_ram_mb

    def _clear_locked(self) -> None:
        self._owner = None
        self._est_ram_mb = 0
        self._on_evict = None
        self._cached = False
        self._leases.clear()

    async def acquire(
        self,
        engine_id: str,
        est_ram_mb: int,
        on_evict: EvictCallback,
        *,
        active: bool = False,
    ) -> EngineLease:
        """Acquire a resident reference, or pin the model during an active call."""
        from deeptutor.services.llm.local_concurrency import _reserve_engine_switch

        clean_id = str(engine_id or "").strip()
        if not clean_id:
            raise ValueError("engine_id must be a non-empty string")
        if not callable(on_evict):
            raise TypeError("on_evict must be callable")
        ram_mb = max(0, int(est_ram_mb))
        while True:
            launch = None
            with self._state_lock:
                if self._switch is not None:
                    wait = self._switch
                elif self._owner is None or self._owner == clean_id:
                    self._generation += 1
                    lease = EngineLease(clean_id, self._generation)
                    self._owner = clean_id
                    self._on_evict = on_evict
                    self._est_ram_mb = ram_mb
                    self._leases[lease] = (ram_mb, on_evict)
                    if active:
                        if not self._active:
                            self._drain = Future()
                        self._active.add(lease)
                    return lease
                elif self._drain is not None:
                    wait = self._drain
                else:
                    completion = Future()
                    foreground = _reserve_engine_switch(completion)
                    if foreground is not None:
                        wait = foreground
                    else:
                        self._switch = wait = completion
                        launch = self._on_evict
            if launch is not None:
                # The caller can be cancelled without cancelling another loop's
                # eviction. No synchronous lock is held across the callback.
                task = asyncio.create_task(self._evict(launch, wait))
                # If the owning loop shuts down before the coroutine starts,
                # its finally block never runs. Release both sets of waiters.
                task.add_done_callback(
                    lambda done, future=wait: self._complete_switch(
                        future, asyncio.CancelledError()
                    )
                    if done.cancelled()
                    else None
                )
                with self._state_lock:
                    if self._switch is wait:
                        self._eviction_task = task
            error = await asyncio.shield(asyncio.wrap_future(wait))
            if error is not None:
                raise error

    async def _evict(self, callback: EvictCallback, completion: Future) -> None:
        error = None
        try:
            result = callback()
            if inspect.isawaitable(result):
                await result
        except BaseException as exc:
            error = exc
        finally:
            self._complete_switch(completion, error)

    def _complete_switch(self, completion: Future, error: BaseException | None) -> None:
        with self._state_lock:
            if self._switch is not completion:
                return
            if error is None:
                self._clear_locked()
            self._switch = None
            self._eviction_task = None
        completion.set_result(error)

    def _unpin_locked(self, lease: EngineLease) -> Future[None] | None:
        if lease in self._active:
            self._active.remove(lease)
            if not self._active:
                drain, self._drain = self._drain, None
                return drain
        return None

    def mark_resident(self, lease: EngineLease) -> None:
        """A successful launch remains resident but no longer blocks eviction."""
        with self._state_lock:
            drain = self._unpin_locked(lease)
        if drain is not None:
            drain.set_result(None)

    async def release(self, lease: EngineLease) -> None:
        self._release(lease)

    def _release(self, lease: EngineLease, *, cache: bool = False, unload=None) -> None:
        closing = None
        with self._state_lock:
            if lease not in self._leases:
                return
            del self._leases[lease]
            drain = self._unpin_locked(lease)
            self._cached |= cache
            if self._leases:
                self._est_ram_mb, self._on_evict = next(reversed(self._leases.values()))
            elif not self._cached and self._switch is None:
                if unload is None:
                    self._clear_locked()
                else:
                    self._switch = closing = Future()
        if drain is not None:
            drain.set_result(None)
        if closing is not None:
            try:
                unload()
            except BaseException as exc:
                self._complete_switch(closing, exc)
                raise
            else:
                self._complete_switch(closing, None)

    async def run_in_thread(
        self,
        engine_id: str,
        est_ram_mb: int,
        on_evict: Callable[[], None],
        call: Callable[[], T],
        *,
        keep_resident: bool = True,
    ) -> T:
        """Release from the actual worker, never from a timed-out asyncio waiter."""
        lease = await self.acquire(engine_id, est_ram_mb, on_evict, active=True)

        def run() -> T:
            try:
                return call()
            finally:
                self._release(
                    lease, cache=keep_resident, unload=None if keep_resident else on_evict
                )

        try:
            pending = asyncio.get_running_loop().run_in_executor(None, copy_context().run, run)
        except BaseException:
            self._release(lease)
            raise
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            pending.add_done_callback(lambda f: None if f.cancelled() else f.exception())
            raise


_MUTEX: LocalHeavyEngineMutex | None = None
_MUTEX_LOCK = threading.Lock()


def get_heavy_engine_mutex() -> LocalHeavyEngineMutex:
    """Return the process-wide :class:`LocalHeavyEngineMutex` singleton."""
    global _MUTEX
    with _MUTEX_LOCK:
        if _MUTEX is None:
            _MUTEX = LocalHeavyEngineMutex()
        return _MUTEX


def reset_heavy_engine_mutex() -> None:
    """Reset the singleton (for isolated unit tests)."""
    global _MUTEX
    with _MUTEX_LOCK:
        _MUTEX = None


__all__ = [
    "EngineLease",
    "LocalHeavyEngineMutex",
    "get_heavy_engine_mutex",
    "reset_heavy_engine_mutex",
]
