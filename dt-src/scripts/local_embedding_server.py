"""Local OpenAI-compatible embedding server for DeepTutor (GPU first).

Why
---
The remote embedding APIs are the ingestion bottleneck: DashScope's multimodal
endpoint tops out around 1.7 chunks/s on this machine (35 s for 60 chunks),
which turns a 400-page textbook into a 25-minute wait and costs money. The
laptop already has a CUDA torch build and a 4060 — embedding locally is both far
faster and free.

What
----
A tiny FastAPI service that exposes

    POST /v1/embeddings   {"input": ["text", ...], "model": "bge-m3"}
    GET  /v1/models
    GET  /health

backed by SentenceTransformers on CUDA in fp16. DeepTutor talks to it through
its "OpenAI Compatible (custom)" embedding provider, so no DeepTutor patch is
needed — just a catalog entry pointing at http://127.0.0.1:8123/v1/embeddings.

Config (env)
------------
LOCAL_EMBED_MODEL      model id or local directory (default BAAI/bge-m3)
LOCAL_EMBED_PORT       port, default 8123
LOCAL_EMBED_HOST       bind host, default 127.0.0.1
LOCAL_EMBED_MAX_TOKENS truncation, default 1024 (chunking uses a different tokenizer)
LOCAL_EMBED_BATCH      texts per forward pass, default 32
LOCAL_EMBED_DEVICE     cuda / cpu override
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import secrets
import threading
import time
from typing import Literal
import weakref

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("local-embed")

MODEL_PATH = os.getenv("LOCAL_EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")
MODEL_NAME = os.getenv("LOCAL_EMBED_NAME", "qwen3-embedding-0.6b")
HOST = os.getenv("LOCAL_EMBED_HOST", "127.0.0.1")
PORT = int(os.getenv("LOCAL_EMBED_PORT", "8123"))
MAX_TOKENS = int(os.getenv("LOCAL_EMBED_MAX_TOKENS", "1024"))
BATCH = int(os.getenv("LOCAL_EMBED_BATCH", "32"))
DEVICE = os.getenv("LOCAL_EMBED_DEVICE")
torch = None


def _torch_runtime():
    global torch
    if torch is None:
        import torch as runtime

        torch = runtime
    return torch


def _model_device() -> str:
    global DEVICE
    if DEVICE is None:
        DEVICE = "cuda" if _torch_runtime().cuda.is_available() else "cpu"
    return DEVICE


app = FastAPI(title="local-embed", version="1.0")


@app.exception_handler(RequestValidationError)
async def _validation_error_without_source_text(request, exc):
    # FastAPI's default error includes the invalid input. Diagnostic requests
    # must never echo textbook strings, even when their schema is malformed.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error["loc"], "type": error["type"]} for error in exc.errors()
    ]})


_model = None
_model_loading = None
# One forward pass at a time: DeepTutor fires several request batches concurrently,
# and letting them overlap multiplies activation memory on an 8 GB card (it ended in
# CUDA OOM + WDDM paging, which slowed embedding down ~20x).
_gpu_lock = threading.Lock()
# Model construction must not overlap: two concurrent HF loads race on the
# low_cpu_mem_usage path and die with "Cannot copy out of meta tensor".
_LOAD_LOCK = threading.Lock()
# Hand memory back once the caching allocator holds far more than this model needs.
_EMPTY_CACHE_ABOVE_BYTES = 3 * 1024**3

RETRIEVAL_PROTOCOL = "deeptutor-local-retrieval"
RETRIEVAL_VERSION = 1
QUERY_INSTRUCTION_ID = "qwen3-textbook-query-v1"
QUERY_INSTRUCTION = "Given a question about a textbook, retrieve relevant passages that explain or answer the question."
QUERY_PROMPT = f"Instruct: {QUERY_INSTRUCTION}\nQuery:"
TOKEN_DIAGNOSTICS_SCHEMA = "token-lengths-v1"
_cache_model_ref = None
_cache_instance_id = None


def _query_cache_contract():
    """Invalidate query vectors whenever the actual loaded model is replaced.

    Identity is deliberately instance-scoped: a restart cannot reuse vectors
    from unverified replacement weights or tokenizers with the same model name.
    """
    global _cache_model_ref, _cache_instance_id
    if _model is None or not _query_instruction_supported():
        return None
    if _cache_model_ref is None or _cache_model_ref() is not _model:
        try:
            _cache_model_ref = weakref.ref(_model)
        except TypeError:
            return None
        _cache_instance_id = secrets.token_hex(32)
    return {"schema": "local-query-cache-v1", "instance_id": _cache_instance_id,
            "model": MODEL_NAME, "query_instruction_id": QUERY_INSTRUCTION_ID,
            "dimensions": int(_model.get_sentence_embedding_dimension()),
            "max_tokens": int(_model.max_seq_length), "normalize": True}


def _query_instruction_supported() -> bool:
    return MODEL_NAME.lower() in {"qwen3-embedding-0.6b", "qwen/qwen3-embedding-0.6b"}


def _query_prompt(input_type: str | None) -> str | None:
    if input_type == "search_query":
        if not _query_instruction_supported():
            raise ValueError("Query instruction is not supported for the configured model")
        return QUERY_PROMPT
    return None


def _lengths(features) -> list[int]:
    mask = features.get("attention_mask")
    if mask is None:
        raise ValueError("Tokenizer did not return an attention mask")
    rows = mask.tolist() if hasattr(mask, "tolist") else mask
    return [sum(int(token) for token in row) for row in rows]


def _length_summary(original, processed, *, limit, tokenizer):
    if (len(original) != len(processed) or not original
            or any(type(n) is not int or n < 0 for n in original + processed)
            or any(after > before for before, after in zip(original, processed))):
        raise ValueError("Invalid tokenizer length observations")
    def aggregate(values):
        return {"total": sum(values), "min": min(values), "max": max(values)}
    return {"schema": TOKEN_DIAGNOSTICS_SCHEMA, "status": "sampled",
            "input_count": len(original), "input_limit": limit, "tokenizer": tokenizer,
            "special_tokens_included": True, "padding_excluded": True,
            "original_tokens": aggregate(original), "processed_tokens": aggregate(processed),
            "truncated_items": sum(a > b for a, b in zip(original, processed)),
            "removed_tokens": sum(a - b for a, b in zip(original, processed))}


def _not_sampled():
    # Missing measurements must not look like an observed zero truncation rate.
    return {"schema": TOKEN_DIAGNOSTICS_SCHEMA, "status": "not_sampled"}


def _sample_diagnostics(function, *args):
    try:
        return function(*args)
    except Exception as exc:
        logger.warning("Token diagnostics failed (%s)", type(exc).__name__)
        raise ValueError("Token diagnostics unavailable for these inputs") from None


def _embedding_diagnostics(texts, input_type=None):
    prompt = _query_prompt(input_type)
    # Resolve saved defaults exactly as encode does, without changing them.
    prompt = _model._resolve_prompt(prompt, None)
    original = _model.preprocess(texts, prompt=prompt, processing_kwargs={
        "common": {"return_tensors": None},
        "text": {"padding": False, "truncation": False, "max_length": None},
    })
    processed = _model.preprocess(texts, prompt=prompt)
    return _length_summary(_lengths(original), _lengths(processed), limit=_model.max_seq_length,
                           tokenizer=type(_model.tokenizer).__name__)


def _rerank_diagnostics(query, documents):
    queries = [query] * len(documents)
    tokenizer = _reranker.tokenizer
    original = tokenizer(queries, documents, padding=False, truncation=False, return_attention_mask=True)
    processed = tokenizer(queries, documents, padding=False, truncation="only_second",
                          max_length=_reranker.max_length, return_attention_mask=True)
    result = _length_summary(_lengths(original), _lengths(processed), limit=_reranker.max_length,
                             tokenizer=type(tokenizer).__name__)
    result["truncation_strategy"] = "only_second"
    result["limit_applies_to"] = "query_plus_document_plus_special_tokens"
    return result


def _load():
    global _model
    with _LOAD_LOCK:
        # Hold _LOAD_LOCK across the import as well as weight loading: a
        # concurrent /v1/rerank cold-start thread importing from transformers
        # while sentence_transformers is halfway through initializing
        # transformers' lazy module otherwise raises ImportError -> HTTP 500.
        started = time.perf_counter()
        from sentence_transformers import SentenceTransformer

        # Build on CPU and move afterwards: constructing directly on CUDA trips
        # transformers' meta-tensor path in this torch/ST combination.
        device = _model_device()
        options = {}
        if device.startswith("cuda") and _query_instruction_supported():
            # The desktop Qwen preset already runs in FP16. Read its CPU weights
            # in that dtype so loading never materializes a second, FP32 model.
            options["model_kwargs"] = {"torch_dtype": _torch_runtime().float16}
        model = SentenceTransformer(MODEL_PATH, device="cpu", **options)
        if device.startswith("cuda"):
            # Convert before transferring to avoid a full float32 GPU copy
            # coexisting with its float16 replacement during a cold start.
            model = model.half().to(device)
    model.max_seq_length = MAX_TOKENS
    logger.info("loaded %s on %s in %.1fs", MODEL_NAME, DEVICE, time.perf_counter() - started)
    return model


async def _load_embedding_model():
    global _model
    _model = await asyncio.to_thread(_load)
    return _model


def _start_embedding_load():
    """One owner on the service event loop, shared by preparation and real requests."""
    global _model_loading
    if _model_loading is None or _model_loading.done():
        _model_loading = asyncio.create_task(_load_embedding_model())
        _model_loading.add_done_callback(_observe_load)
    return _model_loading


async def _get_model():
    if _model is None:
        # A cancelled HTTP request must not abandon the shared loader thread.
        await asyncio.shield(_start_embedding_load())
    return _model


@app.post("/v1/local-retrieval/prepare", status_code=202)
async def prepare_embedding() -> dict[str, str]:
    if not _query_instruction_supported():
        raise HTTPException(status_code=404, detail="Local retrieval preparation unavailable")
    if _model is None:
        _start_embedding_load()
        return {"status": "loading"}
    return {"status": "ready"}


def _observe_load(task):
    if not task.cancelled():
        task.exception()


def _encode(texts: list[str]) -> list[list[float]]:
    return _encode_request(texts, None, False)[0]


def _encode_request(texts: list[str], input_type: str | None, diagnostics: bool):
    with _gpu_lock:
        observed = _sample_diagnostics(_embedding_diagnostics, texts, input_type) if diagnostics else _not_sampled()
        prompt = _query_prompt(input_type)
        prompt_kwargs = {"prompt": prompt} if prompt is not None else {}
        vecs = _model.encode(
            texts,
            batch_size=BATCH,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
            **prompt_kwargs,
        )
        _release_cuda_cache()
    return vecs.astype("float32").tolist(), observed


def _release_cuda_cache() -> None:
    if not _model_device().startswith("cuda"):
        return
    torch = _torch_runtime()
    reserved = torch.cuda.memory_reserved()
    if reserved > _EMPTY_CACHE_ABOVE_BYTES:
        torch.cuda.empty_cache()
        logger.info(
            "cuda cache trimmed (reserved %.0f MiB -> %.0f MiB)",
            reserved / 1024**2,
            torch.cuda.memory_reserved() / 1024**2,
        )


class EmbeddingRequest(BaseModel):
    input: str | list[str]
    model: str | None = None
    dimensions: int | None = None
    encoding_format: str | None = None
    input_type: Literal["search_query", "search_document"] | None = None
    diagnostics: bool = False


@app.get("/health")
async def health() -> dict:
    result = {
        "ok": True,
        "model": MODEL_NAME,
        "device": DEVICE or "auto",
        "loaded": _model is not None,
        "dim": (int(_model.get_sentence_embedding_dimension()) if _model is not None else None),
        "rerank_model": RERANK_NAME,
        "rerank_model_path_sha256": _local_model_path_sha(RERANK_MODEL),
        "rerank_loaded": _reranker is not None,
        "rerank_backend": type(_reranker).__name__ if _reranker is not None else None,
        "embedding_max_tokens": MAX_TOKENS,
        "embedding_batch": BATCH,
        "reranker_max_tokens": RERANK_MAX_LENGTH,
        "reranker_batch": RERANK_BATCH,
        "token_diagnostics": {"schema": TOKEN_DIAGNOSTICS_SCHEMA, "default": "not_sampled",
                              "tokenize_only_endpoint": "/v1/token-diagnostics"},
        "rerank_windowing": {"policy": "bge-sliding-max-v1", "supported": RERANK_NAME == "bge-reranker-base",
                             "max_length": RERANK_MAX_LENGTH, "stride": 64, "max_windows_per_document": 8},
    }
    if _query_instruction_supported():
        result["capabilities"] = {"local_retrieval": {
            "protocol": RETRIEVAL_PROTOCOL, "version": RETRIEVAL_VERSION, "model": MODEL_NAME,
            "query_instruction_id": QUERY_INSTRUCTION_ID,
            "input_types": ["search_query", "search_document"],
            "document_contract": "unchanged", "diagnostics": TOKEN_DIAGNOSTICS_SCHEMA,
            "prepare_embedding": True,
            "query_cache": _query_cache_contract(),
        }}
    return result


@app.get("/v1/models")
async def models() -> dict:
    return {"object": "list", "data": [{"id": MODEL_NAME, "object": "model", "owned_by": "local"}]}


_MODEL_ALIASES = {
    value
    for value in {
        MODEL_NAME,
        os.getenv("LOCAL_EMBED_NAME", ""),
        os.path.basename(str(MODEL_PATH).rstrip("/\\")) if MODEL_PATH else "",
    }
    if value
}


def _model_dimension(model) -> int:
    getter = getattr(model, "get_sentence_embedding_dimension", None)
    if callable(getter):
        return int(getter())
    raise AttributeError("model exposes no embedding dimension")


@app.post("/v1/embeddings")
async def embeddings(body: EmbeddingRequest) -> dict:
    texts = [body.input] if isinstance(body.input, str) else list(body.input)
    texts = [str(t) if t is not None else "" for t in texts]
    if not texts:
        raise HTTPException(status_code=400, detail="input must contain at least one text")

    # Reject parameter combinations we cannot honour instead of silently ignoring
    # them: a client that asks for another model / width would otherwise index
    # vectors with the wrong geometry and only fail much later.
    if body.model and body.model not in _MODEL_ALIASES:
        raise HTTPException(
            status_code=400,
            detail=f"unknown model {body.model!r}; this server serves {MODEL_NAME!r}",
        )
    if body.encoding_format and body.encoding_format not in ("float", "base64"):
        raise HTTPException(status_code=400, detail=f"unsupported encoding_format {body.encoding_format!r}")
    if body.encoding_format == "base64":
        raise HTTPException(status_code=400, detail="encoding_format 'base64' is not supported by this server")

    model = await _get_model()
    if body.dimensions:
        try:
            served = int(_model_dimension(model))
        except Exception:
            served = None
        if served is not None and int(body.dimensions) != served:
            raise HTTPException(
                status_code=400,
                detail=f"dimensions {body.dimensions} requested but this model always returns {served}",
            )
    started = time.perf_counter()
    if body.input_type == "search_query" and not _query_instruction_supported():
        raise HTTPException(status_code=400, detail="Query instruction is unavailable for this model")
    vectors, diagnostics = await asyncio.to_thread(_encode_request, texts, body.input_type, body.diagnostics)
    elapsed = time.perf_counter() - started
    logger.info("embedded %d texts in %.2fs (%.1f/s)", len(texts), elapsed, len(texts) / max(elapsed, 1e-6))

    return {
        "object": "list",
        "model": body.model or MODEL_NAME,
        "data": [
            {"object": "embedding", "index": i, "embedding": vec}
            for i, vec in enumerate(vectors)
        ],
        "usage": {"prompt_tokens": sum(len(t) // 4 for t in texts), "total_tokens": sum(len(t) // 4 for t in texts),
                  "estimated": True, "method": "legacy_character_estimate"},
        "usage_method": "legacy_character_estimate",
        "local_retrieval": {"protocol": RETRIEVAL_PROTOCOL, "version": RETRIEVAL_VERSION,
                            "input_type": body.input_type,
                            "query_instruction_id": QUERY_INSTRUCTION_ID if body.input_type == "search_query" else None,
                            "query_cache": _query_cache_contract() if body.input_type == "search_query" else None},
        "token_diagnostics": diagnostics,
    }


# --- cross-encoder reranking -------------------------------------------------
# The RAG pipeline needs a reranker. Loading SentenceTransformers inside the app
# process costs ~13 s of imports on the first search (torch + transformers + ST),
# so this long-running service does it instead and the app just posts candidate
# pairs over loopback. Logits are returned raw; the caller applies its own
# sigmoid, so scores stay byte-for-byte comparable with the local path.

RERANK_MODEL = os.getenv("LOCAL_RERANK_MODEL", "")
RERANK_NAME = os.getenv("LOCAL_RERANK_NAME", "bge-reranker-base")
RERANK_MAX_LENGTH = int(os.getenv("LOCAL_RERANK_MAX_LENGTH", "512"))
# Preserve the old actual call default (BATCH, production 16), not predict's
# unused signature default of 32. Isolated validation can set this to 1.
RERANK_BATCH = max(1, int(os.getenv("LOCAL_RERANK_BATCH", str(BATCH))))

_reranker = None
_rerank_lock = asyncio.Lock()
_reranker_loading = None


def _local_model_path_sha(value):
    """Bind a local model directory without exposing its absolute path in health."""
    import hashlib
    from pathlib import Path, PureWindowsPath

    if not isinstance(value, str) or not value:
        return None
    if os.name == 'nt':
        path = PureWindowsPath(value)
        if (not path.is_absolute() or len(path.drive) != 2
                or not path.drive[0].isalpha() or path.drive[1] != ':'):
            return None  # UNC/device/relative paths do not qualify for discovery.
    elif not Path(value).is_absolute():
        return None
    try:
        canonical = os.path.normcase(str(Path(value).resolve(strict=False)))
    except (OSError, ValueError):
        return None
    if os.name == 'nt':
        resolved = PureWindowsPath(canonical)
        if (not resolved.is_absolute() or len(resolved.drive) != 2
                or not resolved.drive[0].isalpha() or resolved.drive[1] != ':'):
            return None
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int | None = None
    diagnostics: bool = False
    windowing: bool = False


class _TransformersReranker:
    """Minimal cross-encoder wrapper backed by transformers directly.

    SentenceTransformers' CrossEncoder() loads through transformers' low-memory
    path and can hit "Cannot copy out of meta tensor" on torch 2.14 + accelerate.
    Loading a plain sequence-classification model avoids that path and produces
    identical scores (same weights, same tokenizer, same truncation).
    """

    def __init__(self, model, tokenizer, device: str, max_length: int):
        self.model = model
        self.tokenizer = tokenizer
        self.device = device
        self.max_length = max_length

    def predict(self, pairs, batch_size: int = 32):
        import torch

        scores: list[float] = []
        for start in range(0, len(pairs), max(1, int(batch_size))):
            chunk = pairs[start : start + batch_size]
            queries = [q for q, _ in chunk]
            docs = [d for _, d in chunk]
            batch = self.tokenizer(
                queries,
                docs,
                padding=True,
                truncation="only_second",
                max_length=self.max_length,
                return_tensors="pt",
            ).to(self.device)
            with torch.inference_mode():
                logits = self.model(**batch).logits.view(-1)
            scores.extend(float(value) for value in logits.float().cpu())
        return scores

    def window_inputs(self, pairs):
        """Keep the model's positional limit; cover long documents with overlap."""
        if not pairs or len(pairs) > 128 or any(len(q) > 4000 or len(d) > 32000 for q, d in pairs):
            raise ValueError("Windowed reranking input exceeds its bounded request size")
        query_lengths = self.tokenizer([q for q, _ in pairs], add_special_tokens=False, truncation=False)["input_ids"]
        special_count = self.tokenizer.num_special_tokens_to_add(pair=True)
        if any(len(ids) + special_count + 64 >= self.max_length for ids in query_lengths):
            raise ValueError("Query leaves insufficient space for document windows")
        encoded = self.tokenizer(
            [q for q, _ in pairs], [d for _, d in pairs], padding=True,
            truncation="only_second", max_length=self.max_length, stride=64,
            return_overflowing_tokens=True, return_tensors="pt",
        )
        mapping = encoded.pop("overflow_to_sample_mapping").tolist()
        counts = [0] * len(pairs)
        for index in mapping:
            if type(index) is not int or not 0 <= index < len(pairs):
                raise ValueError("Invalid tokenizer window mapping")
            counts[index] += 1
        if any(count < 1 or count > 8 for count in counts):
            raise ValueError("Document exceeds the windowed reranking limit; use shorter chunks")
        lengths = _lengths(encoded)
        if max(lengths) > self.max_length:
            raise ValueError("Tokenizer window exceeds the model input limit")
        observed = {
            "policy": "bge-sliding-max-v1", "applied": True,
            "document_count": len(pairs), "window_count": len(mapping),
            "documents_windowed": sum(c > 1 for c in counts),
            "documents_fully_covered": len(pairs), "capped_documents": 0,
            "max_windows_per_document": 8, "stride": 64,
            "max_pair_tokens_observed": max(lengths), "input_limit": self.max_length,
            "encoded_tokens_including_overlap_and_repeated_query": sum(lengths),
        }
        return encoded, mapping, observed

    def predict_windowed(self, pairs, batch_size: int = 16):
        encoded, mapping, observed = self.window_inputs(pairs)
        scores = [float("-inf")] * len(pairs)
        step = max(1, int(batch_size))
        for start in range(0, len(mapping), step):
            batch = {key: value[start:start + step].to(self.device) for key, value in encoded.items()}
            with _torch_runtime().inference_mode():
                logits = self.model(**batch).logits.view(-1).float().cpu().tolist()
            if len(logits) != len(mapping[start:start + step]):
                raise ValueError("Window scorer returned an invalid result count")
            for offset, score in enumerate(logits):
                if not math.isfinite(float(score)):
                    raise ValueError("Window scorer returned a non-finite score")
                index = mapping[start + offset]
                scores[index] = max(scores[index], float(score))
        return scores, observed


def _load_reranker():
    with _LOAD_LOCK:
        return _build_reranker()


def _build_reranker():
    """Load the cross-encoder on the GPU (transformers path, see class docstring)."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    path = RERANK_MODEL or RERANK_NAME
    started = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(path)
    device = _model_device()
    options = {}
    if device.startswith("cuda") and RERANK_NAME == "bge-reranker-base":
        options["torch_dtype"] = torch.float16
    model = AutoModelForSequenceClassification.from_pretrained(path, **options)
    model.eval()
    if device.startswith("cuda"):
        model = model.half().to(device)
    else:
        model = model.to(DEVICE)
    logger.info("loaded reranker %s on %s in %.1fs", RERANK_NAME, DEVICE, time.perf_counter() - started)
    return _TransformersReranker(model, tokenizer, DEVICE, RERANK_MAX_LENGTH)


async def _get_reranker():
    global _reranker_loading
    if _reranker is None:
        async with _rerank_lock:
            if _reranker is None:
                if _reranker_loading is None or _reranker_loading.done():
                    async def load_once():
                        global _reranker
                        _reranker = await asyncio.to_thread(_load_reranker)
                        return _reranker
                    _reranker_loading = asyncio.create_task(load_once())
                    _reranker_loading.add_done_callback(_observe_load)
                pending = _reranker_loading
            else:
                return _reranker
        await asyncio.shield(pending)
    return _reranker


def _identity_logits(scores):
    return scores


def _score_pairs(query, documents):
    return _score_request(query, documents, False)[0]


def _score_request(query, documents, diagnostics):
    pairs = [(query, doc) for doc in documents]
    with _gpu_lock:
        observed = _sample_diagnostics(_rerank_diagnostics, query, documents) if diagnostics else _not_sampled()
        raw = _reranker.predict(pairs, batch_size=RERANK_BATCH)
        _release_cuda_cache()
    return [float(value) for value in raw], observed


def _score_window_request(query, documents, diagnostics):
    with _gpu_lock:
        reference = _sample_diagnostics(_rerank_diagnostics, query, documents) if diagnostics else _not_sampled()
        scores, windows = _reranker.predict_windowed([(query, doc) for doc in documents], batch_size=RERANK_BATCH)
        _release_cuda_cache()
    return scores, reference, windows


async def _preload_all(embed_on=True, rerank_on=True):
    for enabled, getter, name in [(embed_on, _get_model, 'embedding'), (rerank_on, _get_reranker, 'reranker')]:
        if enabled:
            try:
                await getter()
            except Exception:
                logger.exception("%s preload failed; it will be retried on first request", name)


@app.on_event("startup")
async def _preload_models() -> None:
    # Loading the embedding model takes ~14 s on this machine. Doing it at service
    # start (in the background) overlaps it with the DeepTutor backend boot, so the
    # first search of the day does not pay for it.
    embed_on = os.getenv("LOCAL_EMBED_PRELOAD", "1").strip() != "0"
    rerank_on = os.getenv("LOCAL_RERANK_PRELOAD", "1").strip() != "0"
    if embed_on or rerank_on:
        asyncio.create_task(_preload_all(embed_on, rerank_on))


@app.post("/v1/rerank")
async def rerank(body: RerankRequest) -> dict:
    if not body.query or not documents_ok(body.documents):
        raise HTTPException(status_code=400, detail="query and documents are required")
    await _get_reranker()
    started = time.perf_counter()
    windows = {"applied": False}
    if body.windowing:
        if RERANK_NAME != "bge-reranker-base":
            raise HTTPException(status_code=422, detail={"code": "windowing_unsupported"})
        try:
            logits, diagnostics, windows = await asyncio.to_thread(_score_window_request, body.query, body.documents, body.diagnostics)
        except (ValueError, RuntimeError):
            raise HTTPException(status_code=422, detail={"code": "windowing_input_unavailable"}) from None
    else:
        logits, diagnostics = await asyncio.to_thread(_score_request, body.query, body.documents, body.diagnostics)
    elapsed = time.perf_counter() - started
    logger.info("reranked %d docs in %.2fs (%.1f/s)", len(logits), elapsed, len(logits) / max(elapsed, 1e-6))
    results = [{"index": i, "logit": score, "relevance_score": score} for i, score in enumerate(logits)]
    if body.top_n:
        results = sorted(results, key=lambda item: item["logit"], reverse=True)[: int(body.top_n)]
    return {"model": RERANK_NAME, "results": results, "token_diagnostics": diagnostics,
            "token_diagnostics_scope": "single_window_reference" if body.windowing else "actual_single_window",
            "windowing": windows}


class TokenDiagnosticsRequest(BaseModel):
    target: Literal["embedding", "rerank"]
    texts: list[str]
    query: str | None = None
    input_type: Literal["search_query", "search_document"] | None = None
    windowing: bool = False


def _diagnose_only(body):
    with _gpu_lock:
        if body.target == "embedding":
            return _embedding_diagnostics(body.texts, body.input_type)
        if body.windowing:
            if RERANK_NAME != "bge-reranker-base":
                raise ValueError("Windowing unsupported")
            return _reranker.window_inputs([(body.query, text) for text in body.texts])[2]
        return _rerank_diagnostics(body.query, body.texts)


@app.post("/v1/token-diagnostics")
async def token_diagnostics(body: TokenDiagnosticsRequest) -> dict:
    """Observe loaded tokenizers only: no weight loading or model forward."""
    if not body.texts:
        raise HTTPException(status_code=400, detail="texts must be nonempty")
    if body.target == "embedding" and _model is None:
        raise HTTPException(status_code=503, detail="Embedding tokenizer is not loaded")
    if body.target == "rerank" and _reranker is None:
        raise HTTPException(status_code=503, detail="Reranker tokenizer is not loaded")
    if body.target == "rerank" and not body.query:
        raise HTTPException(status_code=400, detail="Rerank diagnostics require a query")
    try:
        observed = await asyncio.to_thread(_diagnose_only, body)
    except Exception as exc:
        # Tokenizer exceptions can contain source text. Neither return nor log
        # exception messages/tracebacks from this diagnostic-only endpoint.
        logger.warning("Token diagnostics failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=422, detail="Token diagnostics unavailable for these inputs") from None
    return {"target": body.target, "forward_performed": False, "token_diagnostics": observed}


def documents_ok(documents) -> bool:
    return isinstance(documents, (list, tuple)) and len(documents) > 0


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
