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


def _seed_303_page_textbook(reading_env) -> str:
    """Seed a 303-page Advanced Mathematics textbook matching the real-world repro."""
    catalog: ReadingCatalogStore = reading_env["catalog"]
    store: ReadingStore = reading_env["store"]
    mid = "rm_ca1c30300001"
    catalog.upsert_material(
        content_id="ca1c303000010002",
        material_id=mid,
        filename="高等数学复习讲义.pdf",
        title="高等数学复习讲义",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    units = [
        f"第 {p} 页 高等数学核心定理与推导：极限 $\\lim_{{x\\to 0}}\\frac{{\\sin x}}{{x}}=1$，中值定理与微积分公式第 {p} 条。"
        for p in range(1, 304)
    ]
    outline: list[OutlineEntry] = []
    chapter_titles = [
        "第一章 函数、极限与连续",
        "第二章 导数与微分",
        "第三章 微分中值定理",
        "第四章 不定积分",
        "第五章 定积分及其应用",
        "第六章 常微分方程",
        "第七章 多元函数微分学",
        "第八章 二重积分",
        "第九章 无穷级数",
        "第十章 向量代数与空间解析几何",
        "第十一章 三重积分与曲线曲面积分",
        "第十二章 考前综合专题",
    ]
    for idx, ch_title in enumerate(chapter_titles):
        start_p = idx * 25 + 1
        outline.append(OutlineEntry(locator=start_p, title=ch_title, level=1))
        outline.append(OutlineEntry(locator=min(303, start_p + 5), title=f"{ch_title}·核心判据", level=2))
        outline.append(OutlineEntry(locator=min(303, start_p + 12), title=f"{ch_title}·易错红线", level=2))

    store.ingest_units(
        mid,
        filename="高等数学复习讲义.pdf",
        units=units,
        unit="page",
        title="高等数学复习讲义",
        outline=outline,
    )
    return mid


def test_303_page_textbook_sse_stream_skeleton_first_and_no_transform_header(
    reading_env, monkeypatch
) -> None:
    """P0-2A: 303-page textbook emits skeleton lazily (<30 pages read), stage events, and no-transform headers."""
    store: ReadingStore = reading_env["store"]
    client: TestClient = reading_env["client"]
    mid = _seed_303_page_textbook(reading_env)

    pages_read: list[int] = []
    orig_rev_read = store.revision_unit_text

    def tracked_rev_read(material_id: str, revision: int, locator: int) -> str:
        if material_id == mid:
            pages_read.append(locator)
        return orig_rev_read(material_id, revision, locator)

    monkeypatch.setattr(store, "revision_unit_text", tracked_rev_read)
    pages_read_before_architect: list[int] = []

    async def fake_complete(prompt: str, **kwargs) -> str:
        if not pages_read_before_architect:
            pages_read_before_architect.append(len(set(pages_read)))
        return json.dumps(
            {
                "atlasSplit": True,
                "pages": [
                    {
                        "pageId": "pg_limit",
                        "title": "极限与导数",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [1, 50],
                        "branches": [
                            {"branchId": "b1", "title": "极限判据", "pageSpan": [1, 25], "subConcepts": ["重要极限"]},
                            {"branchId": "b2", "title": "导数微分", "pageSpan": [26, 50], "subConcepts": ["求导法则"]},
                        ],
                    },
                    {
                        "pageId": "pg_integral",
                        "title": "积分与级数",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [51, 303],
                        "branches": [
                            {"branchId": "b3", "title": "定积分", "pageSpan": [101, 150], "subConcepts": ["牛顿莱布尼茨"]},
                            {"branchId": "b4", "title": "无穷级数", "pageSpan": [201, 303], "subConcepts": ["敛散性判别"]},
                        ],
                    },
                ],
            }
        )

    async def fake_stream(prompt: str, **kwargs):
        title = "重要极限" if "极限" in prompt else ("求导法则" if "导数" in prompt else ("牛顿莱布尼茨" if "积分" in prompt else "敛散性判别"))
        loc = 1 if "极限" in prompt else (26 if "导数" in prompt else (101 if "积分" in prompt else 201))
        yield json.dumps(
            {
                "nodes": [
                    {
                        "id": f"n_{loc}",
                        "tier": "concept",
                        "title": title,
                        "formulas": [{"id": f"f_{loc}", "latex": "\\\\lim_{x\\\\to 0}\\\\frac{\\\\sin x}{x}=1", "isCoreLaw": True}],
                        "sourceAnchors": [
                            {
                                "materialId": mid,
                                "locator": loc,
                                "quote": f"第 {loc} 页 高等数学核心定理与推导",
                                "groundingType": "verbatim_source",
                            }
                        ],
                    }
                ],
                "edges": [],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr("deeptutor.services.llm.complete", fake_complete)
    monkeypatch.setattr("deeptutor.services.llm.stream", fake_stream)
    monkeypatch.setattr(ks_router, "HEARTBEAT_INTERVAL_SECONDS", 2.0)

    t0 = time.monotonic()
    resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True, "enable_figures": False},
    )
    elapsed = time.monotonic() - t0
    assert resp.status_code == 200
    assert elapsed < 10.0

    # Critical anti-buffering headers so Next.js compression middleware never buffers SSE!
    cache_ctrl = resp.headers.get("cache-control", "").lower()
    assert "no-cache" in cache_ctrl
    assert "no-transform" in cache_ctrl
    assert resp.headers.get("x-accel-buffering", "").lower() == "no"

    # Stage 0 must be lazy on 303-page books (<= 30 pages preloaded before skeleton + architect)
    assert pages_read_before_architect and pages_read_before_architect[0] <= 30

    events = _parse_sse_lines(resp.text)
    ev_names = [e[0] for e in events]
    assert ev_names[0] == "skeleton"
    assert "stage" in ev_names
    stage_phases = [e[1]["stage"] for e in events if e[0] == "stage" and isinstance(e[1], dict)]
    assert "planning" in stage_phases
    assert "generating" in stage_phases
    assert "verifying" in stage_phases
    assert "budget_plan" in ev_names
    assert "branch_delta" in ev_names
    assert "verification_report" in ev_names
    assert "done" in ev_names

    done_payload = [e[1] for e in events if e[0] == "done"][-1]
    deck_id = done_payload["deck_id"]
    fetched = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/{deck_id}")
    assert fetched.status_code == 200
    deck = fetched.json()["deck"]
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert list(Draft202012Validator(schema).iter_errors(deck)) == []


@pytest.mark.asyncio
async def test_303_page_architect_stage_timeout_falls_back_to_outline_without_halting(
    reading_env, monkeypatch
) -> None:
    """When Stage 1 Architect times out on a 303-page textbook, degrade to outline plan and complete Stage 2."""
    from deeptutor.reading import knowledge_sheet_extractor as extractor

    store: ReadingStore = reading_env["store"]
    db_path: Path = reading_env["db_path"]
    mid = _seed_303_page_textbook(reading_env)

    monkeypatch.setattr(extractor, "ARCHITECT_STAGE_TIMEOUT_SECONDS", 0.08)

    async def hung_architect(prompt: str, **kwargs) -> str:
        await asyncio.sleep(2.0)
        return "{}"

    async def fast_branch_stream(prompt: str, **kwargs):
        yield json.dumps(
            {
                "nodes": [
                    {
                        "id": "n_ok",
                        "tier": "concept",
                        "title": "核心定理",
                        "slots": {"features": ["极限连续性"]},
                        "sourceAnchors": [
                            {"materialId": mid, "locator": 1, "quote": "高等数学核心定理", "groundingType": "verbatim_source"}
                        ],
                    }
                ],
                "edges": [],
            },
            ensure_ascii=False,
        )

    t0 = time.monotonic()
    deck, report, _, status = await extractor.extract_knowledge_sheet_deck(
        store,
        mid,
        deck_id="ksd_303_arch_to",
        db_path=db_path,
        llm_complete=hung_architect,
        llm_stream=fast_branch_stream,
        enable_figures=False,
        use_node_katex=False,
        generation_budget=extractor.GenerationBudget(max_calls=40, seconds=10.0),
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 3.0
    assert deck is not None
    assert status == "partial"
    assert report["plan_fallback"] == 1
    assert report["stage_timeouts"] == 1
    assert report["model_nodes"] >= 1
    assert len(deck["pages"]) >= 2


def test_303_page_all_stages_timeout_emits_recoverable_error_never_hangs(
    reading_env, monkeypatch
) -> None:
    """If the upstream LLM hangs indefinitely on a 303-page book, per-stage timeouts terminate cleanly."""
    from deeptutor.reading import knowledge_sheet_extractor as extractor

    client: TestClient = reading_env["client"]
    mid = _seed_303_page_textbook(reading_env)

    monkeypatch.setattr(extractor, "ARCHITECT_STAGE_TIMEOUT_SECONDS", 0.06)
    monkeypatch.setattr(extractor, "BRANCH_STAGE_TIMEOUT_SECONDS", 0.06)
    monkeypatch.setattr(extractor, "CONSECUTIVE_BRANCH_TIMEOUT_LIMIT", 2)
    monkeypatch.setattr(ks_router, "HEARTBEAT_INTERVAL_SECONDS", 1.0)

    async def forever_complete(prompt: str, **kwargs) -> str:
        await asyncio.sleep(5.0)
        return "{}"

    async def forever_stream(prompt: str, **kwargs):
        await asyncio.sleep(5.0)
        yield "{}"

    monkeypatch.setattr("deeptutor.services.llm.complete", forever_complete)
    monkeypatch.setattr("deeptutor.services.llm.stream", forever_stream)

    t0 = time.monotonic()
    resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True, "enable_figures": False},
    )
    elapsed = time.monotonic() - t0
    assert resp.status_code == 200
    assert elapsed < 3.0

    events = _parse_sse_lines(resp.text)
    ev_names = [e[0] for e in events]
    assert ev_names[0] == "skeleton"
    assert "error" in ev_names
    err_payload = [e[1] for e in events if e[0] == "error"][-1]
    assert err_payload["code"] == "generation_timeout"
    assert err_payload["recoverable"] is True
    assert err_payload["message"]
    assert len(ks_router._INFLIGHT) == 0


def test_partial_branch_timeouts_emit_deck_id_and_persist_partial(
    reading_env, monkeypatch
) -> None:
    """When some branches succeed and later ones time out consecutively, save a recoverable partial deck."""
    from deeptutor.reading import knowledge_sheet_extractor as extractor

    client: TestClient = reading_env["client"]
    mid: str = reading_env["material_id"]

    monkeypatch.setattr(extractor, "BRANCH_STAGE_TIMEOUT_SECONDS", 0.08)
    monkeypatch.setattr(extractor, "CONSECUTIVE_BRANCH_TIMEOUT_LIMIT", 2)

    async def four_branch_arch(prompt: str, **kwargs) -> str:
        return json.dumps(
            {
                "atlasSplit": False,
                "pages": [
                    {
                        "pageId": "pg_p",
                        "title": "力学部分保底",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [1, 3],
                        "branches": [
                            {"branchId": "b1", "title": "快枝一", "pageSpan": [1, 1], "subConcepts": ["匀速直线运动"]},
                            {"branchId": "b2", "title": "快枝二", "pageSpan": [2, 2], "subConcepts": ["匀变速直线运动"]},
                            {"branchId": "b3", "title": "慢枝三", "pageSpan": [3, 3], "subConcepts": ["平抛运动"]},
                            {"branchId": "b4", "title": "慢枝四", "pageSpan": [3, 3], "subConcepts": ["斜抛运动"]},
                        ],
                    }
                ],
            }
        )

    async def mixed_stream(prompt: str, **kwargs):
        if "快枝" in prompt:
            yield json.dumps(
                {
                    "nodes": [
                        {
                            "id": "n_fast_1" if "快枝一" in prompt else "n_fast_2",
                            "tier": "concept",
                            "title": "匀速直线运动" if "快枝一" in prompt else "匀变速直线运动",
                            "sourceAnchors": [
                                {"materialId": mid, "locator": 1, "quote": "匀速直线运动", "groundingType": "verbatim_source"}
                            ],
                        }
                    ],
                    "edges": [],
                },
                ensure_ascii=False,
            )
        else:
            await asyncio.sleep(2.0)
            yield "{}"

    monkeypatch.setattr("deeptutor.services.llm.complete", four_branch_arch)
    monkeypatch.setattr("deeptutor.services.llm.stream", mixed_stream)

    resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True, "enable_figures": False},
    )
    assert resp.status_code == 200
    events = _parse_sse_lines(resp.text)
    err_events = [e[1] for e in events if e[0] == "error"]
    assert err_events
    err = err_events[-1]
    assert err["partial_deck_saved"] is True
    assert err.get("deck_id")
    # Saved partial deck must be immediately fetchable!
    loaded = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/{err['deck_id']}")
    assert loaded.status_code == 200
    assert loaded.json()["status"] == "partial"


@pytest.mark.asyncio
async def test_cancel_event_interrupts_stage1_architect_promptly(reading_env) -> None:
    """Cancelling during Stage 1 Architect must abort immediately instead of waiting for LLM timeout."""
    from deeptutor.reading import knowledge_sheet_extractor as extractor

    store: ReadingStore = reading_env["store"]
    db_path: Path = reading_env["db_path"]
    mid: str = reading_env["material_id"]
    cancel_ev = asyncio.Event()

    async def slow_arch(prompt: str, **kwargs) -> str:
        await asyncio.sleep(5.0)
        return "{}"

    async def trigger_cancel() -> None:
        await asyncio.sleep(0.05)
        cancel_ev.set()

    canceller = asyncio.create_task(trigger_cancel())
    t0 = time.monotonic()
    try:
        deck, _, _, status = await extractor.extract_knowledge_sheet_deck(
            store,
            mid,
            deck_id="ksd_cancel_s1",
            db_path=db_path,
            llm_complete=slow_arch,
            cancel_event=cancel_ev,
            enable_figures=False,
            use_node_katex=False,
        )
    finally:
        await canceller
    assert deck is None
    assert status == "cancelled"
    assert time.monotonic() - t0 < 1.0


def test_stage0_timeout_emits_non_empty_localized_recoverable_error(reading_env, monkeypatch) -> None:
    """When Stage 0 hits asyncio.timeout (empty TimeoutError()), SSE error carries a non-empty message."""
    from deeptutor.reading import knowledge_sheet_extractor as extractor

    client: TestClient = reading_env["client"]
    mid: str = reading_env["material_id"]

    monkeypatch.setattr(extractor, "STAGE0_PRECHECK_TIMEOUT_SECONDS", 0.05)

    def slow_precheck(*args, **kwargs):
        time.sleep(0.3)
        raise AssertionError("should have timed out")

    monkeypatch.setattr(extractor, "run_stage0_precheck", slow_precheck)

    resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True, "language": "zh", "enable_figures": False},
    )
    assert resp.status_code == 200
    events = _parse_sse_lines(resp.text)
    err_events = [e[1] for e in events if e[0] == "error"]
    assert err_events
    err = err_events[-1]
    assert err["code"] == "generation_timeout"
    assert err["recoverable"] is True
    assert isinstance(err["message"], str) and len(err["message"].strip()) > 0
    assert len(ks_router._INFLIGHT) == 0


def test_303_page_budget_halt_stops_remaining_pages_without_stub_bloat(reading_env, monkeypatch) -> None:
    """Once consecutive branch timeouts halt the budget on page 1, later pages are skipped cleanly."""
    from deeptutor.reading import knowledge_sheet_extractor as extractor

    store: ReadingStore = reading_env["store"]
    client: TestClient = reading_env["client"]
    mid = _seed_303_page_textbook(reading_env)

    monkeypatch.setattr(extractor, "BRANCH_STAGE_TIMEOUT_SECONDS", 0.08)
    monkeypatch.setattr(extractor, "CONSECUTIVE_BRANCH_TIMEOUT_LIMIT", 2)

    pages_read: set[int] = set()
    orig_rev_read = store.revision_unit_text

    def tracked_read(material_id: str, revision: int, locator: int) -> str:
        if material_id == mid:
            pages_read.add(locator)
        return orig_rev_read(material_id, revision, locator)

    monkeypatch.setattr(store, "revision_unit_text", tracked_read)

    async def multi_page_arch(prompt: str, **kwargs) -> str:
        return json.dumps(
            {
                "atlasSplit": True,
                "pages": [
                    {
                        "pageId": "pg_p1",
                        "title": "第一页 极限与导数",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [1, 60],
                        "branches": [
                            {"branchId": "b1", "title": "快枝极限", "pageSpan": [1, 10], "subConcepts": ["重要极限"]},
                            {"branchId": "b2", "title": "慢枝导数", "pageSpan": [11, 20], "subConcepts": ["求导法则"]},
                            {"branchId": "b3", "title": "慢枝微分", "pageSpan": [21, 30], "subConcepts": ["中值定理"]},
                        ],
                    },
                    {
                        "pageId": "pg_p2",
                        "title": "第二页 级数与空间几何",
                        "primaryArchetype": "brace_taxonomy",
                        "pageSpan": [200, 290],
                        "branches": [
                            {"branchId": "b4", "title": "未执行级数", "pageSpan": [220, 240], "subConcepts": ["级数收敛"]},
                            {"branchId": "b5", "title": "未执行曲面积分", "pageSpan": [250, 270], "subConcepts": ["高斯公式"]},
                        ],
                    },
                ],
            }
        )

    async def mixed_stream(prompt: str, **kwargs):
        if "快枝极限" in prompt:
            yield json.dumps(
                {
                    "nodes": [
                        {
                            "id": "n_fast_lim",
                            "tier": "concept",
                            "title": "重要极限",
                            "sourceAnchors": [
                                {"materialId": mid, "locator": 1, "quote": "高等数学核心定理与推导", "groundingType": "verbatim_source"}
                            ],
                        }
                    ],
                    "edges": [],
                },
                ensure_ascii=False,
            )
        else:
            await asyncio.sleep(2.0)
            yield "{}"

    monkeypatch.setattr("deeptutor.services.llm.complete", multi_page_arch)
    monkeypatch.setattr("deeptutor.services.llm.stream", mixed_stream)

    resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True, "enable_figures": False},
    )
    assert resp.status_code == 200
    events = _parse_sse_lines(resp.text)
    err = [e[1] for e in events if e[0] == "error"][-1]
    assert err["partial_deck_saved"] is True
    loaded = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/{err['deck_id']}").json()
    assert loaded["status"] == "partial"
    # Page 2's page range [220..270] should not be needlessly scanned after budget halt on page 1.
    page_ids = {p["pageId"] for p in loaded["deck"]["pages"]}
    assert "pg_p2" not in page_ids
    assert all(not (221 <= loc <= 239) for loc in pages_read)

