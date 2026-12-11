"""Writer admission and account-wide consistent snapshots for the desktop host."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from fastapi import HTTPException
from starlette.responses import JSONResponse

from deeptutor.services.storage.sqlite_conn import connect_sqlite, is_readonly_schema_mode

_OPERATIONS = {
    "/internal/maintenance/vault-unlock",
    "/internal/maintenance/quiesce",
    "/internal/maintenance/shutdown",
    "/internal/maintenance/power-event",
    "/internal/maintenance/host-metrics",
    "/internal/maintenance/memory-pressure",
    "/api/settings/backup/export",
}


class MaintenanceQuiesceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] in {"GET", "OPTIONS", "HEAD"}
            or scope["path"] in _OPERATIONS
        ):
            return await self.app(scope, receive, send)
        if is_readonly_schema_mode():
            response = JSONResponse(
                {
                    "code": "schema_newer_than_app",
                    "detail": "Database schema was created by a newer Lucern version; writes are locked to protect data.",
                },
                423,
            )
            return await response(scope, receive, send)
        state = scope["app"].state
        if getattr(state, "maintenance_pending", False):
            response = JSONResponse(
                {"detail": "Backup snapshot in progress."}, 503, headers={"Retry-After": "2"}
            )
            return await response(scope, receive, send)
        state.maintenance_writers = getattr(state, "maintenance_writers", 0) + 1
        try:
            await self.app(scope, receive, send)
        finally:
            state.maintenance_writers -= 1


def _capture(data: Path, stage: Path, profile: str, deadline: float) -> None:
    from deeptutor.services.backup.engine import _no_links, freeze_snapshot

    def check_deadline():
        if time.monotonic() >= deadline:
            raise TimeoutError("Backup snapshot hold expired.")

    with ExitStack() as stack:
        accounts = [data]
        for directory in ("users", "partners"):
            bucket = _no_links(data / directory)
            if bucket.is_dir():
                accounts.extend(
                    _no_links(account) for account in sorted(bucket.iterdir()) if account.is_dir()
                )
        for account in accounts:
            check_deadline()
            runtime = _no_links(account / "user/.runtime")
            runtime.mkdir(parents=True, exist_ok=True)
            handle = stack.enter_context(
                closing(
                    connect_sqlite(
                        _no_links(runtime / "workspace-activity.sqlite3"), wal=False, timeout=0
                    )
                )
            )
            handle.execute("BEGIN EXCLUSIVE")
        freeze_snapshot(data, stage, profile, check_deadline)


async def create_snapshot(app, home: Path, profile: str = "full", max_hold_ms: int = 15000) -> dict:
    from deeptutor.services.backup.engine import PROFILES, _no_links

    if (
        not isinstance(profile, str)
        or profile not in PROFILES
        or type(max_hold_ms) is not int
        or not 100 <= max_hold_ms <= 15000
    ):
        raise HTTPException(422, "Invalid backup profile or hold time.")
    state = app.state
    if getattr(state, "maintenance_pending", False):
        raise HTTPException(409, "Another snapshot is in progress.")
    container = getattr(state, "application_container", None)
    if container is not None and container.settings.backend_workers != 1:
        # Other workers can run filesystem jobs without holding the desktop's middleware barrier.
        raise HTTPException(409, "Offline backup is required for a multi-worker deployment.")
    if container is not None and container.runtime_registry.owner_turn_count():
        raise HTTPException(409, "active_turns")
    index_job = getattr(state, "backup_fts_rebuild", None)
    if index_job is not None and not index_job.done():
        raise HTTPException(409, "Reading indexes are rebuilding.")
    start = time.monotonic()
    deadline = start + max_hold_ms / 1000
    supervisor = getattr(state, "background_supervisor", None)
    identifier = uuid4().hex
    stage = _no_links(home / ".backup-stage" / identifier)
    paused = False
    state.maintenance_pending = True
    try:
        stage.mkdir(parents=True, mode=0o700)
        while getattr(state, "maintenance_writers", 0):
            if time.monotonic() >= deadline:
                raise TimeoutError("Busy writers did not drain.")
            await asyncio.sleep(0.01)
        if container is not None and container.runtime_registry.owner_turn_count():
            raise HTTPException(409, "active_turns")
        if supervisor is not None:
            paused = True
            await asyncio.wait_for(supervisor.close(), max(0.001, deadline - time.monotonic()))
        from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool

        await asyncio.to_thread(checkpoint_and_close_sqlite_pool)
        job = asyncio.create_task(
            asyncio.to_thread(_capture, home / "data", stage, profile, deadline)
        )
        try:
            await asyncio.shield(job)
        except asyncio.CancelledError:
            # The file copier must finish and release its leases before new writers are admitted.
            await job
            raise
        return {
            "stage_dir": str(stage),
            "snapshot_epoch_id": identifier,
            "quiesce_ms": round((time.monotonic() - start) * 1000),
        }
    except BaseException as exc:
        import shutil

        shutil.rmtree(stage, ignore_errors=True)
        if isinstance(exc, (TimeoutError, sqlite3.OperationalError)):
            raise HTTPException(
                409, "Data is busy. Retry the backup after active writes finish."
            ) from exc
        raise
    finally:
        try:
            if paused:
                await supervisor.start()
        finally:
            state.maintenance_pending = False


def rebuild_reading_indexes(data: Path) -> int:
    from deeptutor.reading.fts_index import ReadingFtsIndex
    from deeptutor.reading.store import ReadingStore
    from deeptutor.services.backup.engine import _no_links

    count = 0
    for base in (data,):
        for pattern in (
            "user/workspace/reading",
            "users/*/user/workspace/reading",
            "partners/*/user/workspace/reading",
            "**/.deeptutor/data/user/workspace/reading",
        ):
            for candidate in base.glob(pattern):
                root = _no_links(candidate)
                if not root.is_dir():
                    continue
                store = ReadingStore(root)
                fts = ReadingFtsIndex(db_path=root / "reading_fts.sqlite3")
                fts.sync_from_reading_store(store)
                fts.sync_annotations_from_reading_store(store)
                count += 1
    return count
