import asyncio
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest

from deeptutor.reading.store import ReadingStore
from deeptutor.services.backup import engine
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.ingest import mount_reading_document, ready_documents
from deeptutor.services.path_service import PathService
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from tests._pdf_fixtures import PdfFixture


@pytest.mark.parametrize("profile", ["full", "compact-learning"])
def test_admin_restore_has_latest_revision_and_physically_shared_sources(
    tmp_path, monkeypatch, profile
):
    home = tmp_path / "source-home"
    live = home / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(live))
    monkeypatch.setenv("DEEPTUTOR_USER_DIR", str(live / "user"))
    monkeypatch.setattr(PathService, "_instance", PathService(live))
    monkeypatch.setattr(engine, "machine_fingerprint", lambda: "test-machine")
    raw = tmp_path / "lesson.pdf"
    with PdfFixture() as pdf:
        pdf.add_page().text((40, 80), "Native optics source.")
        pdf.add_page().text((40, 80), "A glass prism disperses light.")
        pdf.save(raw)
    store = ReadingStore()
    material = store.ingest(raw)
    doc = material.material_id
    hub = DocumentHub.for_reading(store.root)
    assert hub.root == live / "user/doc_hub"
    for name in ["physics", "optics"]:
        kb = live / "knowledge_bases" / name
        kb.mkdir(parents=True)
        asyncio.run(mount_reading_document(store, doc, kb, allowed_doc_ids={doc}))
    hub.revise_page(doc, 2, "A polished prism disperses light.", expected_rev=1)
    view = store.raw_path(doc)
    assert view and os.path.samefile(view, hub.resolve_raw(doc))
    other = DocumentHub(live / "users/classmate/user")
    other.register(raw)
    external = tmp_path / "linked-only.txt"
    external.write_text(
        "A source explicitly linked from outside this installation.", encoding="utf8"
    )
    external_doc = hub.register(external, external=True)
    assert not (hub.root / "blobs" / engine.sha256(external)).exists()

    stage = tmp_path / "captured"
    stage.mkdir()
    engine.freeze_snapshot(live, stage, profile, lambda: None)
    out = tmp_path / "archives"
    args = SimpleNamespace(
        home=str(home), out=str(out), profile=profile, no_secrets=True, snapshot=str(stage)
    )
    assert engine.cmd_export(args) == 0
    archive = next(out.glob("*.zip"))
    manifest = engine.read_manifest(archive)
    assert "data/user/doc_hub/doc_catalog.sqlite3" in {f["path"] for f in manifest["files"]}
    dest = tmp_path / "restored-home"
    assert (
        engine.cmd_restore(
            SimpleNamespace(
                home=str(home), zip=str(archive), into=str(dest), apply=False, force=False
            )
        )
        == 0
    )
    prepared = home / ("data.restore-stage-" + str(uuid4()))
    assert (
        engine.cmd_prepare_restore(
            SimpleNamespace(home=str(home), zip=str(archive), stage=str(prepared))
        )
        == 0
    )
    for restored in (dest / "data", prepared):
        restored_hub = DocumentHub(restored / "user")
        assert (
            restored_hub.read_page(doc, 2)["canonical_text"] == "A polished prism disperses light."
        )
        assert "glass prism" in restored_hub.read_page(doc, 2, rev=1)["canonical_text"]
        blob = restored_hub.resolve_raw(doc)
        assert blob.read_bytes() == raw.read_bytes()
        assert os.path.samefile(blob, restored / view.relative_to(live))
        assert not os.path.samefile(
            blob, DocumentHub(restored / "users/classmate/user").resolve_raw(doc)
        )
        assert restored_hub.resolve_raw(external_doc) == external
        assert not (restored_hub.root / "blobs" / engine.sha256(external)).exists()
        fts = DocumentFtsIndex(restored / hub.reading_dir.relative_to(live) / "doc_fts.sqlite3")
        for name in ["physics", "optics"]:
            kb = restored / "knowledge_bases" / name
            assert os.path.samefile(blob, kb / "raw/lesson.pdf")
            assert ready_documents(kb) == {doc}
            assert restored_hub.collection_ids(name, allowed_doc_ids={doc}) == {doc}
            assert (
                fts.search_chunks("polished", kb_ids=[name], allowed_doc_ids={doc})[0].locator == 2
            )


def test_redacted_export_applies_source_format_to_content_addressed_document(tmp_path, monkeypatch):
    from deeptutor.reading.extract import Extraction

    home = tmp_path / "home"
    raw = tmp_path / "study-settings.json"
    raw.write_text('{"api_key":"synthetic-fixture"}', encoding="utf8")
    hub = DocumentHub(home / "data/user")
    hub.register(
        raw,
        extraction=Extraction(units=("Course configuration",), unit="page", extractor="fixture"),
    )
    monkeypatch.setattr(engine, "machine_fingerprint", lambda: "test-machine")
    out = tmp_path / "archives"
    args = SimpleNamespace(home=str(home), out=str(out), profile="full", no_secrets=True)
    with pytest.raises(engine.BackupValidationError, match="structured source"):
        engine.cmd_export(args)
    assert not list(out.glob("*.zip"))
