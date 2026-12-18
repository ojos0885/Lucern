"""Two-stage Table-of-Contents Tree Retriever with strict Single-Subject Professor isolation.

Designed for 300+ page textbooks and research monographs:
- **Stage 1 (TOC Subtree Routing)**: Scores hierarchical TOC nodes (chapter/section
  titles, heading breadcrumbs, and section summaries) to select the top-K relevant
  chapter subtrees, pruning irrelevant chapters before passage ranking to drastically
  cut context noise and token consumption.
- **Stage 2 (Intra-Subtree Passage Reranking)**: Reranks blocks strictly inside the
  selected chapter subtrees using deterministic CJK/LaTeX/English lexical BM25 +
  heading-path & formula/caption alignment boosts.
- **Single-Subject Professor Isolation**: Hard-filters both Stage 1 and Stage 2 by
  ``subject_scope`` and/or ``material_ids`` so entering a subject space can NEVER leak
  fragments from other subjects (or untagged documents) into the context window.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
import math
from typing import Any

from deeptutor.services.parsing.doc_layout_ast import (
    DocumentAst,
    DocumentSection,
    LayoutBlock,
    TocNode,
)
from deeptutor.services.rag.pipelines.native.lexical_tokenizer import (
    lexical_query_tokens,
    tokenize_lexical,
)


class SubjectIsolationViolationError(RuntimeError):
    """Defensive invariant error raised if cross-subject leakage were ever detected."""


@dataclass(frozen=True, slots=True)
class TocRouteHit:
    node_id: str
    section_id: str
    title: str
    heading_path: tuple[str, ...]
    page_start: int
    page_end: int
    score: float
    subject_id: str | None
    material_id: str
    subtree_section_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "section_id": self.section_id,
            "title": self.title,
            "heading_path": list(self.heading_path),
            "page_start": self.page_start,
            "page_end": self.page_end,
            "score": round(self.score, 6),
            "subject_id": self.subject_id,
            "material_id": self.material_id,
            "subtree_section_ids": list(self.subtree_section_ids),
        }


@dataclass(frozen=True, slots=True)
class PassageHit:
    block_id: str
    block_type: str
    text: str
    page_no: int
    heading_path: tuple[str, ...]
    section_id: str
    score: float
    subject_id: str | None
    material_id: str
    document_title: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "block_id": self.block_id,
            "block_type": self.block_type,
            "text": self.text,
            "page_no": self.page_no,
            "heading_path": list(self.heading_path),
            "section_id": self.section_id,
            "score": round(self.score, 6),
            "subject_id": self.subject_id,
            "material_id": self.material_id,
            "document_title": self.document_title,
        }


@dataclass(frozen=True, slots=True)
class RetrievalTelemetry:
    total_docs_in_index: int
    scoped_docs: int
    total_sections_in_scope: int
    routed_sections: int
    total_blocks_in_scope: int
    candidate_blocks: int
    pruned_block_ratio: float
    used_fallback_scan: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_docs_in_index": self.total_docs_in_index,
            "scoped_docs": self.scoped_docs,
            "total_sections_in_scope": self.total_sections_in_scope,
            "routed_sections": self.routed_sections,
            "total_blocks_in_scope": self.total_blocks_in_scope,
            "candidate_blocks": self.candidate_blocks,
            "pruned_block_ratio": round(self.pruned_block_ratio, 4),
            "used_fallback_scan": self.used_fallback_scan,
        }


@dataclass(frozen=True, slots=True)
class TocRetrievalResult:
    query: str
    subject_scope: str | None
    material_ids: tuple[str, ...]
    matched_toc_nodes: tuple[TocRouteHit, ...]
    hits: tuple[PassageHit, ...]
    stats: RetrievalTelemetry

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "subject_scope": self.subject_scope,
            "material_ids": list(self.material_ids),
            "matched_toc_nodes": [n.to_dict() for n in self.matched_toc_nodes],
            "hits": [h.to_dict() for h in self.hits],
            "stats": self.stats.to_dict(),
        }


@dataclass(slots=True)
class _IndexedTocEntry:
    doc_key: str
    subject_id: str | None
    material_id: str
    node: TocNode
    section: DocumentSection | None
    subtree_section_ids: tuple[str, ...]
    title_tokens: Counter[str]
    own_title_tokens: Counter[str]
    summary_tokens: Counter[str]
    combined_tokens: Counter[str]
    token_len: int
    searchable_title_lower: str


@dataclass(slots=True)
class _IndexedBlock:
    doc_key: str
    document_title: str
    subject_id: str | None
    material_id: str
    block: LayoutBlock
    tokens: Counter[str]
    heading_tokens: Counter[str]
    token_len: int
    searchable_lower: str


@dataclass(slots=True)
class _IndexedDocument:
    doc_key: str
    ast: DocumentAst
    subject_id: str | None
    material_id: str
    toc_entries: list[_IndexedTocEntry] = field(default_factory=list)
    blocks_by_section: dict[str, list[_IndexedBlock]] = field(default_factory=dict)
    all_blocks: list[_IndexedBlock] = field(default_factory=list)


def _norm_scope(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    return cleaned or None


def _is_blank_scope(value: str | None) -> bool:
    return value is not None and not str(value).strip()


def _make_doc_key(subject_id: str | None, material_id: str) -> str:
    if subject_id is None:
        return f"u::{material_id}"
    return f"s:{subject_id}::{material_id}"


def _bm25_score(
    query_tokens: Sequence[str],
    doc_tf: Counter[str],
    doc_len: int,
    avg_dl: float,
    df: Counter[str],
    corpus_size: int,
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    if not query_tokens or doc_len <= 0 or corpus_size <= 0:
        return 0.0
    score = 0.0
    denom_base = k1 * (1.0 - b + b * (doc_len / max(avg_dl, 1.0)))
    for tok in dict.fromkeys(query_tokens):
        tf = doc_tf.get(tok, 0)
        if tf <= 0:
            continue
        doc_freq = df.get(tok, 0)
        idf = math.log(1.0 + (corpus_size - doc_freq + 0.5) / (doc_freq + 0.5))
        score += idf * ((tf * (k1 + 1.0)) / (tf + denom_base))
    return score


class TocTreeRetriever:
    """Two-stage hierarchical TOC-tree RAG retriever with hard subject/material isolation."""

    def __init__(self) -> None:
        self._docs: dict[str, _IndexedDocument] = {}

    @property
    def document_count(self) -> int:
        return len(self._docs)

    def register_document(
        self,
        doc: DocumentAst,
        *,
        subject_id: str | None = None,
        material_id: str | None = None,
    ) -> str:
        """Index a ``DocumentAst`` under its ``subject_id`` and ``material_id`` isolation keys."""
        resolved_subject = _norm_scope(subject_id if subject_id is not None else doc.subject_id)
        resolved_material = str(
            material_id if material_id is not None else (doc.material_id or doc.title or f"doc-{len(self._docs) + 1}")
        ).strip()
        if not resolved_material:
            resolved_material = f"doc-{len(self._docs) + 1}"

        doc_key = _make_doc_key(resolved_subject, resolved_material)
        section_map = {sec.section_id: sec for sec in doc.sections}

        indexed = _IndexedDocument(
            doc_key=doc_key,
            ast=doc,
            subject_id=resolved_subject,
            material_id=resolved_material,
        )

        # Index blocks per section
        for blk in doc.blocks:
            body_text = f"{blk.text} {blk.latex or ''}".strip()
            toks = Counter(tokenize_lexical(body_text))
            htoks = Counter(tokenize_lexical(" ".join(blk.heading_path)))
            iblk = _IndexedBlock(
                doc_key=doc_key,
                document_title=doc.title,
                subject_id=resolved_subject,
                material_id=resolved_material,
                block=blk,
                tokens=toks,
                heading_tokens=htoks,
                token_len=max(1, sum(toks.values())),
                searchable_lower=body_text.lower(),
            )
            indexed.blocks_by_section.setdefault(blk.section_id, []).append(iblk)
            indexed.all_blocks.append(iblk)

        def _collect_descendants(root_node: TocNode) -> list[TocNode]:
            out: list[TocNode] = []
            stack = list(reversed(root_node.children))
            while stack:
                cur = stack.pop()
                out.append(cur)
                stack.extend(reversed(cur.children))
            return out

        # Index TOC tree nodes (including all descendant titles/summaries for accurate Stage-1 chapter routing)
        indexed_section_ids: set[str] = set()
        for node in doc.iter_toc_nodes():
            indexed_section_ids.add(node.section_id)
            subtree_ids = tuple(doc.get_subtree_section_ids(node.node_id))
            sec = section_map.get(node.section_id)
            title_phrase = " ".join(node.heading_path) if node.heading_path else node.title
            summary_parts: list[str] = []
            if sec and sec.summary:
                summary_parts.append(sec.summary)
            for desc in _collect_descendants(node):
                summary_parts.append(desc.title)
                dsec = section_map.get(desc.section_id)
                if dsec and dsec.summary:
                    summary_parts.append(dsec.summary[:120])
            summary_text = " ".join(summary_parts)

            title_toks = Counter(tokenize_lexical(title_phrase))
            own_title_toks = Counter(tokenize_lexical(node.title))
            summary_toks = Counter(tokenize_lexical(summary_text))
            combined = Counter(title_toks)
            # Weight own-title tokens highest, then ancestor path tokens, then summary tokens
            for tok, cnt in title_toks.items():
                combined[tok] += cnt * 2
            for tok, cnt in own_title_toks.items():
                combined[tok] += cnt * 2
            combined.update(summary_toks)

            indexed.toc_entries.append(
                _IndexedTocEntry(
                    doc_key=doc_key,
                    subject_id=resolved_subject,
                    material_id=resolved_material,
                    node=node,
                    section=sec,
                    subtree_section_ids=subtree_ids or (node.section_id,),
                    title_tokens=title_toks,
                    own_title_tokens=own_title_toks,
                    summary_tokens=summary_toks,
                    combined_tokens=combined,
                    token_len=max(1, sum(combined.values())),
                    searchable_title_lower=title_phrase.lower(),
                )
            )

        # Include front-matter / unheaded sections (e.g. sec-0) as synthetic TOC entries so they are routable
        for sec in doc.sections:
            if sec.section_id in indexed_section_ids:
                continue
            if not indexed.blocks_by_section.get(sec.section_id):
                continue
            synth_node = TocNode(
                node_id=f"toc-{sec.section_id}",
                title=sec.title or doc.title,
                level=sec.level,
                page_start=sec.page_start,
                page_end=sec.page_end,
                heading_path=sec.heading_path,
                section_id=sec.section_id,
                block_ids=[b.block_id for b in sec.blocks],
            )
            title_phrase = sec.title or doc.title
            title_toks = Counter(tokenize_lexical(title_phrase))
            summary_toks = Counter(tokenize_lexical(sec.summary))
            combined = Counter(title_toks)
            combined.update(summary_toks)
            indexed.toc_entries.append(
                _IndexedTocEntry(
                    doc_key=doc_key,
                    subject_id=resolved_subject,
                    material_id=resolved_material,
                    node=synth_node,
                    section=sec,
                    subtree_section_ids=(sec.section_id,),
                    title_tokens=title_toks,
                    own_title_tokens=title_toks,
                    summary_tokens=summary_toks,
                    combined_tokens=combined,
                    token_len=max(1, sum(combined.values())),
                    searchable_title_lower=title_phrase.lower(),
                )
            )

        self._docs[doc_key] = indexed
        return doc_key

    def remove_material(self, material_id: str, *, subject_id: str | None = None) -> int:
        if _is_blank_scope(subject_id):
            return 0
        norm_subj = _norm_scope(subject_id)
        to_delete = [
            key
            for key, doc in self._docs.items()
            if doc.material_id == material_id and (norm_subj is None or doc.subject_id == norm_subj)
        ]
        for key in to_delete:
            del self._docs[key]
        return len(to_delete)

    def _select_scoped_docs(
        self,
        *,
        subject_scope: str | None,
        material_ids: Sequence[str] | None,
        strict_isolation: bool,
    ) -> list[_IndexedDocument]:
        # Fail-closed: an explicit blank subject_scope ("" / "   ") must NEVER silently become unscoped!
        if _is_blank_scope(subject_scope):
            return []
        norm_subject = _norm_scope(subject_scope)
        allowed_materials: set[str] | None = None
        if material_ids is not None:
            allowed_materials = {str(m).strip() for m in material_ids if str(m).strip()}
            if not allowed_materials and strict_isolation:
                return []

        scoped: list[_IndexedDocument] = []
        for doc in self._docs.values():
            if norm_subject is not None:
                if doc.subject_id is None:
                    if strict_isolation:
                        continue
                elif doc.subject_id != norm_subject:
                    continue
            if allowed_materials is not None and doc.material_id not in allowed_materials:
                continue
            scoped.append(doc)
        return scoped

    def _assert_isolation(
        self,
        *,
        subject_scope: str | None,
        material_ids: Sequence[str] | None,
        strict_isolation: bool,
        toc_hits: Sequence[TocRouteHit],
        passage_hits: Sequence[PassageHit],
    ) -> None:
        if _is_blank_scope(subject_scope) and (toc_hits or passage_hits):
            raise SubjectIsolationViolationError("Blank subject_scope must never return documents")
        norm_subject = _norm_scope(subject_scope)
        allowed_materials = (
            {str(m).strip() for m in material_ids if str(m).strip()}
            if material_ids is not None
            else None
        )
        for item in (*toc_hits, *passage_hits):
            if norm_subject is not None:
                if strict_isolation and item.subject_id != norm_subject:
                    raise SubjectIsolationViolationError(
                        f"Subject isolation breach: expected {norm_subject!r}, got {item.subject_id!r}"
                    )
                if item.subject_id is not None and item.subject_id != norm_subject:
                    raise SubjectIsolationViolationError(
                        f"Cross-subject leakage: expected {norm_subject!r}, got {item.subject_id!r}"
                    )
            if allowed_materials is not None and item.material_id not in allowed_materials:
                raise SubjectIsolationViolationError(
                    f"Material isolation breach: {item.material_id!r} not in {sorted(allowed_materials)}"
                )

    def retrieve(
        self,
        query: str,
        *,
        subject_scope: str | None = None,
        material_ids: Sequence[str] | None = None,
        top_k_sections: int = 3,
        top_k_passages: int = 5,
        strict_isolation: bool = True,
        min_score: float = 0.01,
    ) -> TocRetrievalResult:
        """Execute two-stage TOC-tree retrieval within the hard subject/material boundary."""
        clean_query = str(query or "").strip()
        blank_scope = _is_blank_scope(subject_scope)
        norm_subject = "" if blank_scope else _norm_scope(subject_scope)
        norm_materials = tuple(str(m).strip() for m in (material_ids or ()) if str(m).strip())

        scoped_docs = self._select_scoped_docs(
            subject_scope=subject_scope,
            material_ids=material_ids,
            strict_isolation=strict_isolation,
        )
        total_sections_in_scope = sum(len(d.ast.sections) for d in scoped_docs)
        total_blocks_in_scope = sum(len(d.all_blocks) for d in scoped_docs)

        if not clean_query or not scoped_docs:
            return TocRetrievalResult(
                query=clean_query,
                subject_scope=norm_subject,
                material_ids=norm_materials,
                matched_toc_nodes=(),
                hits=(),
                stats=RetrievalTelemetry(
                    total_docs_in_index=len(self._docs),
                    scoped_docs=len(scoped_docs),
                    total_sections_in_scope=total_sections_in_scope,
                    routed_sections=0,
                    total_blocks_in_scope=total_blocks_in_scope,
                    candidate_blocks=0,
                    pruned_block_ratio=1.0 if total_blocks_in_scope > 0 else 0.0,
                ),
            )

        q_tokens = lexical_query_tokens(clean_query)
        q_lower = clean_query.lower()

        # ---------------- Stage 1: TOC Tree Subtree Routing ----------------
        all_toc_entries = [entry for doc in scoped_docs for entry in doc.toc_entries]
        toc_df: Counter[str] = Counter()
        for entry in all_toc_entries:
            for tok in entry.combined_tokens:
                toc_df[tok] += 1
        avg_toc_len = (
            sum(e.token_len for e in all_toc_entries) / len(all_toc_entries)
            if all_toc_entries
            else 1.0
        )

        scored_toc: list[tuple[float, _IndexedTocEntry]] = []
        for entry in all_toc_entries:
            base = _bm25_score(
                q_tokens,
                entry.combined_tokens,
                entry.token_len,
                avg_toc_len,
                toc_df,
                len(all_toc_entries),
            )
            if base <= 0.0:
                continue
            # Boost direct matches in the node's own title highest, then full heading breadcrumb
            own_hits = sum(1 for tok in dict.fromkeys(q_tokens) if tok in entry.own_title_tokens)
            path_hits = sum(1 for tok in dict.fromkeys(q_tokens) if tok in entry.title_tokens)
            title_boost = 1.0 + 0.40 * own_hits + 0.20 * path_hits
            phrase_boost = 1.45 if (len(q_lower) >= 2 and q_lower in entry.searchable_title_lower) else 1.0
            # Only reward deeper subsections when the subsection's OWN title matches the query
            depth_tie = 1.0 + (0.04 * min(entry.node.level, 4) if own_hits > 0 else 0.0)
            final_toc_score = base * title_boost * phrase_boost * depth_tie
            if final_toc_score >= min_score:
                scored_toc.append((final_toc_score, entry))

        scored_toc.sort(
            key=lambda pair: (-pair[0], pair[1].node.page_start, pair[1].node.node_id)
        )

        # Deduplicate overlapping parent/child routes while preserving strongest subtree winners
        selected_toc_hits: list[TocRouteHit] = []
        candidate_section_keys: set[tuple[str, str]] = set()
        for score, entry in scored_toc:
            if len(selected_toc_hits) >= max(1, top_k_sections):
                break
            entry_keys = {(entry.doc_key, sid) for sid in entry.subtree_section_ids}
            # Skip descendant already covered by a higher-ranked parent, or broader parent
            # whose specific child was already selected (keeps pruning sharp).
            if entry_keys.issubset(candidate_section_keys):
                continue
            if any(
                (prev_doc_key := _make_doc_key(prev.subject_id, prev.material_id)) == entry.doc_key
                and prev.section_id in entry.subtree_section_ids
                for prev in selected_toc_hits
            ):
                continue
            hit = TocRouteHit(
                node_id=entry.node.node_id,
                section_id=entry.node.section_id,
                title=entry.node.title,
                heading_path=entry.node.heading_path,
                page_start=entry.node.page_start,
                page_end=entry.node.page_end,
                score=score,
                subject_id=entry.subject_id,
                material_id=entry.material_id,
                subtree_section_ids=entry.subtree_section_ids,
            )
            selected_toc_hits.append(hit)
            candidate_section_keys.update(entry_keys)

        # Collect candidate blocks strictly from Stage-1 routed chapter subtrees
        candidate_blocks: list[_IndexedBlock] = []
        used_fallback = False
        if candidate_section_keys:
            for doc in scoped_docs:
                for sid, blk_list in doc.blocks_by_section.items():
                    if (doc.doc_key, sid) in candidate_section_keys:
                        candidate_blocks.extend(blk_list)
        else:
            # No TOC hit (e.g., headingless note or deep formula term) -> fall back strictly WITHIN scope
            used_fallback = True
            for doc in scoped_docs:
                candidate_blocks.extend(doc.all_blocks)

        # ---------------- Stage 2: Intra-Subtree Passage Reranking ----------------
        # Prefer body content blocks; fall back to headings only if a section contains only headings
        content_candidates = [b for b in candidate_blocks if b.block.block_type != "heading"]
        pool = content_candidates if content_candidates else candidate_blocks

        # Rare-term recall guard: if Stage-1 subtrees have 0 occurrences of genuinely rare
        # query tokens that DO exist elsewhere strictly inside `scoped_docs`, include only a
        # bounded set of matching scoped blocks (still 100% inside subject_scope/material_ids)
        # so deep-body terms aren't missed without letting ubiquitous words collapse TOC pruning.
        if not used_fallback and q_tokens and pool:
            unique_q = list(dict.fromkeys(q_tokens))
            routed_vocab: set[str] = set()
            for iblk in pool:
                routed_vocab.update(iblk.tokens.keys())
            missing_tokens = [tok for tok in unique_q if tok not in routed_vocab]
            if missing_tokens:
                seen_keys = {(b.doc_key, b.block.block_id) for b in pool}
                scoped_content_total = sum(
                    1
                    for doc in scoped_docs
                    for b in doc.all_blocks
                    if b.block.block_type != "heading"
                )
                rare_df_cap = max(8, int(scoped_content_total * 0.10))
                missing_df: Counter[str] = Counter()
                for doc in scoped_docs:
                    for iblk in doc.all_blocks:
                        if iblk.block.block_type == "heading":
                            continue
                        for tok in missing_tokens:
                            if tok in iblk.tokens:
                                missing_df[tok] += 1
                rare_missing = [tok for tok in missing_tokens if 0 < missing_df[tok] <= rare_df_cap]
                if rare_missing:
                    rescue_scored: list[tuple[int, int, _IndexedBlock]] = []
                    for doc in scoped_docs:
                        for iblk in doc.all_blocks:
                            if iblk.block.block_type == "heading":
                                continue
                            if (iblk.doc_key, iblk.block.block_id) in seen_keys:
                                continue
                            m_hits = sum(1 for tok in rare_missing if tok in iblk.tokens)
                            if m_hits > 0:
                                q_hits = sum(1 for tok in unique_q if tok in iblk.tokens)
                                rescue_scored.append((m_hits, q_hits, iblk))
                    if rescue_scored:
                        rescue_scored.sort(
                            key=lambda t: (-t[0], -t[1], t[2].block.page_no, t[2].block.block_id)
                        )
                        rescue_limit = max(max(1, top_k_passages) * 4, 16)
                        rescue_blocks = [t[2] for t in rescue_scored[:rescue_limit]]
                        used_fallback = True
                        pool = [*pool, *rescue_blocks]
                        candidate_blocks = [*candidate_blocks, *rescue_blocks]

        # Map routed TOC boost by (doc_key, section_id)
        section_route_boost: dict[tuple[str, str], float] = {}
        for thit in selected_toc_hits:
            dkey = _make_doc_key(thit.subject_id, thit.material_id)
            for sid in thit.subtree_section_ids:
                prev = section_route_boost.get((dkey, sid), 0.0)
                section_route_boost[(dkey, sid)] = max(prev, thit.score)

        def _rank_pool(active_pool: list[_IndexedBlock]) -> list[tuple[float, _IndexedBlock]]:
            local_df: Counter[str] = Counter()
            for iblk in active_pool:
                for tok in iblk.tokens:
                    local_df[tok] += 1
            local_avg = sum(b.token_len for b in active_pool) / len(active_pool) if active_pool else 1.0
            scored: list[tuple[float, _IndexedBlock]] = []
            for iblk in active_pool:
                bm25 = _bm25_score(
                    q_tokens,
                    iblk.tokens,
                    iblk.token_len,
                    local_avg,
                    local_df,
                    len(active_pool),
                )
                heading_overlap = sum(1 for tok in dict.fromkeys(q_tokens) if tok in iblk.heading_tokens)
                if bm25 <= 0.0 and heading_overlap == 0:
                    continue
                phrase_bonus = 1.35 if (len(q_lower) >= 2 and q_lower in iblk.searchable_lower) else 1.0
                type_bonus = 1.12 if iblk.block.block_type in {"formula", "table", "caption"} else 1.0
                route_prior = 1.0 + min(0.5, section_route_boost.get((iblk.doc_key, iblk.block.section_id), 0.0) * 0.08)
                heading_bonus = 0.25 * heading_overlap
                final_score = (bm25 + heading_bonus) * phrase_bonus * type_bonus * route_prior
                if final_score >= min_score:
                    scored.append((final_score, iblk))
            return scored

        scored_passages = _rank_pool(pool)
        if not scored_passages and not used_fallback:
            # Stage-1 routed sections yielded zero matching passages -> bounded scoped fallback
            used_fallback = True
            fallback_blocks = [b for doc in scoped_docs for b in doc.all_blocks]
            fallback_content = [b for b in fallback_blocks if b.block.block_type != "heading"]
            candidate_blocks = fallback_blocks
            scored_passages = _rank_pool(fallback_content if fallback_content else fallback_blocks)

        scored_passages.sort(
            key=lambda pair: (-pair[0], pair[1].block.page_no, pair[1].block.block_id)
        )

        passage_hits = tuple(
            PassageHit(
                block_id=iblk.block.block_id,
                block_type=iblk.block.block_type,
                text=iblk.block.text,
                page_no=iblk.block.page_no,
                heading_path=iblk.block.heading_path,
                section_id=iblk.block.section_id,
                score=score,
                subject_id=iblk.subject_id,
                material_id=iblk.material_id,
                document_title=iblk.document_title,
            )
            for score, iblk in scored_passages[: max(1, top_k_passages)]
        )
        toc_hits_tuple = tuple(selected_toc_hits)

        # Defensive hard-isolation invariant check before returning any context
        self._assert_isolation(
            subject_scope=subject_scope,
            material_ids=material_ids,
            strict_isolation=strict_isolation,
            toc_hits=toc_hits_tuple,
            passage_hits=passage_hits,
        )

        pruned_ratio = (
            max(0.0, 1.0 - (len(candidate_blocks) / total_blocks_in_scope))
            if total_blocks_in_scope > 0
            else 0.0
        )
        return TocRetrievalResult(
            query=clean_query,
            subject_scope=norm_subject,
            material_ids=norm_materials,
            matched_toc_nodes=toc_hits_tuple,
            hits=passage_hits,
            stats=RetrievalTelemetry(
                total_docs_in_index=len(self._docs),
                scoped_docs=len(scoped_docs),
                total_sections_in_scope=total_sections_in_scope,
                routed_sections=len(candidate_section_keys),
                total_blocks_in_scope=total_blocks_in_scope,
                candidate_blocks=len(candidate_blocks),
                pruned_block_ratio=pruned_ratio,
                used_fallback_scan=used_fallback,
            ),
        )


__all__ = [
    "PassageHit",
    "RetrievalTelemetry",
    "SubjectIsolationViolationError",
    "TocRetrievalResult",
    "TocRouteHit",
    "TocTreeRetriever",
]
