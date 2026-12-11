"""Long caption access remains responsive and returns one coherent source revision."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import threading

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading
from deeptutor.reading import ReadingCatalogStore, ReadingStore, UnitReference
from deeptutor.reading import transcript_index as index
from deeptutor.reading.models import ReadingUpgradeConflict

MID = "0606000000000001"


def ingest(store, texts):
    return store.ingest_units(
        MID,
        filename="qa.vtt",
        title="条件概率",
        unit="segment",
        units=texts,
        extractor="youtube-captions",
        render_mode="video",
        unit_refs=[
            UnitReference(locator=i, title=f"句 {i}", source_href=f"#t={i}.5")
            for i in range(1, len(texts) + 1)
        ],
    )


def test_old_and_new_materials_return_identical_cues_and_only_rebuild_once(tmp_path, monkeypatch):
    store = ReadingStore(tmp_path)
    manifest = ingest(store, ["条件\r\nB", "given A", "next"])
    expect, status = index.read_transcript(store, MID)
    assert status == "hit" and not expect["truncated"]
    assert expect["segments"][0]["text"] == store.unit_text(MID, 1) == "条件\nB"
    cache = index._path(tmp_path / MID, manifest.revision)
    cache.unlink()
    monkeypatch.setattr(
        store, "revision_unit_text", lambda *_: pytest.fail("per-cue manifest resolution")
    )
    page = index.read_transcript_page(store, MID, 1, 2, 1)
    assert page["segments"] == expect["segments"][1:2] and page["next_locator"] == 3
    assert not cache.exists()
    assert index.read_transcript(store, MID) == (expect, "rebuilt")
    assert index.read_transcript(store, MID) == (expect, "hit")
    cache.write_text("{broken", encoding="utf8")
    assert index.read_transcript(store, MID) == (expect, "rebuilt")
    cache.write_text(
        '{"revision":1,"unit_count":3,"truncated":false,"segments":[false,false,false]}',
        encoding="utf8",
    )
    assert index.read_transcript(store, MID) == (expect, "rebuilt")


def test_alias_is_returned_and_another_root_does_not_share_an_index(tmp_path):
    store = ReadingStore(tmp_path / "one")
    manifest = ingest(store, ["alpha"])
    catalog = ReadingCatalogStore(tmp_path / "one")
    catalog.register_manifest(manifest)
    alias = "0606000000000002"
    catalog.upsert_material(
        content_id=MID,
        material_id=alias,
        filename="qa.vtt",
        title="题集",
        source_kind="file",
        render_mode="video",
    )
    assert index.read_transcript(store, alias)[0]["material_id"] == alias
    other = ReadingStore(tmp_path / "two")
    ingest(other, ["beta"])
    assert index.read_transcript(store, alias)[0]["segments"][0]["text"] == "alpha"
    assert index.read_transcript(other, MID)[0]["segments"][0]["text"] == "beta"


def test_page_cache_owns_its_rows_and_notices_same_revision_file_replacement(tmp_path):
    store = ReadingStore(tmp_path)
    manifest = ingest(store, ["alpha", "gamma"])
    directory = tmp_path / MID
    first = index.read_transcript_page(store, MID, manifest.revision, 1, 1)
    first["segments"][0]["text"] = "consumer edit"
    full, _ = index.read_transcript(store, MID)
    assert full["segments"][0]["text"] == "alpha"
    full["segments"][0]["text"] = "beta!"
    packed = index._path(directory, manifest.revision)
    replacement = packed.with_suffix(".tmp")
    replacement.write_bytes(packed.read_bytes().replace(b"alpha", b"delta"))
    original = packed.stat()
    os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
    replacement.replace(packed)
    assert index.read_transcript_page(store, MID, 1, 1, 1)["segments"][0]["text"] == "delta"
    assert index.cue_references(directory, (0, 1, 100), 2)[0].source_href == "#t=1.5"
    references = directory / "unit_refs.json"
    values = json.loads(references.read_bytes())
    values[0]["source_href"] = "#t=2.5"
    replacement.write_text(json.dumps(values), encoding="utf8")
    replacement.replace(references)
    assert index.cue_references(directory, (1,), 2)[0].source_href == "#t=2.5"
    packed.unlink()
    assert index.read_transcript_page(store, MID, 1, 1, 1)["segments"][0]["text"] == "alpha"


def test_paging_continues_past_whole_view_byte_limit_and_pins_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(index, "MAX_TRANSCRIPT_BYTES", 6)
    store = ReadingStore(tmp_path)
    first = ingest(store, ["中文", "三", "四"])
    packed, _ = index.read_transcript(store, MID)
    assert packed["truncated"] and len(packed["segments"]) == 1
    a = index.read_transcript_page(store, MID, first.revision, 1, 3)
    b = index.read_transcript_page(store, MID, first.revision, a["next_locator"], 3)
    assert [r["text"] for r in a["segments"] + b["segments"]] == ["中文", "三", "四"]
    assert b["next_locator"] is None
    newer = ingest(store, ["新版"])
    with pytest.raises(ReadingUpgradeConflict):
        index.read_transcript_page(store, MID, first.revision, 2, 1)
    assert index.read_transcript(store, MID)[0]["revision"] == newer.revision


def test_http_serves_other_requests_while_an_old_transcript_loads(tmp_path, monkeypatch):
    store = ReadingStore(tmp_path)
    first = ingest(store, ["A", "B"])
    index._path(tmp_path / MID, first.revision).unlink()
    entered, release = threading.Event(), threading.Event()
    original = index.build_index

    def slow(*args):
        entered.set()
        assert release.wait(8), "an unrelated HTTP request was blocked by subtitle I/O"
        return original(*args)

    monkeypatch.setattr(index, "build_index", slow)
    monkeypatch.setattr(reading, "_store", lambda: store)
    app = FastAPI()
    app.include_router(reading.router)

    @app.get("/probe")
    async def probe():
        return {"ok": True}

    with TestClient(app) as client, ThreadPoolExecutor(2) as pool:
        full = pool.submit(client.get, f"/materials/{MID}/transcript")
        assert entered.wait(4)
        try:
            assert pool.submit(client.get, "/probe").result(timeout=3).json() == {"ok": True}
        finally:
            release.set()
        response = full.result()
        assert response.status_code == 200 and 'desc="rebuilt"' in response.headers["server-timing"]
        route = f"/materials/{MID}/revisions/1/transcript"
        assert client.get(route, params={"first": 2, "limit": 1}).json()["next_locator"] is None
        assert client.get(route, params={"first": 10}).status_code == 400
        assert client.get(route, params={"limit": 0}).status_code == 422
        assert client.get(route.replace("/1/", "/2/")).status_code == 409

        def deny(_):
            raise PermissionError("Unavailable")

        monkeypatch.setattr(reading, "assert_learning_material", deny)
        assert (
            client.get(route).status_code
            == client.get(f"/materials/{MID}/transcript").status_code
            == 403
        )
