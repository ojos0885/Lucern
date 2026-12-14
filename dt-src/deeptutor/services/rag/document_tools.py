"""Turn-bound tools shared by native RAG and historical PageIndex selections."""

from dataclasses import replace
import json
import re

from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolResult

from .document_primitives import TurnRetrievalBudget, doc_outline, doc_read, link_table_neighbors, scoped_documents
from .native_search import make_router, registered_scope

_IMAGE_PLACEHOLDER_RE = re.compile(r"\[图片\s*\d+(?::[^\]]*)?\]")


def _strip_placeholders(text) -> str:
    return _IMAGE_PLACEHOLDER_RE.sub("", str(text or "")).strip()


def _page_evidence(start, end, sources, image_pages, failures):
    texts = {row.get("locator") for row in sources if _strip_placeholders(row.get("evidence_text"))}
    return [
        {"locator": loc, "has_text": loc in texts, "has_image": loc in image_pages,
         "failure": failures.get(loc)}
        for loc in range(start, end + 1)
    ]


def _write_recovered_pages_to_parse_cache(
    full_digest: str,
    source_path,
    recovered_pages: dict[int, str],
    *,
    engine: str = "vision_ocr",
) -> None:
    """Persist live OCR-recovered pages back into data/parse_cache for future <10ms reads."""
    if not full_digest or not recovered_pages:
        return
    try:
        from pathlib import Path

        from deeptutor.services.file_io import atomic_write_text
        from deeptutor.services.parsing import cache as parse_cache
        from deeptutor.services.path_service import get_parse_cache_roots

        roots = get_parse_cache_roots()
        if not roots:
            return
        cache_root = Path(roots[0])
        source_hash = full_digest[:16]
        sig_hash = "vision_ocr_bridge"
        workdir = parse_cache.signature_dir(cache_root, source_hash, sig_hash)
        stem = Path(source_path).stem or source_hash
        content_dir = workdir / "auto"
        cl_path = content_dir / f"{stem}_content_list.json"
        md_path = content_dir / f"{stem}.md"

        existing_by_idx: dict[int, str] = {}
        if cl_path.is_file():
            try:
                loaded = json.loads(cl_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    for block in loaded:
                        if isinstance(block, dict):
                            idx = block.get("page_idx", block.get("page_index"))
                            txt = str(block.get("text") or "").strip()
                            if type(idx) is int and txt:
                                existing_by_idx[idx] = txt
            except (OSError, ValueError):
                pass

        for pno, text in recovered_pages.items():
            cleaned = str(text or "").strip()
            if pno >= 1 and cleaned:
                existing_by_idx[pno - 1] = cleaned

        if not existing_by_idx:
            return

        workdir = parse_cache.reserve(cache_root, source_hash, sig_hash)
        content_dir = workdir / "auto"
        content_dir.mkdir(parents=True, exist_ok=True)
        blocks = [
            {"type": "text", "page_idx": idx, "text": existing_by_idx[idx]}
            for idx in sorted(existing_by_idx)
        ]
        atomic_write_text(
            cl_path,
            json.dumps(blocks, ensure_ascii=False, separators=(",", ":")),
        )
        atomic_write_text(
            md_path,
            "\n\n".join(existing_by_idx[idx] for idx in sorted(existing_by_idx)),
        )
        norm_engine = "vision_ocr" if str(engine or "").startswith("vlm:") else (str(engine or "vision_ocr") or "vision_ocr")
        parse_cache.write_manifest(
            workdir,
            {
                "engine": norm_engine,
                "signature": sig_hash,
                "source_hash": source_hash,
                "source_digest": full_digest,
                "source_name": Path(source_path).name,
            },
        )
    except Exception:
        pass


_STRING = {"type": "string"}
_PAGE = {"type": "integer", "minimum": 1}
_TOOLS = {
    "doc_outline": (
        "List document sections and their locator ranges.",
        {"doc_id": _STRING, "chapter_query": _STRING},
        [],
    ),
    "doc_search": (
        "Find cited passages in the selected documents.",
        {"query": _STRING, "doc_id": _STRING},
        ["query"],
    ),
    "doc_read": (
        "Read a range of physical pages or document locations.",
        {
            "doc_id": _STRING,
            "start_locator": _PAGE,
            "end_locator": _PAGE,
            "include_visuals": {"type": "boolean"},
        },
        ["doc_id", "start_locator"],
    ),
}


class DocumentTool(BaseTool):
    deferred = True
    provider_kind = "pageindex"
    provider_id = "pageindex-oss"

    def __init__(self, name, hub, scope, router, budget):
        self.tool_name, self.hub, self.scope, self.router, self.budget = (
            name,
            hub,
            scope,
            router,
            budget,
        )

    def get_definition(self):
        description, props, required = _TOOLS[self.tool_name]
        return ToolDefinition(
            name=self.tool_name,
            description=description,
            raw_parameters={
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
        )

    async def execute(self, **kwargs):
        doc = kwargs.get("doc_id")
        page_failures = {}
        sources = []
        if self.tool_name == "doc_outline":
            result = doc_outline(self.hub, self.scope, doc, kwargs.get("chapter_query"))
        elif self.tool_name == "doc_read":
            from pathlib import Path

            from deeptutor.reading.scanned_page_bridge import bridge_scanned_kb_pages
            from deeptutor.services.rag.source_pages import _resolve_reading_cache_root
            from deeptutor.services.rag.source_visuals import _cached_sha256_file, source_file

            stop_state = getattr(self, "_scanned_stop_loss_state", None)
            if stop_state is None:
                stop_state = {}
                self._scanned_stop_loss_state = stop_state

            start_loc = int(kwargs["start_locator"])
            end_loc = int(kwargs.get("end_locator") or start_loc)
            language = str(kwargs.get("language") or "en")
            docs = scoped_documents(self.hub, self.scope)
            doc_info = docs.get(doc) if doc else None
            filename = str((doc_info or {}).get("filename") or doc or "")
            state_key = f"doc:{doc}"

            sources = doc_read(
                self.hub,
                self.scope,
                doc,
                start_loc,
                end_loc,
                include_visuals=kwargs.get("include_visuals", False),
            )

            if doc_info and filename.lower().endswith(".pdf") and doc_info.get("locator_kind") != "section":
                by_loc = {int(r.get("locator") or 0): r for r in sources if r.get("locator")}
                # doc_read has already applied the grant, extent and page window.
                req_pages = sorted(by_loc)[:4]
                empty_pages = [
                    p
                    for p in req_pages
                    if p not in by_loc or not _strip_placeholders(by_loc[p].get("evidence_text"))
                ]
                if empty_pages:
                    pdf_path = None
                    if hasattr(self.hub, "resolve_raw"):
                        try:
                            pdf_path = self.hub.resolve_raw(doc, allowed_doc_ids=set(docs))
                        except Exception:
                            pdf_path = None
                    if pdf_path is None and getattr(self.hub, "root", None):
                        hub_parent = Path(self.hub.root).parent
                        for kb_id in sorted(self.scope.kb_ids):
                            for candidate_kb in (
                                hub_parent / "knowledge_bases" / kb_id,
                                hub_parent / kb_id,
                            ):
                                try:
                                    pdf_path = source_file(candidate_kb, filename)
                                    break
                                except (OSError, ValueError):
                                    continue
                            if pdf_path is not None:
                                break
                    if pdf_path is not None and pdf_path.is_file():
                        digest = str((doc_info or {}).get("sha256") or "") or _cached_sha256_file(pdf_path)
                        cache_root = _resolve_reading_cache_root(None)
                        bridge = await bridge_scanned_kb_pages(
                            pdf_path,
                            digest,
                            cache_root,
                            empty_pages,
                            language=language,
                            state_key=state_key,
                            stop_loss_state=stop_state,
                            is_pdf=True, revision=doc_info["active_rev"],
                            event_sink=kwargs.get("event_sink"),
                        )
                        page_failures = bridge.page_failures
                        if bridge.recovered_pages:
                            for pno, md in bridge.recovered_pages.items():
                                if pno in by_loc:
                                    by_loc[pno]["evidence_text"] = md
                                    by_loc[pno]["content"] = md
                                else:
                                    row = {
                                        "doc_id": doc,
                                        "document_key": doc,
                                        "source": filename,
                                        "locator": pno,
                                        "physical_page": pno,
                                        "page": pno,
                                        "evidence_text": md,
                                        "content": md,
                                        "revision": (doc_info or {}).get("active_rev", 1),
                                        "view": "ocr_bridge",
                                    }
                                    sources.append(row)
                            sources.sort(key=lambda r: int(r.get("locator") or 0))
                        elif bridge.scanned_pdf_no_text_layer and not any(
                            _strip_placeholders(r.get("evidence_text")) for r in sources
                        ):
                            return ToolResult(
                                content=json.dumps(
                                    {
                                        "error": "scanned_pdf_no_text_layer",
                                        "scanned_pdf_no_text_layer": True,
                                        "no_further_page_reads": bridge.no_further_page_reads,
                                        "message": bridge.message,
                                        "sources": sources,
                                    },
                                    ensure_ascii=False,
                                ),
                                sources=sources,
                                metadata={
                                    "sources": sources,
                                    "scanned_pdf_no_text_layer": True,
                                    "no_further_page_reads": bridge.no_further_page_reads,
                                    "stop_loss_triggered": bridge.stop_loss_triggered,
                                    "stop_loss_short_circuit": bridge.stop_loss_short_circuit,
                                    "page_failures": bridge.page_failures,
                                },
                            )
            result = sources
        else:
            scope = (
                self.scope if doc is None else replace(self.scope, document_keys=frozenset({doc}))
            )
            if self.router is not None:
                bundle = await self.router.retrieve(scope, kwargs["query"], self.budget)
                sources = bundle.sources
                result = bundle.as_result(kwargs["query"])
            else:
                result = {"sources": [], "error_type": "document_index_not_ready"}
        return ToolResult(
            content=json.dumps(result, ensure_ascii=False),
            sources=sources,
            metadata={"sources": sources, **({"page_failures": page_failures} if page_failures else {})},
        )


def native_tool_bundle(base, kb, provider, *, budget=None):
    from .pipelines.pageindex.tools import PageIndexSDKToolBundle

    registered = registered_scope(base, kb, provider, {})
    if registered is None:
        return None
    hub, scope, owner = registered
    docs = scoped_documents(hub, scope)
    router = make_router(hub, scope, owner) if docs else None
    budget = budget or TurnRetrievalBudget()
    return PageIndexSDKToolBundle(
        provider,
        tuple(DocumentTool(name, hub, scope, router, budget) for name in _TOOLS),
        "Use doc_outline to navigate, doc_search to locate evidence and doc_read to check cited passages.",
        {data["filename"]: doc for doc, data in docs.items()},
    )


class CombinedDocumentTool(BaseTool):
    deferred = True
    provider_kind = "pageindex"
    provider_id = "pageindex-oss"

    def __init__(self, tools):
        self.tools = tools

    def get_definition(self):
        return self.tools[0].get_definition()

    async def execute(self, **kwargs):
        results = [await tool.execute(**kwargs) for tool in self.tools]
        sources = []
        seen = set()
        for result in results:
            for row in result.sources:
                key = (row["doc_id"], row["locator"], row.get("chunk_id"))
                if key not in seen:
                    sources.append(row)
                    seen.add(key)
        return ToolResult(
            content="\n".join(result.content for result in results if result.content),
            sources=sources,
            metadata={"sources": sources},
        )


async def selected_document_bundles(references):
    from collections import defaultdict

    from deeptutor.multi_user.knowledge_access import resolve_kb

    from .pipelines.pageindex.tools import PageIndexSDKToolBundle, build_sdk_tool_bundle
    from .provider_binding import resolve_bound_provider

    scopes = defaultdict(list)
    legacy = []
    for reference in dict.fromkeys(references):
        resource = resolve_kb(reference, require_write=False)
        if resolve_bound_provider(resource.base_dir, resource.name) != "pageindex-oss":
            continue
        if registered_scope(resource.base_dir, resource.name, "pageindex-oss", {}) is None:
            legacy.append(resource)
        else:
            scopes[str(resource.base_dir)].append(resource.name)
    if len(legacy) > 1:
        raise ValueError("Select at most one historical PageIndex OSS library per request")
    budget = TurnRetrievalBudget()
    groups = [
        native_tool_bundle(base, names, "pageindex-oss", budget=budget)
        for base, names in scopes.items()
    ]
    bundles = []
    if groups:
        tools = (
            [
                CombinedDocumentTool(items)
                for items in zip(*(group.tools for group in groups), strict=True)
            ]
            if len(groups) > 1
            else groups[0].tools
        )
        bundles.append(
            (
                "documents",
                PageIndexSDKToolBundle(
                    "pageindex-oss",
                    tuple(tools),
                    groups[0].instructions,
                    {name: doc for group in groups for name, doc in group.documents.items()},
                ),
            )
        )
    for resource in legacy:
        bundles.append(
            (
                resource.name,
                await build_sdk_tool_bundle(
                    resource.name, str(resource.base_dir), provider="pageindex-oss"
                ),
            )
        )
    return bundles


async def native_kb_files(resource, action, arguments):
    """Adapt the existing kb_files contract to native documents when a revision is published."""
    import fnmatch
    from pathlib import Path

    from deeptutor.tools.builtin import KB_READ_PAGES_MAX_PAGES, _kb_files_limit

    registered = registered_scope(resource.base_dir, resource.name, "llamaindex", {})
    if registered is None:
        return None
    hub, scope, _ = registered
    docs = scoped_documents(hub, scope)
    if action == "list":
        from deeptutor.knowledge.doc_roles import (
            format_pool_summary_line,
            load_stored_document_roles,
            resolve_hub_document_roles,
            role_badge_label,
            summarize_kb_pools,
        )

        pattern = str(arguments.get("pattern") or "").casefold()
        language = str(arguments.get("language") or "en")
        kb_dir = Path(resource.base_dir) / resource.name
        stored_roles, _ = load_stored_document_roles(kb_dir)
        meta_by_doc: dict[str, dict] = {}
        try:
            with hub.connect(read_only=True) as conn:
                mrows = conn.execute(
                    "SELECT doc_id, metadata_json FROM ir_source_meta WHERE doc_id IN (SELECT value FROM json_each(?))",
                    (json.dumps(sorted(docs)),),
                ).fetchall()
                for mr in mrows:
                    try:
                        parsed = json.loads(mr["metadata_json"])
                        meta_by_doc[mr["doc_id"]] = parsed if isinstance(parsed, dict) else {}
                    except (ValueError, TypeError):
                        meta_by_doc[mr["doc_id"]] = {}
        except Exception:
            meta_by_doc = {}

        resolved_by_id = resolve_hub_document_roles(docs, meta_by_doc, stored_roles)
        roles_by_name: dict[str, str] = {
            str(row["filename"]): resolved_by_id[doc_id]
            for doc_id, row in docs.items()
        }

        names = sorted(roles_by_name.keys())
        matches = [
            name
            for name in names
            if not pattern
            or fnmatch.fnmatchcase(name.casefold(), pattern)
            or pattern in name.casefold()
        ]
        listed = matches[: _kb_files_limit(arguments.get("limit"))]
        pool_summary = summarize_kb_pools(roles_by_name)
        lines = [format_pool_summary_line(pool_summary, language=language)]
        lines.extend(
            f"{name} [{role_badge_label(roles_by_name[name], language=language)}]"
            for name in listed
        )
        return ToolResult(
            content="\n".join(lines),
            metadata={
                "action": action,
                "kb_name": resource.name,
                "total": len(names),
                "matched": len(matches),
                "listed": listed,
                "omitted": len(matches) - len(listed),
                "pattern": pattern,
                "unavailable": False,
                "document_roles": {name: roles_by_name[name] for name in listed},
                "pool_summary": pool_summary,
            },
        )
    source = arguments.get("source_path")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("A document path from the selected knowledge base is required")
    visible = scoped_documents(hub, replace(scope, document_keys=frozenset({source})))
    if len(visible) != 1:
        raise ValueError("The requested document is unavailable in the selected knowledge base")
    doc = next(iter(visible))
    with hub.connect(read_only=True) as conn:
        count = (
            conn.execute(
                "SELECT max(locator) FROM ir_units WHERE doc_id=? AND rev<=?",
                (doc, visible[doc]["active_rev"]),
            ).fetchone()[0]
            or 0
        )
    metadata = {
        "action": action,
        "kb_name": resource.name,
        "source_path": source,
        "total_pages": count,
    }
    if action == "outline":
        rows = doc_outline(hub, scope, doc, arguments.get("chapter_query"))
        return ToolResult(
            content="\n".join(f"{r['title']} ({r['start_page']}–{r['end_page']})" for r in rows),
            metadata={
                **metadata,
                "entries": rows,
                "total_entries": len(rows),
                "truncated": len(rows) == 160,
            },
        )
    if action != "read_pages":
        raise ValueError("Choose list, outline, or read_pages")
    start = arguments.get("start_page")
    end = arguments.get("end_page", start)
    if type(start) is not int or type(end) is not int or start < 1 or end < start or start > count:
        raise ValueError("Choose a valid document location range")
    if scope.page_window:
        start, end = max(start, scope.page_window[0]), min(end, scope.page_window[1])
        if start > min(end, count):
            raise ValueError("Requested pages are outside the selected range")
    stop = min(end, count, start + KB_READ_PAGES_MAX_PAGES - 1)
    stop_state = arguments.get("_scanned_stop_loss_state")
    if stop_state is None:
        stop_state = arguments.get("_turn_tool_state")
    language = str(arguments.get("language") or "en")
    state_key = f"kb:{resource.name}:{source}"
    page_failures = {}

    sources = doc_read(
        hub, scope, doc, start, stop, include_visuals=bool(arguments.get("include_page_images"))
    )
    model_message = None
    image_pages = []
    kb_dir = Path(resource.base_dir) / resource.name
    if source.lower().endswith(".pdf") and visible[doc].get("locator_kind") != "section":
        from hashlib import file_digest

        from deeptutor.reading.scanned_page_bridge import bridge_scanned_kb_pages
        from deeptutor.services.llm.vision_bridge import primary_llm_supports_vision
        from deeptutor.services.rag.source_pages import _resolve_reading_cache_root
        from deeptutor.services.rag.source_visuals import _cached_sha256_file, source_file
        from deeptutor.tools.builtin import _kb_read_pages

        try:
            target = source_file(kb_dir, source)
            with target.open("rb") as stream:
                authorized = file_digest(stream, "sha256").hexdigest()[:16] == doc
        except (FileNotFoundError, ValueError):
            authorized = False
            target = None

        if authorized and target is not None:
            raw_vision_flag = arguments.get("_vision_supported")
            vision_ok = (
                bool(raw_vision_flag)
                if raw_vision_flag is not None
                else primary_llm_supports_vision()
            )
            if arguments.get("include_page_images") and vision_ok:
                info, model_message = _kb_read_pages(
                    kb_dir,
                    source,
                    start_page=start,
                    end_page=stop,
                    include_page_images=True,
                    vision_supported=True,
                    prefer_compact_jpeg=True,
                )
                image_pages = info["attached_page_images"]

            full_digest = _cached_sha256_file(target)
            doc_title = Path(source).stem or source
            for row in sources:
                row["document_key"] = source
                row.setdefault("source", source)
                row.setdefault("kb_name", resource.name)
                row.setdefault("source_document_id", doc)
                row.setdefault("source_digest", full_digest)
                row.setdefault("title", doc_title)

            by_loc = {int(r.get("locator") or 0): r for r in sources if r.get("locator")}
            attached_visual_set = set(int(p) for p in image_pages) if model_message is not None else set()
            for pno in sorted(attached_visual_set):
                if pno in by_loc:
                    if not _strip_placeholders(by_loc[pno].get("evidence_text")):
                        by_loc[pno]["view"] = "visual_page"
                else:
                    row = {
                        "doc_id": doc,
                        "document_key": source,
                        "source": source,
                        "source_document_id": doc,
                        "source_digest": full_digest,
                        "kb_name": resource.name,
                        "title": doc_title,
                        "locator": pno,
                        "physical_page": pno,
                        "page": pno,
                        "evidence_text": "",
                        "content": "",
                        "revision": visible[doc]["active_rev"],
                        "view": "visual_page",
                    }
                    sources.append(row)
                    by_loc[pno] = row
            if attached_visual_set:
                sources.sort(key=lambda r: int(r.get("locator") or 0))

            empty_pages = [
                p
                for p in range(start, stop + 1)
                if p not in by_loc or not _strip_placeholders(by_loc[p].get("evidence_text"))
            ]
            if empty_pages:
                cache_root = _resolve_reading_cache_root(None)

                # Step 1 (<10ms, 0 API): check local data/parse_cache physical-page text first.
                recovered_from_parse_cache: set[int] = set()
                try:
                    from deeptutor.reading.cached_ocr import _page_text
                    from deeptutor.services.parsing import cache as parse_cache

                    hit_dir = parse_cache.lookup_best_ready(full_digest)
                    if hit_dir is not None:
                        _, blocks, _ = parse_cache.load_ir(hit_dir, source_pdf=target)
                        if blocks:
                            located = _page_text(blocks, count)
                            if located:
                                for pno in empty_pages:
                                    if 1 <= pno <= len(located):
                                        page_md = str(located[pno - 1] or "").strip()
                                        if _strip_placeholders(page_md):
                                            recovered_from_parse_cache.add(pno)
                                            if pno in by_loc:
                                                by_loc[pno]["evidence_text"] = page_md
                                                by_loc[pno]["content"] = page_md
                                                by_loc[pno]["view"] = "parse_cache"
                                            else:
                                                row = {
                                                    "doc_id": doc,
                                                    "document_key": source,
                                                    "source": source,
                                                    "source_document_id": doc,
                                                    "source_digest": full_digest,
                                                    "kb_name": resource.name,
                                                    "title": doc_title,
                                                    "locator": pno,
                                                    "physical_page": pno,
                                                    "page": pno,
                                                    "evidence_text": page_md,
                                                    "content": page_md,
                                                    "revision": visible[doc]["active_rev"],
                                                    "view": "parse_cache",
                                                }
                                                sources.append(row)
                                                by_loc[pno] = row
                                if recovered_from_parse_cache:
                                    sources.sort(key=lambda r: int(r.get("locator") or 0))
                except Exception:
                    recovered_from_parse_cache = set()

                # When the primary vision model ALREADY received direct page images
                # in `model_message`, skip redundant secondary VLM OCR on those
                # visually-attached pages so we don't burn 30-45s or trip stop-loss.
                remaining_empty_pages = [
                    p
                    for p in empty_pages
                    if p not in recovered_from_parse_cache and p not in attached_visual_set
                ]
                if remaining_empty_pages:
                    bridge = await bridge_scanned_kb_pages(
                        target,
                        full_digest,
                        cache_root,
                        remaining_empty_pages,
                        language=language,
                        state_key=state_key,
                        stop_loss_state=stop_state if isinstance(stop_state, dict) else None,
                        revision=visible[doc]["active_rev"],
                        max_pages=KB_READ_PAGES_MAX_PAGES - len(attached_visual_set),
                        # Recover missing siblings locally. An attached image is not
                        # authorization for another paid vision transcription.
                        allow_vlm=not attached_visual_set,
                        event_sink=arguments.get("event_sink"),
                    )
                    page_failures = bridge.page_failures
                    if bridge.recovered_pages:
                        for pno, md in bridge.recovered_pages.items():
                            if pno in by_loc:
                                by_loc[pno]["evidence_text"] = md
                                by_loc[pno]["content"] = md
                            else:
                                row = {
                                    "doc_id": doc,
                                    "document_key": source,
                                    "source": source,
                                    "source_document_id": doc,
                                    "source_digest": full_digest,
                                    "kb_name": resource.name,
                                    "title": doc_title,
                                    "locator": pno,
                                    "physical_page": pno,
                                    "page": pno,
                                    "evidence_text": md,
                                    "content": md,
                                    "revision": visible[doc]["active_rev"],
                                    "view": "ocr_bridge",
                                }
                                sources.append(row)
                                by_loc[pno] = row
                        sources.sort(key=lambda r: int(r.get("locator") or 0))
                        _write_recovered_pages_to_parse_cache(
                            full_digest,
                            target,
                            bridge.recovered_pages,
                            engine=bridge.engine,
                        )
                    elif (
                        bridge.scanned_pdf_no_text_layer
                        and not attached_visual_set
                        and not any(_strip_placeholders(r.get("evidence_text")) for r in sources)
                    ):
                        return ToolResult(
                            content=bridge.message,
                            sources=sources,
                            model_message=model_message,
                            metadata={
                                **metadata,
                                "start_page": start,
                                "end_page": stop,
                                "page_range_clamped": end != stop,
                                "chars_truncated": False,
                                "visual_on_hit_pages": [
                                    {"document_key": source, "page": page} for page in image_pages
                                ],
                                "scanned_pdf_no_text_layer": True,
                                "no_further_page_reads": bridge.no_further_page_reads,
                                "stop_loss_triggered": bridge.stop_loss_triggered,
                                "stop_loss_short_circuit": bridge.stop_loss_short_circuit,
                                "page_failures": page_failures,
                                "page_evidence": _page_evidence(start, stop, sources, image_pages, page_failures),
                            },
                        )
    if page_failures or any(r.get("view") in {"ocr_bridge", "parse_cache"} for r in sources):
        link_table_neighbors(hub, scope, visible, sources, full_pages=True)
    return ToolResult(
        content="\n\n".join(
            f"[{row['source']} · {row['locator']}] "
            f"{row['evidence_text'] or ('(Original scanned page image attached for direct visual reading.)' if row.get('view') == 'visual_page' else '')}"
            for row in sources
        ),
        sources=sources,
        model_message=model_message,
        metadata={
            **metadata,
            "page_evidence": _page_evidence(start, stop, sources, image_pages, page_failures),
            "page_failures": page_failures,
            "start_page": start,
            "end_page": stop,
            "page_range_clamped": end != stop,
            "chars_truncated": False,
            "visual_on_hit_pages": [{"document_key": source, "page": page} for page in image_pages],
        },
    )
