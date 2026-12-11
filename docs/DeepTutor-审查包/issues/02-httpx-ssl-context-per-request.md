# [perf] Every embedding request rebuilds the httpx SSL context (~0.8 s on Windows)

## Summary

On Windows, every call to `EmbeddingClient.embed()` / `_get_query_embedding()`
constructs a fresh `httpx.AsyncClient`, which re-creates an SSL context and
re-loads the CA bundle. Measured cost: **~0.8 s per request**, regardless of how
small the payload is. For a local OpenAI-compatible embedding server (HTTP, no
TLS needed at all) this is pure overhead, and it dominates both query latency
and ingestion throughput.

## Environment

- deeptutor 1.6.15, Windows 11 26200, Python 3.13.1
- `httpx 0.28.1`, `certifi 2026.10.23`
- Embedding endpoint: `http://127.0.0.1:8123/v1/embeddings` (custom provider,
  normalised to `vllm` binding)

## Reproduction

```python
import time, asyncio
from deeptutor.services.embedding.client import EmbeddingClient

c = EmbeddingClient()
async def main():
    t = time.perf_counter(); await c.embed(["hello"]); print(time.perf_counter() - t)
asyncio.run(main())          # ~0.85 s
```

Bare HTTP against the same endpoint returns in ~0.06 s, so the payload is not
the problem.

cProfile of the slow path:

```
httpx/_client.py:1353      AsyncClient.__init__
httpx/_transports/default.py:280  AsyncHTTPTransport.__init__
httpx/_config.py:23        create_ssl_context
ssl.py:682                 create_default_context
ssl.py:~710                load_verify_locations          0.816 s  (3 calls x 0.27 s)
```

`AsyncClient(verify=False)` costs 0.001 s and a pre-built `SSLContext` costs
0.000 s, which confirms the CA loading is the whole cost.

## Impact

- Query path: adds ~0.8 s to every knowledge-base search (1.05 s -> 0.21 s after
  the fix).
- Ingestion path: adds ~0.8 s per embedding batch, i.e. per 10-32 chunks.

## Suggested fix

Cache the SSL context at module level and reuse it:

```python
_SSL_CONTEXT: ssl.SSLContext | None = None
_SSL_LOCK = threading.Lock()

def _shared_ssl_context() -> ssl.SSLContext | None:
    global _SSL_CONTEXT
    if _SSL_CONTEXT is None:
        with _SSL_LOCK:
            if _SSL_CONTEXT is None:
                _SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
    return _SSL_CONTEXT

def _ssl_verify(url: str):
    if disable_ssl_verify_enabled():
        return False
    return _shared_ssl_context() if url.startswith("https://") else False
```

and pass `verify=_ssl_verify(url)` instead of `verify=not disable_ssl_verify_enabled()`.

Even better: keep one `AsyncClient` per (url, timeout) in a small dict instead of
creating a client per call.

## Local workaround used here

`patches/apply-httpx-shared-ssl-patch.py` in this bundle applies exactly the
module-level cache described above to
`deeptutor/services/embedding/adapters/openai_compatible.py`.

Result on this machine: `client.embed` 0.848 s -> 0.063 s (13x), warm search
1.054 s -> 0.213 s (4.9x), retrieval quality unchanged (top-1 0.9948).
