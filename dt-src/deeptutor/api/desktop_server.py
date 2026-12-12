"""Start the packaged, loopback-only desktop API with faulthandler & OS runtime lock (ADR-A1/A2)."""

from __future__ import annotations

import contextlib
import faulthandler
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

from deeptutor.utils.secrets_vault import bootstrap_from_stdin

_CRASH_LOG_MAX_BYTES = 2 * 1024 * 1024
_CRASH_LOG_HANDLE: Any = None
_CRASH_HISTORY_LOCK = threading.Lock()
_CRASH_SUMMARY: dict[str, Any] = {
    "status": "ok",
    "faulthandler_enabled": False,
    "python_crash_log_bytes": 0,
    "has_prior_crash": False,
}


def enable_python_crash_log(home: Path) -> Path | None:
    """Enable Python faulthandler into a bounded 2 MiB python-crash.log (ADR-A2 §6.4)."""
    global _CRASH_LOG_HANDLE
    try:
        log_dir = Path(home).parent / "logs" if (Path(home).parent / "logs").is_dir() else Path(home) / "data" / "user" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        crash_log = log_dir / "python-crash.log"
        prior_size = crash_log.stat().st_size if crash_log.is_file() else 0
        if prior_size > _CRASH_LOG_MAX_BYTES:
            data = crash_log.read_bytes()[- (_CRASH_LOG_MAX_BYTES // 2) :]
            crash_log.write_bytes(data)
            prior_size = len(data)
        handle = crash_log.open("a", encoding="utf-8")
        faulthandler.enable(file=handle, all_threads=True)
        _CRASH_LOG_HANDLE = handle
        with _CRASH_HISTORY_LOCK:
            _CRASH_SUMMARY.update(
                {
                    "status": "warning" if prior_size > 0 else "ok",
                    "faulthandler_enabled": True,
                    "python_crash_log_bytes": prior_size,
                    "has_prior_crash": prior_size > 0,
                }
            )
        try:
            from deeptutor.services.diagnostics.bundle import register_diagnostics_provider

            register_diagnostics_provider("crash_history", get_crash_history_summary)
        except Exception:
            pass
        return crash_log
    except Exception:
        return None


def get_crash_history_summary() -> dict[str, Any]:
    with _CRASH_HISTORY_LOCK:
        return dict(_CRASH_SUMMARY)


def main() -> None:
    bootstrap_from_stdin()
    from deeptutor.modules.catalog import require_module
    from deeptutor.runtime.home import get_runtime_home, validate_runtime_home

    home = get_runtime_home()
    validate_runtime_home(home)
    require_module("server")
    if sys.argv[1:] == ["--initialize"]:
        from deeptutor.services.config import ensure_runtime_settings_files
        from deeptutor.services.setup import init_user_directories

        ensure_runtime_settings_files()
        init_user_directories(settings_ready=True)
        return

    enable_python_crash_log(home)
    from deeptutor.runtime.runtime_lock import DesktopRuntimeLock, is_desktop_runtime_locked

    if is_desktop_runtime_locked(home):
        raise RuntimeError("Desktop runtime lock is already held by another Lucern process.")

    if os.environ.get("DEEPTUTOR_PREFLIGHT_DONE") != "1":
        from deeptutor.services.diagnostics.sqlite_preflight import run_sqlite_preflight

        report = run_sqlite_preflight(home, user_root=home.parent)
        if (
            report.get("schema") != "lucern.preflight.v1"
            or report.get("complete") is not True
            or report.get("status") not in {"healthy", "confirmed_corrupt"}
            or report.get("safe_mode_required") is not False
            or report.get("incidents") != []
            or report.get("blocked") != []
            or type(report.get("checked_dbs")) is not int
            or report["checked_dbs"] < 0
            or type(report.get("readonly_schema")) is not bool
            or not isinstance(report.get("cloud_sync_paths"), list)
        ):
            raise RuntimeError("SQLite preflight requires desktop recovery before writable startup.")
        if report.get("readonly_schema"):
            os.environ["DEEPTUTOR_READONLY_SCHEMA_MODE"] = "1"
        if report.get("cloud_sync_paths"):
            os.environ.setdefault(
                "LUCERN_CLOUD_SYNC_PATHS",
                json.dumps(report["cloud_sync_paths"]),
            )

    backend_port = int(sys.argv[1])
    frontend_port_raw = os.environ.get("FRONTEND_PORT", "").strip()
    supervisor_pid_raw = os.environ.get("DEEPTUTOR_SUPERVISOR_PID", "").strip()
    electron_pid_raw = os.environ.get("DEEPTUTOR_ELECTRON_PID", "").strip()
    runtime_lock = DesktopRuntimeLock(
        home,
        backend_port=backend_port,
        frontend_port=int(frontend_port_raw) if frontend_port_raw.isdigit() else None,
        supervisor_pid=int(supervisor_pid_raw) if supervisor_pid_raw.isdigit() else None,
        electron_pid=int(electron_pid_raw) if electron_pid_raw.isdigit() else None,
    )
    if not runtime_lock.acquire():
        raise RuntimeError("Desktop runtime lock is already held by another Lucern process.")

    from deeptutor.api.run_server import main as serve

    clean = False
    try:
        serve(host="127.0.0.1", port=backend_port, reload=False)
        clean = True
    finally:
        runtime_lock.release(clean=clean)
        if _CRASH_LOG_HANDLE is not None:
            with contextlib.suppress(Exception):
                faulthandler.disable()
                _CRASH_LOG_HANDLE.close()


if __name__ == "__main__":
    main()
