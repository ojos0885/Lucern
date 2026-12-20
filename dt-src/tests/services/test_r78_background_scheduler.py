"""Tests for R78 Batch 78.1 — Background Reminder & WebDAV Auto-Sync Scheduler."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
import sqlite3
import time
from zoneinfo import ZoneInfo

import httpx
import pytest

from deeptutor.services.practice.background_scheduler import PracticeBackgroundScheduler
from deeptutor.services.practice.due_reminders import (
    matching_due_slot,
    save_reminder_config,
)
from deeptutor.services.practice.webdav_sync import (
    export_sync_snapshot,
    pack_snapshot_gzip,
    save_webdav_config,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


async def _seed_due_db(db_path: Path, count: int = 2) -> None:
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice

    store = SQLiteSessionStore(db_path)
    items = [
        {
            "origin_type": "external_import",
            "origin_ref": "r78:test",
            "question_id": f"r78_q_{i}",
            "question": f"Sample Q {i}",
            "question_type": "short_answer",
            "correct_answer": f"A {i}",
            "explanation": "exp",
            "is_correct": False,
            "result": "incorrect",
            "source": "immersive_reading",
        }
        for i in range(count)
    ]
    await store.upsert_notebook_entries(None, items)
    pstore = PracticeStore(db_path)
    now = time.time() - 600
    with pstore.connect() as conn:
        initialize_practice(conn)
        rows = conn.execute("SELECT id FROM notebook_entries").fetchall()
        for row in rows:
            conn.execute(
                """
                INSERT OR REPLACE INTO practice_review_state (
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, review_count, version, last_review_at
                ) VALUES (?, 1, ?, ?, 1.0, 2.5, 1, 1, ?)
                """,
                (int(row["id"]), now, now, now),
            )


def test_matching_due_slot_window_and_dedup() -> None:
    tz = ZoneInfo("Asia/Shanghai")
    cfg = {
        "enabled": True,
        "schedule_times": ["08:30", "21:00"],
        "timezone": "Asia/Shanghai",
        "last_sent_slot": "",
    }
    # 08:34 is within [08:30, 08:45)
    t_0834 = datetime(2026, 11, 22, 8, 34, tzinfo=tz).timestamp()
    assert matching_due_slot(cfg, t_0834) == "2026-11-22 08:30"

    # Once marked sent, same slot does not fire again even at 08:40
    cfg["last_sent_slot"] = "2026-11-22 08:30"
    t_0840 = datetime(2026, 11, 22, 8, 40, tzinfo=tz).timestamp()
    assert matching_due_slot(cfg, t_0840) is None

    # Outside window (09:00) -> None
    t_0900 = datetime(2026, 11, 22, 9, 0, tzinfo=tz).timestamp()
    assert matching_due_slot(cfg, t_0900) is None

    # Evening slot 21:05 -> matches 21:00
    t_2105 = datetime(2026, 11, 22, 21, 5, tzinfo=tz).timestamp()
    assert matching_due_slot(cfg, t_2105) == "2026-11-22 21:00"


@pytest.mark.asyncio
async def test_scheduler_ticks_due_reminders_once_per_slot(tmp_path: Path) -> None:
    db_path = tmp_path / "study.sqlite3"
    rem_cfg = tmp_path / "due_reminders.json"
    await _seed_due_db(db_path, count=3)

    save_reminder_config(
        {
            "enabled": True,
            "channel": "bark",
            "webhook_url": "https://api.day.app/demo-device-key",
            "schedule_times": ["08:30", "21:00"],
            "timezone": "Asia/Shanghai",
            "min_due_count": 1,
            "language": "zh",
        },
        config_path=rem_cfg,
    )

    sent_calls: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        sent_calls.append({"url": str(request.url), "body": request.content.decode("utf-8")})
        return httpx.Response(200, json={"code": 200})

    transport = httpx.MockTransport(_handler)
    sched = PracticeBackgroundScheduler(
        db_path_resolver=lambda: db_path,
        reminder_config_path=rem_cfg,
    )
    tz = ZoneInfo("Asia/Shanghai")
    t_0833 = datetime(2026, 11, 22, 8, 33, tzinfo=tz).timestamp()
    t_0838 = datetime(2026, 11, 22, 8, 38, tzinfo=tz).timestamp()

    first = await sched.tick_reminders(now=t_0833, transport=transport)
    assert first["sent"] is True
    assert first["due_count"] == 3
    assert len(sent_calls) == 1

    # Second tick in the same 08:30 window must NOT double-send
    second = await sched.tick_reminders(now=t_0838, transport=transport)
    assert second["sent"] is False
    assert len(sent_calls) == 1


@pytest.mark.asyncio
async def test_scheduler_startup_pull_debounced_push_and_shutdown_flush(tmp_path: Path) -> None:
    db_local = tmp_path / "local.sqlite3"
    db_remote_src = tmp_path / "remote_src.sqlite3"
    webdav_cfg = tmp_path / "webdav.json"
    backup_dir = tmp_path / "backups"

    await _seed_due_db(db_local, count=1)
    await _seed_due_db(db_remote_src, count=2)
    remote_gz, _ = pack_snapshot_gzip(export_sync_snapshot(db_remote_src))

    save_webdav_config(
        {
            "enabled": True,
            "auto_sync": True,
            "preset": "jianguoyun",
            "base_url": "https://dav.jianguoyun.com/dav/",
            "remote_folder": "TARN",
            "username": "tester@example.com",
            "password": "app-secret-password",
        },
        config_path=webdav_cfg,
    )

    stored_remote: dict[str, bytes] = {"file": remote_gz}
    put_count = 0

    def _dav_handler(request: httpx.Request) -> httpx.Response:
        nonlocal put_count
        if request.method == "GET":
            return httpx.Response(200, headers={"ETag": '"v1"'}, content=stored_remote["file"])
        if request.method == "MKCOL":
            return httpx.Response(201)
        if request.method == "PUT":
            assert request.headers.get("If-Match") == '"v1"'
            put_count += 1
            stored_remote["file"] = request.content
            return httpx.Response(201)
        return httpx.Response(405)

    transport = httpx.MockTransport(_dav_handler)
    sched = PracticeBackgroundScheduler(
        db_path_resolver=lambda: db_local,
        debounce_push_seconds=0.12,
        webdav_config_path=webdav_cfg,
        webdav_backup_dir=backup_dir,
    )

    # 1. Startup auto-pull merges remote snapshot and creates a pre-sync local backup
    pull_res = await sched.run_startup_webdav_pull(transport=transport)
    assert pull_res.get("ok") is True
    assert sched.stats["startup_pulls"] == 1
    assert any(backup_dir.iterdir())

    # 2. Rapid mutations coalesce into a single debounced flush on shutdown
    for _ in range(5):
        assert sched.notify_practice_mutated(db_local) is True
    assert sched.stats["pending_push"] is True

    # Shutdown immediately flushes dirty state once cleanly
    await sched.shutdown(flush_timeout=3.0, transport=transport)
    assert put_count == 1
    assert sched.stats["auto_pushes"] == 1
    assert sched.stats["pending_push"] is False


@pytest.mark.asyncio
async def test_mutation_during_upload_remains_pending_until_next_push(tmp_path, monkeypatch):
    from deeptutor.services.practice import webdav_sync

    db = tmp_path / "local.sqlite3"
    sched = PracticeBackgroundScheduler(
        db_path_resolver=lambda: db,
        debounce_push_seconds=30,
        webdav_backup_dir=tmp_path,
    )
    calls = []
    monkeypatch.setattr(
        webdav_sync,
        "load_webdav_config_raw",
        lambda **_: {
            "enabled": True,
            "base_url": "https://example.org/dav/",
        },
    )

    async def push(path, **kwargs):
        assert kwargs["backup_dir"] == tmp_path
        calls.append(path)
        if len(calls) == 1:
            assert sched.notify_practice_mutated(db)
        return {"ok": True}

    monkeypatch.setattr(webdav_sync, "push_webdav_snapshot", push)
    assert sched.notify_practice_mutated(db)
    assert (await sched.flush_pending_webdav_push())["pushed"]
    assert sched.stats["pending_push"]
    await sched.shutdown()
    assert calls == [db, db]
    assert not sched.stats["pending_push"]
