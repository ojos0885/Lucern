from contextlib import closing
from pathlib import Path
import sqlite3

from deeptutor.services.diagnostics import sqlite_preflight as preflight


def test_busy_exclusive_lock_never_quarantines(tmp_path):
    db = tmp_path / "data/user/chat_history.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE messages(id INTEGER)")
        conn.execute("BEGIN EXCLUSIVE")
        report = preflight.run_sqlite_preflight(tmp_path)
        assert report["status"] == "busy_or_inaccessible"
        assert not report["complete"] and not report["incidents"]
        assert db.exists() and not (tmp_path / "data/.quarantine").exists()
    assert preflight.run_sqlite_preflight(tmp_path)["status"] == "healthy"


def test_desktop_only_arms_version_quarantine_after_database_preflight():
    """Cover every desktop entry that can mark the SQLite check complete."""
    source = Path(__file__).resolve().parents[2] / "apps/desktop/src"
    owners = {
        path.relative_to(source).as_posix(): text
        for path in source.rglob("*.mjs")
        if "preflightDone: true" in (text := path.read_text(encoding="utf-8"))
        or "deeptutor.services.diagnostics.sqlite_preflight" in text
    }
    assert set(owners) == {"main.mjs"}
    main = owners["main.mjs"]
    timeout = main.split("const SQLITE_PREFLIGHT_TIMEOUT_MS = ", 1)[1].split(";", 1)[0]
    assert int(timeout) >= 90_000
    assert main.count("timeout: SQLITE_PREFLIGHT_TIMEOUT_MS") == main.count(
        "deeptutor.services.diagnostics.sqlite_preflight"
    )
    boot = main.split("async function boot(", 1)[1].split("async function installUpdate(", 1)[0]
    steps = (
        "await backupForUpgrade(",
        "await prepareRuntimeTrial(",
        "await runStartupSqlitePreflight(",
        "await resolveSafeModePreflight(",
        "preflightDone: true",
        "trialStarted = true",
        "await launchRuntime(",
    )
    positions = [boot.index(step) for step in steps]
    assert positions == sorted(positions)
    assert boot.count("preflightDone: true") == 1
    assert (
        "if (trialStarted) await writeJSON(transactionFile, { ...transaction, failed: true }"
        in boot
    )
    assert "if (trialStarted && promotedFromStaging" in boot
    recovery = main.split("async function recoverInterruptedUpgrade(", 1)[1].split(
        "async function logStartupFailure(", 1
    )[0]
    assert recovery.index("await recoverUpgradeBackup(") < recovery.index(
        "await finishUpgradeRecovery("
    )


def test_sharing_violation_retried_without_quarantine(tmp_path, monkeypatch):
    db = tmp_path / "data/user/chat_history.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE entries(id INTEGER)")
    original = type(db).open
    attempts = []

    def flaky(path, *args, **kwargs):
        if path == db and len(attempts) < 2:
            attempts.append(path)
            raise PermissionError("sharing violation")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(type(db), "open", flaky)
    assert preflight.run_sqlite_preflight(tmp_path)["status"] == "healthy"
    assert len(attempts) == 2 and db.exists()


def test_unresolved_quarantine_survives_preflight_restart(tmp_path):
    db = tmp_path / "data/user/chat_history.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"bad header" * 50)
    first = preflight.run_sqlite_preflight(tmp_path)
    assert first["status"] == "confirmed_corrupt" and not db.exists()
    assert preflight.run_sqlite_preflight(tmp_path)["safe_mode_required"]
    assert first["incidents"]
    Path(first["incidents"][0]["quarantined_path"]).with_name("incident.json").unlink()
    assert preflight.run_sqlite_preflight(tmp_path)["status"] == "incomplete"


def test_empty_health_fails_nonempty_manifest(tmp_path):
    from deeptutor.api.routers.backup import backup_health_summary

    assert backup_health_summary(tmp_path, 1) == {"ok": False, "databases": 0}


def test_book_response_exports_are_shared_contracts():
    from deeptutor.api.contracts.responses import books
    from deeptutor.core import book_contracts

    for name in set(books.__all__) - {"SmartTocExtractRequest"}:
        assert getattr(books, name) is getattr(book_contracts, name)


def test_incomplete_preflight_prevents_inline_server_boot(tmp_path, monkeypatch):
    import sys

    import pytest

    from deeptutor.api import desktop_server
    from deeptutor.modules import catalog
    from deeptutor.runtime import home, runtime_lock

    monkeypatch.setattr(sys, "argv", ["server", "0"])
    monkeypatch.delenv("DEEPTUTOR_PREFLIGHT_DONE", raising=False)
    monkeypatch.setattr(home, "get_runtime_home", lambda: tmp_path)
    monkeypatch.setattr(home, "validate_runtime_home", lambda _: None)
    monkeypatch.setattr(catalog, "require_module", lambda _: None)
    monkeypatch.setattr(desktop_server, "bootstrap_from_stdin", lambda: None)
    monkeypatch.setattr(desktop_server, "enable_python_crash_log", lambda _: None)
    monkeypatch.setattr(runtime_lock, "is_desktop_runtime_locked", lambda _: False)
    report = preflight.run_sqlite_preflight(tmp_path)
    for bad in ({"complete": False}, {"safe_mode_required": True}, {"blocked": [{}]}):
        monkeypatch.setattr(preflight, "run_sqlite_preflight", lambda *a, **kw: {**report, **bad})
        with pytest.raises(RuntimeError, match="requires desktop recovery"):
            desktop_server.main()
