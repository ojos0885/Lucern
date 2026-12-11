"""Reading captures must remain discoverable from every included material."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import question_notebook
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.knowledge_capture import send_workspace_to_notebook
from deeptutor.reading.store import ReadingStore
from deeptutor.services.notebook.service import NotebookManager
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.fixture
def sources(tmp_path, monkeypatch):
    reading = ReadingStore(tmp_path / "reading")
    catalog = ReadingCatalogStore(reading.root)
    material_ids = [letter * 16 for letter in "abc"]
    for index, material_id in enumerate(material_ids):
        manifest = reading.ingest_units(
            material_id,
            filename=f"book-{index}.md",
            title=f"Book {index}",
            units=[f"Evidence for book {index}. " * 40],
        )
        catalog.register_manifest(manifest)
    workspace = catalog.create_workspace("Reading sources", material_ids)
    manager = NotebookManager(base_dir=str(tmp_path / "notebooks"))
    notebook = manager.create_notebook("Notes")
    store = SQLiteSessionStore(tmp_path / "session.db")

    async def seed():
        await store.ensure_notebook_session("lesson", "Lesson")
        await store.upsert_notebook_entries(
            "lesson",
            [
                {"question_id": f"q{index}", "question": "What follows?",
                 "source": "immersive_reading", "material_id": material_id, "section_id": "1"}
                for index, material_id in enumerate(material_ids)
            ],
        )
        return [await store.find_notebook_entry("lesson", f"q{index}") for index in range(3)]

    entries = asyncio.run(seed())
    monkeypatch.setattr(question_notebook, "get_sqlite_session_store", lambda: store)
    monkeypatch.setattr("deeptutor.reading.ReadingStore", lambda: reading)
    monkeypatch.setattr("deeptutor.reading.ReadingCatalogStore", lambda: catalog)
    monkeypatch.setattr("deeptutor.services.notebook.get_notebook_manager", lambda: manager)
    app = FastAPI()
    app.include_router(question_notebook.router, prefix="/api/question-notebook")
    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client, reading=reading, catalog=catalog, workspace=workspace,
            manager=manager, notebook=notebook, material_ids=material_ids, entries=entries,
        )


def _links(sources, entries=None):
    response = sources.client.post(
        "/api/question-notebook/entries/links",
        json={"entry_ids": [entry["id"] for entry in (entries or sources.entries)]},
    )
    assert response.status_code == 200
    return response.json()["items"]


def test_actual_reading_capture_links_all_selected_materials_only(sources):
    captured = send_workspace_to_notebook(
        sources.workspace.workspace_id,
        [sources.notebook["id"]],
        material_ids=sources.material_ids[:2],
        title="Two-book synthesis",
        summary="Evidence from both selected books.",
        catalog=sources.catalog,
        reading_store=sources.reading,
        notebook_manager=sources.manager,
    )
    assert captured["record"]["metadata"]["reading_material_ids"] == sources.material_ids[:2]
    items = _links(sources)
    for item in items[:2]:
        assert item["material"]["status"] == "ok"
        assert item["notes"] == [{
            "kind": "notebook_record", "id": captured["record"]["id"],
            "title": "Two-book synthesis", "excerpt": "Evidence from both selected books.",
            "locator": None, "notebook_id": sources.notebook["id"],
        }]
    # Being in the same reading workspace does not establish a material source.
    assert items[2]["notes"] == []


@pytest.mark.parametrize("metadata", [
    {"session_id": "lesson"},
    {"material_id": "a" * 16},
    {"session_ids": ["other", "lesson"]},
    {"material_ids": ["b" * 16, "a" * 16]},
    {"reading_material_ids": [None, {"id": "other"}, "a" * 16]},
    {"session_id": "lesson", "reading_material_ids": ["a" * 16, "a" * 16]},
])
def test_source_metadata_singular_plural_and_duplicate_matches(sources, metadata):
    record = sources.manager.add_record(
        [sources.notebook["id"]], "reading", "Saved source", "Question", "Note",
        metadata=metadata,
    )["record"]
    notes = _links(sources, sources.entries[:1])[0]["notes"]
    assert [(note["id"], note["notebook_id"]) for note in notes] == [
        (record["id"], sources.notebook["id"])
    ]


@pytest.mark.parametrize("metadata", [
    None, [], "lesson", 7,
    {"session_ids": "lesson", "material_ids": "a" * 16, "reading_material_ids": "a" * 16},
    {"session_ids": {"lesson": True}, "reading_material_ids": {"a" * 16: True}},
    {"session_ids": [["lesson"]], "material_ids": [{"id": "a" * 16}]},
    {"session_id": ["lesson"], "material_id": {"id": "a" * 16}},
    {"reading_material_ids": ["prefix-" + "a" * 16, "a" * 17]},
    {"reading_workspace_id": "same-workspace-only"},
])
def test_malformed_or_unrelated_metadata_does_not_match_or_hide_later_record(
    sources, monkeypatch, metadata
):
    manager = SimpleNamespace(
        list_notebooks=lambda: [{"id": "notes"}],
        get_notebook=lambda _id: {"records": [
            None, "malformed-record",
            {"id": "wrong", "metadata": metadata},
            {"id": "valid", "metadata": {"material_id": "a" * 16}},
        ]},
    )
    monkeypatch.setattr("deeptutor.services.notebook.get_notebook_manager", lambda: manager)
    notes = _links(sources, sources.entries[:1])[0]["notes"]
    assert [note["id"] for note in notes] == ["valid"]


def test_empty_source_ids_do_not_match_empty_metadata(sources, monkeypatch):
    class EmptyOriginStore:
        async def get_notebook_entry(self, entry_id):
            return {"id": entry_id, "session_id": "", "material_id": ""}

    monkeypatch.setattr(question_notebook, "get_sqlite_session_store", EmptyOriginStore)
    sources.manager.add_record(
        [sources.notebook["id"]], "reading", "Unrelated", "Question", "Note",
        metadata={"session_id": "", "material_id": "", "session_ids": [""],
                  "material_ids": [""], "reading_material_ids": [""]},
    )
    assert _links(sources, sources.entries[:1])[0]["notes"] == []
