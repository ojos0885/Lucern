"""Tests for E3 Track T2: Silent Focus Ledger, Multi-User OS Suspend Truncation, Wrapped Snapshot & FSRS Bento Analytics."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import sqlite3
import time
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.local_origin_guard import is_lan_companion_allowed_path
from deeptutor.api.routers import focus_ledger as focus_ledger_router
from deeptutor.api.routers.practice import core_routes
from deeptutor.runtime import power_lifecycle
from deeptutor.services.focus_ledger import (
    MAX_DAILY_SEC,
    MAX_SEGMENT_SEC,
    flush_focus_segments,
    focus_ledger_db_path,
    get_weekly_summary,
    get_wrapped_snapshot,
    record_heartbeat,
    truncate_open_focus_segments,
)
from deeptutor.services.practice import scheduler
from deeptutor.services.practice.analytics import compute_fsrs_bento_analytics
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import connect_sqlite, open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


def _isolate_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    SQLiteStoreRegistry.reset_all(runtime_home=True)
    return tmp_path


def _make_focus_app() -> FastAPI:
    app = FastAPI()
    app.include_router(focus_ledger_router.router, prefix="/api/focus-ledger")
    return app


def _make_practice_app() -> FastAPI:
    app = FastAPI()
    app.include_router(core_routes.router, prefix="/api/question-notebook/practice")
    return app


def test_focus_ledger_headless_boundary_and_route_contracts() -> None:
    ledger_dir = (
        Path(__file__).resolve().parents[2] / "deeptutor" / "services" / "focus_ledger"
    )
    forbidden = {"fastapi", "starlette", "httpx", "aiohttp", "electron"}
    for py_file in sorted(ledger_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            for mod in mods:
                top = mod.split(".", 1)[0]
                assert top not in forbidden, f"{py_file.name} imports forbidden {mod!r}"
                assert mod != "deeptutor.api" and not mod.startswith("deeptutor.api."), (
                    f"{py_file.name} imports deeptutor.api ({mod!r})"
                )

    app = FastAPI()
    app.include_router(focus_ledger_router.router, prefix="/api/focus-ledger")
    app.include_router(core_routes.router, prefix="/api/question-notebook/practice")
    schema = app.openapi()

    expected_ops = {
        ("/api/focus-ledger/heartbeat", "post"): "record_focus_heartbeat",
        ("/api/focus-ledger/flush", "post"): "flush_focus_segments",
        ("/api/focus-ledger/weekly-summary", "get"): "get_focus_weekly_summary",
        ("/api/focus-ledger/wrapped-snapshot", "get"): "get_focus_wrapped_snapshot",
        ("/api/question-notebook/practice/analytics/fsrs-bento", "get"): "get_practice_fsrs_bento_analytics",
    }
    for (path, method), op_id in expected_ops.items():
        op = schema["paths"][path][method]
        assert op["operationId"] == op_id
        assert op.get("x-contract-surface") == "browser"


def test_focus_ledger_anti_idle_clamp_idempotency_gap_and_caps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)
    base_ts = datetime(2026, 11, 2, 9, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp()  # Monday

    # 1. Negative delta clamped to 0.0; >45s clamped to 45s
    r1 = record_heartbeat(
        client_event_id="evt_neg",
        surface_kind="whiteboard",
        subject_id="u_calc",
        path_id="path_1",
        delta_sec=-12.0,
        observed_at=base_ts,
        timezone="UTC",
    )
    assert r1["accepted_sec"] == 0.0
    assert r1["total_segment_sec"] == 0.0
    assert r1["truncated_reason"] is None

    r2 = record_heartbeat(
        client_event_id="evt_clamp",
        surface_kind="whiteboard",
        subject_id="u_calc",
        path_id="path_1",
        delta_sec=120.0,
        observed_at=base_ts + 30.0,
        timezone="UTC",
    )
    assert r2["segment_id"] == r1["segment_id"]
    assert r2["accepted_sec"] == 45.0
    assert r2["total_segment_sec"] == 45.0
    assert r2["truncated_reason"] == "clamped_45s"

    # 2. Idempotency: duplicate client_event_id returns accepted_sec=0.0
    dup = record_heartbeat(
        client_event_id="evt_clamp",
        surface_kind="whiteboard",
        subject_id="u_calc",
        path_id="path_1",
        delta_sec=30.0,
        observed_at=base_ts + 40.0,
        timezone="UTC",
    )
    assert dup["segment_id"] == r1["segment_id"]
    assert dup["accepted_sec"] == 0.0
    assert dup["total_segment_sec"] == 45.0
    assert dup["truncated_reason"] == "duplicate_event"

    # 3. Gap > 105s closes prior segment at last_heartbeat_at without adding gap seconds
    r3 = record_heartbeat(
        client_event_id="evt_after_gap",
        surface_kind="whiteboard",
        subject_id="u_calc",
        path_id="path_1",
        delta_sec=30.0,
        observed_at=base_ts + 30.0 + 106.0,
        timezone="UTC",
    )
    assert r3["segment_id"] != r1["segment_id"]
    assert r3["accepted_sec"] == 30.0
    assert r3["total_segment_sec"] == 30.0

    db_path = focus_ledger_db_path()
    assert db_path == (tmp_path / "data" / "user" / "learning_profile" / "focus_ledger.sqlite3").resolve()
    with open_sqlite(db_path) as conn:
        ver_row = conn.execute(
            "SELECT version FROM lucern_store_versions WHERE feature='focus_ledger'"
        ).fetchone()
        assert ver_row is not None and int(ver_row[0]) == 1

        seg1 = conn.execute(
            "SELECT status, end_reason, ended_at, last_heartbeat_at, active_seconds FROM focus_duration_segments WHERE segment_id=?",
            (r1["segment_id"],),
        ).fetchone()
        assert seg1[0] == "closed"
        assert seg1[1] == "idle"
        assert float(seg1[2]) == float(seg1[3]) == pytest.approx(base_ts + 30.0)
        assert float(seg1[4]) == pytest.approx(45.0)

    # 4. NaN / Inf rejected
    with pytest.raises(ValueError):
        record_heartbeat(
            client_event_id="evt_nan",
            surface_kind="reading",
            delta_sec=math.nan,
            observed_at=base_ts + 200.0,
        )
    with pytest.raises(ValueError):
        record_heartbeat(
            client_event_id="evt_inf",
            surface_kind="reading",
            delta_sec=math.inf,
            observed_at=base_ts + 200.0,
        )

    # 5. Per-segment 4h cap (14,400s) and daily 16h cap (57,600s)
    # Seed an open segment on calc_drill near 14,400s
    with open_sqlite(db_path) as conn:
        conn.execute(
            """
            INSERT INTO focus_duration_segments (
                segment_id, user_id, workspace_id, surface_kind, active_source,
                subject_id, path_id, kc_id, iso_week, local_date,
                started_at, last_heartbeat_at, ended_at, status, end_reason, active_seconds
            ) VALUES ('fsg_nearcap', 'local', 'default', 'calc_drill', 'interaction',
                      'u_linalg', '', '', '2026-W45', '2026-11-02',
                      ?, ?, NULL, 'open', NULL, 14380.0)
            """,
            (base_ts, base_ts + 300.0),
        )
        conn.execute(
            """
            INSERT INTO focus_duration_weekly_rollup (
                user_id, workspace_id, subject_id, iso_week, local_date, surface_kind,
                active_seconds, segment_count, updated_at
            ) VALUES ('local', 'default', 'u_linalg', '2026-W45', '2026-11-02', 'calc_drill',
                      14380.0, 1, ?)
            """,
            (base_ts + 300.0,),
        )

    cap_res = record_heartbeat(
        client_event_id="evt_seg_cap",
        surface_kind="calc_drill",
        subject_id="u_linalg",
        delta_sec=40.0,
        observed_at=base_ts + 330.0,
        timezone="UTC",
    )
    assert cap_res["segment_id"] == "fsg_nearcap"
    assert cap_res["accepted_sec"] == 20.0
    assert cap_res["total_segment_sec"] == MAX_SEGMENT_SEC
    assert cap_res["truncated_reason"] == "truncated_cap"

    # Next heartbeat opens a brand-new segment
    next_res = record_heartbeat(
        client_event_id="evt_after_seg_cap",
        surface_kind="calc_drill",
        subject_id="u_linalg",
        delta_sec=10.0,
        observed_at=base_ts + 350.0,
        timezone="UTC",
    )
    assert next_res["segment_id"] != "fsg_nearcap"
    assert next_res["accepted_sec"] == 10.0

    # Simulate reaching daily cap (57,600s)
    with open_sqlite(db_path) as conn:
        current_daily = float(
            conn.execute(
                "SELECT COALESCE(SUM(active_seconds), 0.0) FROM focus_duration_weekly_rollup WHERE user_id='local' AND local_date='2026-11-02'"
            ).fetchone()[0]
        )
        needed = MAX_DAILY_SEC - 15.0 - current_daily
        conn.execute(
            """
            INSERT INTO focus_duration_weekly_rollup (
                user_id, workspace_id, subject_id, iso_week, local_date, surface_kind,
                active_seconds, segment_count, updated_at
            ) VALUES ('local', 'default', 'u_prob', '2026-W45', '2026-11-02', 'reading',
                      ?, 1, ?)
            """,
            (needed, base_ts + 360.0),
        )

    daily_res = record_heartbeat(
        client_event_id="evt_daily_cap",
        surface_kind="calc_drill",
        subject_id="u_linalg",
        delta_sec=30.0,
        observed_at=base_ts + 370.0,
        timezone="UTC",
    )
    assert daily_res["accepted_sec"] == 15.0
    assert daily_res["truncated_reason"] == "daily_cap"

    daily_zero = record_heartbeat(
        client_event_id="evt_daily_zero",
        surface_kind="calc_drill",
        subject_id="u_linalg",
        delta_sec=30.0,
        observed_at=base_ts + 390.0,
        timezone="UTC",
    )
    assert daily_zero["accepted_sec"] == 0.0
    assert daily_zero["truncated_reason"] == "daily_cap"


def test_focus_ledger_api_flush_and_weekly_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)
    client = TestClient(_make_focus_app())

    mon_ts = datetime(2026, 11, 2, 10, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp()
    tue_ts = datetime(2026, 11, 3, 10, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp()
    prev_mon_ts = datetime(2026, 10, 26, 10, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp()

    # Previous week: 30s (0.5 min)
    res_prev = client.post(
        "/api/focus-ledger/heartbeat",
        json={
            "client_event_id": "prev_1",
            "surface_kind": "reading",
            "subject_id": "u_calc",
            "delta_sec": 30.0,
            "observed_at": prev_mon_ts,
        },
    )
    assert res_prev.status_code == 200

    # Current week: Mon 45s + 45s (1.5 min), Tue 30s (0.5 min) => total 2.0 min
    for idx, (eid, subj, surf, ts, d) in enumerate(
        [
            ("cur_1", "u_calc", "whiteboard", mon_ts, 45.0),
            ("cur_2", "u_calc", "whiteboard", mon_ts + 30.0, 45.0),
            ("cur_3", "u_linalg", "calc_drill", tue_ts, 30.0),
        ]
    ):
        r = client.post(
            "/api/focus-ledger/heartbeat",
            json={
                "client_event_id": eid,
                "surface_kind": surf,
                "subject_id": subj,
                "delta_sec": d,
                "observed_at": ts,
            },
        )
        assert r.status_code == 200

    # Flush with suspend caps ended_at at min(observed_at, last_heartbeat_at + 45s)
    flush_res = client.post(
        "/api/focus-ledger/flush",
        json={
            "reason": "suspend",
            "observed_at": tue_ts + 3600.0,
        },
    )
    assert flush_res.status_code == 200
    assert flush_res.json()["closed_count"] == 3
    assert flush_res.json()["total_closed_sec"] == pytest.approx(150.0)

    # Weekly summary
    sum_res = client.get(
        "/api/focus-ledger/weekly-summary",
        params={"week_start": "2026-11-02", "timezone": "UTC"},
    )
    assert sum_res.status_code == 200
    body = sum_res.json()
    assert body["week_start"] == "2026-11-02"
    assert body["week_end"] == "2026-11-08"
    assert body["total_minutes"] == pytest.approx(2.0)
    assert body["prev_week_minutes"] == pytest.approx(0.5)
    assert body["delta_pct"] == pytest.approx(300.0)
    assert body["active_days"] == 2
    assert len(body["daily_7d"]) == 7
    assert body["daily_7d"][0]["minutes"] == pytest.approx(1.5)
    assert body["daily_7d"][1]["minutes"] == pytest.approx(0.5)
    assert body["subjects"][0]["subject_id"] == "u_calc"
    assert body["subjects"][0]["label_zh"] == "高等数学"
    assert body["subjects"][0]["share_pct"] == pytest.approx(75.0)
    assert body["subjects"][1]["label_zh"] == "线性代数"

    # Invalid timezone & malformed week_start -> 422
    assert (
        client.get("/api/focus-ledger/weekly-summary", params={"timezone": "Bad/Zone"}).status_code
        == 422
    )
    assert (
        client.get("/api/focus-ledger/weekly-summary", params={"week_start": "not-a-date"}).status_code
        == 422
    )


def test_multi_user_suspend_truncation_power_lifecycle_and_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    t0 = 1_762_000_000.0

    admin_db = home / "data" / "user" / "learning_profile" / "focus_ledger.sqlite3"
    user_db = home / "data" / "users" / "alice" / "user" / "learning_profile" / "focus_ledger.sqlite3"
    corrupt_db = home / "data" / "users" / "broken" / "user" / "learning_profile" / "focus_ledger.sqlite3"

    record_heartbeat(
        client_event_id="admin_evt",
        surface_kind="reading",
        delta_sec=30.0,
        observed_at=t0,
        db_path=admin_db,
    )
    record_heartbeat(
        client_event_id="alice_evt",
        surface_kind="step_scaffold",
        delta_sec=25.0,
        observed_at=t0 + 10.0,
        db_path=user_db,
    )
    corrupt_db.parent.mkdir(parents=True, exist_ok=True)
    corrupt_db.write_text("not-a-sqlite-db", encoding="utf-8")

    # Also test 0-arg _SUSPEND_HOOKS compatibility & power_lifecycle.handle_power_event
    hook_calls: list[str] = []

    def _zero_arg_hook() -> None:
        hook_calls.append("called")

    power_lifecycle.register_power_suspend_hook(_zero_arg_hook)
    try:
        # Ensure WAL checkpoint targets exist at the fixed paths
        mastery_db = home / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
        mastery_db.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(mastery_db) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY)")

        calc_db = home / "data" / "user" / "learning_profile" / "calc_drill.sqlite3"
        with open_sqlite(calc_db) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY)")

        res = asyncio.run(power_lifecycle.handle_power_event(None, home, state="suspend"))
        assert res["state"] == "suspend"
        assert res["truncated_focus_segments"] == 2
        assert res["checkpointed_dbs"] >= 3
        assert hook_calls == ["called"]
    finally:
        power_lifecycle.unregister_power_suspend_hook(_zero_arg_hook)

    # Verify both admin and multi-user segments were truncated without adding gap seconds
    for db, expected_sec in ((admin_db, 30.0), (user_db, 25.0)):
        with open_sqlite(db) as conn:
            row = conn.execute(
                "SELECT status, end_reason, active_seconds, ended_at, last_heartbeat_at FROM focus_duration_segments LIMIT 1"
            ).fetchone()
            assert row[0] == "truncated_suspend"
            assert row[1] == "suspend"
            assert float(row[2]) == pytest.approx(expected_sec)
            assert float(row[3]) <= float(row[4]) + 45.0

    # Direct truncate_open_focus_segments cutoff test when suspend_at is hours later
    record_heartbeat(
        client_event_id="admin_evt_2",
        surface_kind="reading",
        delta_sec=20.0,
        observed_at=t0 + 100.0,
        db_path=admin_db,
    )
    count = truncate_open_focus_segments(home, suspend_at=t0 + 10_000.0)
    assert count == 1
    with open_sqlite(admin_db) as conn:
        row = conn.execute(
            "SELECT ended_at, last_heartbeat_at, active_seconds FROM focus_duration_segments WHERE active_seconds = 20.0"
        ).fetchone()
        assert float(row[0]) == pytest.approx(float(row[1]) + 45.0)
        assert float(row[2]) == pytest.approx(20.0)

    # LAN companion origin guard allows /api/focus-ledger
    assert is_lan_companion_allowed_path("/api/focus-ledger/heartbeat", "POST") is True
    assert is_lan_companion_allowed_path("/api/focus-ledger/weekly-summary", "GET") is True

    # attached.mjs powerMonitor wiring check
    attached_src = (
        Path(__file__).resolve().parents[2] / "apps" / "desktop" / "src" / "attached.mjs"
    ).read_text(encoding="utf-8")
    assert "powerMonitor.on('suspend'" in attached_src
    assert "powerMonitor.on('lock-screen'" in attached_src
    assert "powerMonitor.on('resume'" in attached_src
    assert "powerMonitor.on('unlock-screen'" in attached_src
    assert "sendAttachedPowerEvent('suspend')" in attached_src
    assert "sendAttachedPowerEvent('resume')" in attached_src


def test_wrapped_snapshot_graceful_and_populated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)

    # Empty home returns clean zeros without raising
    empty = get_wrapped_snapshot(days=30, timezone="UTC")
    assert empty["schema_version"] == 1
    assert empty["total_focus_minutes"] == 0.0
    assert empty["active_days"] == 0
    assert empty["top_subjects"] == []
    assert empty["calc_drill_levels_passed"] == 0
    assert empty["calc_drill_attempts"] == 0
    assert empty["roi_goldmine_resolved"] == 0
    assert empty["truncated_suspend_count"] == 0

    now_ts = time.time()
    record_heartbeat(
        client_event_id="wrap_1",
        surface_kind="calc_drill",
        subject_id="u_calc",
        delta_sec=30.0,
        observed_at=now_ts - 60.0,
    )
    flush_focus_segments(reason="suspend", observed_at=now_ts - 30.0)

    calc_db = home / "data" / "user" / "learning_profile" / "calc_drill.sqlite3"
    calc_db.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(calc_db) as conn:
        conn.executescript(
            """
            CREATE TABLE calc_drill_attempts (
                attempt_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'local',
                created_at REAL NOT NULL
            );
            CREATE TABLE calc_level_progress (
                user_id TEXT NOT NULL DEFAULT 'local',
                level_no INTEGER NOT NULL,
                status TEXT NOT NULL,
                PRIMARY KEY (user_id, level_no)
            );
            """
        )
        conn.execute("INSERT INTO calc_drill_attempts VALUES ('a1', 'local', ?)", (now_ts - 10.0,))
        conn.execute("INSERT INTO calc_drill_attempts VALUES ('a2', 'local', ?)", (now_ts - 5.0,))
        conn.execute("INSERT INTO calc_level_progress VALUES ('local', 1, 'completed')")
        conn.execute("INSERT INTO calc_level_progress VALUES ('local', 2, 'mastered')")
        conn.execute("INSERT INTO calc_level_progress VALUES ('local', 3, 'available')")

    mastery_db = home / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    mastery_db.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(mastery_db) as conn:
        conn.execute(
            """
            CREATE TABLE director_item_runs (
                run_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'local',
                quadrant TEXT,
                outcome TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO director_item_runs VALUES ('r1', 'local', 'Q1_goldmine', 'completed', ?)",
            (now_ts - 10.0,),
        )
        conn.execute(
            "INSERT INTO director_item_runs VALUES ('r2', 'local', 'Q2_guard', 'completed', ?)",
            (now_ts - 10.0,),
        )

    client = TestClient(_make_focus_app())
    resp = client.get("/api/focus-ledger/wrapped-snapshot", params={"days": 30, "timezone": "UTC"})
    assert resp.status_code == 200
    snap = resp.json()
    assert snap["total_focus_minutes"] == pytest.approx(0.5)
    assert snap["active_days"] == 1
    assert snap["top_subjects"][0]["subject_id"] == "u_calc"
    assert snap["calc_drill_attempts"] == 2
    assert snap["calc_drill_levels_passed"] == 2
    assert snap["roi_goldmine_resolved"] == 1
    assert snap["truncated_suspend_count"] == 1


def _seed_bento_db(
    sess_store: SQLiteSessionStore,
    now_ts: float,
    *,
    subject_id: str = "u_calc",
    extra_today_reviews: int = 0,
) -> None:
    zone = ZoneInfo("UTC")
    today_dt = datetime.fromtimestamp(now_ts, zone).replace(hour=10, minute=0, second=0, microsecond=0)
    today_ts = today_dt.timestamp()
    day_sec = 86400.0

    with sess_store._connect() as conn:
        initialize_practice(conn)
        conn.execute(
            "INSERT OR IGNORE INTO sessions (id, title, created_at, updated_at) VALUES ('s1', 'Math', ?, ?)",
            (today_ts, today_ts),
        )
        # 6 notebook entries: 5 active (one per maturity tier) + 1 suspended (must be excluded)
        cards = [
            (1, 0, 0.0, today_ts - day_sec, 0),          # new, overdue -> forecast day 0
            (2, 2, 2.0, today_ts + 2 * day_sec, 0),      # learning, consolidating
            (3, 3, 10.0, today_ts + 5 * day_sec, 0),     # young, consolidating
            (4, 5, 30.0, today_ts + 10 * day_sec, 0),    # mature, mature
            (5, 8, 120.0, today_ts + 40 * day_sec, 0),   # mastered, beyond 30d window
            (6, 5, 30.0, today_ts, 1),                   # suspended -> excluded!
        ]
        for eid, rcount, ivl, due_at, susp in cards:
            conn.execute(
                """
                INSERT INTO notebook_entries (
                    id, session_id, origin_type, origin_ref, question_id, question,
                    question_type, options_json, correct_answer, explanation,
                    is_correct, subject_id, created_at, updated_at
                ) VALUES (?, 's1', 'conversation', 's1', ?, 'Q', 'short_answer', '{}', 'A', 'E', 0, ?, ?, ?)
                """,
                (eid, f"q_{eid}", subject_id, today_ts - 10 * day_sec, today_ts),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO practice_review_state (
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    review_count, suspended
                ) VALUES (?, 1, ?, ?, ?, ?, ?)
                """,
                (eid, today_ts - 10 * day_sec, due_at, ivl, rcount, susp),
            )

        # Review events:
        # - 3 real recall events this week at hour 10 (2 correct, 1 wrong -> 66.7%)
        # - 1 revealed event at hour 14 (counts in heatmap/rhythm, EXCLUDED from retention_12w & hourly_accuracy_24h)
        # - 1 cram event (EXCLUDED everywhere)
        # - 1 undone event (EXCLUDED everywhere)
        # - 2 events in previous week (samples=2 < 3 -> retention_pct must be None)
        # - yesterday had 1 review -> streak when today has reviews vs doesn't
        events = [
            ("ev1", 1, "good", today_ts, json.dumps({"correct": True}), 0, None, 30000, 0),
            ("ev2", 2, "good", today_ts + 60.0, json.dumps({"correct": True}), 0, None, 90000, 0),
            ("ev3", 3, "again", today_ts + 120.0, json.dumps({"correct": False}), 0, None, None, 0),
            ("ev_rev", 4, "good", today_ts + 4 * 3600.0, json.dumps({"correct": True}), 1, None, 60000, 0),
            ("ev_cram", 4, "good", today_ts + 5 * 3600.0, json.dumps({"correct": True}), 0, None, 60000, 1),
            ("ev_undo", 4, "good", today_ts + 6 * 3600.0, json.dumps({"correct": True}), 0, today_ts + 6 * 3600.0 + 10, 60000, 0),
            ("ev_yest", 2, "good", today_ts - day_sec, json.dumps({"correct": True}), 0, None, 60000, 0),
            ("ev_prevw1", 2, "good", today_ts - 7 * day_sec, json.dumps({"correct": True}), 0, None, 60000, 0),
            ("ev_prevw2", 3, "again", today_ts - 7 * day_sec + 60.0, json.dumps({"correct": False}), 0, None, 60000, 0),
        ]
        for idx in range(extra_today_reviews):
            events.append(
                (
                    f"ev_extra_{idx}",
                    1,
                    "good",
                    today_ts + 180.0 + idx,
                    json.dumps({"correct": True}),
                    0,
                    None,
                    60000,
                    0,
                )
            )
        for req_id, eid, rating, rev_at, out_j, revealed, undone, rt_ms, cram in events:
            conn.execute(
                """
                INSERT INTO practice_review_events (
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json,
                    answer_revealed, undone_at, response_time_ms, is_cram
                ) VALUES (?, ?, ?, 'ans', ?, ?, ?, ?, ?, ?)
                """,
                (req_id, eid, rating, rev_at, out_j, revealed, undone, rt_ms, cram),
            )


def test_compute_fsrs_bento_analytics_fresh_db_and_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)
    now_ts = datetime(2026, 11, 4, 15, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp()  # Wednesday

    # 1. Empty fresh DB (no practice_review_state / practice_review_events)
    with connect_sqlite(":memory:") as mem_conn:
        zeroed = compute_fsrs_bento_analytics(
            mem_conn,
            timezone="UTC",
            now=now_ts,
            scope="1=1",
            params=[],
            target_retention=0.95,  # clamped to 90.0
        )
    assert zeroed["target_retention_pct"] == 90.0
    assert zeroed["total_active_cards"] == 0
    assert len(zeroed["forecast_30d"]) == 30
    assert len(zeroed["maturity_buckets"]) == 5
    assert len(zeroed["retention_12w"]) == 12
    assert all(w["retention_pct"] is None for w in zeroed["retention_12w"])
    assert len(zeroed["hourly_accuracy_24h"]) == 24
    assert zeroed["peak_hour"] is None
    assert len(zeroed["heatmap_180d"]) == 180
    assert len(zeroed["weekly_rhythm_7d"]) == 7
    assert zeroed["active_days_180d"] == 0
    assert zeroed["current_streak_days"] == 0

    # 2. Populated DB
    sess_store = SQLiteSessionStore(db_path=tmp_path / "data" / "user" / "chat_history.db")
    _seed_bento_db(sess_store, now_ts)

    with PracticeStore(sess_store.db_path).connect() as conn:
        scope, params = PracticeStore._scope(None, None, conn=conn)
        res = compute_fsrs_bento_analytics(
            conn,
            timezone="UTC",
            now=now_ts,
            scope=scope,
            params=params,
            target_retention=0.72,  # clamped to 80.0
        )

    assert res["target_retention_pct"] == 80.0
    assert res["total_active_cards"] == 5  # suspended card excluded
    buckets = {b["tier"]: b for b in res["maturity_buckets"]}
    assert [b["tier"] for b in res["maturity_buckets"]] == [
        "new",
        "learning",
        "young",
        "mature",
        "mastered",
    ]
    for tier in ("new", "learning", "young", "mature", "mastered"):
        assert buckets[tier]["count"] == 1
        assert buckets[tier]["share_pct"] == pytest.approx(20.0)

    # Forecast: card 1 overdue -> day 0 (consolidating), card 2 -> day 2, card 3 -> day 5, card 4 -> day 10 (mature)
    assert res["forecast_30d"][0]["consolidating_count"] == 1
    assert res["forecast_30d"][2]["consolidating_count"] == 1
    assert res["forecast_30d"][5]["consolidating_count"] == 1
    assert res["forecast_30d"][10]["mature_count"] == 1
    assert sum(d["total_count"] for d in res["forecast_30d"]) == 4

    # Retention 12w: current week (Mon 2026-11-02) has 4 samples (3 today + 1 yesterday), 3 hits -> 75.0%;
    # prev week has 2 samples < 3 -> None
    assert res["retention_12w"][-1]["samples"] == 4
    assert res["retention_12w"][-1]["hits"] == 3
    assert res["retention_12w"][-1]["retention_pct"] == pytest.approx(75.0)
    assert res["retention_12w"][-2]["samples"] == 2
    assert res["retention_12w"][-2]["retention_pct"] is None

    # Hourly accuracy: hour 10 has 4 samples (3 today + 1 yest, or wait: yest was also 10:00 + prevw1/2 -> 6 total at hour 10)
    h10 = res["hourly_accuracy_24h"][10]
    h14 = res["hourly_accuracy_24h"][14]
    assert h14["samples"] == 0  # revealed event excluded from recall
    assert h10["samples"] == 6
    assert h10["hits"] == 4
    assert h10["accuracy_pct"] == pytest.approx(66.7)
    assert res["peak_hour"] == 10

    # Heatmap & Rhythm: today has 4 non-cram non-undone events (3 unrevealed + 1 revealed)
    today_heat = res["heatmap_180d"][-1]
    assert today_heat["review_count"] == 4
    assert today_heat["correct_count"] == 3
    assert today_heat["intensity_level"] == 1  # 1..4 -> level 1
    assert res["active_days_180d"] == 3  # today, yesterday, 7d ago
    assert res["current_streak_days"] == 2  # today + yesterday

    # Weekly rhythm estimated_minutes: 30s(0.5) + 90s(1.5) + None(1.2) + 60s(1.0) = 4.2 min
    today_rhythm = res["weekly_rhythm_7d"][-1]
    assert today_rhythm["review_count"] == 4
    assert today_rhythm["estimated_minutes"] == pytest.approx(4.2)


def test_fsrs_bento_route_single_and_all_workspaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    now_ts = datetime(2026, 11, 4, 15, 0, 0, tzinfo=ZoneInfo("UTC")).timestamp()
    monkeypatch.setattr(time, "time", lambda: now_ts)

    ws_default_db = home / "data" / "user" / "chat_history.db"
    sess_default = SQLiteSessionStore(db_path=ws_default_db)
    _seed_bento_db(sess_default, now_ts, extra_today_reviews=2)

    ws_second_db = home / "ws2" / "chat_history.db"
    sess_second = SQLiteSessionStore(db_path=ws_second_db)
    _seed_bento_db(sess_second, now_ts, extra_today_reviews=0)

    monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: sess_default)
    monkeypatch.setattr(scheduler, "_study_target_path", lambda: home / "practice_study_target.json")

    client = TestClient(_make_practice_app())
    single_resp = client.get(
        "/api/question-notebook/practice/analytics/fsrs-bento",
        params={"timezone": "UTC"},
    )
    assert single_resp.status_code == 200
    single = single_resp.json()
    assert single["total_active_cards"] == 5
    assert single["heatmap_180d"][-1]["review_count"] == 6

    # Mock read_workspace_indexes to simulate two active workspaces
    async def _fake_read_workspace_indexes(reader):
        monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: sess_default)
        r1 = await reader()
        monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: sess_second)
        r2 = await reader()
        monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: sess_default)
        return [*r1, *r2], []

    monkeypatch.setattr(
        "deeptutor.services.workspace.navigation.read_workspace_indexes",
        _fake_read_workspace_indexes,
    )

    merged_resp = client.get(
        "/api/question-notebook/practice/analytics/fsrs-bento",
        params={"timezone": "UTC", "all_workspaces": "true"},
    )
    assert merged_resp.status_code == 200
    merged = merged_resp.json()
    assert merged["total_active_cards"] == 10
    assert merged["heatmap_180d"][-1]["review_count"] == 10  # 6 + 4
    assert merged["heatmap_180d"][-1]["intensity_level"] == 2  # 5..11 -> level 2
    assert merged["retention_12w"][-2]["samples"] == 4  # 2 + 2 >= 3 -> now computable!
    assert merged["retention_12w"][-2]["retention_pct"] == pytest.approx(50.0)
