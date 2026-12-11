"""Publish new tree-search documents to IR and read historical PageIndex OSS libraries."""

from typing import Any, Dict

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.services.rag.index_versioning import resolve_storage_dir_for_read
from deeptutor.services.rag.kb_paths import resolve_kb_dir

from . import storage


class PageIndexPipeline:
    def __init__(self, kb_base_dir=None, *, provider=storage.OSS_PROVIDER):
        if provider != storage.OSS_PROVIDER:
            raise ValueError("The hosted PageIndex provider has been retired")
        self.provider = provider
        self.kb_base_dir = kb_base_dir or get_runtime_data_root() / "knowledge_bases"

    async def initialize(self, kb_name, file_paths, **kwargs):
        from deeptutor.knowledge.indexing_run import current_run
        from deeptutor.services.doc_hub.ingest import ingest_kb_sources

        return await ingest_kb_sources(
            resolve_kb_dir(self.kb_base_dir, kb_name),
            file_paths,
            replace=True,
            run=current_run(),
            indexed_file_callback=kwargs.get("indexed_file_callback"),
        )

    async def add_documents(self, kb_name, file_paths, **kwargs):
        from deeptutor.knowledge.indexing_run import current_run
        from deeptutor.services.doc_hub.ingest import ingest_kb_sources
        from deeptutor.services.rag.index_probe import requires_legacy_append

        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
        if requires_legacy_append(kb_dir, self.provider):
            raise ValueError(
                "This historical PageIndex collection is read only. Rebuild with all source files before adding documents."
            )
        return await ingest_kb_sources(
            kb_dir,
            file_paths,
            replace=False,
            run=current_run(),
            indexed_file_callback=kwargs.get("indexed_file_callback"),
        )

    async def search(self, query: str, kb_name: str, **_kwargs) -> Dict[str, Any]:
        """Fail closed: PageIndex answering must happen inside an agent loop."""
        message = (
            "PageIndex uses Reasoning as Retrieval. Read this knowledge base with "
            "its PageIndex tools inside an agent loop instead of calling rag search."
        )
        return {
            "query": query,
            "answer": message,
            "content": "",
            "sources": [],
            "provider": self.provider,
            "error_type": "reasoning_as_retrieval_required",
        }

    def document_map(self, kb_name: str) -> dict[str, str]:
        """File name to historical local document ID for the KB's current manifest.

        Used by the chat layer to inject the doc list into the system prompt.
        """
        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
        manifest = storage.read_manifest(
            resolve_storage_dir_for_read(kb_dir, None), provider=self.provider
        )
        return {
            name: str(entry["doc_id"])
            for name, entry in storage.doc_entries(manifest).items()
            if isinstance(entry, dict) and entry.get("doc_id")
        }

    def sdk_client_for_read(self, kb_name):
        from .client import local_reader

        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
        version = resolve_storage_dir_for_read(kb_dir, None)
        if not self.document_map(kb_name) or version is None:
            raise RuntimeError(f"Knowledge base {kb_name!r} has no historical local document index")
        return local_reader(storage.sdk_storage_path(version))
