#!/usr/bin/env python
"""Route cross-encoder reranking to the local embedding service.

The RAG pipeline loads `sentence_transformers.CrossEncoder` in-process. On this
machine that costs ~13 s of imports the first time it happens (torch 3.9 s +
transformers 4.5 s + sentence-transformers 6.7 s) and it happens *during the
first search*, which is exactly what the start-up splash is waiting for.

The local embedding service (`local-embed/server.py`, :8123) already holds torch
and sentence-transformers, so it can serve the reranker too via
`POST /v1/rerank`. This patch appends an override of `rerank_nodes()` that posts
the candidate pairs there and only falls back to the in-process cross-encoder if
the service is unreachable or misbehaves.

The override is *appended* to the module (it wraps the original function), so it
composes with the rerank_gpu / rerank_truncation patches instead of fighting
them for the same anchors.

Usage:
    python apply-rerank-remote-patch.py [--check] [--revert] [--home PATH]
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil

MARKER = "# DEEPTUTOR_PATCH: rerank_remote"

BLOCK = '''

# DEEPTUTOR_PATCH: rerank_remote
# Reranking is served by the local embedding service (POST /v1/rerank) so the app
# process never has to import torch / transformers / sentence-transformers.
# Falls back to the in-process cross-encoder when the service is unreachable.
_ORIGINAL_RERANK_NODES = rerank_nodes
_RERANK_REMOTE_DEFAULT = "http://127.0.0.1:8123/v1/rerank"


def remote_rerank_enabled() -> bool:
    return os.getenv("DEEPTUTOR_RERANK_REMOTE", "1").strip() != "0"


def remote_rerank_url() -> str:
    return os.getenv("DEEPTUTOR_RERANK_URL", "").strip() or _RERANK_REMOTE_DEFAULT


def _remote_rerank_logits(url: str, query: str, documents: list[str], model_name: str) -> list[float]:
    import json
    import urllib.request

    payload = json.dumps({"query": query, "documents": documents, "model": model_name}).encode("utf-8")
    request = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    timeout = float(os.getenv("DEEPTUTOR_RERANK_TIMEOUT", "60"))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    results = sorted(body.get("results") or [], key=lambda item: int(item["index"]))
    return [float(item.get("logit", item.get("relevance_score", 0.0))) for item in results]


def rerank_nodes(
    query: str,
    nodes: list[Any],
    *,
    top_k: int,
    model_name: str,
    loader: Callable[[str], Any] | None = None,
) -> list[Any]:
    """Rerank via the local service first; fall back to the in-process model."""
    requested = max(1, int(top_k))
    if not query or not nodes or not model_name:
        return nodes[:requested]

    if remote_rerank_enabled():
        url = remote_rerank_url()
        try:
            documents = [node.node.get_content(metadata_mode=MetadataMode.LLM) for node in nodes]
            logits = _remote_rerank_logits(url, query, documents, model_name)
            if len(logits) != len(nodes):
                raise ValueError(
                    "remote reranker returned %d scores for %d candidates" % (len(logits), len(nodes))
                )
            ranked = sorted(
                ((index, score) for index, score in enumerate(logits) if math.isfinite(score)),
                key=lambda item: item[1],
                reverse=True,
            )[:requested]
            return [
                NodeWithScore(node=nodes[index].node, score=_sigmoid(score))
                for index, score in ranked
            ]
        except Exception as exc:
            logger.warning(
                "remote reranker at %s unusable (%s); falling back to the in-process cross-encoder",
                url,
                exc,
            )

    return _ORIGINAL_RERANK_NODES(
        query, nodes, top_k=top_k, model_name=model_name, loader=loader
    )
'''

TARGET_REL = pathlib.Path(".venv/Lib/site-packages/deeptutor/services/rag/pipelines/llamaindex/rerank.py")


def _home_root(override: str | None) -> pathlib.Path:
    if override:
        return pathlib.Path(override).expanduser().resolve()
    env = os.environ.get("DEEPTUTOR_HOME")
    if env:
        return pathlib.Path(env).expanduser().resolve()
    return pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report status only")
    parser.add_argument("--revert", action="store_true", help="remove the appended override")
    parser.add_argument("--home", default=None, help="DeepTutor install root (default: auto)")
    args = parser.parse_args()

    target = _home_root(args.home) / TARGET_REL
    if not target.exists():
        print(f"target missing: {target}")
        return 1

    source = target.read_text(encoding="utf-8")
    applied = MARKER in source

    if args.check:
        print(f"rerank-remote patch: {'applied' if applied else 'not applied'}")
        return 0 if applied else 1

    if args.revert:
        if not applied:
            print("not applied — nothing to revert")
            return 0
        head = source.split(MARKER, 1)[0]
        target.write_text(head.rstrip() + "\n", encoding="utf-8")
        print(f"reverted {target.name} (remote rerank override removed)")
        return 0

    if applied:
        print("already patched")
        return 0

    anchor = "# DEEPTUTOR_PATCH: rerank_gpu"
    if anchor not in source:
        print("rerank_gpu patch is missing — apply it first (this patch wraps its function)")
        return 1

    backup = target.with_name(target.name + ".orig-rerank_remote")
    if not backup.exists():
        shutil.copy2(target, backup)

    target.write_text(source.rstrip() + BLOCK + "\n", encoding="utf-8")
    print(f"patched {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
