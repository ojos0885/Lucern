"""Learning browser boundaries, using real SQLite, manifests and workspace relations."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading, reading_browser_sidecar_routes as routes
from deeptutor.reading import ReadingCatalogStore, ReadingStore, video_keyframes as frames
from deeptutor.reading.ingestion import ReadingIngestionService
from deeptutor.services import session
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.video_learning import lecture_workbench as state
from deeptutor.video_learning.canonical_url import canonicalize_lecture_url, upsert_lecture_checkpoint
from deeptutor.video_learning.workbench.library_archive import deterministic_guide_material_id

OPEN = "/browser-sidecar/open"
SAVE = "/browser-sidecar/save-to-library"
STATE = "/browser-sidecar/state"
BV = "https://www.bilibili.com/video/BV12U4y1V7xH/"


@pytest.fixture()
def system(tmp_path, monkeypatch):
    root = tmp_path / "reading"
    store = ReadingStore(root)
    catalog = ReadingCatalogStore(root)
    service = ReadingIngestionService(reading_store=store, catalog=catalog)
    db = tmp_path / "state.sqlite3"
    monkeypatch.setattr(reading, "_ingestion", lambda: service)
    monkeypatch.setattr(reading, "assert_learning_material", lambda *a, **kw: None)
    monkeypatch.setattr(routes, "assert_learning_surface", lambda *a: None)
    monkeypatch.setattr(session, "get_sqlite_session_store", lambda: SimpleNamespace(db_path=db))
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app), store, catalog, db


def test_repeated_parts_retain_independent_guides_and_legacy_p1(system):
    client, store, catalog, db = system
    legacy = hashlib.sha256(f"lecture-guide:bilibili:{BV}".encode()).hexdigest()[:16]
    assert deterministic_guide_material_id("bilibili", BV) == legacy
    ids = []
    for index, ep in enumerate([1, 2, 1]):
        url = f"{BV}?p={ep}&spm_id_from={index}"
        bound = client.post(OPEN, json={"url": url}).json()
        assert bound["material_id"].endswith(f"_p{ep}")
        reply = client.post(SAVE, json={
            "source_url": BV if ep == 2 else url,
            "source_material_id": bound["material_id"], "workspace_id": bound["workspace_id"],
            "title": f"guide-{index}",
        })
        assert reply.status_code == 200, reply.text
        ids.append(reply.json()["material_id"])
    assert ids[0] == ids[2] == legacy
    assert ids[1] == deterministic_guide_material_id("bilibili", BV + "?p=2") != legacy
    assert "guide-2" in store.unit_text(legacy, 1)
    assert "guide-2" in catalog.get_material(legacy).title
    assert "guide-1" in store.unit_text(ids[1], 1)
    assert catalog.get_workspace(bound["workspace_id"])
    assert upsert_lecture_checkpoint(db, provider="bilibili", canonical_url=BV + "?p=2")["episode"] == 2
    for url in [BV + "?p=2", BV.replace("BV12", "BV22")]:
        body = {"source_material_id": bound["material_id"]}
        assert client.post(OPEN, json={"url": url, **body}).status_code == 409
        assert client.post(SAVE, json={"source_url": url, **body}).status_code == 409
    assert client.post(OPEN, json={"url": BV + "?p=2", "episode": 1}).status_code == 409
    assert store.manifest(legacy).revision == 2


@pytest.mark.parametrize("query", ["p=0", "p=-1", "p=1000", "p=2a", "p=", "p=1&p=2"])
def test_invalid_part_does_not_create_p1(system, query):
    client, _, catalog, _ = system
    assert client.post(OPEN, json={"url": BV + "?" + query}).status_code == 409
    assert catalog.get_workspace("rw_bili_bv12u4y1v7xh") is None


def test_disk_identity_short_redirects_and_read_only_legacy(system):
    client, _, catalog, _ = system
    root = "https://pan.baidu.com/disk/main"
    urls = [
        root + "?token=1#/index?sign=x&path=/A+B&fid=1&from=t",
        root + "#/index?FID=1&path=%2FA%20B&tracking=3",
        root + "#/index?fid=1&path=/B",
    ]
    a, b, c = [client.post(OPEN, json={"provider": "baidu_pan", "url": u}).json() for u in urls]
    assert a["canonical_url"] == root + "#/index?fid=1&path=%2FA+B"
    assert a["material_id"] == b["material_id"] != c["material_id"]
    assert a["workspace_id"] != c["workspace_id"]
    assert client.post(SAVE, json={
        "provider": "baidu_pan", "source_url": urls[2], "source_material_id": a["material_id"]
    }).status_code == 409
    q = "https://pan.quark.cn/list"
    assert canonicalize_lecture_url("quark_pan", q + "?utm_x=1#/list/all?ticket=y&fid=abc&pdir_fid=2") == (
        q + "#/list/all?fid=abc&pdir_fid=2"
    )
    assert canonicalize_lecture_url("quark_pan", q + "#fid=1") != canonicalize_lecture_url("quark_pan", q + "#fid=2")
    for provider, short in [("bilibili", "https://b23.tv/abc"), ("youtube", "https://youtu.be/dQw4w9WgXcQ")]:
        assert client.post(OPEN, json={"provider": provider, "url": short}).status_code == 409
        assert client.post(SAVE, json={"provider": provider, "source_url": short}).status_code == 409
    key = hashlib.sha1(f"baidu_pan|{root}".encode(), usedforsecurity=False).hexdigest()[:12]
    mat, ws = f"lec_baidu_pan_{key}_p1", f"rw_lec_baidu_pan_{key}"
    with catalog._connect() as conn:
        conn.execute("""INSERT INTO reading_materials
            (material_id, content_id, filename, title, source_kind, source_url, mime, render_mode, status, created_at, updated_at)
            VALUES (?, '1111111111111111', 'old.url', 'old', 'video', ?, 'text/plain', 'video', 'ready', 1, 1)""",
            (mat, root))
    catalog.create_workspace("old", [mat], workspace_id=ws)
    legacy = {"provider": "baidu_pan", "url": root}
    assert client.post(OPEN, json={**legacy, "create": False}).json()["material_id"] == mat
    assert client.post(OPEN, json=legacy).status_code == 409
    assert client.put(STATE, json={"material_id": mat, "workspace_id": ws}).status_code == 409
    assert client.post("/browser-sidecar/workspace-link", json={
        "material_id": mat, "target_workspace_id": c["workspace_id"]
    }).status_code == 409


def test_state_conflict_and_unreadable_row_preserved(system):
    client, _, _, db = system
    key = {"workspace_id": "workspace", "material_id": "material"}
    assert client.get(STATE, params=key).json()["found"] is False
    original = {"notes": [{"id": "n", "text": "original", "seconds": 1}]}
    first = client.put(STATE, json={**key, **original, "expected_updated_at": 0}).json()
    assert client.put(STATE, json={**key, "expected_updated_at": 0}).status_code == 409

    def edit(value):
        return client.put(STATE, json={
            **key, **original, "expected_updated_at": first["updated_at"], "raw_transcript": value
        })

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ["editor-a", "editor-b"]))
    assert sorted(r.status_code for r in results) == [200, 409]
    saved = client.get(STATE, params=key).json()
    assert saved["updated_at"] > first["updated_at"]
    assert saved["notes"][0]["text"] == "original"
    assert edit("late").status_code == 409
    assert state.load_lecture_sidecar_state(db, **key)["raw_transcript"] == saved["raw_transcript"]
    with open_sqlite(db) as conn:
        conn.execute("UPDATE lecture_sidecar_state SET state_json='corrupt'")
    assert client.get(STATE, params=key).status_code == 503
    assert client.put(STATE, json=key).status_code == 503
    with open_sqlite(db) as conn:
        assert conn.execute("SELECT state_json FROM lecture_sidecar_state").fetchone()[0] == "corrupt"


@pytest.mark.parametrize("stage", ["body", "registration", "workspace", "unconfirmed", "keyframes"])
def test_retry_archive_from_durable_steps(system, monkeypatch, stage):
    client, store, catalog, _ = system
    ctx = client.post(OPEN, json={"url": BV}).json()
    source = ctx["material_id"]
    target = ctx["workspace_id"]
    folder = frames._keyframes_dir(store, source)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "board.jpg").write_bytes(b"stable board")
    (folder / frames.KEYFRAMES_INDEX).write_text(json.dumps({
        "items": [{"id": "kf_a", "filename": "board.jpg", "kind": "auto_board", "timestamp": 7}]
    }), encoding="utf-8")
    body = {"source_url": BV, "source_material_id": source, "workspace_id": target, "title": "Guide"}

    def fail(*args, **kwargs):
        raise OSError("injected failure")

    owner, method = {
        "body": (store, "ingest_units"), "registration": (catalog, "register_manifest"),
        "workspace": (catalog, "add_material"), "unconfirmed": (catalog, "add_material"),
        "keyframes": (frames, "patch_video_keyframe"),
    }[stage]
    with monkeypatch.context() as patch:
        patch.setattr(owner, method, (lambda *a: None) if stage == "unconfirmed" else fail)
        failed = client.post(SAVE, json=body)
    assert failed.status_code == 503, failed.text
    detail = failed.json()["detail"]
    assert detail["stage"] == ("workspace" if stage == "unconfirmed" else stage)
    assert "read_href" not in failed.text and detail["retryable"]
    assert not frames.list_video_keyframes(store, source)["items"][0]["archived"]
    if stage != "body":
        monkeypatch.setattr(store, "ingest_units", fail)
    for _ in range(2):
        done = client.post(SAVE, json=body)
        assert done.status_code == 200, done.text
        receipt = done.json()
        assert receipt["material_id"] == detail["guide_id"] and target in receipt["read_href"]
    assert store.manifest(detail["guide_id"]).revision == 1
    assert frames.list_video_keyframes(store, source)["items"][0]["archived"]
    assert sum(tab.material.material_id == detail["guide_id"] for tab in catalog.get_workspace(target).tabs) == 1
