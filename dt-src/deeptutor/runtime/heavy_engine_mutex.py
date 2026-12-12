"""Process-wide mutual-exclusion arbiter for heavy local inference engines.

Ensures mutually exclusive heavy in-memory / local-process engines
(e.g., ``Lucern-Tutor-4B-v2``, ``Lucern-VL-8B-v1``, ``X1 SenseVoice``) never
co-reside in RAM/VRAM simultaneously on 16 GiB desktops.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import inspect
import logging
import threading
from weakref import WeakKeyDictionary

logger = logging.getLogger(__name__)

EvictCallback = Callable[[], Awaitable[None] | None]


class LocalHeavyEngineMutex:
    """Arbitrates mutually exclusive ownership across heavy local engines."""

    def __init__(self) -> None:
        self._state_lock = threading.RLock()
        self._loop_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            WeakKeyDictionary()
        )
        self._owner: str | None = None
        self._est_ram_mb: int = 0
        self._on_evict: EvictCallback | None = None

    def _get_loop_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        with self._state_lock:
            lock = self._loop_locks.get(loop)
            if lock is None:
                lock = asyncio.Lock()
                self._loop_locks[loop] = lock
            return lock

    def current_owner(self) -> str | None:
        with self._state_lock:
            return self._owner

    def current_est_ram_mb(self) -> int:
        with self._state_lock:
            return self._est_ram_mb if self._owner is not None else 0

    async def acquire(
        self,
        engine_id: str,
        est_ram_mb: int,
        on_evict: EvictCallback,
    ) -> None:
        """Acquire exclusive heavy-engine ownership for *engine_id*.

        If a different engine currently owns the mutex, waits for any active
        foreground local LLM turn in :mod:`deeptutor.services.llm.local_concurrency`
        to finish before invoking the previous owner's *on_evict* callback.
        """
        clean_id = str(engine_id or "").strip()
        if not clean_id:
            raise ValueError("engine_id must be a non-empty string")
        ram_mb = max(0, int(est_ram_mb))

        loop_lock = self._get_loop_lock()
        async with loop_lock:
            with self._state_lock:
                if self._owner == clean_id:
                    self._est_ram_mb = ram_mb
                    self._on_evict = on_evict
                    return
                old_owner = self._owner
                old_evict = self._on_evict

            if old_owner is not None:
                # Drain any active foreground turn before evicting the previous engine.
                from deeptutor.services.llm.local_concurrency import _gate_for_current_loop

                gate = _gate_for_current_loop()
                await gate.foreground_idle.wait()

                with self._state_lock:
                    still_owned = self._owner == old_owner and self._on_evict is old_evict
                if still_owned and old_evict is not None:
                    logger.info(
                        "Evicting heavy local engine %r before launching %r",
                        old_owner,
                        clean_id,
                    )
                    res = old_evict()
                    if inspect.isawaitable(res):
                        await res

            with self._state_lock:
                if self._owner is not None and (self._owner != old_owner or self._on_evict is not old_evict):
                    raise RuntimeError("Heavy engine owner changed during eviction")
                self._owner = clean_id
                self._est_ram_mb = ram_mb
                self._on_evict = on_evict

    async def release(self, engine_id: str) -> None:
        """Release mutex ownership if currently held by *engine_id*."""
        clean_id = str(engine_id or "").strip()
        if not clean_id:
            return
        # A stop can hold the engine lifecycle lock while acquire awaits its
        # eviction callback. Release only needs the synchronous owner lock.
        with self._state_lock:
            if self._owner == clean_id:
                self._owner = None
                self._est_ram_mb = 0
                self._on_evict = None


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
    "LocalHeavyEngineMutex",
    "get_heavy_engine_mutex",
    "reset_heavy_engine_mutex",
]
