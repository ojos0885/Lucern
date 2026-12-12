"""Store/HTTP invariants for bounded navigation, cold routes and capability probes."""

import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from fastapi import APIRouter, FastAPI
import httpx
import pytest

from deeptutor.api import router_loader
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.session.sqlite_store.sessions import SQLiteSessionsMixin
from deeptutor.services.workspace.context import current_workspace_id, workspace_context
from deeptutor.services.workspace.navigation import session_index
from tests.services.workspace.test_data_scope import account as account
from tests.services.workspace.test_http_scope import scoped_client as scoped_client


def seed(store, start=0, stop=1200, messages=0):
    now = time.time()
    with store._connect() as db:
        db.executemany(
            "INSERT INTO sessions(id,title,created_at,updated_at) VALUES(?,?,?,?)",
            [(f"s{i:04}", f"Lesson {i:04}", now, 10000 - i) for i in range(start, stop)],
        )
        if messages:
            db.executemany(
                "INSERT INTO messages(session_id,role,content,created_at) VALUES(?,?,?,?)",
                [(f"s{i:04}", "user", f"message {j}", now)
                 for i in range(start, stop) for j in range(messages)],
            )
        db.commit()


@pytest.mark.asyncio
async def test_account_history_reads_one_page_of_summaries(account, monkeypatch):
    origins = [""] + [account.create_workspace(f"w{i}")["workspace_id"] for i in range(4)]
    for origin in origins:
        with workspace_context(origin):
            seed(get_sqlite_session_store())
    expected = [(ws, f"s{i:04}") for i in range(1200) for ws in sorted(origins)]
    counts = {"keys": 0, "summaries": 0}
    keys = SQLiteSessionsMixin.navigation_keys
    summaries = SQLiteSessionsMixin.visible_summaries

    async def counted_keys(self, ws, boundary, limit):
        assert limit <= 100
        result = await keys(self, ws, boundary, limit)
        counts["keys"] += len(result)
        return result

    async def counted_summaries(self, ids, **kwargs):
        counts["summaries"] += len(ids)
        return await summaries(self, ids, **kwargs)

    monkeypatch.setattr(SQLiteSessionsMixin, "navigation_keys", counted_keys)
    monkeypatch.setattr(SQLiteSessionsMixin, "visible_summaries", counted_summaries)

    def pairs(result):
        return [(row["content_workspace_id"], row["session_id"]) for row in result["sessions"]]

    cursor = None
    seen = []
    for page in range(30):
        result = await session_index(200, 0, cursor=cursor)
        assert not result["unavailable_workspaces"]
        seen.extend(pairs(result))
        cursor = result["next_cursor"]
        assert bool(cursor) == result["has_more"] == (page != 29)
    assert seen == expected
    assert counts["summaries"] == 6000 and counts["keys"] <= 12000
    print("5x1200 cursor, 30 pages:", counts)
    result = await session_index(25, 4950)
    assert pairs(result) == expected[4950:4975]
    assert counts["summaries"] == 6025
    first = await session_index(7, 0)
    # An unseen conversation moves above the cursor. It belongs to the next refresh.
    with workspace_context(origins[0]), get_sqlite_session_store()._connect() as db:
        db.execute("UPDATE sessions SET updated_at=20000 WHERE id='s0999'")
        db.commit()
    second = await session_index(7, 0, cursor=first["next_cursor"])
    assert pairs(first) + pairs(second) == expected[:14]
    assert pairs(await session_index(1, 0))[0] == ("", "s0999")


def test_sqlite_vm_cost_first_page_and_last_id(account):
    store = get_sqlite_session_store()

    def steps(point):
        ticks = 0

        def tick():
            nonlocal ticks
            ticks += 1
            return 0

        where = store._WHERE_NATIVE
        if point:
            where += " AND s.id IN (?)"
        with store._connect() as db:
            db.set_progress_handler(tick, 1)
            try:
                rows = db.execute(
                    store._SESSION_SUMMARY_SQL.format(where=where),
                    (point, 1, 0) if point else (1, 0),
                ).fetchall()
            finally:
                db.set_progress_handler(None, 0)
        assert len(rows) == 1 and rows[0]["id"] == (point or "s0000")
        assert rows[0]["message_count"] == 12 and rows[0]["last_message"] == "message 11"
        return ticks

    seed(store, stop=100, messages=12)
    small = steps(None), steps("s0099")
    seed(store, start=100, messages=12)
    large = steps(None), steps("s1199")
    print("SQLite instructions (first, point), 100 -> 1200:", small, large)
    assert all(b <= 2 * a for a, b in zip(small, large))


@pytest.mark.asyncio
async def test_tied_cursor_seeks_past_a_long_prefix(account, monkeypatch):
    store = get_sqlite_session_store()
    seed(store)
    with store._connect() as db:
        db.execute("UPDATE sessions SET updated_at=17")
    connect = store._connect
    ticks = 0

    def tick():
        nonlocal ticks
        ticks += 1
        return 0

    @contextmanager
    def measured():
        with connect() as db:
            db.set_progress_handler(tick, 1)
            try:
                yield db
            finally:
                db.set_progress_handler(None, 0)

    monkeypatch.setattr(store, "_connect", measured)
    assert await store.navigation_keys("", (17, "", "s0000"), 1) == [(17, "s0001")]
    first, ticks = ticks, 0
    assert await store.navigation_keys("", (17, "", "s1198"), 1) == [(17, "s1199")]
    print("Tied cursor instructions (near, deep):", first, ticks)
    assert ticks <= 2 * first


def test_http_cursor_skips_one_offline_store_and_rejects_retired_origins(
    account, scoped_client, monkeypatch
):
    online = account.create_workspace("online")["workspace_id"]
    offline = account.create_workspace("offline")["workspace_id"]
    archived = account.create_workspace("archived")["workspace_id"]
    account.update_workspace(archived, archived=True)
    for ws in ("", online):
        with workspace_context(ws):
            seed(get_sqlite_session_store(), stop=2)
    original = SQLiteSessionsMixin.navigation_keys

    async def read(self, ws, boundary, limit):
        assert ws != archived
        if ws == offline:
            raise OSError("offline")
        return await original(self, ws, boundary, limit)

    monkeypatch.setattr(SQLiteSessionsMixin, "navigation_keys", read)

    def get(**extra):
        return scoped_client.get("/api/sessions", params={"all_workspaces": True, "limit": 1, **extra})

    first = get().json()
    assert first["sessions"][0]["content_workspace_id"] == ""
    assert first["unavailable_workspaces"] == [offline] and first["has_more"]
    second = get(cursor=first["next_cursor"]).json()
    assert second["sessions"][0]["content_workspace_id"] == online
    assert second["sessions"][0]["session_id"] == first["sessions"][0]["session_id"]
    assert get(target=json.dumps([archived, "s0000"])).status_code == 422
    for cursor in ("invalid", '[NaN,"","x"]', '[-1,"","x"]', "[]"):
        assert get(cursor=cursor).status_code == 422


def test_http_point_lookup_scope_visibility_and_limits(account, scoped_client, monkeypatch):
    ws = account.create_workspace("second")["workspace_id"]
    offline = account.create_workspace("offline")["workspace_id"]
    for origin in ("", ws):
        with workspace_context(origin):
            store = get_sqlite_session_store()
            seed(store)
            with store._connect() as db:
                db.execute("UPDATE sessions SET deleted_at=1 WHERE id='s0001'")
                db.execute("UPDATE sessions SET preferences_json=? WHERE id='s0002'",
                           (json.dumps({"archived": True}),))
                db.execute("UPDATE sessions SET created_at=0 WHERE id='s0003'")
                db.execute("UPDATE sessions SET id='imported_test' WHERE id='s0004'")
                db.commit()

    seen = []
    original = SQLiteSessionsMixin.visible_summaries

    async def lookup(self, ids, *, polling):
        seen.append((current_workspace_id(), ids))
        if current_workspace_id() == offline:
            raise OSError("offline")
        assert polling
        return await original(self, ids, polling=polling)

    async def no_scan(*args, **kwargs):
        pytest.fail("point queries must not enumerate history")

    monkeypatch.setattr(SQLiteSessionsMixin, "visible_summaries", lookup)
    monkeypatch.setattr(SQLiteSessionsMixin, "navigation_keys", no_scan)
    monkeypatch.setattr(SQLiteSessionsMixin, "list_sessions", no_scan)

    def query(targets, **extra):
        return scoped_client.get("/api/sessions", params={
            "all_workspaces": "true", "target": [json.dumps(t) for t in targets], **extra,
        })

    data = query([(ws, "s1199")] * 2 + [("", "s1199"), (offline, "s1199")]).json()
    assert [(r["content_workspace_id"], r["session_id"]) for r in data["sessions"]] == [
        (ws, "s1199"), ("", "s1199")
    ]
    assert data["unavailable_workspaces"] == [offline]
    for row in data["sessions"]:
        assert row["status"] == "idle" and "latest_turn_id" in row
        assert not {"compressed_summary", "last_message", "message_count"}.intersection(row)
    assert seen == [(ws, ["s1199"]), ("", ["s1199"]), (offline, ["s1199"])]
    assert query([(ws, k) for k in ("s0001", "s0002", "s0003", "imported_test")]).json()["sessions"] == []
    for invalid in [[("foreign", "x")], [(ws, "")], [(None, "x")], [[ws]], [(ws, "s0000")] * 51]:
        assert query(invalid).status_code == 422
    for extra in ({"offset": 2}, {"cursor": "[]"}, {"workspace_id": ws}, {"all_workspaces": False}):
        assert query([(ws, "s0000")], **extra).status_code == 422


def test_explicit_picker_pages_hydrate_only_hits(account, scoped_client, monkeypatch):
    from deeptutor.api.routers import dashboard, reading
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    scoped_client.app.include_router(dashboard.router, prefix="/api/dashboard")
    ws = account.create_workspace("second")["workspace_id"]
    for origin in ("", ws):
        with workspace_context(origin):
            catalog = reading._catalog()
            for i in range(4):
                ident = str(i) if i == 0 else (origin or "general") + str(i)
                catalog.upsert_material(
                    material_id=ident, content_id=ident, filename=f"notes{i}.pdf",
                    title=f"Needle {i}", source_kind="file",
                )
                catalog.create_workspace(f"Needle {i}", [ident], workspace_id="rw" + ident)
            seed(get_sqlite_session_store())
    with workspace_context(ws), get_sqlite_session_store()._connect() as db:
        db.execute("UPDATE sessions SET preferences_json=? WHERE id='s1199'",
                   (json.dumps({"workspace_mode": "immersive_watching"}),))
    hydrated = []
    records = ReadingCatalogStore.picker_records
    summary = SQLiteSessionsMixin._session_summary_payload

    def capture(self, kind, ids):
        hydrated.extend(ids)
        return records(self, kind, ids)

    def chat(row):
        hydrated.append(row["id"])
        return summary(row)

    def no_full_list(*args, **kwargs):
        pytest.fail("explicit page attempted a full listing")

    monkeypatch.setattr(ReadingCatalogStore, "picker_records", capture)
    monkeypatch.setattr(SQLiteSessionsMixin, "_session_summary_payload", staticmethod(chat))
    monkeypatch.setattr(ReadingCatalogStore, "list_materials", no_full_list)
    monkeypatch.setattr(ReadingCatalogStore, "list_workspaces", no_full_list)
    monkeypatch.setattr(SQLiteSessionsMixin, "list_sessions", no_full_list)
    bounded = scoped_client.get(
        "/api/dashboard/source-library/chats", params={"dt_workspace": ws, "limit": 50}
    ).json()
    assert len(bounded["items"]) == len(hydrated) == 50
    hydrated.clear()
    watching = scoped_client.get(
        "/api/dashboard/learning-library/watching", params={"dt_workspace": ws, "limit": 1}
    ).json()
    assert hydrated == ["s1199"] and watching["total"] == 1
    assert watching["items"][0]["session_status"] == "idle"
    for kind in ("chats", "reading", "materials"):
        family = "source-library" if kind == "chats" else "learning-library"
        path = f"/api/dashboard/{family}/{kind}"

        def page(search, offset):
            hydrated.clear()
            response = scoped_client.get(path, params={
                "dt_workspace": ws, "limit": 1, "offset": offset, "search": search,
            })
            assert response.status_code == 200, response.text
            data = response.json()
            assert len(hydrated) == len(data["items"]) <= 1
            return data

        miss = page("absent", 0)
        assert miss["total"] == 0 and not miss["items"] and not miss["has_more"]
        query = "lesson" if kind == "chats" else "needle"
        first = page(query, 0)
        second = page(query, 1)
        assert first["total"] == (1200 if kind == "chats" else 7)
        assert first["has_more"] and first["items"] != second["items"]
        assert first["items"][0]["content_workspace_id"] == ws
        if kind == "chats":
            assert second["items"][0]["session_id"] == "s0001"
            assert page("1199", 0)["items"][0]["session_id"] == "s1199"
        else:
            assert page("Needle 0", 0)["total"] == 1
            assert page("Needle 0", 0)["items"][0]["content_workspace_id"] == ws
            assert page("Needle 1", 1)["items"][0]["content_workspace_id"] == ""


@pytest.mark.asyncio
async def test_one_builder_for_warmup_request_and_cancelled_waiter(monkeypatch):
    app = FastAPI()
    loader = router_loader.RouterLoader(app, lazy=False)
    ref = "_cold_test:router"
    source = APIRouter()

    @source.get("/tiny")
    async def tiny():
        return {"ok": True}

    loader.index[ref] = router_loader.index_patterns(source)
    loader.include(ref, prefix="/api")
    route = app.routes[-1]
    entered = threading.Barrier(2, timeout=8)
    release = threading.Event()
    built = []
    include = APIRouter.include_router

    def slow(self, *args, **kwargs):
        built.append(self)
        entered.wait()
        assert release.wait(8)
        return include(self, *args, **kwargs)

    monkeypatch.setattr(router_loader, "import_module", lambda _: SimpleNamespace(router=source))
    monkeypatch.setattr(APIRouter, "include_router", slow)
    warmup = asyncio.create_task(asyncio.to_thread(loader.warm_references, [ref]))
    await asyncio.to_thread(entered.wait)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        request = asyncio.create_task(client.get("/api/tiny"))
        waiter = asyncio.create_task(route._resolve())
        cancelled = asyncio.create_task(route._resolve())
        try:
            await asyncio.sleep(0)
            assert not request.done() and not waiter.done() and route.loaded is None
            cancelled.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled
        finally:
            release.set()
        assert (await request).json() == {"ok": True}
        assert await warmup == [ref]
        assert built == [route.loaded]
        assert await waiter is route.loaded is route.load()


@pytest.mark.asyncio
async def test_failure_does_not_poison_lazy_router(monkeypatch):
    app = FastAPI()
    loader = router_loader.RouterLoader(app, lazy=False)
    loader.index["_retry:router"] = []
    loader.include("_retry:router")
    route = app.routes[-1]
    attempts = []

    def sometimes(name):
        attempts.append(name)
        if len(attempts) == 1:
            raise ImportError("retry")
        return SimpleNamespace(router=APIRouter())

    monkeypatch.setattr(router_loader, "import_module", sometimes)
    with pytest.raises(ImportError):
        await route._resolve()
    assert route.loaded is None
    assert await route._resolve() is route.loaded
    assert attempts == ["_retry", "_retry"]


@pytest.mark.parametrize("hide_numpy", [False, True])
def test_voice_probe_stays_light_in_clean_process(hide_numpy):
    script = r"""
import importlib.util
import sys
initial = set(sys.modules)
if sys.argv[1] == "True":
    find = importlib.util.find_spec
    importlib.util.find_spec = lambda name, *a, **kw: None if name == "numpy" else find(name, *a, **kw)
    class Missing:
        def find_spec(self, fullname, path=None, target=None):
            if fullname == "numpy":
                raise ModuleNotFoundError("numpy")
    sys.meta_path.insert(0, Missing())
from deeptutor.api.routers.voice import get_voice_capabilities
from deeptutor.services.voice.probes import is_local_onnx_runtime_available
caps = get_voice_capabilities()
assert caps.active_tier
if sys.argv[1] == "True":
    assert not is_local_onnx_runtime_available()
blocked = [m for m in set(sys.modules) - initial if m.split(".")[0] in
           {"numpy", "onnxruntime", "torch"} or m.startswith("deeptutor.services.voice.adapters")]
assert not blocked, sorted(blocked)
print("missing_numpy", sys.argv[1], "heavy imports", blocked)
"""
    child = subprocess.run(
        [sys.executable, "-B", "-c", script, str(hide_numpy)],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=45,
    )
    assert child.returncode == 0, child.stderr
    print(child.stdout.strip())
