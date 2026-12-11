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
LOCAL_EMBED_MAX_TOKENS truncation, default 1024 (DeepTutor chunks are <= 1024)
LOCAL_EMBED_BATCH      texts per forward pass, default 32
LOCAL_EMBED_DEVICE     cuda / cpu override
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time

import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("local-embed")

MODEL_PATH = os.getenv("LOCAL_EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")
MODEL_NAME = os.getenv("LOCAL_EMBED_NAME", "qwen3-embedding-0.6b")
HOST = os.getenv("LOCAL_EMBED_HOST", "127.0.0.1")
PORT = int(os.getenv("LOCAL_EMBED_PORT", "8123"))
MAX_TOKENS = int(os.getenv("LOCAL_EMBED_MAX_TOKENS", "1024"))
BATCH = int(os.getenv("LOCAL_EMBED_BATCH", "32"))
DEVICE = os.getenv("LOCAL_EMBED_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")

app = FastAPI(title="local-embed", version="1.0")
_model = None
_model_lock = asyncio.Lock()
# One forward pass at a time: DeepTutor fires several request batches concurrently,
# and letting them overlap multiplies activation memory on an 8 GB card (it ended in
# CUDA OOM + WDDM paging, which slowed embedding down ~20x).
_gpu_lock = threading.Lock()
# Model construction must not overlap: two concurrent HF loads race on the
# low_cpu_mem_usage path and die with "Cannot copy out of meta tensor".
_LOAD_LOCK = threading.Lock()
# Hand memory back once the caching allocator holds far more than this model needs.
_EMPTY_CACHE_ABOVE_BYTES = 3 * 1024**3


def _load():
    global _model
    from sentence_transformers import SentenceTransformer

    started = time.perf_counter()
    with _LOAD_LOCK:
        # Build on CPU and move afterwards: constructing directly on CUDA trips
        # transformers' meta-tensor path in this torch/ST combination.
        model = SentenceTransformer(MODEL_PATH, device="cpu")
        if DEVICE.startswith("cuda"):
            model = model.to(DEVICE).half()
    model.max_seq_length = MAX_TOKENS
    logger.info("loaded %s on %s in %.1fs", MODEL_NAME, DEVICE, time.perf_counter() - started)
    return model


async def _get_model():
    global _model
    if _model is None:
        async with _model_lock:
            if _model is None:
                _model = await asyncio.to_thread(_load)
    return _model


def _encode(texts: list[str]) -> list[list[float]]:
    with _gpu_lock:
        vecs = _model.encode(
            texts,
            batch_size=BATCH,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        _release_cuda_cache()
    return vecs.astype("float32").tolist()


def _release_cuda_cache() -> None:
    if not DEVICE.startswith("cuda"):
        return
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


@app.get("/health")
async def health() -> dict:
    return {
        "ok": True,
        "model": MODEL_NAME,
        "device": DEVICE,
        "loaded": _model is not None,
        "dim": (int(_model.get_sentence_embedding_dimension()) if _model is not None else None),
        "rerank_model": RERANK_NAME,
        "rerank_loaded": _reranker is not None,
        "rerank_backend": type(_reranker).__name__ if _reranker is not None else None,
    }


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
    vectors = await asyncio.to_thread(_encode, texts)
    elapsed = time.perf_counter() - started
    logger.info("embedded %d texts in %.2fs (%.1f/s)", len(texts), elapsed, len(texts) / max(elapsed, 1e-6))

    return {
        "object": "list",
        "model": body.model or MODEL_NAME,
        "data": [
            {"object": "embedding", "index": i, "embedding": vec}
            for i, vec in enumerate(vectors)
        ],
        "usage": {"prompt_tokens": sum(len(t) // 4 for t in texts), "total_tokens": sum(len(t) // 4 for t in texts)},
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

_reranker = None
_rerank_lock = asyncio.Lock()


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int | None = None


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


def _load_reranker():
    with _LOAD_LOCK:
        return _build_reranker()


def _build_reranker():
    """Load the cross-encoder on the GPU (transformers path, see class docstring)."""
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    import torch

    path = RERANK_MODEL or RERANK_NAME
    started = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(path)
    model = AutoModelForSequenceClassification.from_pretrained(path)
    model.eval()
    if DEVICE.startswith("cuda"):
        model = model.to(DEVICE).half()
    else:
        model = model.to(DEVICE)
    logger.info("loaded reranker %s on %s in %.1fs", RERANK_NAME, DEVICE, time.perf_counter() - started)
    return _TransformersReranker(model, tokenizer, DEVICE, RERANK_MAX_LENGTH)


def _load_reranker_safe():
    global _reranker
    try:
        _reranker = _load_reranker()
    except Exception:  # pragma: no cover - keep the service usable without it
        logger.exception("reranker preload failed; it will be retried on first request")


async def _get_reranker():
    global _reranker
    if _reranker is None:
        async with _rerank_lock:
            if _reranker is None:
                _reranker = await asyncio.to_thread(_load_reranker)
    return _reranker


def _identity_logits(scores):
    return scores


def _score_pairs(query, documents):
    pairs = [(query, doc) for doc in documents]
    with _gpu_lock:
        raw = _reranker.predict(pairs, batch_size=BATCH)
        _release_cuda_cache()
    return [float(value) for value in raw]


def _load_model_safe():
    global _model
    try:
        _model = _load()
    except Exception:  # pragma: no cover - keep the service usable without it
        logger.exception("embedding preload failed; it will be retried on first request")


def _preload_all() -> None:
    _load_model_safe()
    _load_reranker_safe()


@app.on_event("startup")
async def _preload_models() -> None:
    # Loading the embedding model takes ~14 s on this machine. Doing it at service
    # start (in the background) overlaps it with the DeepTutor backend boot, so the
    # first search of the day does not pay for it.
    embed_on = os.getenv("LOCAL_EMBED_PRELOAD", "1").strip() != "0"
    rerank_on = os.getenv("LOCAL_RERANK_PRELOAD", "1").strip() != "0"
    if embed_on and rerank_on:
        asyncio.create_task(asyncio.to_thread(_preload_all))
    elif embed_on:
        asyncio.create_task(asyncio.to_thread(_load_model_safe))
    elif rerank_on:
        asyncio.create_task(asyncio.to_thread(_load_reranker_safe))


@app.post("/v1/rerank")
async def rerank(body: RerankRequest) -> dict:
    if not body.query or not documents_ok(body.documents):
        raise HTTPException(status_code=400, detail="query and documents are required")
    await _get_reranker()
    started = time.perf_counter()
    logits = await asyncio.to_thread(_score_pairs, body.query, body.documents)
    elapsed = time.perf_counter() - started
    logger.info("reranked %d docs in %.2fs (%.1f/s)", len(logits), elapsed, len(logits) / max(elapsed, 1e-6))
    results = [{"index": i, "logit": score, "relevance_score": score} for i, score in enumerate(logits)]
    if body.top_n:
        results = sorted(results, key=lambda item: item["logit"], reverse=True)[: int(body.top_n)]
    return {"model": RERANK_NAME, "results": results}


def documents_ok(documents) -> bool:
    return isinstance(documents, (list, tuple)) and len(documents) > 0


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
