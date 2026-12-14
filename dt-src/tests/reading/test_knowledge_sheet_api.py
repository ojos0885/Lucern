"""API, ACL, workspace isolation, FSRS hydration, and SSE Single-Flight tests for Knowledge Sheet Engine."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from deeptutor.api.routers import reading
from deeptutor.api.routers import reading_knowledge_sheet as ks_router
from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet import load_hydrated_deck, save_deck
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.path_service import PathService
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.workspace.context import WorkspaceScope, _scope

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"
GOLDEN_DECK_PATH = ROOT / "tests" / "fixtures" / "knowledge_sheet" / "golden_deck_v1.json"


@pytest.fixture
def reading_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    # Clear any active _INFLIGHT state between tests
    ks_router._INFLIGHT.clear()

    app = FastAPI()
    app.include_router(reading.router, prefix="/api/reading")

    mid = "rm_a1b2c3d4e5f6"
    catalog = ReadingCatalogStore()
    catalog.upsert_material(
        content_id="a1b2c3d4e5f60002",
        material_id=mid,
        filename="mechanics.txt",
        title="高中物理力学",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(catalog.root)
    store.ingest_units(
        mid,
        filename="mechanics.txt",
        units=[
            "匀速直线运动：任意相等时间内经过的位移相等。",
            "匀变速直线运动：任意相等时间内速度改变量相等。",
            "平抛运动：水平抛出的物体仅受恒定重力。",
        ],
        unit="page",
        title="高中物理力学",
        outline=[
            OutlineEntry(locator=1, title="直线运动", level=1),
            OutlineEntry(locator=3, title="平抛运动", level=1),
        ],
    )

    with TestClient(app) as client:
        yield {
            "client": client,
            "store": store,
            "catalog": catalog,
            "material_id": mid,
            "db_path": Path(get_sqlite_session_store().db_path),
            "tmp_path": tmp_path,
        }
    ks_router._INFLIGHT.clear()
    PathService.reset_instance()


def _seed_fsrs_telemetry(db_path: Path, material_id: str) -> None:
    now = time.time()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS practice_distractor_misconceptions (
                owner_id INTEGER,
                tag TEXT,
                cleared_at REAL
            );
            """
        )
        # Page 12: high stability, reviewed just now -> mastered (R ~ 1.0)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                id, origin_type, origin_ref, question_id, material_id, section_id,
                knowledge_point_id, question, question_type, created_at, updated_at
            ) VALUES (1, 'reading', 'ref1', 'q1', ?, 'p.12', '匀速直线运动', 'Q1', 'short_answer', ?, ?)
            """,
            (material_id, now, now),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
            VALUES (1, 120.0, ?, ?, ?, 0, 0)
            """,
            (now - 60, now - 60, now + 864000),
        )
        # Page 15: low stability, reviewed 5 days ago, due -> critical (R < 0.70)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                id, origin_type, origin_ref, question_id, material_id, section_id,
                knowledge_point_id, question, question_type, created_at, updated_at
            ) VALUES (2, 'reading', 'ref2', 'q2', ?, 'p.15', '匀变速直线运动', 'Q2', 'short_answer', ?, ?)
            """,
            (material_id, now, now),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
            VALUES (2, 1.2, ?, ?, ?, 2, 1)
            """,
            (now - 5 * 86400, now - 5 * 86400, now - 3600),
        )
        conn.execute(
            "INSERT INTO practice_distractor_misconceptions (owner_id, tag, cleared_at) VALUES (2, '刹车时间未判零', NULL)",
        )
        # Page 104: matrix row with moderate retrievability (0.70 <= R < 0.85 -> warning normally)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                id, origin_type, origin_ref, question_id, material_id, section_id,
                knowledge_point_id, question, question_type, created_at, updated_at
            ) VALUES (3, 'reading', 'ref3', 'q3', ?, 'p.104', '伏安法', 'Q3', 'short_answer', ?, ?)
            """,
            (material_id, now, now),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
            VALUES (3, 3.0, ?, ?, ?, 0, 0)
            """,
            (now - 10 * 86400, now - 10 * 86400, now - 60),
        )
        conn.commit()


def test_disk_layout_strips_fsrs_and_live_hydration_works(reading_env) -> None:
    store: ReadingStore = reading_env["store"]
    mid: str = reading_env["material_id"]
    db_path: Path = reading_env["db_path"]

    golden = json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))
    golden["deckId"] = "ksd_golden_api_01"
    golden["sources"][0]["materialId"] = mid
    for page in golden["pages"]:
        for node in page.get("nodes") or []:
            for anchor in node.get("sourceAnchors") or []:
                anchor["materialId"] = mid

    meta = save_deck(store, mid, golden, workspace_id="default", status="ready", scope_hash="s1")
    assert meta["active_ai_rev"] == 1

    # Verify disk layout & ai_base.v1.json has fsrsMetrics stripped
    content_id = store._content_id(mid)
    deck_dir = store.root / content_id / "knowledge_sheets" / mid / "ksd_golden_api_01"
    assert (deck_dir / "meta.json").is_file()
    assert (deck_dir / "user_overrides.json").is_file()
    assert (deck_dir / "snapshots").is_dir()
    ai_base = json.loads((deck_dir / "ai_base.v1.json").read_text(encoding="utf-8"))
    for page in ai_base["pages"]:
        for node in page["nodes"]:
            assert "fsrsMetrics" not in node

    # Seed FSRS telemetry and test live hydration via HTTP endpoints
    _seed_fsrs_telemetry(db_path, mid)
    client: TestClient = reading_env["client"]

    resp = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/ksd_golden_api_01")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workspace_id"] == "default"
    assert body["heatmap_summary"]["critical_nodes"] >= 1
    assert body["heatmap_summary"]["mastered_nodes"] >= 1

    # Verify schema validity of hydrated deck
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(schema).iter_errors(body["deck"]))
    assert not errors, f"Hydrated deck failed schema validation: {errors}"

    # Verify specific nodes hydrated with live FSRS
    pg0_nodes = {n["id"]: n for n in body["deck"]["pages"][0]["nodes"]}
    assert pg0_nodes["ks_mot_c_unif"]["fsrsMetrics"]["heatTier"] == "mastered"
    assert pg0_nodes["ks_mot_c_accel"]["fsrsMetrics"]["heatTier"] == "critical"
    assert "刹车时间未判零" in pg0_nodes["ks_mot_c_accel"]["fsrsMetrics"]["misconceptionTags"]

    # Contrast matrix row heatTier hydrated from sourceLocator=104
    matrix_rows = body["deck"]["pages"][2]["contrastMatrix"]["groups"][0]["rows"]
    assert matrix_rows[0]["heatTier"] in {"warning", "critical"}

    # Exam date mode & past exam date 422 check
    future_exam = (datetime.now(timezone.utc).date() + timedelta(days=14)).isoformat()
    resp_exam = client.get(
        f"/api/reading/knowledge-sheets/ksd_golden_api_01?exam_date={future_exam}"
    )
    assert resp_exam.status_code == 200
    assert resp_exam.json()["exam_date"] == future_exam
    assert resp_exam.json()["exam_days_left"] >= 1

    past_exam = (datetime.now(timezone.utc).date() - timedelta(days=2)).isoformat()
    resp_past = client.get(
        f"/api/reading/knowledge-sheets/ksd_golden_api_01?exam_date={past_exam}"
    )
    assert resp_past.status_code == 422


def test_workspace_isolation_and_crud_endpoints(reading_env, monkeypatch) -> None:
    store: ReadingStore = reading_env["store"]
    mid: str = reading_env["material_id"]
    client: TestClient = reading_env["client"]

    golden = json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))
    golden["deckId"] = "ksd_ws_alpha_01"
    golden["sources"][0]["materialId"] = mid
    save_deck(store, mid, golden, workspace_id="ws_alpha", status="ready")

    # Default workspace must NOT see ws_alpha's deck
    list_default = client.get(f"/api/reading/materials/{mid}/knowledge-sheets")
    assert list_default.status_code == 200
    assert list_default.json()["items"] == []
    assert client.get("/api/reading/knowledge-sheets/ksd_ws_alpha_01").status_code == 404

    # Activate ws_alpha workspace resolution -> visible and deletable only in ws_alpha
    monkeypatch.setattr(ks_router, "resolve_workspace_id", lambda workspace_id=None: "ws_alpha")
    list_alpha = client.get(f"/api/reading/materials/{mid}/knowledge-sheets")
    assert list_alpha.status_code == 200
    assert [i["deck_id"] for i in list_alpha.json()["items"]] == ["ksd_ws_alpha_01"]

    del_resp = client.delete(f"/api/reading/materials/{mid}/knowledge-sheets/ksd_ws_alpha_01")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"ok": True, "deck_id": "ksd_ws_alpha_01"}
    assert client.get("/api/reading/knowledge-sheets/ksd_ws_alpha_01").status_code == 404

    # Path traversal / invalid deck_id rejected with 400
    bad_resp = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/..bad!")
    assert bad_resp.status_code == 400


def test_acl_enforcement_across_all_endpoints(reading_env, monkeypatch) -> None:
    store: ReadingStore = reading_env["store"]
    mid: str = reading_env["material_id"]
    client: TestClient = reading_env["client"]

    golden = json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))
    golden["deckId"] = "ksd_acl_001"
    golden["sources"][0]["materialId"] = mid
    save_deck(store, mid, golden, workspace_id="default", status="ready")

    # 1. Surface denial -> 403
    def deny_surface(surface: str):
        raise PermissionError("surface denied")

    monkeypatch.setattr(ks_router, "assert_learning_surface", deny_surface)
    assert client.get(f"/api/reading/materials/{mid}/knowledge-sheets").status_code == 403
    assert client.get("/api/reading/knowledge-sheets/ksd_acl_001").status_code == 403
    assert client.post(f"/api/reading/materials/{mid}/knowledge-sheets/stream", json={}).status_code == 403

    # 2. Assigned material revocation -> 403 on direct /knowledge-sheets/{deck_id}
    monkeypatch.setattr(ks_router, "assert_learning_surface", lambda s: None)
    monkeypatch.setattr(ks_router, "assigned_reading_material_ids", lambda: {"rm_other_123456"})
    assert client.get("/api/reading/knowledge-sheets/ksd_acl_001").status_code == 403
    assert client.get(f"/api/reading/materials/{mid}/knowledge-sheets").status_code == 403

    # 3. Mutation denial on DELETE -> 403
    monkeypatch.setattr(ks_router, "assigned_reading_material_ids", lambda: None)
    monkeypatch.setattr(ks_router, "assert_learning_material_mutation", lambda m: (_ for _ in ()).throw(PermissionError("no delete")))
    assert client.delete(f"/api/reading/materials/{mid}/knowledge-sheets/ksd_acl_001").status_code == 403


def _parse_sse_lines(raw_text: str) -> list[tuple[str, dict | str]]:
    events: list[tuple[str, dict | str]] = []
    cur_event = ""
    for block in raw_text.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        if block.startswith(":"):
            events.append(("ping", block))
            continue
        ev_name = ""
        data_str = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_str = line[5:].strip()
        if ev_name:
            events.append((ev_name, json.loads(data_str) if data_str else {}))
    return events


def test_sse_stream_skeleton_first_and_heartbeat(reading_env, monkeypatch) -> None:
    mid: str = reading_env["material_id"]
    client: TestClient = reading_env["client"]

    # Speed up heartbeat for test verification while ensuring skeleton arrives first (<300ms)
    monkeypatch.setattr(ks_router, "HEARTBEAT_INTERVAL_SECONDS", 0.15)
    monkeypatch.setattr(ks_router, "DISCONNECT_POLL_SECONDS", 0.03)

    async def fake_complete(prompt: str, **kwargs) -> str:
        await asyncio.sleep(0.25)
        return json.dumps(
            {
                "atlasSplit": False,
                "pages": [
                    {
                        "pageId": "pg_sse",
                        "title": "力学",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [1, 3],
                        "branches": [
                            {"branchId": "b1", "title": "直线运动", "pageSpan": [1, 2], "subConcepts": ["匀速直线运动"]}
                        ],
                    }
                ],
            }
        )

    async def fake_stream(prompt: str, **kwargs):
        await asyncio.sleep(0.06)
        yield (
            '{"nodes": [{"id": "n1", "tier": "concept", "title": "匀速直线运动", '
            f'"sourceAnchors": [{{"materialId": "{mid}", "locator": 1, "quote": "任意相等时间内经过的位移相等", "groundingType": "verbatim_source"}}]}}'
            '], "edges": []}'
        )

    monkeypatch.setattr("deeptutor.services.llm.complete", fake_complete)
    monkeypatch.setattr("deeptutor.services.llm.stream", fake_stream)

    resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True},
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]

    parsed = _parse_sse_lines(resp.text)
    names = [name for name, _ in parsed]
    assert names[0] == "skeleton"
    assert "ping" in names
    assert "budget_plan" in names
    assert "branch_delta" in names
    assert "verification_report" in names
    assert names[-1] == "done"

    done_payload = dict(parsed[-1][1])
    deck_id = done_payload["deck_id"]
    get_resp = client.get(f"/api/reading/knowledge-sheets/{deck_id}")
    assert get_resp.status_code == 200


@pytest.mark.asyncio
async def test_single_flight_dedup_and_graceful_partial_cancellation(reading_env, monkeypatch) -> None:
    store: ReadingStore = reading_env["store"]
    mid: str = reading_env["material_id"]
    db_path: Path = reading_env["db_path"]

    llm_calls = 0

    async def slow_extract(
        store_arg,
        material_id_arg,
        *,
        deck_id: str,
        on_event=None,
        cancel_event=None,
        **kwargs,
    ):
        nonlocal llm_calls
        llm_calls += 1
        await on_event("skeleton", {"deck_id": deck_id, "revision": 1, "pages": [], "fsrs_heatmap": {}})
        await asyncio.sleep(0.05)
        await on_event("budget_plan", {"pages": [], "split_reason": "single_page"})
        await asyncio.sleep(0.05)
        golden = json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))
        golden["deckId"] = deck_id
        golden["sources"][0]["materialId"] = material_id_arg
        for p in golden["pages"]:
            for n in p.get("nodes") or []:
                for a in n.get("sourceAnchors") or []:
                    a["materialId"] = material_id_arg
        return golden, {"katex_fixed_count": 0}, {"estimated_prompt_tokens": 10, "estimated_completion_tokens": 20}, "ready"

    monkeypatch.setattr(ks_router, "extract_knowledge_sheet_deck", slow_extract)

    flight = ks_router._InflightFlight(key=("default", mid, "sf_hash"), deck_id="ksd_single_01")
    q1: asyncio.Queue = asyncio.Queue()
    q2: asyncio.Queue = asyncio.Queue()
    flight.subscribers.add(q1)
    flight.subscribers.add(q2)

    await ks_router._run_flight(
        flight,
        store=store,
        material_id=mid,
        db_path=db_path,
        workspace_id="default",
        scope_hash="sf_hash",
        payload=ks_router.StreamKnowledgeSheetRequest(force_rebuild=True),
    )

    assert llm_calls == 1
    ev1 = []
    while not q1.empty():
        ev1.append(q1.get_nowait())
    ev2 = []
    while not q2.empty():
        ev2.append(q2.get_nowait())
    assert [x[0] for x in ev1 if x is not None] == ["skeleton", "budget_plan", "done"]
    assert [x[0] for x in ev2 if x is not None] == ["skeleton", "budget_plan", "done"]

    # Test graceful disconnect cancellation saving partial when >= 50% branches finish
    from deeptutor.reading.knowledge_sheet_extractor import extract_knowledge_sheet_deck

    cancel_ev = asyncio.Event()
    branch_counter = 0

    async def arch_two_branches(*args, **kwargs):
        return json.dumps(
            {
                "atlasSplit": False,
                "pages": [
                    {
                        "pageId": "pg_cancel",
                        "title": "取消测试",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [1, 3],
                        "branches": [
                            {"branchId": "b1", "title": "分支一", "pageSpan": [1, 1], "subConcepts": ["匀速直线运动"]},
                            {"branchId": "b2", "title": "分支二", "pageSpan": [2, 3], "subConcepts": ["平抛运动"]},
                        ],
                    }
                ],
            }
        )

    async def stream_one_fast_one_slow(prompt: str, **kwargs):
        nonlocal branch_counter
        branch_counter += 1
        if "分支一" in prompt:
            yield (
                '{"nodes": [{"id": "n1", "tier": "concept", "title": "匀速直线运动", '
                f'"sourceAnchors": [{{"materialId": "{mid}", "locator": 1, "quote": "任意相等时间内经过的位移相等", "groundingType": "verbatim_source"}}]}}'
                '], "edges": []}'
            )
            await asyncio.sleep(0.02)
            cancel_ev.set()  # Disconnect after 50% (1/2) branches completed!
        else:
            await asyncio.sleep(2.0)
            yield '{"nodes": [], "edges": []}'

    partial_deck, _, _, status = await extract_knowledge_sheet_deck(
        store,
        mid,
        deck_id="ksd_partial_01",
        db_path=db_path,
        llm_complete=arch_two_branches,
        llm_stream=stream_one_fast_one_slow,
        cancel_event=cancel_ev,
        use_node_katex=False,
    )
    assert status == "partial"
    assert partial_deck is not None
    save_deck(store, mid, partial_deck, workspace_id="default", status=status)
    loaded, meta, _, _, _ = load_hydrated_deck(store, db_path, mid, "ksd_partial_01", workspace_id="default")
    assert meta["status"] == "partial"
    assert len(loaded["pages"]) >= 1
