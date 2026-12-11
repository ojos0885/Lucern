"""Search latency + quality probe.

Measures exactly what the two performance patches are supposed to fix:

  * warm search latency (reranker + first-stage retrieval + query embedding)
  * the SSL-context tax: how long a bare HTTP POST to the local embedding
    service takes versus going through DeepTutor's EmbeddingClient
  * top-1 score / page for a known query, as a quality guard

Usage (project venv python, from the install root):
    .venv\\Scripts\\python.exe tests\\bench_search.py [KB_NAME]

Default KB is "解析验证-北大高数". Times are medians of 5 warm runs.
"""

from __future__ import annotations

import asyncio
import pathlib
import statistics
import sys
import time
import urllib.request

from _paths import add_site_packages, install_root

ROOT = install_root()
add_site_packages(ROOT)

QUERY = "定理 5.3 的条件是什么？"
EMBED_URL = "http://127.0.0.1:8123/v1/embeddings"


def bare_http_embed(text: str) -> float:
    import json

    body = json.dumps({"input": [text], "model": "qwen3-embedding-0.6b"}).encode()
    req = urllib.request.Request(EMBED_URL, data=body, headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        r.read()
    return time.perf_counter() - started


async def main(kb: str) -> int:
    from deeptutor.services.embedding.client import EmbeddingClient
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.rag.service import RAGService

    service = RAGService(kb_base_dir=str(get_path_service().get_knowledge_bases_root()), provider="llamaindex")

    print("warming up (loads the reranker on first call)...")
    started = time.perf_counter()
    await service.search("预热", kb)
    print(f"cold search: {time.perf_counter() - started:.2f}s")

    search_times = []
    result = None
    for _ in range(5):
        started = time.perf_counter()
        result = await service.search(QUERY, kb)
        search_times.append(time.perf_counter() - started)
    print("warm search:", " ".join(f"{t:.3f}" for t in search_times),
          f"median {statistics.median(search_times):.3f}s")

    bare = [bare_http_embed(QUERY) for _ in range(5)]
    print(f"bare HTTP embedding: median {statistics.median(bare) * 1000:.0f} ms")

    client = EmbeddingClient()
    started = time.perf_counter()
    await client.embed([QUERY])
    print(f"EmbeddingClient.embed: {time.perf_counter() - started:.3f}s "
          "(should be close to bare HTTP; if it is ~0.8s the SSL-context patch is missing)")

    top = result["sources"][0]
    print(f"top-1 score={top['score']} page={top.get('page')}")
    print("expected: score≈0.9948 page=36 for KB", kb)
    return 0


if __name__ == "__main__":
    kb_name = sys.argv[1] if len(sys.argv) > 1 else "解析验证-北大高数"
    raise SystemExit(asyncio.run(main(kb_name)))
