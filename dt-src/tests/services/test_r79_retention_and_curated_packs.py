"""Tests for R79 — FSRS-6 (21-param), Backlog Smoothing + 5-Min Contract, and Curated Starter Packs."""

from __future__ import annotations

import math
from pathlib import Path
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    FSRS_VERSION,
    FSRSScheduler,
    fsrs_decay_for_weights,
    fsrs_next_interval,
    fsrs_power_forgetting_curve,
    fsrs_step_specimen_memory,
)
from deeptutor.services.practice.curated_packs import (
    CURATED_STARTER_PACKS,
    install_curated_pack,
    list_curated_packs,
    remove_curated_pack,
)
from deeptutor.services.practice.retention_engine import (
    get_daily_min_contract,
    smooth_overdue_backlog,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_fsrs6_21_param_forgetting_curve_short_term_saturation_and_19_weight_compat() -> None:
    assert FSRS_VERSION == 6
    assert len(DEFAULT_FSRS_WEIGHTS) == 21

    # Exact identity R(S, S) == 0.90 holds for arbitrary trainable w20 decay values
    for w20 in (0.1542, 0.30, 0.50):
        decay = -w20
        for s in (1.0, 5.0, 25.0):
            assert math.isclose(fsrs_power_forgetting_curve(s, s, decay=decay), 0.90, abs_tol=1e-6)
            assert math.isclose(fsrs_next_interval(s, 0.90, decay=decay), s, rel_tol=1e-6)

    # FSRS-6 same-day short-term stability saturation (w19): Good never reduces stability,
    # and high-stability cards grow proportionally less on same-day clicks than new cards.
    s_low_next, _, _ = fsrs_step_specimen_memory(
        stability_days=1.0, difficulty_norm=0.4, elapsed_days=0.05, grade=3
    )
    s_high_next, _, _ = fsrs_step_specimen_memory(
        stability_days=30.0, difficulty_norm=0.4, elapsed_days=0.05, grade=3
    )
    assert s_low_next >= 1.0
    assert s_high_next >= 30.0
    assert (s_low_next / 1.0) >= (s_high_next / 30.0)

    # Direct calls and stored FSRS-5 vectors share the FSRS-6 migration.
    legacy_19 = DEFAULT_FSRS_WEIGHTS[:19]
    assert fsrs_decay_for_weights(legacy_19) == -DEFAULT_FSRS_WEIGHTS[20]
    sched = FSRSScheduler(weights=legacy_19)
    assert sched.weights == DEFAULT_FSRS_WEIGHTS
    assert sched._decay == -DEFAULT_FSRS_WEIGHTS[20]


@pytest.mark.asyncio
async def test_backlog_smoothing_preserves_fsrs_stability_and_daily_contract_tracks_progress(tmp_path: Path) -> None:
    db_path = tmp_path / "backlog.sqlite3"
    store = SQLiteSessionStore(db_path)
    now = 1_760_000_000.0
    items = [
        {
            "origin_type": "external_import",
            "origin_ref": "r79:backlog",
            "question_id": f"bk_{i:02d}",
            "question": f"Overdue card {i}",
            "question_type": "short_answer",
            "correct_answer": f"Ans {i}",
            "explanation": "exp",
            "is_correct": False,
            "result": "incorrect",
            "source": "import",
        }
        for i in range(40)
    ]
    await store.upsert_notebook_entries(None, items)

    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        rows = conn.execute("SELECT id FROM notebook_entries ORDER BY id ASC").fetchall()
        for idx, r in enumerate(rows):
            eid = int(r["id"])
            # Make all 40 cards overdue by 2..41 days with distinct known stabilities
            overdue_due = now - (idx + 2) * 86400.0
            stab = 5.0 + idx * 0.5
            conn.execute(
                """
                INSERT OR REPLACE INTO practice_review_state (
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
                    stability, difficulty, card_state, streak, lapses, review_count, last_review_at, version, suspended
                ) VALUES (?, 1, ?, ?, ?, 2.5, ?, 5.2, 'review', 2, 0, 3, ?, 4, 0)
                """,
                (eid, overdue_due - 86400, overdue_due, stab, stab, overdue_due - stab * 86400),
            )
        conn.commit()

    contract_before = get_daily_min_contract(db_path, min_cards=5, timezone_name="UTC", now=now)
    assert contract_before["overdue_count"] == 40
    assert contract_before["backlog_alert"] is True
    assert contract_before["completed"] is False
    assert contract_before["remaining"] == 5

    res = smooth_overdue_backlog(db_path, spread_days=3, keep_today=15, timezone_name="UTC", now=now)
    assert res["ok"] is True
    assert res["kept_today"] == 15
    assert res["rescheduled_count"] == 25
    assert sum(res["per_day_counts"].values()) == 25

    # Verify FSRS stability, difficulty, streak, and review_count were NEVER amputated!
    with sqlite3.connect(db_path) as conn:
        after_rows = conn.execute(
            "SELECT stability, difficulty, streak, review_count, version FROM practice_review_state"
        ).fetchall()
    assert all(r[0] >= 5.0 and r[1] == 5.2 and r[2] == 2 and r[3] == 3 for r in after_rows)
    assert sum(1 for r in after_rows if r[4] == 5) == 25  # only rescheduled rows bumped version

    contract_after = get_daily_min_contract(db_path, min_cards=5, timezone_name="UTC", now=now)
    assert contract_after["overdue_count"] == 15
    assert contract_after["backlog_alert"] is False


@pytest.mark.asyncio
async def test_curated_packs_catalog_idempotent_install_remote_merge_and_clean_remove(tmp_path: Path) -> None:
    db_path = tmp_path / "curated.sqlite3"
    # Seed 1 real user card that must NEVER be touched by pack removal
    store = SQLiteSessionStore(db_path)
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "user:real_notes",
                "question_id": "real_user_q1",
                "question": "My own thesis question",
                "question_type": "short_answer",
                "correct_answer": "My answer",
                "explanation": "My note",
                "is_correct": False,
                "result": "incorrect",
                "source": "import",
            }
        ],
    )

    assert len(CURATED_STARTER_PACKS) == 5
    catalog = list_curated_packs(db_path, language="zh")
    assert catalog["total"] == 5
    assert all(p["installed"] is False and p["card_count"] == 6 for p in catalog["packs"])

    # Install calculus_core twice -> idempotent 6 cards, including >=2 deterministically gradable single_choice cards
    first = await install_curated_pack(db_path, "calculus_core", language="zh")
    second = await install_curated_pack(db_path, "calculus_core", language="zh")
    assert first["installed_count"] == 6
    assert second["installed_count"] == 6
    with sqlite3.connect(db_path) as conn:
        sc_rows = conn.execute(
            "SELECT question_type, correct_answer, options_json FROM notebook_entries WHERE origin_ref = 'tarn-curated-pack:calculus_core'"
        ).fetchall()
    single_choice = [r for r in sc_rows if r[0] == "single_choice"]
    assert len(single_choice) >= 2
    assert all(r[1] in {"A", "B", "C", "D"} and '"A"' in (r[2] or "") for r in single_choice)

    # Remote static JSON manifest merges extra pack safely & blocks private IPs (SSRF)
    remote_payload = {
        "packs": [
            {
                "pack_id": "remote_algo_demo",
                "category": "stem",
                "title_zh": "远程算法扩展包",
                "title_en": "Remote Algorithms Pack",
                "summary_zh": "静态 JSON 清单加载示例",
                "cards": [{"id": "alg_1", "q_zh": "快排平均复杂度?", "a_zh": "O(n log n)"}],
            }
        ]
    }
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, json=remote_payload))
    merged = list_curated_packs(
        db_path,
        language="zh",
        remote_manifest_url="https://raw.githubusercontent.com/demo/packs/main/index.json",
        transport=transport,
    )
    assert merged["total"] == 6
    assert any(p["pack_id"] == "remote_algo_demo" and p["source"] == "remote" for p in merged["packs"])

    with pytest.raises(ValueError):
        list_curated_packs(db_path, remote_manifest_url="https://127.0.0.1/packs.json")

    # Uninstall calculus_core leaves real user card 100% intact
    removed = remove_curated_pack(db_path, "calculus_core")
    assert removed["removed_count"] == 6
    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT question_id FROM notebook_entries").fetchall()
    assert [r[0] for r in remaining] == ["real_user_q1"]


def test_r79_http_routes_work_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from deeptutor.api.routers import practice as practice_router
    from deeptutor.api.routers.practice import ecosystem_routes

    db_path = tmp_path / "http_r79.sqlite3"
    fake_store = SQLiteSessionStore(db_path)
    monkeypatch.setattr(ecosystem_routes, "get_sqlite_session_store", lambda: fake_store)

    app = FastAPI()
    app.include_router(practice_router.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    r_list = client.get("/api/question-notebook/practice/curated-packs?language=zh")
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 5

    r_inst = client.post(
        "/api/question-notebook/practice/curated-packs/install",
        json={"pack_id": "cs408_os_net", "language": "zh"},
    )
    assert r_inst.status_code == 200
    assert r_inst.json()["installed_count"] == 6

    r_contract = client.get("/api/question-notebook/practice/retention/contract?min_cards=5")
    assert r_contract.status_code == 200
    assert r_contract.json()["total_cards"] == 6

    r_smooth = client.post(
        "/api/question-notebook/practice/retention/smooth-backlog",
        json={"spread_days": 3, "keep_today": 15, "timezone": "UTC"},
    )
    assert r_smooth.status_code == 200
    assert r_smooth.json()["ok"] is True


@pytest.mark.asyncio
async def test_r80_retention_contract_counts_reading_actions_and_aggregates_multi_workspace(
    tmp_path: Path,
) -> None:
    from deeptutor.services.practice.feedback_engine import initialize_feedback_tables
    from deeptutor.services.practice.retention_engine import aggregate_daily_min_contracts

    now = 1_760_000_000.0
    db_a = tmp_path / "ws_a.sqlite3"
    db_b = tmp_path / "ws_b.sqlite3"

    # Workspace A: 0 card reviews, but 3 genuine reading actions today -> fulfills daily study rhythm!
    store_a = SQLiteSessionStore(db_a)
    await store_a.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "r80:read",
                "question_id": "ra_1",
                "question": "Q1",
                "question_type": "short_answer",
                "correct_answer": "A1",
                "explanation": "E1",
                "is_correct": False,
                "result": "incorrect",
                "source": "import",
            }
        ],
    )
    with PracticeStore(db_a).connect() as conn:
        initialize_practice(conn)
        initialize_feedback_tables(conn)
        for i in range(3):
            conn.execute(
                """
                INSERT INTO practice_feedback_events (
                    id, owner_id, workspace_id, entry_id, request_id, rating, tone, created_at
                ) VALUES (?, 'local', '', 0, ?, 'reading_section', 'calm', ?)
                """,
                (f"fb-{i}", f"read-req-{i}", now - 60 * (i + 1)),
            )
        conn.commit()

    contract_a = get_daily_min_contract(db_a, min_cards=5, timezone_name="UTC", now=now)
    assert contract_a["reviewed_today"] == 0
    assert contract_a["reading_actions_today"] == 3
    assert contract_a["completed"] is True
    assert contract_a["completed_via"] == "reading"
    assert contract_a["remaining"] == 0

    # Workspace B: 2 cards reviewed today, 10 overdue
    store_b = SQLiteSessionStore(db_b)
    await store_b.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "r80:ws_b",
                "question_id": f"wb_{i}",
                "question": f"QB {i}",
                "question_type": "short_answer",
                "correct_answer": "A",
                "explanation": "E",
                "is_correct": False,
                "result": "incorrect",
                "source": "import",
            }
            for i in range(2)
        ],
    )
    contract_b = get_daily_min_contract(db_b, min_cards=5, timezone_name="UTC", now=now)
    merged = aggregate_daily_min_contracts([contract_a, contract_b], min_cards=5, timezone_name="UTC")
    assert merged["total_cards"] == 3
    assert merged["reading_actions_today"] == 3
    assert merged["completed"] is True
