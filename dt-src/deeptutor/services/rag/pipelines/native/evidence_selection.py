"""Bounded evidence preparation and selection using unchanged source bytes."""

from copy import deepcopy
import hashlib
import json

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

from .coverage_windows import CoverageWindowBuilder, source_window_node
from .formula_lookup import (
    EQUATION_TAG,
    distribution_property,
    external_equation_references,
    locate_property,
)
from .passage_windows import _source_spans, alternating_page_seeds, markdown_blocks
from .source_context import format_source_context, physical_page


def _sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _slice(page, start, end):
    if type(start) is not int or type(end) is not int or start < 0 or end <= start:
        return None
    for offset, text in _source_spans(page):
        if offset <= start < end <= offset + len(text):
            return text[start - offset : end - offset]
    return None


class EvidenceSelection:
    """Owned by one immutable, authorized index/scope; no global text cache."""

    def __init__(self, catalog, counter, *, headers=None, table_pages=None):
        self.catalog, self.counter = catalog, counter
        self.builder = CoverageWindowBuilder(catalog, counter)
        self.pages = {(p.identity[-2], p.identity[-1]): p for p in catalog._by_node.values()}
        self.headers = deepcopy(headers or {})
        self.table_pages = table_pages or {}
        self._formula_locations = {}

    def page_for(self, node):
        info = node.metadata.get("evidence_window")
        if isinstance(info, dict):
            page = self.pages.get((info.get("parent_node_id"), info.get("parent_content_hash")))
            if page is None:
                return None
            body = _slice(page, info.get("source_start_char_idx"), info.get("source_end_char_idx"))
            if body != node.text or _sha(node.text) != info.get("source_text_sha256"):
                return None
            if any(
                node.metadata.get(k) != page.metadata.get(k)
                for k in [
                    "document_key",
                    "source_digest",
                    "source_schema_version",
                    "page_index",
                    "parser_signature",
                ]
            ):
                return None
            return page
        return self.catalog.resolve(node)[0]

    def formula_window(self, query):
        intent = distribution_property(query)
        if intent is None:
            return None
        if intent not in self._formula_locations:
            self._formula_locations[intent] = locate_property(self.pages.values(), intent)
        match = self._formula_locations[intent]
        if match is None:
            return None
        page, start, end = match
        body = page.text[start:end]
        tokens = self.counter(format_source_context(body, page.metadata, position=1))
        if tokens > 1024:
            return None
        node = source_window_node(page, start, end, body, tokens, ())
        return NodeWithScore(node=node)

    def group(self, node):
        page = self.page_for(node)
        return ("page", page.node_id) if page else ("node", node.node_id)

    def adjacent_cited_equation(self, page):
        """One exact cross-reference on an authorized adjacent page of this same PDF."""
        wanted = external_equation_references(page.text)
        if not wanted:
            return None
        found = None
        for neighbor in self.pages.values():
            if (
                not neighbor.parent_text_verified
                or abs(neighbor.metadata["page_index"] - page.metadata["page_index"]) != 1
                or any(
                    neighbor.metadata.get(k) != page.metadata.get(k)
                    for k in (
                        "document_key",
                        "source_digest",
                        "parser_signature",
                        "file_path",
                        "page_count",
                    )
                )
                or not wanted.intersection(EQUATION_TAG.findall(neighbor.text))
            ):
                continue
            blocks, issue = markdown_blocks(neighbor.text)
            if issue:
                return None
            for i, (start, end) in enumerate(blocks):
                block = neighbor.text[start:end]
                if not block.startswith("$$") or not wanted.intersection(EQUATION_TAG.findall(block)):
                    continue
                if found is not None:
                    return None
                lo = blocks[max(0, i - 1)][0]
                hi = blocks[min(i + 3, len(blocks) - 1)][1]
                body = neighbor.text[lo:hi]
                if len(body) > 1300:
                    return None
                tokens = self.counter(format_source_context(body, neighbor.metadata, position=1))
                if tokens > 1024:
                    return None
                found = NodeWithScore(node=source_window_node(neighbor, lo, hi, body, tokens, ()))
        return found

    def restore_page_tables(self, hits):
        """Publish page-local evidence for an older index with a verified merged table."""
        if not self.table_pages:
            return hits
        output, restored = [], set()
        for hit in hits:
            page = self.page_for(hit.node)
            identity = page.identity[-2:] if page and page.parent_text_verified else None
            body = self.table_pages.get(identity)
            if body is None or hit.node.metadata.get("visual_asset_id"):
                output.append(hit)
                continue
            if identity in restored:
                continue
            restored.add(identity)
            allowance = self.counter(hit.node.text)
            end = len(body)
            if self.counter(body) > allowance:
                lo, hi = 0, len(body)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if self.counter(body[:mid]) <= allowance:
                        lo = mid
                    else:
                        hi = mid - 1
                end = lo
            node = hit.node.model_copy(deep=True)
            node.text = body[:end]
            node.start_char_idx = node.end_char_idx = None
            node.metadata.pop("evidence_window", None)
            node.metadata.pop("evidence_selection", None)
            node.metadata["page_table_source"] = "page_local" if end == len(body) else "page_local_partial"
            node.id_ = "pdf-table-" + _sha(str(identity) + node.text)
            output.append(NodeWithScore(node=node, score=hit.score))
        return output

    def prepare(self, channels, *, page_limit=12, formula=None):
        """Keep whole-paragraph windows; downgrade only the affected page."""
        seeds = alternating_page_seeds(self.catalog, channels, page_limit=page_limit)
        formula_group = self.group(formula.node) if formula is not None else None
        if formula_group and len(seeds) == page_limit and all(
            self.group(hit.node) != formula_group for hit in seeds
        ):
            seeds.pop()
        windows, diagnostics = self.builder.build(seeds, page_limit=page_limit)
        successful = {self.group(h.node) for h in windows}
        selected = {self.group(h.node) for h in seeds}
        raw, seen = [], set()
        for rank in range(max((len(c) for c in channels), default=0)):
            for channel in channels:
                if rank < len(channel) and channel[rank].node.node_id not in seen:
                    hit = channel[rank]
                    seen.add(hit.node.node_id)
                    raw.append(hit)
        output = list(windows)
        per_group = {}
        excluded, fallback = [], []
        for hit in raw:
            group = self.group(hit.node)
            if group not in selected or group in successful:
                continue
            meta = hit.node.metadata
            path = str(meta.get("file_name") or meta.get("file_path") or "").lower()
            is_unlocated_pdf_image = (
                meta.get("content_type") == "source_visual"
                and path.endswith(".pdf")
                and self.catalog.resolve(hit.node)[0] is None
                and physical_page(
                    meta, visual_record=self.catalog.visual_records.get(meta.get("visual_asset_id"))
                )
                is None
            )
            if windows and is_unlocated_pdf_image:
                excluded.append(
                    {"node_id": hit.node.node_id, "reason": "pdf_image_without_verified_page"}
                )
                continue
            count = per_group.get(group, 0)
            if count >= 8:
                excluded.append(
                    {"node_id": hit.node.node_id, "reason": "fallback_page_fragment_limit"}
                )
                continue
            copied = hit.node.model_copy(deep=True)
            copied.metadata["evidence_coverage"] = "original_fragment_fallback"
            copied.excluded_embed_metadata_keys = list(copied.metadata)
            copied.excluded_llm_metadata_keys = list(copied.metadata)
            output.append(NodeWithScore(node=copied, score=hit.score))
            per_group[group] = count + 1
            fallback.append(hit.node.node_id)
        if formula is not None and all(hit.node.node_id != formula.node.node_id for hit in output):
            same_page = [i for i, hit in enumerate(output) if self.group(hit.node) == formula_group]
            if len(same_page) >= 8:
                output.pop(same_page[-1])
            output.append(formula)
        assert len(output) <= page_limit * 8
        diagnostics.update(
            policy="complete-paragraph-windows-with-page-fallback-v1",
            candidate_windows=len(windows),
            candidate_documents=len(output),
            original_fragment_fallback_ids=fallback,
            excluded_candidates=excluded,
            query_fallback_required=not output,
        )
        return output, diagnostics

    def ranking_copies(self, hits):
        from .evidence_runtime import rank_text_with_headers

        output = []
        for hit in hits:
            copied = hit.node.model_copy(deep=True)
            page = self.page_for(hit.node)
            if "evidence_window" in hit.node.metadata and page is None:
                raise ValueError("Changed or unverified evidence window")
            if page:
                context = self.headers.get(page.identity[-2], {})
                if context.get("parent_content_hash") == page.identity[-1]:
                    verified = []
                    for header in context.get("headers", [])[:3]:
                        text = header.get("text")
                        if (
                            isinstance(text, str)
                            and len(text) <= 160
                            and _slice(page, header.get("start"), header.get("end")) == text
                            and _sha(text) == header.get("text_sha256")
                        ):
                            verified.append(header)
                    copied.text = rank_text_with_headers(copied.text, verified)
            output.append(NodeWithScore(node=copied, score=hit.score))
        return output

    def _tokens(self, hits):
        return self.counter(
            "\n\n".join(
                format_source_context(h.node.text, h.node.metadata, position=i + 1)
                for i, h in enumerate(hits)
            )
        )

    def select_fused(
        self, original_ranked, window_ranked, *, top_k=5, context_tokens=10240, recall_anchor=None
    ):
        """Fuse two representations, then restore bounded verified source spans."""
        self.select([], top_k=top_k, context_tokens=context_tokens)
        scores, representatives, order = {}, {}, {}
        for channel in [window_ranked, original_ranked]:
            seen = set()
            for hit in channel:
                if "evidence_window" in hit.node.metadata and self.page_for(hit.node) is None:
                    continue
                group = self.group(hit.node)
                if group in seen:
                    continue
                seen.add(group)
                scores[group] = max(scores.get(group, 0), 1 / (60 + len(seen)))
                representatives.setdefault(group, hit)
                order.setdefault(group, len(order))
        groups = sorted(scores, key=lambda g: (-scores[g], order[g]))
        limit = top_k
        if 0 < top_k < min(len(groups), 20) and scores[groups[top_k]] == scores[groups[top_k - 1]]:
            limit += 1
        fused = [NodeWithScore(node=representatives[g].node, score=scores[g]) for g in groups]
        selected, diagnostics = self.select(fused, top_k=limit, context_tokens=context_tokens)
        anchor_index = None
        if recall_anchor is not None and self.page_for(recall_anchor.node) is not None:
            anchor_group = self.group(recall_anchor.node)
            anchor_index = next(
                (i for i, h in enumerate(selected) if self.group(h.node) == anchor_group), None
            )
            if anchor_index is None and len(selected) < min(top_k + 2, 20):
                anchor = representatives.get(anchor_group, recall_anchor)
                if self._tokens([*selected, anchor]) <= context_tokens:
                    anchor_index = len(selected)
                    selected.append(anchor)
        adjacent_index = None
        if anchor_index is not None:
            anchor_page = self.page_for(selected[anchor_index].node)
            if anchor_page is not None and anchor_page.parent_text_verified:
                for candidate in window_ranked:
                    following = self.page_for(candidate.node)
                    if (
                        following is None
                        or not following.parent_text_verified
                        or following.metadata["page_index"]
                        != anchor_page.metadata["page_index"] + 1
                        or any(
                            following.metadata.get(k) != anchor_page.metadata.get(k)
                            for k in [
                                "document_key",
                                "source_digest",
                                "parser_signature",
                                "page_count",
                                "file_path",
                            ]
                        )
                    ):
                        continue
                    group = self.group(candidate.node)
                    adjacent_index = next(
                        (i for i, h in enumerate(selected) if self.group(h.node) == group), None
                    )
                    if adjacent_index is None and len(selected) < min(top_k + 3, 20):
                        if self._tokens([*selected, candidate]) <= context_tokens:
                            adjacent_index = len(selected)
                            selected.append(candidate)
                    break
        expansion_order = list(range(len(selected)))
        if anchor_index is not None:
            expansion_order.remove(anchor_index)
            expansion_order.insert(0, anchor_index)
        if adjacent_index is not None:
            expansion_order.remove(adjacent_index)
            expansion_order.insert(1, adjacent_index)
        expanded = []
        for index in expansion_order:
            hit = selected[index]
            page = self.page_for(hit.node)
            if page is None:
                continue
            info = hit.node.metadata.get("evidence_window", {})
            start = info.get("source_start_char_idx", hit.node.start_char_idx)
            end = info.get("source_end_char_idx", hit.node.end_char_idx)
            if type(start) is not int or type(end) is not int:
                continue
            span = next(
                (
                    (lo, text)
                    for lo, text in _source_spans(page)
                    if lo <= start < end <= lo + len(text)
                ),
                None,
            )
            if span is None:
                continue
            lo, body = span
            hi = lo + len(body)
            if (
                len(body) > 6000
                or self.counter(format_source_context(body, page.metadata, position=index + 1))
                > 4096
            ):
                continue
            meta = deepcopy(page.metadata)
            meta["evidence_window"] = {
                "schema": "indexed-source-window-v1",
                "parent_node_id": page.identity[-2],
                "parent_content_hash": page.identity[-1],
                "source_start_char_idx": lo,
                "source_end_char_idx": hi,
                "source_text_sha256": _sha(body),
                "source_parts": [
                    deepcopy(p)
                    for p in page.parts
                    if p["start_char_idx"] < hi and p["end_char_idx"] > lo
                ],
                "source_basis": "verified_indexed_parent"
                if page.parent_text_verified
                else "verified_indexed_child_span",
                "parent_text_verified": page.parent_text_verified,
                "original_page_complete": page.parent_text_verified,
                "seed_node_ids": [hit.node.node_id],
                "reference_tokens_with_header": self.counter(
                    format_source_context(body, meta, position=index + 1)
                ),
            }
            identity = json.dumps([page.identity, lo, hi, body], ensure_ascii=False, sort_keys=True)
            node = TextNode(
                id_="source-window-" + _sha(identity),
                text=body,
                metadata=meta,
                excluded_embed_metadata_keys=list(meta),
                excluded_llm_metadata_keys=list(meta),
            )
            trial = list(selected)
            trial[index] = NodeWithScore(node=node, score=hit.score)
            if self._tokens(trial) <= context_tokens:
                selected = trial
                expanded.append(
                    {
                        "page_id": page.identity[-2],
                        "start": lo,
                        "end": hi,
                        "parent_complete": page.parent_text_verified,
                    }
                )
        diagnostics.update(
            policy="best-representation-page-rank-recalled-adjacency-v7",
            reference_context_tokens=self._tokens(selected),
            expansions=expanded,
            ranked_pages=len(groups),
            source_pages=len(selected),
            context_token_limit=context_tokens,
        )
        diagnostics.update(requested_top_k=top_k, rank_boundary_tie_extra=limit - top_k)
        diagnostics["recall_anchor_preserved"] = anchor_index is not None
        diagnostics["recalled_adjacent_page_preserved"] = adjacent_index is not None
        return selected, diagnostics

    def select(self, ranked, *, top_k=5, context_tokens=5120, expand=False):
        if type(top_k) is not int or not 1 <= top_k <= 20:
            raise ValueError("Invalid evidence count")
        if type(context_tokens) is not int or not 1024 <= context_tokens <= 20480:
            raise ValueError("Invalid reference context budget")
        selected, groups, skips = [], {}, []
        for hit in ranked:
            if "evidence_window" in hit.node.metadata and self.page_for(hit.node) is None:
                skips.append(hit.node.node_id)
                continue
            group = self.group(hit.node)
            if group in groups:
                continue
            if self._tokens([*selected, hit]) > context_tokens:
                skips.append(hit.node.node_id)
                continue
            groups[group] = len(selected)
            selected.append(hit)
            if len(selected) == top_k:
                break
        expansions = []
        if expand:
            for hit in ranked:
                index = groups.get(self.group(hit.node))
                if index is None:
                    continue
                current = selected[index]
                a = current.node.metadata.get("evidence_window")
                b = hit.node.metadata.get("evidence_window")
                page = self.page_for(current.node)
                if not isinstance(a, dict) or not isinstance(b, dict) or page is None:
                    continue
                lo = min(a["source_start_char_idx"], b["source_start_char_idx"])
                hi = max(a["source_end_char_idx"], b["source_end_char_idx"])
                if (lo, hi) == (a["source_start_char_idx"], a["source_end_char_idx"]):
                    continue
                body = _slice(page, lo, hi)
                if body is None or len(body) > 6000:
                    continue
                meta = deepcopy(current.node.metadata)
                tokens = self.counter(format_source_context(body, meta, position=index + 1))
                if tokens > 2048:
                    continue
                info = meta["evidence_window"]
                info.update(
                    source_start_char_idx=lo,
                    source_end_char_idx=hi,
                    source_text_sha256=_sha(body),
                    reference_tokens_with_header=tokens,
                    original_page_complete=False,
                    source_parts=[
                        deepcopy(p)
                        for p in page.parts
                        if p["start_char_idx"] < hi and p["end_char_idx"] > lo
                    ],
                    component_window_ids=list(
                        dict.fromkeys(
                            [
                                *info.get("component_window_ids", [current.node.node_id]),
                                hit.node.node_id,
                            ]
                        )
                    ),
                )
                identity = json.dumps(
                    [page.identity, lo, hi, body], ensure_ascii=False, sort_keys=True
                )
                node = TextNode(
                    id_="source-window-" + _sha(identity),
                    text=body,
                    metadata=meta,
                    excluded_embed_metadata_keys=list(meta),
                    excluded_llm_metadata_keys=list(meta),
                )
                updated = NodeWithScore(node=node, score=current.score)
                trial = list(selected)
                trial[index] = updated
                if self._tokens(trial) <= context_tokens:
                    selected = trial
                    expansions.append({"page_id": page.identity[-2], "start": lo, "end": hi})
        return selected, {
            "reference_context_tokens": self._tokens(selected),
            "budget_skips": skips,
            "source_pages": len(selected),
            "expansions": expansions,
            "expanded_only_existing_pages": True,
        }
