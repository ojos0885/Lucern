"""Prepare a page-only embedding replacement without changing a live index."""

from contextlib import contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import re

from .models import ReadingError, ReadingUpgradeConflict
from .page_snapshots import PageRepairCancelled


def _load(path, fallback):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return fallback


def _stamp(directory):
    return {
        p.name: [p.stat().st_size, p.stat().st_mtime_ns]
        for p in directory.iterdir()
        if p.is_file()
        and p.name
        in {
            "docstore.json",
            "index_store.json",
            "default__vector_store.json",
            "meta.json",
            "vector_slab.json",
        }
    }


@contextmanager
def binding(kb_name):
    from deeptutor.multi_user.knowledge_access import assert_writable
    from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService
    from deeptutor.services.embedding.config import embedding_config_scope
    from deeptutor.services.rag.embedding_binding import binding_status
    from deeptutor.services.rag.embedding_signature import signature_from_embedding_config
    from deeptutor.services.rag.pipelines.native.embedding_adapter import (
        bind_operation_embedding,
        configure_llamaindex_settings,
    )

    resource = assert_writable(kb_name)
    config = KnowledgeBaseConfigService(Path(resource.base_dir) / "kb_config.json").get_kb_config(
        resource.name
    )
    if config.get("rag_provider", "llamaindex") not in ("llamaindex", "native"):
        raise ReadingError("Page index correction currently requires a LlamaIndex knowledge base.")
    status, model = binding_status(config)
    if status not in {"ready", "legacy"}:
        raise ReadingError("The knowledge base embedding model is unavailable or changed.")
    with embedding_config_scope(model) if model is not None else nullcontext():
        adapter = configure_llamaindex_settings()
        if adapter is not None:
            bind_operation_embedding(adapter)
        signature = signature_from_embedding_config()
        if signature is None:
            raise ReadingError("No compatible embedding configuration is available.")
        yield Path(resource.base_dir) / resource.name, signature


def linked_kb(store, material_id):
    from deeptutor.multi_user.knowledge_access import list_visible_knowledge_bases, resolve_for_rag

    from .kb_link import _metadata_hashes, _raw_matches
    from deeptutor.services.rag.index_versioning import resolve_storage_dir_for_read

    manifest = store.manifest(material_id)
    names = []
    seen = set()
    for row in list_visible_knowledge_bases():
        reference = row["id"]
        resource = resolve_for_rag(reference)
        if resource is None:
            continue
        directory = (Path(resource.base_dir) / resource.name).resolve()
        if directory in seen:
            continue
        seen.add(directory)
        hashes = _metadata_hashes(directory)
        matched = any(value.startswith(manifest.source_hash) for value in hashes.values())
        if not matched:
            # A reader upload can rename identical bytes. Initial KB creation
            # also predates file_hashes; use its physical-page source catalog.
            storage = resolve_storage_dir_for_read(directory, None)
            catalog = storage / "source_pages.json" if storage else None
            if catalog is not None and catalog.is_file() and catalog.stat().st_size <= 16 * 1024 * 1024:
                value = _load(catalog, {})
                matched = value.get("schema_version") == 1 and any(
                    isinstance(page, dict)
                    and re.fullmatch(r"[0-9a-f]{64}", str(page.get("source_digest", "")))
                    and page["source_digest"].startswith(manifest.source_hash)
                    for page in value.get("pages", [])
                )
        if not matched:
            digest = _raw_matches(directory, manifest.filename)
            matched = bool(digest) and digest.startswith(manifest.source_hash)
        if matched:
            names.append(reference)
    if len(names) > 1:
        raise ReadingError(
            "This source belongs to multiple knowledge bases. Select a single copy before correcting it."
        )
    return names[0] if names else None


def prepare(store, material_id, task, *, report, cancelled):
    from deeptutor.knowledge.indexing_run import IndexingRun
    from deeptutor.services.file_io import atomic_write_json
    from deeptutor.services.rag.chunk_types import Document
    from deeptutor.services.rag.index_versioning import (
        resolve_storage_dir_for_read,
        resolve_storage_dir_for_rebuild,
        write_version_meta,
    )
    from deeptutor.services.rag.pipelines.native import storage
    from deeptutor.services.workspace.context import current_workspace_id

    from .page_index_activation import GUARD

    name = linked_kb(store, material_id)
    if name is None:
        return {"scope": "reading_only", "reused_vectors": 0, "embedded_nodes": 0}
    with binding(name) as (directory, signature):
        with IndexingRun(
            directory,
            [],
            task_id="page_" + task["id"],
            action="page-correction",
            provider="llamaindex",
        ) as run:

            def check():
                run.check()
                if cancelled():
                    raise PageRepairCancelled("Page repair cancelled")

            check()
            previous = resolve_storage_dir_for_read(directory, signature)
            if previous is None:
                raise ReadingError(
                    "No compatible searchable index exists. Index the textbook first."
                )
            report("loading_index")
            from deeptutor.services.rag.pipelines.native import slab_index

            previous_stamp = _stamp(previous)
            digest = task["source_digest"]
            page = task["locator"] - 1
            if not (previous / slab_index.MARKER).is_file():
                raise ReadingError(
                    "This legacy index format requires re-indexing before page correction."
                )
            data = slab_index.manifest(previous)
            try:
                selected, total = slab_index.page_records(previous, data, digest, task["locator"])
            except ValueError as exc:
                raise ReadingError(str(exc)) from exc
            if not selected:
                raise ReadingError(
                    "This page has no verified indexed location. Re-index the textbook before correcting it."
                )
            keys = {n.metadata.get("document_key") for n in selected}
            if len(keys) != 1 or not next(iter(keys)):
                raise ReadingError(
                    "The indexed page is ambiguous; the current version is unchanged."
                )
            metadata = dict(selected[0].metadata)
            parser_signature = hashlib.sha256((task["id"] + task["text"]).encode()).hexdigest()[:32]
            metadata.update(
                parser_signature=parser_signature,
                parse_engine=task["engine"],
                page_status="searchable" if task["text"].strip() else "needs_ocr",
                reading_revision=task["base_revision"] + 1,
                page_repair_id=task["id"],
            )
            document = Document(
                id_=f"pdf-{digest}-{page}-repair-{task['id']}",
                text=task["text"],
                metadata=metadata,
                excluded_embed_metadata_keys=list(metadata),
                excluded_llm_metadata_keys=["file_path"],
            )
            check()
            report("embedding")
            replacement = document if task["text"].strip() else None
            check()
            target = resolve_storage_dir_for_rebuild(directory, signature, publication_guard=True)
            atomic_write_json(
                target / GUARD,
                {
                    "workspace": current_workspace_id(),
                    "content_id": store._content_id(material_id),
                    "repair_id": task["id"],
                    "revision": task["base_revision"] + 1,
                },
            )
            run.set_candidate_storage(target)
            report("writing_index")
            slab_index.replace_page(
                target,
                data,
                metadata["document_key"],
                task["locator"],
                replacement,
                removed=len(selected),
            )
            embedded_count = data["sources"][metadata["document_key"]]["pages"][
                str(task["locator"])
            ]["count"]
            if replacement:
                atomic_write_json(
                    target / ".page-parent-texts.json", {document.node_id: task["text"]}
                )
            catalog = _load(previous / "source_pages.json", {"schema_version": 1, "pages": []})
            catalog["pages"] = [
                row
                for row in catalog["pages"]
                if not (row.get("source_digest") == digest and row.get("page_index") == page)
            ]
            catalog["pages"].append({k: v for k, v in metadata.items() if k != "file_path"})
            atomic_write_json(target / "source_pages.json", catalog)
            check()
            report("verifying_index")
            storage.verify_persisted_index(target)  # Stored-vector probe; no extra model call.
            check()
            write_version_meta(directory, signature, storage_dir=target)
            # Deliberately not ready until the reading manifest commits.
            assert resolve_storage_dir_for_read(directory, signature) == previous
            run.finish("completed", version=previous.name)
            return {
                "scope": "reading_and_index",
                "kb_name": name,
                "previous": previous.name,
                "candidate": target.name,
                "signature": signature.hash(),
                "reused_vectors": total - len(selected),
                "embedded_nodes": embedded_count,
                "removed_nodes": len(selected),
                "previous_stamp": previous_stamp,
            }


@contextmanager
def activation(task):
    """Keep full rebuilds out of the short CAS + material publication window."""
    receipt = task["index"]
    if receipt["scope"] == "reading_only":
        yield
        return
    from deeptutor.knowledge.indexing_run import IndexingRun
    from deeptutor.services.rag.index_versioning import resolve_storage_dir_for_read

    from .page_index_activation import GUARD

    with binding(receipt["kb_name"]) as (directory, signature):
        with IndexingRun(
            directory, [], task_id="apply_" + task["id"], action="page-apply", provider="llamaindex"
        ) as run:
            active = resolve_storage_dir_for_read(directory, signature)
            if (
                signature.hash() != receipt["signature"]
                or active is None
                or active.name != receipt["previous"]
                or _stamp(active) != receipt["previous_stamp"]
            ):
                raise ReadingUpgradeConflict("The knowledge base changed. Prepare a new candidate.")
            if not re.fullmatch(r"version-[1-9][0-9]*", receipt["candidate"]):
                raise ReadingError("Invalid candidate index")
            guard = _load(directory / receipt["candidate"] / GUARD, {})
            if guard.get("repair_id") != task["id"]:
                raise ReadingError("The candidate index is missing or changed")
            yield
            run.finish("completed", version=receipt["candidate"])
