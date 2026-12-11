"""Verbatim query-focused windows over verified, immutable indexed source spans."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
import hashlib
import json
import math
import os
import re
from typing import Any, Callable, Iterable

from deeptutor.services.rag.chunk_types import Document, NodeWithScore, TextNode

from .lexical_tokenizer import tokenize_lexical
from .source_context import format_source_context, physical_page

TokenCounter = Callable[[str], int]
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_IDENTITY_FIELDS = (
    "document_key",
    "source_digest",
    "source_schema_version",
    "page_index",
    "page_count",
    "parser_signature",
    "file_path",
    "page_status",
)
_VISUAL_FIELDS = (
    "visual_asset_id",
    "source_document_id",
    "page",
    "bbox",
    "caption",
    "source_locator",
    "file_name",
    "file_path",
)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _count(counter: TokenCounter, text: str) -> int:
    value = counter(text)
    if type(value) is not int or value < 0:
        raise ValueError("Reference token counter must return a nonnegative integer")
    return value


def _identity(node: Any) -> tuple | None:
    meta = node.metadata
    parent = getattr(node, "source_node", None)
    if (
        physical_page(meta) is None
        or meta.get("page_status") != "searchable"
        or not isinstance(meta.get("parser_signature"), str)
        or not meta["parser_signature"]
        or (meta.get("file_path") is not None and not isinstance(meta["file_path"], str))
        or parent is None
        or not parent.node_id
        or not isinstance(parent.hash, str)
        or not _DIGEST.fullmatch(parent.hash)
    ):
        return None
    if any(meta.get(key) != parent.metadata.get(key) for key in _IDENTITY_FIELDS):
        return None
    return tuple(meta.get(key) for key in _IDENTITY_FIELDS) + (parent.node_id, parent.hash)


@dataclass(frozen=True)
class _Page:
    identity: tuple
    text: str
    metadata: dict
    parts: tuple[dict, ...]
    spans: tuple[tuple[int, int], ...]
    node_id: str
    parent_text_verified: bool = False


class PageEvidenceCatalog:
    """Build once from one authorized index snapshot; never edit indexed nodes."""

    def __init__(
        self,
        documents: Iterable[Any],
        *,
        visual_records: dict | None = None,
        parent_texts: dict[str, str] | None = None,
    ) -> None:
        self.visual_records = deepcopy(visual_records or {})
        self.parent_issues: dict[str, str] = {}
        groups: dict[tuple, list[Any]] = defaultdict(list)
        self._by_node: dict[str, _Page] = {}
        self._by_visual_page: dict[tuple, list[_Page]] = defaultdict(list)
        self.issues: dict[str, str] = {}
        seen = set()
        for node in documents:
            if node.node_id in seen:
                raise ValueError("Duplicate node identity in evidence catalog")
            seen.add(node.node_id)
            identity = _identity(node)
            if identity is not None:
                groups[identity].append(node)
        for identity, nodes in groups.items():
            try:
                page = self._page(identity, nodes)
            except ValueError as exc:
                for node in nodes:
                    self.issues[node.node_id] = str(exc)
                continue
            parent_id = identity[-2]
            if parent_texts is not None and parent_id in parent_texts:
                try:
                    page = self._with_parent_text(page, nodes, parent_texts[parent_id])
                except ValueError as exc:
                    self.parent_issues[parent_id] = str(exc)
            for node in nodes:
                self._by_node[node.node_id] = page
            meta = page.metadata
            path = self._path(meta.get("file_path"))
            if path:
                self._by_visual_page[(meta["source_digest"], meta["page_index"] + 1, path)].append(
                    page
                )

    @staticmethod
    def _with_parent_text(page: _Page, nodes: list[Any], text: str) -> _Page:
        """Bind cached bytes to the actual indexed parent's content hash."""
        if not isinstance(text, str) or not text or len(text) > 64_000:
            raise ValueError("invalid_parent_text")
        parent = nodes[0].source_node
        rebuilt = Document(id_=parent.node_id, text=text, metadata=deepcopy(parent.metadata))
        if rebuilt.hash != parent.hash:
            raise ValueError("parent_content_hash_mismatch")
        if any(text[n.start_char_idx : n.end_char_idx] != n.text for n in nodes):
            raise ValueError("parent_child_offsets_mismatch")
        identity = json.dumps([page.identity, page.parts, text], ensure_ascii=False, sort_keys=True)
        return replace(
            page,
            text=text,
            spans=((0, len(text)),),
            node_id="parent-evidence-" + _sha(identity),
            parent_text_verified=True,
        )

    @staticmethod
    def _path(value: Any) -> str | None:
        if not isinstance(value, str) or not value or not os.path.isabs(value):
            return None
        return os.path.normcase(os.path.normpath(value))

    @staticmethod
    def _page(identity: tuple, nodes: list[Any]) -> _Page:
        if len(nodes) > 32:
            raise ValueError("page_fragment_limit")
        for node in nodes:
            start, end = node.start_char_idx, node.end_char_idx
            if (
                type(start) is not int
                or type(end) is not int
                or start < 0
                or end <= start
                or end - start != len(node.text)
                or end > 200_000
            ):
                raise ValueError("invalid_source_offsets")
        nodes = sorted(
            nodes, key=lambda node: (node.start_char_idx, node.end_char_idx, node.node_id)
        )
        spans: list[tuple[int, int, str]] = []
        for node in nodes:
            start, end, text = node.start_char_idx, node.end_char_idx, node.text
            if spans and start <= spans[-1][1]:
                old_start, old_end, old_text = spans[-1]
                overlap = min(end, old_end) - start
                if old_text[start - old_start : start - old_start + overlap] != text[:overlap]:
                    raise ValueError("conflicting_source_overlap")
                if end > old_end:
                    spans[-1] = (old_start, end, old_text + text[old_end - start :])
            else:
                spans.append((start, end, text))
        text = "\n\n".join(span[2] for span in spans)
        if len(text) > 64_000:
            raise ValueError("page_character_limit")
        parts = tuple(
            {
                "node_id": node.node_id,
                "start_char_idx": node.start_char_idx,
                "end_char_idx": node.end_char_idx,
                "text_sha256": _sha(node.text),
            }
            for node in nodes
        )
        content_identity = json.dumps([identity, parts, text], ensure_ascii=False, sort_keys=True)
        metadata = deepcopy(nodes[0].metadata)
        for key in ("bbox", "visual_asset_id", "source_document_id", "caption", "source_locator"):
            metadata.pop(key, None)
        return _Page(
            identity,
            text,
            metadata,
            parts,
            tuple((s, e) for s, e, _ in spans),
            "page-evidence-" + _sha(content_identity),
        )

    def resolve(self, node: Any) -> tuple[_Page | None, str]:
        page = self._by_node.get(node.node_id)
        if page is not None:
            part = next(part for part in page.parts if part["node_id"] == node.node_id)
            if (
                _identity(node) == page.identity
                and _sha(node.text) == part["text_sha256"]
                and node.start_char_idx == part["start_char_idx"]
                and node.end_char_idx == part["end_char_idx"]
            ):
                return page, "verified_text_page"
            return None, "changed_source_node"
        meta = node.metadata
        path = self._path(meta.get("file_path"))
        if (
            meta.get("content_type") != "source_visual"
            or path is None
            or not isinstance(meta.get("source_document_id"), str)
            or not _DIGEST.fullmatch(meta["source_document_id"])
            or not isinstance(meta.get("visual_asset_id"), str)
            or not _DIGEST.fullmatch(meta["visual_asset_id"])
            or type(meta.get("page")) is not int
            or meta["page"] < 1
        ):
            return None, self.issues.get(node.node_id, "unverified_page")
        record = self.visual_records.get(meta["visual_asset_id"])
        if physical_page(meta, visual_record=record) != meta["page"]:
            return None, "unverified_visual_manifest"
        pages = self._by_visual_page.get((meta["source_document_id"], meta["page"], path), [])
        if len(pages) != 1:
            return None, "ambiguous_or_missing_visual_page"
        return pages[0], "verified_visual_page_link"


def alternating_page_seeds(
    catalog: PageEvidenceCatalog, channels: list[list[Any]], *, page_limit: int = 12
) -> list[Any]:
    """Keep distinct verified pages from each recall channel before reranking."""
    if type(page_limit) is not int or not 1 <= page_limit <= 12:
        raise ValueError("Page limit must be an integer in 1..12")
    if len(channels) > 2 or any(len(group) > 100 for group in channels):
        raise ValueError("Unbounded recall channels")
    selected, seen_nodes, seen_pages = [], set(), set()
    for rank in range(max((len(group) for group in channels), default=0)):
        for group in channels:
            if rank >= len(group):
                continue
            hit = group[rank]
            if hit.node.node_id in seen_nodes:
                continue
            seen_nodes.add(hit.node.node_id)
            page, _ = catalog.resolve(hit.node)
            identity = ("page", page.node_id) if page else ("node", hit.node.node_id)
            if identity in seen_pages:
                continue
            seen_pages.add(identity)
            selected.append(hit)
            if len(selected) == page_limit:
                return selected
    return selected


def _source_spans(page: _Page) -> Iterable[tuple[int, str]]:
    """Return verified parent text or contiguous child spans, without guessed bytes."""
    cursor = 0
    for start, end in page.spans:
        text = page.text[cursor : cursor + end - start]
        if len(text) != end - start:
            raise ValueError("Inconsistent indexed span")
        yield start, text
        cursor += end - start + 2
    if cursor - 2 != len(page.text):
        raise ValueError("Inconsistent page reconstruction")


_MATH_ENV = re.compile(r"\\(begin|end)\{(equation\*?|align\*?|gather\*?|displaymath|math)\}")


def markdown_blocks(text: str) -> tuple[list[tuple[int, int]], str | None]:
    """Find exact paragraph spans without cutting recognized math/code blocks."""
    if len(text) > 64_000:
        return [], "span_character_limit"
    blocks = []
    start = offset = 0
    fence = None
    dollars = False
    inline_math = False
    brackets = False
    environments = []

    def emit(end):
        nonlocal start
        lo, hi = start, end
        while lo < hi and text[lo].isspace():
            lo += 1
        while hi > lo and text[hi - 1].isspace():
            hi -= 1
        if lo < hi:
            blocks.append((lo, hi))
        start = end

    for line in text.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        if fence:
            if marker:
                token, suffix = marker.groups()
                if token[0] == fence[0] and len(token) >= fence[1] and not suffix.strip():
                    fence = None
        elif marker and not (dollars or inline_math or brackets or environments):
            token, _ = marker.groups()
            fence = (token[0], len(token))
        else:
            visible = re.sub(r"(`+)([^`\n]*)\1", "", line)
            for match in re.finditer(r"(?<!\\)(?:\$\$|\$|\\\[|\\\])", visible):
                token = match.group()
                if token == "$$":
                    if inline_math or brackets:
                        return [], "ambiguous_math_delimiter"
                    dollars = not dollars
                elif token == "$":
                    if not dollars and not brackets:
                        inline_math = not inline_math
                elif token == r"\[":
                    if brackets or dollars or inline_math:
                        return [], "ambiguous_math_delimiter"
                    brackets = True
                elif not brackets:
                    return [], "unbalanced_math_delimiter"
                else:
                    brackets = False
            for match in _MATH_ENV.finditer(visible):
                kind, name = match.groups()
                if kind == "begin":
                    environments.append(name)
                elif not environments or environments.pop() != name:
                    return [], "unbalanced_math_environment"
        offset += len(line)
        if not line.strip() and not (fence or dollars or inline_math or brackets or environments):
            emit(offset)
            if len(blocks) > 256:
                return [], "block_count_limit"
    if fence or dollars or inline_math or brackets or environments:
        return [], "unbalanced_math_or_code"
    emit(offset)
    return blocks, None


class PassageWindowBuilder:
    """Prepare corpus-weighted lexical coverage without answer labels or a model."""

    def __init__(self, catalog: PageEvidenceCatalog, counter: TokenCounter):
        self.catalog = catalog
        self.counter = counter
        self.pages = {p.node_id: p for p in catalog._by_node.values()}
        frequency = defaultdict(int)
        for page in self.pages.values():
            for term in set(tokenize_lexical(page.text)):
                frequency[term] += 1
        self.weights = {
            term: math.log1p(len(self.pages) / (1 + n)) for term, n in frequency.items()
        }

    def _windows(self, page: _Page, query_terms: set[str], budget: int):
        proposals = []
        reasons = []
        for source_start, text in _source_spans(page):
            blocks, problem = markdown_blocks(text)
            if problem:
                reasons.append(problem)
                continue
            for i, (lo, _) in enumerate(blocks):
                best = None
                for _, hi in blocks[i:]:
                    body = text[lo:hi]
                    if len(body) > 6000:
                        break
                    formatted = format_source_context(body, page.metadata, position=1)
                    size = _count(self.counter, formatted)
                    if size > budget:
                        break
                    best = (hi, body, size)
                if best is None:
                    reasons.append("atomic_block_exceeds_window_budget")
                    continue
                hi, body, size = best
                overlap = query_terms.intersection(tokenize_lexical(body))
                coverage = sum(self.weights.get(t, 0.0) for t in sorted(overlap))
                proposals.append(
                    {
                        "start": source_start + lo,
                        "end": source_start + hi,
                        "text": body,
                        "tokens": size,
                        "coverage": coverage,
                    }
                )
                if i == 0 and hi == blocks[-1][1]:
                    break
        proposals.sort(key=lambda p: (-p["coverage"], p["tokens"], p["start"]))
        return proposals, sorted(set(reasons))

    def build(
        self,
        query: str,
        hits: list[Any],
        *,
        page_limit=12,
        windows_per_page=2,
        window_token_limit=1024,
    ) -> tuple[list[Any], dict]:
        if any(type(v) is not int for v in [page_limit, windows_per_page, window_token_limit]):
            raise ValueError("Window limits must be integers")
        if not (
            1 <= page_limit <= 12
            and 1 <= windows_per_page <= 2
            and 128 <= window_token_limit <= 2048
        ):
            raise ValueError("Invalid window limits")
        if len(hits) > 100:
            raise ValueError("Unbounded candidate pool")
        terms = set(tokenize_lexical(query))
        by_page = {}
        fallback = []
        notes = {}
        for hit in hits:
            page, reason = self.catalog.resolve(hit.node)
            if page is None:
                fallback.append({"node_id": hit.node.node_id, "reason": reason})
                continue
            if page.node_id not in by_page and len(by_page) >= page_limit:
                continue
            bucket = by_page.setdefault(
                page.node_id, {"page": page, "seeds": [], "score": hit.score}
            )
            if hit.node.node_id not in bucket["seeds"]:
                bucket["seeds"].append(hit.node.node_id)
        output = []
        for key, bucket in by_page.items():
            page = bucket["page"]
            proposals, reasons = self._windows(page, terms, window_token_limit)
            chosen = []
            for proposal in proposals:
                if any(
                    max(0, min(proposal["end"], old["end"]) - max(proposal["start"], old["start"]))
                    > 0.5 * min(proposal["end"] - proposal["start"], old["end"] - old["start"])
                    for old in chosen
                ):
                    continue
                chosen.append(proposal)
                if len(chosen) == windows_per_page:
                    break
            notes[key] = {
                "proposal_count": len(proposals),
                "selected_windows": len(chosen),
                "issues": reasons,
                "parent_text_verified": page.parent_text_verified,
                "parent_text_issue": self.catalog.parent_issues.get(page.identity[-2]),
            }
            if not chosen:
                fallback.append(
                    {"node_id": key, "reason": "no_faithful_bounded_window", "issues": reasons}
                )
            for proposal in chosen:
                start, end, body = proposal["start"], proposal["end"], proposal["text"]
                parts = [
                    deepcopy(p)
                    for p in page.parts
                    if p["start_char_idx"] < end and p["end_char_idx"] > start
                ]
                meta = deepcopy(page.metadata)
                meta["evidence_window"] = {
                    "schema": "indexed-source-window-v1",
                    "source_parts": parts,
                    "source_start_char_idx": start,
                    "source_end_char_idx": end,
                    "source_text_sha256": _sha(body),
                    "seed_node_ids": list(bucket["seeds"]),
                    "reference_tokens_with_header": proposal["tokens"],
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
                node = TextNode(
                    id_="source-window-" + _sha(identity),
                    text=body,
                    metadata=meta,
                    excluded_embed_metadata_keys=list(meta),
                    excluded_llm_metadata_keys=list(meta),
                )
                output.append(NodeWithScore(node=node, score=bucket["score"]))
        return output, {
            "policy": "verbatim-query-coverage-windows-v1",
            "source_pages": len(by_page),
            "candidate_windows": len(output),
            "window_reference_token_limit": window_token_limit,
            "page_diagnostics": notes,
            "fallback_reasons": fallback,
            "requires_original_retrieval_fallback": bool(fallback),
            "formula_compaction": False,
            "indexed_nodes_changed": False,
        }
