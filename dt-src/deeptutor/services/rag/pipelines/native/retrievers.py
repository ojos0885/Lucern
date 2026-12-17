"""Native hybrid retrievers, pure-numpy vector index, FTS5 compat, and scoped corpus cache."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from contextlib import closing
from contextvars import copy_context
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
import json, logging, os, sqlite3, stat as stat_mode, threading, time, uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Callable, Sequence

import httpx
import numpy as np

from deeptutor.services.embedding.adapters.base import EmbeddingProviderError
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.rag import fts_tokens
from deeptutor.services.rag.chunk_types import (
    BaseNode, BaseRetriever, Document, FUSION_MODES, ImageNode, MetadataMode, NativeSentenceSplitter,
    NodeWithScore, QueryBundle, Settings, doc_to_json, json_to_doc, reciprocal_rank_fuse,
)
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.fts_tokens import encode_fts_tokens
from deeptutor.services.rag.memory_governor import GovernedCache

from . import lexical_tokenizer
from .config import HYBRID_PROFILE, VECTOR_PROFILE, RetrievalConfig, normalize_retrieval_profile, retrieval_config_from_settings
from .lexical_tokenizer import TOKENIZER_POLICY, lexical_query_tokens
from .rerank import lacks_hybrid_source_support, lacks_source_support, rerank_nodes
from .retrieval_diagnostics import record_lexical, record_retrieval_config, record_stage, traced
from .source_context import physical_page

logger = logging.getLogger(__name__)

DEFAULT_VECTOR_STORE_FILENAME = "default__vector_store.json"
BM25_PERSIST_DIRNAME = "bm25_retriever"
SIDECAR_DIRNAME = "fts_v4"
LEXICAL_QUERY_POLICY = "cjk-explicit-unigrams-v1"
TOKEN_FINGERPRINT = sha256(Path(lexical_tokenizer.__file__).read_bytes() + Path(fts_tokens.__file__).read_bytes()).hexdigest()

_COMPAT_SCHEMA = """
CREATE TABLE IF NOT EXISTS legacy_node_metadata(chunk_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_document_aliases(alias TEXT NOT NULL,doc_id TEXT NOT NULL,PRIMARY KEY(alias,doc_id));
CREATE TABLE IF NOT EXISTS legacy_fts_version(id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL);
"""


@dataclass
class _Entry:
    owner: Any
    value: Any
    last_used: float


class ScopedCorpusCache:
    """Coalesce builds; each request still creates its own retrieval wrappers."""

    def __init__(self, *, maxsize: int = 4, idle_seconds: float = 300) -> None:
        self.maxsize, self.idle_seconds, self._lock = maxsize, idle_seconds, threading.RLock()

        def location(key):
            scope = key[1]
            if scope and isinstance(scope[0], str):
                return scope[0]
            if len(scope) > 2 and scope[2]:
                return scope[2]
            return scope[3][0] if len(scope) > 3 and scope[3] else None

        self._entries = GovernedCache(capacity=maxsize, ttl=idle_seconds, location=location, lock=self._lock)
        self._pending: dict[tuple, Future] = {}
        self._epoch = 0

    def _prune_locked(self, now: float) -> int:
        stale = [k for k, e in self._entries.items() if now - e.last_used >= self.idle_seconds]
        for k in stale:
            self._entries.pop(k)
        return len(stale)

    def get(self, owner: Any, scope: tuple, lexical_class: Any, build: Callable[[], Any]) -> Any:
        key = (id(owner), scope, lexical_class)
        with self._lock:
            self._prune_locked(time.monotonic())
            cached = self._entries.get(key)
            if cached is not None and cached.owner is owner:
                cached.last_used = time.monotonic()
                self._entries.move_to_end(key)
                return cached.value
            epoch = (self._epoch, self._entries.generation)
            pending_key = (epoch, key)
            future = self._pending.get(pending_key)
            creator = future is None
            if creator:
                future = self._pending[pending_key] = Future()
        if not creator:
            return future.result()
        try:
            value = build()
        except BaseException as exc:
            with self._lock:
                self._pending.pop(pending_key)
                future.set_exception(exc)
            raise
        with self._lock:
            if epoch == (self._epoch, self._entries.generation):
                self._entries[key] = _Entry(owner, value, time.monotonic())
                self._entries.move_to_end(key)
                while len(self._entries) > self.maxsize:
                    self._entries.popitem(last=False)
            self._pending.pop(pending_key)
            future.set_result(value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._epoch += 1

    def prune(self) -> int:
        with self._lock:
            return self._prune_locked(time.monotonic())


@dataclass
class _RefDocInfo:
    node_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class NativeDocumentStore:
    """100% compatible drop-in for ``SimpleDocumentStore`` (``docstore.json``)."""

    def __init__(self) -> None:
        self._docs: dict[str, BaseNode] = {}
        self._ref_doc_info: dict[str, _RefDocInfo] = {}
        self._metadata: dict[str, dict[str, Any]] = {}

    @property
    def docs(self) -> dict[str, BaseNode]:
        return self._docs

    def add_documents(self, docs: Sequence[BaseNode], allow_update: bool = True) -> None:
        for node in docs:
            if not allow_update and node.node_id in self._docs:
                continue
            self._docs[node.node_id] = node
            meta_entry: dict[str, Any] = {"doc_hash": node.hash}
            if ref_id := node.ref_doc_id:
                meta_entry["ref_doc_id"] = ref_id
                info = self._ref_doc_info.setdefault(ref_id, _RefDocInfo())
                if node.node_id not in info.node_ids:
                    info.node_ids.append(node.node_id)
                if node.source_node is not None and not info.metadata:
                    info.metadata = dict(node.source_node.metadata)
            self._metadata[node.node_id] = meta_entry

    def get_ref_doc_info(self, ref_doc_id: str) -> _RefDocInfo | None:
        return self._ref_doc_info.get(ref_doc_id)

    def get_node(self, node_id: str, raise_error: bool = True) -> BaseNode | None:
        if (node := self._docs.get(node_id)) is None and raise_error:
            raise ValueError(f"node_id {node_id} not found in docstore.")
        return node

    def get_nodes(self, node_ids: Sequence[str], raise_error: bool = True) -> list[BaseNode]:
        nodes: list[BaseNode] = []
        for nid in node_ids:
            if (node := self._docs.get(nid)) is None:
                if raise_error:
                    raise ValueError(f"node_id {nid} not found in docstore.")
                continue
            nodes.append(node)
        return nodes

    def to_dict(self) -> dict[str, Any]:
        return {
            "docstore/ref_doc_info": {r: {"node_ids": list(i.node_ids), "metadata": dict(i.metadata)} for r, i in self._ref_doc_info.items()},
            "docstore/data": {nid: doc_to_json(node) for nid, node in self._docs.items()},
            "docstore/metadata": {nid: dict(meta) for nid, meta in self._metadata.items()},
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> NativeDocumentStore:
        store = cls()
        for nid, rec in (payload.get("docstore/data") or {}).items():
            if isinstance(rec, dict):
                store._docs[str(nid)] = json_to_doc(rec)
        for ref_id, info in (payload.get("docstore/ref_doc_info") or {}).items():
            if isinstance(info, dict):
                store._ref_doc_info[str(ref_id)] = _RefDocInfo(list(info.get("node_ids") or []), dict(info.get("metadata") or {}))
        for nid, meta in (payload.get("docstore/metadata") or {}).items():
            if isinstance(meta, dict):
                store._metadata[str(nid)] = dict(meta)
        return store

    def persist(self, persist_path: str | Path) -> None:
        target = Path(persist_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(target, self.to_dict())

    @classmethod
    def from_persist_path(cls, persist_path: str | Path) -> NativeDocumentStore:
        data = json.loads(Path(persist_path).read_text(encoding="utf-8"))
        return cls.from_dict(data if isinstance(data, dict) else {})

    @classmethod
    def from_persist_dir(cls, persist_dir: str | Path) -> NativeDocumentStore:
        return cls.from_persist_path(Path(persist_dir) / "docstore.json")


@dataclass
class NativeVectorStoreData:
    embedding_dict: dict[str, list[float]] = field(default_factory=dict)


class NativeVectorStore:
    def __init__(self, embedding_dict: dict[str, list[float]] | None = None, text_id_to_ref_doc_id: dict[str, str] | None = None, metadata_dict: dict[str, dict[str, Any]] | None = None) -> None:
        self.data = NativeVectorStoreData(embedding_dict=dict(embedding_dict or {}))
        self.text_id_to_ref_doc_id: dict[str, str] = dict(text_id_to_ref_doc_id or {})
        self.metadata_dict: dict[str, dict[str, Any]] = dict(metadata_dict or {})

    def add(self, nodes: Sequence[BaseNode]) -> list[str]:
        ids: list[str] = []
        for node in nodes:
            if node.embedding is None:
                continue
            self.data.embedding_dict[node.node_id] = list(node.embedding)
            ref = str(node.ref_doc_id or "None")
            self.text_id_to_ref_doc_id[node.node_id] = ref
            self.metadata_dict[node.node_id] = {**dict(node.metadata), "_node_type": node.class_name(), "document_id": ref, "doc_id": ref, "ref_doc_id": ref}
            ids.append(node.node_id)
        return ids

    def to_dict(self) -> dict[str, Any]:
        return {"embedding_dict": self.data.embedding_dict, "text_id_to_ref_doc_id": self.text_id_to_ref_doc_id, "metadata_dict": self.metadata_dict}

    def persist(self, persist_path: str | Path) -> None:
        target = Path(persist_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(target, self.to_dict())

    @classmethod
    def from_persist_path(cls, persist_path: str | Path) -> NativeVectorStore:
        path = Path(persist_path)
        if not path.is_file():
            return cls()
        with open(path, "rb") as probe:
            if probe.read(1)[:1] != b"{":
                raise ValueError(f"Binary vector store at {path} requires lexical reader.")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return cls()
        sec = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        emb = sec.get("embedding_dict")
        return cls(dict(emb) if isinstance(emb, dict) else {}, dict(sec.get("text_id_to_ref_doc_id") or {}), dict(sec.get("metadata_dict") or {}))


@dataclass
class _NativeIndexStruct:
    nodes_dict: dict[str, str] = field(default_factory=dict)
    index_id: str = field(default_factory=lambda: str(uuid.uuid4()))


class NativeStorageContext:
    def __init__(self, *, docstore: NativeDocumentStore | None = None, vector_store: NativeVectorStore | None = None, index_struct: _NativeIndexStruct | None = None) -> None:
        self.docstore = docstore or NativeDocumentStore()
        self.vector_store = vector_store or NativeVectorStore()
        self.vector_stores = {"default": self.vector_store}
        self._index_struct = index_struct

    def persist(self, persist_dir: str | Path) -> None:
        target = Path(persist_dir)
        target.mkdir(parents=True, exist_ok=True)
        self.docstore.persist(target / "docstore.json")
        self.vector_store.persist(target / DEFAULT_VECTOR_STORE_FILENAME)
        struct = self._index_struct or _NativeIndexStruct(nodes_dict={nid: nid for nid in self.docstore.docs})
        atomic_write_json(target / "index_store.json", {
            "index_store/data": {struct.index_id: {"__type__": "vector_store", "__data__": json.dumps({
                "index_id": struct.index_id, "summary": None, "nodes_dict": struct.nodes_dict, "doc_id_dict": {}, "embeddings_dict": {},
            })}}
        })

    @classmethod
    def from_defaults(cls, *, persist_dir: str | Path | None = None, docstore: NativeDocumentStore | None = None, vector_store: NativeVectorStore | None = None) -> NativeStorageContext:
        if persist_dir is None:
            return cls(docstore=docstore, vector_store=vector_store)
        pdir = Path(persist_dir)
        ds = docstore or (NativeDocumentStore.from_persist_dir(pdir) if (pdir / "docstore.json").is_file() else NativeDocumentStore())
        vs = vector_store or (NativeVectorStore.from_persist_path(pdir / DEFAULT_VECTOR_STORE_FILENAME) if (pdir / DEFAULT_VECTOR_STORE_FILENAME).is_file() else NativeVectorStore())
        return cls(docstore=ds, vector_store=vs, index_struct=_NativeIndexStruct(nodes_dict={nid: nid for nid in ds.docs}))


class _NativeVectorRetriever(BaseRetriever):
    def __init__(self, index: NativeVectorIndex, similarity_top_k: int = 5) -> None:
        super().__init__()
        self._index = index
        self.similarity_top_k = max(1, int(similarity_top_k))

    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        emb_dict = self._index.vector_store.data.embedding_dict
        if not emb_dict:
            return []
        query_vec = query_bundle.embedding
        if query_vec is None:
            embed_model = self._index._embed_model or Settings.embed_model
            if embed_model is None:
                try:
                    from .embedding_adapter import current_embedding

                    embed_model = current_embedding()
                except Exception:
                    embed_model = None
            if embed_model is None:
                raise ValueError("No embed_model configured on NativeVectorIndex")
            query_vec = embed_model.get_query_embedding(query_bundle.query_str)
        q = np.asarray(query_vec, dtype="float64")
        if q.ndim != 1 or not np.all(np.isfinite(q)):
            raise ValueError("Embedding provider returned invalid query vector")
        q_norm = float(np.linalg.norm(q))
        if q_norm == 0.0:
            return []
        q_unit = q / q_norm
        node_ids = list(emb_dict.keys())
        try:
            mat = np.asarray([emb_dict[nid] for nid in node_ids], dtype="float64")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"RAG index contains invalid embedding vectors: {exc}") from exc
        if mat.ndim != 2 or mat.shape[1] != q_unit.shape[0]:
            raise ValueError(f"shapes {mat.shape} and {q_unit.shape} not aligned")
        if not np.all(np.isfinite(mat)):
            raise ValueError("RAG index contains invalid embedding vectors")
        norms = np.linalg.norm(mat, axis=1)
        scores = np.zeros(len(node_ids), dtype="float64")
        nonzero = norms > 0
        if np.any(nonzero):
            scores[nonzero] = (mat[nonzero] @ q_unit) / norms[nonzero]
        docstore = self._index.docstore
        get_node = getattr(docstore, "get_node", None)
        docs = None if callable(get_node) else docstore.docs
        hits: list[NodeWithScore] = []
        for idx in np.argsort(scores, kind="stable")[-self.similarity_top_k :][::-1]:
            nid = node_ids[int(idx)]
            node = get_node(nid, raise_error=False) if callable(get_node) else docs.get(nid)
            if node is not None:
                hits.append(NodeWithScore(node=node, score=float(scores[int(idx)])))
        return hits


class NativeVectorIndex:
    """Pure-numpy vector index compatible with persisted JSON stores."""

    def __init__(self, nodes: Sequence[BaseNode] | None = None, *, embed_model: Any = None, storage_context: NativeStorageContext | None = None, show_progress: bool = False, **kwargs: Any) -> None:
        _ = kwargs
        self._embed_model = embed_model if embed_model is not None else Settings.embed_model
        self.index_struct = storage_context._index_struct if storage_context is not None and storage_context._index_struct is not None else _NativeIndexStruct()
        self.storage_context = storage_context or NativeStorageContext(index_struct=self.index_struct)
        self.storage_context._index_struct = self.index_struct
        self.docstore, self.vector_store = self.storage_context.docstore, self.storage_context.vector_store
        if nodes:
            self.insert_nodes(list(nodes), show_progress=show_progress)
        else:
            for nid in self.docstore.docs:
                self.index_struct.nodes_dict.setdefault(nid, nid)

    def insert_nodes(self, nodes: Sequence[BaseNode], *, show_progress: bool = False) -> None:
        if not nodes:
            return
        missing = [n for n in nodes if getattr(n, "embedding", None) is None]
        if missing and self._embed_model is not None:
            self._embed_model(missing, show_progress=show_progress)
        self.docstore.add_documents(nodes, allow_update=True)
        self.vector_store.add(nodes)
        for node in nodes:
            self.index_struct.nodes_dict[node.node_id] = node.node_id

    def insert(self, document: BaseNode) -> None:
        if isinstance(document, Document) and document.embedding is None:
            self.insert_nodes(NativeSentenceSplitter(chunk_size=Settings.chunk_size, chunk_overlap=Settings.chunk_overlap).get_nodes_from_documents([document]))
        else:
            self.insert_nodes([document])

    def as_retriever(self, similarity_top_k: int = 5, **kwargs: Any) -> _NativeVectorRetriever:
        _ = kwargs
        return _NativeVectorRetriever(self, similarity_top_k=similarity_top_k)

    @classmethod
    def from_persist_dir(cls, persist_dir: str | Path, *, embed_model: Any = None) -> NativeVectorIndex:
        return cls(nodes=None, embed_model=embed_model, storage_context=NativeStorageContext.from_defaults(persist_dir=persist_dir))


VectorStoreIndex = NativeVectorIndex


class _JsonStream:
    def __init__(self, handle):
        self.handle, self.buffer, self.decoder = handle, "", json.JSONDecoder()

    def peek(self):
        while not self.buffer.strip():
            self.buffer = self.handle.read(65536)
            if not self.buffer:
                return ""
        self.buffer = self.buffer.lstrip()
        return self.buffer[0]

    def expect(self, ch):
        if self.peek() != ch:
            raise ValueError("Invalid historical document store")
        self.buffer = self.buffer[1:]

    def value(self):
        self.peek()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer)
                self.buffer = self.buffer[end:]
                return value
            except json.JSONDecodeError:
                block = self.handle.read(65536)
                if not block or len(self.buffer) > 128 * 1024 * 1024:
                    raise ValueError("Invalid historical document record") from None
                self.buffer += block

    def keys(self):
        self.expect("{")
        if self.peek() != "}":
            while True:
                key = self.value()
                self.expect(":")
                yield key
                if self.peek() != ",":
                    break
                self.expect(",")
        self.expect("}")


def stored_nodes(path):
    """Read one serialized node at a time, including when the data map follows metadata."""
    with Path(path).open(encoding="utf8") as handle:
        stream = _JsonStream(handle)
        for section in stream.keys():
            if section == "docstore/data":
                for _ in stream.keys():
                    yield json_to_doc(stream.value())
                return
            if stream.peek() == "{":
                for _ in stream.keys():
                    stream.value()
            else:
                stream.value()


class FtsNodeRetriever(BaseRetriever):
    def __init__(self, index, top_k, state, temporary=None, *, owns_temporary: bool = True):
        super().__init__()
        self.index, self.similarity_top_k, self.sidecar_state = index, top_k, state
        self._temporary = temporary
        self._owns_temporary = bool(owns_temporary)

    def retrieve_scoped(self, query, *, document_keys=None, page_window=None):
        with closing(self.index._connect()) as con:
            con.execute("BEGIN")
            allowed = None
            if document_keys is not None:
                aliases = json.dumps([str(k).strip().casefold() for k in document_keys])
                allowed = {r[0] for r in con.execute("SELECT doc_id FROM legacy_document_aliases WHERE alias IN (SELECT value FROM json_each(?))", (aliases,))}
            hits = self.index.search_chunks(query, kb_ids={"legacy"}, allowed_doc_ids=allowed, page_window=page_window, top_k=self.similarity_top_k, _connection=con)
            if not hits:
                return []
            metadata = {
                k: json.loads(p)
                for k, p in con.execute("SELECT chunk_id,payload FROM legacy_node_metadata WHERE chunk_id IN (SELECT value FROM json_each(?))", (json.dumps([r.chunk_id for r in hits]),))
            }
            results = []
            for hit in hits:
                if (payload := metadata.get(hit.chunk_id)) is not None:
                    payload["__data__"]["text"] = hit.text
                    results.append(NodeWithScore(node=json_to_doc(payload), score=hit.score))
            return results

    def close(self) -> None:
        if self._temporary is not None:
            if self._owns_temporary:
                try:
                    self._temporary.cleanup()
                except OSError:
                    pass
            self._temporary = None

    def _retrieve(self, query_bundle):
        return self.retrieve_scoped(query_bundle.query_str)


def _sidecar_node_metadata_payload(node: BaseNode) -> dict[str, Any]:
    """Serialize node metadata for FTS sidecar without mutating *node* or copying embeddings/body text.

    Constructs the compact metadata record directly for :class:`BaseNode` instances
    so concurrent readers never observe mutated ``node.embedding`` and neither dense
    embeddings nor ``metadata`` dicts are deep-copied into temporary RAM.
    """
    if isinstance(node, BaseNode):
        data: dict[str, Any] = {
            "id_": node.id_,
            "metadata": node.metadata,
            "excluded_embed_metadata_keys": node.excluded_embed_metadata_keys,
            "excluded_llm_metadata_keys": node.excluded_llm_metadata_keys,
            "relationships": {
                (k.value if isinstance(k, Enum) else str(k)): v.to_dict()
                for k, v in node.relationships.items()
            },
            "metadata_template": node.metadata_template,
            "metadata_separator": node.metadata_separator,
            "mimetype": node.mimetype,
            "start_char_idx": node.start_char_idx,
            "end_char_idx": node.end_char_idx,
            "text_template": node.text_template,
            "class_name": node.class_name(),
        }
        if isinstance(node, ImageNode):
            data.update(
                {
                    "image": node.image,
                    "image_path": node.image_path,
                    "image_url": node.image_url,
                    "image_mimetype": node.image_mimetype,
                }
            )
        return {"__data__": data, "__type__": node.get_type()}

    payload = doc_to_json(node)
    data = payload.get("__data__")
    if isinstance(data, dict):
        data.pop("text", None)
        data.pop("embedding", None)
        data.pop("text_embedding", None)
        text_resource = data.get("text_resource")
        if isinstance(text_resource, dict):
            text_resource.pop("text", None)
            text_resource.pop("embeddings", None)
    return payload


def _project(index, nodes, fingerprint, force):
    from .storage import _restore_lexical_pdf_locator

    with closing(index._connect()) as con, con:
        # Cap SQLite page cache (~4 MiB) and spill FTS5 merge temp files to disk
        # to keep peak memory bounded when rebuilding large KB sidecars.
        con.execute("PRAGMA cache_size = -4096")
        con.execute("PRAGMA temp_store = FILE")
        con.executescript(_COMPAT_SCHEMA)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT fingerprint FROM legacy_fts_version WHERE id=1").fetchone()
        if not force and row and row[0] == fingerprint:
            return "loaded"
        for tbl in ("doc_chunks_fts", "fts_chunk_locators", "fts_collection_documents", "legacy_document_aliases", "legacy_node_metadata"):
            con.execute(f"DELETE FROM {tbl}")
        for node in nodes():
            _restore_lexical_pdf_locator(node)
            meta = node.metadata or {}
            aliases = {str(meta[k]).strip().casefold() for k in ("document_key", "file_name", "file_path", "source_digest") if meta.get(k)}
            doc = str(meta.get("source_digest") or meta.get("document_key") or meta.get("file_path") or meta.get("file_name") or node.node_id)
            con.execute("INSERT OR IGNORE INTO fts_collection_documents VALUES(?,?)", ("legacy", doc))
            con.executemany("INSERT OR IGNORE INTO legacy_document_aliases VALUES(?,?)", ((a, doc) for a in aliases | {doc.casefold()}))
            locator = meta["page"] if meta.get("content_type") == "source_visual" and type(meta.get("page")) is int else physical_page(meta)
            cur = con.execute("INSERT INTO fts_chunk_locators(chunk_id,doc_id,locator) VALUES(?,?,?)", (node.node_id, doc, locator or 0))
            con.execute("INSERT INTO doc_chunks_fts(rowid,body,search_tokens) VALUES(?,?,?)", (cur.lastrowid, node.get_content(MetadataMode.NONE), " ".join(encode_fts_tokens(node.get_content(MetadataMode.EMBED)))))
            payload = _sidecar_node_metadata_payload(node)
            con.execute("INSERT INTO legacy_node_metadata VALUES(?,?)", (node.node_id, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))))
        con.execute("INSERT OR REPLACE INTO legacy_fts_version VALUES(1,?)", (fingerprint,))
        return "rebuilt"


def open_node_retriever(storage_dir, *, top_k, nodes=None, force=False):
    directory = Path(storage_dir).resolve()
    source = directory / "docstore.json"
    stat = source.stat() if source.is_file() else None
    fingerprint = sha256(f"{TOKEN_FINGERPRINT}:{(stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) if stat else 'transient'}".encode()).hexdigest()
    node_source = nodes if nodes is not None else lambda: stored_nodes(source)
    temporary = None
    target = directory / "fts_v4" / "doc_fts.sqlite3"
    for cand in (target.parent, target):
        try:
            attrs = cand.lstat()
        except FileNotFoundError:
            continue
        if stat_mode.S_ISLNK(attrs.st_mode) or (getattr(attrs, "st_file_attributes", 0) & stat_mode.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Invalid lexical index location")
    if not force and stat is not None and target.is_file():
        try:
            ro_index = DocumentFtsIndex(target, read_only=True)
            with closing(ro_index._connect()) as con:
                if con.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_fts_version'").fetchone() and con.execute("SELECT 1 FROM legacy_fts_version WHERE id=1 AND fingerprint=?", (fingerprint,)).fetchone():
                    return FtsNodeRetriever(ro_index, top_k, "loaded"), fingerprint
        except (OSError, sqlite3.Error):
            pass
    try:
        index = DocumentFtsIndex(target)
        state = _project(index, node_source, fingerprint, force or stat is None)
    except (PermissionError, sqlite3.OperationalError):
        if target.is_file():
            index = DocumentFtsIndex(target, read_only=True)
            with closing(index._connect()) as con:
                cur = con.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_fts_version'").fetchone()
                if cur:
                    cur = con.execute("SELECT 1 FROM legacy_fts_version WHERE id=1 AND fingerprint=?", (fingerprint,)).fetchone()
            if cur:
                return FtsNodeRetriever(index, top_k, "loaded"), fingerprint
        temporary = TemporaryDirectory(prefix="deeptutor-fts-", ignore_cleanup_errors=True)
        index = DocumentFtsIndex(Path(temporary.name) / "doc_fts.sqlite3")
        _project(index, node_source, fingerprint, False)
        state = "temporary_sqlite"
    except sqlite3.DatabaseError as exc:
        if getattr(exc, "sqlite_errorcode", None) not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            raise
        temporary = TemporaryDirectory(prefix="deeptutor-fts-recovery-", ignore_cleanup_errors=True)
        index = DocumentFtsIndex(Path(temporary.name) / "doc_fts.sqlite3")
        _project(index, node_source, fingerprint, False)
        state = "temporary_sqlite"
    return FtsNodeRetriever(index, top_k, state, temporary), fingerprint


class LexicalBM25Retriever(FtsNodeRetriever):
    def __init__(self, nodes, *, top_k, engine=None):
        if engine is None:
            owner = TemporaryDirectory(prefix="deeptutor-scoped-fts-", ignore_cleanup_errors=True)
            ret, _ = open_node_retriever(Path(owner.name), top_k=top_k, nodes=lambda: iter(nodes))
            super().__init__(ret.index, top_k, ret.sidecar_state, owner, owns_temporary=True)
        else:
            super().__init__(
                engine.index,
                top_k,
                engine.sidecar_state,
                engine._temporary,
                owns_temporary=False,
            )

    @property
    def engine(self):
        return self

    @classmethod
    def from_defaults(cls, *, nodes=None, index=None, similarity_top_k=5):
        return cls(nodes if nodes is not None else index.docstore.docs.values(), top_k=similarity_top_k)


def lexical_retriever(index, storage_dir, *, top_k, force_rebuild=False):
    retriever, fingerprint = open_node_retriever(storage_dir, top_k=top_k, nodes=lambda: index.docstore.docs.values(), force=force_rebuild)
    record_lexical(policy=TOKENIZER_POLICY, fingerprint=fingerprint, state=retriever.sidecar_state)
    return retriever


def clear_lexical_cache():
    """The disk-backed lexical reader holds no process-global corpus."""


_SCOPED_CORPUS_CACHE = ScopedCorpusCache()
_VECTOR_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rag-vector")
_LEXICAL_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="rag-lexical")
_FUSION_EXECUTOR = _VECTOR_EXECUTOR
_VECTOR_FALLBACK_ERRORS: tuple[type[BaseException], ...] = (
    EmbeddingProviderError, httpx.TransportError, ConnectionError, TimeoutError, FuturesTimeoutError, OSError, ValueError,
)


def _vector_fallback_errors() -> tuple[type[BaseException], ...]: return _VECTOR_FALLBACK_ERRORS


def _vector_soft_timeout_seconds() -> float:
    try:
        return max(0.05, float(os.getenv("DEEPTUTOR_VECTOR_SOFT_TIMEOUT_S", "2.5").strip()))
    except (TypeError, ValueError):
        return 2.5


def _retriever_channel_kind(retriever: Any) -> str:
    kind = getattr(retriever, "channel_kind", None) or getattr(retriever, "_channel_kind", None)
    if kind in ("vector", "lexical"):
        return kind
    if isinstance(retriever, _MatchedOnlyRetriever):
        return "lexical"
    inner = getattr(retriever, "_inner", None)
    if inner is not None and inner is not retriever:
        return _retriever_channel_kind(inner)
    stage = getattr(retriever, "_stage", None) or getattr(retriever, "stage", None)
    if stage in ("vector", "lexical"):
        return stage
    name = type(retriever).__name__.lower()
    return "lexical" if any(k in name for k in ("bm25", "lexical", "fts")) else "vector" if "vector" in name else "unknown"


class _CapturedChannelHits(list):
    def __init__(self, items: Any = (), *, channel_kind: str = "unknown") -> None:
        super().__init__(items)
        self.channel_kind = channel_kind


class _CapturedRetriever(BaseRetriever):
    def __init__(self, inner, output, *, channel_kind: str = "unknown"):
        self._inner, self._output, self._channel_kind = inner, output, channel_kind
        super().__init__()

    def _retrieve(self, query_bundle):
        from copy import copy

        hits = self._inner.retrieve(query_bundle)
        self._output.append(_CapturedChannelHits((copy(hit) for hit in hits), channel_kind=self._channel_kind))
        return hits


def _capture(inner, output, *, channel_kind: str = "unknown"):
    return _CapturedRetriever(inner, output, channel_kind=channel_kind) if output is not None else inner


_BM25_TOKEN_PATTERN_FILENAME = "token_pattern.txt"
BM25_TOKEN_PATTERN = r"(?u)\b[vV]\d+(?:\.\d+)+|\d+(?:\.\d+)+|(?:(?!(?<!\d)\d+\.\d)\w)+"


class _MatchedOnlyRetriever(BaseRetriever):
    def __init__(self, inner: Any) -> None:
        super().__init__()
        self._inner = inner

    def _retrieve(self, query_bundle: Any) -> list[Any]:
        return [hit for hit in self._inner.retrieve(query_bundle) if (hit.score or 0) > 0]


def _import_bm25_retriever(): return LexicalBM25Retriever
def _bm25_persist_dir(storage_dir: Path) -> Path: return storage_dir / BM25_PERSIST_DIRNAME
def _set_similarity_top_k(retriever: Any, top_k: int) -> Any:
    if hasattr(retriever, "similarity_top_k"):
        retriever.similarity_top_k = top_k
    return retriever


def _corpus_size(index: Any) -> int | None:
    docs = getattr(getattr(index, "docstore", None), "docs", None)
    return len(docs) if isinstance(docs, dict) else None


def bm25_available() -> bool: return _import_bm25_retriever() is not None


def effective_retrieval_profile(profile: str | None) -> str:
    norm = normalize_retrieval_profile(profile)
    return VECTOR_PROFILE if norm == HYBRID_PROFILE and not bm25_available() else norm


def build_bm25_retriever(index: Any, storage_dir: Path, *, top_k: int) -> Any | None:
    if _import_bm25_retriever() is None:
        logger.warning("Lexical retriever is unavailable; configured hybrid retrieval will run vector-only.")
        return None
    try:
        return lexical_retriever(index, storage_dir, top_k=top_k)
    except Exception as exc:
        logger.warning("Lexical corpus could not be built (%s); running vector-only", type(exc).__name__)
        record_stage("lexical", [], 0.0, status="error")
        return None


def persist_bm25_retriever(index: Any, storage_dir: Path, *, top_k: int) -> bool:
    if _import_bm25_retriever() is None:
        return False
    try:
        return lexical_retriever(index, storage_dir, top_k=top_k, force_rebuild=True).sidecar_state != "memory_fallback"
    except Exception as exc:
        logger.warning("Lexical sidecar build failed (%s); previous generations retained", type(exc).__name__)
        return False


class QueryFusionRetriever(BaseRetriever):
    """Lightweight native wrapper over reciprocal-rank fusion."""

    def __init__(self, retrievers: Sequence[Any], *, llm: Any = None, mode: FUSION_MODES | str = FUSION_MODES.RECIPROCAL_RANK, similarity_top_k: int = 5, num_queries: int = 1, use_async: bool = False, **kwargs: Any) -> None:
        _ = llm, kwargs
        super().__init__()
        self._retrievers, self.mode, self.similarity_top_k, self.num_queries, self.use_async = (
            list(retrievers), mode, max(1, int(similarity_top_k)), max(1, int(num_queries)), bool(use_async),
        )

    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        return reciprocal_rank_fuse([r.retrieve(query_bundle) for r in self._retrievers], top_k=self.similarity_top_k)


_DEFAULT_QUERY_FUSION_CLS = QueryFusionRetriever


class _ConcurrentRRFQueryFusionRetriever(QueryFusionRetriever):
    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        retrievers = list(self._retrievers)
        if len(retrievers) <= 1:
            results = [r.retrieve(query_bundle) for r in retrievers]
        else:
            kinds = [_retriever_channel_kind(r) for r in retrievers]
            has_lexical = any(k == "lexical" for k in kinds)
            ordered: list[list[Any]] = [[] for _ in retrievers]
            if not has_lexical:
                subs = [(i, _VECTOR_EXECUTOR.submit(copy_context().run, r.retrieve, query_bundle)) for i, r in enumerate(retrievers)]
                for i, fut in subs:
                    ordered[i] = fut.result()
            else:
                fallback_errors = _vector_fallback_errors()
                deadline = time.perf_counter() + _vector_soft_timeout_seconds()
                vec_subs = [(i, _VECTOR_EXECUTOR.submit(copy_context().run, r.retrieve, query_bundle)) for i, (k, r) in enumerate(zip(kinds, retrievers)) if k == "vector"]
                non_vec = [(i, r) for i, (k, r) in enumerate(zip(kinds, retrievers)) if k != "vector"]
                if len(non_vec) == 1:
                    ordered[non_vec[0][0]] = non_vec[0][1].retrieve(query_bundle)
                elif non_vec:
                    for i, fut in [(i, _LEXICAL_EXECUTOR.submit(copy_context().run, r.retrieve, query_bundle)) for i, r in non_vec]:
                        ordered[i] = fut.result()
                for i, fut in vec_subs:
                    t0 = time.perf_counter()
                    try:
                        ordered[i] = fut.result(timeout=max(0.0, deadline - t0))
                    except fallback_errors as exc:
                        fut.cancel()
                        logger.warning("Hybrid vector channel degraded to lexical RRF (fallback_reason=%s: %s)", type(exc).__name__, exc)
                        record_stage("vector", [], time.perf_counter() - t0, status=f"fallback:{type(exc).__name__}")
                        ordered[i] = []
            results = ordered
        return reciprocal_rank_fuse(results, top_k=self.similarity_top_k)


def _should_skip_slow_rerank(channels: list[list[Any]] | None, config: RetrievalConfig | None) -> bool:
    if not channels or (config is not None and getattr(config, "reranker_api_url", None)):
        return False
    vector_top: tuple[str, float] | None = None
    lexical_top_id: str | None = None
    for ch in channels:
        if not ch:
            continue
        kind = getattr(ch, "channel_kind", "unknown")
        top = ch[0]
        tid = getattr(getattr(top, "node", top), "node_id", None)
        if not tid:
            continue
        try:
            score = float(getattr(top, "score", 0.0) or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        if kind == "vector":
            vector_top = (str(tid), score)
        elif kind == "lexical":
            lexical_top_id = str(tid)
    return vector_top is not None and lexical_top_id is not None and vector_top[0] == lexical_top_id and 0.84 <= vector_top[1] <= 1.01


def build_retriever(index: Any, storage_dir: Path, *, top_k: int = 5, config: RetrievalConfig | None = None, capture: list | None = None) -> Any:
    top_k = max(1, int(top_k))
    cfg = config or retrieval_config_from_settings()
    if cfg.profile == VECTOR_PROFILE:
        record_retrieval_config(1)
        return _capture(traced(index.as_retriever(similarity_top_k=top_k), "vector"), capture, channel_kind="vector")
    bm25 = build_bm25_retriever(index, storage_dir, top_k=cfg.candidate_top_k(top_k, cfg.bm25_top_k_multiplier))
    if bm25 is None:
        record_retrieval_config(1)
        logger.warning("Retrieval profile %r could not open its lexical index; running vector-only.", cfg.profile)
        return _capture(traced(index.as_retriever(similarity_top_k=top_k), "vector"), capture, channel_kind="vector")
    if cfg.profile == HYBRID_PROFILE:
        record_retrieval_config(cfg.fusion_num_queries)
        vec = index.as_retriever(similarity_top_k=cfg.candidate_top_k(top_k, cfg.vector_top_k_multiplier))
        fusion_cls = _ConcurrentRRFQueryFusionRetriever if QueryFusionRetriever is _DEFAULT_QUERY_FUSION_CLS else QueryFusionRetriever
        return fusion_cls(
            [_capture(traced(vec, "vector"), capture, channel_kind="vector"), _capture(traced(_MatchedOnlyRetriever(bm25), "lexical"), capture, channel_kind="lexical")],
            mode=FUSION_MODES.RECIPROCAL_RANK, similarity_top_k=top_k, num_queries=cfg.fusion_num_queries, use_async=False,
        )
    record_retrieval_config(1)
    return _capture(traced(index.as_retriever(similarity_top_k=top_k), "vector"), capture, channel_kind="vector")


def _has_strong_pre_fusion_support(channels: list[list[Any]] | None, nodes: list[Any], *, min_raw_score: float = 0.62) -> bool:
    if not channels or not nodes:
        return False
    target_ids = {getattr(getattr(item, "node", item), "node_id", None) for item in nodes} - {None}
    if not target_ids:
        return False
    for ch in channels:
        if getattr(ch, "channel_kind", "unknown") == "lexical":
            continue
        raw_scores = [float(getattr(h, "score", 0.0)) for h in ch if getattr(h, "score", None) is not None]
        if any(s > 1.01 for s in raw_scores):
            continue
        for hit in ch:
            if getattr(getattr(hit, "node", hit), "node_id", None) in target_ids:
                sc = getattr(hit, "score", None)
                if sc is not None and min_raw_score <= float(sc) <= 1.01:
                    return True
    return False


def _active_embedder_model() -> str:
    try:
        from deeptutor.services.embedding.config import get_embedding_config

        return str(getattr(get_embedding_config(), "model", "") or "")
    except Exception:
        return ""


def _extract_calibrator_signals(channels: list[list[Any]] | None, fused_nodes: list[Any] | None = None, *, embedder_model: str = "") -> dict[str, Any]:
    if not channels:
        return {}
    dense_scores: list[float] = []
    dense_ids: list[Any] = []
    lex_ids: list[Any] = []
    lex_bm25_top1: float | None = None
    for ch in channels:
        kind = getattr(ch, "channel_kind", "unknown")
        raw = [float(getattr(h, "score", 0.0)) for h in ch if getattr(h, "score", None) is not None]
        if kind == "lexical" or any(s > 1.01 for s in raw):
            if not lex_ids:
                lex_ids = [getattr(getattr(h, "node", h), "node_id", i) for i, h in enumerate(ch[:5])]
                if raw and lex_bm25_top1 is None:
                    lex_bm25_top1 = float(raw[0])
        elif not dense_scores:
            for i, h in enumerate(ch[:5]):
                sc = getattr(h, "score", None)
                if sc is not None and -1.01 <= float(sc) <= 1.01:
                    dense_scores.append(float(sc))
                    dense_ids.append(getattr(getattr(h, "node", h), "node_id", i))
    if not dense_scores:
        return {}
    raw_top = getattr(fused_nodes[0], "score", None) if fused_nodes else None
    rrf_top1 = float(raw_top) if isinstance(raw_top, (int, float)) and 0.0 <= float(raw_top) <= 0.1 else None
    return {
        "embedder_model": embedder_model or _active_embedder_model(),
        "dense_scores": dense_scores, "dense_top5_ids": dense_ids, "lex_top5_ids": lex_ids,
        "rrf_top1": rrf_top1, "lex_bm25_top1": lex_bm25_top1,
    }


def retrieve_nodes(index: Any, storage_dir: Path, query: str, *, top_k: int = 5, evidence_context: tuple[Path, Path] | None = None) -> list[Any]:
    config = retrieval_config_from_settings()
    candidate_top_k = config.rerank_candidate_top_k(top_k)
    channels: list[list[Any]] | None = []
    try:
        retriever = build_retriever(index, storage_dir, top_k=candidate_top_k, config=config, capture=channels)
    except TypeError:
        channels = None
        retriever = build_retriever(index, storage_dir, top_k=candidate_top_k, config=config)
    started = time.perf_counter()
    candidates = retriever.retrieve(query)
    record_stage("fusion", candidates, time.perf_counter() - started, status="ok" if isinstance(retriever, QueryFusionRetriever) else "vector_only")
    cal_signals = _extract_calibrator_signals(channels, candidates)
    if not config.reranker_model:
        trimmed = candidates[: max(1, int(top_k))]
        from .rerank import is_abstention_calibrator_active

        use_cal = is_abstention_calibrator_active() and bool(cal_signals.get("dense_scores"))
        abstain = lacks_hybrid_source_support(query, trimmed, **cal_signals) if use_cal else (
            not _has_strong_pre_fusion_support(channels, trimmed) and lacks_hybrid_source_support(query, trimmed, **cal_signals)
        )
        if abstain:
            record_stage("rerank", [], 0.0, status="abstained_hybrid")
            return []
        record_stage("rerank", trimmed, 0.0, status="not_configured")
        return trimmed
    if _should_skip_slow_rerank(channels, config):
        trimmed = candidates[: max(1, int(top_k))]
        record_stage("rerank", trimmed, 0.0, status="high_confidence_skip")
        return trimmed
    started = time.perf_counter()
    try:
        from .evidence_runtime import rank_evidence

        def _configured_rank(q, n, *, top_k, model_name, **extra):
            if config.reranker_api_url:
                extra.setdefault("api_url", config.reranker_api_url)
            if config.reranker_api_key:
                extra.setdefault("api_key", config.reranker_api_key)
            return rerank_nodes(q, n, top_k=top_k, model_name=model_name, **extra)

        result = rank_evidence(index, storage_dir, evidence_context, query, candidates, channels, top_k=top_k, model_name=config.reranker_model, rank=_configured_rank)
        if result is None:
            result = _configured_rank(query, candidates, top_k=top_k, model_name=config.reranker_model)
            if lacks_source_support(query, result, config.reranker_model, **cal_signals):
                result = []
    except BaseException:
        record_stage("rerank", [], time.perf_counter() - started, status="error")
        raise
    record_stage("rerank", result, time.perf_counter() - started)
    return result


def _scope_key(value: str) -> str: return value.replace("\\", "/").strip("/")


def _scope_matcher(document_keys: tuple[str, ...], raw_root: Path | None) -> Any:
    keys = {_scope_key(k) for k in document_keys if str(k).strip()}
    raw_resolved = raw_root.resolve() if raw_root is not None else None

    def node_in_scope(node: Any) -> bool:
        md = getattr(node, "metadata", None)
        md = md if isinstance(md, dict) else {}
        if isinstance(k := md.get("document_key"), str) and _scope_key(k) in keys:
            return True
        fp = str(md.get("file_path") or "")
        if not fp:
            return False
        if _scope_key(fp) in keys:
            return True
        if raw_resolved is None:
            return False
        try:
            p = Path(fp)
            return _scope_key((p.parent.resolve() / p.name).relative_to(raw_resolved).as_posix()) in keys
        except (OSError, ValueError):
            return False

    return node_in_scope


def _scoped_index(index: Any, document_keys: tuple[str, ...] | None, visual_records=None, *, page_window: tuple[int, int] | None = None, raw_root: Path | None = None) -> Any:
    from .pipeline import PageScopeUnavailable
    from .source_context import physical_page, visual_asset_matches

    allowed = {_scope_key(k) for k in document_keys if str(k).strip()} if document_keys is not None else None
    in_scope = _scope_matcher(document_keys, raw_root) if document_keys is not None else None
    documents = index.docstore.docs
    selected_ids, mapped, unmapped = set(), False, False
    for node in documents.values():
        meta = node.metadata or {}
        visual = meta.get("content_type") == "source_visual"
        record = (visual_records or {}).get(meta.get("visual_asset_id")) if visual else None
        if allowed is not None:
            if visual:
                if not (vk := _scope_key(str((record or {}).get("source_path") or ""))) or vk not in allowed:
                    continue
            elif in_scope is not None and not in_scope(node):
                continue
        if page_window is not None:
            if (page := physical_page(meta, visual_record=record)) is None:
                unmapped = True
                continue
            mapped = True
            if not page_window[0] <= page <= page_window[1]:
                continue
        if visual:
            if not visual_asset_matches(meta, record):
                continue
        elif meta.get("page_status") not in (None, "searchable"):
            continue
        selected_ids.add(node.node_id)

    if unmapped and not mapped:
        raise PageScopeUnavailable("所选资料的索引缺少可核验的 PDF 物理页码。可在阅读器中打开原页，或重建这份 PDF 的索引后再按页检索。")
    if not selected_ids:
        return None
    if selected_ids == set(documents):
        return index
    data = getattr(getattr(getattr(index, "vector_store", None), "data", None), "embedding_dict", None)
    if not isinstance(data, dict):
        raise ValueError("This vector backend cannot enforce selected-document retrieval scope.")
    # Share read-only node & embedding references instead of deep-copying every
    # node and duplicating float embedding lists into a brand-new vector store.
    scoped_docstore = NativeDocumentStore()
    scoped_embeddings: dict[str, list[float]] = {}
    for node in documents.values():
        nid = node.node_id
        if nid in selected_ids and nid in data:
            scoped_docstore._docs[nid] = node
            scoped_embeddings[nid] = data[nid]
    if not scoped_embeddings:
        return None
    scoped_vstore = NativeVectorStore()
    scoped_vstore.data.embedding_dict = scoped_embeddings
    return NativeVectorIndex(
        nodes=None,
        embed_model=getattr(index, "_embed_model", None),
        storage_context=NativeStorageContext(docstore=scoped_docstore, vector_store=scoped_vstore),
    )


def _scoped_corpus(index: Any, document_keys: tuple[str, ...] | None, lexical_class: Any, visual_records=None, *, page_window: tuple[int, int] | None = None, raw_root: Path | None = None):
    if (scoped := _scoped_index(index, document_keys, visual_records, page_window=page_window, raw_root=raw_root)) is None:
        return None
    nodes = tuple(sorted(scoped.docstore.docs.values(), key=lambda n: n.node_id))
    engine = lexical_class.from_defaults(nodes=nodes, similarity_top_k=1).engine if lexical_class is not None else None
    return scoped, nodes, frozenset(n.node_id for n in nodes), engine


def clear_scoped_cache() -> None:
    _SCOPED_CORPUS_CACHE.clear()
    from .evidence_runtime import clear_evidence_cache
    clear_evidence_cache()


def prune_scoped_cache() -> int:
    from .evidence_runtime import prune_evidence_cache
    return _SCOPED_CORPUS_CACHE.prune() + prune_evidence_cache()


def retrieve_scoped_nodes(index: Any, query: str, document_keys: list[str] | None, *, page_window: tuple[int, int] | None = None, top_k: int = 8, raw_root: Path | None = None, storage_dir: Path | None = None, evidence_context: tuple[Path, Path] | None = None) -> list[Any]:
    keys = tuple(sorted(set(document_keys))) if document_keys is not None else None
    if keys == () or (keys is None and page_window is None):
        return []
    bm25_cls = _import_bm25_retriever()
    from .evidence_runtime import rank_evidence, visual_records

    records = visual_records(evidence_context[0]) if evidence_context is not None else None
    scope_key = (keys, page_window, str(Path(raw_root).resolve()) if raw_root is not None else "", tuple(str(Path(p).resolve()) for p in evidence_context or ()))
    corpus = _SCOPED_CORPUS_CACHE.get(index, scope_key, bm25_cls, lambda: _scoped_corpus(index, keys, bm25_cls, records, page_window=page_window, raw_root=raw_root))
    if corpus is None:
        return []
    index, nodes, ids, engine = corpus
    record_retrieval_config(1)
    config = retrieval_config_from_settings() if evidence_context is not None else None
    count = min(config.rerank_candidate_top_k(top_k) if config else top_k, len(nodes))
    channels = [] if (evidence_context is not None or not (config and config.reranker_model)) else None
    vector_count = min(config.candidate_top_k(count, config.vector_top_k_multiplier), len(nodes)) if config and config.profile == HYBRID_PROFILE else count
    vector = _capture(traced(index.as_retriever(similarity_top_k=vector_count), "vector"), channels, channel_kind="vector")
    if bm25_cls is not None and (config is None or config.profile == HYBRID_PROFILE):
        lexical_count = min(config.candidate_top_k(count, config.bm25_top_k_multiplier), len(nodes)) if config else count
        lexical_nodes = () if (bm25_cls is LexicalBM25Retriever and engine is not None) else list(nodes)
        lexical = _capture(traced(bm25_cls(lexical_nodes, top_k=lexical_count, engine=engine), "lexical"), channels, channel_kind="lexical")
        fusion_cls = _ConcurrentRRFQueryFusionRetriever if QueryFusionRetriever is _DEFAULT_QUERY_FUSION_CLS else QueryFusionRetriever
        retriever = fusion_cls([vector, _MatchedOnlyRetriever(lexical)], mode=FUSION_MODES.RECIPROCAL_RANK, similarity_top_k=count, num_queries=1, use_async=False)
    else:
        retriever = vector
    started = time.perf_counter()
    hits = [hit for hit in retriever.retrieve(query) if hit.node.node_id in ids][:count]
    record_stage("fusion", hits, time.perf_counter() - started)
    if config and config.reranker_model:
        if _should_skip_slow_rerank(channels, config):
            trimmed = hits[: max(1, int(top_k))]
            record_stage("rerank", trimmed, 0.0, status="high_confidence_skip")
            return trimmed
        started = time.perf_counter()
        try:
            def _configured_scoped_rank(q, n, *, top_k, model_name, **extra):
                if config.reranker_api_url:
                    extra.setdefault("api_url", config.reranker_api_url)
                if config.reranker_api_key:
                    extra.setdefault("api_key", config.reranker_api_key)
                return rerank_nodes(q, n, top_k=top_k, model_name=model_name, **extra)

            result = rank_evidence(index, storage_dir, evidence_context, query, hits, channels, top_k=top_k, model_name=config.reranker_model, rank=_configured_scoped_rank)
            if result is None:
                result = _configured_scoped_rank(query, hits, top_k=top_k, model_name=config.reranker_model)
                scoped_signals = _extract_calibrator_signals(channels, hits)
                if lacks_source_support(query, result, config.reranker_model, **scoped_signals):
                    result = []
        except BaseException:
            record_stage("rerank", [], time.perf_counter() - started, status="error")
            raise
        record_stage("rerank", result, time.perf_counter() - started)
        return result
    trimmed = hits[:top_k]
    scoped_signals = _extract_calibrator_signals(channels, hits)
    if not _has_strong_pre_fusion_support(channels, trimmed) and lacks_hybrid_source_support(query, trimmed, **scoped_signals):
        record_stage("rerank", [], 0.0, status="abstained_hybrid")
        return []
    return trimmed


__all__ = [
    "BM25_PERSIST_DIRNAME", "DEFAULT_VECTOR_STORE_FILENAME", "FtsNodeRetriever", "LEXICAL_QUERY_POLICY",
    "LexicalBM25Retriever", "NativeDocumentStore", "NativeStorageContext", "NativeVectorIndex",
    "NativeVectorStore", "NativeVectorStoreData", "QueryFusionRetriever", "SIDECAR_DIRNAME",
    "ScopedCorpusCache", "TOKEN_FINGERPRINT", "VectorStoreIndex", "bm25_available", "build_bm25_retriever",
    "build_retriever", "clear_lexical_cache", "clear_scoped_cache", "effective_retrieval_profile",
    "lexical_query_tokens", "lexical_retriever", "open_node_retriever", "persist_bm25_retriever",
    "prune_scoped_cache", "retrieve_nodes", "retrieve_scoped_nodes", "stored_nodes",
]
