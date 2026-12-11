# [perf] Long-running local embedding server grows to 7.4 GB VRAM, then OOMs and slows 20x

> This issue is about the *local embedding service* side (an OpenAI-compatible
> server the deployment talks to over HTTP), not about DeepTutor's own process.
> It is included here because the symptoms surface as DeepTutor failures
> (`EmbeddingProviderError: ... HTTP 500`) and as "retrieval got slower over the
> day", which is easy to misattribute to DeepTutor.

## Symptoms

1. After several hours of use, `POST /v1/embeddings` starts returning HTTP 500:

   ```
   torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 162.00 MiB.
   GPU 0 has a total capacity of 8.00 GiB of which 0 bytes is free...
   Of the allocated memory 12.67 GiB is allocated by PyTorch,
   and 1.77 GiB is reserved by PyTorch but unallocated.
   ```

2. Before it fails outright, throughput collapses: 11 chunks/s -> 0.3 chunks/s.

3. `nvidia-smi` shows the service holding ~7.4 GB of the 8 GB card; stopping the
   service frees it all (7425 MiB -> 434 MiB).

## Why

Two multiplying effects on a small (8 GB, WDDM) GPU:

- **Concurrent request batches.** DeepTutor issues several embedding batches in
  parallel (`DEEPTUTOR_EMBED_CONCURRENCY`, default 4). Each in-flight batch runs
  its own forward pass, so activation memory is multiplied by the concurrency
  factor; with batch 32 x 1024 tokens that is enough to exhaust the card.
- **Caching-allocator retention.** PyTorch keeps freed blocks; over a long run
  with many distinct sequence lengths the reserved pool grows far beyond what the
  model needs (2 GB model -> 12.67 GB allocated) and never returns to the driver.
  Under WDDM this also spills into shared system memory, which is what makes the
  "slow before it dies" phase so bad.

## Fix used here

`local-embed/server.py`:

```python
_gpu_lock = threading.Lock()          # serialize forward passes
_EMPTY_CACHE_ABOVE_BYTES = 3 * 1024**3

def _encode(texts):
    with _gpu_lock:
        vecs = _model.encode(texts, batch_size=BATCH, ...)
        _release_cuda_cache()
    return vecs.astype("float32").tolist()

def _release_cuda_cache():
    reserved = torch.cuda.memory_reserved()
    if reserved > _EMPTY_CACHE_ABOVE_BYTES:
        torch.cuda.empty_cache()
```

Plus `LOCAL_EMBED_BATCH=16` (server side) and `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`.

## Measured effect

| | before | after |
|---|---|---|
| service VRAM after a 96-chunk run | 7.4 GB (then OOM) | 2.0–2.1 GB |
| throughput, 96 real chunks | 0.3–2 chunks/s | 11.2 chunks/s (stable over repeated runs) |
| reindex of a 328-chunk KB | OOM | embedding phase 21 s |

## Suggested upstream improvement (DeepTutor side)

- When the embedding endpoint is `localhost`/`127.0.0.1`, default
  `DEEPTUTOR_EMBED_CONCURRENCY` to 1 instead of 4: for a single local GPU,
  concurrency buys nothing and only multiplies memory.
- Consider surfacing GPU memory pressure (e.g. a warning when the provider is
  local and `torch.cuda.memory_reserved()` keeps growing) so users do not debug
  it as a retrieval-quality problem.
