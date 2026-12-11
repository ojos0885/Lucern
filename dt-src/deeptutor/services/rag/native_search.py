"""Bind the request's resolved workspace and selected knowledge base to the IR reader."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
import logging
from pathlib import Path
import re
from typing import Any

from deeptutor.knowledge.doc_roles import (
    EXAM_TARGET_ROLES,
    REFERENCE_ROLES,
    VALID_DOC_ROLES,
    is_exam_target_query,
    load_stored_document_roles,
    resolve_doc_role_filter,
    resolve_hub_document_roles,
    strip_exam_intent_framing,
)
from deeptutor.multi_user.learning_access import assigned_reading_material_ids
from deeptutor.services.doc_hub.catalog import DocumentHub

from .doc_fts import DocumentFtsIndex
from .document_primitives import (
    RetrievalBundle,
    RetrievalScope,
    TurnRetrievalBudget,
    read_source,
    scoped_documents,
)
from .document_router import DocumentRetrievalRouter


def _published(hub, base, kb):
    receipt = base / kb / "doc-ir-index.json"
    if receipt.is_file():
        try:
            data = json.loads(receipt.read_text(encoding="utf8"))
        except (ValueError, OSError):
            return set()
        if data.get("schema") != "lucern.doc-ir.v1" or data.get("ready") is not True:
            return set()
        return set(data.get("documents") or ()) & hub.collection_ids(kb)
    return hub.collection_ids(kb) or None


def _lowest_non_thinking_effort(binding: str, model: str) -> str | None:
    try:
        from deeptutor.services.llm.query_think_policy import lowest_non_thinking_effort

        return lowest_non_thinking_effort(binding, model)
    except Exception:
        pass
    try:
        from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

        options = supported_reasoning_efforts(binding or "", model or "")
        return next((v for v in ("none", "minimal", "low") if v in options), None)
    except Exception:
        return None


async def _plan(prompt, **kwargs):
    from deeptutor.services.llm import complete, get_llm_config
    from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope

    with task_llm_scope(TaskKind.DOCUMENT_TREE_PLAN) as scoped_cfg:
        cfg = scoped_cfg
        if cfg is None:
            try:
                cfg = get_llm_config()
            except Exception:
                cfg = None
        if cfg is not None and "reasoning_effort" not in kwargs:
            binding = str(getattr(cfg, "provider_name", None) or getattr(cfg, "binding", None) or "")
            model = str(getattr(cfg, "model", None) or "")
            effort = _lowest_non_thinking_effort(binding, model)
            if effort is not None:
                kwargs["reasoning_effort"] = effort
        kwargs["max_tokens"] = 160
        return await complete(prompt, **kwargs)


def _registered_scope_with_docs(base, kb_name, provider, options):
    root = Path(base).resolve()
    names = (kb_name,) if isinstance(kb_name, str) else tuple(kb_name)
    if not names or any(not n or Path(n).name != n or n in {".", ".."} for n in names):
        return None
    hub = DocumentHub.for_kb(root / names[0])
    if not hub.db_path.is_file():
        return None
    with hub.read_session():
        groups = [_published(hub, root, n) for n in names]
        if any(g is None for g in groups):
            return None
        published = frozenset().union(*groups)
        grant = assigned_reading_material_ids()
        requested = options.get("document_keys")
        mode = options.get("mode_hint") or ("tree" if provider == "pageindex-oss" else "auto")
        if options.get("lexical_only"):
            mode = "lexical"
        low, high = options.get("page_from"), options.get("page_to")
        window = (
            None if low is None and high is None else (int(low or 1), int(high or low or 2**31 - 1))
        )
        explicit_doc_role_raw = str(options.get("doc_role") or "").strip().lower()
        explicit_roles_opt = options.get("doc_roles")
        if explicit_roles_opt is not None:
            resolved_doc_roles: frozenset[str] | None = frozenset(
                str(r).strip().lower() for r in explicit_roles_opt if str(r).strip()
            )
        elif explicit_doc_role_raw:
            resolved_doc_roles = resolve_doc_role_filter(explicit_doc_role_raw)
        else:
            resolved_doc_roles = None

        # Store ONLY exact relpath entries from metadata.json (never synthesize bare-basename keys,
        # which would falsely act as exact overrides on root files sharing a basename with a subdir file).
        role_override_map: dict[str, str] = {}
        conflicting_keys: set[str] = set()
        for kb_item in names:
            stored_roles, _ = load_stored_document_roles(root / kb_item)
            for rel_key, role_val in stored_roles.items():
                if rel_key in role_override_map and role_override_map[rel_key] != role_val:
                    conflicting_keys.add(rel_key)
                else:
                    role_override_map[rel_key] = role_val
        for conflict in conflicting_keys:
            role_override_map.pop(conflict, None)
        role_overrides = tuple(sorted(role_override_map.items()))

        scope = RetrievalScope(
            frozenset(names),
            None if grant is None else frozenset(grant),
            None if requested is None else frozenset(requested),
            window,
            (hub.root / "vector_pools.sqlite3").is_file(),
            str(mode),
            max(1, min(int(options.get("top_k") or 5), 24)),
            published_doc_ids=published,
            doc_roles=resolved_doc_roles,
            doc_role_overrides=role_overrides,
        )
        from deeptutor.services.path_service import get_path_service

        paths = get_path_service()
        owner = (
            root == paths.get_knowledge_bases_root().resolve()
            and hub.root.parent == paths.get_user_root().resolve()
        )
        docs = scoped_documents(hub, scope)
        upgraded_docs: list[str] = []
        if owner and docs:
            # Never throttle refresh_pending(): empty check is <0.2ms and OCR repairs must be visible immediately.
            hub.refresh_pending(frozenset(docs))
            try:
                from deeptutor.services.doc_hub.ingest import maybe_upgrade_doc_from_parse_cache

                single_kb_dir = (root / names[0]) if len(names) == 1 else None
                for doc_id in docs:
                    if maybe_upgrade_doc_from_parse_cache(hub, doc_id, kb_dir=single_kb_dir):
                        upgraded_docs.append(doc_id)
                if upgraded_docs:
                    docs = scoped_documents(hub, scope)
            except Exception:
                pass
        return hub, scope, owner, docs, upgraded_docs


def registered_scope(base, kb_name, provider, options):
    resolved = _registered_scope_with_docs(base, kb_name, provider, options)
    if resolved is None:
        return None
    hub, scope, owner, _docs, _upgraded = resolved
    return hub, scope, owner


def make_router(hub, scope, owner):
    path = hub.reading_dir / "doc_fts.sqlite3"
    if not path.is_file():
        return None
    from .vector_retrieval import search_native_vectors_async

    return DocumentRetrievalRouter(
        hub,
        DocumentFtsIndex(path, read_only=True),
        vector_search=search_native_vectors_async,
        plan_windows=_plan if scope.mode_hint != "lexical" else None,
        cache_summaries=owner,
    )


def _scan_pending_abstain_hint(hub, docs) -> str | None:
    if not docs or not hub.db_path.is_file():
        return None
    try:
        with hub.connect(read_only=True) as conn:
            for doc_id in docs:
                row = conn.execute(
                    "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?",
                    (doc_id,),
                ).fetchone()
                if not row or not row[0]:
                    return None
                meta = json.loads(row[0])
                ratio = meta.get("searchable_text_ratio")
                if not (
                    isinstance(ratio, (int, float))
                    and not isinstance(ratio, bool)
                    and float(ratio) < 0.05
                ) and not meta.get("scan_ocr_required"):
                    return None
    except Exception:
        return None
    return (
        "此 PDF 为扫描版/纯图文档（可检索文本不足 5%，scan_pending）。请使用用户设定的回复语言作答，"
        "不要重复尝试文本 rag 检索；请优先检查 empty_shell_short_circuit.recommended_tool_call 或调用 "
        "kb_files(action='read_pages', include_page_images=True) 按页视觉读取。"
        " (Scanned/image-only PDF: do not retry text rag search; answer in the user's configured response language.)"
    )


_logger = logging.getLogger(__name__)
_ACTIVE_VECTOR_UPGRADE_TASKS: dict[tuple[str, str, str], asyncio.Task[Any]] = {}


async def _run_vector_upgrade(hub: DocumentHub, kb_id: str, doc_id: str) -> Any:
    from .vector_retrieval import index_native_vectors

    return await index_native_vectors(
        hub,
        kb_id=kb_id,
        doc_id=doc_id,
        chunks=hub.iter_chunks(doc_id),
    )


def _schedule_vector_upgrade(hub: DocumentHub, kb_id: str, doc_id: str) -> asyncio.Task[Any]:
    key = (str(hub.root), kb_id, doc_id)
    existing = _ACTIVE_VECTOR_UPGRADE_TASKS.get(key)
    if existing is not None and not existing.done():
        return existing

    task = asyncio.create_task(
        _run_vector_upgrade(hub, kb_id, doc_id),
        name=f"vector-upgrade:{kb_id}:{doc_id}",
    )
    _ACTIVE_VECTOR_UPGRADE_TASKS[key] = task

    def _on_done(done_task: asyncio.Task[Any]) -> None:
        if _ACTIVE_VECTOR_UPGRADE_TASKS.get(key) is done_task:
            _ACTIVE_VECTOR_UPGRADE_TASKS.pop(key, None)
        if not done_task.cancelled():
            exc = done_task.exception()
            if exc is not None:
                _logger.warning(
                    "Background vector upgrade failed for kb=%s doc=%s: %s",
                    kb_id,
                    doc_id,
                    exc,
                )

    task.add_done_callback(_on_done)
    return task


def _attach_doc_roles(hub: DocumentHub, docs: dict[str, dict[str, Any]], scope: RetrievalScope) -> dict[str, dict[str, Any]]:
    """Ensure every scoped document dict carries a resolved ``doc_role``."""
    if not docs:
        return {}
    if all(info.get("doc_role") in VALID_DOC_ROLES for info in docs.values()):
        return docs
    overrides = dict(scope.doc_role_overrides) if scope.doc_role_overrides else {}
    meta_by_doc: dict[str, dict[str, Any]] = {}
    try:
        with hub.connect(read_only=True) as conn:
            rows = conn.execute(
                "SELECT doc_id, metadata_json FROM ir_source_meta WHERE doc_id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(docs)),),
            ).fetchall()
            for r in rows:
                try:
                    parsed = json.loads(r["metadata_json"])
                    meta_by_doc[r["doc_id"]] = parsed if isinstance(parsed, dict) else {}
                except (ValueError, TypeError):
                    meta_by_doc[r["doc_id"]] = {}
    except Exception:
        meta_by_doc = {}
    resolved_roles = resolve_hub_document_roles(docs, meta_by_doc, overrides)
    enriched: dict[str, dict[str, Any]] = {}
    for doc_id, info in docs.items():
        if info.get("doc_role") in VALID_DOC_ROLES:
            enriched[doc_id] = info
        else:
            enriched[doc_id] = {**info, "doc_role": resolved_roles[doc_id]}
    return enriched


_COURSE_CODE_TOKEN_RE = re.compile(r"^[a-z]{1,6}\d{2,4}[a-z]?$", re.I)


def _partition_filename_matched_tokens(
    target_docs: dict[str, dict[str, Any]],
    focused_query: str,
) -> tuple[list[str], str]:
    """Match tokens in ``focused_query`` against target-doc filenames.

    Returns ``(matched_doc_ids, remaining_topic_query)``:
    - When every meaningful (non-course-code) token matches target filename(s),
      ``remaining_topic_query`` is ``""`` (broad course-named exam-scope query ->
      serve target overview directly).
    - When a subset of tokens matches target filename(s) (e.g. course prefix
      ``"数据结构"`` in ``"数据结构 哈夫曼树"``), ``remaining_topic_query`` holds
      the residual topic terms for a second targeted search inside ``target_docs``.
    """
    raw_q = str(focused_query or "").strip()
    if not raw_q:
        return [], ""
    tokens: list[str] = []
    for raw_tok in re.split(r"[\s_/\\\-·]+", raw_q):
        tok = re.sub(r"(?:课程|科目)$", "", raw_tok.strip()).strip()
        if len(tok) >= 2:
            tokens.append(tok)
    if not tokens:
        return [], ""

    doc_matches: list[tuple[str, set[int]]] = []
    for doc_id, info in target_docs.items():
        fname = str(info.get("filename") or "")
        stem = Path(fname).stem.casefold()
        compact_stem = re.sub(r"[\s_\-·]+", "", stem)
        hit_indices = {
            idx
            for idx, tok in enumerate(tokens)
            if tok.casefold() in stem or tok.casefold() in compact_stem
        }
        if hit_indices:
            doc_matches.append((doc_id, hit_indices))

    if not doc_matches:
        return [], ""

    non_code_indices = {
        idx for idx, tok in enumerate(tokens) if not _COURSE_CODE_TOKEN_RE.fullmatch(tok)
    }
    all_indices = set(range(len(tokens)))

    # 1. Full match: all meaningful (non-course-code) tokens matched, or all tokens matched.
    full_doc_ids = [
        doc_id
        for doc_id, hits in doc_matches
        if (non_code_indices and non_code_indices.issubset(hits)) or all_indices.issubset(hits)
    ]
    if full_doc_ids:
        return full_doc_ids, ""

    # 2. Partial course-prefix match: keep the strongest filename-matched docs and isolate remaining topic terms.
    best_hit_count = max(len(hits) for _, hits in doc_matches)
    best_docs = [doc_id for doc_id, hits in doc_matches if len(hits) == best_hit_count]
    matched_union = set().union(*(hits for doc_id, hits in doc_matches if doc_id in best_docs))
    remaining_tokens = [
        tok
        for idx, tok in enumerate(tokens)
        if idx not in matched_union and not _COURSE_CODE_TOKEN_RE.fullmatch(tok)
    ]
    if not remaining_tokens:
        return best_docs, ""
    return best_docs, " ".join(remaining_tokens)


def _read_exam_target_overview(
    hub: DocumentHub,
    target_docs: dict[str, dict[str, Any]],
    scope: RetrievalScope,
    query: str,
    *,
    prioritize_doc_ids: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Read opening pages from syllabus (then past_exam) docs for broad exam-scope queries."""
    ordered_ids = sorted(
        target_docs.keys(),
        key=lambda d: (
            0 if d in prioritize_doc_ids else 1,
            0 if target_docs[d].get("doc_role") == "syllabus" else 1,
            str(target_docs[d].get("filename") or ""),
            d,
        ),
    )
    low, high = scope.page_window or (1, 2**31 - 1)
    sources: list[dict[str, Any]] = []
    with hub.connect(read_only=True) as conn:
        for doc_id in ordered_ids:
            if len(sources) >= scope.top_k:
                break
            rows = conn.execute(
                """
                SELECT u.locator
                FROM ir_units u
                WHERE u.doc_id = ?
                  AND u.locator BETWEEN ? AND ?
                  AND u.rev = (
                      SELECT MAX(v.rev) FROM ir_units v
                      WHERE v.doc_id = u.doc_id AND v.locator = u.locator AND v.rev <= ?
                  )
                  AND length(trim(u.canonical_text)) > 0
                ORDER BY u.locator ASC
                LIMIT ?
                """,
                (doc_id, low, high, target_docs[doc_id]["active_rev"], scope.top_k),
            ).fetchall()
            for r in rows:
                if len(sources) >= scope.top_k:
                    break
                page_no = int(r[0])
                item = read_source(
                    hub,
                    target_docs,
                    doc_id,
                    page_no,
                    query=query,
                    include_visuals=False,
                    full_page=True,
                )
                if item is not None:
                    sources.append(item)
    return sources


async def search_registered(base, kb_name, query, provider, options):
    registration = await asyncio.to_thread(_registered_scope_with_docs, base, kb_name, provider, options)
    if registration is None:
        return None
    hub, scope, owner, docs, upgraded_docs = registration
    explicit_doc_role_raw = str(options.get("doc_role") or "").strip().lower()
    if not docs:
        empty_res = RetrievalBundle(0).as_result(query)
        if scope.doc_roles is not None:
            empty_res["pool_isolation"] = {
                "mode": "explicit",
                "requested_doc_role": explicit_doc_role_raw or ",".join(sorted(scope.doc_roles)),
                "active_roles": sorted(scope.doc_roles),
                "fallback_used": False,
                "matched_docs": 0,
            }
        return empty_res
    if upgraded_docs and len(scope.kb_ids) == 1:
        try:
            kb_id = next(iter(scope.kb_ids))
            for doc_id in upgraded_docs:
                _schedule_vector_upgrade(hub, kb_id, doc_id)
        except Exception:
            pass
    router = make_router(hub, scope, owner)
    if router is None:
        out = {
            **RetrievalBundle(0).as_result(query),
            "error_type": "document_index_not_ready",
            "needs_reindex": True,
        }
        hint = await asyncio.to_thread(_scan_pending_abstain_hint, hub, docs)
        if hint:
            out["abstain_hint"] = hint
            out["scan_pending"] = True
        return out

    docs = await asyncio.to_thread(_attach_doc_roles, hub, docs, scope)
    pool_isolation: dict[str, Any] | None = None
    auto_dual_pool_eligible = (
        scope.doc_roles is None
        and not explicit_doc_role_raw
        and scope.document_keys is None
        and options.get("doc_roles") is None
    )

    if auto_dual_pool_eligible and is_exam_target_query(query):
        target_docs = {
            doc_id: info
            for doc_id, info in docs.items()
            if info.get("doc_role") in EXAM_TARGET_ROLES
        }
        ref_docs = {
            doc_id: info
            for doc_id, info in docs.items()
            if info.get("doc_role") in REFERENCE_ROLES
        }
        if target_docs and ref_docs:
            target_scope = replace(scope, doc_roles=EXAM_TARGET_ROLES)
            target_res = (
                await router.retrieve(
                    target_scope, query, TurnRetrievalBudget(), precomputed_docs=target_docs
                )
            ).as_result(query)
            if not target_res.get("sources") and not target_res.get("short_circuited"):
                focused_query = strip_exam_intent_framing(query)
                if focused_query and focused_query != query.strip():
                    target_res = (
                        await router.retrieve(
                            target_scope,
                            focused_query,
                            TurnRetrievalBudget(),
                            precomputed_docs=target_docs,
                        )
                    ).as_result(query)
                if not target_res.get("sources") and not target_res.get("short_circuited"):
                    if not focused_query:
                        # Broad syllabus/exam-scope overview query (no out-of-target subject term):
                        # serve directly from target_docs (syllabus first) instead of leaking thick textbooks.
                        overview_sources = await asyncio.to_thread(
                            _read_exam_target_overview, hub, target_docs, target_scope, query
                        )
                        if overview_sources:
                            target_res = RetrievalBundle(0, overview_sources).as_result(query)
                    else:
                        matched_doc_ids, residual_topic_query = _partition_filename_matched_tokens(
                            target_docs, focused_query
                        )
                        if matched_doc_ids and not residual_topic_query:
                            overview_sources = await asyncio.to_thread(
                                _read_exam_target_overview,
                                hub,
                                target_docs,
                                target_scope,
                                query,
                                prioritize_doc_ids=frozenset(matched_doc_ids),
                            )
                            if overview_sources:
                                target_res = RetrievalBundle(0, overview_sources).as_result(query)
                        elif matched_doc_ids and residual_topic_query:
                            # Course-prefixed topic query (e.g. "数据结构考纲里有没有哈夫曼树？"):
                            # search the residual topic inside target_docs before falling back to textbooks.
                            preferred_docs = {
                                d: target_docs[d]
                                for d in matched_doc_ids
                                if d in target_docs
                            }
                            if preferred_docs:
                                preferred_scope = replace(
                                    target_scope,
                                    allowed_doc_ids=frozenset(preferred_docs),
                                )
                                target_res = (
                                    await router.retrieve(
                                        preferred_scope,
                                        residual_topic_query,
                                        TurnRetrievalBudget(),
                                        precomputed_docs=preferred_docs,
                                    )
                                ).as_result(query)
                            if not target_res.get("sources") and not target_res.get("short_circuited"):
                                target_res = (
                                    await router.retrieve(
                                        target_scope,
                                        residual_topic_query,
                                        TurnRetrievalBudget(),
                                        precomputed_docs=target_docs,
                                    )
                                ).as_result(query)
            if target_res.get("sources") or target_res.get("short_circuited"):
                target_res["pool_isolation"] = {
                    "mode": "auto_exam_target",
                    "active_roles": sorted(EXAM_TARGET_ROLES),
                    "excluded_roles": sorted(REFERENCE_ROLES),
                    "fallback_used": False,
                    "exam_target_doc_count": len(target_docs),
                    "reference_doc_count": len(ref_docs),
                }
                sc = target_res.get("empty_shell_short_circuit")
                if isinstance(sc, dict) and sc.get("abstain_hint"):
                    target_res["abstain_hint"] = sc["abstain_hint"]
                    target_res["scan_pending"] = True
                return target_res
            pool_isolation = {
                "mode": "auto_exam_target_fallback_all",
                "active_roles": sorted(VALID_DOC_ROLES),
                "excluded_roles": [],
                "fallback_used": True,
                "note": "靶向池（考纲/真题）未命中，已优雅回退至全资料组检索。",
                "exam_target_doc_count": len(target_docs),
                "reference_doc_count": len(ref_docs),
            }
    elif scope.doc_roles is not None:
        pool_isolation = {
            "mode": "explicit",
            "requested_doc_role": explicit_doc_role_raw or ",".join(sorted(scope.doc_roles)),
            "active_roles": sorted(scope.doc_roles),
            "fallback_used": False,
            "matched_docs": len(docs),
        }

    result = (
        await router.retrieve(scope, query, TurnRetrievalBudget(), precomputed_docs=docs)
    ).as_result(query)
    if pool_isolation is not None:
        result["pool_isolation"] = pool_isolation
    sc = result.get("empty_shell_short_circuit")
    if isinstance(sc, dict) and sc.get("abstain_hint"):
        result["abstain_hint"] = sc["abstain_hint"]
        result["scan_pending"] = True
    elif not result.get("sources") and not result.get("abstain_hint"):
        hint = await asyncio.to_thread(_scan_pending_abstain_hint, hub, docs)
        if hint:
            result["abstain_hint"] = hint
            result["scan_pending"] = True
    return result
