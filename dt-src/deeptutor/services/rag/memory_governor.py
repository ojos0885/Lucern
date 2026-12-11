"""Bound retrieval caches by ownership, idle time and whole-process memory pressure."""

from collections import OrderedDict
from functools import wraps
import gc
import logging
from pathlib import Path
import threading
import time
import weakref

logger = logging.getLogger(__name__)


class RetrievalMemoryGovernor:
    def __init__(self, *, clock=time.monotonic):
        self.clock = clock
        self._caches = weakref.WeakSet()
        self._lock = threading.Lock()
        self._started = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def register(self, cache):
        with self._lock:
            self._caches.add(cache)

    def start(self, interval: float = 60.0):
        """Optional periodic sweep driver (normally orchestrated by ResourceGuard)."""
        with self._lock:
            if self._started:
                return
            self._started = True
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run,
                args=(interval,),
                daemon=True,
                name="retrieval-memory-governor",
            )
            self._thread.start()

    def stop(self):
        self._stop_event.set()
        with self._lock:
            thread = self._thread
            self._thread = None
            self._started = False
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _run(self, interval: float = 60.0):
        while not self._stop_event.wait(interval):
            try:
                self.sweep()
            except Exception:
                logger.exception("Retrieval cache sweep failed")

    def _all(self):
        with self._lock:
            return tuple(self._caches)

    def invalidate(self, owner_id=None, kb_id=None, doc_id=None, *, directory=None):
        target = Path(directory).resolve() if directory else None
        return sum(
            cache.reclaim(
                self.clock(), owner=owner_id, kb=kb_id, doc=doc_id, target=target, mode="invalidate"
            )
            for cache in self._all()
        )

    def sweep(self, rss=None, *, mode=None):
        if mode is None:
            if rss is None:
                import psutil

                rss = psutil.Process().memory_info().rss
            mode = "clear" if rss >= 2 * 1024**3 else "half" if rss >= 1.2 * 1024**3 else "idle"
        removed = sum(cache.reclaim(self.clock(), mode=mode) for cache in self._all())
        if removed:
            gc.collect()
        return removed


governor = RetrievalMemoryGovernor()


class GovernedCache(OrderedDict):
    """Maintain access times with items. The owner's lock serializes sweeps with fills."""

    __hash__ = object.__hash__
    __eq__ = object.__eq__

    def __init__(
        self,
        *,
        capacity,
        location=lambda k: None,
        ttl=300,
        lock=None,
        manager=governor,
        global_model=False,
    ):
        super().__init__()
        self.capacity = capacity
        self.location = location
        self.ttl = ttl
        self.lock = lock or threading.RLock()
        self._clock = manager.clock
        self._meta = {}
        self.global_model = global_model
        self.generation = 0
        manager.register(self)

    def get(self, key, default=None):
        value = super().get(key, default)
        if key in self._meta:
            self._meta[key][0] = self._clock()
            self.move_to_end(key)
        return value

    def __setitem__(self, key, value):
        from deeptutor.multi_user.context import current_account_id

        # A background warmup has no request principal in multi-user mode.
        try:
            owner = current_account_id()
        except PermissionError:
            owner = None
        path = self.location(key)
        super().__setitem__(key, value)
        self._meta[key] = [self._clock(), owner, Path(path).resolve() if path else None]
        self.move_to_end(key)
        while len(self) > self.capacity:
            self.popitem(last=False)

    def popitem(self, last=True):
        key, value = super().popitem(last=last)
        self._meta.pop(key, None)
        return key, value

    def pop(self, key, *args):
        self._meta.pop(key, None)
        return super().pop(key, *args)

    def clear(self):
        self.generation += 1
        self._meta.clear()
        super().clear()

    def reclaim(self, now, *, mode, owner=None, kb=None, doc=None, target=None):
        with self.lock:
            before = len(self)
            if mode == "invalidate":
                if self.global_model:
                    return 0
                self.generation += 1
                for key, (_, entry_owner, path) in tuple(self._meta.items()):
                    if owner and entry_owner != owner:
                        continue
                    if target and (path is None or target != path and target not in path.parents):
                        continue
                    if kb and (path is None or str(kb) not in path.parts):
                        continue
                    # File-level caches can identify a document. A KB-level cached
                    # corpus depends on every member and is invalidated as a whole.
                    self.pop(key, None)
            elif mode == "clear":
                self.clear()
            else:
                if mode == "half" and self.global_model:
                    return 0
                for key, (stamp, _, _) in tuple(self._meta.items()):
                    if now - stamp >= self.ttl:
                        self.pop(key, None)
                if mode == "half":
                    # ADR-A2 §0 Trap #4: never evict the user's sole active hot KB in PRESSURE!
                    target_size = max(1, before // 2) if before > 0 else 0
                    while len(self) > target_size:
                        self.popitem(last=False)
            return before - len(self)


def managed_lru(maxsize):
    def decorate(fn):
        cache = GovernedCache(capacity=maxsize, location=lambda key: key[0])
        missing = object()

        @wraps(fn)
        def call(*args):
            with cache.lock:
                hit = cache.get(args, missing)
                epoch = cache.generation
            if hit is not missing:
                return hit
            value = fn(*args)
            with cache.lock:
                if epoch == cache.generation:
                    cache[args] = value
            return value

        def clear():
            with cache.lock:
                cache.clear()

        call.cache_clear = clear
        return call

    return decorate
