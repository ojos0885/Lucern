"""Withdraw a knowledge-base attachment while retaining the owner's document."""

from hashlib import file_digest
from pathlib import Path

from deeptutor.reading.material_lock import material_lock
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.ingest import ready_documents
from deeptutor.services.file_io import atomic_write_json


def detach_native_documents(kb_dir, source=None):
    kb_dir = Path(kb_dir)
    hub = DocumentHub.for_kb(kb_dir)
    if not hub.db_path.is_file():
        return set()
    with material_lock(kb_dir, "doc-ir-publish"):
        docs = hub.collection_ids(kb_dir.name)
        if source is not None:
            source = Path(source).resolve()
            if not source.is_relative_to((kb_dir / "raw").resolve()) or not source.is_file():
                return set()
            with source.open("rb") as stream:
                docs &= {file_digest(stream, "sha256").hexdigest()[:16]}
        if not docs:
            return set()
        receipt = kb_dir / "doc-ir-index.json"
        if receipt.is_file():
            remaining = ready_documents(kb_dir) - docs
            atomic_write_json(
                receipt,
                {"schema": "lucern.doc-ir.v1", "ready": True, "documents": sorted(remaining)},
            )
        for doc in docs:
            hub.detach_kb(doc, kb_dir.name, allowed_doc_ids=docs)
        return docs
