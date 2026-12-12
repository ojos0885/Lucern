"""Use the authorized KB's explicit embedding binding for DocumentHub vector reads and writes."""

import asyncio
import base64
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import replace
import hashlib
from itertools import islice
import json
import logging
import threading
from typing import Any

import httpx

from deeptutor.services.file_io import file_write_lock
from deeptutor.services.rag.vector_slab import VectorSlab
from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

_BINDING_CONFIG_LOCK = threading.RLock()
_BINDING_CONFIG_CACHE: OrderedDict[tuple[str, str], tuple[tuple[int, int], Any]] = OrderedDict()
_BINDING_CONFIG_CACHE_MAXSIZE = 128


def clear_vector_binding_cache() -> None:
    """Clear mtime-cached KB embedding config entries."""
    with _BINDING_CONFIG_LOCK:
        _BINDING_CONFIG_CACHE.clear()


def _binding(hub, kb, *, write):
    from pathlib import Path

    from deeptutor.core.errors import AccessError
    from deeptutor.multi_user.knowledge_access import assert_writable, resolve_for_rag
    from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService
    from deeptutor.services.doc_hub.catalog import DocumentHub
    from deeptutor.services.rag.embedding_binding import binding_status
    from deeptutor.services.rag.embedding_signature import signature_from_config

    try:
        resource = assert_writable(kb) if write else resolve_for_rag(kb)
    except AccessError as exc:
        if exc.status_code == 404:
            return None
        raise
    if resource is None:
        return None
    directory = Path(resource.base_dir) / resource.name
    if DocumentHub.for_kb(directory).root != hub.root:
        return None
    config_path = Path(resource.base_dir) / "kb_config.json"
    token: tuple[int, int] | None = None
    if not write:
        try:
            st = config_path.stat()
            token = (st.st_mtime_ns, st.st_size)
        except OSError:
            token = None
    cache_key = (str(config_path.resolve()), str(resource.name))
    entry = None
    if not write and token is not None:
        with _BINDING_CONFIG_LOCK:
            cached = _BINDING_CONFIG_CACHE.get(cache_key)
            if cached is not None and cached[0] == token:
                _BINDING_CONFIG_CACHE.move_to_end(cache_key)
                entry = cached[1]
    if entry is None:
        entry = KnowledgeBaseConfigService(config_path).get_kb_config(resource.name)
        if not write and token is not None:
            with _BINDING_CONFIG_LOCK:
                _BINDING_CONFIG_CACHE[cache_key] = (token, entry)
                _BINDING_CONFIG_CACHE.move_to_end(cache_key)
                while len(_BINDING_CONFIG_CACHE) > _BINDING_CONFIG_CACHE_MAXSIZE:
                    _BINDING_CONFIG_CACHE.popitem(last=False)
    if not entry or not entry.get("embedding_selection"):
        return None
    status, config = binding_status(entry)
    if status != "ready" or config is None:
        if write:
            raise RuntimeError(f"Configured embedding service is unavailable ({status})")
        return None
    return signature_from_config(config).hash(), config


def _registry(hub):
    path = hub.root / "vector_pools.sqlite3"
    hub.root.mkdir(parents=True, exist_ok=True)
    with open_sqlite(path) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS pools(signature TEXT NOT NULL,policy TEXT NOT NULL,modality TEXT NOT NULL,dim INTEGER NOT NULL,
          PRIMARY KEY(signature,policy,modality,dim))""")
    return path


def _pool(hub, sig, policy, mod, dim, *, read_only: bool = False):
    return VectorSlab(
        hub.root / "vectors",
        embed_sig_hash=sig,
        chunk_policy_hash=policy,
        modality=mod,
        dim=dim,
        read_only=read_only,
    )


class VectorIndexError(RuntimeError):
    """Carry durable text progress even if an embedding batch failed."""

    def __init__(self, cause, signature, confirmed_chunks):
        super().__init__(str(cause) or type(cause).__name__)
        self.signature = signature
        self.confirmed_chunks = confirmed_chunks


async def index_native_vectors(hub, *, kb_id, doc_id, chunks):
    """Index the supplied stable chunks. Missing bindings leave the lexical index available."""
    from deeptutor.services.doc_hub.models import CHUNK_POLICY

    def work():
        bound = _binding(hub, kb_id, write=True)
        if not bound:
            return {"mode": "lexical", "embedded": 0, "reused": 0}
        if doc_id not in hub.collection_ids(kb_id):
            raise PermissionError("The document is outside this knowledge base")
        sig, config = bound
        registry = _registry(hub)
        key = hashlib.sha256(doc_id.encode()).hexdigest()

        # Coalesce cross-collection indexing of the same content before any paid embedding.
        from deeptutor.services.embedding.client import get_embedding_client

        confirmed = 0

        async def append_rows(modality, items, batch_size, encode):
            nonlocal confirmed
            import gc

            from deeptutor.services.rag.memory_governor import governor as memory_governor

            with open_sqlite(registry) as conn:
                recorded = [
                    r[0]
                    for r in conn.execute(
                        "SELECT dim FROM pools WHERE signature=? AND policy=? AND modality=?",
                        (sig, CHUNK_POLICY, modality),
                    )
                ]
            dim = int(config.dim or 0) or (recorded[0] if len(recorded) == 1 else 0)
            pool = None
            embedded = reused = 0
            iterator = iter(items)
            batch_idx = 0
            while batch := tuple(islice(iterator, batch_size)):
                batch_idx += 1
                if pool is None and dim:
                    pool = _pool(hub, sig, CHUNK_POLICY, modality, dim)
                rows = {c["chunk_id"]: c for c in batch}
                missing = (
                    pool.attach_existing(kb_id=kb_id, doc_id=doc_id, chunk_ids=rows)
                    if pool
                    else list(rows)
                )
                if modality == "text" and len(missing) < len(rows):
                    attached = pool.confirmed_count(kb_id=kb_id, doc_id=doc_id, chunk_ids=rows)
                    confirmed += attached
                    if attached != len(rows) - len(missing):
                        raise RuntimeError("Unverified vector reuse")
                reused += len(rows) - len(missing)
                if not missing:
                    if batch_idx % 8 == 0:
                        memory_governor.sweep()
                        gc.collect()
                    continue
                vectors = await encode([rows[c] for c in missing])
                if vectors is None:
                    if modality == "text":
                        raise ValueError("Embedding provider returned no vectors")
                    if batch_idx % 8 == 0:
                        memory_governor.sweep()
                        gc.collect()
                    continue
                if not vectors or not len(vectors[0]):
                    raise ValueError("Embedding provider returned an empty vector")
                if pool is None:
                    dim = len(vectors[0])
                    pool = _pool(hub, sig, CHUNK_POLICY, modality, dim)
                with open_sqlite(registry) as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO pools VALUES(?,?,?,?)",
                        (sig, CHUNK_POLICY, modality, dim),
                    )
                try:
                    pool.append(
                        kb_id=kb_id,
                        doc_id=doc_id,
                        chunk_ids=missing,
                        vectors=vectors,
                        metadata=[
                            {k: v for k, v in rows[c].items() if k != "chunk_id"} for c in missing
                        ],
                    )
                except Exception:
                    # A writer can lose the success reply after SQLite has committed.
                    if modality == "text":
                        confirmed += pool.confirmed_count(
                            kb_id=kb_id, doc_id=doc_id, chunk_ids=missing
                        )
                    raise
                if modality == "text":
                    written = pool.confirmed_count(kb_id=kb_id, doc_id=doc_id, chunk_ids=missing)
                    confirmed += written
                    if written != len(missing):
                        raise RuntimeError("Unverified vector batch")
                embedded += len(missing)
                if batch_idx % 8 == 0:
                    memory_governor.sweep()
                    gc.collect()
            return embedded, reused

        async def index_chunks():
            async def encode_text(batch):
                return await get_embedding_client(config).embed(
                    [row["text"] for row in batch], input_type="search_document"
                )

            embedded, reused = await append_rows("text", chunks, 64, encode_text)
            if (hub.root / "assets").is_dir():
                client = get_embedding_client(config)
                if client.supports_multimodal_contents():

                    async def encode_image(batch):
                        asset = batch[0]
                        digest = asset["asset_sha256"]
                        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                            return None
                        from .visual_assets import _image_bytes

                        verified = _image_bytes(hub.root / "assets" / digest)
                        if verified is None:
                            return None
                        data, mime = verified
                        if mime != asset["mime"] or hashlib.sha256(data).hexdigest() != digest:
                            return None
                        encoded = base64.b64encode(data).decode("ascii")
                        return await client.embed_contents(
                            [{"image": f"data:{asset['mime']};base64,{encoded}"}]
                        )

                    images = hub.iter_image_chunks(doc_id, allowed_doc_ids={doc_id})
                    image_count, image_reused = await append_rows("image", images, 1, encode_image)
                    embedded += image_count
                    reused += image_reused
            return {
                "mode": "vector",
                "embedded": embedded,
                "reused": reused,
                "confirmed_chunks": confirmed,
                "signature": sig,
            }

        with file_write_lock(hub.root / "vector-locks" / key):
            try:
                return asyncio.run(index_chunks())
            except Exception as exc:
                raise VectorIndexError(exc, sig, confirmed) from exc

    return await asyncio.to_thread(work)


@contextmanager
def _document_pools(hub, doc_id):
    key = hashlib.sha256(doc_id.encode()).hexdigest()
    with file_write_lock(hub.root / "vector-locks" / key):
        registry = hub.root / "vector_pools.sqlite3"
        if not registry.is_file():
            yield ()
            return
        with open_sqlite(registry.resolve().as_uri() + "?mode=ro", uri=True) as conn:
            records = conn.execute("SELECT signature,policy,modality,dim FROM pools").fetchall()
        yield (_pool(hub, *r) for r in records)


def invalidate_native_page(hub, *, doc_id, locator):
    """Invalidate a repaired page across every binding of its owner, without embedding."""
    if not doc_id or int(locator) < 1:
        raise ValueError("A document id and positive page locator are required")
    with _document_pools(hub, doc_id) as pools:
        return sum(pool.invalidate_page(doc_id=doc_id, locator=int(locator)) for pool in pools)


def detach_native_document(hub, *, kb_id, doc_id):
    """Release only this KB's references, including those made under an earlier binding."""
    if not kb_id or not doc_id:
        raise ValueError("A knowledge base and document are required")
    with _document_pools(hub, doc_id) as pools:
        return sum(pool.delete_document(kb_id=kb_id, doc_id=doc_id) for pool in pools)


def _prepare_search_plan(
    hub, *, kb_ids, allowed_doc_ids, page_window=None, modality=None
):
    from deeptutor.services.doc_hub.models import readable_chunk_policies

    registry = hub.root / "vector_pools.sqlite3"
    if not registry.is_file() or not kb_ids or (allowed_doc_ids is not None and not allowed_doc_ids):
        return []
    policies = readable_chunk_policies()
    groups = {}
    for kb in set(kb_ids):
        bound = _binding(hub, kb, write=False)
        if not bound:
            continue
        docs = hub.collection_ids(kb, allowed_doc_ids=allowed_doc_ids)
        if not docs:
            continue
        sig, config = bound
        if sig not in groups:
            groups[sig] = (config, [])
        groups[sig][1].append((kb, docs))
    if not groups:
        return []

    plan = []
    with open_sqlite(registry.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        for sig, (config, collections) in groups.items():
            parts = conn.execute(
                "SELECT policy,modality,dim FROM pools WHERE signature=? AND policy IN (SELECT value FROM json_each(?)) AND (? IS NULL OR modality=?)",
                (sig, json.dumps(list(policies)), modality, modality),
            ).fetchall()
            parts_by_policy: dict[str, list[tuple[str, int]]] = {}
            for pol, mod, dim in parts:
                parts_by_policy.setdefault(pol, []).append((mod, dim))
            candidates = []
            remaining_by_kb: dict[str, set[str]] = {kb: set(docs) for kb, docs in collections}
            for pol in policies:
                pol_parts = parts_by_policy.get(pol) or []
                if not pol_parts:
                    continue
                covered_by_kb: dict[str, set[str]] = {kb: set() for kb, _ in collections}
                for mod, dim in pol_parts:
                    pool = _pool(hub, sig, pol, mod, dim, read_only=True)
                    for kb, _ in collections:
                        pending_docs = remaining_by_kb.get(kb)
                        if not pending_docs:
                            continue
                        if len(policies) == 1:
                            if pool.has_members(
                                kb_id=kb, allowed_doc_ids=pending_docs, page_window=page_window
                            ):
                                docs_snapshot = set(pending_docs)
                                candidates.append((pool, dim, kb, docs_snapshot))
                                covered_by_kb[kb].update(docs_snapshot)
                        else:
                            if hasattr(pool, "present_members"):
                                present_docs = pool.present_members(
                                    kb_id=kb, allowed_doc_ids=pending_docs, page_window=page_window
                                )
                            else:
                                present_docs = {
                                    d
                                    for d in pending_docs
                                    if pool.has_members(
                                        kb_id=kb, allowed_doc_ids={d}, page_window=page_window
                                    )
                                }
                            if present_docs:
                                candidates.append((pool, dim, kb, present_docs))
                                covered_by_kb[kb].update(present_docs)
                for kb, covered in covered_by_kb.items():
                    remaining_by_kb[kb].difference_update(covered)
            if candidates:
                plan.append((config, candidates))
    return plan


def _signed_hits(config, hits):
    """Carry the query's actual vector space, never endpoint or credentials."""
    from deeptutor.services.rag.embedding_signature import signature_from_config

    signature = signature_from_config(config)
    fingerprint = signature.hash()
    for hit in hits:
        yield replace(hit, metadata={
            **hit.metadata, "embedder_model": signature.model, "embedding_signature": fingerprint,
        })


def _finalize_vector_results(results, *, top_k: int):
    ordered = sorted(results, key=lambda hit: (-hit.score, hit.chunk_id, hit.kb_id))
    unique = {}
    for hit in ordered:
        # Different visual assets may corroborate the same citeable page chunk.
        source_id = hit.metadata.get("source_chunk_id")
        if source_id:
            hit = replace(hit, chunk_id=source_id)
        unique.setdefault(hit.chunk_id, hit)
    return list(unique.values())[:top_k]


class _DegradedHits(list):
    """Keep the list contract while signalling partial provider failure to caches."""

    fallback_reason = "vector_unavailable"


async def search_native_vectors_async(
    hub, query, *, kb_ids, allowed_doc_ids, page_window=None, top_k=10, modality=None
):
    """Async cosine retrieval avoiding ``asyncio.run()`` inside worker threads."""
    from deeptutor.services.embedding.adapters.base import EmbeddingProviderError
    from deeptutor.services.embedding.client import get_embedding_client

    plan = await asyncio.to_thread(
        _prepare_search_plan,
        hub,
        kb_ids=kb_ids,
        allowed_doc_ids=allowed_doc_ids,
        page_window=page_window,
        modality=modality,
    )
    if not plan:
        return []

    degraded = False

    async def _search_group(config, candidates):
        nonlocal degraded
        try:
            client = get_embedding_client(config)
            vecs = await client.embed([query], input_type="search_query")
            if not vecs:
                degraded = True
                return []
            vec = vecs[0]
            matching = [(pool, kb, docs) for pool, dim, kb, docs in candidates if len(vec) == dim]
            if not matching:
                degraded = True
                return []
            sem = asyncio.Semaphore(2)

            async def _scan(pool, kb, docs):
                async with sem:
                    return await asyncio.to_thread(
                        pool.search,
                        vec,
                        kb_ids=[kb],
                        allowed_doc_ids=docs,
                        top_k=top_k,
                        page_window=page_window,
                    )

            batches = await asyncio.gather(*(_scan(pool, kb, docs) for pool, kb, docs in matching))
            merged = []
            for batch in batches:
                merged.extend(_signed_hits(config, batch))
            return merged
        except (EmbeddingProviderError, httpx.TransportError, ConnectionError, TimeoutError, OSError) as exc:
            degraded = True
            logger.warning(
                "Native vector search degraded to lexical/FTS5 (fallback_reason=%s: %s)",
                type(exc).__name__,
                exc,
            )
            return []

    group_hits = await asyncio.gather(*(_search_group(cfg, cands) for cfg, cands in plan))
    results = _finalize_vector_results([hit for batch in group_hits for hit in batch], top_k=top_k)
    return _DegradedHits(results) if degraded else results


def search_native_vectors(
    hub, query, *, kb_ids, allowed_doc_ids, page_window=None, top_k=10, modality=None
):
    """Return raw cosine scores with ACLs applied in SQL before K selection."""
    from deeptutor.services.embedding.client import get_embedding_client

    registry = hub.root / "vector_pools.sqlite3"
    if not registry.is_file() or not kb_ids or (allowed_doc_ids is not None and not allowed_doc_ids):
        return []

    def perform():
        plan = _prepare_search_plan(
            hub,
            kb_ids=kb_ids,
            allowed_doc_ids=allowed_doc_ids,
            page_window=page_window,
            modality=modality,
        )
        if not plan:
            return []
        results = []
        for config, candidates in plan:
            client = get_embedding_client(config)
            vec = asyncio.run(client.embed([query], input_type="search_query"))[0]
            tasks = []
            with ThreadPoolExecutor(max_workers=2) as executor:
                for pool, dim, kb, docs in candidates:
                    if len(vec) != dim:
                        continue
                    tasks.append(
                        executor.submit(
                            copy_context().run,
                            pool.search,
                            vec,
                            kb_ids=[kb],
                            allowed_doc_ids=docs,
                            top_k=top_k,
                            page_window=page_window,
                        )
                    )
                for task in tasks:
                    results.extend(_signed_hits(config, task.result()))
        return _finalize_vector_results(results, top_k=top_k)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return perform()
    with ThreadPoolExecutor(1) as executor:
        return executor.submit(copy_context().run, perform).result()
