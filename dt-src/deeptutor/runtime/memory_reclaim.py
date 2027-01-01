"""Best-effort memory reclamation, RSS high-water triggers, and short-lived isolated workers.

Designed for 8 GB thin-and-light laptops so long-lived FastAPI processes never
accumulate unbounded native RSS from large PDF batch extraction or heavy SymPy
symbolic algebra:
- Short-lived isolated worker subprocesses (``PYTHONSAFEPATH=1``, strict wall-clock
  timeout, Windows Job Object / POSIX process-group hard termination) return 100%
  of physical RSS to the OS immediately on child exit.
- Explicit RSS high-water mark trigger + Windows ``EmptyWorkingSet`` / Linux
  ``malloc_trim`` / macOS ``malloc_zone_pressure_relief`` active reclamation.
- Structured diagnostics snapshot for stress/soak verification.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager, suppress
from dataclasses import dataclass
import gc
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from typing import TYPE_CHECKING, Any, Literal

# The desktop resource sampler imports this module before any worker is needed.
if TYPE_CHECKING:
    from deeptutor.core.pure_math_sandbox import PureMathExecOutcome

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
_last_working_set_trim = -60.0

# 8 GB laptop defaults (overridable via LUCERN_RSS_HIGH_WATER_MB)
DEFAULT_RSS_HIGH_WATER_MB = 512.0
DEFAULT_PDF_ISOLATION_PAGE_THRESHOLD = 20
DEFAULT_PDF_ISOLATION_FILE_BYTES = 4 * 1024 * 1024
_MAX_PDF_WORKER_TIMEOUT_S = 120.0
_PDF_PAGES_COUNT_RE_A = re.compile(rb"/Type\s*/Pages\b[^>]{0,400}?/Count\s+(\d+)")
_PDF_PAGES_COUNT_RE_B = re.compile(rb"/Count\s+(\d+)[^>]{0,400}?/Type\s*/Pages\b")
_PDF_PAGE_OBJ_RE = re.compile(rb"/Type\s*/Page(?![sA-Za-z])")


@dataclass
class _ReclaimDiagnosticsState:
    reclaim_calls: int = 0
    aggressive_reclaim_calls: int = 0
    high_water_triggers: int = 0
    empty_working_set_calls: int = 0
    last_trigger_ts: float = 0.0
    last_rss_before_bytes: int = 0
    last_rss_after_bytes: int = 0
    last_reclaimed_bytes: int = 0
    total_reclaimed_bytes: int = 0
    peak_observed_rss_bytes: int = 0
    last_strategy: str = "noop"
    isolated_worker_runs: int = 0
    isolated_worker_sympy_runs: int = 0
    isolated_worker_pdf_runs: int = 0
    isolated_worker_timeouts: int = 0
    isolated_worker_peak_rss_bytes: int = 0
    last_worker_exit_reclaimed_bytes: int = 0
    inprocess_fast_runs: int = 0


_metrics_lock = threading.Lock()
_metrics = _ReclaimDiagnosticsState()


def get_rss_high_water_mb(override_mb: float | None = None) -> float:
    """Return active RSS high-water mark threshold in MiB."""
    if override_mb is not None:
        return max(16.0, float(override_mb))
    raw = (os.environ.get("LUCERN_RSS_HIGH_WATER_MB") or "").strip()
    if raw:
        with suppress(ValueError):
            val = float(raw)
            if val >= 16.0:
                return val
    return DEFAULT_RSS_HIGH_WATER_MB


def get_process_rss_bytes() -> int:
    """Return current process physical Resident Set Size (WorkingSet on Windows) in bytes."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t),
                ]

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.argtypes = []
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.K32GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
            pmc = _PROCESS_MEMORY_COUNTERS_EX()
            pmc.cb = ctypes.sizeof(pmc)
            if k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return int(pmc.WorkingSetSize)
        except Exception:
            logger.debug("Windows K32GetProcessMemoryInfo unavailable", exc_info=True)
        return 0

    if sys.platform.startswith("linux"):
        try:
            statm = Path("/proc/self/statm").read_text(encoding="ascii").split()
            if len(statm) >= 2:
                page_size = os.sysconf("SC_PAGE_SIZE")
                return int(statm[1]) * int(page_size)
        except Exception:
            pass

    try:
        import resource

        raw = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return raw if sys.platform == "darwin" else raw * 1024
    except Exception:
        return 0


def get_process_rss_mb() -> float:
    """Return current process RSS in MiB."""
    return round(get_process_rss_bytes() / (1024.0 * 1024.0), 3)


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


def _trim_windows_working_set(kernel32: Any) -> tuple[bool, str]:
    """Invoke Windows K32EmptyWorkingSet / psapi.EmptyWorkingSet with SetProcessWorkingSetSize fallback."""
    import ctypes
    from ctypes import wintypes

    get_current_process = kernel32.GetCurrentProcess
    get_current_process.argtypes = []
    get_current_process.restype = wintypes.HANDLE
    proc = get_current_process()

    empty_ws = getattr(kernel32, "K32EmptyWorkingSet", None)
    if empty_ws is not None:
        empty_ws.argtypes = [wintypes.HANDLE]
        empty_ws.restype = wintypes.BOOL
        if empty_ws(proc):
            return True, "empty_working_set"

    with suppress(Exception):
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi_empty = getattr(psapi, "EmptyWorkingSet", None)
        if psapi_empty is not None:
            psapi_empty.argtypes = [wintypes.HANDLE]
            psapi_empty.restype = wintypes.BOOL
            if psapi_empty(proc):
                return True, "empty_working_set"

    set_ws = kernel32.SetProcessWorkingSetSize
    set_ws.argtypes = [
        wintypes.HANDLE,
        ctypes.c_size_t,
        ctypes.c_size_t,
    ]
    set_ws.restype = wintypes.BOOL
    size_max = ctypes.c_size_t(-1).value
    if set_ws(proc, size_max, size_max):
        return True, "set_working_set_size"
    return False, "heap_compact"


def release_unused_memory(
    *,
    aggressive: bool = False,
    force_working_set_trim: bool = False,
) -> tuple[int, bool]:
    """Collect cycles and ask the OS allocator to return free heap pages (ADR-A2 §2.3)."""
    global _last_working_set_trim
    rss_before = get_process_rss_bytes()
    collected = gc.collect(2 if (aggressive or force_working_set_trim) else 1)
    trimmed = False
    strategy = "gc_only"
    used_empty_ws = False
    try:
        import ctypes

        if sys.platform.startswith("linux"):
            libc = ctypes.CDLL(None)
            malloc_trim = getattr(libc, "malloc_trim", None)
            if malloc_trim is not None:
                malloc_trim.argtypes = [ctypes.c_size_t]
                malloc_trim.restype = ctypes.c_int
                trimmed = bool(malloc_trim(0))
                if trimmed:
                    strategy = "malloc_trim"
        elif sys.platform == "darwin":
            libc = ctypes.CDLL("libc.dylib")
            relief = getattr(libc, "malloc_zone_pressure_relief", None)
            if relief is not None:
                relief.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
                relief.restype = ctypes.c_size_t
                relief(None, 0)
                trimmed = True
                strategy = "malloc_zone_pressure_relief"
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
                strategy = "heap_compact"
            if aggressive or force_working_set_trim:
                now = time.monotonic()
                with _activity_lock:
                    can_trim_ws = (
                        force_working_set_trim
                        or (_active_turns == 0)
                        or ((now - _last_working_set_trim) >= 60.0)
                    )
                    if can_trim_ws:
                        _last_working_set_trim = now
                if can_trim_ws:
                    ws_ok, ws_strategy = _trim_windows_working_set(kernel32)
                    if ws_ok:
                        trimmed = True
                        strategy = ws_strategy
                        used_empty_ws = ws_strategy == "empty_working_set"
    except Exception:
        logger.debug("OS heap reclaim unavailable", exc_info=True)

    rss_after = get_process_rss_bytes()
    reclaimed = max(0, rss_before - rss_after)
    with _metrics_lock:
        _metrics.reclaim_calls += 1
        if aggressive or force_working_set_trim:
            _metrics.aggressive_reclaim_calls += 1
        if used_empty_ws:
            _metrics.empty_working_set_calls += 1
        _metrics.last_rss_before_bytes = rss_before
        _metrics.last_rss_after_bytes = rss_after
        _metrics.last_reclaimed_bytes = reclaimed
        _metrics.total_reclaimed_bytes += reclaimed
        _metrics.peak_observed_rss_bytes = max(
            _metrics.peak_observed_rss_bytes, rss_before, rss_after
        )
        _metrics.last_strategy = strategy
    return collected, trimmed


def check_rss_high_water_and_reclaim(
    *,
    high_water_mb: float | None = None,
    rss_bytes_override: int | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Check current RSS against high-water mark and actively reclaim when exceeded.

    Uses Windows ``EmptyWorkingSet`` (or Linux ``malloc_trim`` / macOS
    ``malloc_zone_pressure_relief``) when triggered and updates diagnostics.
    """
    threshold_mb = get_rss_high_water_mb(high_water_mb)
    threshold_bytes = int(threshold_mb * 1024 * 1024)
    rss_before = (
        max(0, int(rss_bytes_override))
        if rss_bytes_override is not None
        else get_process_rss_bytes()
    )
    if rss_bytes_override is None:
        with _metrics_lock:
            _metrics.peak_observed_rss_bytes = max(_metrics.peak_observed_rss_bytes, rss_before)

    if not force and rss_before < threshold_bytes:
        return {
            "triggered": False,
            "rss_before_bytes": rss_before,
            "rss_after_bytes": rss_before,
            "reclaimed_bytes": 0,
            "high_water_mb": threshold_mb,
            "collected_objects": 0,
            "os_trimmed": False,
            "strategy": "noop",
        }

    collected, trimmed = release_unused_memory(aggressive=True, force_working_set_trim=True)
    with _metrics_lock:
        _metrics.high_water_triggers += 1
        _metrics.last_trigger_ts = time.time()
        strategy = _metrics.last_strategy
        rss_after = _metrics.last_rss_after_bytes or get_process_rss_bytes()
        if rss_bytes_override is not None:
            reclaimed = max(0, rss_before - rss_after)
        else:
            rss_before = _metrics.last_rss_before_bytes or rss_before
            reclaimed = _metrics.last_reclaimed_bytes

    return {
        "triggered": True,
        "rss_before_bytes": rss_before,
        "rss_after_bytes": rss_after,
        "reclaimed_bytes": reclaimed,
        "high_water_mb": threshold_mb,
        "collected_objects": collected,
        "os_trimmed": trimmed,
        "strategy": strategy,
    }


def get_memory_reclaim_diagnostics(*, high_water_mb: float | None = None) -> dict[str, Any]:
    """Return JSON-serializable RSS & reclamation diagnostics for stress tests and observability."""
    rss_bytes = get_process_rss_bytes()
    threshold_mb = get_rss_high_water_mb(high_water_mb)
    with _metrics_lock:
        _metrics.peak_observed_rss_bytes = max(_metrics.peak_observed_rss_bytes, rss_bytes)
        snap = {
            "platform": sys.platform,
            "pid": os.getpid(),
            "rss_bytes": rss_bytes,
            "rss_mb": round(rss_bytes / (1024.0 * 1024.0), 3),
            "high_water_mb": threshold_mb,
            "above_high_water": rss_bytes >= int(threshold_mb * 1024 * 1024),
            "active_turns": active_turn_count(),
            "reclaim_calls": _metrics.reclaim_calls,
            "aggressive_reclaim_calls": _metrics.aggressive_reclaim_calls,
            "high_water_triggers": _metrics.high_water_triggers,
            "empty_working_set_calls": _metrics.empty_working_set_calls,
            "last_trigger_ts": _metrics.last_trigger_ts,
            "last_rss_before_bytes": _metrics.last_rss_before_bytes,
            "last_rss_after_bytes": _metrics.last_rss_after_bytes,
            "last_reclaimed_bytes": _metrics.last_reclaimed_bytes,
            "total_reclaimed_bytes": _metrics.total_reclaimed_bytes,
            "peak_observed_rss_bytes": _metrics.peak_observed_rss_bytes,
            "last_strategy": _metrics.last_strategy,
            "isolated_worker_runs": _metrics.isolated_worker_runs,
            "isolated_worker_sympy_runs": _metrics.isolated_worker_sympy_runs,
            "isolated_worker_pdf_runs": _metrics.isolated_worker_pdf_runs,
            "isolated_worker_timeouts": _metrics.isolated_worker_timeouts,
            "isolated_worker_peak_rss_bytes": _metrics.isolated_worker_peak_rss_bytes,
            "last_worker_exit_reclaimed_bytes": _metrics.last_worker_exit_reclaimed_bytes,
            "inprocess_fast_runs": _metrics.inprocess_fast_runs,
        }
    return snap


def reset_memory_reclaim_diagnostics() -> None:
    """Reset diagnostic counters (primarily for isolated tests and stress benchmarks)."""
    global _metrics
    with _metrics_lock:
        _metrics = _ReclaimDiagnosticsState()


def should_use_ephemeral_worker(
    workload: Literal["sympy", "pdf", "generic"],
    *,
    code: str = "",
    estimated_pages: int = 0,
    file_size_bytes: int = 0,
    rss_bytes: int | None = None,
    high_water_mb: float | None = None,
    force_subprocess: bool | None = None,
) -> tuple[bool, str]:
    """Decide whether to route *workload* to a short-lived isolated worker subprocess.

    Normal short arithmetic stays low-overhead in-process, while heavy SymPy,
    large PDFs, or high main-process RSS automatically isolate into a short-lived
    child process so 100% of child physical RSS returns to the OS on exit.
    """
    if force_subprocess is True:
        return True, "forced_subprocess"
    if force_subprocess is False:
        return False, "forced_inprocess"

    threshold_mb = get_rss_high_water_mb(high_water_mb)
    cur_rss = rss_bytes if rss_bytes is not None else get_process_rss_bytes()
    if cur_rss >= int(threshold_mb * 1024 * 1024):
        return True, "rss_high_water"

    if workload == "sympy":
        from deeptutor.core.pure_math_sandbox import is_heavy_pure_math_workload

        if is_heavy_pure_math_workload(code):
            return True, "heavy_sympy_workload"
        return False, "lightweight_inprocess"

    if workload == "pdf":
        if estimated_pages >= DEFAULT_PDF_ISOLATION_PAGE_THRESHOLD:
            return True, "large_pdf_page_count"
        if file_size_bytes >= DEFAULT_PDF_ISOLATION_FILE_BYTES:
            return True, "large_pdf_file_size"
        return False, "small_pdf_inprocess"

    return False, "lightweight_inprocess"


async def run_sympy_with_memory_guard(
    code: str,
    *,
    timeout_s: float = 15.0,
    max_output_chars: int = 10_000,
    stdin: str = "",
    force_subprocess: bool | None = None,
    high_water_mb: float | None = None,
    memory_limit_mb: int | None = None,
) -> PureMathExecOutcome:
    """Adaptive pure-math / SymPy executor with short-lived subprocess RSS isolation.

    - Light arithmetic under RSS high-water executes in-process for minimal latency.
    - Heavy SymPy/NumPy/SciPy code or high RSS pressure runs in an isolated child
      subprocess (``PYTHONSAFEPATH=1``, Job Object / process-tree kill) whose
      physical RSS is 100% returned to the OS immediately on exit.
    """
    from deeptutor.core.pure_math_sandbox import (
        run_ephemeral_sympy_worker_async,
        run_pure_math_inprocess,
    )

    use_sub, _reason = should_use_ephemeral_worker(
        "sympy",
        code=code,
        high_water_mb=high_water_mb,
        force_subprocess=force_subprocess,
    )
    if not use_sub:
        outcome = await asyncio.to_thread(
            run_pure_math_inprocess,
            code,
            timeout_s=timeout_s,
            max_output_chars=max_output_chars,
            stdin=stdin,
        )
        with _metrics_lock:
            _metrics.inprocess_fast_runs += 1
        return outcome

    outcome = await run_ephemeral_sympy_worker_async(
        code,
        timeout_s=timeout_s,
        max_output_chars=max_output_chars,
        stdin=stdin,
        memory_limit_mb=memory_limit_mb,
        allow_inprocess_fallback=getattr(sys, "frozen", False),
    )
    with _metrics_lock:
        _metrics.isolated_worker_runs += 1
        _metrics.isolated_worker_sympy_runs += 1
        if outcome.timed_out:
            _metrics.isolated_worker_timeouts += 1
        if outcome.child_peak_rss_bytes > 0:
            _metrics.isolated_worker_peak_rss_bytes = max(
                _metrics.isolated_worker_peak_rss_bytes,
                outcome.child_peak_rss_bytes,
            )
            _metrics.last_worker_exit_reclaimed_bytes = outcome.child_peak_rss_bytes
    await asyncio.to_thread(check_rss_high_water_and_reclaim, high_water_mb=high_water_mb)
    return outcome


def _estimate_pdf_page_count_fast(pdf_path: Path, file_size: int) -> int:
    """Estimate PDF page count using pure stdlib bytes scan (zero pypdfium2 import in parent)."""
    if file_size >= DEFAULT_PDF_ISOLATION_FILE_BYTES:
        return DEFAULT_PDF_ISOLATION_PAGE_THRESHOLD
    try:
        raw = pdf_path.read_bytes()
    except OSError:
        return 1
    tree_counts = [
        int(m.group(1))
        for pat in (_PDF_PAGES_COUNT_RE_A, _PDF_PAGES_COUNT_RE_B)
        for m in pat.finditer(raw)
    ]
    max_tree = max(tree_counts, default=0)
    page_objs = len(_PDF_PAGE_OBJ_RE.findall(raw))
    est = max(max_tree, page_objs)
    if est > 0:
        return est
    # PDF 1.5+ compressed object streams hide /Type /Page tokens inside Flate streams.
    if b"/ObjStm" in raw:
        return max(1, file_size // 12_000)
    return 1


_PDF_WORKER_FRAME_MARKER = "_pdf_worker_frame"


def _is_valid_pdf_worker_frame(obj: Any) -> bool:
    return isinstance(obj, dict) and isinstance(obj.get("ok"), bool)


def _parse_pdf_worker_json_frame(out_text: str) -> dict[str, Any] | None:
    """Parse structured JSON protocol frame from PDF worker stdout, tolerating stray output."""
    cleaned = (out_text or "").strip()
    if not cleaned:
        return None
    try:
        data = json.loads(cleaned)
        if _is_valid_pdf_worker_frame(data):
            return data
    except json.JSONDecodeError:
        pass
    from deeptutor.core.pure_math_sandbox import _decode_json_object_at_line_tail

    fallback_match: dict[str, Any] | None = None
    for line in reversed(cleaned.splitlines()):
        data = _decode_json_object_at_line_tail(line)
        if data is None or not _is_valid_pdf_worker_frame(data):
            continue
        if data.get(_PDF_WORKER_FRAME_MARKER) == 1:
            return data
        if fallback_match is None:
            fallback_match = data
    return fallback_match


def _pdf_batch_worker_main_from_stdin() -> None:
    """Short-lived child entrypoint for isolated PDF batch page text extraction.

    Opens the PDF solely through ``deeptutor.services.pdf_backend.open_pdf`` so
    the long-lived FastAPI parent process never loads PDFium native pages into
    its heap; exiting the process returns 100% of native C++ RSS to the OS.
    """
    orig_stdout = sys.stdout
    # Shield the JSON stdout protocol channel from any library/print output.
    sys.stdout = sys.stderr

    def _emit_frame(frame: dict[str, Any]) -> None:
        tagged = {**frame, _PDF_WORKER_FRAME_MARKER: 1}
        orig_stdout.write("\n" + json.dumps(tagged, ensure_ascii=False) + "\n")
        orig_stdout.flush()

    try:
        from deeptutor.core.pure_math_sandbox import _read_self_peak_rss_bytes

        try:
            payload = json.loads(sys.stdin.read())
            pdf_path = Path(str(payload["pdf_path"]))
            raw_pages = payload.get("page_numbers")
            start_page = int(payload.get("start_page") or 1)
            batch_size = max(1, int(payload.get("batch_size") or 25))
        except Exception as exc:
            _emit_frame({"ok": False, "error": f"invalid payload: {exc}"})
            return

        cwd = os.getcwd()
        sys.path = [p for p in sys.path if p and os.path.abspath(p) != os.path.abspath(cwd)]

        try:
            from deeptutor.services.pdf_backend import open_pdf

            pages_out: dict[str, str] = {}
            with open_pdf(pdf_path) as doc:
                total_pages = int(doc.page_count)
                if isinstance(raw_pages, list) and raw_pages:
                    targets = [
                        int(p)
                        for p in raw_pages
                        if isinstance(p, int)
                        and not isinstance(p, bool)
                        and 1 <= int(p) <= total_pages
                    ]
                else:
                    end_page = min(total_pages, start_page + batch_size - 1)
                    targets = list(range(max(1, start_page), end_page + 1))
                for page_no in targets:
                    pages_out[str(page_no)] = doc[page_no - 1].extract_text()
            _emit_frame(
                {
                    "ok": True,
                    "pid": os.getpid(),
                    "total_pages": total_pages,
                    "pages": pages_out,
                    "child_peak_rss_bytes": _read_self_peak_rss_bytes(),
                }
            )
        except Exception as exc:
            _emit_frame(
                {
                    "ok": False,
                    "pid": os.getpid(),
                    "error": f"{type(exc).__name__}: {exc}",
                    "child_peak_rss_bytes": _read_self_peak_rss_bytes(),
                }
            )
    finally:
        sys.stdout = orig_stdout


async def _run_pdf_batch_subprocess(
    pdf_path: Path,
    *,
    page_numbers: list[int] | None,
    start_page: int,
    batch_size: int,
    timeout_s: float,
    memory_limit_mb: int | None = None,
) -> dict[str, Any]:
    from deeptutor.core.pure_math_sandbox import (
        WindowsJobObject,
        _kill_child_tree,
        _minimal_child_env,
    )
    from deeptutor.runtime._task_timeout import wait_for_result

    package_root = str(Path(__file__).resolve().parents[2])
    harness = (
        "import sys; "
        "_o = sys.stdout; sys.stdout = sys.stderr; "
        f"p = {package_root!r}; "
        "sys.path.insert(0, p) if p not in sys.path else None; "
        "from deeptutor.runtime.memory_reclaim import _pdf_batch_worker_main_from_stdin; "
        "sys.stdout = _o; "
        "_pdf_batch_worker_main_from_stdin()"
    )
    payload_bytes = json.dumps(
        {
            "pdf_path": str(pdf_path.resolve()),
            "page_numbers": page_numbers,
            "start_page": start_page,
            "batch_size": batch_size,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    spawn_kwargs: dict[str, Any] = {
        "stdin": asyncio.subprocess.PIPE,
        "stdout": asyncio.subprocess.PIPE,
        "stderr": asyncio.subprocess.PIPE,
        "cwd": tempfile.gettempdir(),
        "env": _minimal_child_env(),
        "start_new_session": sys.platform != "win32",
    }
    if sys.platform == "win32":
        spawn_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        harness,
        **spawn_kwargs,
    )
    job: WindowsJobObject | None = None
    job_used = False
    try:
        if sys.platform == "win32" and process.pid:
            job = WindowsJobObject(memory_limit_mb=memory_limit_mb)
            job_used = job.assign_pid(process.pid)
        try:
            raw_out, raw_err = await wait_for_result(
                process.communicate(input=payload_bytes),
                timeout=timeout_s,
            )
        except asyncio.TimeoutError as exc:
            with _metrics_lock:
                _metrics.isolated_worker_timeouts += 1
            raise TimeoutError(f"PDF isolated worker timed out after {timeout_s:.1f}s") from exc
    except BaseException:
        # A pipe or allocation failure can also interrupt communicate() before
        # it joins the worker. The OS may have refused job assignment.
        from deeptutor.runtime._worker_cleanup import finish_worker_cleanup

        async def stop() -> None:
            await _kill_child_tree(process, job=job)
            with suppress(Exception):
                async with asyncio.timeout(3.0):
                    await process.wait()

        await finish_worker_cleanup(stop())
        raise
    finally:
        if job is not None:
            job.close()

    out_text = (raw_out or b"").decode("utf-8", errors="replace").strip()
    err_text = (raw_err or b"").decode("utf-8", errors="replace").strip()
    if not out_text:
        raise RuntimeError(err_text or f"PDF isolated worker exited with code {process.returncode}")
    data = _parse_pdf_worker_json_frame(out_text)
    if not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError(str((data or {}).get("error") or err_text or "PDF worker failed"))
    data["job_object_used"] = job_used
    return data


async def extract_pdf_pages_isolated_async(
    pdf_path: str | Path,
    *,
    page_numbers: list[int] | None = None,
    batch_size: int = 25,
    timeout_s: float = 30.0,
    force_subprocess: bool | None = None,
    high_water_mb: float | None = None,
    memory_limit_mb: int | None = None,
) -> dict[str, Any]:
    """Extract PDF pages in short-lived isolated subprocess batches to return 100% RSS on exit.

    Never imports ``pypdfium2`` into the parent process when running in
    ``ephemeral_subprocess`` mode; falls back to in-process extraction only for
    small PDFs below threshold when ``force_subprocess`` is not True (or when
    running inside a frozen executable without a spawnable Python binary).
    """
    target = Path(pdf_path)
    if not target.is_file():
        raise FileNotFoundError(f"PDF file not found: {target}")

    rss_before = get_process_rss_bytes()
    file_size = target.stat().st_size
    bounded_batch = max(1, min(int(batch_size), 100))
    bounded_timeout = max(1.0, min(float(timeout_s), _MAX_PDF_WORKER_TIMEOUT_S))
    requested_pages = (
        sorted(
            {
                int(p)
                for p in page_numbers
                if isinstance(p, int) and not isinstance(p, bool) and int(p) >= 1
            }
        )
        if page_numbers is not None
        else None
    )

    can_spawn = (not getattr(sys, "frozen", False)) and bool(
        getattr(sys, "executable", "") and Path(sys.executable).is_file()
    )
    if requested_pages is not None:
        estimated_pages = len(requested_pages)
    elif force_subprocess is not None:
        estimated_pages = 0
    else:
        estimated_pages = await asyncio.to_thread(_estimate_pdf_page_count_fast, target, file_size)
    use_sub, reason = should_use_ephemeral_worker(
        "pdf",
        estimated_pages=estimated_pages,
        file_size_bytes=file_size,
        rss_bytes=rss_before,
        high_water_mb=high_water_mb,
        force_subprocess=force_subprocess,
    )
    if use_sub and not can_spawn:
        use_sub = False
        reason = "frozen_runtime_fallback"

    if not use_sub:

        def _extract_inproc() -> tuple[dict[int, str], int]:
            from deeptutor.services.pdf_backend import open_pdf

            extracted: dict[int, str] = {}
            with open_pdf(target) as doc:
                total = int(doc.page_count)
                targets = (
                    [p for p in requested_pages if 1 <= p <= total]
                    if requested_pages is not None
                    else list(range(1, total + 1))
                )
                for pno in targets:
                    extracted[pno] = doc[pno - 1].extract_text()
            return extracted, total

        pages_map, total_pages = await asyncio.to_thread(_extract_inproc)
        with _metrics_lock:
            _metrics.inprocess_fast_runs += 1
        return {
            "pages": pages_map,
            "page_count": total_pages,
            "mode": "inprocess",
            "reason": reason,
            "batches": 1,
            "worker_pids": [os.getpid()],
            "child_peak_rss_bytes": 0,
            "job_object_used": False,
            "parent_rss_before_bytes": rss_before,
            "parent_rss_after_bytes": get_process_rss_bytes(),
        }

    pages_out: dict[int, str] = {}
    worker_pids: list[int] = []
    peak_child_rss = 0
    total_pages = 0
    batches = 0
    any_job_used = False

    if requested_pages is not None:
        if not requested_pages:
            return {
                "pages": {},
                "page_count": 0,
                "mode": "ephemeral_subprocess",
                "reason": reason,
                "batches": 0,
                "worker_pids": [],
                "child_peak_rss_bytes": 0,
                "job_object_used": False,
                "parent_rss_before_bytes": rss_before,
                "parent_rss_after_bytes": get_process_rss_bytes(),
            }
        for i in range(0, len(requested_pages), bounded_batch):
            chunk = requested_pages[i : i + bounded_batch]
            res = await _run_pdf_batch_subprocess(
                target,
                page_numbers=chunk,
                start_page=chunk[0],
                batch_size=len(chunk),
                timeout_s=bounded_timeout,
                memory_limit_mb=memory_limit_mb,
            )
            batches += 1
            total_pages = max(total_pages, int(res.get("total_pages") or 0))
            pid = int(res.get("pid") or 0)
            if pid:
                worker_pids.append(pid)
            child_rss = max(0, int(res.get("child_peak_rss_bytes") or 0))
            peak_child_rss = max(peak_child_rss, child_rss)
            any_job_used = any_job_used or bool(res.get("job_object_used"))
            for k, v in (res.get("pages") or {}).items():
                pages_out[int(k)] = str(v)
    else:
        start_page = 1
        while True:
            res = await _run_pdf_batch_subprocess(
                target,
                page_numbers=None,
                start_page=start_page,
                batch_size=bounded_batch,
                timeout_s=bounded_timeout,
                memory_limit_mb=memory_limit_mb,
            )
            batches += 1
            total_pages = int(res.get("total_pages") or 0)
            pid = int(res.get("pid") or 0)
            if pid:
                worker_pids.append(pid)
            child_rss = max(0, int(res.get("child_peak_rss_bytes") or 0))
            peak_child_rss = max(peak_child_rss, child_rss)
            any_job_used = any_job_used or bool(res.get("job_object_used"))
            for k, v in (res.get("pages") or {}).items():
                pages_out[int(k)] = str(v)
            start_page += bounded_batch
            if start_page > total_pages:
                break

    with _metrics_lock:
        _metrics.isolated_worker_runs += batches
        _metrics.isolated_worker_pdf_runs += batches
        if peak_child_rss > 0:
            _metrics.isolated_worker_peak_rss_bytes = max(
                _metrics.isolated_worker_peak_rss_bytes, peak_child_rss
            )
            _metrics.last_worker_exit_reclaimed_bytes = peak_child_rss

    await asyncio.to_thread(check_rss_high_water_and_reclaim, high_water_mb=high_water_mb)
    return {
        "pages": pages_out,
        "page_count": total_pages,
        "mode": "ephemeral_subprocess",
        "reason": reason,
        "batches": batches,
        "worker_pids": worker_pids,
        "child_peak_rss_bytes": peak_child_rss,
        "job_object_used": any_job_used,
        "parent_rss_before_bytes": rss_before,
        "parent_rss_after_bytes": get_process_rss_bytes(),
    }


def extract_pdf_pages_isolated(
    pdf_path: str | Path,
    *,
    page_numbers: list[int] | None = None,
    batch_size: int = 25,
    timeout_s: float = 30.0,
    force_subprocess: bool | None = None,
    high_water_mb: float | None = None,
    memory_limit_mb: int | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper around :func:`extract_pdf_pages_isolated_async`."""
    return asyncio.run(
        extract_pdf_pages_isolated_async(
            pdf_path,
            page_numbers=page_numbers,
            batch_size=batch_size,
            timeout_s=timeout_s,
            force_subprocess=force_subprocess,
            high_water_mb=high_water_mb,
            memory_limit_mb=memory_limit_mb,
        )
    )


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
    "DEFAULT_PDF_ISOLATION_FILE_BYTES",
    "DEFAULT_PDF_ISOLATION_PAGE_THRESHOLD",
    "DEFAULT_RSS_HIGH_WATER_MB",
    "active_turn_count",
    "cancel_idle_reclaim",
    "check_rss_high_water_and_reclaim",
    "extract_pdf_pages_isolated",
    "extract_pdf_pages_isolated_async",
    "get_memory_reclaim_diagnostics",
    "get_process_rss_bytes",
    "get_process_rss_mb",
    "get_rss_high_water_mb",
    "interactive_memory_scope",
    "release_unused_memory",
    "reset_memory_reclaim_diagnostics",
    "run_sympy_with_memory_guard",
    "schedule_memory_reclaim",
    "should_use_ephemeral_worker",
]
