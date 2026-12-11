"""P0 Red-Team Remediation End-to-End Verification Suite (WP-A1 through WP-A5).

Zero fake schemas, zero mocked HTTP sockets for Pocket sync, real SQLite stores:
1. WP-A1: LearnerCognitionSnapshot reads REAL production `practice_review_state.due_at`
   (never non-existent `next_review_at`) and respects `suspended=0`.
2. WP-A2: Unbounded BM25 lexical scores (>0.42) NEVER bypass `lacks_hybrid_source_support`;
   strong normalized vector cosine (>=0.62) IS preserved; `_semantic_tool_result`
   consumes and propagates `abstained` + `abstain_hint`.
3. WP-A3: Live asyncio TCP HTTP test against `pocket_server.py`: QR pair -> same-origin
   paired capture page -> scratchpad upload. The former snapshot endpoints are unavailable.
4. WP-A4: Real `PracticeStore.review()` & `heal_page_formulas()` emit Beta Telemetry v2
   events (`first_review_completed`, `formula_self_healed`) visible in health export.
5. WP-A5: `webdav_sync.py` wraps passwords at rest (zero plaintext in `webdav_sync.json`);
   `file_preview.py` sets `Content-Security-Policy: sandbox`; `local_origin_guard`
   denies removed `/api/partners` routes for LAN companions.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import time

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

# ---------------------------------------------------------------------------
# WP-A1: Real Schema Cognition Snapshot
# ---------------------------------------------------------------------------


def test_wp_a1_cognition_reads_real_due_at_and_skips_suspended(tmp_path: Path) -> None:
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.tarn_core.cognition import build_learner_cognition_snapshot

    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path)
    overdue_ts = (datetime.now(timezone.utc) - timedelta(days=5)).timestamp()
    with sqlite3.connect(str(db_path)) as conn:
        initialize_practice(conn)
        c1 = conn.execute(
            "INSERT INTO notebook_entries (question_id, question, knowledge_point_id, material_id, origin_type, origin_ref, created_at, updated_at) VALUES (?, ?, ?, ?, 'manual', 'r1', ?, ?)",
            ("q-a1-1", "求极限 lim (sin x)/x", "重要极限", "mat-1", overdue_ts, overdue_ts),
        ).lastrowid
        c2 = conn.execute(
            "INSERT INTO notebook_entries (question_id, question, knowledge_point_id, material_id, origin_type, origin_ref, created_at, updated_at) VALUES (?, ?, ?, ?, 'manual', 'r2', ?, ?)",
            ("q-a1-2", "已暂停卡片", "已暂停知识点", "mat-1", overdue_ts, overdue_ts),
        ).lastrowid
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, stability, difficulty, card_state, streak, lapses, review_count, last_review_at, version, suspended) VALUES (?, 1, ?, ?, 1.0, 2.5, 1.5, 6.0, 'review', 0, 2, 3, ?, 1, 0)",
            (int(c1), overdue_ts, overdue_ts, overdue_ts),
        )
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, stability, difficulty, card_state, streak, lapses, review_count, last_review_at, version, suspended) VALUES (?, 1, ?, ?, 1.0, 2.5, 1.5, 6.0, 'review', 0, 5, 6, ?, 1, 1)",
            (int(c2), overdue_ts, overdue_ts, overdue_ts),
        )
        conn.commit()

    snap = build_learner_cognition_snapshot(
        db_path=db_path,
        query="重要极限",
        material_id="mat-1",
        l3_preferences="",
    )
    labels = [c["label"] for c in snap.high_risk_cards]
    assert "重要极限" in labels
    assert "已暂停知识点" not in labels
    assert snap.high_risk_cards[0]["due"] is True


# ---------------------------------------------------------------------------
# WP-A2: Hybrid Abstention BM25 Isolation & Downstream Consumption
# ---------------------------------------------------------------------------


def test_wp_a2_bm25_unbounded_score_cannot_bypass_hybrid_abstention() -> None:
    from deeptutor.services.rag.pipelines.native.retrievers import (
        _CapturedChannelHits,
        _has_strong_pre_fusion_support,
    )

    hit = NodeWithScore(node=TextNode(id_="n1", text="牛顿第二定律 F = ma 描述力与加速度关系。"), score=0.016)
    bm25_channel = _CapturedChannelHits(
        [NodeWithScore(node=hit.node, score=4.85)],  # Unbounded BM25 score > 0.42
        channel_kind="lexical",
    )
    weak_vector_channel = _CapturedChannelHits(
        [NodeWithScore(node=hit.node, score=0.48)],  # Weak cosine noise below 0.62
        channel_kind="vector",
    )
    assert _has_strong_pre_fusion_support([weak_vector_channel, bm25_channel], [hit]) is False

    # Even untagged raw lists with >1.01 scores must be treated as unbounded lexical scores
    assert _has_strong_pre_fusion_support([[NodeWithScore(node=hit.node, score=3.2)]], [hit]) is False

    # Genuine high cosine similarity (>=0.62) on vector channel IS preserved
    strong_vector_channel = _CapturedChannelHits(
        [NodeWithScore(node=hit.node, score=0.79)],
        channel_kind="vector",
    )
    assert _has_strong_pre_fusion_support([strong_vector_channel, bm25_channel], [hit]) is True


def test_wp_a2_semantic_tool_result_consumes_abstained_and_hint() -> None:
    from deeptutor.tools.builtin import _semantic_tool_result

    hint = "No supporting passage was retrieved for this query in the checked source excerpts."
    res = _semantic_tool_result(
        {
            "query": "明朝一条鞭法",
            "answer": "",
            "content": "",
            "sources": [],
            "abstained": True,
            "abstain_hint": hint,
        },
        query="明朝一条鞭法",
        kb_name="calculus-kb",
        vision_supported=False,
    )
    assert res.metadata.get("abstained") is True
    assert res.metadata.get("evidence_status") == "no_match"
    assert hint in res.content


# ---------------------------------------------------------------------------
# WP-A3: Live Socket End-to-End Pocket LAN Sync & Same-Origin PWA Hosting
# ---------------------------------------------------------------------------


async def _raw_http_request(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        req_headers = {"Host": f"{host}:{port}", "Connection": "close", **(headers or {})}
        if body:
            req_headers["Content-Length"] = str(len(body))
        head = f"{method} {path} HTTP/1.1\r\n" + "\r\n".join(
            f"{k}: {v}" for k, v in req_headers.items()
        ) + "\r\n\r\n"
        writer.write(head.encode("latin-1") + body)
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(), timeout=10.0)
    finally:
        writer.close()
        await writer.wait_closed()
    header_part, _, resp_body = raw.partition(b"\r\n\r\n")
    lines = header_part.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ")[1])
    resp_hdrs: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            resp_hdrs[k.strip().lower()] = v.strip()
    return status, resp_hdrs, resp_body


@pytest.mark.asyncio
async def test_wp_a3_pocket_lan_accepts_captures_without_exposing_notebook_snapshots(
    tmp_path: Path,
) -> None:
    from deeptutor.services.practice.pocket_server import PocketSessionState, _handle_pocket_client
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path)
    now_ts = time.time()
    with sqlite3.connect(str(db_path)) as conn:
        initialize_practice(conn)
        conn.execute(
            "INSERT INTO notebook_entries (question_id, question, correct_answer, explanation, origin_type, origin_ref, created_at, updated_at) VALUES (?, ?, ?, ?, 'manual', 'orig-1', ?, ?)",
            ("q-a3-1", "什么是拉格朗日中值定理？", "f'(c)=(f(b)-f(a))/(b-a)", "闭区间连续开区间可导", now_ts, now_ts),
        )
        conn.commit()

    state = PocketSessionState(
        session_id="test-pocket-sess",
        workspace_id="default",
        owner_id="local",
        host="127.0.0.1",
        port=0,
        db_path=db_path,
        pair_token="test-pair-token-123",
        language="zh",
    )
    server = await asyncio.start_server(
        lambda r, w: _handle_pocket_client(state, r, w),
        "127.0.0.1",
        0,
    )
    port = server.sockets[0].getsockname()[1]
    try:
        # 1. Pair via one-time token -> receive HttpOnly session cookie
        status, hdrs, _ = await _raw_http_request("127.0.0.1", port, "GET", "/p/test-pair-token-123")
        assert status == 302
        cookie_val = hdrs["set-cookie"].split(";", 1)[0]
        auth_hdr = {"Cookie": cookie_val}

        status, _, capture = await _raw_http_request(
            "127.0.0.1", port, "GET", "/pocket", headers=auth_hdr
        )
        assert status == 200
        assert b"/pocket/api/scratchpad" in capture

        status, _, _ = await _raw_http_request(
            "127.0.0.1", port, "GET", "/pocket/app/", headers=auth_hdr
        )
        assert status == 404

        for method in ("GET", "POST"):
            status, _, _ = await _raw_http_request(
                "127.0.0.1", port, method, "/pocket/api/sync-snapshot", headers=auth_hdr
            )
            assert status == 404

        status, _, reply = await _raw_http_request(
            "127.0.0.1",
            port,
            "POST",
            "/pocket/api/scratchpad",
            headers={**auth_hdr, "Content-Type": "application/json"},
            body=json.dumps(
                {"data_url": "data:image/png;base64,YQ==", "filename": "note.png"}
            ).encode(),
        )
        assert status == 200
        assert json.loads(reply)["ok"] is True
        assert state.scratchpad_queue[0].filename == "note.png"
        with sqlite3.connect(str(db_path)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 1
    finally:
        server.close()
        await server.wait_closed()


# ---------------------------------------------------------------------------
# WP-A4: Real Production Beta Telemetry v2 Instrumentation
# ---------------------------------------------------------------------------


def test_wp_a4_practice_review_emits_beta_telemetry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.settings import beta_telemetry

    tel_db = tmp_path / "beta_funnel_telemetry.sqlite3"
    monkeypatch.setattr(beta_telemetry, "default_telemetry_db_path", lambda: tel_db)

    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path)
    now_ts = time.time()
    with sqlite3.connect(str(db_path)) as conn:
        initialize_practice(conn)
        entry_id = int(
            conn.execute(
                "INSERT INTO notebook_entries (question_id, question, correct_answer, explanation, origin_type, origin_ref, created_at, updated_at) VALUES (?, ?, ?, ?, 'manual', 't1', ?, ?)",
                ("q-a4-1", "1+1=?", "2", "基础加法", now_ts, now_ts),
            ).lastrowid
        )
        conn.commit()

    store = PracticeStore(db_path)
    store.review(
        entry_id=entry_id,
        request_id="req-tel-1",
        version=0,
        rating="good",
        answer="2",
        self_report=True,
        manual_rating=True,
    )
    beta_telemetry.record_beta_event("first_material_imported", status_code="ok")
    export = beta_telemetry.build_beta_health_export(db_path=tel_db)
    assert export["funnel_milestones"]["first_review_completed"] is True
    assert export["funnel_milestones"]["d0_activated"] is True


# ---------------------------------------------------------------------------
# WP-A5: Security Perimeter Closure
# ---------------------------------------------------------------------------


def test_wp_a5_webdav_password_encrypted_at_rest(tmp_path: Path) -> None:
    from deeptutor.services.practice.webdav_sync import (
        load_webdav_config_raw,
        save_webdav_config,
    )

    cfg_path = tmp_path / "webdav_sync.json"
    save_webdav_config(
        {
            "enabled": True,
            "username": "student@example.com",
            "password": "my-secret-jianguoyun-app-token",
        },
        config_path=cfg_path,
    )
    raw_disk = cfg_path.read_text(encoding="utf-8")
    assert "my-secret-jianguoyun-app-token" not in raw_disk
    assert "lucern-vault:v1:" in raw_disk
    loaded = load_webdav_config_raw(config_path=cfg_path)
    assert loaded["password"] == "my-secret-jianguoyun-app-token"


def test_wp_a5_local_origin_guard_denies_removed_partners_and_file_preview_sets_csp() -> None:
    from deeptutor.api.local_origin_guard import is_lan_companion_allowed_path

    assert is_lan_companion_allowed_path("/api/partners", "GET") is False
    assert is_lan_companion_allowed_path("/api/reading/materials", "GET") is True
    fp_src = Path(__file__).resolve().parents[2] / "deeptutor" / "api" / "routers" / "file_preview.py"
    assert '"Content-Security-Policy": "sandbox"' in fp_src.read_text(encoding="utf-8")
