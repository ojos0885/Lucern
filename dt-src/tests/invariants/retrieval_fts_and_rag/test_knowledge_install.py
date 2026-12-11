"""Verify the published knowledge module owns the code used by the native retrieval core."""

from pathlib import Path

from deeptutor.modules.catalog import module_for_path
from deeptutor.services.rag.doc_fts import DocumentFtsIndex


def test_stock_knowledge_install_owns_shared_ir_and_retrieval_code(tmp_path):
    for path in (
        "deeptutor/services/doc_hub/catalog.py",
        "deeptutor/services/rag/doc_fts.py",
        "deeptutor/services/rag/fts_schema.py",
        "deeptutor/reading/epistemic_guard.py",
        "deeptutor/reading/bilingual_query.py",
        "deeptutor/reading/material_lock.py",
        "deeptutor/reading/extract.py",
    ):
        assert module_for_path(path) == "knowledge", path
    catalog = DocumentFtsIndex(tmp_path / "doc_fts.sqlite3")
    catalog.replace_chunks(
        kb_id="course",
        doc_id="notes",
        revision="1",
        chunks=[("chunk-1", 3, "光合作用 chlorophyll")],
    )
    assert [
        (h.chunk_id, h.locator)
        for h in catalog.search_chunks("chlorophyll", kb_ids={"course"}, allowed_doc_ids={"notes"})
    ] == [("chunk-1", 3)]
    assert not catalog.search_chunks("chlorophyll", kb_ids={"course"}, allowed_doc_ids=set())
