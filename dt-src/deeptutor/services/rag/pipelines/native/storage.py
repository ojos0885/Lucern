"""Storage operations for the native hybrid RAG pipeline."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import asdict, dataclass
import hashlib, json, shutil, threading, time
from pathlib import Path
from typing import Any, Callable

from deeptutor.services.embedding.validation import validate_embedding_batch
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.rag.chunk_types import BaseNode, Document, NativeSentenceSplitter, QueryBundle, Settings
from deeptutor.services.rag.index_versioning import EmbeddingSignature, resolve_storage_dir_for_read, resolve_storage_dir_for_rebuild
from deeptutor.services.rag.memory_governor import GovernedCache

from . import embedding_adapter, retrievers
from .config import should_show_progress
from .retrievers import DEFAULT_VECTOR_STORE_FILENAME, NativeDocumentStore, NativeVectorIndex


@dataclass(frozen=True)
class AddStoragePlan:
    existing_storage: Path | None
    storage_dir: Path


@dataclass(frozen=True)
class EmbeddingSourceRecord:
    key: str
    path: Path
    source_hash: str


def _is_binary_vector_store_file(storage_dir: Path) -> bool:
    path = Path(storage_dir) / DEFAULT_VECTOR_STORE_FILENAME
    try:
        with open(path, "rb") as handle:
            head = handle.read(1)
    except OSError:
        return False
    return bool(head) and head[:1] != b"{"


def load_index(storage_dir: Path) -> NativeVectorIndex:
    """Load a persisted JSON index without FAISS."""
    storage_path = Path(storage_dir)
    if _is_binary_vector_store_file(storage_path):
        raise RuntimeError("This historical binary vector index is read-only via lexical search.")
    return NativeVectorIndex.from_persist_dir(storage_path, embed_model=embedding_adapter.current_embedding())


def _storage_path_from_version_entry(entry: dict[str, Any]) -> Path | None:
    if storage_path := entry.get("storage_path"):
        return Path(str(storage_path))
    if not (version_path := entry.get("version_path")):
        return None
    path = Path(str(version_path))
    return path / "llamaindex_storage" if str(entry.get("layout") or "") == "nested_legacy" else path


def cleanup_failed_version_dir(storage_dir: Path) -> bool:
    if not storage_dir.is_dir() or not storage_dir.name.startswith("version-"):
        return False
    empty = not any(child for child in storage_dir.iterdir() if child.name != "meta.json")
    if empty and not (storage_dir / "meta.json").exists():
        shutil.rmtree(storage_dir, ignore_errors=True)
        return True
    return False


def _read_embedding_checkpoint(storage_dir: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads((storage_dir / ".embedding-checkpoint.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("schema") != 1
        or payload.get("provider") not in ("llamaindex", "native")
        or payload.get("action") != "rebuild"
        or not isinstance(payload.get("sources"), dict)
    ):
        return None
    return payload


def _is_unpublished_building_dir(storage_dir: Path) -> bool:
    if storage_dir.name.startswith(".") or not storage_dir.name.startswith("version-") or (storage_dir / "meta.json").exists():
        return False
    try:
        building = json.loads((storage_dir / ".building.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(building, dict) and building.get("state") == "building"


def resolve_resumable_rebuild_dir(kb_dir: Path, signature: EmbeddingSignature | None, *, previous_run: dict[str, Any] | None, source_records: dict[str, EmbeddingSourceRecord]) -> Path | None:
    if not previous_run or previous_run.get("provider") not in ("llamaindex", "native"):
        return None
    if previous_run.get("action") != "rebuild" or previous_run.get("state") not in {"interrupted", "failed", "cancelled"} or previous_run.get("usable_version"):
        return None
    if not isinstance(cand_val := previous_run.get("candidate_storage"), str) or not cand_val:
        return None
    candidate = Path(cand_val)
    try:
        candidate.resolve().relative_to(kb_dir.resolve())
    except (OSError, ValueError):
        return None
    if candidate.parent.resolve() != kb_dir.resolve() or not candidate.name.startswith("version-") or (candidate / "meta.json").exists():
        return None
    _recover_candidate_swap(candidate)
    if not _is_unpublished_building_dir(candidate) or (payload := _read_embedding_checkpoint(candidate)) is None:
        return None
    if payload.get("signature") != (signature.hash() if signature is not None else None):
        return None
    sources = payload["sources"]
    if set(sources) != set(source_records):
        return None
    for key, record in source_records.items():
        row = sources.get(key)
        if not isinstance(row, dict) or row.get("source_hash") != record.source_hash:
            return None
    return candidate


def resolve_add_storage_plan(kb_dir: Path, signature: EmbeddingSignature | None) -> AddStoragePlan:
    return AddStoragePlan(existing_storage=resolve_storage_dir_for_read(kb_dir, signature), storage_dir=resolve_storage_dir_for_rebuild(kb_dir, signature, publication_guard=True))


def _group_documents_by_source(documents: list[Any], source_records: dict[str, EmbeddingSourceRecord]) -> dict[str, list[Any]] | None:
    path_to_key = {str(r.path.resolve()): k for k, r in source_records.items()}
    grouped: dict[str, list[Any]] = {}
    for doc in documents:
        md = getattr(doc, "metadata", None)
        if not isinstance(sv := (md.get("file_path") if isinstance(md, dict) else None), str):
            return None
        try:
            key = path_to_key.get(str(Path(sv).resolve()))
        except OSError:
            return None
        if key is None:
            return None
        grouped.setdefault(key, []).append(doc)
    return grouped


def _recover_candidate_swap(candidate: Path) -> None:
    backups = sorted((p for p in candidate.parent.glob(f".{candidate.name}.previous-*") if p.is_dir()), key=lambda p: p.stat().st_mtime_ns)
    if candidate.exists():
        for b in backups:
            shutil.rmtree(b, ignore_errors=True)
        return
    if backups:
        backups[-1].replace(candidate)


def create_resumable_index(documents: list[Any], storage_dir: Path, *, source_records: dict[str, EmbeddingSourceRecord], signature: EmbeddingSignature | None, show_progress: bool | None = None, checkpoint_callback: Callable[[Path, bool], None] | None = None) -> int:
    if show_progress is None:
        show_progress = should_show_progress()
    if (storage_dir / "meta.json").exists():
        raise ValueError(f"Refusing to modify published index: {storage_dir}")
    if (grouped := _group_documents_by_source(documents, source_records)) is None:
        return create_index(documents, storage_dir, show_progress=show_progress)

    from . import slab_index
    from deeptutor.services.rag.source_pages import persist_page_catalog

    data = slab_index.manifest(storage_dir) if (storage_dir / slab_index.MARKER).is_file() else slab_index.new_manifest(signature)
    checkpoint = _read_embedding_checkpoint(storage_dir) or {}
    sources = checkpoint.get("sources", {}) if checkpoint.get("signature") == (signature.hash() if signature else None) else {}
    for key, group in grouped.items():
        row = sources.get(key, {})
        doc_key = slab_index.document_key(group[0], storage_dir)
        if row.get("completed") and row.get("source_hash") == source_records[key].source_hash and doc_key in data["sources"]:
            if checkpoint_callback:
                checkpoint_callback(source_records[key].path, True)
            continue
        slab_index.ingest(storage_dir, group, data=data, signature=signature, show_progress=show_progress)
        persist_page_catalog(group, storage_dir)
        sources[key] = {"path": str(source_records[key].path), "source_hash": source_records[key].source_hash, "completed": True}
        snapshot = {k: sources.get(k, {"path": str(v.path), "source_hash": v.source_hash, "completed": False}) for k, v in source_records.items()}
        atomic_write_json(storage_dir / ".embedding-checkpoint.json", {"schema": 1, "provider": "native", "action": "rebuild", "signature": signature.hash() if signature else None, "sources": snapshot})
        if checkpoint_callback:
            checkpoint_callback(source_records[key].path, False)
    return len(documents)


def create_index(documents: list[Any], storage_dir: Path, *, show_progress: bool | None = None) -> int:
    from deeptutor.services.rag.source_pages import persist_page_catalog
    from . import slab_index

    slab_index.ingest(storage_dir, documents, show_progress=show_progress)
    persist_page_catalog(documents, storage_dir)
    return len(documents)


def insert_documents(existing_storage: Path, storage_dir: Path, documents: list[Any]) -> int:
    from deeptutor.services.rag.source_pages import persist_page_catalog
    from . import slab_index

    if (existing_storage / slab_index.MARKER).is_file():
        if existing_storage != storage_dir and (existing_storage / "source_pages.json").is_file():
            shutil.copy2(existing_storage / "source_pages.json", storage_dir / "source_pages.json")
        slab_index.ingest(storage_dir, documents, data=slab_index.manifest(existing_storage))
        persist_page_catalog(documents, storage_dir)
        return len(documents)
    index = load_index(existing_storage)
    _validate_persisted_embeddings(index, existing_storage)
    if hasattr(index, "insert_nodes"):
        index.insert_nodes(slab_index.documents_to_nodes(documents, show_progress=should_show_progress()))
        count = len(documents)
    else:
        for document in documents:
            index.insert(document)
        count = len(documents)
    index.storage_context.persist(persist_dir=str(storage_dir))
    retrievers.persist_bm25_retriever(index, storage_dir, top_k=20)
    if existing_storage != storage_dir and (existing_storage / "source_pages.json").is_file():
        shutil.copy2(existing_storage / "source_pages.json", storage_dir / "source_pages.json")
    persist_page_catalog(documents, storage_dir)
    return count


def _persisted_vector_fault(exc: ValueError) -> str:
    _, _, tail = str(exc).partition("): ")
    return tail.split(". ", 1)[0].rstrip(".") or "unusable embedding data"


def _validate_embedding_dict(embedding_dict: Any, *, label: str) -> None:
    if not isinstance(embedding_dict, dict) or not embedding_dict:
        return
    try:
        validate_embedding_batch(list(embedding_dict.values()), expected_count=len(embedding_dict), binding="native", model=f"persisted-index:{label}")
    except ValueError as exc:
        raise ValueError(f"stored vector in {label} failed validation: {_persisted_vector_fault(exc)}") from exc


def _iter_index_embedding_dicts(index: Any):
    seen: set[int] = set()

    def _yield_store(label: str, vector_store: Any):
        if vector_store is None or id(vector_store) in seen:
            return
        seen.add(id(vector_store))
        emb = getattr(getattr(vector_store, "data", None), "embedding_dict", None)
        if isinstance(emb, dict):
            yield label, emb

    yield from _yield_store("default", getattr(index, "vector_store", None))
    if isinstance(stores := getattr(getattr(index, "storage_context", None), "vector_stores", None), dict):
        for ns, vs in stores.items():
            yield from _yield_store(str(ns), vs)


def _embedding_dict_from_payload(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return None
    if isinstance(payload.get("embedding_dict"), dict):
        return payload["embedding_dict"]
    data = payload.get("data")
    return data["embedding_dict"] if isinstance(data, dict) and isinstance(data.get("embedding_dict"), dict) else None


def _iter_file_embedding_dicts(storage_dir: Path):
    for path in sorted(storage_dir.glob("*vector_store.json")):
        try:
            with open(path, "rb") as probe:
                if probe.read(1)[:1] != b"{":
                    continue
            with open(path, encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            continue
        if isinstance(emb := _embedding_dict_from_payload(payload), dict):
            yield path.name, emb


def _validate_persisted_embeddings(index: Any, storage_dir: Path | None = None) -> None:
    try:
        mem_dicts = list(_iter_index_embedding_dicts(index)) if index is not None else []
        for label, emb in mem_dicts:
            _validate_embedding_dict(emb, label=label)
        if storage_dir is not None and (index is None or not any(emb for _, emb in mem_dicts)):
            for label, emb in _iter_file_embedding_dicts(storage_dir):
                _validate_embedding_dict(emb, label=label)
    except ValueError as exc:
        raise ValueError(
            "RAG index contains invalid embedding vectors. Rebuild it with the knowledge base's 'Re-index' action "
            "(Index versions → Re-index) using the current embedding provider/model; re-uploading documents reuses "
            f"the damaged store and cannot repair it. Details: {exc}"
        ) from exc


def validate_storage_embeddings(storage_dir: Path) -> None:
    _validate_persisted_embeddings(None, storage_dir)


@dataclass
class _CachedIndex:
    index: Any
    last_used: float


_INDEX_CACHE_LOCK = threading.RLock()
_INDEX_CACHE = GovernedCache(capacity=4, ttl=900, location=lambda key: key[0], lock=_INDEX_CACHE_LOCK)
_INDEX_PENDING: dict[tuple, Future] = {}
_INDEX_CACHE_EPOCH = 0
_INDEX_CACHE_MAXSIZE = 4
_INDEX_CACHE_IDLE_SECONDS = 900


def _prune_index_cache_locked(now: float) -> None:
    for key in [k for k, e in _INDEX_CACHE.items() if now - e.last_used >= _INDEX_CACHE_IDLE_SECONDS]:
        _INDEX_CACHE.pop(key, None)


def _freshness_token(storage_dir: Path) -> tuple[int, ...]:
    token: list[int] = []
    for name in ("docstore.json", DEFAULT_VECTOR_STORE_FILENAME):
        try:
            token.append((storage_dir / name).stat().st_mtime_ns)
        except OSError:
            token.append(0)
    return tuple(token)


def _load_validated_index(storage_dir: Path) -> Any:
    index = load_index(storage_dir)
    _validate_persisted_embeddings(index, storage_dir)
    return index


def _cached_index(storage_dir: Path) -> Any:
    from deeptutor.services.embedding.config import scoped_embedding_config

    key = (str(storage_dir.resolve()), _freshness_token(storage_dir))
    if (config := scoped_embedding_config()) is not None:
        key = (*key, hashlib.sha256(json.dumps(asdict(config), sort_keys=True).encode()).hexdigest())
    now = time.monotonic()
    with _INDEX_CACHE_LOCK:
        _prune_index_cache_locked(now)
        if (entry := _INDEX_CACHE.get(key)) is not None:
            entry.last_used = now
            _INDEX_CACHE.move_to_end(key)
            return entry.index
        epoch = (_INDEX_CACHE_EPOCH, _INDEX_CACHE.generation)
        pending_key = (epoch, key)
        pending = _INDEX_PENDING.get(pending_key)
        creator = pending is None
        if creator:
            pending = _INDEX_PENDING[pending_key] = Future()
    if not creator:
        return pending.result()
    try:
        index = _load_validated_index(storage_dir)
    except BaseException as exc:
        with _INDEX_CACHE_LOCK:
            _INDEX_PENDING.pop(pending_key, None)
        pending.set_exception(exc)
        raise
    with _INDEX_CACHE_LOCK:
        if epoch == (_INDEX_CACHE_EPOCH, _INDEX_CACHE.generation) and _freshness_token(storage_dir) == key[1]:
            for stale in [e for e in _INDEX_CACHE if e[0] == key[0] and e[2:] == key[2:]]:
                _INDEX_CACHE.pop(stale, None)
            _INDEX_CACHE[key] = _CachedIndex(index=index, last_used=time.monotonic())
            _INDEX_CACHE.move_to_end(key)
            while len(_INDEX_CACHE) > _INDEX_CACHE_MAXSIZE:
                _INDEX_CACHE.popitem(last=False)
        _INDEX_PENDING.pop(pending_key, None)
    pending.set_result(index)
    return index


def clear_index_cache() -> None:
    global _INDEX_CACHE_EPOCH
    with _INDEX_CACHE_LOCK:
        _INDEX_CACHE.clear()
        _INDEX_CACHE_EPOCH += 1
    retrievers.clear_scoped_cache()


def prune_index_cache() -> int:
    with _INDEX_CACHE_LOCK:
        before = len(_INDEX_CACHE)
        _prune_index_cache_locked(time.monotonic())
        dropped = before - len(_INDEX_CACHE)
    return dropped + retrievers.prune_scoped_cache()


LEXICAL_ONLY_MARKER = "lexical_only.json"
LEXICAL_FALLBACK_SIGNATURE = EmbeddingSignature(binding="lexical_local", model="bm25-lexical", dimension=0, base_url="local://lexical", api_version="")


def is_lexical_only_storage(storage_dir: Path) -> bool: return (Path(storage_dir) / LEXICAL_ONLY_MARKER).is_file()


def uses_lexical_reader(storage_dir: Path) -> bool:
    path = Path(storage_dir)
    return is_lexical_only_storage(path) or ((path / "docstore.json").is_file() and _is_binary_vector_store_file(path))


def create_lexical_only_index(documents: list[Any], storage_dir: Path, *, existing_storage: Path | None = None, show_progress: bool | None = None) -> int:
    from deeptutor.services.rag.source_pages import persist_page_catalog

    target = Path(storage_dir)
    target.mkdir(parents=True, exist_ok=True)
    if show_progress is None:
        show_progress = should_show_progress()
    docstore = (
        NativeDocumentStore.from_persist_dir(str(existing_storage))
        if existing_storage is not None and (Path(existing_storage) / "docstore.json").is_file()
        else NativeDocumentStore()
    )
    splitter = NativeSentenceSplitter(chunk_size=Settings.chunk_size, chunk_overlap=Settings.chunk_overlap)
    text_docs = [doc for doc in documents if isinstance(doc, Document)]
    prebuilt = [doc for doc in documents if isinstance(doc, BaseNode) and not isinstance(doc, Document)]
    nodes: list[Any] = list(splitter.get_nodes_from_documents(text_docs, show_progress=show_progress)) if text_docs else []
    nodes.extend(prebuilt)
    if nodes:
        docstore.add_documents(nodes)
    docstore.persist(persist_path=str(target / "docstore.json"))
    if existing_storage is not None and Path(existing_storage) != target and (Path(existing_storage) / "source_pages.json").is_file():
        shutil.copy2(Path(existing_storage) / "source_pages.json", target / "source_pages.json")
    persist_page_catalog(documents, target)
    atomic_write_json(target / LEXICAL_ONLY_MARKER, {"mode": "lexical_bm25", "node_count": len(docstore.docs)})
    return len(documents)


def _restore_lexical_pdf_locator(node: Any) -> None:
    from .source_context import physical_page

    meta = node.metadata
    if physical_page(meta) is not None or meta.get("content_type") == "source_visual":
        return
    if (parent := node.source_node) is None or physical_page(parent.metadata) is None:
        return
    origin = parent.metadata
    if parent.node_id != f"pdf-{origin['source_digest']}-{origin['page_index']}":
        return
    fields = ("document_key", "source_digest", "source_schema_version", "page_index", "page_count", "page_label", "page_status", "file_name", "file_path", "parser_signature", "page_source")
    if any(k in origin and k in meta and meta[k] != origin[k] for k in fields):
        return
    meta.update({k: origin[k] for k in fields if k in origin})


def retrieve_lexical_only_nodes(storage_dir: Path, query: str, *, top_k: int = 5, document_keys: list[str] | None = None, page_window: tuple[int, int] | None = None) -> list[Any]:
    from .rerank import lexical_hit_supports_query
    from .retrievers import open_node_retriever
    from .source_context import physical_page

    if document_keys is not None and not document_keys:
        return []
    limit = max(1, int(top_k))
    retriever, _ = open_node_retriever(storage_dir, top_k=max(32, limit * 3))
    hits = retriever.retrieve_scoped(query, document_keys=document_keys, page_window=page_window)
    supported = [h for h in hits if (h.score or 0) > 0 and lexical_hit_supports_query(query, h)]
    located = {(h.node.metadata.get("document_key"), h.node.metadata.get("source_digest")) for h in supported if physical_page(h.node.metadata) is not None}
    return [h for h in supported if h.node.metadata.get("page_status") != "unlocated" or (h.node.metadata.get("document_key"), h.node.metadata.get("source_digest")) not in located][:limit]


def retrieve_nodes(storage_dir: Path, query: str, *, top_k: int = 5, document_keys: list[str] | None = None, raw_root: Path | None = None, page_window: tuple[int, int] | None = None, evidence_context: tuple[Path, Path] | None = None) -> list[Any]:
    from . import slab_index

    if (Path(storage_dir) / slab_index.MARKER).is_file():
        return slab_index.retrieve(Path(storage_dir), query, top_k=top_k, document_keys=document_keys, page_window=page_window)
    if uses_lexical_reader(Path(storage_dir)):
        return retrieve_lexical_only_nodes(Path(storage_dir), query, top_k=top_k, document_keys=document_keys, page_window=page_window)
    index = _cached_index(Path(storage_dir))
    options: dict[str, Any] = {"evidence_context": evidence_context} if evidence_context is not None else {}
    if document_keys is None and page_window is None:
        hits = retrievers.retrieve_nodes(index, Path(storage_dir), query, top_k=top_k, **options)
    else:
        if page_window is not None:
            options["page_window"] = page_window
        if raw_root is not None:
            options["raw_root"] = raw_root
        elif evidence_context is not None:
            options["raw_root"] = evidence_context[0] / "raw"
        if evidence_context is not None:
            options["storage_dir"] = Path(storage_dir)
        hits = retrievers.retrieve_scoped_nodes(index, query, document_keys, top_k=top_k, **options)
    if evidence_context is not None and any(getattr(getattr(h, "node", None), "metadata", {}).get("parser_signature") for h in hits):
        from .evidence_runtime import evidence_selector
        try:
            selector = evidence_selector(index, storage_dir, evidence_context, hits)
        except (OSError, ValueError, KeyError, TypeError):
            return hits
        return selector.restore_page_tables(hits)
    return hits


def delete_kb_dir(kb_dir: Path) -> bool:
    from deeptutor.services.rag.memory_governor import governor

    if kb_dir.exists():
        governor.invalidate(directory=kb_dir)
        shutil.rmtree(kb_dir)
        return True
    return False


def verify_persisted_index(storage_dir: Path) -> None:
    from . import slab_index

    if (Path(storage_dir) / slab_index.MARKER).is_file():
        slab_index.verify(Path(storage_dir))
        return
    if uses_lexical_reader(Path(storage_dir)):
        if not NativeDocumentStore.from_persist_dir(str(storage_dir)).docs:
            raise ValueError("Persisted lexical index contains no retrievable nodes.")
        return
    index = load_index(storage_dir)
    _validate_persisted_embeddings(index, storage_dir)
    if not index.docstore.docs:
        raise ValueError("Persisted index contains no retrievable nodes.")
    if not getattr(index, "index_struct", None):
        raise ValueError("Persisted index has no index structure.")
    vectors = [values for _, values in _iter_index_embedding_dicts(index) if values]
    if not vectors:
        raise ValueError("Persisted index contains no embedding vectors.")
    if not index.as_retriever(similarity_top_k=1).retrieve(QueryBundle(query_str="", embedding=next(iter(vectors[0].values())))):
        raise ValueError("Persisted index failed a retrieval probe with a stored vector.")
