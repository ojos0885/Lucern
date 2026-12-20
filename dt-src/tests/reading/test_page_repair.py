from contextlib import contextmanager
from dataclasses import replace
from functools import partial
import inspect
import json
from pathlib import Path

import pytest

from deeptutor.reading import page_index, page_snapshots
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.page_repair import PageRepairService, render_page
from tests._pdf_fixtures import read_pdf
from tests.reading.test_page_snapshots import make_book


@pytest.fixture
def book(tmp_path):
    return make_book(tmp_path)


@pytest.fixture
def service(book, monkeypatch):
    monkeypatch.setattr(page_index, "linked_kb", lambda *_: None)
    return PageRepairService(book[0])


def test_candidate_is_durable_deduplicated_and_requires_explicit_apply(book, service):
    store, mid = book
    args = dict(
        locator=1, base_revision=1, engine="manual", text="The corrected probability statement."
    )
    task = service.create(mid, **args)
    assert service.create(mid, **args)["id"] == task["id"]
    with pytest.raises(ReadingUpgradeConflict):
        service.apply(mid, task["id"])
    service.run(mid, task["id"])
    ready = PageRepairService(store).get(mid, task["id"])
    assert ready["state"] == "ready" and ready["index"]["scope"] == "reading_only"
    assert store.manifest(mid).revision == 1
    assert ready["before_text"] != ready["text"]
    applied = service.apply(mid, task["id"])
    assert applied["state"] == "applied" and applied["applied_revision"] == 2
    assert service.apply(mid, task["id"])["applied_revision"] == 2
    with pytest.raises(ReadingUpgradeConflict):
        service.cancel(mid, task["id"])
    rollback = service.create(mid, locator=1, base_revision=2, engine="restore", source_revision=1)
    service.run(mid, rollback["id"])
    service.apply(mid, rollback["id"])
    assert store.unit_text(mid, 1) == ready["before_text"]
    assert store.manifest(mid).revision == 3
    assert service.apply(mid, task["id"])["applied_revision"] == 2
    # Recover a crash after manifest publication even after a newer correction.
    stale = service._read(mid, task["id"])
    stale.update(state="ready")
    stale.pop("applied_revision")
    service._write(mid, stale)
    assert PageRepairService(store).get(mid, task["id"])["applied_revision"] == 2
    assert store.manifest(mid).revision == 3


def test_annotation_api_preserves_reanchor_status():
    from deeptutor.api.routers.reading import _annotation_info
    from deeptutor.reading.models import Annotation

    for resolution in ("resolved", "ambiguous", "unresolved"):
        note = Annotation.from_dict({"annotation_id": "note", "resolution": resolution})
        assert _annotation_info(note).model_dump()["resolution"] == resolution


def test_late_worker_cannot_publish_cancelled_candidate(book, service, monkeypatch):
    _, mid = book
    task = service.create(mid, locator=1, base_revision=1, engine="native")

    def slow(*args, **kwargs):
        service.cancel(mid, task["id"])
        return {"scope": "reading_only"}

    monkeypatch.setattr(page_index, "prepare", slow)
    service.run(mid, task["id"])
    assert service.get(mid, task["id"])["state"] == "cancelled"
    with pytest.raises(ReadingUpgradeConflict):
        service.apply(mid, task["id"])
    assert book[0].manifest(mid).revision == 1


def test_interrupted_job_needs_explicit_resume_and_source_revision_check(book, service):
    store, mid = book
    task = service.create(mid, locator=1, base_revision=1)
    row = service._read(mid, task["id"])
    row["process_started_at"] = 0
    service._write(mid, row)
    assert service.get(mid, task["id"])["state"] == "interrupted"
    assert service.create(mid, locator=1, base_revision=1)["state"] == "interrupted"
    service.resume(mid, task["id"])
    service.run(mid, task["id"])
    assert service.get(mid, task["id"])["state"] == "ready"


def test_render_rotation_crop_is_derived_and_never_changes_original(book, service):
    store, mid = book
    raw = store.raw_path(mid).read_bytes()
    image = render_page(store, mid, 1, {"rotation": 90, "crop": [0.05, 0.02, 0.9, 0.8]})
    assert image.startswith(b"\x89PNG")
    assert store.raw_path(mid).read_bytes() == raw
    for crop in ([0, 0, 0, 1], [-1, 0, 1, 1], [0, 0, float("nan"), 1]):
        with pytest.raises(ReadingError):
            service.create(mid, locator=1, base_revision=1, view={"crop": crop})


def test_configured_parser_receives_one_derived_page(book, service, monkeypatch):
    from types import SimpleNamespace

    from deeptutor.services.parsing import service as parsing

    def parse(source):
        with read_pdf(source) as doc:
            assert len(doc.pages) == 1 and doc.pages[0].rotation == 90
            assert doc.pages[0].cropbox.width < 595
        return SimpleNamespace(markdown="Reviewed parser formula $P(A)=0.5$.")

    monkeypatch.setattr(parsing, "get_parse_service", lambda: SimpleNamespace(parse=parse))
    _, mid = book
    task = service.create(
        mid,
        locator=1,
        base_revision=1,
        engine="configured",
        view={"rotation": 90, "crop": [0.1, 0.1, 0.9, 0.9]},
    )
    service.run(mid, task["id"])
    ready = service.get(mid, task["id"])
    assert ready["state"] == "ready", ready
    assert ready["text"].endswith("$P(A)=0.5$.")


def test_index_reembeds_one_page_and_activates_with_manifest(book, monkeypatch, tmp_path):
    from deeptutor.reading import page_index_activation
    from deeptutor.reading.page_repair import _digest
    from deeptutor.services.rag.chunk_types import Document, MockEmbedding, Settings
    from deeptutor.services.rag.index_versioning import (
        EmbeddingSignature,
        resolve_storage_dir_for_read,
        write_version_meta,
    )
    from deeptutor.services.rag.pipelines.native import (
        evidence_runtime,
        slab_index,
        storage,
    )

    store, mid = book
    signature = EmbeddingSignature("test", "counted", 8, "", "")
    directory = tmp_path / "kb"
    previous = directory / "version-1"
    previous.mkdir(parents=True)
    old = Settings._embed_model
    old_geometry = Settings.chunk_size, Settings.chunk_overlap
    model = MockEmbedding(embed_dim=8)
    Settings.embed_model = model
    Settings.chunk_size, Settings.chunk_overlap = 512, 32
    calls = []
    original = MockEmbedding.get_text_embedding_batch

    def counted(self, texts, *args, **kwargs):
        calls.extend(texts)
        return original(self, texts, *args, **kwargs)

    monkeypatch.setattr(MockEmbedding, "get_text_embedding_batch", counted)
    digest = _digest(store.raw_path(mid))
    documents = []
    for page in (1, 2, 3):
        meta = dict(
            document_key="book.pdf",
            file_path=str(store.raw_path(mid)),
            file_name="book.pdf",
            source_digest=digest,
            page_index=page - 1,
            page=page,
            page_count=3,
            source_schema_version=1,
            parser_signature="1" * 16,
            page_status="searchable",
        )
        documents.append(
            Document(
                id_=f"p{page}",
                text=store.unit_text(mid, page) or "Blank placeholder",
                metadata=meta,
                excluded_embed_metadata_keys=list(meta),
            )
        )

    @contextmanager
    def bind(_):
        yield directory, signature

    monkeypatch.setattr(page_index, "binding", bind)
    monkeypatch.setattr(page_index, "linked_kb", lambda *_: "kb")
    monkeypatch.setattr(page_index_activation, "_reading_store", lambda: store)
    try:
        storage.create_index(documents, previous, show_progress=False)
        write_version_meta(directory, signature, previous)
        import hashlib

        old_binary = previous / slab_index.MARKER
        original_digest = hashlib.sha256(old_binary.read_bytes()).hexdigest()
        calls.clear()
        service = PageRepairService(store)
        task = service.create(
            mid,
            locator=1,
            base_revision=1,
            engine="manual",
            text="A corrected formula with complete conditions.",
        )
        service.run(mid, task["id"])
        ready = service.get(mid, task["id"])
        assert ready["state"] == "ready", ready
        assert len(calls) == ready["index"]["embedded_nodes"] == 1
        assert ready["index"]["reused_vectors"] == 2
        assert resolve_storage_dir_for_read(directory, signature) == previous
        service.apply(mid, task["id"])
        active = resolve_storage_dir_for_read(directory, signature)
        assert active.name == ready["index"]["candidate"]
        assert hashlib.sha256(old_binary.read_bytes()).hexdigest() == original_digest
        published = slab_index.manifest(active)
        assert "namespace" in published["sources"]["book.pdf"]["base"]
        current_nodes = [
            node
            for page in (1, 2, 3)
            for node in slab_index.page_records(active, published, digest, page)[0]
        ]
        assert len(current_nodes) == 3
        parents = json.loads((active / ".page-parent-texts.json").read_bytes())
        catalog, _ = evidence_runtime.source_catalog(
            current_nodes, directory, tmp_path / "cache", corrected_parents=parents
        )
        corrected = [p for p in catalog._by_node.values() if p.metadata["page_index"] == 0]
        assert corrected and all(
            p.parent_text_verified and p.text == ready["text"] for p in corrected
        )
        assert len(calls) == 1
    finally:
        Settings._embed_model = old
        Settings.chunk_size, Settings.chunk_overlap = old_geometry


@pytest.mark.asyncio
async def test_new_routes_and_archives_enforce_material_access(monkeypatch):
    from fastapi import BackgroundTasks, HTTPException

    from deeptutor.api.routers import reading

    def denied(*_):
        raise PermissionError("not assigned")

    monkeypatch.setattr(reading, "assert_learning_material", denied)
    monkeypatch.setattr(reading, "assert_learning_material_mutation", denied)
    for request in [
        partial(reading.page_image, "abcdef0123456789", 1),
        partial(reading.page_repairs, "abcdef0123456789", 1),
        partial(reading.list_material_revisions, "abcdef0123456789"),
        partial(
            reading.create_page_repair,
            "abcdef0123456789",
            reading.PageRepairRequest(locator=1, base_revision=1),
            BackgroundTasks(),
        ),
        partial(reading.apply_page_repair, "abcdef0123456789", "1" * 32),
    ]:
        with pytest.raises(HTTPException) as exc:
            result = request()
            if inspect.isawaitable(result):
                await result
        assert exc.value.status_code == 403
