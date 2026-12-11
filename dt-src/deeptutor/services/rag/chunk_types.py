"""Zero-dependency native chunk, node, splitter, and embedding contracts."""

from __future__ import annotations

import asyncio, copy, math, re, threading, uuid
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
from typing import Any, Callable, Iterable, Sequence

try:
    from typing import Self
except ImportError:  # pragma: no cover
    from typing_extensions import Self


class MetadataMode(str, Enum):
    ALL = "all"
    EMBED = "embed"
    LLM = "llm"
    NONE = "none"


class NodeRelationship(str, Enum):
    SOURCE = "1"
    PREVIOUS = "2"
    NEXT = "3"
    PARENT = "4"
    CHILD = "5"


class FUSION_MODES(str, Enum):
    RECIPROCAL_RANK = "reciprocal_rerank"


@dataclass
class RelatedNodeInfo:
    node_id: str
    node_type: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_type": self.node_type.value if isinstance(self.node_type, Enum) else self.node_type,
            "metadata": copy.deepcopy(self.metadata),
            "hash": self.hash,
            "class_name": "RelatedNodeInfo",
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RelatedNodeInfo:
        nt = data.get("node_type")
        if isinstance(nt, Enum):
            nt = nt.value
        return cls(
            node_id=str(data.get("node_id", "")),
            node_type=str(nt) if nt is not None else None,
            metadata=dict(data.get("metadata") or {}),
            hash=data.get("hash"),
        )


def _normalize_relationships(raw: dict[Any, Any] | None) -> dict[NodeRelationship | str, RelatedNodeInfo]:
    out: dict[NodeRelationship | str, RelatedNodeInfo] = {}
    for key, val in (raw or {}).items():
        try:
            nk: NodeRelationship | str = key if isinstance(key, NodeRelationship) else NodeRelationship(str(key))
        except ValueError:
            nk = str(key)
        if isinstance(val, RelatedNodeInfo):
            out[nk] = val
        elif isinstance(val, dict):
            out[nk] = RelatedNodeInfo.from_dict(val)
    return out


@dataclass
class BaseNode:
    text: str = ""
    id_: str = field(default_factory=lambda: str(uuid.uuid4()))
    metadata: dict[str, Any] = field(default_factory=dict)
    embedding: list[float] | None = None
    excluded_embed_metadata_keys: list[str] = field(default_factory=list)
    excluded_llm_metadata_keys: list[str] = field(default_factory=list)
    relationships: dict[NodeRelationship | str, RelatedNodeInfo] = field(default_factory=dict)
    metadata_template: str = "{key}: {value}"
    metadata_separator: str = "\n"
    text_template: str = "{metadata_str}\n\n{content}"
    start_char_idx: int | None = None
    end_char_idx: int | None = None
    mimetype: str = "text/plain"

    def __post_init__(self) -> None:
        self.text = "" if self.text is None else self.text
        self.id_ = self.id_ or str(uuid.uuid4())
        self.metadata = dict(self.metadata) if self.metadata is not None else {}
        self.excluded_embed_metadata_keys = list(self.excluded_embed_metadata_keys or [])
        self.excluded_llm_metadata_keys = list(self.excluded_llm_metadata_keys or [])
        self.relationships = _normalize_relationships(self.relationships)

    @property
    def node_id(self) -> str: return self.id_
    @node_id.setter
    def node_id(self, value: str) -> None: self.id_ = value
    @property
    def source_node(self) -> RelatedNodeInfo | None: return self.relationships.get(NodeRelationship.SOURCE) or self.relationships.get("1")
    @property
    def ref_doc_id(self) -> str | None: return self.source_node.node_id if self.source_node is not None else None
    @property
    def hash(self) -> str: return sha256((str(self.text) + str(self.metadata)).encode("utf-8", "surrogatepass")).hexdigest()

    def get_metadata_str(self, mode: MetadataMode = MetadataMode.ALL) -> str:
        if mode == MetadataMode.NONE:
            return ""
        excl = set(self.excluded_embed_metadata_keys if mode == MetadataMode.EMBED else self.excluded_llm_metadata_keys if mode == MetadataMode.LLM else ())
        return self.metadata_separator.join(self.metadata_template.format(key=k, value=v) for k, v in self.metadata.items() if k not in excl)

    def get_content(self, metadata_mode: MetadataMode = MetadataMode.NONE) -> str:
        m = self.get_metadata_str(mode=metadata_mode).strip()
        if not m:
            return self.text
        return m if not self.text else self.text_template.format(content=self.text, metadata_str=m).strip()

    def get_text(self) -> str: return self.get_content(metadata_mode=MetadataMode.NONE)
    def set_content(self, value: str) -> None: self.text = value

    def get_embedding(self) -> list[float]:
        if self.embedding is None:
            raise ValueError("embedding not set.")
        return self.embedding

    def as_related_node_info(self) -> RelatedNodeInfo:
        return RelatedNodeInfo(node_id=self.node_id, node_type=self.get_type(), metadata=dict(self.metadata), hash=self.hash)

    def model_copy(self, *, update: dict[str, Any] | None = None, deep: bool = False) -> Self:
        c = copy.deepcopy(self) if deep else copy.copy(self)
        if not deep:
            c.metadata, c.excluded_embed_metadata_keys, c.excluded_llm_metadata_keys, c.relationships = (
                dict(self.metadata), list(self.excluded_embed_metadata_keys), list(self.excluded_llm_metadata_keys), dict(self.relationships),
            )
        for k, v in (update or {}).items():
            setattr(c, k, v)
        return c

    @classmethod
    def model_construct(cls, **kwargs: Any) -> Self: return cls(**kwargs)
    def model_dump(self) -> dict[str, Any]: return self.to_dict()
    @classmethod
    def get_type(cls) -> str: return "1"
    @classmethod
    def class_name(cls) -> str: return cls.__name__

    def to_dict(self) -> dict[str, Any]:
        return {
            "id_": self.id_, "embedding": list(self.embedding) if self.embedding is not None else None,
            "metadata": copy.deepcopy(self.metadata), "excluded_embed_metadata_keys": list(self.excluded_embed_metadata_keys),
            "excluded_llm_metadata_keys": list(self.excluded_llm_metadata_keys),
            "relationships": {(k.value if isinstance(k, Enum) else str(k)): v.to_dict() for k, v in self.relationships.items()},
            "metadata_template": self.metadata_template, "metadata_separator": self.metadata_separator,
            "text": self.text, "mimetype": self.mimetype, "start_char_idx": self.start_char_idx,
            "end_char_idx": self.end_char_idx, "text_template": self.text_template, "class_name": self.class_name(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            text=data.get("text") if data.get("text") is not None else "",
            id_=data.get("id_") or str(uuid.uuid4()), metadata=dict(data.get("metadata") or {}),
            embedding=data.get("embedding"), excluded_embed_metadata_keys=list(data.get("excluded_embed_metadata_keys") or []),
            excluded_llm_metadata_keys=list(data.get("excluded_llm_metadata_keys") or []),
            relationships=_normalize_relationships(data.get("relationships")),
            metadata_template=data.get("metadata_template", "{key}: {value}"), metadata_separator=data.get("metadata_separator", "\n"),
            text_template=data.get("text_template", "{metadata_str}\n\n{content}"),
            start_char_idx=data.get("start_char_idx"), end_char_idx=data.get("end_char_idx"), mimetype=data.get("mimetype", "text/plain"),
        )


@dataclass
class TextNode(BaseNode):
    @classmethod
    def get_type(cls) -> str: return "1"


@dataclass
class Document(BaseNode):
    @property
    def hash(self) -> str:
        metadata_str = self.get_metadata_str(mode=MetadataMode.ALL)
        text_hash = sha256(self.text.encode("utf-8")).hexdigest() if self.text else ""
        return sha256("-".join([p for p in (metadata_str, text_hash) if p]).encode("utf-8", "surrogatepass")).hexdigest()

    def get_content(self, metadata_mode: MetadataMode = MetadataMode.NONE) -> str:
        return "" if not self.text else super().get_content(metadata_mode=metadata_mode)

    @classmethod
    def get_type(cls) -> str: return "4"

    def to_dict(self) -> dict[str, Any]:
        p = super().to_dict()
        p["text_resource"] = {"embeddings": None, "text": self.text, "path": None, "url": None, "mimetype": None} if self.text else None
        return p

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        if "text" in data and data["text"] is not None:
            text = data["text"]
        else:
            res = data.get("text_resource")
            text = res.get("text") if isinstance(res, dict) else ""
        return super().from_dict({**data, "text": text if text is not None else ""})


@dataclass
class ImageNode(BaseNode):
    image: str | None = None
    image_path: str | None = None
    image_url: str | None = None
    image_mimetype: str | None = None
    text_embedding: list[float] | None = None

    @property
    def hash(self) -> str:
        return sha256(f"{self.image or 'None'}-{self.image_path or 'None'}-{self.image_url or 'None'}-{self.text or 'None'}".encode("utf-8", "surrogatepass")).hexdigest()

    @classmethod
    def get_type(cls) -> str: return "2"

    def to_dict(self) -> dict[str, Any]:
        p = super().to_dict()
        p.update({"image": self.image, "image_path": self.image_path, "image_url": self.image_url,
                  "image_mimetype": self.image_mimetype, "text_embedding": list(self.text_embedding) if self.text_embedding is not None else None})
        return p

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        n = super().from_dict(data)
        n.image, n.image_path, n.image_url, n.image_mimetype, n.text_embedding = (
            data.get("image"), data.get("image_path"), data.get("image_url"), data.get("image_mimetype"), data.get("text_embedding"),
        )
        return n


@dataclass
class NodeWithScore:
    node: BaseNode
    score: float | None = None
    @property
    def text(self) -> str: return self.node.text
    @property
    def metadata(self) -> dict[str, Any]: return self.node.metadata
    @property
    def node_id(self) -> str: return self.node.node_id
    @property
    def id_(self) -> str: return self.node.id_
    @property
    def embedding(self) -> list[float] | None: return self.node.embedding
    def get_content(self, metadata_mode: MetadataMode = MetadataMode.NONE) -> str: return self.node.get_content(metadata_mode=metadata_mode)
    def get_text(self) -> str: return self.node.get_text()
    def model_copy(self, *, update: dict[str, Any] | None = None, deep: bool = False) -> Self:
        c = copy.deepcopy(self) if deep else copy.copy(self)
        for k, v in (update or {}).items():
            setattr(c, k, v)
        return c
    @classmethod
    def model_construct(cls, **kwargs: Any) -> Self: return cls(**kwargs)
    def model_dump(self) -> dict[str, Any]: return self.to_dict()
    def to_dict(self) -> dict[str, Any]: return {"node": self.node.to_dict(), "score": self.score}


@dataclass
class QueryBundle:
    query_str: str
    embedding: list[float] | None = None
    custom_embedding_strs: list[str] | None = None


class BaseRetriever:
    def retrieve(self, q: str | QueryBundle) -> list[NodeWithScore]:
        return self._retrieve(QueryBundle(query_str=q) if isinstance(q, str) else q)
    async def aretrieve(self, q: str | QueryBundle) -> list[NodeWithScore]:
        return await self._aretrieve(QueryBundle(query_str=q) if isinstance(q, str) else q)
    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]: raise NotImplementedError
    async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        return await asyncio.to_thread(self._retrieve, query_bundle)


def doc_to_json(node: BaseNode) -> dict[str, Any]:
    return {"__data__": node.to_dict(), "__type__": node.get_type()}


def json_to_doc(payload: dict[str, Any]) -> BaseNode:
    data = payload["__data__"] if "__data__" in payload else payload
    raw_type = payload.get("__type__") if "__data__" in payload else None
    if isinstance(raw_type, Enum):
        raw_type = raw_type.value
    if raw_type is not None:
        nt = str(raw_type)
    elif "__data__" in payload:
        nt = str(data.get("class_name") or "1")
    else:
        nt = str(data.get("class_name") or ("2" if ("image_path" in data or "image_url" in data) else "4" if "text_resource" in data else "1"))
    return (Document if nt in ("4", "Document") else ImageNode if nt in ("2", "ImageNode") else TextNode).from_dict(data)


_TOKEN_FALLBACK_RE = re.compile(r"\S+|\s+")
_PROTECTED_BLOCK_RE = re.compile(r"(?s)(?:```.*?```|~~~.*?~~~|\$\$.*?\$\$|\\\[.*?\\\]|\\begin\{([A-Za-z0-9_*]+)\}.*?\\end\{\1\}|(?<!\\)\$(?!\s)[^\n$]+?(?<!\\)\$)")
_SENTENCE_BREAK_RE = re.compile(r"(?<=[。！？.!?])\s*")


def get_tokenizer() -> Callable[[str], list[Any]]:
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return lambda text: enc.encode(text, disallowed_special=())
    except Exception:
        return lambda text: _TOKEN_FALLBACK_RE.findall(text)


def _snap_protected(start: int, target: int, ranges: list[tuple[int, int]]) -> int:
    for rs, re_ in ranges:
        if rs < target < re_:
            return rs if rs > start else re_
    return target


def _pick_split(text: str, start: int, max_end: int, ranges: list[tuple[int, int]]) -> int:
    if max_end >= len(text):
        return len(text)
    cand = _snap_protected(start, max_end, ranges)
    cand = max_end if cand <= start else cand
    win, min_off = text[start:cand], max(1, (cand - start) // 3)
    for sep in ("\n\n", "\n"):
        if (pos := win.rfind(sep, min_off)) != -1 and start < (end := _snap_protected(start, start + pos + len(sep), ranges)) <= cand:
            return end
    for m in reversed(list(_SENTENCE_BREAK_RE.finditer(win))):
        if m.end() >= min_off and start < (end := _snap_protected(start, start + m.end(), ranges)) <= cand:
            return end
    if (ws := win.rfind(" ", min_off)) != -1 and start < (end := _snap_protected(start, start + ws + 1, ranges)) <= cand:
        return end
    return cand


class NativeSentenceSplitter:
    def __init__(self, chunk_size: int = 512, chunk_overlap: int = 50, tokenizer: Callable[[str], list[Any]] | None = None) -> None:
        self.chunk_size = max(1, int(chunk_size))
        self.chunk_overlap = max(0, min(int(chunk_overlap), self.chunk_size - 1))
        self._tokenizer = tokenizer or get_tokenizer()

    def _split_spans(self, text: str) -> list[tuple[int, int]]:
        if not text:
            return []
        if len(self._tokenizer(text)) <= self.chunk_size:
            return [(0, len(text))]
        ranges, spans, start, n, prev_end = [(m.start(), m.end()) for m in _PROTECTED_BLOCK_RE.finditer(text)], [], 0, len(text), -1
        while start < n:
            lo, hi, best = start + 1, n, start + 1
            while lo <= hi:
                mid = (lo + hi) // 2
                if len(self._tokenizer(text[start:mid])) <= self.chunk_size:
                    best, lo = mid, mid + 1
                else:
                    hi = mid - 1
            end = _pick_split(text, start, best, ranges)
            end = min(n, max(best, start + 1)) if end <= start else end
            spans.append((start, end))
            if end >= n:
                break
            snapped_to_block = any(end == rs for rs, _ in ranges)
            nxt = end
            if self.chunk_overlap > 0 and not snapped_to_block and end != prev_end and len(self._tokenizer(text[start:end])) > self.chunk_overlap:
                blo, bhi = start + 1, end
                while blo <= bhi:
                    mid = (blo + bhi) // 2
                    if len(self._tokenizer(text[mid:end])) <= self.chunk_overlap:
                        nxt, bhi = mid, mid - 1
                    else:
                        blo = mid + 1
                for rs, re_ in ranges:
                    if rs < nxt < re_:
                        nxt = rs if rs > start else end
                        break
            prev_end, start = end, (nxt if nxt > start else end)
        return spans

    def get_nodes_from_documents(self, documents: Sequence[BaseNode], show_progress: bool = False) -> list[TextNode]:
        _ = show_progress
        nodes: list[TextNode] = []
        for doc in documents:
            if not doc.text:
                continue
            src = doc.as_related_node_info()
            for s, e in self._split_spans(doc.text):
                nodes.append(TextNode(
                    text=doc.text[s:e], metadata=dict(doc.metadata),
                    excluded_embed_metadata_keys=list(doc.excluded_embed_metadata_keys),
                    excluded_llm_metadata_keys=list(doc.excluded_llm_metadata_keys),
                    relationships={NodeRelationship.SOURCE: src}, start_char_idx=s, end_char_idx=e, mimetype=doc.mimetype,
                ))
        return nodes


class SimpleKVStore:
    def __init__(self, data: dict[str, dict[str, Any]] | None = None) -> None:
        self._collections: dict[str, dict[str, Any]] = copy.deepcopy(data) if data else {}
    def put(self, key: str, val: Any, collection: str = "data") -> None: self._collections.setdefault(collection, {})[key] = copy.deepcopy(val)
    def get(self, key: str, collection: str = "data") -> Any: return copy.deepcopy(self._collections.get(collection, {}).get(key))
    def delete(self, key: str, collection: str = "data") -> bool:
        b = self._collections.get(collection)
        return (b.pop(key, None) is not None) if b is not None and key in b else False
    def to_dict(self) -> dict[str, dict[str, Any]]: return copy.deepcopy(self._collections)
    @classmethod
    def from_dict(cls, data: dict[str, dict[str, Any]]) -> SimpleKVStore: return cls(data)


class NativeEmbeddingBase:
    def __init__(self, model_name: str = "native", embed_batch_size: int = 10, embeddings_cache: Any = None, rate_limiter: Any = None, **kwargs: Any) -> None:
        self.model_name, self.embed_batch_size, self.embeddings_cache, self.rate_limiter = model_name, max(1, int(embed_batch_size)), embeddings_cache, rate_limiter
        for k, v in kwargs.items():
            setattr(self, k, v)

    def model_copy(self, *, update: dict[str, Any] | None = None, deep: bool = False) -> Self:
        c = copy.deepcopy(self) if deep else copy.copy(self)
        for k, v in (update or {}).items():
            setattr(c, k, v)
        return c

    def _get_query_embedding(self, query: str) -> list[float]: raise NotImplementedError
    async def _aget_query_embedding(self, query: str) -> list[float]: return await asyncio.to_thread(self._get_query_embedding, query)
    def _get_text_embedding(self, text: str) -> list[float]: raise NotImplementedError
    async def _aget_text_embedding(self, text: str) -> list[float]: return await asyncio.to_thread(self._get_text_embedding, text)
    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]: return [self._get_text_embedding(t) for t in texts]
    async def _aget_text_embeddings(self, texts: list[str]) -> list[list[float]]: return [await self._aget_text_embedding(t) for t in texts]

    def _cache_get(self, key: str) -> list[float] | None:
        if self.embeddings_cache is None:
            return None
        c = self.embeddings_cache.get(key=key, collection="embeddings")
        return next(iter(c.values())) if isinstance(c, dict) and c else None

    def _cache_put(self, key: str, vec: list[float]) -> None:
        if self.embeddings_cache is not None:
            self.embeddings_cache.put(key=key, val={str(uuid.uuid4()): vec}, collection="embeddings")

    def _single_sync(self, text: str, fn: Callable[[str], list[float]]) -> list[float]:
        if (cached := self._cache_get(text)) is not None:
            return cached
        if self.rate_limiter is not None:
            self.rate_limiter.acquire()
        vec = fn(text)
        self._cache_put(text, vec)
        return vec

    async def _single_async(self, text: str, fn: Callable[[str], Any]) -> list[float]:
        if (cached := self._cache_get(text)) is not None:
            return cached
        if self.rate_limiter is not None:
            self.rate_limiter.acquire()
        vec = await fn(text)
        self._cache_put(text, vec)
        return vec

    def get_query_embedding(self, query: str) -> list[float]: return self._single_sync(query, self._get_query_embedding)
    async def aget_query_embedding(self, query: str) -> list[float]: return await self._single_async(query, self._aget_query_embedding)
    def get_text_embedding(self, text: str) -> list[float]: return self._single_sync(text, self._get_text_embedding)
    async def aget_text_embedding(self, text: str) -> list[float]: return await self._single_async(text, self._aget_text_embedding)

    def _get_text_embeddings_cached(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float] | None] = [None] * len(texts)
        missing = []
        for i, t in enumerate(texts):
            if (c := self._cache_get(t)) is not None:
                out[i] = c
            else:
                missing.append((i, t))
        if missing:
            for (idx, txt), vec in zip(missing, self._get_text_embeddings([t for _, t in missing])):
                out[idx] = vec
                self._cache_put(txt, vec)
        return [v for v in out if v is not None]

    async def _aget_text_embeddings_cached(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float] | None] = [None] * len(texts)
        missing = []
        for i, t in enumerate(texts):
            if (c := self._cache_get(t)) is not None:
                out[i] = c
            else:
                missing.append((i, t))
        if missing:
            for (idx, txt), vec in zip(missing, await self._aget_text_embeddings([t for _, t in missing])):
                out[idx] = vec
                self._cache_put(txt, vec)
        return [v for v in out if v is not None]

    def get_text_embedding_batch(self, texts: list[str], show_progress: bool = False, **kwargs: Any) -> list[list[float]]:
        _ = show_progress, kwargs
        res, bs = [], max(1, int(self.embed_batch_size))
        for start in range(0, len(texts), bs):
            batch = texts[start : start + bs]
            if self.rate_limiter is not None:
                self.rate_limiter.acquire()
            res.extend(self._get_text_embeddings_cached(batch) if self.embeddings_cache is not None else self._get_text_embeddings(batch))
        return res

    async def aget_text_embedding_batch(self, texts: list[str], show_progress: bool = False, **kwargs: Any) -> list[list[float]]:
        _ = show_progress, kwargs
        res, bs = [], max(1, int(self.embed_batch_size))
        for start in range(0, len(texts), bs):
            batch = texts[start : start + bs]
            if self.rate_limiter is not None:
                self.rate_limiter.acquire()
            res.extend(await self._aget_text_embeddings_cached(batch) if self.embeddings_cache is not None else await self._aget_text_embeddings(batch))
        return res

    def __call__(self, nodes: Sequence[BaseNode], **kwargs: Any) -> Sequence[BaseNode]:
        for node, emb in zip(nodes, self.get_text_embedding_batch([n.get_content(metadata_mode=MetadataMode.EMBED) for n in nodes], **kwargs)):
            node.embedding = emb
        return nodes


class MockEmbedding(NativeEmbeddingBase):
    def __init__(self, embed_dim: int = 10, **kwargs: Any) -> None:
        self.embed_dim = max(1, int(embed_dim))
        super().__init__(model_name="mock", **kwargs)
    def _vec(self) -> list[float]: return [1.0 / math.sqrt(self.embed_dim)] * self.embed_dim
    def _get_query_embedding(self, query: str) -> list[float]: return self._vec()
    def _get_text_embedding(self, text: str) -> list[float]: return self._vec()
    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]: return [self._vec() for _ in texts]


class _Settings:
    def __init__(self) -> None:
        self._lock, self._embed_model, self.chunk_size, self.chunk_overlap = threading.Lock(), None, 512, 50
    @property
    def embed_model(self) -> Any: return self._embed_model
    @embed_model.setter
    def embed_model(self, value: Any) -> None: self._embed_model = value


Settings = _Settings()


def reciprocal_rank_fuse(channel_results: Iterable[Iterable[Any]], *, top_k: int, rrf_k: float = 60.0) -> list[NodeWithScore]:
    scores: dict[str, float] = {}
    nodes: dict[str, Any] = {}
    for results in channel_results:
        seen: set[str] = set()
        for rank, item in enumerate(results):
            node = getattr(item, "node", item)
            nid = getattr(node, "node_id", None) or getattr(item, "node_id", None)
            if not nid or nid in seen:
                continue
            seen.add(nid)
            nodes.setdefault(nid, node)
            scores[nid] = scores.get(nid, 0.0) + 1.0 / (rank + rrf_k)
    ordered = sorted(scores.items(), key=lambda p: p[1], reverse=True)
    return [NodeWithScore(node=nodes[nid], score=sc) for nid, sc in ordered[: max(1, int(top_k))]]


__all__ = [
    "BaseNode", "BaseRetriever", "Document", "FUSION_MODES", "ImageNode", "MetadataMode",
    "MockEmbedding", "NativeEmbeddingBase", "NativeSentenceSplitter", "NodeRelationship",
    "NodeWithScore", "QueryBundle", "RelatedNodeInfo", "Settings", "SimpleKVStore",
    "TextNode", "doc_to_json", "get_tokenizer", "json_to_doc", "reciprocal_rank_fuse",
]
