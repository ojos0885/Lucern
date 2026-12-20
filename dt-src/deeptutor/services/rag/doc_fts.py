"""Workspace FTS database for source chunks, whole pages and learner annotations."""

from __future__ import annotations

from contextlib import closing, nullcontext
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Literal, Sequence

from deeptutor.reading.bilingual_query import rrf_fuse_ranked_lists, split_subqueries
from deeptutor.services.path_service import get_path_service

from .fts_chunks import ChunkSearch
from .fts_schema import FTS_DB_FILENAME, database_path, initialize
from .fts_tokens import build_fts_match as build_safe_fts_query
from .fts_tokens import encode_fts_tokens

EPISTEMIC_LEARNER_ROLE = "learner_hypothesis_verify_against_source"
AnnotationSourceKind = Literal["annotation", "handwritten_derivation", "pocket_capture"]
VALID_ANNOTATION_SOURCES: frozenset[str] = frozenset(
    {"annotation", "handwritten_derivation", "pocket_capture"}
)

_WRITE_LOCK = threading.Lock()


def tokenize_fts_text(raw: str) -> str:
    return " ".join(encode_fts_tokens(raw))


class DocumentFtsIndex(ChunkSearch):
    """Local dual-granularity search database, shared with the optional reading workspace."""

    def __init__(self, db_path: Path | None = None, *, read_only: bool = False) -> None:
        if db_path is None:
            reading_dir = get_path_service().get_reading_dir()
            db_path = reading_dir / FTS_DB_FILENAME
        self.db_path = database_path(Path(db_path), read_only=read_only)
        self._read_only = read_only
        self._df_cache: dict[str, int | None] = {}
        self._df_expires = 0.0
        self._df_lock = threading.Lock()
        if not read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        from deeptutor.services.storage.sqlite_conn import connect_sqlite

        if self._read_only:
            return connect_sqlite(
                self.db_path.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=10.0,
                row_factory=sqlite3.Row,
            )
        return connect_sqlite(
            self.db_path,
            timeout=10.0,
            row_factory=sqlite3.Row,
        )

    def _init_schema(self) -> None:
        with _WRITE_LOCK, closing(self._connect()) as conn:
            initialize(conn)

    def index_material_units(
        self,
        *,
        material_id: str,
        title: str,
        revision: str,
        units: Sequence[tuple[int, str]],
    ) -> int:
        """Directly index `(locator, text)` pairs for one material (useful for ingest hooks & tests)."""
        mid = str(material_id or "").strip()
        if not mid:
            return 0
        now_ms = int(time.time() * 1000)
        rows = (
            (
                mid,
                str(title or mid),
                int(loc),
                str(text or "").strip(),
                tokenize_fts_text(f"{title or mid}\n{text or ''}"),
            )
            for loc, text in units
            if str(text or "").strip()
        )
        with _WRITE_LOCK, closing(self._connect()) as conn:
            conn.execute("DELETE FROM doc_units_fts WHERE material_id = ?", (mid,))
            cursor = conn.executemany(
                "INSERT INTO doc_units_fts (material_id, material_title, locator, body, search_tokens) VALUES (?, ?, ?, ?, ?)",
                rows,
            )
            conn.execute(
                """
                INSERT INTO fts_indexed_materials (material_id, title, revision, unit_count, indexed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(material_id) DO UPDATE SET
                    title = excluded.title,
                    revision = excluded.revision,
                    unit_count = excluded.unit_count,
                    indexed_at = excluded.indexed_at
                """,
                (mid, str(title or mid), str(revision or "1"), cursor.rowcount, now_ms),
            )
            conn.commit()
        with self._df_lock:
            self._df_cache.clear()
        return cursor.rowcount

    def delete_material(self, material_id: str) -> None:
        """Remove a deleted material's FTS5 text rows, annotation rows, and revision marker."""
        mid = str(material_id or "").strip()
        if not mid:
            return
        with _WRITE_LOCK, closing(self._connect()) as conn:
            conn.execute("DELETE FROM doc_units_fts WHERE material_id = ?", (mid,))
            conn.execute("DELETE FROM fts_indexed_materials WHERE material_id = ?", (mid,))
            conn.execute("DELETE FROM annotations_fts WHERE material_id = ?", (mid,))
            conn.execute("DELETE FROM reading_annotations_meta WHERE material_id = ?", (mid,))
            conn.commit()

    def _document_frequency(
        self, terms: set[str], *, connection: sqlite3.Connection | None = None
    ) -> dict[str, int]:
        import time

        with self._df_lock:
            now = time.monotonic()
            if now >= self._df_expires or len(self._df_cache) > 8192:
                self._df_cache.clear()
                self._df_expires = now + 60.0
            missing = sorted(terms.difference(self._df_cache))
            if missing:
                session = (
                    nullcontext(connection) if connection is not None else closing(self._connect())
                )
                with session as conn:
                    for start in range(0, len(missing), 500):
                        batch = missing[start : start + 500]
                        rows = conn.execute(
                            "SELECT term, doc FROM doc_units_vocab WHERE term IN (SELECT value FROM json_each(?))",
                            (json.dumps(batch),),
                        )
                        self._df_cache.update(dict.fromkeys(batch))
                        self._df_cache.update({str(row[0]): int(row[1]) for row in rows})
            return {term: freq for term in terms if (freq := self._df_cache[term]) is not None}

    def upsert_annotation_entry(
        self,
        *,
        entry_id: str,
        material_id: str,
        locator: int,
        source_kind: AnnotationSourceKind = "annotation",
        text: str,
        quote: str = "",
    ) -> bool:
        """Index a learner margin note or handwritten derivation separately from ground-truth text."""
        with _WRITE_LOCK, closing(self._connect()) as conn, conn:
            return self._index_annotation(
                conn, entry_id, material_id, locator, source_kind, text, quote
            )

    @staticmethod
    def _index_annotation(conn, entry_id, material_id, locator, source_kind, text, quote):
        eid = str(entry_id or "").strip()[:120]
        cleaned_text = str(text or "").strip()[:4000]
        cleaned_quote = str(quote or "").strip()[:1200]
        body = f"{cleaned_quote}\n{cleaned_text}".strip()
        if not eid or not body:
            return False
        kind = source_kind if source_kind in VALID_ANNOTATION_SOURCES else "annotation"
        now_ms = int(time.time() * 1000)
        conn.execute("DELETE FROM annotations_fts WHERE entry_id = ?", (eid,))
        conn.execute(
            """
            INSERT INTO annotations_fts (entry_id, material_id, locator, source_kind, body, search_tokens)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                eid,
                str(material_id or "").strip()[:160],
                max(0, int(locator or 0)),
                kind,
                body,
                tokenize_fts_text(body),
            ),
        )
        conn.execute(
            """
            INSERT INTO reading_annotations_meta (entry_id, material_id, locator, source_kind, quote, text, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(entry_id) DO UPDATE SET
                material_id = excluded.material_id,
                locator = excluded.locator,
                source_kind = excluded.source_kind,
                quote = excluded.quote,
                text = excluded.text,
                updated_at = excluded.updated_at
            """,
            (
                eid,
                str(material_id or "").strip()[:160],
                max(0, int(locator or 0)),
                kind,
                cleaned_quote,
                cleaned_text,
                now_ms,
            ),
        )
        return True

    def delete_annotation_entry(self, entry_id: str) -> None:
        eid = str(entry_id or "").strip()[:120]
        if not eid:
            return
        with _WRITE_LOCK, closing(self._connect()) as conn:
            conn.execute("DELETE FROM annotations_fts WHERE entry_id = ?", (eid,))
            conn.execute("DELETE FROM reading_annotations_meta WHERE entry_id = ?", (eid,))
            conn.commit()

    def search_annotations_fts(
        self,
        *,
        query: str,
        material_id: str = "",
        allowed_material_ids: set[str] | None = None,
        page_window: tuple[int, int] | None = None,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        """Query user margin notes & handwritten derivations with mandatory epistemic role tagging."""
        fts_expr = build_safe_fts_query(query)
        if not fts_expr:
            return []
        if allowed_material_ids is not None and len(allowed_material_ids) == 0:
            return []

        clauses = ["annotations_fts MATCH ?"]
        params: list[Any] = [fts_expr]
        if page_window is not None:
            clauses.append("CAST(annotations_fts.locator AS INTEGER) BETWEEN ? AND ?")
            params.extend(page_window)
        if material_id:
            clauses.append("annotations_fts.material_id = ?")
            params.append(material_id)
        if allowed_material_ids is not None:
            placeholders = ",".join("?" for _ in allowed_material_ids)
            clauses.append(f"annotations_fts.material_id IN ({placeholders})")
            params.extend(sorted(allowed_material_ids))

        safe_limit = max(1, min(20, int(limit)))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                # The predicates are fixed and the material IDs and search expression are bound.
                f"""
                SELECT annotations_fts.entry_id,
                       annotations_fts.material_id,
                       annotations_fts.locator,
                       annotations_fts.source_kind,
                       m.quote,
                       m.text,
                       snippet(annotations_fts, 4, '', '', ' … ', 24) AS snip,
                       bm25(annotations_fts) AS rank_score
                FROM annotations_fts
                LEFT JOIN reading_annotations_meta m ON m.entry_id = annotations_fts.entry_id
                WHERE {" AND ".join(clauses)}
                ORDER BY rank_score ASC
                LIMIT ?
                """,  # nosec B608
                [*params, safe_limit],
            ).fetchall()

        return [
            {
                "entry_id": str(r["entry_id"]),
                "material_id": str(r["material_id"] or ""),
                "locator": int(r["locator"] or 0),
                "source_kind": str(r["source_kind"] or "annotation"),
                "quote": str(r["quote"] or "")[:300],
                "text": str(r["text"] or r["snip"] or "")[:600],
                "snippet": str(r["snip"] or "")[:240],
                "epistemic_role": EPISTEMIC_LEARNER_ROLE,
            }
            for r in rows
        ]

    def _run_single_fts_query(
        self,
        conn: sqlite3.Connection,
        *,
        fts_expr: str,
        exclude_material_id: str,
        allowed_material_ids: set[str] | None,
        fetch_limit: int,
    ) -> list[dict[str, Any]]:
        clauses = ["doc_units_fts MATCH ?"]
        params: list[Any] = [fts_expr]
        if exclude_material_id:
            clauses.append("material_id != ?")
            params.append(exclude_material_id)
        if allowed_material_ids is not None:
            placeholders = ",".join("?" for _ in allowed_material_ids)
            clauses.append(f"material_id IN ({placeholders})")
            params.extend(sorted(allowed_material_ids))

        where_sql = " AND ".join(clauses)
        rows = conn.execute(
            # The predicates are fixed and the material IDs and search expression are bound.
            f"""
            SELECT material_id,
                   material_title,
                   locator,
                   snippet(doc_units_fts, 3, '', '', ' … ', 28) AS snip,
                   bm25(doc_units_fts) AS rank_score
            FROM doc_units_fts
            WHERE {where_sql}
            ORDER BY rank_score ASC
            LIMIT ?
            """,  # nosec B608
            [*params, fetch_limit],
        ).fetchall()
        return [
            {
                "material_id": str(row["material_id"]),
                "material_title": str(row["material_title"] or row["material_id"]),
                "locator": int(row["locator"] or 1),
                "snippet": str(row["snip"] or "")[:240],
                "match_mode": "fts5_bm25",
            }
            for row in rows
        ]

    def search_units_fts(
        self,
        *,
        query: str,
        exclude_material_id: str = "",
        allowed_material_ids: set[str] | None = None,
        limit: int = 8,
        diversity_mode: Literal["balanced", "lookup"] = "balanced",
    ) -> list[dict[str, Any]]:
        """BM25 cross-book search in <5ms with bilingual expansion, sub-query RRF & per-doc floor quota."""
        if allowed_material_ids is not None and len(allowed_material_ids) == 0:
            return []

        if self._read_only:
            with closing(self._connect()) as conn:
                if not conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='doc_units_fts'"
                ).fetchone():
                    return self._read_historical_sources(
                        conn, query, exclude_material_id, allowed_material_ids, limit
                    )

        subqueries = split_subqueries(query, max_parts=4)
        exprs = [
            expr
            for sq in subqueries
            if (expr := build_safe_fts_query(sq, document_frequency=self._document_frequency))
        ]
        full_expr = build_safe_fts_query(query, document_frequency=self._document_frequency)
        if full_expr and full_expr not in exprs:
            exprs.append(full_expr)
        if not exprs:
            return []

        safe_limit = max(1, min(30, int(limit)))
        single_material_scope = allowed_material_ids is not None and len(allowed_material_ids) == 1
        fetch_cap = max(safe_limit * 3, 18)

        with closing(self._connect()) as conn:
            ranked_lists = [
                self._run_single_fts_query(
                    conn,
                    fts_expr=expr,
                    exclude_material_id=exclude_material_id,
                    allowed_material_ids=allowed_material_ids,
                    fetch_limit=fetch_cap,
                )
                for expr in exprs
            ]

            # Per-document floor quota: when multiple materials are explicitly scoped (e.g. 2-6 books),
            # ensure smaller documents (like a 10-page handout next to a 700-page textbook) still surface!
            floor_hits: list[dict[str, Any]] = []
            if allowed_material_ids is not None and 2 <= len(allowed_material_ids) <= 8:
                primary_expr = full_expr or exprs[-1]
                for mid in sorted(allowed_material_ids):
                    if exclude_material_id and mid == exclude_material_id:
                        continue
                    doc_hits = self._run_single_fts_query(
                        conn,
                        fts_expr=primary_expr,
                        exclude_material_id="",
                        allowed_material_ids={mid},
                        fetch_limit=2,
                    )
                    if doc_hits:
                        floor_hits.append(doc_hits[0])

        non_empty = [lst for lst in ranked_lists if lst]
        if not non_empty and not floor_hits:
            return []

        if len(non_empty) > 1:
            fused = rrf_fuse_ranked_lists(
                non_empty,
                key_fn=lambda row: (row["material_id"], row["locator"]),
                limit=max(safe_limit * 2, 16),
                guarantee_top_per_list=True,
            )
            for item in fused:
                item["match_mode"] = "fts5_rrf"
        else:
            fused = list(non_empty[0]) if non_empty else []

        if diversity_mode == "lookup":
            max_per_material = min(safe_limit, 5)
        elif single_material_scope:
            max_per_material = safe_limit
        elif allowed_material_ids and len(allowed_material_ids) <= 4:
            max_per_material = max(2, safe_limit // len(allowed_material_ids))
        else:
            top = [row["material_id"] for row in fused[: max(safe_limit, 5)]]
            dominant = bool(
                top
                and (
                    top[:2] == [top[0], top[0]] or top.count(top[0]) >= max(3, (len(top) + 1) // 2)
                )
            )
            max_per_material = min(
                safe_limit, max(4, safe_limit - 1) if dominant else max(3, safe_limit // 2)
            )
        out: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, int]] = set()
        per_mat: dict[str, int] = {}

        def _append_hit(hit: dict[str, Any], *, bypass_cap: bool = False) -> None:
            if len(out) >= safe_limit:
                return
            mid = str(hit["material_id"])
            loc = int(hit["locator"])
            key = (mid, loc)
            if key in seen_keys:
                return
            if not bypass_cap and per_mat.get(mid, 0) >= max_per_material:
                return
            seen_keys.add(key)
            per_mat[mid] = per_mat.get(mid, 0) + 1
            out.append(hit)

        # Guarantee top floor hit for each scoped material first when multi-doc scoped
        for hit in floor_hits:
            _append_hit(hit, bypass_cap=True)
        for hit in fused:
            _append_hit(hit)
        # If diversity cap left slots open, backfill from fused
        if diversity_mode != "lookup" and len(out) < safe_limit:
            for hit in fused:
                _append_hit(hit, bypass_cap=True)
        return out

    @staticmethod
    def _read_historical_sources(conn, query, exclude, allowed, limit):
        from deeptutor.services.rag.pipelines.native.lexical_tokenizer import (
            lexical_query_tokens,
        )

        words = [
            word.split(":", 1)[1]
            for word in lexical_query_tokens(query)
            if word.startswith(("word:", "c2:", "math:", "num:", "sym:", "c1:"))
        ]
        match = " OR ".join(
            '"' + term.replace('"', '""') + '"' for term in dict.fromkeys(words) if term
        )
        if not match:
            return []
        grant = None if allowed is None else json.dumps(sorted(allowed))
        rows = conn.execute(
            """SELECT material_id,material_title,locator,body FROM reading_units_fts
            WHERE reading_units_fts MATCH ? AND material_id != ? AND (? IS NULL OR material_id IN (SELECT value FROM json_each(?)))
            ORDER BY bm25(reading_units_fts) LIMIT ?""",
            (match, exclude, grant, grant, max(1, min(int(limit), 30))),
        )
        return [
            dict(
                material_id=r[0],
                material_title=r[1],
                locator=int(r[2]),
                snippet=str(r[3])[:240],
                match_mode="fts5_bm25",
            )
            for r in rows
        ]
