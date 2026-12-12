"""Scoped outline, search and read operations over a published Document IR revision."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
from typing import Any


@dataclass(frozen=True, slots=True)
class RetrievalScope:
    kb_ids: frozenset[str]
    allowed_doc_ids: frozenset[str] | None
    document_keys: frozenset[str] | None = None
    page_window: tuple[int, int] | None = None
    embedding_ready: bool = False
    mode_hint: str = "auto"
    top_k: int = 5
    collection_kind: str = "kb"
    published_doc_ids: frozenset[str] | None = None
    doc_roles: frozenset[str] | None = None
    doc_role_overrides: tuple[tuple[str, str], ...] = ()


@dataclass(slots=True)
class TurnRetrievalBudget:
    max_hops: int = 3
    max_tokens: int = 12000
    hops: int = 0
    input_tokens: int = 0

    def authorize(self, prompt, system=""):
        # UTF-8 bytes upper-bound input tokens even for rare CJK/code points.
        cost = len(prompt.encode()) + len(system.encode()) + 32
        if self.hops >= min(self.max_hops, 3) or self.input_tokens + cost > min(
            self.max_tokens, 12000
        ):
            return False
        self.hops += 1
        self.input_tokens += cost
        return True


@dataclass(slots=True)
class RetrievalBundle:
    stage: int
    sources: list[dict] = field(default_factory=list)
    annotations: list[dict] = field(default_factory=list)
    fallback_reason: str | None = None
    empty_shell_short_circuit: dict[str, Any] | None = None

    def as_result(self, query):
        text = "\n\n".join(
            f"[{r['source']} · {r['locator']}] {r['evidence_text']}" for r in self.sources
        )
        payload = {
            "query": query,
            "provider": "document_ir",
            "retrieval_stage": self.stage,
            "sources": self.sources,
            "answer": text,
            "content": text,
            "abstained": not self.sources,
            "annotations": self.annotations,
        }
        if self.fallback_reason:
            payload["fallback_reason"] = self.fallback_reason
        if self.empty_shell_short_circuit is not None:
            payload["empty_shell_short_circuit"] = self.empty_shell_short_circuit
            if redirect := self.empty_shell_short_circuit.get("scanned_redirect"):
                payload["scanned_redirect"] = redirect
                payload["evidence_status"] = "scanned_redirect"
            payload["short_circuited"] = bool(
                self.empty_shell_short_circuit.get("short_circuited", True)
            )
            payload["readiness_state"] = self.empty_shell_short_circuit.get("readiness_state")
            if self.empty_shell_short_circuit.get("matched_outline_nodes") is not None:
                payload["matched_outline_nodes"] = self.empty_shell_short_circuit[
                    "matched_outline_nodes"
                ]
            if self.empty_shell_short_circuit.get("recommended_tool_call") is not None:
                payload["recommended_tool_call"] = self.empty_shell_short_circuit[
                    "recommended_tool_call"
                ]
        return payload


def scoped_documents(hub, scope):
    """Resolve both the collection and independent user/caller grants before exposing a row."""
    if (
        not scope.kb_ids
        or scope.allowed_doc_ids == frozenset()
        or scope.document_keys == frozenset()
        or scope.doc_roles == frozenset()
    ):
        return {}

    def argument(values):
        return None if values is None else json.dumps(sorted(values), ensure_ascii=False)

    grant, keys, published = (
        argument(scope.allowed_doc_ids),
        argument(scope.document_keys),
        argument(scope.published_doc_ids),
    )
    with hub.connect(read_only=True) as con:
        rows = con.execute(
            """SELECT d.doc_id,d.filename,d.active_rev,
                      CASE WHEN json_extract(m.metadata_json,'$.unit')='page' THEN 'physical_page'
                           ELSE coalesce(json_extract(m.metadata_json,'$.unit'),
                                         json_extract(m.metadata_json,'$.locator_kind'),
                                         CASE WHEN lower(d.filename) LIKE '%.pdf' THEN 'physical_page' END)
                      END AS locator_kind
               FROM documents d LEFT JOIN ir_source_meta m ON m.doc_id=d.doc_id WHERE
            EXISTS(SELECT 1 FROM collection_documents c WHERE c.doc_id=d.doc_id AND c.collection_kind=? AND c.collection_id IN(SELECT value FROM json_each(?)))
            AND (? IS NULL OR d.doc_id IN(SELECT value FROM json_each(?)) OR EXISTS(SELECT 1 FROM doc_aliases a WHERE a.doc_id=d.doc_id AND a.alias IN(SELECT value FROM json_each(?))))
            AND (? IS NULL OR d.doc_id IN(SELECT value FROM json_each(?)) OR d.filename IN(SELECT value FROM json_each(?)) OR EXISTS(SELECT 1 FROM doc_aliases a WHERE a.doc_id=d.doc_id AND a.alias IN(SELECT value FROM json_each(?))))
            AND (? IS NULL OR d.doc_id IN(SELECT value FROM json_each(?)))
            ORDER BY d.doc_id""",
            (
                scope.collection_kind,
                argument(scope.kb_ids),
                grant,
                grant,
                grant,
                keys,
                keys,
                keys,
                keys,
                published,
                published,
            ),
        ).fetchall()
        docs = {r["doc_id"]: dict(r) for r in rows
                if not (scope.page_window and r["locator_kind"] == "section")}
        if not docs:
            return docs

        overrides = dict(scope.doc_role_overrides) if scope.doc_role_overrides else {}
        if scope.doc_roles is None and not overrides:
            return docs

        from deeptutor.knowledge.doc_roles import resolve_hub_document_roles

        meta_rows = con.execute(
            "SELECT doc_id, metadata_json FROM ir_source_meta WHERE doc_id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(docs)),),
        ).fetchall()
        meta_by_doc: dict[str, dict[str, Any]] = {}
        for mr in meta_rows:
            try:
                parsed = json.loads(mr["metadata_json"])
                meta_by_doc[mr["doc_id"]] = parsed if isinstance(parsed, dict) else {}
            except (ValueError, TypeError):
                meta_by_doc[mr["doc_id"]] = {}

        resolved_roles = resolve_hub_document_roles(docs, meta_by_doc, overrides)
        filtered: dict[str, dict[str, Any]] = {}
        for doc_id, info in docs.items():
            role = resolved_roles[doc_id]
            info["doc_role"] = role
            if scope.doc_roles is None or role in scope.doc_roles:
                filtered[doc_id] = info
        return filtered


def doc_outline(hub, scope, doc_id=None, chapter_query=None, *, limit=100):
    docs = scoped_documents(hub, scope)
    if doc_id is not None:
        docs = {doc_id: docs[doc_id]} if doc_id in docs else {}
    low, high = scope.page_window or (1, 2**31 - 1)
    with hub.connect(read_only=True) as con:
        rows = con.execute(
            """SELECT o.* FROM ir_outline o WHERE o.doc_id IN(SELECT value FROM json_each(?))
            AND o.rev=(SELECT MAX(t.rev) FROM ir_outline t WHERE t.doc_id=o.doc_id AND t.rev<=(SELECT active_rev FROM documents WHERE doc_id=o.doc_id))
            AND o.end_page>=? AND o.start_page<=? AND (? IS NULL OR instr(lower(o.title),lower(?))>0)
            ORDER BY o.doc_id,o.start_page,o.end_page DESC,o.node_id LIMIT ?""",
            (
                json.dumps(sorted(docs)),
                low,
                high,
                chapter_query,
                chapter_query,
                max(1, min(int(limit), 160)),
            ),
        )
        nodes = [dict(r) for r in rows]
        if not nodes:
            return []
        # Old IR revisions may still contain first/last-page guesses. Validate
        # visual nodes against their printed labels before they can drive a read.
        visual = {}
        counts = {}
        for row in con.execute(
            """SELECT m.doc_id, m.metadata_json,
                      (SELECT e.page_count FROM ir_extent e WHERE e.doc_id=m.doc_id
                       AND e.rev<=d.active_rev ORDER BY e.rev DESC LIMIT 1) AS page_count
               FROM ir_source_meta m JOIN documents d ON d.doc_id=m.doc_id
               WHERE m.doc_id IN (SELECT value FROM json_each(?))
               AND json_extract(m.metadata_json, '$.toc_source') = 'vision_smart_toc'""",
            (json.dumps(sorted({node["doc_id"] for node in nodes})),),
        ):
            meta = json.loads(row["metadata_json"])
            offset = meta.get("printed_page_offset")
            counts[row["doc_id"]] = row["page_count"] or 0
            visual[row["doc_id"]] = {
                (item.get("locator"), item.get("title")) for item in meta.get("outline") or ()
                if isinstance(item, dict) and type(offset) is int and not item.get("synthesised")
                and type(item.get("locator")) is int
                and type(item.get("printed_page")) is int and item["printed_page"] > 0
                and item["printed_page"] + offset == item.get("locator")
            }
        return [
            node for node in nodes
            if node["doc_id"] not in visual
            or (
                1 <= node["start_page"] <= node["end_page"] <= counts[node["doc_id"]]
                and (node["start_page"], node["title"]) in visual[node["doc_id"]]
            )
        ]


def read_source(
    hub,
    docs,
    doc,
    page,
    *,
    query="",
    chunk_id="",
    text="",
    include_visuals=False,
    prefer_native=False,
    full_page=False,
):
    try:
        row = hub.read_page(doc, page, rev=docs[doc]["active_rev"], allowed_doc_ids=set(docs))
    except KeyError:
        return None
    if not row:
        return None
    canonical = row["canonical_text"]
    if sha256(canonical.encode()).hexdigest() != row["canonical_sha256"]:
        return None
    source = row["native_safe_text"] if prefer_native else canonical
    anchor = source.find(text) if text else -1
    if text and anchor < 0:
        return None
    if anchor < 0 and query:
        anchor = source.casefold().find(query.casefold())
    if anchor < 0:
        words = [w for w in re.findall(r"[\w.]+", query) if len(w) >= 3]
        anchor = next(
            (
                n
                for w in sorted(words, key=len, reverse=True)
                if (n := source.casefold().find(w.casefold())) >= 0
            ),
            0,
        )
    begin = max(0, anchor - 140)
    excerpt = source if full_page else source[begin : begin + max(900, min(2000, len(text) + 160))]
    if not full_page and not excerpt.strip():
        return None
    out = {
        "doc_id": doc,
        "document_key": doc,
        "source": docs[doc]["filename"],
        "locator": page,
        "canonical_sha256": row["canonical_sha256"],
        "source_sha256": sha256(source.encode()).hexdigest(),
        "window_sha256": sha256(excerpt.encode()).hexdigest(),
        "evidence_text": excerpt,
        "content": excerpt,
        "chunk_id": chunk_id,
        "revision": docs[doc]["active_rev"],
        "view": "native" if prefer_native else "canonical",
    }
    if docs[doc].get("doc_role"):
        out["doc_role"] = docs[doc]["doc_role"]
    kind = row.get("locator_kind") or docs[doc].get("locator_kind")
    if kind:
        out["locator_kind"] = kind
    if str(docs[doc]["filename"]).lower().endswith(".pdf"):
        out["locator_kind"] = kind or "physical_page"  # pre-unit legacy PDF
        physical = row.get("physical_page", page if out["locator_kind"] == "physical_page" else None)
        out["physical_page"] = physical
        if physical is None:
            return out
        out["page"] = physical
        if row.get("page_label"):
            out["page_label"] = row["page_label"]
    if include_visuals and hasattr(hub, "page_blocks"):
        blocks = hub.page_blocks(doc, page, rev=docs[doc]["active_rev"], allowed_doc_ids=set(docs))
        for i, block in enumerate(blocks):
            snippet = block.get("text") or ""
            if (
                block.get("bbox_norm") is not None
                and snippet
                and (snippet in excerpt or text and text in snippet)
            ):
                out.update(bbox_norm=block["bbox_norm"], block_id=f"{doc}:{row['rev']}:{page}:{i}")
                break
    return out


def _table_width(line):
    line = line.strip()
    if line.count("|") >= 2:
        return len(line.strip("|").split("|"))
    if "<tr" in line.lower():
        return len(re.findall(r"<t[dh]\b", line, re.I))
    return 0


def link_table_neighbors(hub, scope, docs, sources, *, full_pages=False):
    """Link only adjacent table edges. No new hit, OCR request or larger page grant."""
    low, high = scope.page_window or (1, 2**31 - 1)
    pages = {(r["doc_id"], r["locator"]): r.get("evidence_text", "")
             for r in sources if full_pages and "doc_id" in r and "locator" in r}
    probes = 0

    def page_text(doc, loc):
        nonlocal probes
        if (doc, loc) not in pages and probes < 4:
            probes += 1
            row = read_source(hub, docs, doc, loc, full_page=True)
            pages[doc, loc] = row["evidence_text"] if row else ""
        return pages.get((doc, loc), "").strip()

    for row in sources:
        doc, loc = row.get("doc_id"), row.get("locator")
        if doc not in docs or not row.get("physical_page") or not isinstance(loc, int):
            continue
        snippet = row.get("evidence_text") or ""
        if "|" not in snippet and "<tr" not in snippet.lower():
            continue
        lines = page_text(doc, loc).splitlines()
        if not lines:
            continue
        for step, edge in ((-1, lines[0]), (1, lines[-1])):
            neighbor = loc + step
            width = _table_width(edge)
            if width < 2 or not low <= neighbor <= high:
                continue
            other = page_text(doc, neighbor).splitlines()
            if other and _table_width(other[-1 if step < 0 else 0]) == width:
                key = "previous" if step < 0 else "next"
                row.setdefault("table_neighbors", {})[key] = neighbor


def doc_read(hub, scope, doc_id, start_locator, end_locator=None, *, include_visuals=False):
    docs = scoped_documents(hub, scope)
    if doc_id not in docs:
        return []
    lo, hi = scope.page_window or (1, 2**31 - 1)
    start, end = max(lo, int(start_locator)), min(hi, int(end_locator or start_locator))
    sources = [
        r
        for p in range(start, min(end, start + 23) + 1)
        if (r := read_source(hub, docs, doc_id, p, include_visuals=include_visuals, full_page=True))
    ]
    link_table_neighbors(hub, scope, docs, sources, full_pages=True)
    return sources


async def doc_search(router, scope, query, *, budget=None):
    return await router.retrieve(scope, query, budget or TurnRetrievalBudget())
