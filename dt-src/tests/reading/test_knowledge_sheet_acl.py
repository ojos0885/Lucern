"""Offline KS source revocation, provenance and branch expansion probes."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
import sqlite3

import pytest

from deeptutor.api.routers import reading_knowledge_sheet as api
from deeptutor.multi_user import context, learning_access
from deeptutor.multi_user.models import CurrentUser, UserScope
from deeptutor.reading import SourceKind, figure_locator, knowledge_sheet_extractor as extractor
from deeptutor.reading.knowledge_sheet import get_deck_index, save_deck
from deeptutor.reading.models import Annotation
from deeptutor.reading.sheet_multisource import _fetch_sqlite_mistakes, fuse_multisource_deck
from deeptutor.services.path_service import get_path_service
from tests.reading.test_knowledge_sheet_api import reading_env  # noqa: F401


EXTRA = "rm_123456789abc"
EXTRA_QUOTE = "匀速直线运动补充材料中第八页独有的斜率判据"
DID = "ksd_evidence_scope"
TARGET = "ks_evidence_motion"
OP = {"page_id": "pg_motion", "target_node_id": TARGET, "instruction": "详述斜率", "client_ai_rev": 1}


@pytest.fixture
def pair(reading_env, monkeypatch):
    monkeypatch.setattr(learning_access, "current_learning_policy", lambda: None)
    store, mid = reading_env["store"], reading_env["material_id"]
    reading_env["catalog"].upsert_material(
        content_id="123456789abcdef0", material_id=EXTRA, filename="slides.txt",
        title="八页讲义", source_kind=SourceKind.FILE, status="ready",
    )
    store.ingest_units(
        EXTRA, filename="slides.txt", units=["补充材料"] * 7 + [EXTRA_QUOTE], unit="page",
    )
    deck = {
        "schemaVersion": "1.0.0", "deckId": DID, "title": "运动",
        "subjectId": "h_phys", "language": "zh", "aiBaseRev": 1,
        "sources": [{"materialId": mid, "role": "textbook", "unitCount": 3}],
        "pages": [{
            "pageId": "pg_motion", "title": "直线运动", "primaryArchetype": "brace_taxonomy",
            "aspectTarget": "a4_landscape", "pageSpan": [1, 3],
            "nodes": [
                {"id": "ks_root", "tier": "root", "zoomLevel": "L1", "title": "运动学"},
                {"id": TARGET, "parentId": "ks_root", "tier": "concept",
                 "title": "匀速直线运动", "zoomLevel": "L1", "sourceAnchors": [
                     {"materialId": mid, "locator": 1, "quote": "任意相等时间内经过的位移相等",
                      "groundingType": "verbatim_source"},
                 ]},
            ],
            "edges": [{"id": "e_1", "source": "ks_root", "target": TARGET, "kind": "brace_child"}],
        }],
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    calls = []

    async def blocked(*args, **kwargs):
        calls.append("unexpected generation")
        raise AssertionError("An unauthorized request reached generation")

    monkeypatch.setattr(api, "extract_knowledge_sheet_deck", blocked)
    monkeypatch.setattr("deeptutor.services.llm.complete", blocked)
    monkeypatch.setattr(figure_locator, "attach_figures_to_deck", blocked)
    root = f"/api/reading/materials/{mid}/knowledge-sheets"
    return store, mid, deck, root, reading_env["client"], calls


@contextmanager
def _identity(uid, root):
    token = context.set_current_user(CurrentUser(uid, uid, "user", UserScope("user", uid, root)))
    try:
        yield
    finally:
        context.reset_current_user(token)


def test_shared_storage_secondary_source_rechecked_after_revocation(pair, monkeypatch):
    store, mid, deck, root, client, calls = pair
    # The same material store is visible to both users, even though their grants differ.
    storage = get_path_service().workspace_root
    granted = {"A": [mid, EXTRA], "B": [mid]}

    def policy():
        return {"reading": {"material_ids": granted[context.get_current_user().id], "allow_upload": True}}

    monkeypatch.setattr(learning_access, "current_learning_policy", policy)
    deck["sources"].append({"materialId": EXTRA, "role": "slides", "unitCount": 8})
    deck["pages"][0]["nodes"][1]["slots"] = {"corollaries": [EXTRA_QUOTE]}
    with _identity("A", storage):
        save_deck(store, mid, deck)
        response = client.get(f"{root}/{DID}")
        assert response.status_code == 200 and EXTRA_QUOTE in response.text
    granted["A"].remove(EXTRA)
    for actor in ("A", "B"):
        with _identity(actor, storage):
            for path in (f"{root}/{DID}", f"/api/reading/knowledge-sheets/{DID}"):
                result = client.get(path)
                assert result.status_code in {403, 404} and EXTRA_QUOTE not in result.text
            assert DID not in client.get(root).text
            assert client.delete(f"{root}/{DID}").status_code in {403, 404}
            for endpoint, payload in (
                (f"{root}/{DID}/expand-branch", OP),
                (f"{root}/{DID}/save-outcome", {}),
                (f"{root}/stream", {"force_rebuild": True, "rebuild_deck_id": DID}),
            ):
                result = client.post(endpoint, json=payload)
                assert result.status_code in {403, 404} and EXTRA_QUOTE not in result.text
    assert not calls
    assert get_deck_index(store, DID)["active_ai_rev"] == 1


def test_generation_and_rebuild_require_write_permission(pair, monkeypatch):
    _, mid, _, root, client, calls = pair
    policy = {"reading": {"material_ids": [mid], "allow_upload": False}}
    monkeypatch.setattr(learning_access, "current_learning_policy", lambda: policy)
    for rebuild in (False, True):
        assert client.post(f"{root}/stream", json={"force_rebuild": rebuild}).status_code == 403
    assert not calls


def test_same_workspace_and_scope_never_share_sse_between_accounts(pair, monkeypatch):
    _, mid, _, _, _, _ = pair
    storage = get_path_service().workspace_root

    class Connected:
        async def is_disconnected(self):
            return False

    async def check():
        release = asyncio.Event()

        async def generate(*args, on_event, **kwargs):
            await release.wait()
            await on_event("skeleton", {"owner": context.get_current_user().id})
            return None, {}, {}, "cancelled"

        monkeypatch.setattr(api, "extract_knowledge_sheet_deck", generate)
        responses = {}
        for actor in ("A", "B"):
            with _identity(actor, storage):
                responses[actor] = await api.stream_knowledge_sheet_endpoint(
                    mid, api.StreamKnowledgeSheetRequest(force_rebuild=True), Connected(), None
                )
        release.set()
        for actor, response in responses.items():
            with _identity(actor, storage):
                events = [chunk async for chunk in response.body_iterator]
            payload = next(chunk.split("data: ", 1)[1] for chunk in events if "event: skeleton" in chunk)
            assert json.loads(payload)["owner"] == actor

    asyncio.run(check())


def test_asset_must_belong_to_requested_material_even_if_kb_is_shared(pair, monkeypatch):
    store, mid, _, root, client, _ = pair
    from deeptutor.services.rag.visual_assets import VisualAssetStore

    aid = "a" * 64
    record = {
        "asset_id": aid, "mime_type": "image/png", "managed_source": True,
        "source_document_id": store.manifest(EXTRA).source_hash.ljust(64, "0"),
        "source_path": "slides.txt", "page_number": 1,
    }
    monkeypatch.setattr("deeptutor.reading.kb_link.knowledge_base_for_material", lambda _mid: "mixed")
    monkeypatch.setattr("deeptutor.services.rag.source_visuals.source_state", lambda *_: "current")
    monkeypatch.setattr(VisualAssetStore, "read", lambda *_: (record, b"offline-fixture"))
    path = f"{root}/figure-crop?asset_id={aid}"
    result = client.get(path)
    assert result.status_code in {403, 404} and b"offline-fixture" not in result.content
    record.update(source_document_id=store.manifest(mid).source_hash.ljust(64, "0"), source_path="mechanics.txt")
    result = client.get(path)
    assert result.status_code == 200 and result.content == b"offline-fixture"


def test_cross_book_page_eight_survives_normalization_but_fake_private_anchors_do_not(pair):
    store, mid, deck, *_ = pair
    deck["sources"].append({"materialId": EXTRA, "role": "slides", "unitCount": 8})
    stage = extractor.run_stage0_precheck(store, mid, extra_sources=[{"material_id": EXTRA, "role": "slides"}])
    node = extractor._normalize_sheet_node(
        {"title": "讲义斜率", "sourceAnchors": [
            {"materialId": EXTRA, "locator": 8, "groundingType": "verbatim_source", "quote": EXTRA_QUOTE},
            {"materialId": EXTRA, "locator": 9, "groundingType": "user_note", "quote": "越界"},
            {"materialId": mid, "locator": 1, "groundingType": "mistake_record", "quote": "伪造记录"},
            {"materialId": mid, "locator": 1, "groundingType": "user_note", "quote": "伪造批注"},
        ]},
        page_slug="pg_motion", default_parent_id="ks_root", material_id=mid,
        default_locator=1, order_index=0, unit_count=3, archetype="brace_taxonomy",
    )
    deck["pages"][0]["nodes"].append(node)
    extractor.apply_gate2_provenance(deck, stage, store)
    anchored = [(a["materialId"], a["locator"], a["groundingType"]) for a in node["sourceAnchors"]
                if a.get("locator") is not None]
    assert anchored == [(EXTRA, 8, "verbatim_source")]
    assert all(a["groundingType"] not in {"user_note", "mistake_record"} for a in node["sourceAnchors"])


def test_mistake_queries_require_session_workspace(pair, reading_env):
    _, mid, *_ = pair
    db = reading_env["db_path"]
    with sqlite3.connect(db) as conn:
        for eid, workspace in ((101, ""), (102, "foreign_workspace")):
            conn.execute(
                "INSERT INTO sessions (id, created_at, updated_at, preferences_json) VALUES (?, 1, 1, ?)",
                (str(eid), json.dumps({"workspace_id": workspace})),
            )
            conn.execute(
                """INSERT INTO notebook_entries (id, session_id, origin_type, origin_ref, material_id,
                      question_id, section_id, question, is_correct, created_at, updated_at)
                   VALUES (?, ?, 'reading', ?, ?, ?, 'p.1', '匀速直线运动', 0, 1, 1)""",
                (eid, str(eid), str(eid), mid, str(eid)),
            )
    assert [row["entry_id"] for row in _fetch_sqlite_mistakes(db, [mid])] == [101]
    from deeptutor.reading.concept_map import _collect_page_learning_telemetry

    assert _collect_page_learning_telemetry(db, mid, restrict_scope=True)["counts"] == {1: 1}
    with _identity("B", reading_env["tmp_path"] / "another-user"):
        assert _fetch_sqlite_mistakes(db, [mid]) == []
        assert not _collect_page_learning_telemetry(db, mid, restrict_scope=True)["counts"]


def test_foreign_annotation_store_must_not_be_consumed(pair, reading_env):
    store, mid, deck, *_ = pair
    store.save_annotation(mid, Annotation(
        annotation_id="ann_private", locator=1, quote="匀速直线运动", note="匀速直线运动专属批注",
    ))
    with _identity("B", reading_env["tmp_path"] / "isolated-b"):
        try:
            fuse_multisource_deck(store, mid, deck, db_path=reading_env["db_path"])
        except PermissionError:
            return
        assert "专属批注" not in str(deck) and "fromMistakeEntryId" not in str(deck)


@pytest.mark.parametrize("include_figures", [False, True])
def test_real_http_expansion_uses_model_source_and_figure_switch(pair, monkeypatch, include_figures):
    store, mid, deck, root, client, _ = pair
    save_deck(store, mid, deck)
    prompts, figures = [], []

    async def model(prompt, **kwargs):
        prompts.append(prompt)
        return json.dumps({"ops": [{
            "op": "update_node_slots", "page_id": "pg_motion", "node_id": TARGET,
            "slot_patch": {"slots": {"specialCases": ["本地模型给出的斜率判据"]}},
        }]}, ensure_ascii=False)

    async def attach(_store, _mid, scoped, **kwargs):
        figures.append([n["id"] for p in scoped["pages"] for n in p["nodes"]])
        scoped["pages"][0]["nodes"][0]["figureCrop"] = {
            "track": "zero_vlm", "materialId": mid, "locator": 1, "bboxNorm": [0.1, 0.1, 0.5, 0.5],
        }
        return scoped

    monkeypatch.setattr("deeptutor.services.llm.complete", model)
    monkeypatch.setattr(figure_locator, "attach_figures_to_deck", attach)
    payload = {**OP, "extra_source_ids": [EXTRA], "include_examples": False, "include_figures": include_figures}
    response = client.post(f"{root}/{DID}/expand-branch", json=payload)
    assert response.status_code == 200, response.text
    assert len(prompts) == 1 and "位移相等" in prompts[0] and "补充材料" in prompts[0]
    assert figures == ([[TARGET]] if include_figures else [])
    result = client.get(f"{root}/{DID}").json()["deck"]
    target = next(n for n in result["pages"][0]["nodes"] if n["id"] == TARGET)
    assert "本地模型给出的斜率判据" in target["slots"]["specialCases"]
    assert bool(target.get("figureCrop")) is include_figures
    assert EXTRA in {s["materialId"] for s in result["sources"]}
    assert EXTRA in get_deck_index(store, DID)["source_material_ids"]
    assert client.post(f"{root}/{DID}/expand-branch", json=payload).status_code == 409
    assert len(prompts) == 1


def test_a_damaged_owner_record_cannot_fall_back_to_the_public_catalog(pair):
    from deeptutor.reading.knowledge_sheet import _deck_dir

    store, mid, deck, root, client, _ = pair
    save_deck(store, mid, deck)
    (_deck_dir(store, mid, DID) / "meta.json").write_text("{", encoding="utf-8")
    assert DID not in client.get(root).text
    assert client.get(f"{root}/{DID}").status_code == 403
    assert client.delete(f"{root}/{DID}").status_code == 403
    with pytest.raises(PermissionError):
        save_deck(store, mid, deck)


def test_heartbeat_cannot_overtake_an_enqueued_skeleton(pair, monkeypatch):
    from types import SimpleNamespace

    _, mid, *_ = pair

    class Connected:
        async def is_disconnected(self):
            return False

    async def check():
        published = asyncio.Event()

        async def generate(*args, on_event, **kwargs):
            await on_event("skeleton", {"revision": 1})
            published.set()
            return None, {}, {}, "cancelled"

        async def timeout_before_receiving(item, timeout):
            if not published.is_set():
                item.close()
                await published.wait()
                raise asyncio.TimeoutError()
            return await item

        monkeypatch.setattr(api, "extract_knowledge_sheet_deck", generate)
        monkeypatch.setattr(api, "HEARTBEAT_INTERVAL_SECONDS", 0)
        response = await api.stream_knowledge_sheet_endpoint(
            mid, api.StreamKnowledgeSheetRequest(force_rebuild=True), Connected(), None
        )
        monkeypatch.setattr(api, "asyncio", SimpleNamespace(
            wait_for=timeout_before_receiving, TimeoutError=asyncio.TimeoutError,
            CancelledError=asyncio.CancelledError, to_thread=asyncio.to_thread,
        ))
        chunks = [chunk async for chunk in response.body_iterator]
        assert chunks[0].startswith("event: skeleton")

    asyncio.run(check())


def test_scan_geometry_reuse_respects_user_workspace_revision_and_ocr(pair, monkeypatch, tmp_path):
    from deeptutor.services.workspace import context as workspace

    _, mid, *_ = pair
    path = tmp_path / "scan.pdf"
    path.write_bytes(b"offline page geometry fixture")
    calls = []
    scope = ["first"]
    monkeypatch.setattr(workspace, "current_workspace_id", lambda: scope[0])

    def scan(*args, **kwargs):
        calls.append(1)
        return {
            "is_fullpage_scan": True, "page_size": (10, 10),
            "candidates": [figure_locator.FigureCandidate(1, (0.1, 0.1, 0.7, 0.7), "zero_vlm", 0.6)],
        }

    monkeypatch.setattr(figure_locator, "_extract_track_a_and_a5", scan)
    project = figure_locator._page_geometry
    with _identity("A", tmp_path):
        project(path, mid, 1, 1, "图1")
        project(path, mid, 1, 1, "图1")
        assert len(calls) == 1
        project(path, mid, 1, 1, "图2")
        project(path, mid, 2, 1, "图2")
        scope[0] = "second"
        project(path, mid, 2, 1, "图2")
        assert len(calls) == 4
    with _identity("B", tmp_path):
        project(path, mid, 2, 1, "图2")
        assert len(calls) == 5
