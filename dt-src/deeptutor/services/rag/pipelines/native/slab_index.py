"""Version manifests for immutable per-source slabs, ingestion chunking, and FTS chunks."""

from collections import OrderedDict, defaultdict
from contextlib import ExitStack
from contextvars import copy_context
import copy
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any
import uuid

from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.rag.chunk_types import (
    BaseNode,
    Document,
    ImageNode,
    NativeSentenceSplitter,
    NodeWithScore,
    Settings,
    doc_to_json,
    json_to_doc,
)
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.vector_slab import VectorSlab

from .config import should_show_progress

logger = logging.getLogger(__name__)

MARKER = "vector_slab.json"

_SLAB_CACHE_LOCK = threading.RLock()
_MANIFEST_CACHE: OrderedDict[str, tuple[tuple[int, int], dict]] = OrderedDict()
_MANIFEST_CACHE_MAXSIZE = 64
_RO_FTS_CACHE: OrderedDict[str, tuple[tuple[int, int, int], DocumentFtsIndex]] = OrderedDict()
_RO_FTS_CACHE_MAXSIZE = 64
_RO_SLAB_CACHE: OrderedDict[str, tuple[tuple[int, int, int], VectorSlab]] = OrderedDict()
_RO_SLAB_CACHE_MAXSIZE = 64
_ORIG_VECTOR_SLAB = VectorSlab


def _has_precomputed_embedding(document: Any) -> bool:
    """Return True only for non-Document nodes that already carry a vector."""
    if isinstance(document, Document):
        return False
    if not isinstance(document, BaseNode):
        return False
    embedding = getattr(document, "embedding", None)
    if embedding is None:
        return False
    try:
        return len(embedding) > 0
    except TypeError:
        return True


def documents_to_nodes(documents: list[Any], *, show_progress: bool | None = None) -> list[Any]:
    """Convert documents into embedded chunk nodes; pass pre-embedded nodes through."""
    from .embedding_adapter import current_embedding

    if show_progress is None:
        show_progress = should_show_progress()
    text_documents = [
        document for document in documents if not _has_precomputed_embedding(document)
    ]
    preembedded_nodes = [
        document for document in documents if _has_precomputed_embedding(document)
    ]

    nodes: list[Any] = []
    if text_documents:
        splitter = NativeSentenceSplitter(
            chunk_size=Settings.chunk_size,
            chunk_overlap=Settings.chunk_overlap,
        )
        split_nodes = splitter.get_nodes_from_documents(
            text_documents, show_progress=show_progress
        )
        embed_model = current_embedding()
        if embed_model is not None and split_nodes:
            split_nodes = list(embed_model(split_nodes, show_progress=show_progress))
        nodes.extend(split_nodes)
    nodes.extend(preembedded_nodes)
    return nodes


def clear_slab_cache() -> None:
    """Clear mtime-cached slab manifests, read-only FTS handles, and read-only VectorSlab handles."""
    with _SLAB_CACHE_LOCK:
        _MANIFEST_CACHE.clear()
        _RO_FTS_CACHE.clear()
        _RO_SLAB_CACHE.clear()
    from .config import clear_retrieval_config_cache

    clear_retrieval_config_cache()


def _invalidate_slab_fts(directory, namespace: str) -> None:
    db_key = str((_root(directory) / "lexical" / namespace / "doc_fts.sqlite3").resolve())
    with _SLAB_CACHE_LOCK:
        _RO_FTS_CACHE.pop(db_key, None)


def _root(directory):
    return Path(directory).parent / ".vector-pools"


def _fts(directory, namespace, *, read_only=False):
    if not re.fullmatch(r"[a-f0-9]{32}", namespace):
        raise ValueError("Invalid source namespace")
    db_path = _root(directory) / "lexical" / namespace / "doc_fts.sqlite3"
    if not read_only:
        _invalidate_slab_fts(directory, namespace)
        return DocumentFtsIndex(db_path, read_only=False)
    try:
        st = db_path.stat()
        token = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        token = None
    cache_key = str(db_path.resolve())
    if token is not None:
        with _SLAB_CACHE_LOCK:
            cached = _RO_FTS_CACHE.get(cache_key)
            if cached is not None and cached[0] == token:
                _RO_FTS_CACHE.move_to_end(cache_key)
                return cached[1]
    instance = DocumentFtsIndex(db_path, read_only=True)
    if token is not None:
        with _SLAB_CACHE_LOCK:
            _RO_FTS_CACHE[cache_key] = (token, instance)
            _RO_FTS_CACHE.move_to_end(cache_key)
            while len(_RO_FTS_CACHE) > _RO_FTS_CACHE_MAXSIZE:
                _RO_FTS_CACHE.popitem(last=False)
    return instance


def manifest(directory):
    marker_path = Path(directory) / MARKER
    try:
        st = marker_path.stat()
        token = (st.st_mtime_ns, st.st_size)
    except OSError:
        token = None
    cache_key = str(marker_path.resolve())
    if token is not None:
        with _SLAB_CACHE_LOCK:
            cached = _MANIFEST_CACHE.get(cache_key)
            if cached is not None and cached[0] == token:
                _MANIFEST_CACHE.move_to_end(cache_key)
                return copy.deepcopy(cached[1])
    data = json.loads(marker_path.read_text(encoding="utf8"))
    if data.get("format") != 1 or not isinstance(data.get("sources"), dict):
        raise ValueError("Invalid vector manifest")
    if token is not None:
        with _SLAB_CACHE_LOCK:
            _MANIFEST_CACHE[cache_key] = (token, copy.deepcopy(data))
            _MANIFEST_CACHE.move_to_end(cache_key)
            while len(_MANIFEST_CACHE) > _MANIFEST_CACHE_MAXSIZE:
                _MANIFEST_CACHE.popitem(last=False)
    return data


def new_manifest(signature=None):
    from deeptutor.services.rag.embedding_signature import signature_from_embedding_config

    from .embedding_adapter import current_embedding

    signature = signature or signature_from_embedding_config()
    model = signature.hash() if signature else hashlib.sha256(str(current_embedding().model_name).encode()).hexdigest()
    policy = hashlib.sha256(f"sentences:{Settings.chunk_size}:{Settings.chunk_overlap}".encode()).hexdigest()
    return dict(format=1, embedding=model, policy=policy, sources={})


def _pool(directory, data, mod, dim, *, read_only: bool = False):
    root = _root(directory)
    digest = hashlib.sha256(json.dumps([str(data["embedding"]), str(data["policy"])]).encode()).hexdigest()
    db_path = root / digest / f"{mod}-{dim}" / "vector_meta.sqlite3"
    cache_key = str(db_path.resolve())
    if not read_only:
        with _SLAB_CACHE_LOCK:
            _RO_SLAB_CACHE.pop(cache_key, None)
        return VectorSlab(root, embed_sig_hash=data["embedding"], chunk_policy_hash=data["policy"], modality=mod, dim=dim, read_only=False)
    try:
        st = db_path.stat()
        token: tuple[int, int, int] | None = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        token = None
    if token is not None and VectorSlab is _ORIG_VECTOR_SLAB:
        with _SLAB_CACHE_LOCK:
            cached = _RO_SLAB_CACHE.get(cache_key)
            if cached is not None and cached[0] == token:
                _RO_SLAB_CACHE.move_to_end(cache_key)
                return cached[1]
    instance = VectorSlab(root, embed_sig_hash=data["embedding"], chunk_policy_hash=data["policy"], modality=mod, dim=dim, read_only=True)
    if token is not None and VectorSlab is _ORIG_VECTOR_SLAB:
        with _SLAB_CACHE_LOCK:
            _RO_SLAB_CACHE[cache_key] = (token, instance)
            _RO_SLAB_CACHE.move_to_end(cache_key)
            while len(_RO_SLAB_CACHE) > _RO_SLAB_CACHE_MAXSIZE:
                _RO_SLAB_CACHE.popitem(last=False)
    return instance


def document_key(doc, directory):
    meta = doc.metadata
    if meta.get("document_key"):
        return str(meta["document_key"]).replace("\\", "/")
    if meta.get("file_path"):
        from deeptutor.knowledge.indexing_run import indexing_source_key

        return indexing_source_key(Path(directory).parent, Path(meta["file_path"]))
    return str(doc.ref_doc_id or doc.node_id)


def group_documents(documents, directory):
    groups = defaultdict(list)
    for doc in documents:
        groups[document_key(doc, directory)].append(doc)
    return groups


def write_source(directory, data, doc_id, documents, *, show_progress=False, locator=None):
    namespace = uuid.uuid4().hex
    parts = {}
    count = 0
    unlocated = False
    with ExitStack() as stack:

        def rows():
            nonlocal count, unlocated
            for doc in documents:
                groups = defaultdict(list)
                for node in documents_to_nodes([doc], show_progress=show_progress):
                    if node.embedding is None or not len(node.embedding):
                        raise ValueError("Missing node embedding")
                    modality = "image" if isinstance(node, ImageNode) else "text"
                    groups[modality, len(node.embedding)].append(node)
                for (mod, dim), nodes in groups.items():
                    if (mod, dim) not in parts:
                        parts[mod, dim] = stack.enter_context(_pool(directory, data, mod, dim).bulk_ingest())
                    ids = []
                    meta = []
                    vectors = []
                    for node in nodes:
                        md = node.metadata
                        unlocated |= md.get("page_status") == "unlocated"
                        page = locator or (
                            int(md["page_index"]) + 1
                            if md.get("page_index") is not None
                            else int(md.get("page_label") or 1)
                            if str(md.get("page_label") or "1").isdigit()
                            else 1
                        )
                        body = node.get_content()
                        cid = str(md.get("chunk_id") or node.node_id)
                        stored = doc_to_json(node.model_copy(update={"embedding": None}))
                        ids.append(cid)
                        meta.append({"locator": page, "node": stored})
                        vectors.append(node.embedding)
                        yield cid, page, body
                    parts[mod, dim].append(kb_id=namespace, doc_id=doc_id, chunk_ids=ids, vectors=vectors, metadata=meta)
                    count += len(nodes)

        _fts(directory, namespace).replace_chunks(kb_id=namespace, doc_id=doc_id, revision=namespace, chunks=rows())
    return dict(namespace=namespace, partitions=[[m, d] for m, d in parts], count=count, unlocated=unlocated)


def ingest(
    directory, documents, *, data=None, signature=None, show_progress=False, checkpoint=None
):
    data = data if data is not None else new_manifest(signature)
    for doc, group in group_documents(documents, directory).items():
        data["sources"][doc] = dict(
            base=write_source(directory, data, doc, group, show_progress=show_progress),
            pages={},
            digest=str(group[0].metadata.get("source_digest") or ""),
        )
        atomic_write_json(Path(directory) / MARKER, data)
        if checkpoint:
            checkpoint(doc)
    return data


def replace_page(directory, data, doc_id, locator, document, *, removed):
    source = data["sources"][doc_id]
    old = source["pages"].get(str(locator), {})
    source["pages"][str(locator)] = write_source(
        directory, data, doc_id, [document] if document else [], locator=locator
    )
    source["pages"][str(locator)]["original_count"] = old.get("original_count", removed)
    atomic_write_json(Path(directory) / MARKER, data)


def page_records(directory, data, digest, locator):
    matching = [
        (key, source) for key, source in data["sources"].items() if source.get("digest") == digest
    ]
    if len(matching) != 1:
        return [], 0
    doc_id, source = matching[0]
    record = source["pages"].get(str(locator), source["base"])
    if record.get("unlocated"):
        raise ValueError("The document contains unlocated fragments")
    nodes = []
    if "legacy" not in record:
        for mod, dim in record["partitions"]:
            rows = _pool(directory, data, mod, dim).page_metadata(
                kb_id=record["namespace"], doc_id=doc_id, locator=locator
            )
            nodes.extend(json_to_doc(row["node"]) for row in rows if "node" in row)
    total = sum(
        src["base"]["count"]
        + sum(p["count"] - p.get("original_count", 0) for p in src["pages"].values())
        for src in data["sources"].values()
    )
    return nodes, total


def queue_retirement(directory):
    """Persist precisely the references about to lose a version manifest."""
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    root = _root(directory)
    root.mkdir(parents=True, exist_ok=True)
    with open_sqlite(root / "retirements.sqlite3") as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS retired(id TEXT PRIMARY KEY, manifest TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO retired VALUES(?,?)",
            (Path(directory).name, json.dumps(manifest(directory))),
        )


def finish_retirements(kb_dir):
    """Collect retired generations after publication, across active and in-progress versions."""
    import shutil

    from deeptutor.services.storage.sqlite_conn import open_sqlite

    root = Path(kb_dir)
    versions = [
        p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and (p / MARKER).is_file()
    ]

    def refs(data):
        for doc, src in data["sources"].items():
            for rec in (src["base"], *src["pages"].values()):
                yield doc, rec

    def identity(record):
        return record.get("namespace") or record.get("legacy")

    active = {identity(rec) for path in versions for _, rec in refs(manifest(path))}
    with open_sqlite(root / ".vector-pools" / "retirements.sqlite3") as conn:
        conn.execute("BEGIN IMMEDIATE")
        for version, raw in conn.execute("SELECT id,manifest FROM retired").fetchall():
            directory = root / version
            if directory.is_dir():
                continue
            data = json.loads(raw)
            for doc, rec in refs(data):
                if identity(rec) in active:
                    continue
                if "legacy" in rec:
                    continue
                namespace = rec["namespace"]
                for mod, dim in rec["partitions"]:
                    _pool(directory, data, mod, dim).delete_document(
                        kb_id=namespace, doc_id=doc
                    )
                if not re.fullmatch(r"[a-f0-9]{32}", namespace):
                    raise ValueError("Invalid source namespace")
                path = _root(directory) / "lexical" / namespace
                if path.exists():
                    shutil.rmtree(path)
            conn.execute("DELETE FROM retired WHERE id=?", (version,))


def delete_source(directory, doc):
    from deeptutor.services.file_io import file_write_lock

    marker = Path(directory) / MARKER
    if not marker.is_file():
        return False
    with file_write_lock(marker):
        data = manifest(directory)
        source = data["sources"].pop(doc, None)
        if source is None:
            return False
        atomic_write_json(marker, data)
        for rec in (source["base"], *source["pages"].values()):
            if "legacy" in rec:
                continue
            for mod, dim in rec["partitions"]:
                _pool(directory, data, mod, dim).delete_document(kb_id=rec["namespace"], doc_id=doc)
            _fts(directory, rec["namespace"]).detach_document(kb_id=rec["namespace"], doc_id=doc)
    return True


def _source_revisions(source, doc, page_window):
    overridden = sorted(int(x) for x in source["pages"])
    low, high = page_window or (1, 2**31 - 1)
    if low > high:
        return
    intervals = []
    begin = low
    for loc in overridden:
        if loc < low or loc > high:
            continue
        if begin < loc:
            intervals.append((begin, loc - 1))
        begin = loc + 1
    if begin <= high:
        intervals.append((begin, high))
    if intervals:
        yield source["base"], intervals, [(doc, x) for x in overridden], page_window
    for loc in overridden:
        if low <= loc <= high:
            yield source["pages"][str(loc)], [(loc, loc)], [], (loc, loc)


def retrieve(directory, query, *, top_k, document_keys=None, page_window=None, lexical_only=False):
    from . import retrievers
    from .config import retrieval_config_from_settings
    from .embedding_adapter import current_embedding
    from .rerank import (
        is_abstention_calibrator_active,
        lacks_hybrid_source_support,
        lacks_source_support,
        rerank_nodes,
    )

    data = manifest(directory)
    config = retrieval_config_from_settings()
    keys = None if document_keys is None else {str(k).replace("\\", "/") for k in document_keys}
    scopes = defaultdict(lambda: [set(), set()])
    lex = []
    has_fts_targets = False
    has_non_legacy_targets = False
    for doc, source in data["sources"].items():
        if keys is not None and doc not in keys:
            continue
        for record, _intervals, _exclusions, _window in _source_revisions(source, doc, page_window):
            if not record["count"]:
                continue
            if "legacy" not in record:
                has_non_legacy_targets = True
                if lexical_only or config.profile != "vector":
                    has_fts_targets = True
                break
        if has_non_legacy_targets and (has_fts_targets or not (lexical_only or config.profile != "vector")):
            break

    slab_fallback_errors = tuple(
        e for e in retrievers._vector_fallback_errors() if e is not ValueError
    )
    embed_future = None
    embed_deadline = None
    if not lexical_only and has_non_legacy_targets:
        embed_model = current_embedding()
        breaker_open = False
        if config.profile != "vector" and has_fts_targets:
            client = getattr(embed_model, "_client", None)
            adapter = getattr(client, "adapter", None)
            breaker_open_fn = getattr(adapter, "is_loopback_breaker_open", None)
            breaker_open = bool(callable(breaker_open_fn) and breaker_open_fn())
        if breaker_open:
            logger.warning("Slab hybrid retrieval degraded to FTS5 (fallback_reason=LoopbackCircuitBreakerOpen)")
        else:
            embed_future = retrievers._VECTOR_EXECUTOR.submit(copy_context().run, embed_model.get_query_embedding, query)
            embed_deadline = time.perf_counter() + retrievers._vector_soft_timeout_seconds()

    for doc, source in data["sources"].items():
        if keys is not None and doc not in keys:
            continue
        for record, intervals, exclusions, window in _source_revisions(source, doc, page_window):
            if not record["count"] or "legacy" in record:
                continue
            ns = record["namespace"]
            if lexical_only or config.profile != "vector":
                fts = _fts(directory, ns, read_only=True)
                for interval in intervals:
                    lex.extend(fts.search_chunks(query, kb_ids=[ns], allowed_doc_ids=[doc], top_k=max(16, top_k), page_window=interval))
            for mod, dim in record["partitions"]:
                item = scopes[mod, dim, tuple(exclusions), window]
                item[0].add(ns)
                item[1].add(doc)
    if not scopes:
        if embed_future is not None:
            embed_future.cancel()
        return []
    limit = config.rerank_candidate_top_k(top_k)
    embedding = None
    if embed_future is not None:
        if config.profile != "vector" and has_fts_targets:
            remaining = max(0.0, (embed_deadline if embed_deadline is not None else time.perf_counter()) - time.perf_counter())
            try:
                embedding = embed_future.result(timeout=remaining)
            except slab_fallback_errors as exc:
                embed_future.cancel()
                logger.warning("Slab hybrid retrieval degraded to FTS5 (fallback_reason=%s: %s)", type(exc).__name__, exc)
                embedding = None
        else:
            embedding = embed_future.result()
    dense = []
    nodes = {}
    for (mod, dim, exclude, window), (names, docs) in scopes.items():
        pool = _pool(directory, data, mod, dim, read_only=True)
        if embedding is not None and dim == len(embedding):
            dense.extend(pool.search(embedding, kb_ids=names, allowed_doc_ids=docs, top_k=limit, page_window=window, excluded_pages=exclude))
        ids = [h.chunk_id for h in lex if h.doc_id in docs]
        if ids:
            nodes.update(pool.metadata_for_chunks(kb_ids=names, allowed_doc_ids=docs, chunk_ids=ids))
    scores = defaultdict(float)
    vector_hits = []
    for rank, h in enumerate(sorted(dense, key=lambda hit: -hit.score)[:limit], 1):
        nodes[h.chunk_id] = h.metadata
        scores[h.chunk_id] += 1 / (60 + rank)
        vector_hits.append(NodeWithScore(node=json_to_doc(h.metadata["node"]), score=h.score))
    for rank, h in enumerate(sorted(lex, key=lambda hit: -hit.score)[:limit], 1):
        if h.chunk_id in nodes:
            scores[h.chunk_id] += 1 / (60 + rank)
    candidates = [
        NodeWithScore(node=json_to_doc(nodes[cid]["node"]), score=scores[cid])
        for cid in sorted(scores, key=lambda c: (-scores[c], c))[:limit]
    ]
    cal_signals = {}
    if vector_hits:
        sorted_lex = sorted(lex, key=lambda hit: -hit.score)[:5]
        embedder_model = str(data.get("embedding_model") or "") or retrievers._active_embedder_model()
        idf_weights = None
        if scopes:
            first_ns = next(iter(scopes.values()))[0]
            if first_ns:
                try:
                    fts_for_idf = _fts(directory, next(iter(first_ns)), read_only=True)
                    if hasattr(fts_for_idf, "idf_weights_for_terms"):
                        idf_weights = fts_for_idf.idf_weights_for_terms(query)
                except Exception:
                    idf_weights = None
        cal_signals = {
            "embedder_model": embedder_model,
            "dense_scores": [float(h.score) for h in vector_hits[:5] if h.score is not None],
            "dense_top5_ids": [h.node.node_id for h in vector_hits[:5]],
            "lex_top5_ids": [h.chunk_id for h in sorted_lex],
            "rrf_top1": float(candidates[0].score) if candidates and candidates[0].score is not None else None,
            "lex_bm25_top1": float(sorted_lex[0].score) if sorted_lex and sorted_lex[0].score is not None else None,
            "idf_weights": idf_weights,
        }
    if config.reranker_model and not lexical_only:
        extra = {k: v for k, v in (("api_url", config.reranker_api_url), ("api_key", config.reranker_api_key)) if v}
        ranked = rerank_nodes(query, candidates, top_k=top_k, model_name=config.reranker_model, **extra)
        return [] if lacks_source_support(query, ranked, config.reranker_model, **cal_signals) else ranked
    trimmed = candidates[:top_k]
    if is_abstention_calibrator_active() and cal_signals.get("dense_scores"):
        if lacks_hybrid_source_support(query, trimmed, **cal_signals):
            return []
        return trimmed
    channel = retrievers._CapturedChannelHits(vector_hits, channel_kind="vector")
    if not retrievers._has_strong_pre_fusion_support(
        [channel], trimmed
    ) and lacks_hybrid_source_support(query, trimmed, **cal_signals):
        return []
    return trimmed


def verify(directory):
    data = manifest(directory)
    total = 0
    for doc, src in data["sources"].items():
        for rec in (src["base"], *src["pages"].values()):
            if "legacy" in rec:
                total += rec["count"]
                continue
            for mod, dim in rec["partitions"]:
                pool = _pool(directory, data, mod, dim)
                if not pool.verify_record(kb_id=rec["namespace"], doc_id=doc):
                    raise ValueError("Missing vector segment for indexed source")
            total += rec["count"]
    if not total:
        raise ValueError("Index contains no retrievable nodes")
    return total
