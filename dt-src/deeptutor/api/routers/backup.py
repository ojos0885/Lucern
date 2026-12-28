"""Learning-record backup API (T9).

HTTP wrapper over the packaged learning-data backup engine. A child process
enforces the command deadline for large archives.

Three operations, mapping 1:1 onto the engine's subcommands:

* ``export``  — build a zip of learning data. The web UI always passes
  ``--no-secrets`` because the page promises "models and keys not included":
  model weights were never in scope, and API keys / password hashes are
  replaced by redacted copies inside the archive.
* ``verify``  — read-only: extract to a temp dir and re-check counts/hashes.
* ``restore`` — drill restore into an isolated directory. ``--apply`` is
  deliberately refused over HTTP: it replaces ``data/`` and the script itself
  requires the app to be stopped first, which a request handler serving that
  very app cannot guarantee. The refusal carries the exact CLI line.

Long work runs in a worker thread (``asyncio.to_thread``) so the event loop keeps
serving the UI that is polling for the result.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers.auth import require_admin
from deeptutor.runtime.home import PACKAGE_ROOT, get_runtime_home
from deeptutor.utils.subprocess_env import build_sanitized_env

router = APIRouter()

BACKUP_GLOB = "DeepTutor-backup-*.zip"
COMMAND_TIMEOUT_SECONDS = 600


class VerifyRequest(BaseModel):
    file: str | None = None


class RestoreRequest(BaseModel):
    file: str | None = None
    apply: bool = False


class TimeMachineSnapshotRequest(BaseModel):
    label: str = "manual"


class TimeMachineRestoreRequest(BaseModel):
    snapshot_id: str
    dry_run: bool = False


def _resolve_primary_learning_db(home: Path) -> Path:
    user_dir = home / "data" / "user"
    for candidate in (
        user_dir / "question_notebook.sqlite3",
        user_dir / "question_notebook.db",
        user_dir / "chat_history.db",
        home / "data" / "chat_history.db",
    ):
        if candidate.is_file():
            return candidate
    return user_dir / "question_notebook.sqlite3"


def _time_machine(home: Path):
    from deeptutor.services.backup.rolling_time_machine import RollingTimeMachine

    return RollingTimeMachine(
        db_path=_resolve_primary_learning_db(home),
        vault_dir=_backups_dir(home) / "time_machine",
    )


def _home() -> Path:
    return get_runtime_home()


def _backups_dir(home: Path) -> Path:
    directory = home / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _resolve_backup(home: Path, name: str | None) -> Path:
    """Latest backup when *name* is omitted, else an exact file inside backups/.

    Resolved paths are re-checked against the backups directory: the request
    body names a file, and a name like ``../../data/user/chat_history.db`` must
    not read or restore anything outside the folder this API advertises.
    """

    directory = _backups_dir(home).resolve()
    if name:
        candidate = (directory / Path(name).name).resolve()
        if directory != candidate.parent and directory not in candidate.parents:
            raise HTTPException(status_code=400, detail="备份文件必须在 backups 目录内。")
        if not candidate.exists():
            raise HTTPException(status_code=404, detail=f"备份不存在：{candidate.name}")
        return candidate
    latest = sorted(
        directory.glob(BACKUP_GLOB),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not latest:
        raise HTTPException(status_code=404, detail="还没有备份文件，先导出一份。")
    return latest[0]


def _archive_state(path: Path) -> dict[str, Any]:
    """Can this file be opened as a finished archive? Reads no member data.

    Older exports or interrupted file copies may lack a central directory or
    the final manifest. Only the verify operation checks hashes and counts.
    """

    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, OSError, EOFError) as exc:
        return {
            "readable": False,
            "entries": 0,
            "has_manifest": False,
            "problem": str(exc) or exc.__class__.__name__,
        }
    has_manifest = "manifest.json" in names
    return {
        "readable": True,
        "entries": len(names),
        "has_manifest": has_manifest,
        "problem": None if has_manifest else "archive has no manifest.json yet",
    }


def _recent_backups(directory: Path, limit: int = 20) -> list[dict[str, Any]]:
    """Newest first, each row carrying whether it can be verified at all."""

    now = time.time()
    rows: list[dict[str, Any]] = []
    for path in sorted(
        directory.glob(BACKUP_GLOB),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )[:limit]:
        stat = path.stat()
        state = _archive_state(path)
        if not state["readable"]:
            kind = "unreadable"
        elif not state["has_manifest"]:
            kind = "incomplete"
        else:
            kind = "ready"
        rows.append(
            {
                "file": path.name,
                "size_bytes": stat.st_size,
                "modified_at": stat.st_mtime,
                "age_seconds": max(0, int(now - stat.st_mtime)),
                "state": kind,
                **state,
            }
        )
    return rows


def _resolve_backup_only_finished(home: Path, name: str | None) -> tuple[Path, list[str]]:
    """Explicit name wins; otherwise the newest archive that can be verified.

    "The latest backup" used to mean the newest file, so a backup that had been
    writing for half a second made the page say its own archive had problems.
    The skipped (unfinished) names travel with the result so the UI can say
    which file it actually used instead of silently restoring an older one.
    """

    if name:
        return _resolve_backup(home, name), []
    directory = _backups_dir(home)
    rows = _recent_backups(directory, limit=50)
    if not rows:
        raise HTTPException(status_code=404, detail="还没有备份文件，先导出一份。")
    for index, row in enumerate(rows):
        if row["state"] == "ready":
            return directory / row["file"], [item["file"] for item in rows[:index]]
    # Nothing finished: hand the newest to the tool so its own error is shown,
    # instead of a misleading "no backup".
    return directory / rows[0]["file"], []


def _run_tool(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    # Desktop Python runs in safe-path mode. Use only this installed core,
    # never the working directory, an inherited PYTHONPATH or a user site.
    bootstrap = (
        "import sys; sys.path.insert(0, sys.argv.pop(1)); "
        "from deeptutor.services.backup.engine import main; sys.exit(main())"
    )
    command = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        "-c",
        bootstrap,
        str(PACKAGE_ROOT),
        "--home",
        str(home),
        *args,
    ]
    try:
        return subprocess.run(
            command,
            cwd=PACKAGE_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=COMMAND_TIMEOUT_SECONDS,
            check=False,
            env=build_sanitized_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504,
            detail=f"备份命令超过 {COMMAND_TIMEOUT_SECONDS} 秒未完成，已中止。",
        ) from exc


def _lines(process: subprocess.CompletedProcess[str]) -> list[str]:
    return [line.rstrip() for line in (process.stdout or "").splitlines() if line.strip()]


def _error_detail(process: subprocess.CompletedProcess[str]) -> str:
    interesting = [
        line.rstrip()
        for line in ((process.stderr or "") + "\n" + (process.stdout or "")).splitlines()
        if line.strip()
    ]
    return "\n".join(interesting[-12:]) or f"退出码 {process.returncode}"


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as archive:
            return json.loads(archive.read("manifest.json"))
    except (OSError, KeyError, ValueError):
        # A corrupt archive is reported by `verify`; the export summary simply
        # carries no manifest-derived counts.
        return {}


def _exported_path(lines: list[str]) -> Path | None:
    for line in lines:
        match = re.match(r"^created (.+)$", line)
        if match:
            return Path(match.group(1).strip())
    return None


def _summary(zip_path: Path) -> dict[str, Any]:
    manifest = _read_manifest(zip_path)
    stat = zip_path.stat()
    return {
        "profile": manifest.get("profile", "full"),
        "file": zip_path.name,
        "path": str(zip_path),
        "size_bytes": stat.st_size,
        "modified_at": stat.st_mtime,
        "created_at": manifest.get("created_at"),
        "files": len(manifest.get("files", [])),
        "total_bytes": manifest.get("total_bytes", 0),
        "learning_counts": manifest.get("learning_counts", {}),
        "counts": manifest.get("counts", {}),
        "no_secrets": bool((manifest.get("options") or {}).get("no_secrets")),
        "redacted": manifest.get("redacted", []),
    }


@router.get(
    "/list",
    response_model=settings_responses.ListBackupsResponse,
    response_model_exclude_unset=True,
)
async def list_backups() -> dict[str, Any]:
    """Newest first; only metadata, so the page can render before any work."""

    def work() -> dict[str, Any]:
        home = _home()
        directory = _backups_dir(home)
        rows = _recent_backups(directory)
        finished = next((row["file"] for row in rows if row["state"] == "ready"), None)
        tm_status: dict[str, Any] | None = None
        try:
            tm_status = _time_machine(home).get_status()
        except Exception:  # noqa: BLE001
            tm_status = None
        return {
            "backups": rows,
            "directory": str(directory),
            # What "verify / drill" will actually read when no file is named.
            "verify_target": finished,
            **({"time_machine": tm_status} if tm_status is not None else {}),
        }

    return await asyncio.to_thread(work)


@router.post(
    "/export",
    response_model=settings_responses.ExportBackupResponse,
    response_model_exclude_unset=True,
)
async def export_backup(request: Request, profile: str = "full") -> dict[str, Any]:
    """Create a backup without secrets and return its verified-by-manifest summary."""

    from deeptutor.services.backup.maintenance import create_snapshot

    home = _home()
    capture = await create_snapshot(request.app, home, profile)
    stage = Path(capture["stage_dir"])

    def work() -> dict[str, Any]:
        process = _run_tool(
            home, "export", "--no-secrets", "--profile", profile, "--snapshot", str(stage)
        )
        if process.returncode != 0:
            raise HTTPException(status_code=500, detail=_error_detail(process))
        created = _exported_path(_lines(process))
        if created is None:
            raise HTTPException(status_code=500, detail="备份已完成，但没有报告输出路径。")
        return _summary(created)

    def package_snapshot() -> dict[str, Any]:
        try:
            return work()
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    return await asyncio.to_thread(package_snapshot)


@router.post(
    "/verify",
    response_model=settings_responses.VerifyBackupResponse,
    response_model_exclude_unset=True,
)
async def verify_backup(payload: VerifyRequest) -> dict[str, Any]:
    """Read-only check of one archive (default: the newest finished one)."""

    def work() -> dict[str, Any]:
        home = _home()
        target, skipped = _resolve_backup_only_finished(home, payload.file)
        process = _run_tool(home, "verify", str(target))
        lines = _lines(process)
        problems = [
            line.strip()[2:]
            for line in lines
            if line.strip().startswith("- ")
        ]
        return {
            "ok": process.returncode == 0,
            "file": target.name,
            "skipped": skipped,
            "problems": problems,
            "lines": lines[-8:],
            **({} if process.returncode == 0 else {"detail": _error_detail(process)}),
        }

    return await asyncio.to_thread(work)


@router.post(
    "/restore",
    response_model=settings_responses.RestoreBackupResponse,
    response_model_exclude_unset=True,
)
async def restore_backup(payload: RestoreRequest) -> dict[str, Any]:
    """Restore drill into an isolated directory; ``--apply`` is CLI-only."""

    if payload.apply:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "覆盖式恢复必须先停掉服务，网页内不能执行。请先关闭 Lucern，"
                "再运行：python -m deeptutor.services.backup --home <数据主目录> restore <备份文件> --apply"
            ),
        )

    def work() -> dict[str, Any]:
        home = _home()
        target, skipped = _resolve_backup_only_finished(home, payload.file)
        process = _run_tool(home, "restore", str(target))
        lines = _lines(process)
        problems = [
            line.strip()[2:]
            for line in lines
            if line.strip().startswith("- ")
        ]
        restored_to = None
        verification = None
        for line in lines:
            if line.startswith("RESTORE_EVIDENCE ") and process.returncode == 0:
                verification = json.loads(line.removeprefix("RESTORE_EVIDENCE "))
            match = re.match(r"^(?:restoring into isolated dir|silent restore OK at) (.+)$", line)
            if match:
                restored_to = match.group(1).strip()
        return {
            "ok": process.returncode == 0,
            "file": target.name,
            "skipped": skipped,
            "problems": problems,
            "restored_to": restored_to,
            "verification": verification,
            "lines": lines[-8:],
            **({} if process.returncode == 0 else {"detail": _error_detail(process)}),
        }

    return await asyncio.to_thread(work)


@router.post("/time-machine/snapshot")
async def create_time_machine_snapshot(
    payload: TimeMachineSnapshotRequest | None = None,
) -> dict[str, Any]:
    """Capture an online SQLite rolling snapshot (retaining latest 7)."""

    def work() -> dict[str, Any]:
        from deeptutor.services.backup.rolling_time_machine import TimeMachineError

        tm = _time_machine(_home())
        if not tm.db_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="尚未生成本地学习数据库，请先开始学习后再创建快照。",
            )
        try:
            rec = tm.create_snapshot(
                trigger="manual",
                note=(payload.label if payload else ""),
            )
        except TimeMachineError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return {
            "ok": True,
            "snapshot": rec.to_dict(),
            "time_machine": tm.get_status(),
        }

    return await asyncio.to_thread(work)


@router.post("/time-machine/restore")
async def restore_time_machine_snapshot(payload: TimeMachineRestoreRequest) -> dict[str, Any]:
    """Safely restore a rolling SQLite snapshot (always takes a pre-restore emergency snapshot first)."""

    def work() -> dict[str, Any]:
        from deeptutor.services.backup.rolling_time_machine import (
            SnapshotNotFoundError,
            TimeMachineError,
        )

        tm = _time_machine(_home())
        try:
            report = tm.restore_snapshot(payload.snapshot_id, dry_run=payload.dry_run)
        except SnapshotNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except TimeMachineError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return {
            "ok": report.ok,
            "file": report.restored_from.snapshot_id,
            "problems": [],
            "report": report.to_dict(),
            "time_machine": tm.get_status(),
        }

    return await asyncio.to_thread(work)


@router.get(
    "/download/{filename}", response_class=WireResponse, responses=media_response("application/zip")
)
def download_backup(filename: str) -> FileResponse:
    """Download an existing backup zip from backups/."""
    target = _resolve_backup(_home(), filename)
    return FileResponse(
        path=str(target),
        media_type="application/zip",
        filename=target.name,
    )




_tickets: dict[str, tuple[str, float]] = {}
_ticket_lock = threading.Lock()


class DesktopTicket(BaseModel):
    action: str


@router.post("/desktop-ticket", dependencies=[Depends(require_admin)])
def desktop_ticket(payload: DesktopTicket) -> dict[str, str]:
    if payload.action not in {"restore", "export"}:
        raise HTTPException(422, "Unknown desktop operation.")
    now = time.monotonic()
    with _ticket_lock:
        for key in list(_tickets):
            if _tickets[key][1] <= now:
                del _tickets[key]
        if len(_tickets) >= 128:
            raise HTTPException(429, "Too many pending backup requests.")
        ticket = secrets.token_urlsafe(32)
        _tickets[ticket] = (payload.action, now + 60)
    return {"ticket": ticket}


def consume_ticket(ticket, action) -> bool:
    with _ticket_lock:
        entry = _tickets.pop(ticket, None) if isinstance(ticket, str) else None
        return entry is not None and entry[0] == action and entry[1] > time.monotonic()


def backup_health_summary(home: Path, expected_databases: int = 0) -> dict[str, int | bool]:
    from deeptutor.services.storage.store_registry import read_database

    data = home / "data"
    checked = 0
    from deeptutor.services.backup.health import CRITICAL_DATABASES

    for pattern in CRITICAL_DATABASES:
        for path in data.glob("**/" + pattern):
            with read_database(path) as db:
                if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise HTTPException(503, "Restored database did not pass its integrity check.")
            checked += 1
    return {"ok": checked >= expected_databases, "databases": checked}


@router.get("/health-summary", dependencies=[Depends(require_admin)])
async def health_summary() -> dict[str, int | bool]:
    return await asyncio.to_thread(backup_health_summary, _home())
