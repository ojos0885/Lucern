"""Tests for R76 Phase 3 Batches 3.2 & 3.3: WebDAV Sync + Lightweight Due Reminders."""

from __future__ import annotations

import json
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers import practice as practice_router
from deeptutor.services.practice.due_reminders import (
    build_reminder_ics,
    build_reminder_payload,
    dispatch_due_reminder,
    load_reminder_config_public,
    save_reminder_config,
    validate_webhook_url,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.practice.webdav_sync import (
    MAX_EXPORTED_EVENTS,
    MAX_ROLLING_BACKUPS,
    PASSWORD_MASK,
    build_webdav_pairing_bundle,
    create_rolling_backup,
    export_sync_snapshot,
    list_rolling_backups,
    load_webdav_config_public,
    pull_webdav_snapshot,
    push_webdav_snapshot,
    rollback_from_backup,
    save_webdav_config,
)
from deeptutor.services.practice.webdav_sync import (
    test_webdav_connection as probe_webdav_connection,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

pytestmark = pytest.mark.usefixtures("unlocked_test_vault")


async def _seed_card(db_path: Path, qid: str, question: str, *, review_count: int = 1, due_at: float | None = None) -> int:
    store = SQLiteSessionStore(db_path)
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "r76:webdav",
                "question_id": qid,
                "question": question,
                "question_type": "short_answer",
                "correct_answer": "42",
                "explanation": "Deterministic explanation.",
                "is_correct": False,
                "result": "wrong",
            }
        ],
    )
    pstore = PracticeStore(db_path)
    now = time.time()
    with pstore.connect() as conn:
        initialize_practice(conn)
        row = conn.execute("SELECT id FROM notebook_entries WHERE question_id = ?", (qid,)).fetchone()
        eid = int(row["id"])
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (
                entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, review_count, version, last_review_at
            ) VALUES (?, 1, ?, ?, 3.0, 2.5, ?, ?, ?)
            """,
            (eid, now - 86400, due_at if due_at is not None else now - 100, review_count, review_count, now - 60),
        )
        conn.commit()
    return eid


@pytest.mark.asyncio
async def test_webdav_push_pull_merge_and_rolling_backup_rollback(tmp_path: Path) -> None:
    cfg_path = tmp_path / "webdav.json"
    backup_dir = tmp_path / "backups"
    db_device_a = tmp_path / "device_a.sqlite3"
    db_device_b = tmp_path / "device_b.sqlite3"

    # Metadata SSRF IP must be rejected
    with pytest.raises(ValueError, match="metadata.*permanently blocked"):
        save_webdav_config({"base_url": "http://169.254.169.254/latest/"}, config_path=cfg_path)

    pub = save_webdav_config(
        {
            "enabled": True,
            "preset": "jianguoyun",
            "base_url": "https://dav.jianguoyun.com/dav",
            "remote_folder": "TARN",
            "username": "student@example.com",
            "password": "app-secret-password",
        },
        config_path=cfg_path,
        backup_dir=backup_dir,
    )
    assert pub["password"] == PASSWORD_MASK
    assert pub["has_password"] is True
    assert pub["base_url"] == "https://dav.jianguoyun.com/dav/"

    # Updating username without changing password must preserve stored secret
    save_webdav_config({"username": "student2@example.com", "password": PASSWORD_MASK}, config_path=cfg_path)
    assert load_webdav_config_public(config_path=cfg_path)["has_password"] is True

    # Seed device A with 2 cards (q1 has review_count=4, q2 has review_count=1)
    await _seed_card(db_device_a, "q1", "Define Cauchy sequence.", review_count=4)
    await _seed_card(db_device_a, "q2", "State Law of Large Numbers.", review_count=1)

    # Seed device B with q1 at lower review_count=2, plus a local-only card q3 with review_count=5
    await _seed_card(db_device_b, "q1", "Define Cauchy sequence.", review_count=2)
    await _seed_card(db_device_b, "q3", "Local-only card on laptop B.", review_count=5)

    remote_storage: dict[str, bytes] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PROPFIND":
            return httpx.Response(207, text="<multistatus/>")
        if request.method == "MKCOL":
            return httpx.Response(201)
        if request.method == "PUT":
            remote_storage[str(request.url)] = request.content
            return httpx.Response(201)
        if request.method == "GET":
            data = remote_storage.get(str(request.url))
            if data is None:
                return httpx.Response(404)
            return httpx.Response(200, content=data)
        return httpx.Response(405)

    transport = httpx.MockTransport(handler)
    probe = await probe_webdav_connection(config_path=cfg_path, transport=transport)
    assert probe["ok"] is True

    pushed = await push_webdav_snapshot(db_device_a, config_path=cfg_path, transport=transport)
    assert pushed["ok"] is True
    assert pushed["card_count"] == 2
    assert pushed["bytes_uploaded"] > 20

    # Pull on device B: creates pre-sync rolling backup, inserts q2, upgrades q1 (2 -> 4), keeps local q3 intact
    pulled = await pull_webdav_snapshot(
        db_device_b, config_path=cfg_path, backup_dir=backup_dir, transport=transport
    )
    assert pulled["ok"] is True
    assert pulled["inserted_cards"] == 1
    assert pulled["updated_states"] == 2  # q1 upgraded + q2 inserted state
    assert pulled["backup"]["filename"].startswith("pre-sync-")

    pstore_b = PracticeStore(db_device_b)
    with pstore_b.connect() as conn:
        rows = {
            r["question_id"]: int(r["review_count"])
            for r in conn.execute(
                """
                SELECT ne.question_id, prs.review_count
                FROM notebook_entries ne
                JOIN practice_review_state prs ON prs.entry_id = ne.id
                """
            ).fetchall()
        }
    assert rows == {"q1": 4, "q2": 1, "q3": 5}

    # Rollback device B to pre-sync backup restores q1 back to review_count=2
    rb = rollback_from_backup(db_device_b, pulled["backup"]["filename"], backup_dir=backup_dir)
    assert rb["ok"] is True
    with pstore_b.connect() as conn:
        q1_rc = conn.execute(
            """
            SELECT prs.review_count FROM notebook_entries ne
            JOIN practice_review_state prs ON prs.entry_id = ne.id
            WHERE ne.question_id = 'q1'
            """
        ).fetchone()[0]
    assert int(q1_rc) == 2

    # Rolling backup rotation caps strictly at MAX_ROLLING_BACKUPS (5)
    base_ts = time.time()
    for i in range(7):
        create_rolling_backup(db_device_b, backup_dir=backup_dir, now=base_ts + i * 2)
    assert len(list_rolling_backups(backup_dir=backup_dir)) == MAX_ROLLING_BACKUPS

    # Path traversal rollback must be rejected
    with pytest.raises(ValueError, match="Invalid rolling backup"):
        rollback_from_backup(db_device_b, "../secrets.json.gz", backup_dir=backup_dir)


@pytest.mark.asyncio
async def test_due_reminders_ssrf_privacy_payloads_and_dedup(tmp_path: Path) -> None:
    cfg_path = tmp_path / "reminders.json"
    db_path = tmp_path / "practice.sqlite3"
    await _seed_card(db_path, "secret_q", "TOP_SECRET_QUESTION_TEXT_NEVER_LEAK", due_at=time.time() - 300)

    # SSRF guards reject http, localhost, and private IPs
    for bad_url in (
        "http://api.day.app/mykey",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://192.168.1.10/hook",
    ):
        with pytest.raises(ValueError):
            validate_webhook_url(bad_url)

    # All 4 channel native payloads carry ONLY due count & est minutes (never question text!)
    for ch in ("bark", "feishu", "wecom", "serverchan"):
        payload = build_reminder_payload(ch, 6, zh=True)
        dumped = json.dumps(payload, ensure_ascii=False)
        assert "6" in dumped
        assert "TOP_SECRET_QUESTION_TEXT_NEVER_LEAK" not in dumped

    saved = save_reminder_config(
        {
            "enabled": True,
            "channel": "feishu",
            "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/secret-token-xyz",
            "schedule_times": ["08:30", "21:00"],
            "min_due_count": 1,
            "language": "zh",
        },
        config_path=cfg_path,
    )
    assert saved["webhook_url"] == "https://open.feishu.cn/***"
    assert "secret-token-xyz" not in saved["webhook_url"]
    raw_disk = cfg_path.read_text(encoding="utf-8")
    assert "secret-token-xyz" not in raw_disk
    assert "lucern-vault:v1:" in raw_disk

    received: list[dict] = []

    def hook_handler(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"code": 0})

    transport = httpx.MockTransport(hook_handler)
    slot_ts = 1_760_000_000.0
    first = await dispatch_due_reminder(db_path, config_path=cfg_path, now=slot_ts, transport=transport)
    assert first["sent"] is True
    assert first["due_count"] == 1
    assert len(received) == 1
    assert "TOP_SECRET_QUESTION_TEXT_NEVER_LEAK" not in json.dumps(received[0], ensure_ascii=False)

    # Same minute slot must be deduplicated
    second = await dispatch_due_reminder(db_path, config_path=cfg_path, now=slot_ts + 10, transport=transport)
    assert second["sent"] is False
    assert second["reason"] == "already_sent_in_slot"
    assert len(received) == 1


def test_webdav_and_reminders_http_routes_dry_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "deeptutor.services.practice.webdav_sync.default_webdav_config_path",
        lambda: tmp_path / "wd.json",
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.webdav_sync.default_webdav_backup_dir",
        lambda: tmp_path / "wd_bk",
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.due_reminders.default_reminder_config_path",
        lambda: tmp_path / "rem.json",
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.ecosystem_routes._assert_local_ecosystem_admin",
        lambda: None,
    )
    fake_store = SQLiteSessionStore(tmp_path / "route.sqlite3")
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.ecosystem_routes.get_sqlite_session_store",
        lambda: fake_store,
    )

    app = FastAPI()
    app.include_router(practice_router.router, prefix="/api/question-notebook/practice")

    with TestClient(app) as client:
        wd_get = client.get("/api/question-notebook/practice/sync/webdav/config")
        assert wd_get.status_code == 200
        assert wd_get.json()["preset"] == "jianguoyun"

        rem_put = client.put(
            "/api/question-notebook/practice/reminders/config",
            json={
                "enabled": True,
                "channel": "bark",
                "webhook_url": "https://api.day.app/test-device-key",
                "language": "zh",
            },
        )
        assert rem_put.status_code == 200
        assert rem_put.json()["webhook_url"] == "https://api.day.app/***"

        dry = client.post(
            "/api/question-notebook/practice/reminders/test",
            json={"dry_run": True},
        )
        assert dry.status_code == 200
        assert dry.json()["dry_run"] is True
        assert dry.json()["payload"]["group"] == "Lucern"

        ics_resp = client.get("/api/question-notebook/practice/reminders/calendar.ics?language=zh&timezone=Asia/Shanghai")
        assert ics_resp.status_code == 200
        assert "text/calendar" in ics_resp.headers["content-type"]
        assert "BEGIN:VCALENDAR" in ics_resp.text
        assert "RRULE:FREQ=DAILY" in ics_resp.text
        assert "test-device-key" not in ics_resp.text


@pytest.mark.asyncio
async def test_r80_webdav_retry_fsrs_weights_event_cap_and_pin_pairing(tmp_path: Path) -> None:
    cfg_path = tmp_path / "webdav_r80.json"
    db_path = tmp_path / "r80.sqlite3"
    eid = await _seed_card(db_path, "cap_q1", "State FSRS-6 decay law.", review_count=3)

    # Insert MAX_EXPORTED_EVENTS + 50 review events to verify bounded export cap
    pstore = PracticeStore(db_path)
    base_t = 1_760_000_000.0
    with pstore.connect() as conn:
        initialize_practice(conn)
        conn.executemany(
            """
            INSERT INTO practice_review_events (request_id, entry_id, rating, answer, reviewed_at, outcome_json)
            VALUES (?, ?, 'good', '', ?, '{}')
            """,
            [(f"req-{i}", eid, base_t + i) for i in range(MAX_EXPORTED_EVENTS + 50)],
        )
        conn.commit()

    snap = export_sync_snapshot(db_path)
    assert len(snap["fsrs_weights"]) == 21
    assert snap["event_count"] == MAX_EXPORTED_EVENTS
    # Most recent events preserved in ascending chronological order
    assert snap["events"][0]["request_id"] == "req-50"
    assert snap["events"][-1]["request_id"] == f"req-{MAX_EXPORTED_EVENTS + 49}"

    # Verify bounded retry recovers cleanly from a transient Jianguoyun 503
    save_webdav_config(
        {
            "enabled": True,
            "preset": "jianguoyun",
            "base_url": "https://dav.jianguoyun.com/dav/",
            "remote_folder": "TARN",
            "username": "student@example.com",
            "password": "my-app-password-secret",
        },
        config_path=cfg_path,
    )
    attempts = {"propfind": 0}

    def flaky_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PROPFIND":
            attempts["propfind"] += 1
            if attempts["propfind"] == 1:
                return httpx.Response(503)
            return httpx.Response(207, text="<multistatus/>")
        return httpx.Response(405)

    probe = await probe_webdav_connection(
        config_path=cfg_path, transport=httpx.MockTransport(flaky_handler)
    )
    assert probe["ok"] is True
    assert attempts["propfind"] == 2

    # Verify PIN-encrypted pairing bundle never leaks password/PIN in URL or QR
    bundle = build_webdav_pairing_bundle(
        "https://pocket.tarn.pages.dev/",
        config_path=cfg_path,
        pin="739152",
        include_qr=True,
    )
    assert bundle["ok"] is True
    assert bundle["pin"] == "739152"
    assert bundle["pair_url"].startswith("https://pocket.tarn.pages.dev/#tarn-pair=")
    assert "my-app-password-secret" not in bundle["pair_url"]
    assert "739152" not in bundle["pair_url"]
    assert bundle["use_proxy"] is True

    # Verify RFC 5545 calendar export carries daily slots with zero secrets
    ics = build_reminder_ics(
        {
            "schedule_times": ["08:30", "21:15"],
            "timezone": "Asia/Shanghai",
            "language": "en",
            "webhook_url": "https://api.day.app/super-secret-webhook",
        }
    )
    assert ics.count("BEGIN:VEVENT") == 2
    assert "T083000" in ics and "T211500" in ics
    assert "super-secret-webhook" not in ics
