"""Owned, bounded source reconstruction and heading context for ordinary textbook retrieval."""

from collections import defaultdict
from hashlib import sha256
from itertools import islice
import logging
from pathlib import Path
import re

from deeptutor.reading.cached_ocr import _json, _page_text
from deeptutor.services.parsing.cache import signature_dir
from deeptutor.services.rag.chunk_types import Document, NodeWithScore, get_tokenizer
from deeptutor.services.rag.memory_governor import GovernedCache

from .evidence_selection import EvidenceSelection
from .passage_windows import PageEvidenceCatalog, _identity
from .retrievers import ScopedCorpusCache

logger = logging.getLogger(__name__)
_CACHE = ScopedCorpusCache()
_VISUAL_CACHE = GovernedCache(capacity=16, ttl=300, location=lambda key: key[0])
_CONTENT_CACHE = GovernedCache(capacity=16, ttl=300, location=lambda key: key[0])


def page_headers(parent_text: str, page_index: int, blocks: list[dict]) -> list[dict]:
    """Select verbatim parser-classified running headers for rank context only."""
    if type(page_index) is not int or page_index < 0:
        raise ValueError("Invalid physical page index")
    if not isinstance(parent_text, str) or len(parent_text) > 64000 or len(blocks) > 200000:
        raise ValueError("Unbounded parser context")
    output = []
    seen = set()
    characters = 0
    for block_id, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") != "header":
            continue
        index = block.get("page_idx", block.get("page_index"))
        if type(index) is not int or index != page_index:
            continue
        if (
            "page_idx" in block
            and "page_index" in block
            and (type(block["page_index"]) is not int or block["page_index"] != index)
        ):
            continue
        text = block.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 160 or text in seen:
            continue
        start = parent_text.find(text)
        if start < 0 or parent_text.find(text, start + 1) >= 0:
            continue
        if characters + len(text) > 320 or len(output) >= 3:
            continue
        output.append(
            {
                "text": text,
                "start": start,
                "end": start + len(text),
                "block_id": block_id,
                "text_sha256": sha256(text.encode()).hexdigest(),
            }
        )
        seen.add(text)
        characters += len(text)
    return output


def rank_text_with_headers(text: str, headers: list[dict]) -> str:
    prefix = [h["text"] for h in headers if h["text"] not in text]
    return "\n\n".join([*prefix, text])


def clear_evidence_cache():
    _CACHE.clear()
    with _VISUAL_CACHE.lock:
        _VISUAL_CACHE.clear()
    with _CONTENT_CACHE.lock:
        _CONTENT_CACHE.clear()


def prune_evidence_cache():
    return (
        _CACHE.prune()
        + _VISUAL_CACHE.reclaim(_VISUAL_CACHE._clock(), mode="idle")
        + _CONTENT_CACHE.reclaim(_CONTENT_CACHE._clock(), mode="idle")
    )


def visual_records(kb_dir):
    """No discovery outside the already authorized knowledge base."""
    root = Path(kb_dir).resolve()
    manifest_path = root / "visual_assets/manifest.json"
    try:
        st = manifest_path.stat()
        cache_key = (str(root), st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    with _VISUAL_CACHE.lock:
        cached = _VISUAL_CACHE.get(cache_key)
        epoch = _VISUAL_CACHE.generation
    if cached is not None:
        return cached
    try:
        value = _json(manifest_path, root, 16 * 1024 * 1024)
        assets = value.get("assets") if isinstance(value, dict) else None
        if (
            isinstance(assets, dict)
            and len(assets) <= 20000
            and all(isinstance(v, dict) for v in assets.values())
        ):
            with _VISUAL_CACHE.lock:
                if epoch == _VISUAL_CACHE.generation:
                    _VISUAL_CACHE[cache_key] = assets
            return assets
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _content_file(workdir):
    """Bound parser nesting and directory enumeration; ignore image subtrees."""
    root = Path(workdir).resolve()
    queue, found, visited = [(root, 0)], [], 0
    while queue:
        directory, depth = queue.pop(0)
        visited += 1
        if visited > 64 or not directory.resolve().is_relative_to(root):
            raise ValueError("Unbounded or foreign parse-cache directory")
        entries = list(islice(directory.iterdir(), 513))
        if len(entries) > 512:
            raise ValueError("Parse-cache directory entry limit")
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_file() and entry.name.endswith("_content_list.json"):
                found.append(entry)
            elif depth < 2 and entry.is_dir() and entry.name not in {"images", "figures"}:
                queue.append((entry, depth + 1))
    return found[0] if len(found) == 1 else None


def _matches_parent(parent, text):
    return Document(id_=parent.node_id, text=text, metadata=parent.metadata).hash == parent.hash


def source_catalog(documents, kb_dir, cache_root, *, corrected_parents=None, table_pages=None):
    """Bind cached parser bytes to indexed parent hashes and child offsets."""
    documents = list(documents)
    books = defaultdict(dict)
    for node in documents:
        identity = _identity(node)
        if identity is None:
            continue
        meta = node.metadata
        digest, signature, count = (
            meta["source_digest"],
            meta["parser_signature"],
            meta.get("page_count"),
        )
        if (
            re.fullmatch(r"[0-9a-f]{64}", digest) is None
            or re.fullmatch(r"[0-9a-f]{16,64}", signature) is None
            or type(count) is not int
            or not 0 < count <= 20000
        ):
            continue
        books[digest, signature, count][node.source_node.node_id] = node
    parents, headers = {}, {}
    for (digest, signature, count), pages in books.items():
        try:
            from deeptutor.services.doc_hub.catalog import DocumentHub

            hub = DocumentHub.for_kb(Path(kb_dir))
            if hub.db_path.is_file():
                try:
                    located = {}
                    for parent_id, node in pages.items():
                        row = hub.read_page(digest[:16], int(node.metadata["page_index"]) + 1)
                        parent = node.source_node
                        text = next(
                            (
                                t
                                for t in (row["canonical_text"], row["native_safe_text"])
                                if _matches_parent(parent, t)
                            ),
                            None,
                        )
                        if text:
                            located[parent_id] = text
                    if len(located) == len(pages):
                        parents.update(located)
                        continue
                except (OSError, KeyError):
                    pass
            root = Path(cache_root).resolve()
            workdir = signature_dir(root, digest[:16], signature)
            manifest = _json(workdir / "manifest.json", root, 65536)
            if (
                not isinstance(manifest, dict)
                or not manifest.get("created_at")
                or manifest.get("source_hash") != digest[:16]
                or manifest.get("signature") != signature
                or manifest.get("source_digest", digest) != digest
            ):
                continue
            path = _content_file(workdir)
            if path is None:
                continue
            expected_sha = manifest.get("content_list_sha256")
            content_st = path.stat()
            content_key = (str(workdir), str(path), content_st.st_mtime_ns, content_st.st_size)
            cached_content = None
            with _CONTENT_CACHE.lock:
                entry = _CONTENT_CACHE.get(content_key)
                content_epoch = _CONTENT_CACHE.generation
                if entry is not None and entry[0] == count and entry[1] == expected_sha:
                    cached_content = entry
            if cached_content is not None:
                _, _, blocks, text_pages, aligned_pages = cached_content
            else:
                blocks = _json(path, root, 32 * 1024 * 1024, expected_sha)
                text_pages = _page_text(blocks, count)
                if text_pages is None:
                    continue
                from deeptutor.services.parsing.page_tables import page_local_tables

                aligned_blocks = page_local_tables(blocks, path)
                aligned_pages = (
                    _page_text(aligned_blocks, count) if aligned_blocks is not blocks else None
                )
                with _CONTENT_CACHE.lock:
                    if content_epoch == _CONTENT_CACHE.generation:
                        _CONTENT_CACHE[content_key] = (
                            count,
                            expected_sha,
                            blocks,
                            text_pages,
                            aligned_pages,
                        )
            legacy_pages = None
            for parent_id, node in pages.items():
                index = node.metadata["page_index"]
                text = text_pages[index]
                parent = node.source_node
                table_changed = aligned_pages is not None and aligned_pages[index] != text
                localized = aligned_pages[index] if table_changed else text
                matched = _matches_parent(parent, text)
                if table_changed and _matches_parent(parent, localized):
                    text, matched = localized, True
                elif not matched:
                    if legacy_pages is None:
                        legacy_pages = _page_text(blocks, count, include_furniture=True)
                    legacy = legacy_pages[index] if legacy_pages else ""
                    if legacy and _matches_parent(parent, legacy):
                        text, matched = legacy, True
                if (
                    table_pages is not None
                    and table_changed
                    and matched
                    and localized != text
                    and len(localized) <= 64000
                ):
                    table_pages[(parent_id, parent.hash)] = localized
                if text:
                    parents[parent_id] = text
                    headers[parent_id] = dict(
                        parent_content_hash=node.source_node.hash,
                        headers=page_headers(text, index, blocks),
                    )
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            logger.debug(
                "Cached parent evidence unavailable; retaining indexed source spans",
                exc_info=True,
            )
    if isinstance(corrected_parents, dict):
        parents.update(
            {
                key: text
                for key, text in corrected_parents.items()
                if isinstance(key, str) and isinstance(text, str) and len(text) <= 64000
            }
        )
    catalog = PageEvidenceCatalog(
        documents, visual_records=visual_records(kb_dir), parent_texts=parents
    )
    valid = {p.identity[-2] for p in catalog._by_node.values() if p.parent_text_verified}
    return catalog, {key: value for key, value in headers.items() if key in valid}


def _candidate_siblings(index, candidates):
    by_id = {hit.node.node_id: hit.node for hit in candidates}
    parents = {n.source_node.node_id for n in by_id.values() if n.source_node is not None}
    store = index.docstore
    ref_info = getattr(store, "get_ref_doc_info", None)
    fetch = getattr(store, "get_nodes", None)
    if callable(ref_info) and callable(fetch):
        for parent_id in parents:
            info = ref_info(parent_id)
            ids = [key for key in (getattr(info, "node_ids", ()) or ()) if key not in by_id]
            if ids:
                for node in fetch(ids):
                    by_id[node.node_id] = node
    return list(by_id.values())


def evidence_selector(index, storage_dir, evidence_context, candidates=None):
    kb_dir, cache_root = map(Path, evidence_context)
    if not Path(storage_dir).resolve().is_relative_to(kb_dir.resolve()):
        raise ValueError("Evidence index is outside its authorized knowledge base")

    def build():
        corrected = None
        try:
            corrected = _json(
                Path(storage_dir) / ".page-parent-texts.json", kb_dir.resolve(), 8 * 1024 * 1024
            )
        except (OSError, ValueError, TypeError):
            pass
        table_pages = {}
        catalog, headers = source_catalog(
            (
                _candidate_siblings(index, candidates)
                if candidates is not None
                else index.docstore.docs.values()
            ),
            kb_dir,
            cache_root,
            corrected_parents=corrected,
            table_pages=table_pages,
        )
        tokenizer = get_tokenizer()
        return EvidenceSelection(
            catalog, lambda text: len(tokenizer(text)), headers=headers, table_pages=table_pages
        )

    if candidates is not None:
        return build()
    return _CACHE.get(
        index, (str(kb_dir.resolve()), str(cache_root.resolve())), EvidenceSelection, build
    )


def rank_evidence(
    index, storage_dir, evidence_context, query, candidates, channels, *, top_k, model_name, rank
):
    if evidence_context is None or not 1 <= top_k <= 10 or not 0 < len(candidates) <= 12:
        return None
    try:
        selector = evidence_selector(index, storage_dir, evidence_context, candidates)
    except (OSError, ValueError, TypeError, KeyError):
        logger.warning(
            "Complete source evidence unavailable; using original retrieval", exc_info=True
        )
        return None
    if not selector.catalog._by_node or not channels:
        return None
    formula = selector.formula_window(query)
    prepared, diagnostics = selector.prepare(channels, formula=formula)
    if diagnostics["query_fallback_required"]:
        return None
    copies = selector.ranking_copies(prepared)
    windows = {h.node.node_id: h.node for h in prepared}
    originals = {}
    for hit in candidates:
        copy = hit.node.model_copy(deep=True)
        copy.id_ = "rank-original-" + hit.node.node_id
        originals[copy.node_id] = hit.node
        copies.append(NodeWithScore(node=copy, score=hit.score))
    if (
        len(copies) > 108
        or len(windows) + len(originals) != len(copies)
        or set(windows) & set(originals)
    ):
        raise ValueError("Invalid bounded evidence candidate identities")
    ranked = rank(query, copies, top_k=len(copies), model_name=model_name, windowing=True)
    if len(ranked) != len(copies) or {h.node.node_id for h in ranked} != set(windows) | set(
        originals
    ):
        raise ValueError("Incomplete evidence ranking response")
    from .rerank import lacks_source_support
    from .retrievers import _extract_calibrator_signals

    deduped_ranked = []
    seen_pages = set()
    for hit in ranked:
        source_node = windows.get(hit.node.node_id) or originals.get(hit.node.node_id) or hit.node
        page_obj = selector.page_for(source_node)
        dedup_key = (
            ("page", str(getattr(page_obj, "node_id", None) or id(page_obj)))
            if page_obj is not None
            else ("node", str(source_node.node_id))
        )
        if dedup_key in seen_pages:
            continue
        seen_pages.add(dedup_key)
        deduped_ranked.append(hit)
        if len(deduped_ranked) >= 5:
            break

    if lacks_source_support(
        query,
        deduped_ranked or ranked,
        model_name,
        **_extract_calibrator_signals(channels, candidates),
    ):
        return []
    window_ranked = [
        NodeWithScore(node=windows[h.node.node_id], score=h.score)
        for h in ranked
        if h.node.node_id in windows
    ]
    if formula is not None:
        window_ranked.sort(key=lambda hit: hit.node.node_id != formula.node.node_id)
    original_ranked = [
        NodeWithScore(node=originals[h.node.node_id], score=h.score)
        for h in ranked
        if h.node.node_id in originals
    ]
    anchor = next((h for h in candidates if selector.page_for(h.node) is not None), None)
    selected, final = selector.select_fused(
        original_ranked, window_ranked, top_k=top_k, recall_anchor=anchor
    )
    from .formula_lookup import asks_for_derivation

    formula_page = selector.page_for(formula.node) if formula is not None else None
    proof_position = None
    for position, hit in enumerate(selected):
        hit.node = hit.node.model_copy(deep=True)
        window = hit.node.metadata.get("evidence_window")
        if window is not None:
            page = selector.page_for(hit.node)
            if page is None:
                raise ValueError("Changed source evidence after ranking")
            if page is formula_page:
                exact = formula.node.metadata["evidence_window"]
                start = exact["source_start_char_idx"] - window["source_start_char_idx"]
                end = start + len(formula.node.text)
                if start >= 0 and hit.node.text[start:end] == formula.node.text:
                    window["matched_formula"] = {
                        "start": start,
                        "end": end,
                        "sha256": exact["source_text_sha256"],
                    }
                    if window.get("original_page_complete") and asks_for_derivation(query):
                        proof_position = position
    if proof_position is not None and len(selected) < min(top_k + 3, 20):
        cited = selector.adjacent_cited_equation(formula_page)
        if cited is not None and all(
            selector.group(hit.node) != selector.group(cited.node) for hit in selected
        ):
            trial = selected[: proof_position + 1] + [cited] + selected[proof_position + 1 :]
            total = selector._tokens(trial)
            if total <= final["context_token_limit"]:
                selected = trial
                final.update(source_pages=len(selected), reference_context_tokens=total)
    for hit in selected:
        hit.node.metadata["evidence_selection"] = {
            key: final[key]
            for key in [
                "policy",
                "reference_context_tokens",
                "source_pages",
                "context_token_limit",
                "requested_top_k",
                "rank_boundary_tie_extra",
                "recall_anchor_preserved",
                "recalled_adjacent_page_preserved",
            ]
        }
    return selected
