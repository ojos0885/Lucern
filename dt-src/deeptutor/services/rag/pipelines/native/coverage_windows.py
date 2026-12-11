"""Query-independent, verbatim paragraph coverage before semantic reranking."""

from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
from threading import RLock

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

from .passage_windows import _count, _source_spans, markdown_blocks
from .source_context import format_source_context


def source_window_node(page, start, end, body, tokens, seed_ids):
    """Build one verifiable span with the same stable identity as page coverage."""
    meta = deepcopy(page.metadata)
    meta["evidence_window"] = {
        "schema": "indexed-source-window-v1",
        "source_parts": [
            deepcopy(p)
            for p in page.parts
            if p["start_char_idx"] < end and p["end_char_idx"] > start
        ],
        "source_start_char_idx": start,
        "source_end_char_idx": end,
        "source_text_sha256": hashlib.sha256(body.encode()).hexdigest(),
        "seed_node_ids": list(seed_ids),
        "reference_tokens_with_header": tokens,
        "original_page_complete": False,
        "source_basis": "verified_indexed_parent"
        if page.parent_text_verified
        else "verified_indexed_child_span",
        "parent_node_id": page.identity[-2],
        "parent_content_hash": page.identity[-1],
        "parent_text_verified": page.parent_text_verified,
    }
    identity = json.dumps(
        [page.identity, start, end, body], ensure_ascii=False, sort_keys=True
    )
    return TextNode(
        id_="source-window-" + hashlib.sha256(identity.encode()).hexdigest(),
        text=body,
        metadata=meta,
        excluded_embed_metadata_keys=list(meta),
        excluded_llm_metadata_keys=list(meta),
    )


def coverage_windows(page, counter, *, token_limit=1024, max_windows=8):
    """Cover every complete paragraph, with one paragraph overlap when it fits."""
    if type(token_limit) is not int or not 128 <= token_limit <= 2048:
        raise ValueError("Invalid reference token limit")
    if type(max_windows) is not int or not 1 <= max_windows <= 8:
        raise ValueError("Invalid page window limit")
    output = []
    for source_start, text in _source_spans(page):
        blocks, issue = markdown_blocks(text)
        if issue:
            return [], [issue]
        start = 0
        while start < len(blocks):
            best = None
            for end in range(start, len(blocks)):
                lo, hi = blocks[start][0], blocks[end][1]
                body = text[lo:hi]
                if len(body) > 6000:
                    break
                tokens = _count(counter, format_source_context(body, page.metadata, position=1))
                if tokens > token_limit:
                    break
                best = (end, lo, hi, body, tokens)
            if best is None:
                return [], ["atomic_block_exceeds_window_budget"]
            end, lo, hi, body, tokens = best
            output.append(
                {
                    "start": source_start + lo,
                    "end": source_start + hi,
                    "text": body,
                    "tokens": tokens,
                }
            )
            if len(output) > max_windows:
                return [], ["page_window_limit_exceeded"]
            if end == len(blocks) - 1:
                break
            next_start = end + 1
            if end > start:
                overlap_body = text[blocks[end][0] : blocks[end + 1][1]]
                if (
                    len(overlap_body) <= 6000
                    and _count(
                        counter, format_source_context(overlap_body, page.metadata, position=1)
                    )
                    <= token_limit
                ):
                    next_start = end
            start = next_start
    return output, []


class CoverageWindowBuilder:
    def __init__(self, catalog, counter, *, cache_pages=128):
        if type(cache_pages) is not int or not 0 <= cache_pages <= 128:
            raise ValueError("Invalid page cache bound")
        self.catalog, self.counter = catalog, counter
        self.cache_pages = cache_pages
        self._cache = OrderedDict()
        self._lock = RLock()
        self.cache_hits = self.cache_misses = 0

    def _windows(self, page, token_limit, max_windows):
        with self._lock:
            return self._cached_windows(page, token_limit, max_windows)

    def _cached_windows(self, page, token_limit, max_windows):
        key = (page.node_id, token_limit, max_windows)
        if key in self._cache:
            self.cache_hits += 1
            self._cache.move_to_end(key)
            return self._cache[key]
        self.cache_misses += 1
        value = coverage_windows(
            page, self.counter, token_limit=token_limit, max_windows=max_windows
        )
        if self.cache_pages:
            self._cache[key] = value
            while len(self._cache) > self.cache_pages:
                self._cache.popitem(last=False)
        return value

    def build(self, hits, *, page_limit=12, windows_per_page=8, window_token_limit=1024):
        if any(type(v) is not int for v in [page_limit, windows_per_page, window_token_limit]):
            raise ValueError("Window limits must be integers")
        if (
            not 1 <= page_limit <= 12
            or not 1 <= windows_per_page <= 8
            or not 128 <= window_token_limit <= 2048
        ):
            raise ValueError("Invalid window limits")
        if len(hits) > 100:
            raise ValueError("Unbounded recall pool")
        buckets, fallback, notes = {}, [], {}
        for hit in hits:
            page, reason = self.catalog.resolve(hit.node)
            if page is None:
                fallback.append({"node_id": hit.node.node_id, "reason": reason})
                continue
            if page.node_id not in buckets and len(buckets) >= page_limit:
                continue
            bucket = buckets.setdefault(
                page.node_id, {"page": page, "seeds": [], "score": hit.score}
            )
            if hit.node.node_id not in bucket["seeds"]:
                bucket["seeds"].append(hit.node.node_id)
        output = []
        for key, bucket in buckets.items():
            page = bucket["page"]
            proposals, issues = self._windows(page, window_token_limit, windows_per_page)
            notes[key] = {
                "selected_windows": len(proposals),
                "issues": issues,
                "parent_text_verified": page.parent_text_verified,
                "all_available_paragraphs_covered": bool(proposals) and not issues,
            }
            if not proposals:
                fallback.append(
                    {
                        "node_id": key,
                        "reason": "no_complete_bounded_page_coverage",
                        "issues": issues,
                    }
                )
            for proposal in proposals:
                start, end, body = proposal["start"], proposal["end"], proposal["text"]
                node = source_window_node(page, start, end, body, proposal["tokens"], bucket["seeds"])
                output.append(NodeWithScore(node=node, score=bucket["score"]))
        return output, {
            "policy": "verbatim-complete-paragraph-coverage-v1",
            "source_pages": len(buckets),
            "candidate_windows": len(output),
            "window_reference_token_limit": window_token_limit,
            "page_diagnostics": notes,
            "fallback_reasons": fallback,
            "requires_original_retrieval_fallback": bool(fallback),
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "formula_compaction": False,
            "indexed_nodes_changed": False,
        }
