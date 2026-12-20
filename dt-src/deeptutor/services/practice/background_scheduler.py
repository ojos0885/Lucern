"""R78 Batch 78.1 — Automatic Background Reminder & WebDAV Sync Scheduler.

Eliminates the "manual buttons only" gap left in R76 by running a lightweight,
fail-soft asyncio daemon owned by FastAPI ``lifespan``:

1. **Scheduled Due Reminders**: polls every 5 minutes (15-minute slot window)
   and dispatches privacy-strict Bark / Feishu / WeCom / ServerChan reminders
   exactly once per ``(local_date, HH:MM)`` slot, resilient to restarts.
2. **Startup WebDAV Pull**: when WebDAV ``enabled`` and ``auto_sync`` are on,
   quietly pulls and idempotently merges remote FSRS updates shortly after boot
   (always saving a rolling local pre-sync backup first).
3. **Debounced Post-Review WebDAV Push**: after any review or card mutation,
   coalesces rapid writes behind a 30-second debounce timer into a single clean
   gzip snapshot upload, plus a bounded final flush during graceful shutdown.

Architectural boundary: belongs to TARN Core (``harvest`` domain) and MUST NOT
import ``deeptutor.api``.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
import time
from typing import Any, Callable

logger = logging.getLogger(__name__)

DEFAULT_REMINDER_POLL_SECONDS = 300.0  # 5 minutes
DEFAULT_DEBOUNCE_PUSH_SECONDS = 30.0
DEFAULT_STARTUP_PULL_DELAY_SECONDS = 3.0
DEFAULT_SHUTDOWN_FLUSH_TIMEOUT_SECONDS = 6.0


def _default_db_path() -> Path:
    from deeptutor.services.session import get_sqlite_session_store

    return get_sqlite_session_store().db_path


class PracticeBackgroundScheduler:
    """In-process non-blocking daemon for scheduled reminders and WebDAV auto-sync."""

    def __init__(
        self,
        *,
        db_path_resolver: Callable[[], Path] | None = None,
        reminder_poll_seconds: float = DEFAULT_REMINDER_POLL_SECONDS,
        debounce_push_seconds: float = DEFAULT_DEBOUNCE_PUSH_SECONDS,
        startup_pull_delay_seconds: float = DEFAULT_STARTUP_PULL_DELAY_SECONDS,
        reminder_config_path: Path | None = None,
        webdav_config_path: Path | None = None,
        webdav_backup_dir: Path | None = None,
    ) -> None:
        self._resolve_db_path = db_path_resolver or _default_db_path
        self._poll_seconds = max(0.05, float(reminder_poll_seconds))
        self._debounce_seconds = max(0.05, float(debounce_push_seconds))
        self._startup_delay = max(0.0, float(startup_pull_delay_seconds))
        self._reminder_config_path = reminder_config_path
        self._webdav_config_path = webdav_config_path
        self._webdav_backup_dir = webdav_backup_dir

        self._started = False
        self._stop_event: asyncio.Event | None = None
        self._loop_task: asyncio.Task[None] | None = None
        self._push_task: asyncio.Task[None] | None = None
        self._dirty_db_path: Path | None = None
        self._mutation_revision = 0
        self._sync_lock: asyncio.Lock | None = None
        self._stats: dict[str, Any] = {
            "started_at": None,
            "last_reminder_tick_at": None,
            "reminders_sent": 0,
            "startup_pulls": 0,
            "auto_pushes": 0,
            "last_error": "",
        }

    def _lock(self) -> asyncio.Lock:
        if self._sync_lock is None:
            self._sync_lock = asyncio.Lock()
        return self._sync_lock

    @property
    def stats(self) -> dict[str, Any]:
        return {
            **self._stats,
            "running": self._started,
            "pending_push": self._dirty_db_path is not None,
        }

    def start(self) -> None:
        """Start the background loop on the currently running asyncio event loop."""
        if self._started:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.debug("No running event loop; PracticeBackgroundScheduler start deferred.")
            return
        self._started = True
        self._stop_event = asyncio.Event()
        self._stats["started_at"] = time.time()
        self._loop_task = loop.create_task(self._run_loop(), name="tarn-practice-bg-scheduler")

    async def _run_loop(self) -> None:
        assert self._stop_event is not None
        # 1. Brief delay so app readiness is never blocked, then quiet startup WebDAV pull
        if self._startup_delay > 0:
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._startup_delay)
                return
            except asyncio.TimeoutError:
                pass
        await self.run_startup_webdav_pull()

        # 2. Periodic due-reminder inspection loop
        while not self._stop_event.is_set():
            await self.tick_reminders()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_seconds)
                break
            except asyncio.TimeoutError:
                continue

    async def run_startup_webdav_pull(self, *, transport: Any = None) -> dict[str, Any]:
        """Pull remote WebDAV snapshot quietly if enabled & auto_sync are turned on."""
        from .webdav_sync import load_webdav_config_raw, pull_webdav_snapshot

        try:
            cfg = load_webdav_config_raw(config_path=self._webdav_config_path)
            if not cfg.get("enabled") or not cfg.get("auto_sync", True):
                return {"skipped": True, "reason": "disabled"}
            if not str(cfg.get("base_url") or "").strip():
                return {"skipped": True, "reason": "unconfigured"}
            db_path = self._resolve_db_path()
            async with self._lock():
                result = await pull_webdav_snapshot(
                    db_path,
                    config_path=self._webdav_config_path,
                    backup_dir=self._webdav_backup_dir,
                    transport=transport,
                )
            self._startup_pull_blocked = False
            self._stats["startup_pulls"] += 1
            logger.info(
                "TARN startup WebDAV auto-pull succeeded: updated_cards=%s inserted_events=%s",
                result.get("updated_cards", 0),
                result.get("inserted_events", 0),
            )
            return result
        except FileNotFoundError:
            self._startup_pull_blocked = False
            return {"skipped": True, "reason": "no_remote_snapshot"}
        except Exception as exc:  # noqa: BLE001
            # SYNC-H2: Block automatic pushes until a remote pull succeeds so a stale local DB
            # cannot silently clobber newer remote data after a transient startup failure.
            self._startup_pull_blocked = True
            self._stats["last_error"] = f"startup_pull: {exc}"
            logger.debug("TARN startup WebDAV auto-pull skipped/failed softly: %s", exc)
            return {"skipped": True, "reason": "error", "detail": str(exc)}

    async def tick_reminders(
        self,
        *,
        now: float | None = None,
        transport: Any = None,
    ) -> dict[str, Any]:
        """Inspect scheduled reminder slots and dispatch once per matching slot."""
        now_ts = float(now) if now is not None else time.time()
        self._stats["last_reminder_tick_at"] = now_ts
        from .due_reminders import (
            dispatch_due_reminder,
            load_reminder_config_raw,
            matching_due_slot,
        )

        try:
            cfg = load_reminder_config_raw(config_path=self._reminder_config_path)
            slot_key = matching_due_slot(cfg, now_ts)
            if not slot_key:
                return {"sent": False, "reason": "outside_slot"}
            if not str(cfg.get("webhook_url") or "").strip():
                return {"sent": False, "reason": "missing_webhook"}
            db_path = self._resolve_db_path()
            result = await dispatch_due_reminder(
                db_path,
                force=False,
                dry_run=False,
                config_path=self._reminder_config_path,
                now=now_ts,
                slot_override=slot_key,
                transport=transport,
            )
            if result.get("sent"):
                self._stats["reminders_sent"] += 1
                logger.info(
                    "TARN scheduled due reminder sent: channel=%s slot=%s due=%s",
                    result.get("channel"),
                    slot_key,
                    result.get("due_count"),
                )
            return result
        except Exception as exc:  # noqa: BLE001
            self._stats["last_error"] = f"reminder_tick: {exc}"
            logger.debug("TARN scheduled reminder tick failed softly: %s", exc)
            return {"sent": False, "reason": "error", "detail": str(exc)}

    def notify_practice_mutated(self, db_path: Path | None = None) -> bool:
        """Mark practice DB dirty and schedule a debounced WebDAV auto-push."""
        try:
            from .webdav_sync import load_webdav_config_raw

            cfg = load_webdav_config_raw(config_path=self._webdav_config_path)
            if not cfg.get("enabled") or not cfg.get("auto_sync", True):
                return False
            if not str(cfg.get("base_url") or "").strip():
                return False
        except Exception:  # noqa: BLE001
            return False

        target_db = db_path or self._resolve_db_path()
        self._mutation_revision += 1
        self._dirty_db_path = target_db

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False

        if self._push_task is not None and not self._push_task.done():
            self._push_task.cancel()
        self._push_task = loop.create_task(
            self._debounced_push_worker(),
            name="tarn-webdav-debounced-push",
        )
        return True

    async def _debounced_push_worker(self) -> None:
        try:
            await asyncio.sleep(self._debounce_seconds)
            await self.flush_pending_webdav_push()
        except asyncio.CancelledError:
            return

    async def flush_pending_webdav_push(self, *, transport: Any = None) -> dict[str, Any]:
        """Execute pending WebDAV push immediately if dirty."""
        target_db = self._dirty_db_path
        if target_db is None:
            return {"pushed": False, "reason": "clean"}
        try:
            from .webdav_sync import load_webdav_config_raw

            cfg = load_webdav_config_raw(config_path=self._webdav_config_path)
            if not cfg.get("enabled") or not cfg.get("auto_sync", True):
                return {"pushed": False, "reason": "disabled"}
            if getattr(self, "_startup_pull_blocked", False):
                pull_res = await self.run_startup_webdav_pull(transport=transport)
                if pull_res.get("reason") == "error":
                    return {"pushed": False, "reason": "blocked_by_failed_pull"}
            async with self._lock():
                from .webdav_sync import push_webdav_snapshot

                if self._dirty_db_path != target_db:
                    return {"pushed": False, "reason": "superseded"}
                revision = self._mutation_revision
                res = await push_webdav_snapshot(
                    target_db,
                    config_path=self._webdav_config_path,
                    backup_dir=self._webdav_backup_dir,
                    transport=transport,
                )
            # A new review on the same path may arrive during the upload.
            if self._dirty_db_path == target_db and self._mutation_revision == revision:
                self._dirty_db_path = None
            self._stats["auto_pushes"] += 1
            logger.info(
                "TARN auto WebDAV push succeeded: cards=%s bytes=%s",
                res.get("card_count", 0),
                res.get("bytes_uploaded", 0),
            )
            return {"pushed": True, **res}
        except Exception as exc:  # noqa: BLE001
            # Keep _dirty_db_path set so the next push retries instead of dropping changes!
            self._stats["last_error"] = f"auto_push: {exc}"
            logger.debug("TARN auto WebDAV push failed softly: %s", exc)
            return {"pushed": False, "reason": "error", "detail": str(exc)}

    async def shutdown(
        self,
        *,
        flush_timeout: float = DEFAULT_SHUTDOWN_FLUSH_TIMEOUT_SECONDS,
        transport: Any = None,
    ) -> None:
        """Stop background loop and flush any pending WebDAV push before exit."""
        self._started = False
        if self._stop_event is not None:
            self._stop_event.set()
        if self._loop_task is not None and not self._loop_task.done():
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        self._loop_task = None

        if self._push_task is not None and not self._push_task.done():
            self._push_task.cancel()
            try:
                await self._push_task
            except asyncio.CancelledError:
                pass
        self._push_task = None

        if self._dirty_db_path is not None:
            try:
                await asyncio.wait_for(
                    self.flush_pending_webdav_push(transport=transport),
                    timeout=max(0.5, float(flush_timeout)),
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug("TARN shutdown WebDAV flush skipped/timed out: %s", exc)


_SINGLETON: PracticeBackgroundScheduler | None = None


def get_practice_background_scheduler() -> PracticeBackgroundScheduler:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = PracticeBackgroundScheduler()
    return _SINGLETON


def notify_practice_mutated(db_path: Path | None = None) -> bool:
    """Best-effort trigger for debounced WebDAV auto-sync after a practice mutation."""
    try:
        return get_practice_background_scheduler().notify_practice_mutated(db_path)
    except Exception:  # noqa: BLE001
        return False


__all__ = [
    "DEFAULT_REMINDER_POLL_SECONDS",
    "DEFAULT_DEBOUNCE_PUSH_SECONDS",
    "PracticeBackgroundScheduler",
    "get_practice_background_scheduler",
    "notify_practice_mutated",
]
