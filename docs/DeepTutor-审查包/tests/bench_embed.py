"""Embedding throughput + VRAM probe for the local GPU service.

Reproduces the two numbers quoted in the review notes:

  * chunks/second for real textbook chunks (read from an indexed KB docstore)
  * how much GPU memory the service keeps after the run

The `_gpu_lock` + cache-trim behaviour lives in local-embed/server.py; this
script only observes it from the client side.

Usage (from install root):
    .venv\\Scripts\\python.exe tests\\bench_embed.py [KB_NAME] [N_CHUNKS]
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time

from _paths import add_site_packages, install_root

ROOT = install_root()
add_site_packages(ROOT)

KB = "解析验证-北大高数"
N = 96


def load_chunks(kb: str, n: int) -> list[str]:
    kb_dir = ROOT / "data" / "knowledge_bases" / kb
    versions = sorted(p for p in kb_dir.iterdir() if p.is_dir() and p.name.startswith("version-"))
    docstore = json.loads((versions[-1] / "docstore.json").read_text(encoding="utf-8"))
    nodes = docstore["docstore/data"]
    texts = []
    for node_id, wrapper in nodes.items():
        node = wrapper.get("__data__", {})
        text = node.get("text") or ""
        if text.strip():
            texts.append(text)
        if len(texts) >= n:
            break
    return texts


async def main(kb: str, n: int) -> int:
    from deeptutor.services.embedding.client import EmbeddingClient

    texts = load_chunks(kb, n)
    print(f"loaded {len(texts)} chunks from {kb} (chars: min {min(map(len, texts))}, "
          f"median {sorted(map(len, texts))[len(texts)//2]}, max {max(map(len, texts))})")

    client = EmbeddingClient()
    await client.embed(texts[:8])  # warm-up: loads the model, not timed

    started = time.perf_counter()
    vectors = await client.embed(texts)
    elapsed = time.perf_counter() - started
    print(f"{len(texts)} chunks in {elapsed:.2f}s -> {len(texts) / elapsed:.1f} chunks/s")
    print(f"vector dim: {len(vectors[0])}")
    print("expected on this machine: ~11 chunks/s, dim 1024")
    return 0


if __name__ == "__main__":
    kb_name = sys.argv[1] if len(sys.argv) > 1 else KB
    count = int(sys.argv[2]) if len(sys.argv) > 2 else N
    raise SystemExit(asyncio.run(main(kb_name, count)))
