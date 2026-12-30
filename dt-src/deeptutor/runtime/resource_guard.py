"""16GB three-tier ResourceGuard hysteresis state machine & cross-platform memory telemetry (ADR-A2 §2)."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError as WorkerCancelledError
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import sys
from sys import modules as loaded_modules
import threading
import time
from types import MethodType
from typing import Any
import weakref

from deeptutor.runtime.memory_reclaim import (
    active_turn_count,
    get_rss_high_water_mb,
    release_unused_memory,
)

logger = logging.getLogger(__name__)

GB = 1024**3
MB = 1024**2

NORMAL = "NORMAL"
PRESSURE = "PRESSURE"
CRITICAL = "CRITICAL"
SUSPENDED = "SUSPENDED"

_LEVEL_RANK = {NORMAL: 0, PRESSURE: 1, CRITICAL: 2, SUSPENDED: 3}


class MemoryCriticalError(RuntimeError):
    """Raised when a new background heavy task is rejected under CRITICAL memory pressure."""

    status_code = 503
    retry_after = 15
    code = "memory_critical"

    def __init__(
        self, message: str = "System memory is critically low; retry background work shortly."
    ) -> None:
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class HostMemorySample:
    total_phys_bytes: int | None
    avail_phys_bytes: int | None
    avail_commit_bytes: int | None
    macos_vm_pressure: int | None
    python_rss_bytes: int
    tree_private_bytes: int | None
    cgroup_utilization: float | None


def _has_capacity_reading(sample: HostMemorySample) -> bool:
    # A small local working set cannot establish that host pressure has cleared.
    return (
        sample.avail_phys_bytes is not None
        or sample.avail_commit_bytes is not None
        or sample.macos_vm_pressure is not None
        or sample.cgroup_utilization is not None
    )


def _read_windows_memory() -> tuple[int | None, int | None, int | None]:
    if os.name != "nt":
        return None, None, None
    try:

        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        global_mem_status = kernel32.GlobalMemoryStatusEx
        global_mem_status.argtypes = [ctypes.POINTER(_MEMORYSTATUSEX)]
        global_mem_status.restype = ctypes.c_int
        if global_mem_status(ctypes.byref(stat)):
            return int(stat.ullTotalPhys), int(stat.ullAvailPhys), int(stat.ullAvailPageFile)
    except Exception:
        pass
    return None, None, None


def _read_macos_vm_pressure() -> int | None:
    if sys.platform != "darwin":
        return None
    try:
        libc = ctypes.CDLL("libc.dylib")
        sysctlbyname = libc.sysctlbyname
        sysctlbyname.argtypes = [
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        sysctlbyname.restype = ctypes.c_int
        level = ctypes.c_int(0)
        size = ctypes.c_size_t(ctypes.sizeof(level))
        res = sysctlbyname(
            b"kern.memorystatus_vm_pressure_level",
            ctypes.byref(level),
            ctypes.byref(size),
            None,
            0,
        )
        if res == 0:
            return int(level.value)
    except Exception:
        pass
    return None


def _read_linux_meminfo() -> tuple[int | None, int | None]:
    if not sys.platform.startswith("linux"):
        return None, None
    total = avail = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1]) * 1024
            elif line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return total, avail


def _read_cgroup_limits() -> tuple[int | None, float | None]:
    if not sys.platform.startswith("linux"):
        return None, None
    try:
        from deeptutor.runtime.memory_probe import _cgroup_limit

        cg = _cgroup_limit()
        if cg is not None:
            limit, current = cg
            if limit > 0:
                return max(0, limit - current), min(1.0, max(0.0, current / limit))
    except Exception:
        pass
    return None, None


def _read_python_rss() -> int:
    try:
        import psutil

        return int(psutil.Process().memory_info().rss)
    except Exception:
        return 0


def sample_host_memory(tree_private_bytes: int | None = None) -> HostMemorySample:
    total_phys: int | None = None
    avail_phys: int | None = None
    avail_commit: int | None = None
    mac_pressure: int | None = None
    cg_ratio: float | None = None

    if os.name == "nt":
        total_phys, avail_phys, avail_commit = _read_windows_memory()
    elif sys.platform == "darwin":
        mac_pressure = _read_macos_vm_pressure()
    elif sys.platform.startswith("linux"):
        total_phys, avail_phys = _read_linux_meminfo()
        cg_avail, cg_ratio = _read_cgroup_limits()
        if cg_avail is not None and (avail_phys is None or cg_avail < avail_phys):
            avail_phys = cg_avail

    if total_phys is None or avail_phys is None:
        try:
            import psutil

            vm = psutil.virtual_memory()
            if total_phys is None:
                total_phys = int(vm.total)
            if avail_phys is None:
                avail_phys = int(vm.available)
        except Exception:
            pass

    return HostMemorySample(
        total_phys_bytes=total_phys,
        avail_phys_bytes=avail_phys,
        avail_commit_bytes=avail_commit,
        macos_vm_pressure=mac_pressure,
        python_rss_bytes=_read_python_rss(),
        tree_private_bytes=tree_private_bytes,
        cgroup_utilization=cg_ratio,
    )


class _BoundTransitionCallback:
    """Keep model owners out of the process-wide guard's lifetime."""

    def __init__(self, callback: MethodType, guard: ResourceGuard) -> None:
        owner = weakref.ref(guard)

        def discard(dead: weakref.WeakMethod) -> None:
            guard = owner()
            if guard is not None:
                with guard._lock:
                    guard._critical_callbacks[:] = [
                        cb
                        for cb in guard._critical_callbacks
                        if not isinstance(cb, _BoundTransitionCallback) or cb.method is not dead
                    ]

        self.method = weakref.WeakMethod(callback, discard)

    def __call__(self, level: str) -> None:
        callback = self.method()
        if callback is not None:
            callback(level)


class ResourceGuard:
    """Three-tier hysteresis memory guard (`NORMAL` / `PRESSURE` / `CRITICAL` / `SUSPENDED`)."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        sampler: Callable[[int | None], HostMemorySample] = sample_host_memory,
        enter_hold_s: float = 3.0,
        exit_hold_s: float = 25.0,
    ) -> None:
        self._clock = clock
        self._sampler = sampler
        self.enter_hold_s = float(enter_hold_s)
        self.exit_hold_s = float(exit_hold_s)
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._async_waiters: dict[asyncio.Event, asyncio.AbstractEventLoop] = {}
        self._level: str = NORMAL
        self._pending_level: str | None = None
        self._pending_since: float | None = None
        self._last_sample: HostMemorySample | None = None
        self._sampling: object | None = None
        self._host_tree_private_bytes: int | None = None
        self._host_metrics_at: float = 0.0
        self._transitions = 0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._critical_callbacks: list[Callable[[str], None]] = []
        self._actions: deque[
            tuple[str, str, tuple[Callable[[str], None], ...], HostMemorySample | None]
        ] = deque()
        self._dispatching = False

    @property
    def level(self) -> str:
        with self._lock:
            return self._level

    @property
    def last_sample(self) -> HostMemorySample | None:
        with self._lock:
            return self._last_sample

    def is_background_paused(self) -> bool:
        return self.level != NORMAL

    def add_transition_callback(self, callback: Callable[[str], None]) -> None:
        with self._lock:
            if isinstance(callback, MethodType):
                try:
                    listener = _BoundTransitionCallback(callback, self)
                except TypeError:
                    # A slotted owner without __weakref__ needs a strong callback.
                    pass
                else:
                    self._critical_callbacks.append(listener)
                    return
            self._critical_callbacks.append(callback)

    def record_host_metrics(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Ingest deduplicated Electron app.getAppMetrics() totals pushed every 10s."""
        # Empty Electron samples report zero. Only a positive, lossless JS
        # byte count can replace a good reading or extend its lifetime.
        for key in ("total_private_bytes", "total_working_set_bytes"):
            value = payload.get(key)
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            if type(value) is not int or not 0 < value < 2**53:
                continue
            with self._lock:
                self._host_tree_private_bytes = value
                self._host_metrics_at = self._clock()
            break
        return self.status_snapshot()

    def _fresh_host_tree_bytes(self, now: float) -> int | None:
        if self._host_tree_private_bytes is not None and (now - self._host_metrics_at) <= 30.0:
            return self._host_tree_private_bytes
        return None

    def _classify_instant(self, sample: HostMemorySample) -> str:
        total = sample.total_phys_bytes or (16 * GB)
        low_ram_machine = total < 12 * GB
        avail = sample.avail_phys_bytes
        commit = sample.avail_commit_bytes
        mac = sample.macos_vm_pressure
        rss = sample.python_rss_bytes
        tree = sample.tree_private_bytes
        cg = sample.cgroup_utilization

        # CRITICAL checks
        crit_phys = (900 * MB) if low_ram_machine else max(int(1.2 * GB), int(0.08 * total))
        crit_rss = int(1.3 * GB) if low_ram_machine else int(2.0 * GB)
        if (
            (avail is not None and avail < crit_phys)
            or (commit is not None and commit < 1 * GB)
            or (mac is not None and mac >= 4)
            or rss >= crit_rss
            or (cg is not None and cg >= 0.90)
        ):
            return CRITICAL

        # PRESSURE checks
        pres_phys = int(1.8 * GB) if low_ram_machine else max(int(2.5 * GB), int(0.16 * total))
        pres_rss = int(850 * MB) if low_ram_machine else int(1.2 * GB)
        if (
            (avail is not None and avail < pres_phys)
            or (commit is not None and commit < 2 * GB)
            or (mac is not None and mac >= 2)
            or rss >= pres_rss
            or (tree is not None and tree >= int(2.5 * GB))
        ):
            return PRESSURE
        return NORMAL

    def _can_exit_critical(self, sample: HostMemorySample) -> bool:
        if not _has_capacity_reading(sample):
            return False
        total = sample.total_phys_bytes or (16 * GB)
        exit_phys = max(int(2.0 * GB), int(0.13 * total)) if total >= 12 * GB else int(1.3 * GB)
        exit_rss = int(1.5 * GB) if total >= 12 * GB else int(1.0 * GB)
        if sample.avail_phys_bytes is not None and sample.avail_phys_bytes < exit_phys:
            return False
        if sample.avail_commit_bytes is not None and sample.avail_commit_bytes < int(1.8 * GB):
            return False
        if sample.macos_vm_pressure is not None and sample.macos_vm_pressure > 2:
            return False
        if sample.python_rss_bytes >= exit_rss:
            return False
        if sample.cgroup_utilization is not None and sample.cgroup_utilization >= 0.85:
            return False
        return True

    def _can_exit_pressure(self, sample: HostMemorySample) -> bool:
        if not _has_capacity_reading(sample):
            return False
        total = sample.total_phys_bytes or (16 * GB)
        exit_phys = max(int(3.5 * GB), int(0.22 * total)) if total >= 12 * GB else int(2.2 * GB)
        exit_rss = int(1.0 * GB) if total >= 12 * GB else int(700 * MB)
        if sample.avail_phys_bytes is not None and sample.avail_phys_bytes < exit_phys:
            return False
        if sample.avail_commit_bytes is not None and sample.avail_commit_bytes < 3 * GB:
            return False
        if sample.macos_vm_pressure is not None and sample.macos_vm_pressure > 1:
            return False
        if sample.python_rss_bytes >= exit_rss:
            return False
        if sample.tree_private_bytes is not None and sample.tree_private_bytes >= int(2.2 * GB):
            return False
        return True

    def _collect_sample(self, tree: int | None) -> HostMemorySample | None:
        try:
            return self._sampler(tree)
        except OSError:
            logger.debug("Memory sample unavailable", exc_info=True)
            return None

    def evaluate(
        self,
        sample: HostMemorySample | None = None,
        *,
        now: float | None = None,
    ) -> str:
        """Evaluate one memory telemetry sample with 3s enter / 25s exit hysteresis."""
        ts = self._clock() if now is None else float(now)
        # OS probes (including first-time imports) may block. Keep the state
        # readable and discard the result if a newer poll or power event wins.
        with self._lock:
            if self._level == SUSPENDED or self._stop_event.is_set():
                return self._level
            token = self._sampling = object()
            tree = self._fresh_host_tree_bytes(ts)
        if sample is None:
            sample = self._collect_sample(tree)
        with self._transition():
            if token is not self._sampling:
                return self._level
            self._sampling = None
            self._last_sample = sample
            if sample is None:
                self._pending_level = None
                self._pending_since = None
                return self._level

            instant = self._classify_instant(sample)
            current = self._level

            # Escalation path: NORMAL -> PRESSURE, NORMAL -> CRITICAL, PRESSURE -> CRITICAL
            if _LEVEL_RANK[instant] > _LEVEL_RANK[current]:
                target = instant
                if self._pending_level != target:
                    self._pending_level = target
                    self._pending_since = ts
                elif (
                    self._pending_since is not None
                    and (ts - self._pending_since) >= self.enter_hold_s
                ):
                    self._set_level_locked(target, sample=sample)

            # De-escalation path (strict step-wise hysteresis >= 25s)
            elif current == CRITICAL:
                if self._can_exit_critical(sample):
                    if self._pending_level != PRESSURE:
                        self._pending_level = PRESSURE
                        self._pending_since = ts
                    elif (
                        self._pending_since is not None
                        and (ts - self._pending_since) >= self.exit_hold_s
                    ):
                        self._set_level_locked(PRESSURE)
                else:
                    self._pending_level = None
                    self._pending_since = None

            elif current == PRESSURE:
                if self._can_exit_pressure(sample):
                    if self._pending_level != NORMAL:
                        self._pending_level = NORMAL
                        self._pending_since = ts
                    elif (
                        self._pending_since is not None
                        and (ts - self._pending_since) >= self.exit_hold_s
                    ):
                        self._set_level_locked(NORMAL)
                else:
                    self._pending_level = None
                    self._pending_since = None
            else:
                self._pending_level = None
                self._pending_since = None
        return self.level

    @contextmanager
    def _transition(self) -> Iterator[None]:
        # Publish state under the condition lock. Model unloads and cache
        # sweeps acquire their own locks and may call back into the guard.
        with self._lock:
            yield
            if self._dispatching or not self._actions:
                return
            self._dispatching = True
        try:
            while True:
                with self._lock:
                    if not self._actions:
                        self._dispatching = False
                        return
                    prev, level, callbacks, sample = self._actions.popleft()
                logger.info("ResourceGuard level transition: %s -> %s", prev, level)
                self._apply_transition_actions(level, callbacks, sample=sample)
        except BaseException:
            with self._lock:
                self._dispatching = False
            raise

    def _set_level_locked(self, next_level: str, *, sample: HostMemorySample | None = None) -> None:
        prev = self._level
        if prev == next_level:
            return
        self._level = next_level
        self._pending_level = None
        self._pending_since = None
        self._transitions += 1
        if next_level == NORMAL:
            self._wake_waiters_locked()
        self._actions.append((prev, next_level, tuple(self._critical_callbacks), sample))

    def _apply_transition_actions(
        self,
        level: str,
        callbacks: tuple[Callable[[str], None], ...],
        *,
        sample: HostMemorySample | None = None,
    ) -> None:
        # Importing unused retrieval providers to reclaim an empty cache costs
        # memory and can block on the import lock during desktop startup.
        if level in (PRESSURE, CRITICAL):
            try:
                module = loaded_modules.get("deeptutor.services.rag.memory_governor")
                governor = getattr(module, "governor", None)
                if governor is not None:
                    governor.sweep(mode="half" if level == PRESSURE else "clear")
            except Exception:
                logger.debug("%s governor sweep failed", level, exc_info=True)
        if level == PRESSURE:
            release_unused_memory(aggressive=False)
        elif level == CRITICAL:
            try:
                rerank_mod = loaded_modules.get("deeptutor.services.rag.pipelines.native.rerank")
                clear_cache = getattr(rerank_mod, "clear_reranker_cache", None)
                if callable(clear_cache):
                    clear_cache()
            except Exception:
                pass
            # On Windows host-wide pressure can be unrelated to this small process.
            # A full GC followed by EmptyWorkingSet then faults the hot API back in.
            # Keep cache eviction and the critical pause. A renderer OOM (no sample),
            # an unknown RSS or our own high-water event still need the full reclaim.
            light_reclaim = (
                sys.platform == "win32"
                and sample is not None
                and 0 < sample.python_rss_bytes < get_rss_high_water_mb() * MB
            )
            if not light_reclaim:
                # Idle worker threads can retain SQLite pages and mappings
                # indefinitely. The pool retires active leases on return.
                try:
                    storage = loaded_modules.get("deeptutor.services.storage.sqlite_conn")
                    drain = getattr(storage, "close_thread_local_connections", None)
                    if callable(drain):
                        drain()
                except Exception:
                    logger.debug("SQLite pool reclaim failed", exc_info=True)
            release_unused_memory(aggressive=not light_reclaim)
        for cb in callbacks:
            try:
                cb(level)
            except Exception:
                logger.debug("ResourceGuard callback failed", exc_info=True)

    def trigger_external_pressure(self, level: str) -> str:
        """Immediate pressure escalation triggered by Electron (e.g., renderer OOM)."""
        normalized = str(level or "").upper()
        if normalized not in {NORMAL, PRESSURE, CRITICAL}:
            raise ValueError(f"Unsupported pressure level: {level}")
        with self._transition():
            if self._level != SUSPENDED:
                self._sampling = None
                self._set_level_locked(normalized)
        return self.level

    def on_power_suspend(self) -> str:
        with self._transition():
            self._sampling = None
            self._set_level_locked(SUSPENDED)
        return self.level

    def on_power_resume(self, sample: HostMemorySample | None = None) -> str:
        with self._lock:
            if self._stop_event.is_set():
                return self._level
            suspended = self._level == SUSPENDED
            if suspended:
                # A short sleep can leave the pre-suspend process tree inside
                # its TTL. Do not admit background work before sampling afresh.
                self._host_tree_private_bytes = None
                token = self._sampling = object()
        if not suspended:
            return self.evaluate(sample)
        if sample is None:
            sample = self._collect_sample(None)
        with self._transition():
            if token is not self._sampling:
                return self._level
            self._sampling = None
            next_level = PRESSURE
            if sample is not None:
                next_level = self._classify_instant(sample)
                if next_level == NORMAL and not _has_capacity_reading(sample):
                    next_level = PRESSURE
            self._last_sample = sample
            self._set_level_locked(next_level, sample=sample)
        return self.level

    def reject_if_critical(self) -> None:
        if self.level == CRITICAL:
            raise MemoryCriticalError()

    def _wake_waiters_locked(self) -> None:
        self._cond.notify_all()
        for wake, loop in tuple(self._async_waiters.items()):
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:
                # The async owner may have already torn down its loop.
                self._async_waiters.pop(wake, None)

    def wait_background_slot_sync(
        self, *, timeout: float | None = None, poll_interval: float = 0.25
    ) -> bool:
        """Wait for NORMAL. Timeouts return False, shutdown cancels the worker."""
        deadline = None if timeout is None else (self._clock() + max(0.0, timeout))
        with self._cond:
            stopped = self._stop_event
            while not stopped.is_set():
                if self._level == NORMAL:
                    return True
                if deadline is not None:
                    remaining = deadline - self._clock()
                    if remaining <= 0:
                        return False
                    self._cond.wait(timeout=min(poll_interval, remaining))
                else:
                    self._cond.wait()
            # Unbounded callers continue rendering if we simply return False.
            raise WorkerCancelledError("Resource guard stopped")

    async def wait_background_slot(
        self, *, timeout: float | None = None, poll_interval: float = 0.25
    ) -> bool:
        """Wait at a safe page boundary and propagate cancellation on shutdown."""
        deadline = None if timeout is None else (self._clock() + max(0.0, timeout))
        with self._lock:
            stopped = self._stop_event
            if self._level == NORMAL and not stopped.is_set():
                return True
            wake = asyncio.Event()
            self._async_waiters[wake] = asyncio.get_running_loop()
        try:
            while True:
                with self._lock:
                    if stopped.is_set():
                        raise asyncio.CancelledError("Resource guard stopped")
                    if self._level == NORMAL:
                        return True
                    wake.clear()
                if deadline is None:
                    await wake.wait()
                    continue
                remaining = deadline - self._clock()
                if remaining <= 0:
                    return False
                try:
                    async with asyncio.timeout(min(poll_interval, remaining)):
                        await wake.wait()
                except TimeoutError:
                    pass
        finally:
            with self._lock:
                self._async_waiters.pop(wake, None)

    def effective_ollama_num_ctx(
        self, requested: int | None = None, *, default: int = 16384
    ) -> int:
        if requested is not None and requested > 0:
            return int(requested)
        if self.level == CRITICAL:
            return min(int(default), 8192)
        return int(default)

    def vector_scan_concurrency(self, cpu_count: int | None = None) -> int:
        lvl = self.level
        if lvl == CRITICAL:
            return 1
        if lvl in {PRESSURE, SUSPENDED}:
            return 2
        cores = cpu_count if cpu_count is not None else (os.cpu_count() or 4)
        return max(1, min(int(cores), 8))

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            if self._stop_event.is_set():
                # Never revive waiters or a slow monitor from an earlier run.
                self._stop_event = threading.Event()
            self._thread = threading.Thread(
                target=self._monitor_loop,
                args=(self._stop_event,),
                daemon=True,
                name="lucern-resource-guard",
            )
            self._thread.start()

    def stop(self) -> None:
        with self._cond:
            self._sampling = None
            self._stop_event.set()
            self._wake_waiters_locked()
            thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _monitor_loop(self, stopped: threading.Event) -> None:
        while not stopped.is_set():
            try:
                self.evaluate()
            except Exception:
                logger.debug("ResourceGuard poll failed", exc_info=True)
            interval = 10.0 if active_turn_count() > 0 else 5.0
            stopped.wait(interval)

    def status_snapshot(self) -> dict[str, Any]:
        with self._lock:
            sample = self._last_sample
            return {
                "level": self._level,
                "transitions": self._transitions,
                "avail_phys_bytes": sample.avail_phys_bytes if sample else None,
                "avail_commit_bytes": sample.avail_commit_bytes if sample else None,
                "python_rss_bytes": sample.python_rss_bytes if sample else 0,
                "tree_private_bytes": self._fresh_host_tree_bytes(self._clock()),
                "vector_scan_concurrency": self.vector_scan_concurrency(),
                "effective_ollama_num_ctx": self.effective_ollama_num_ctx(),
            }

    def diagnostics_summary(self) -> dict[str, Any]:
        """Strict zero-PII summary matching A1 DiagnosticsBundleBuilder._summary() enum contract."""
        with self._lock:
            sample = self._last_sample
            return {
                "status": self._level.lower(),
                "transitions": self._transitions,
                "avail_phys_mb": round(sample.avail_phys_bytes / MB, 1)
                if sample and sample.avail_phys_bytes is not None
                else -1,
                "avail_commit_mb": round(sample.avail_commit_bytes / MB, 1)
                if sample and sample.avail_commit_bytes is not None
                else -1,
                "python_rss_mb": round(sample.python_rss_bytes / MB, 1) if sample else 0,
                "background_paused": self._level != NORMAL,
            }


_GUARD: ResourceGuard | None = None
_GUARD_LOCK = threading.Lock()


def get_resource_guard() -> ResourceGuard:
    global _GUARD
    with _GUARD_LOCK:
        if _GUARD is None:
            _GUARD = ResourceGuard()
            try:
                from deeptutor.services.diagnostics.bundle import register_diagnostics_provider

                register_diagnostics_provider("resource_guard_stats", _GUARD.diagnostics_summary)
            except Exception:
                pass
        return _GUARD


def reset_resource_guard() -> None:
    global _GUARD
    with _GUARD_LOCK:
        if _GUARD is not None:
            _GUARD.stop()
        _GUARD = None
