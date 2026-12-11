import os

import pytest

from deeptutor.reading.extract import Extraction
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub, FederatedDocuments
from deeptutor.services.doc_hub.models import IRBlock


def test_shared_raw_ir_and_sparse_revision(tmp_path):
    raw = tmp_path / "微积分.md"
    raw.write_text("# Lesson\\nLimits", encoding="utf-8")
    hub = DocumentHub(tmp_path / "learner")
    extraction = Extraction(
        units=tuple(f"Native {i}" for i in range(1, 22)),
        unit="page",
        extractor="fixture",
        outline=(OutlineEntry(1, "Limits"),),
    )
    doc = hub.register(raw, extraction=extraction, aliases=["legacy-card-source"])

    def unexpected(*args):
        pytest.fail("A mounted source was parsed again")

    assert doc == hub.register(raw, extractor=unexpected)
    for kb in ("logic", "analysis", "review"):
        assert hub.attach(doc, "kb", kb) == doc
    assert hub.attach("legacy-card-source", "reading", "notes") == doc
    legacy = tmp_path / "raw-view.md"
    hub.link_raw(doc, legacy)
    assert os.path.samefile(legacy, hub.resolve_raw(doc))
    assert len(list((hub.root / "blobs").iterdir())) == 1
    assert hub.page_blocks(doc, 1)[0]["text"] == "Native 1"
    assert len(list(hub.iter_chunks(doc))) == 21
    assert hub.revise_page(doc, 2, "Corrected limit", expected_rev=1) == 2
    assert hub.read_page(doc, 2)["native_safe_text"] == "Native 2"
    assert hub.read_page(doc, 2, rev=1)["canonical_text"] == "Native 2"
    assert hub.extraction(doc).units[1] == "Corrected limit"
    assert len(list(hub.iter_chunks(doc, rev=2))) == 21
    with pytest.raises(ValueError):
        hub.revise_page(doc, 2, "Another correction", expected_rev=1)
    with hub.connect(read_only=True) as db:
        assert db.execute("SELECT COUNT(*) FROM ir_units WHERE rev=2").fetchone()[0] == 1
        assert (
            db.execute("SELECT COUNT(*) FROM ir_outline WHERE parent_id IS NOT NULL").fetchone()[0]
            == 3
        )
    assert FederatedDocuments(hub, ["legacy-card-source"]).read_page(doc, 1)["locator"] == 1
    with pytest.raises(PermissionError):
        FederatedDocuments(hub, []).read_page(doc, 1)
    assert IRBlock.from_geometry(1, "equation", "x", [-1, 10, 120, 90], [100, 100]).bbox_norm == (
        0,
        0.1,
        1,
        0.9,
    )


@pytest.mark.asyncio
async def test_reading_to_three_knowledge_bases_uses_one_parse(tmp_path, monkeypatch):
    from deeptutor.knowledge.staging import stage_source
    from deeptutor.reading.store import ReadingStore
    from deeptutor.services.doc_hub.ingest import ingest_kb_sources, ready_documents
    from deeptutor.services.rag import vector_retrieval

    # This workspace has no bound embedding provider.
    monkeypatch.setattr(vector_retrieval, "_binding", lambda *args, **kwargs: None)
    source = tmp_path / "source.md"
    source.write_text("# Optics\\nA convex lens converges parallel light.", encoding="utf-8")
    store = ReadingStore(tmp_path / "reading")
    material = store.ingest(source)
    hub = DocumentHub.for_reading(store.root)
    for name in ("a", "b", "c"):
        kb = tmp_path / "knowledge_bases" / name
        staged, _ = stage_source(source, kb / "raw" / source.name)
        assert os.path.samefile(staged, hub.resolve_raw(material.material_id))
        assert await ingest_kb_sources(kb, [staged], replace=True)
        assert ready_documents(kb) == {material.material_id}
    with hub.connect(read_only=True) as conn:
        assert conn.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM ir_revisions").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM collection_documents").fetchone()[0] == 4


@pytest.mark.asyncio
async def test_partial_ir_rebuild_keeps_previous_documents_and_completes_valid_sources(tmp_path):
    from hashlib import sha256

    from deeptutor.knowledge.indexing_run import IndexingRun, load_run
    from deeptutor.services.doc_hub.ingest import ingest_kb_sources, ready_documents

    kb = tmp_path / "knowledge_bases" / "math"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    first = raw / "old.txt"
    first.write_text("The lever has two unequal arms.", encoding="utf-8")
    assert await ingest_kb_sources(kb, [first], replace=True)
    second = raw / "new.txt"
    second.write_text("The fulcrum supports the lever.", encoding="utf-8")
    empty = raw / "empty.txt"
    empty.write_bytes(b"")
    async with IndexingRun(kb, [str(empty), str(second)], provider="llamaindex") as run:
        assert await ingest_kb_sources(kb, [empty, second], replace=True, run=run)
        run.finish("partial", version=run.data["usable_version"])
    assert ready_documents(kb) == {sha256(p.read_bytes()).hexdigest()[:16] for p in (first, second)}
    journal = load_run(kb)
    assert journal["documents"]["empty.txt"]["status"] == "failed"
    assert journal["documents"]["new.txt"]["status"] == "completed"
    with pytest.raises(RuntimeError, match="No source could be indexed"):
        await ingest_kb_sources(kb, [empty], replace=True)
    assert len(ready_documents(kb)) == 2
