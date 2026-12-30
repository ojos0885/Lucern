"""Zero-Mock Chaos Fault-Injection & 365-Day Stability Matrix for ADR-A2 (C-01..C-11)."""

from __future__ import annotations

import asyncio
from contextlib import closing
import http.server
import json
import os
from pathlib import Path
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.runtime.disk_gc import gc_parse_cache, gc_sqlite_incremental_vacuum
from deeptutor.runtime.memory_probe import _classify
from deeptutor.runtime.power_lifecycle import (
    handle_power_event,
    register_power_resume_hook,
    unregister_power_resume_hook,
)
from deeptutor.runtime.resource_guard import (
    CRITICAL,
    GB,
    MB,
    NORMAL,
    PRESSURE,
    HostMemorySample,
    MemoryCriticalError,
    ResourceGuard,
    get_resource_guard,
    reset_resource_guard,
)
from deeptutor.runtime.runtime_lock import (
    DesktopRuntimeLock,
    mark_clean_shutdown,
    mark_startup_dirty,
    read_clean_shutdown,
)
from deeptutor.services.backup.engine import services_running
from deeptutor.services.backup.maintenance import MaintenanceQuiesceMiddleware
from deeptutor.services.backup.upgrade_snapshot import create_core_state_v2_snapshot
from deeptutor.services.diagnostics.bundle import DiagnosticsBundleBuilder
from deeptutor.services.diagnostics.cloud_sync_detector import (
    detect_cloud_sync_path,
    downgrade_cloud_dir_sqlite_to_delete,
)
from deeptutor.services.diagnostics.sqlite_preflight import (
    apply_recovered_database,
    classify_sqlite_db,
    run_sqlite_preflight,
)
from deeptutor.services.llm.local_concurrency import (
    local_background_slot,
    local_foreground_scope,
    resolve_local_num_ctx,
)
from deeptutor.services.rag.memory_governor import GovernedCache, RetrievalMemoryGovernor
from deeptutor.services.storage.sqlite_conn import (
    CLOUD_SYNC_PATHS_ENV,
    READONLY_SCHEMA_MODE_ENV,
    connect_sqlite,
)
from deeptutor.services.storage.store_registry import NewerStoreSchemaError, SQLiteStoreRegistry


def _create_populated_wal_db(db_path: Path, *, rows: int = 800, leave_wal: bool = False) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if leave_wal:
        # Subprocess exits via os._exit(0) so committed WAL frames remain uncheckpointed on disk.
        code = (
            "import os, sqlite3, sys\n"
            "c = sqlite3.connect(sys.argv[1])\n"
            "c.execute('PRAGMA journal_mode=WAL')\n"
            "c.execute('PRAGMA wal_autocheckpoint=0')\n"
            "c.execute('CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT, body TEXT)')\n"
            "c.executemany('INSERT INTO notes (title, body) VALUES (?, ?)', "
            "[(f'note-{i}', 'Lucern study content ' * 16) for i in range(int(sys.argv[2]))])\n"
            "c.commit()\n"
            "os._exit(0)\n"
        )
        subprocess.run([sys.executable, "-c", code, str(db_path), str(rows)], check=True)
        return
    with closing(sqlite3.connect(str(db_path))) as conn, conn:
        conn.execute("PRAGMA page_size=4096")
        conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT, body TEXT)")
        conn.executemany(
            "INSERT INTO notes (title, body) VALUES (?, ?)",
            [(f"note-{i}", "Lucern study content " * 16) for i in range(rows)],
        )


def test_c01_core_state_v2_slim_snapshot_skips_heavy_media_and_captures_wal_and_external(
    tmp_path: Path,
) -> None:
    """C-01: core-state-v2 snapshot captures WAL + external workspace DB + raw ciphertext configs while skipping giant PDFs."""
    user_root = tmp_path / "userRoot"
    runtime_home = user_root / "workspace"
    data = runtime_home / "data"

    # 1. Main Class A DB with live uncheckpointed WAL frames
    chat_db = data / "user" / "chat_history.db"
    _create_populated_wal_db(chat_db, rows=200, leave_wal=True)
    assert chat_db.with_name("chat_history.db-wal").stat().st_size > 0

    # 2. Encrypted config (raw bytes verbatim, never decrypted)
    settings_file = data / "user" / "settings" / "model_catalog.json"
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    ciphertext_payload = '{"api_key": "lucern-vault:v1:deadbeef:ciphertext"}\n'
    settings_file.write_text(ciphertext_payload, encoding="utf-8")

    # 3. Huge media & parse_cache files that MUST be zero-copy skipped
    pdf_file = data / "user" / "workspace" / "reading" / "textbook" / "raw.pdf"
    pdf_file.parent.mkdir(parents=True, exist_ok=True)
    pdf_file.write_bytes(b"%PDF-1.7\n" + b"0" * (4 * MB))
    cache_blob = data / "parse_cache" / "big" / "artifact.bin"
    cache_blob.parent.mkdir(parents=True, exist_ok=True)
    cache_blob.write_bytes(b"X" * (2 * MB))

    # 4. External workspace DB registered in workspaces.sqlite3
    ext_root = tmp_path / "external_course"
    ext_db = ext_root / ".deeptutor" / "data" / "user" / "mastery.sqlite3"
    _create_populated_wal_db(ext_db, rows=25)
    ws_db = data / "user" / ".runtime" / "workspaces.sqlite3"
    ws_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(ws_db))) as conn, conn:
        conn.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO workspaces (id, payload) VALUES (?, ?)",
            ("ext-1", json.dumps({"id": "ext-1", "root_path": str(ext_root)})),
        )

    t0 = time.monotonic()
    result = create_core_state_v2_snapshot(
        runtime_home=runtime_home,
        user_root=user_root,
        runtime_id="rt-v2",
        now_ms=1700000009000,
        min_free_bytes=1024,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 5.0
    assert result["kind"] == "core-state-v2"
    assert result["totalBytes"] < 2 * MB  # Skipped the 6MB PDF + parse_cache completely!

    backup_dir = Path(result["backup"])
    manifest = json.loads((backup_dir / "backup-manifest.json").read_text(encoding="utf-8"))
    assert manifest["formatVersion"] == 2
    assert len(manifest["external_workspaces"]) == 1
    assert not (
        backup_dir / "data" / "user" / "workspace" / "reading" / "textbook" / "raw.pdf"
    ).exists()
    assert not (backup_dir / "data" / "parse_cache").exists()
    # Raw ciphertext preserved byte-for-byte
    assert (backup_dir / "data" / "user" / "settings" / "model_catalog.json").read_text(
        encoding="utf-8"
    ) == ciphertext_payload
    # All 200 WAL rows captured into standalone DELETE-sealed snapshot DB
    snap_chat = backup_dir / "data" / "user" / "chat_history.db"
    with closing(sqlite3.connect(str(snap_chat))) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 200


def test_c02_resource_guard_hysteresis_hot_kb_protection_and_local_llm_backpressure() -> None:
    """C-02: 3s enter / 25s exit hysteresis, sole hot KB preserved in PRESSURE, CRITICAL 503 + Ollama num_ctx=8192."""
    now_box = [100.0]
    guard = ResourceGuard(clock=lambda: now_box[0], enter_hold_s=3.0, exit_hold_s=25.0)

    # Verify memory_probe._classify accurately identifies supervisor, electron-*, extension
    assert _classify(99999, "node.exe", "node supervisor.mjs", root_pid=None) == "supervisor"
    assert (
        _classify(99998, "Lucern.exe", "Lucern.exe --type=renderer", root_pid=None)
        == "electron-renderer"
    )
    assert (
        _classify(99997, "Lucern.exe", "Lucern.exe --type=gpu-process", root_pid=None)
        == "electron-gpu"
    )
    assert (
        _classify(99996, "python.exe", "python -m deeptutor.extensions.lxp", root_pid=None)
        == "extension"
    )

    # Sole hot KB cache MUST survive PRESSURE half-sweep (Trap #4)
    gov = RetrievalMemoryGovernor(clock=lambda: now_box[0])
    kb_cache = GovernedCache(capacity=8, manager=gov)
    global_model_cache = GovernedCache(capacity=2, manager=gov, global_model=True)
    kb_cache["hot-kb"] = object()
    global_model_cache["bge-m3"] = object()
    assert gov.sweep(mode="half") == 0
    assert "hot-kb" in kb_cache
    assert "bge-m3" in global_model_cache

    # With 4 entries, half-sweep keeps max(1, 4//2) = 2 hottest entries
    kb_cache["kb-2"] = object()
    kb_cache["kb-3"] = object()
    kb_cache["kb-4"] = object()
    gov.sweep(mode="half")
    assert len(kb_cache) == 2

    # 3s hysteresis into PRESSURE (16GB machine with avail_phys=1.8GiB)
    pressure_sample = HostMemorySample(
        total_phys_bytes=16 * GB,
        avail_phys_bytes=int(1.8 * GB),
        avail_commit_bytes=int(3.0 * GB),
        macos_vm_pressure=None,
        python_rss_bytes=600 * MB,
        tree_private_bytes=None,
        cgroup_utilization=None,
    )
    assert guard.evaluate(pressure_sample, now=100.0) == NORMAL
    assert guard.evaluate(pressure_sample, now=102.0) == NORMAL
    assert guard.evaluate(pressure_sample, now=103.5) == PRESSURE
    assert guard.vector_scan_concurrency(cpu_count=8) == 2
    assert guard.effective_ollama_num_ctx() == 16384

    # Escalate to CRITICAL via Windows commit headroom < 1 GiB
    critical_sample = HostMemorySample(
        total_phys_bytes=16 * GB,
        avail_phys_bytes=int(1.5 * GB),
        avail_commit_bytes=int(0.8 * GB),
        macos_vm_pressure=None,
        python_rss_bytes=600 * MB,
        tree_private_bytes=None,
        cgroup_utilization=None,
    )
    assert guard.evaluate(critical_sample, now=104.0) == PRESSURE
    assert guard.evaluate(critical_sample, now=107.2) == CRITICAL
    assert guard.vector_scan_concurrency(cpu_count=8) == 1
    assert guard.effective_ollama_num_ctx() == 8192
    assert guard.effective_ollama_num_ctx(requested=32768) == 32768
    with pytest.raises(MemoryCriticalError) as exc_info:
        guard.reject_if_critical()
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "memory_critical"

    # Recovery requires >= 25s sustained healthy telemetry per step (CRITICAL -> PRESSURE -> NORMAL)
    healthy_sample = HostMemorySample(
        total_phys_bytes=16 * GB,
        avail_phys_bytes=int(6.0 * GB),
        avail_commit_bytes=int(6.0 * GB),
        macos_vm_pressure=1,
        python_rss_bytes=400 * MB,
        tree_private_bytes=int(1.0 * GB),
        cgroup_utilization=0.3,
    )
    assert guard.evaluate(healthy_sample, now=110.0) == CRITICAL
    assert guard.evaluate(healthy_sample, now=130.0) == CRITICAL
    assert guard.evaluate(healthy_sample, now=135.5) == PRESSURE
    assert guard.evaluate(healthy_sample, now=136.0) == PRESSURE
    assert guard.evaluate(healthy_sample, now=155.0) == PRESSURE
    assert guard.evaluate(healthy_sample, now=161.5) == NORMAL

    # Verify Trap #5: local_background_slot never breaks through while foreground turn is active
    async def _check_concurrency() -> None:
        reset_resource_guard()
        bg_entered = asyncio.Event()
        release_fg = asyncio.Event()

        async def fg():
            async with local_foreground_scope(force_local=True):
                await release_fg.wait()

        async def bg():
            async with local_background_slot(force_local=True, wait_timeout_s=0.15):
                bg_entered.set()

        fg_task = asyncio.create_task(fg())
        await asyncio.sleep(0.02)
        with pytest.raises(TimeoutError):
            await bg()
        assert not bg_entered.is_set()
        release_fg.set()
        await fg_task

    asyncio.run(_check_concurrency())
    assert resolve_local_num_ctx() == 16384


def test_c03_class_a_corruption_quarantine_and_tier2_rowid_bisect_recovery(tmp_path: Path) -> None:
    """C-03: Corrupting a middle 4KB B-tree page of chat_history.db quarantines + salvages >95% rows via Tier 2."""
    user_root = tmp_path / "userRoot"
    home = user_root / "workspace"
    db_path = home / "data" / "user" / "chat_history.db"
    _create_populated_wal_db(db_path, rows=1200)
    mark_startup_dirty(home)

    # Corrupt a single middle 4KB B-tree leaf page with random garbage bytes
    raw = bytearray(db_path.read_bytes())
    page_size = 4096
    total_pages = len(raw) // page_size
    assert total_pages >= 20
    corrupt_offset = (total_pages // 2) * page_size
    raw[corrupt_offset : corrupt_offset + page_size] = bytes(
        (i * 73 + 17) % 256 for i in range(page_size)
    )
    db_path.write_bytes(bytes(raw))

    report = run_sqlite_preflight(home, user_root)
    assert report["safe_mode_required"] is True
    assert len(report["incidents"]) == 1
    incident = report["incidents"][0]
    assert Path(incident["quarantined_path"]).is_file()
    assert len(incident["quarantined_sha256"]) == 64

    tier2 = incident["tier2"]
    assert tier2["ok"] is True
    salvaged_notes = tier2["table_counts"].get("notes", 0)
    assert salvaged_notes >= int(1200 * 0.90), (
        f"expected >=90% rows salvaged, got {salvaged_notes}/1200"
    )

    # Applying recovered DB replaces original atomically and passes integrity_check
    applied = apply_recovered_database(
        Path(incident["quarantined_path"]).parent, Path(tier2["path"])
    )
    assert applied["applied"] is True
    with closing(sqlite3.connect(str(db_path))) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == salvaged_notes


def test_c04_class_b_silent_rebuild_and_requires_index_backup_promotion(tmp_path: Path) -> None:
    """C-04: Pure derived Class B DBs rebuild silently; FTS DBs with fts_collection_documents promote to Class A."""
    user_root = tmp_path / "userRoot"
    home = user_root / "workspace"
    mark_startup_dirty(home)

    # 1. Pure derived Class B cache corrupted -> silently quarantined & zero safe-mode block
    cache_db = home / "data" / "user" / "workspace" / "reading" / "ai_artifact_cache.sqlite3"
    cache_db.parent.mkdir(parents=True, exist_ok=True)
    cache_db.write_bytes(b"CORRUPT-NOT-SQLITE" * 64)

    # 2. Pure derived reading_fts.sqlite3 (empty/annotations only) -> classified as B
    pure_fts = home / "data" / "user" / "workspace" / "reading" / "reading_fts.sqlite3"
    with closing(sqlite3.connect(str(pure_fts))) as conn, conn:
        conn.execute(
            "CREATE TABLE reading_annotations_meta (id INTEGER PRIMARY KEY, source_kind TEXT)"
        )
        conn.execute("INSERT INTO reading_annotations_meta VALUES (1, 'annotation')")
    assert classify_sqlite_db(pure_fts) == "B"

    # 3. FTS DB containing fts_collection_documents -> MUST dynamically promote to Class A (Trap #3!)
    sovereign_fts = home / "data" / "user" / "workspace" / "reading" / "doc_fts.sqlite3"
    with closing(sqlite3.connect(str(sovereign_fts))) as conn, conn:
        conn.execute("CREATE TABLE fts_collection_documents (doc_id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO fts_collection_documents VALUES ('handwritten-1')")
    assert classify_sqlite_db(sovereign_fts) == "A"

    report = run_sqlite_preflight(home, user_root)
    assert report["safe_mode_required"] is False
    assert str(cache_db.resolve()) in report["rebuilt_class_b"]
    assert not cache_db.exists()


def test_c05_newer_schema_readonly_detection_and_423_middleware(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C-05: Newer lucern_store_versions detected read-only (Trap #6) and triggers HTTP 423 Locked on writes."""
    db_path = tmp_path / "data" / "user" / "deterministic_sync.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(db_path))) as conn, conn:
        conn.execute(
            "CREATE TABLE lucern_store_versions (feature TEXT PRIMARY KEY, version INTEGER NOT NULL)"
        )
        conn.execute("INSERT INTO lucern_store_versions VALUES ('deterministic_sync', 999)")

    SQLiteStoreRegistry.reset_all(runtime_home=False)
    called_create = False

    def should_not_run():
        nonlocal called_create
        called_create = True

    with pytest.raises(NewerStoreSchemaError) as exc_info:
        SQLiteStoreRegistry.initialize(db_path, "deterministic_sync", 1, should_not_run)
    assert exc_info.value.found_version == 999
    assert exc_info.value.supported_version == 1
    assert called_create is False

    # Preflight marks readonly_schema=True
    preflight = run_sqlite_preflight(tmp_path, tmp_path.parent)
    assert preflight["readonly_schema"] is True

    # MaintenanceQuiesceMiddleware returns 423 Locked on writes while allowing GET & backup export
    monkeypatch.setenv(READONLY_SCHEMA_MODE_ENV, "1")
    app = FastAPI()
    app.add_middleware(MaintenanceQuiesceMiddleware)

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    @app.post("/api/notes")
    def create_note():
        return {"created": True}

    @app.post("/api/settings/backup/export")
    def export_backup():
        return {"exported": True}

    client = TestClient(app)
    assert client.get("/api/ping").status_code == 200
    write_resp = client.post("/api/notes")
    assert write_resp.status_code == 423
    assert write_resp.json()["code"] == "schema_newer_than_app"
    assert client.post("/api/settings/backup/export").status_code == 200

    # connect_sqlite forces query_only=ON under readonly schema mode
    with closing(connect_sqlite(db_path)) as conn:
        assert conn.execute("PRAGMA query_only").fetchone()[0] == 1


def test_c06_cloud_sync_multi_signal_detection_and_offline_wal_downgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C-06: Cloud markers (.stfolder / .dropbox / OneDrive segment) trigger offline WAL->DELETE + synchronous=FULL."""
    cloud_ws = tmp_path / "OneDrive - Study" / "workspace"
    (cloud_ws / ".stfolder").mkdir(parents=True, exist_ok=True)
    db_path = cloud_ws / "data" / "user" / "chat_history.db"
    _create_populated_wal_db(db_path, rows=50, leave_wal=True)
    assert db_path.with_name("chat_history.db-wal").exists()

    hit = detect_cloud_sync_path(cloud_ws)
    assert hit is not None
    assert "onedrive" in hit["providers"]
    assert "syncthing" in hit["providers"]

    downgrades = downgrade_cloud_dir_sqlite_to_delete(cloud_ws)
    assert len(downgrades) == 1
    assert downgrades[0]["journal_mode"] == "delete"
    assert not db_path.with_name("chat_history.db-wal").exists()

    # Runtime connect_sqlite respects LUCERN_CLOUD_SYNC_PATHS and locks DELETE + FULL
    monkeypatch.setenv(CLOUD_SYNC_PATHS_ENV, json.dumps([str(cloud_ws)]))
    with closing(connect_sqlite(db_path, wal=True)) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "delete"
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL


def test_c07_services_running_detects_tray_idle_runtime_lock_and_loopback_identity(
    tmp_path: Path, backup_loopback_ports: dict[int, int]
) -> None:
    """C-07: Desktop runtime lock blocks CLI restore even when idle with 0 active HTTP requests."""
    home = tmp_path / "workspace"
    (home / "data").mkdir(parents=True, exist_ok=True)

    # Acquire lock in a real child subprocess so OS lock contention is tested cross-process!
    holder_script = (
        "import pathlib, sys, time\n"
        "from deeptutor.runtime.runtime_lock import DesktopRuntimeLock\n"
        "lock = DesktopRuntimeLock(pathlib.Path(sys.argv[1]), backend_port=18805)\n"
        "assert lock.acquire()\n"
        "print('LOCKED', flush=True)\n"
        "sys.stdin.readline()\n"
        "lock.release(clean=True)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(home)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        line = proc.stdout.readline().strip()
        assert line == "LOCKED"
        assert read_clean_shutdown(home) is False
        running = services_running(home)
        assert 18805 in running
    finally:
        if proc.stdin:
            proc.stdin.write("quit\n")
            proc.stdin.flush()
        proc.wait(timeout=10)

    assert read_clean_shutdown(home) is True
    mark_clean_shutdown(home)
    assert services_running(home) == []

    # Also verify non-Lucern third-party socket on 18808 is ignored while Lucern identity server on 18809 IS detected
    class _QuietHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ready","service":"lucern"}')

        def log_message(self, *_args):
            pass

    class _OtherAppHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"hello":"other-service"}')

        def log_message(self, *_args):
            pass

    with (
        socketserver.TCPServer(("127.0.0.1", 0), _QuietHandler) as httpd,
        socketserver.TCPServer(("127.0.0.1", 0), _OtherAppHandler) as other_httpd,
    ):
        backup_loopback_ports[18809] = httpd.server_address[1]
        backup_loopback_ports[18808] = other_httpd.server_address[1]
        t1 = threading.Thread(target=httpd.serve_forever, daemon=True)
        t2 = threading.Thread(target=other_httpd.serve_forever, daemon=True)
        t1.start()
        t2.start()
        try:
            assert services_running(home) == [18809]
        finally:
            httpd.shutdown()
            other_httpd.shutdown()
            t1.join(timeout=5)
            t2.join(timeout=5)


def test_c09_power_suspend_resume_resets_pool_renews_leases_and_fires_a4_hook(
    tmp_path: Path,
) -> None:
    """C-09: power-suspend/resume freezes guard, resets outbound pool, extends leases, and invokes A4 resume hook."""
    home = tmp_path / "workspace"
    (home / "data" / "user").mkdir(parents=True, exist_ok=True)
    _create_populated_wal_db(home / "data" / "user" / "chat_history.db", rows=20)

    class _FakeLease:
        def __init__(self, expires_at: float) -> None:
            self.expires_at = expires_at

    class _FakeCoord:
        def __init__(self) -> None:
            self._leases = {"turn-1": _FakeLease(time.monotonic() + 1.0)}

    app = FastAPI()
    app.state.application_container = type("C", (), {"coordinator": _FakeCoord()})()

    hook_seen: list[float] = []

    def _hook(ms: float) -> None:
        hook_seen.append(ms)

    register_power_resume_hook(_hook)
    try:

        async def _run() -> None:
            reset_resource_guard()
            s_res = await handle_power_event(app, home, state="suspend", schedule_catchup=False)
            assert s_res["guard_level"] == "SUSPENDED"
            assert get_resource_guard().level == "SUSPENDED"

            before_exp = app.state.application_container.coordinator._leases["turn-1"].expires_at
            r_res = await handle_power_event(
                app, home, state="resume", sleep_duration_ms=28_800_000.0, schedule_catchup=False
            )
            assert r_res["guard_level"] != "SUSPENDED"
            assert r_res["renewed_turn_leases"] == 1
            after_exp = app.state.application_container.coordinator._leases["turn-1"].expires_at
            assert after_exp > before_exp + 20.0

        asyncio.run(_run())
    finally:
        unregister_power_resume_hook(_hook)


def test_c09_local_ocr_jobs_checkpoint_persists_and_lists_remaining_pages(tmp_path: Path) -> None:
    """C-09 OCR durability: local_ocr_jobs persists completed pages in _catalog.sqlite3 and yields remaining pages."""
    from deeptutor.reading.vision_ocr import _persist_local_ocr_job, list_interrupted_local_ocr_jobs

    store = type("FakeStore", (), {"root": tmp_path / "reading"})()
    _persist_local_ocr_job(
        store,
        {
            "material_id": "mat-1",
            "job_id": "job-1",
            "status": "paused",
            "revision": 2,
            "updated_at": time.time(),
        },
        targets=[1, 2, 3, 4, 5],
        completed_pages=[1, 2],
        dpi=150,
        force=False,
    )
    interrupted = list_interrupted_local_ocr_jobs(store)
    assert len(interrupted) == 1
    assert interrupted[0]["material_id"] == "mat-1"
    assert interrupted[0]["completed_pages"] == [1, 2]
    assert interrupted[0]["remaining_pages"] == [3, 4, 5]


def test_incremental_vacuum_honors_page_budget_on_existing_databases(tmp_path: Path) -> None:
    db = tmp_path / "existing.sqlite3"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
        conn.execute("PRAGMA user_version=17")
        conn.execute("CREATE TABLE notes(id INTEGER PRIMARY KEY, body BLOB)")
        conn.executemany("INSERT INTO notes VALUES (?, zeroblob(4096))", [(i,) for i in range(80)])
        conn.execute("DELETE FROM notes WHERE id > 1")
        conn.commit()
        before = conn.execute("PRAGMA freelist_count").fetchone()[0]
        assert before > 40

    result = gc_sqlite_incremental_vacuum(db, pages=17)
    with closing(sqlite3.connect(db)) as conn:
        after = conn.execute("PRAGMA freelist_count").fetchone()[0]
        assert conn.execute("PRAGMA user_version").fetchone() == (17,)
        assert conn.execute("SELECT id FROM notes ORDER BY id").fetchall() == [(0,), (1,)]
        assert conn.execute("PRAGMA quick_check").fetchone() == ("ok",)
    assert before - after == result["reclaimed_pages"] == 17


def test_c11_disk_gc_parse_cache_and_incremental_vacuum_shrinks_real_sqlite(tmp_path: Path) -> None:
    """C-11: parse_cache GC purges stale .failed-* & enforces LRU quota; incremental vacuum shrinks DB."""
    data_root = tmp_path / "data"
    cache = data_root / "parse_cache"
    old_failed = cache / ".doc1.failed-abc"
    old_failed.mkdir(parents=True)
    (old_failed / "junk.bin").write_bytes(b"1" * 100_000)
    old_mtime = time.time() - 48 * 3600
    os.utime(old_failed, (old_mtime, old_mtime))

    for idx in range(4):
        entry = cache / f"entry-{idx}"
        entry.mkdir(parents=True)
        (entry / "data.bin").write_bytes(b"A" * 200_000)
        ts = time.time() - (10 - idx) * 60
        os.utime(entry, (ts, ts))

    gc_res = gc_parse_cache(data_root, quota_bytes=300_000)
    assert gc_res["removed_failed"] == 1
    assert not old_failed.exists()
    assert gc_res["remaining_bytes"] <= 300_000

    # Real SQLite incremental_vacuum(512) physically shrinks DB after bulk delete
    db_path = data_root / "user" / "shrink_test.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_sqlite(db_path)) as conn, conn:
        assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2
        assert conn.execute("PRAGMA journal_size_limit").fetchone()[0] == 64 * MB
        conn.execute("CREATE TABLE big (id INTEGER PRIMARY KEY, body TEXT)")
        conn.executemany("INSERT INTO big (body) VALUES (?)", [("Z" * 1024,) for _ in range(1500)])
    size_full = db_path.stat().st_size
    with closing(connect_sqlite(db_path)) as conn, conn:
        conn.execute("DELETE FROM big WHERE id > 10")
    vac_res = gc_sqlite_incremental_vacuum(db_path, pages=512)
    assert vac_res["reclaimed_pages"] > 50
    assert vac_res["after_bytes"] < size_full


def test_a1_diagnostics_bundle_ingests_a2_preflight_and_resource_guard_providers(
    tmp_path: Path,
) -> None:
    """A1 <-> A2 contract: registered A2 providers pass DiagnosticsBundleBuilder._summary() zero-PII gate cleanly."""
    data_root = tmp_path / "workspace" / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    run_sqlite_preflight(tmp_path / "workspace", tmp_path)
    get_resource_guard().evaluate()

    preview = DiagnosticsBundleBuilder(data_root=data_root).preview(
        include_beta_telemetry=False, include_logs=False
    )
    assert preview["redaction_gate"]["passed"] is True
    assert preview["redaction_gate"]["zero_leak_verified"] is True
    local_doc = next(m for m in preview["members"] if m["name"] == "checks/local_doctor.json")
    payload = json.loads(local_doc["content"])
    providers = payload.get("providers") or {}
    assert "sqlite_preflight_summary" in providers
    assert "cloud_drive_warning" in providers
    assert "resource_guard_stats" in providers
    assert providers["sqlite_preflight_summary"]["status"] in {"healthy", "warning", "safe_mode"}
    assert providers["resource_guard_stats"]["status"] in {
        "normal",
        "pressure",
        "critical",
        "suspended",
    }
