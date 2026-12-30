"""Sleep/resume power-event coordinator, lease grace renewal, and A4 resume hooks (ADR-A2 §6.1)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import closing
import logging
from pathlib import Path
import sqlite3
import sys
import threading
import time
from types import SimpleNamespace
from typing import Any

from deeptutor.runtime.resource_guard import get_resource_guard
from deeptutor.services.storage.sqlite_conn import connect_sqlite

logger = logging.getLogger(__name__)

_HOOK_LOCK = threading.Lock()
_RESUME_HOOKS: list[Callable[[float], Any]] = []
_SUSPEND_HOOKS: list[Callable[[], Any]] = []
_STATE_LOCK = threading.Lock()
_SUSPENDED = False
_SUSPENDED_AT: float | None = None
_LAST_RESUME_AT: float = 0.0
_RESUME_COUNT = 0
_TRAY_BACKGROUND = False
_STANDALONE_STATE = SimpleNamespace(power_resume_task=None)


def register_power_resume_hook(callback: Callable[[float], Any]) -> None:
    """Register an optional hook (e.g. A4 E2EE sync) invoked after OS power-resume."""
    with _HOOK_LOCK:
        if callback not in _RESUME_HOOKS:
            _RESUME_HOOKS.append(callback)


def unregister_power_resume_hook(callback: Callable[[float], Any]) -> None:
    with _HOOK_LOCK:
        if callback in _RESUME_HOOKS:
            _RESUME_HOOKS.remove(callback)


def register_power_suspend_hook(callback: Callable[[], Any]) -> None:
    """Register an optional hook (e.g. E3 focus_ledger / LocalLlamaSupervisor) invoked on OS suspend."""
    with _HOOK_LOCK:
        if callback not in _SUSPEND_HOOKS:
            _SUSPEND_HOOKS.append(callback)


def unregister_power_suspend_hook(callback: Callable[[], Any]) -> None:
    with _HOOK_LOCK:
        if callback in _SUSPEND_HOOKS:
            _SUSPEND_HOOKS.remove(callback)


def is_power_suspended() -> bool:
    with _STATE_LOCK:
        return _SUSPENDED


def _passive_wal_checkpoints(home: Path) -> int:
    data_root = Path(home) / "data"
    if not data_root.is_dir():
        return 0
    count = 0
    for rel in (
        "user/chat_history.db",
        "user/workspace/reading/_catalog.sqlite3",
        "user/workspace/learning/mastery/mastery.sqlite3",
        "user/deterministic_sync.sqlite3",
        "user/learning_profile/focus_ledger.sqlite3",
        "user/learning_profile/calc_drill.sqlite3",
    ):
        db = data_root / rel
        if not db.is_file():
            continue
        try:
            # Suspend maintenance must not leave a pooled handle behind on Windows.
            with closing(connect_sqlite(db, timeout=1.0, pooled=False)) as conn:
                row = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            # PASSIVE can return normally despite a competing checkpoint or a
            # reader pinning frames. Leave those frames for a later checkpoint.
            if row is not None:
                busy, frames, written = row
                if busy == 0 and frames >= 0 and written == frames:
                    count += 1
        except sqlite3.Error:
            continue
    return count


def _renew_coordinator_leases(app: Any, extra_seconds: float) -> int:
    """Extend active in-memory turn leases after OS sleep so GetTickCount64 jump never kills them."""
    renewed = 0
    container = getattr(getattr(app, "state", None), "application_container", None)
    coord = getattr(container, "coordinator", None)
    if coord is None:
        return 0
    # MemoryCoordinator keeps `_leases: dict[str, _Lease]` with monotonic `expires_at`.
    leases = getattr(coord, "_leases", None)
    if isinstance(leases, dict):
        now = time.monotonic()
        bump = max(30.0, float(extra_seconds) + 30.0)
        for lease in list(leases.values()):
            if hasattr(lease, "expires_at"):
                lease.expires_at = max(float(lease.expires_at), now + bump)
                renewed += 1
    return renewed


def _renew_web_source_leases(app: Any, extra_seconds: float) -> int:
    renewed = 0
    supervisor = getattr(getattr(app, "state", None), "background_supervisor", None)
    scheduler = getattr(supervisor, "web_source_scheduler", None) or getattr(
        getattr(app, "state", None), "web_source_scheduler", None
    )
    repo = getattr(scheduler, "repo", None)
    extend_fn = getattr(repo, "extend_active_leases", None)
    if callable(extend_fn):
        try:
            renewed = int(extend_fn(extra_ms=int(max(30.0, extra_seconds) * 1000)))
        except Exception:
            logger.debug("WebSource lease renewal skipped", exc_info=True)
    return renewed


def _reset_outbound_pools() -> bool:
    try:
        from deeptutor.services.llm import transport_pool

        reset_fn = getattr(transport_pool, "reset_pool", None)
        if callable(reset_fn):
            reset_fn()
            return True
    except Exception:
        logger.debug("transport_pool.reset_pool unavailable", exc_info=True)
    return False


async def _retire_resume_task(owner: Any) -> None:
    previous = getattr(owner, "power_resume_task", None)
    if previous is None or previous is asyncio.current_task():
        return
    if not previous.done():
        if not previous.cancelling():
            previous.cancel()
        await asyncio.gather(previous, return_exceptions=True)
    if owner.power_resume_task is previous:
        owner.power_resume_task = None


async def _post_resume_catchup(
    sleep_duration_ms: float,
    *,
    retry_delays: tuple[float, ...] = (3.0, 5.0, 15.0, 45.0),
    is_current: Callable[[], bool] = lambda: True,
    scheduler: Any = None,
) -> None:
    """Delayed post-wake catch-up with backoff (3s initial settle, then 5s/15s/45s retries)."""
    if retry_delays:
        await asyncio.sleep(retry_delays[0])
    backoffs = retry_delays[1:] if len(retry_delays) > 1 else ()

    # Reuse only the leader's running scheduler. It owns opt-in settings, the
    # sync lock, push protection after a failed pull and reminder deduplication.
    for attempt in range(len(backoffs) + 1):
        if not is_current():
            return
        if scheduler is None or not scheduler.stats["running"]:
            break
        try:
            result = await scheduler.run_startup_webdav_pull()
            if not result.get("skipped") or result.get("reason") != "error":
                break
        except Exception:
            logger.debug("Post-resume WebDAV pull failed", exc_info=True)
        if attempt < len(backoffs) and scheduler.stats["running"] and is_current():
            await asyncio.sleep(backoffs[attempt])

    # 2. Dispatch any due reminders missed while sleeping
    if not is_current():
        return
    try:
        if scheduler is not None and scheduler.stats["running"]:
            await scheduler.tick_reminders()
    except Exception:
        logger.debug("Post-resume reminder dispatch skipped", exc_info=True)

    # 3. Notify registered A4 / plugin resume hooks
    with _HOOK_LOCK:
        hooks = tuple(_RESUME_HOOKS)
    for hook in hooks:
        if not is_current():
            return
        try:
            result = hook(sleep_duration_ms)
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            logger.debug("Power-resume hook failed", exc_info=True)

    # 4. Resume interrupted local_ocr_jobs when ResourceGuard is NORMAL
    if not is_current():
        return
    try:
        from deeptutor.reading.vision_ocr import resume_interrupted_local_ocr_jobs

        await resume_interrupted_local_ocr_jobs()
    except Exception:
        logger.debug("Post-resume local_ocr_jobs check skipped", exc_info=True)

    # 5. Resume paused/interrupted AudioOverview 2.0 synthesis jobs when ResourceGuard is NORMAL
    if not is_current():
        return
    try:
        from deeptutor.capabilities.audio_overview.checkpoint import (
            resume_interrupted_audio_overview_jobs,
        )

        await resume_interrupted_audio_overview_jobs()
    except Exception:
        logger.debug("Post-resume audio_overview_jobs check skipped", exc_info=True)


def _read_on_battery() -> bool:
    try:
        import psutil

        bat = psutil.sensors_battery()
        return bool(bat is not None and bat.power_plugged is False)
    except Exception:  # noqa: BLE001
        return False


async def _notify_llama_supervisor(state: str, *, on_battery: bool = False) -> float | None:
    mod = sys.modules.get("deeptutor.services.llm.local_llama_supervisor")
    if mod is None:
        return None
    fn = getattr(mod, "notify_supervisor_power_event", None)
    if callable(fn):
        try:
            res = fn(state, on_battery=on_battery)
            if asyncio.iscoroutine(res):
                return await res
            return res
        except Exception:  # noqa: BLE001
            logger.debug("LocalLlamaSupervisor power notification failed", exc_info=True)
    return None


def _truncate_focus_ledger_on_suspend(home_dir: Path, suspend_at: float | None = None) -> int:
    try:
        from deeptutor.services.focus_ledger.service import truncate_open_focus_segments

        return int(truncate_open_focus_segments(home_dir, suspend_at=suspend_at))
    except Exception:
        logger.debug("Focus ledger suspend truncation skipped", exc_info=True)
        return 0


async def handle_power_event(
    app: Any,
    home: Path,
    *,
    state: str,
    sleep_duration_ms: float = 0.0,
    schedule_catchup: bool = True,
) -> dict[str, Any]:
    """Handle `suspend` / `resume` / `tray_background` / `foreground` transitions from Electron."""
    global _SUSPENDED, _SUSPENDED_AT, _LAST_RESUME_AT, _RESUME_COUNT, _TRAY_BACKGROUND
    normalized = str(state or "").strip().lower()
    guard = get_resource_guard()
    owner = getattr(app, "state", _STANDALONE_STATE)

    if normalized == "suspend":
        # The ledger uses wall time, while sleep duration uses the monotonic
        # clock. Capture the cutoff before hooks or a busy writer can delay us.
        cutoff = time.time()
        with _STATE_LOCK:
            _SUSPENDED = True
            _SUSPENDED_AT = time.monotonic()
            suspended_after = _RESUME_COUNT

        def still_suspended() -> bool:
            with _STATE_LOCK:
                return _SUSPENDED and _RESUME_COUNT == suspended_after

        def finish_suspend() -> tuple[int, int]:
            # Recheck on the worker too. It may have waited in the executor
            # while a new foreground session opened a focus segment.
            truncated = _truncate_focus_ledger_on_suspend(home, cutoff) if still_suspended() else 0
            checkpoints = _passive_wal_checkpoints(home) if still_suspended() else 0
            return truncated, checkpoints

        guard.on_power_suspend()
        await _retire_resume_task(owner)
        with _HOOK_LOCK:
            suspend_hooks = tuple(_SUSPEND_HOOKS)
        for hook in suspend_hooks:
            if not still_suspended():
                break
            try:
                result = hook()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                logger.debug("Power-suspend hook failed", exc_info=True)
        if still_suspended():
            await _notify_llama_supervisor("suspend")
        truncated_focus, checkpointed = (0, 0)
        if still_suspended():
            truncated_focus, checkpointed = await asyncio.to_thread(finish_suspend)
        return {
            "state": "suspend",
            "guard_level": guard.level,
            "checkpointed_dbs": checkpointed,
            "truncated_focus_segments": truncated_focus,
        }

    if normalized == "resume":
        with _STATE_LOCK:
            started_sleep = _SUSPENDED_AT
            _SUSPENDED = False
            _SUSPENDED_AT = None
            _LAST_RESUME_AT = time.monotonic()
            _RESUME_COUNT += 1
            generation = _RESUME_COUNT

        def is_current() -> bool:
            # A slow supervisor acknowledgement may outlive another sleep/wake cycle.
            with _STATE_LOCK:
                return (
                    not _SUSPENDED and generation == _RESUME_COUNT and getattr(owner, "ready", True)
                )

        async def catchup() -> None:
            try:
                await _post_resume_catchup(
                    inferred_ms,
                    is_current=is_current,
                    scheduler=getattr(owner, "practice_bg_scheduler", None),
                )
            finally:
                if owner.power_resume_task is asyncio.current_task():
                    owner.power_resume_task = None

        inferred_ms = (
            float(sleep_duration_ms)
            if sleep_duration_ms > 0
            else (max(0.0, (time.monotonic() - started_sleep) * 1000.0) if started_sleep else 0.0)
        )
        pool_reset = _reset_outbound_pools()
        turn_leases = _renew_coordinator_leases(app, inferred_ms / 1000.0)
        web_leases = _renew_web_source_leases(app, inferred_ms / 1000.0)
        guard_level = guard.on_power_resume()
        await _retire_resume_task(owner)
        if is_current():
            await _notify_llama_supervisor("resume")
        if schedule_catchup and is_current():
            owner.power_resume_task = asyncio.create_task(
                catchup(), name="lucern-power-resume-catchup"
            )
        return {
            "state": "resume",
            "sleep_duration_ms": round(inferred_ms, 1),
            "pool_reset": pool_reset,
            "renewed_turn_leases": turn_leases,
            "renewed_web_leases": web_leases,
            "guard_level": guard_level,
        }

    if normalized == "tray_background":
        with _STATE_LOCK:
            _TRAY_BACKGROUND = True
        on_battery = _read_on_battery()
        sup_timeout = await _notify_llama_supervisor("tray_background", on_battery=on_battery)
        timeout_s = (
            float(sup_timeout) if sup_timeout is not None else (90.0 if on_battery else 120.0)
        )
        return {
            "state": "tray_background",
            "idle_timeout_s": timeout_s,
            "on_battery": on_battery,
        }

    if normalized == "foreground":
        with _STATE_LOCK:
            _TRAY_BACKGROUND = False
        sup_timeout = await _notify_llama_supervisor("foreground")
        timeout_s = float(sup_timeout) if sup_timeout is not None else 600.0
        return {
            "state": "foreground",
            "idle_timeout_s": timeout_s,
        }

    raise ValueError(f"Unsupported power-event state: {state}")
