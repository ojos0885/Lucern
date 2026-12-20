"""Small in-process TTL cache with one async producer per key."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import time
from typing import Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class AsyncSingleFlightTTLCache(Generic[K, V]):
    """Bounded insertion-ordered cache plus concurrent request coalescing."""

    def __init__(
        self,
        *,
        limit: int,
        ttl_seconds: float,
        value_timestamp: Callable[[V], float],
        value_ttl_seconds: Callable[[V], float] | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be positive")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self.limit = limit
        self.ttl_seconds = ttl_seconds
        self.value_timestamp = value_timestamp
        self.value_ttl_seconds = value_ttl_seconds
        self.now = now
        self.values: dict[K, V] = {}
        self.inflight: dict[K, asyncio.Task[V]] = {}

    def recall(self, key: K) -> V | None:
        value = self.values.get(key)
        if value is None:
            return None
        ttl = self.ttl_seconds if self.value_ttl_seconds is None else self.value_ttl_seconds(value)
        if ttl <= 0 or self.now() - self.value_timestamp(value) > ttl:
            self.values.pop(key, None)
            return None
        return value

    def remember(self, key: K, value: V) -> None:
        self.values[key] = value
        overflow = len(self.values) - self.limit
        if overflow > 0:
            for stale in list(self.values)[:overflow]:
                self.values.pop(stale, None)

    async def get_or_create(
        self,
        key: K,
        factory: Callable[[], Awaitable[V]],
        *,
        cache_when: Callable[[V], bool] = lambda _value: True,
    ) -> V:
        cached = self.recall(key)
        if cached is not None:
            return cached

        pending = self.inflight.get(key)
        if pending is None or pending.done():

            async def produce() -> V:
                # A caller may leave before a second reader finishes loading
                # its conversation. Publish once, before retiring the task,
                # even when no caller is still waiting for the result.
                value = await factory()
                if cache_when(value) and self.inflight.get(key) is asyncio.current_task():
                    self.remember(key, value)
                return value

            pending = asyncio.create_task(produce())
            self.inflight[key] = pending

            def producer_done(completed: asyncio.Future[V]) -> None:
                # The producer, rather than a cancelled consumer, owns removal.
                if self.inflight.get(key) is completed:
                    self.inflight.pop(key, None)
                # All consumers may have gone away before a producer fails.
                # Retrieve its exception without changing what awaiters receive.
                if not completed.cancelled():
                    completed.exception()

            pending.add_done_callback(producer_done)
        return await asyncio.shield(pending)


__all__ = ["AsyncSingleFlightTTLCache"]
