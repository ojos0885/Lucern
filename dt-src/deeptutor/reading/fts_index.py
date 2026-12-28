"""Unified 0-Token SQLite FTS5 Search & Epistemically Isolated Annotation/Handwriting Index (R90 · RT-06, RT-20b).

Design invariants:
1. **Cross-Book Text Index (`doc_units_fts`)**:
   - Replaces the O(books * 300 files) brute-force disk scan in Ghost RAG with a
     single workspace/user-scoped SQLite WAL + FTS5 (`unicode61`) index (`<5ms`).
   - Incrementally indexes only materials whose `(material_id, revision)` changed.
   - Enforces `allowed_material_ids` pre-filtering directly inside SQL `WHERE`
     clauses BEFORE BM25 `LIMIT` truncation so restricted learners never lose hits
     or leak unauthorized documents.
2. **Epistemically Isolated User Notes & Handwritten Derivations (`annotations_fts`)**:
   - Indexes user highlights, margin notes, and R86 Lasso handwritten LaTeX
     transcriptions in a separate FTS5 table so user notes NEVER silently blend
     into ground-truth textbook/paper prose.
   - Every recalled hit carries `epistemic_role = "learner_hypothesis_verify_against_source"`
     and formats via `<user_margin_note role="learner_hypothesis_verify_against_source">...</user_margin_note>`
     so downstream Tutor/Co-Writer prompts verify learner notes against the paper
     instead of echoing mistakes (RT-06).
"""

from __future__ import annotations

from contextlib import closing
import html
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal, Sequence

from deeptutor.reading.fts_schema import FTS_DB_FILENAME as FTS_DB_FILENAME
from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore
from deeptutor.services.rag.doc_fts import (
    _WRITE_LOCK,
    DocumentFtsIndex,
)
from deeptutor.services.rag.doc_fts import (
    EPISTEMIC_LEARNER_ROLE as EPISTEMIC_LEARNER_ROLE,
)
from deeptutor.services.rag.doc_fts import (
    VALID_ANNOTATION_SOURCES as VALID_ANNOTATION_SOURCES,
)
from deeptutor.services.rag.doc_fts import (
    AnnotationSourceKind as AnnotationSourceKind,
)
from deeptutor.services.rag.doc_fts import (
    tokenize_fts_text as tokenize_fts_text,
)
from deeptutor.services.rag.fts_tokens import build_fts_match as build_safe_fts_query

logger = logging.getLogger(__name__)

_LITERAL_FALLBACK_SIGNAL = re.compile(r'["\'“”‘’「」『』《》=^\\${}()+\-*/<>_]')
_LITERAL_FALLBACK_MAX_CHARS = 48

# Deterministic Chinese <-> English STEM theorem / scientist alias pairs for
# full-book PDF search fallback when a textbook prints the Latin name (e.g.
# "定理 2.7 Fermat、Rolle 与 Lagrange") while the reader searches in Chinese.
_BILINGUAL_STEM_ALIASES: tuple[tuple[str, str], ...] = (
    ("拉格朗日", "Lagrange"),
    ("罗尔", "Rolle"),
    ("柯西", "Cauchy"),
    ("费马", "Fermat"),
    ("泰勒", "Taylor"),
    ("麦克劳林", "Maclaurin"),
    ("洛必达", "Hospital"),
    ("牛顿", "Newton"),
    ("莱布尼茨", "Leibniz"),
    ("高斯", "Gauss"),
    ("格林", "Green"),
    ("斯托克斯", "Stokes"),
    ("欧拉", "Euler"),
    ("傅里叶", "Fourier"),
    ("拉普拉斯", "Laplace"),
    ("雅可比", "Jacobian"),
    ("海森", "Hessian"),
    ("克拉默", "Cramer"),
    ("施密特", "Schmidt"),
    ("贝叶斯", "Bayes"),
    ("泊松", "Poisson"),
    ("伯努利", "Bernoulli"),
    ("切比雪夫", "Chebyshev"),
    ("马尔可夫", "Markov"),
    ("狄利克雷", "Dirichlet"),
    ("阿贝尔", "Abel"),
    ("魏尔斯特拉斯", "Weierstrass"),
    ("达布", "Darboux"),
    ("黎曼", "Riemann"),
    ("勒贝格", "Lebesgue"),
    ("麦克斯韦", "Maxwell"),
    ("法拉第", "Faraday"),
    ("洛伦兹", "Lorentz"),
    ("基尔霍夫", "Kirchhoff"),
    ("库仑", "Coulomb"),
    ("安培", "Ampere"),
    ("欧姆", "Ohm"),
    ("卡诺", "Carnot"),
    ("玻尔兹曼", "Boltzmann"),
    ("普朗克", "Planck"),
    ("薛定谔", "Schrodinger"),
    ("海森堡", "Heisenberg"),
    ("阿伏伽德罗", "Avogadro"),
    ("勒夏特列", "Chatelier"),
    ("盖斯", "Hess"),
    ("能斯特", "Nernst"),
    ("阿伦尼乌斯", "Arrhenius"),
    ("孟德尔", "Mendel"),
    ("哈代", "Hardy"),
)


def bilingual_stem_alias_pairs(query: str) -> list[tuple[str, str]]:
    """Return ``(matched_source_term, target_alias)`` pairs for bilingual STEM search fallback."""
    clean = (query or "").strip()
    if not clean:
        return []
    lowered = clean.casefold()
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for zh_term, en_term in _BILINGUAL_STEM_ALIASES:
        if zh_term in clean:
            key = en_term.casefold()
            if key not in seen:
                seen.add(key)
                pairs.append((zh_term, en_term))
        elif en_term.casefold() in lowered:
            if zh_term not in seen:
                seen.add(zh_term)
                pairs.append((en_term, zh_term))
    return pairs


def bilingual_stem_fallback_queries(query: str) -> list[str]:
    return [alt for _, alt in bilingual_stem_alias_pairs(query)]


_bilingual_stem_fallback_queries = bilingual_stem_fallback_queries


def format_epistemic_margin_notes(hits: Sequence[dict[str, Any]]) -> str:
    """Format recalled user margin notes / handwritten derivations with strict epistemic XML tags (RT-06)."""
    if not hits:
        return ""
    lines: list[str] = []
    for hit in hits:
        src = html.escape(str(hit.get("source_kind") or "annotation"), quote=True)
        mid = html.escape(str(hit.get("material_id") or ""), quote=True)
        loc = int(hit.get("locator") or 0)
        text = html.escape(str(hit.get("text") or hit.get("snippet") or "").strip()[:800])
        if not text:
            continue
        lines.append(
            f'<user_margin_note role="{EPISTEMIC_LEARNER_ROLE}" '
            f'source_kind="{src}" material_id="{mid}" locator="p.{loc}">'
            f"{text}</user_margin_note>"
        )
    return "\n".join(lines)


class ReadingFtsIndex(DocumentFtsIndex):
    """Per-user/workspace SQLite FTS5 index for instant cross-book & epistemic margin-note recall."""

    def sync_from_reading_store(
        self,
        store: ReadingStore,
        *,
        allowed_material_ids: set[str] | None = None,
        max_units_per_material: int = 5000,
    ) -> int:
        """Incrementally index any new/revised ready materials from `store` into FTS5."""
        try:
            materials = store.list_materials()
        except Exception:
            return 0

        live_ready_ids: set[str] = set()
        candidates: list[tuple[str, str, str, int]] = []
        catalog_content_ids: set[str] = set()

        # When a ReadingCatalogStore DB exists, treat its live rows as authoritative for
        # any content_id registered in the catalog so independent `rm_*` copies are indexed
        # under their own material_id and deleted primary copies are pruned cleanly.
        store_root = getattr(store, "root", None)
        catalog_db = (Path(store_root) / "_catalog.sqlite3") if store_root is not None else None
        if catalog_db is not None and catalog_db.is_file():
            try:
                from deeptutor.reading.catalog_store import ReadingCatalogStore

                cat = ReadingCatalogStore(Path(store_root))
                all_cat_rows = cat.list_materials(limit=500)
                offset = len(all_cat_rows)
                while offset and offset % 500 == 0:
                    page = cat.list_materials(limit=500, offset=offset)
                    if not page:
                        break
                    all_cat_rows.extend(page)
                    offset += len(page)
                for rec in all_cat_rows:
                    cid = str(getattr(rec, "content_id", "") or "").strip()
                    if cid:
                        catalog_content_ids.add(cid)
                    mid = str(getattr(rec, "material_id", "") or "").strip()
                    st = str(getattr(rec, "status", "ready") or "ready")
                    if hasattr(rec.status, "value"):
                        st = str(rec.status.value)
                    if not mid or st != "ready":
                        continue
                    try:
                        mf = store.manifest(mid)
                    except Exception:
                        continue
                    live_ready_ids.add(mid)
                    if allowed_material_ids is not None and mid not in allowed_material_ids:
                        continue
                    rev = str(getattr(mf, "revision", "") or getattr(mf, "source_hash", "") or "1")
                    title = str(
                        getattr(rec, "title", "")
                        or getattr(rec, "filename", "")
                        or getattr(mf, "title", "")
                        or mid
                    )
                    unit_count = int(getattr(mf, "unit_count", 0) or 0)
                    candidates.append((mid, title, rev, unit_count))
            except Exception as exc:  # noqa: BLE001
                logger.debug("fts_index catalog scan skipped: %s", exc)

        for manifest in materials:
            mid = str(getattr(manifest, "material_id", "") or "")
            if not mid or str(getattr(manifest, "status", "ready")) != "ready":
                continue
            if mid in catalog_content_ids:
                # Managed by ReadingCatalogStore (either already added above or intentionally deleted)
                continue
            live_ready_ids.add(mid)
            if allowed_material_ids is not None and mid not in allowed_material_ids:
                continue
            rev = str(
                getattr(manifest, "revision", "") or getattr(manifest, "source_hash", "") or "1"
            )
            title = str(getattr(manifest, "title", "") or getattr(manifest, "filename", "") or mid)
            unit_count = int(getattr(manifest, "unit_count", 0) or 0)
            candidates.append((mid, title, rev, unit_count))

        with closing(self._connect()) as conn:
            existing = {
                str(r["material_id"]): str(r["revision"])
                for r in conn.execute(
                    "SELECT material_id, revision FROM fts_indexed_materials"
                ).fetchall()
            }

        orphans = [mid for mid in existing if mid not in live_ready_ids]
        stale = [c for c in candidates if existing.get(c[0]) != c[2]]
        if not stale and not orphans:
            return 0

        indexed = 0
        now_ms = int(time.time() * 1000)
        with _WRITE_LOCK, closing(self._connect()) as conn:
            for orphan_mid in orphans:
                conn.execute("DELETE FROM doc_units_fts WHERE material_id = ?", (orphan_mid,))
                conn.execute(
                    "DELETE FROM fts_indexed_materials WHERE material_id = ?", (orphan_mid,)
                )
            for mid, title, rev, unit_count in stale:
                rows_to_insert: list[tuple[str, str, int, str]] = []
                for loc in range(1, min(unit_count, max_units_per_material) + 1):
                    try:
                        if hasattr(store, "unit_text"):
                            text = str(store.unit_text(mid, loc) or "").strip()
                        else:
                            unit = store.read_unit(mid, loc)
                            text = (
                                str(getattr(unit, "text", "") or "").strip()
                                if unit is not None
                                else ""
                            )
                    except Exception:
                        text = ""
                    if text:
                        rows_to_insert.append(
                            (mid, title, loc, text, tokenize_fts_text(f"{title}\n{text}"))
                        )
                conn.execute("DELETE FROM doc_units_fts WHERE material_id = ?", (mid,))
                if rows_to_insert:
                    conn.executemany(
                        "INSERT INTO doc_units_fts (material_id, material_title, locator, body, search_tokens) VALUES (?, ?, ?, ?, ?)",
                        rows_to_insert,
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
                    (mid, title, rev, len(rows_to_insert), now_ms),
                )
                indexed += 1
            conn.commit()
        if indexed or orphans:
            with self._df_lock:
                self._df_cache.clear()
            self._mutation_seq = getattr(self, "_mutation_seq", 0) + 1
        return indexed

    def search_reading_material(self, store, material_id, query, *, limit=12):
        from deeptutor.reading.search import SearchResult, normalise, search_units

        manifest = store.manifest(material_id)
        if not (query or "").strip():
            return SearchResult((), None)
        revision = str(manifest.revision or getattr(manifest, "source_hash", "") or "1")
        limit = max(1, int(limit))
        conn = self._connect()
        try:
            current = conn.execute(
                "SELECT revision FROM fts_indexed_materials WHERE material_id=?", (material_id,)
            ).fetchone()
            if not current or current[0] != revision:
                conn.close()
                conn = None
                self.index_material_units(
                    material_id=material_id,
                    title=manifest.title or manifest.filename,
                    revision=revision,
                    units=store.iter_units(material_id),
                )
                self._mutation_seq = getattr(self, "_mutation_seq", 0) + 1
                conn = self._connect()

            def word_counts(terms: set[str]) -> dict[str, int]:
                # Reuse the active search connection. Returning a nested handle
                # to the pool can checkpoint the WAL during a read-only lookup.
                return self._document_frequency(terms, connection=conn)

            match = build_safe_fts_query(query, document_frequency=word_counts)
            rows = []
            if match:
                rows = conn.execute(
                    """SELECT locator,body FROM doc_units_fts WHERE doc_units_fts MATCH ? AND material_id=?
                    ORDER BY bm25(doc_units_fts),CAST(locator AS INTEGER) LIMIT ?""",
                    (match, material_id, max(48, limit * 4)),
                ).fetchall()
            result = search_units(sorted(rows, key=lambda row: int(row[0])), query, limit=limit)
            if result.hits and result.mode in {"exact", "normalised"}:
                return result
            stripped = (query or "").strip()
            alias_pairs = bilingual_stem_alias_pairs(stripped)

            def _primary_misses_bilingual_anchor() -> bool:
                if not alias_pairs:
                    return False
                if not result.hits:
                    return True
                # If primary FTS only matched generic words (e.g. "定理" on unrelated
                # pages) without matching the named theorem/scientist token (e.g.
                # "拉格朗日"), prefer the bilingual alias (e.g. "Lagrange").
                hit_locators = {int(h.locator) for h in result.hits}
                row_text_by_loc = {int(r[0]): str(r[1] or "").casefold() for r in rows}
                for src_term, _ in alias_pairs:
                    src_low = src_term.casefold()
                    if any(src_low in row_text_by_loc.get(loc, "") for loc in hit_locators):
                        return False
                return True

            def _try_bilingual_fallback() -> SearchResult | None:
                # Bilingual STEM fallback: e.g. searching "拉格朗日中值定理" in a
                # textbook whose heading is "定理 2.7 Fermat、Rolle 与 Lagrange".
                # Returns mode="terms" so strict verify_quote() callers (which only
                # trust exact/normalised) never confuse an alias match with a
                # literal verbatim quote.
                for _, alt_query in alias_pairs:
                    alt_match = build_safe_fts_query(alt_query, document_frequency=word_counts)
                    alt_rows = []
                    if alt_match:
                        alt_rows = conn.execute(
                            """SELECT locator,body FROM doc_units_fts WHERE doc_units_fts MATCH ? AND material_id=?
                            ORDER BY bm25(doc_units_fts),CAST(locator AS INTEGER) LIMIT ?""",
                            (alt_match, material_id, max(48, limit * 4)),
                        ).fetchall()
                    if not alt_rows:
                        alt_rows = conn.execute(
                            """SELECT locator,body FROM doc_units_fts WHERE material_id=? AND instr(lower(body),lower(?))>0
                            ORDER BY CAST(locator AS INTEGER) LIMIT ?""",
                            (material_id, alt_query, limit + 1),
                        ).fetchall()
                    if alt_rows:
                        alt_res = search_units(
                            sorted(alt_rows, key=lambda row: int(row[0])), alt_query, limit=limit
                        )
                        if alt_res.hits:
                            return SearchResult(alt_res.hits, "terms", truncated=alt_res.truncated)
                return None

            # Only fall back to literal SQL + Python UDF scanning for short queries that
            # carry quotes/explicit formula tokens or when FTS5 returned no candidate rows.
            # Natural-language queries never trigger a full-book normalise_reading() scan.
            if len(stripped) > _LITERAL_FALLBACK_MAX_CHARS or (
                rows and not _LITERAL_FALLBACK_SIGNAL.search(stripped)
            ):
                if _primary_misses_bilingual_anchor():
                    bilingual = _try_bilingual_fallback()
                    if bilingual is not None:
                        return bilingual
                return result
            # Substrings and punctuation may span indexed lexical boundaries. The SQL fallback
            # reads stored text and materializes only literal matches, preserving quote offsets.
            conn.create_function("normalise_reading", 1, normalise, deterministic=True)
            needle = normalise(query)
            literal = conn.execute(
                """SELECT locator,body FROM doc_units_fts WHERE material_id=? AND
                (instr(lower(body),lower(?))>0 OR (? != '' AND instr(normalise_reading(body),?)>0))
                ORDER BY instr(lower(body),lower(?))=0, CAST(locator AS INTEGER) LIMIT ?""",
                (material_id, query, needle, needle, query, limit + 1),
            )
            exact = search_units(literal, query, limit=limit)
            if exact.hits:
                return exact
            if _primary_misses_bilingual_anchor():
                bilingual = _try_bilingual_fallback()
                if bilingual is not None:
                    return bilingual
            return result
        finally:
            if conn is not None:
                conn.close()

    def count_cross_book_echoes(
        self,
        *,
        items: Sequence[tuple[str, str]],
        exclude_material_id: str = "",
        allowed_material_ids: set[str] | None = None,
    ) -> dict[str, int]:
        """Batch 0-token cross-book echo counts `{item_id: distinct_material_hits}` for MindMap badges (RT-24)."""
        counts: dict[str, int] = {}
        if allowed_material_ids is not None and len(allowed_material_ids) == 0:
            return {item_id: 0 for item_id, _ in items}

        with closing(self._connect()) as conn:
            for item_id, text in items[:40]:
                fts_expr = build_safe_fts_query(text, max_terms=5)
                if not fts_expr:
                    counts[item_id] = 0
                    continue
                clauses = ["doc_units_fts MATCH ?"]
                params: list[Any] = [fts_expr]
                if exclude_material_id:
                    clauses.append("material_id != ?")
                    params.append(exclude_material_id)
                if allowed_material_ids is not None:
                    placeholders = ",".join("?" for _ in allowed_material_ids)
                    clauses.append(f"material_id IN ({placeholders})")
                    params.extend(sorted(allowed_material_ids))
                row = conn.execute(
                    # The predicates are fixed and the material IDs and search expression are bound.
                    f"""
                    SELECT COUNT(DISTINCT material_id) AS cnt
                    FROM doc_units_fts
                    WHERE {" AND ".join(clauses)}
                    """,  # nosec B608
                    params,
                ).fetchone()
                counts[item_id] = int(row["cnt"] if row else 0)
        return counts

    # ── Epistemically Isolated User Annotations & Handwritten Derivations (RT-06) ──

    def sync_annotations_from_reading_store(self, store: ReadingStore) -> int:
        """Rebuild learner annotations from their canonical per-copy or legacy JSON."""
        material_ids = {m.material_id for m in store.list_materials()}
        root = getattr(store, "root", None)
        if root is not None and (Path(root) / "_catalog.sqlite3").is_file():
            from deeptutor.reading.catalog_store import ReadingCatalogStore

            catalog = ReadingCatalogStore(Path(root))
            offset = 0
            copies, content = set(), set()
            while page := catalog.list_materials(limit=500, offset=offset):
                for record in page:
                    content.add(record.content_id)
                    if getattr(record.status, "value", record.status) == "ready":
                        copies.add(record.material_id)
                offset += len(page)
            material_ids = (material_ids - content) | copies
        with _WRITE_LOCK, closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM annotations_fts WHERE source_kind='annotation'")
            conn.execute("DELETE FROM reading_annotations_meta WHERE source_kind='annotation'")
            count = 0
            for material_id in sorted(material_ids):
                for row in store.annotations(material_id):
                    count += self._index_annotation(
                        conn,
                        f"ann:{row.annotation_id}",
                        material_id,
                        row.locator,
                        "annotation",
                        row.note,
                        row.quote,
                    )
            return count

    def scoped(
        self, allowed_material_ids: set[str] | None
    ) -> "ReadingFtsIndex | ScopedReadingFtsIndex":
        """Return an access-scoped proxy that enforces `allowed_material_ids` in SQL BEFORE `LIMIT`."""
        if allowed_material_ids is None:
            return self
        return ScopedReadingFtsIndex(self, allowed_material_ids)


def indexed_text_hits(
    store: ReadingStore, query: str, allowed: set[str], *, limit: int
) -> dict[str, tuple[int, str]]:
    """Find literal palette matches beyond the short scan, without rebuilding an index."""
    db = store.root / FTS_DB_FILENAME
    if not allowed or not db.is_file():
        return {}
    try:
        rows = ReadingFtsIndex(db, read_only=True).search_units_fts(
            query=query, allowed_material_ids=allowed, limit=min(30, 3 * limit)
        )
    except (OSError, ValueError, sqlite3.Error):
        logger.debug("Reading index unavailable for palette search", exc_info=True)
        return {}

    hits: dict[str, tuple[int, str]] = {}
    # The index can expand bilingual terms or predate a page repair. Verify
    # the literal match in the current revision before returning any text.
    needle = query.lower()
    for row in rows:
        mid, page = row["material_id"], row["locator"]
        if mid not in allowed or mid in hits:
            continue
        try:
            text = store.unit_text(mid, page)
        except (ReadingError, OSError, UnicodeError):
            continue
        start = text.lower().find(needle)
        if start >= 0:
            excerpt = text[max(0, start - 36) : start + len(query) + 84]
            hits[mid] = page, " ".join(excerpt.split())
    return hits


class ScopedReadingFtsIndex:
    """Read-only access-controlled wrapper around `ReadingFtsIndex` enforcing SQL-level `material_id IN (...)`."""

    def __init__(
        self, inner: ReadingFtsIndex, allowed_material_ids: set[str] | frozenset[str]
    ) -> None:
        self._inner = inner
        self._allowed: frozenset[str] = frozenset(
            str(mid).strip() for mid in allowed_material_ids if str(mid).strip()
        )

    @property
    def allowed_material_ids(self) -> set[str]:
        return set(self._allowed)

    @property
    def db_path(self) -> Path:
        return self._inner.db_path

    def _merge(self, extra: set[str] | None) -> set[str]:
        if extra is None:
            return set(self._allowed)
        return set(self._allowed) & {str(mid).strip() for mid in extra}

    def search_units_fts(
        self,
        *,
        query: str,
        exclude_material_id: str = "",
        allowed_material_ids: set[str] | None = None,
        limit: int = 8,
        diversity_mode: Literal["balanced", "lookup"] = "balanced",
    ) -> list[dict[str, Any]]:
        return self._inner.search_units_fts(
            query=query,
            exclude_material_id=exclude_material_id,
            allowed_material_ids=self._merge(allowed_material_ids),
            limit=limit,
            diversity_mode=diversity_mode,
        )

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        diversity_mode: Literal["balanced", "lookup"] = "balanced",
        exclude_material_id: str = "",
        allowed_material_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        return self.search_units_fts(
            query=query,
            exclude_material_id=exclude_material_id,
            allowed_material_ids=allowed_material_ids,
            limit=limit,
            diversity_mode=diversity_mode,
        )

    def count_cross_book_echoes(
        self,
        *,
        items: Sequence[tuple[str, str]],
        exclude_material_id: str = "",
        allowed_material_ids: set[str] | None = None,
    ) -> dict[str, int]:
        return self._inner.count_cross_book_echoes(
            items=items,
            exclude_material_id=exclude_material_id,
            allowed_material_ids=self._merge(allowed_material_ids),
        )

    def search_annotations_fts(
        self,
        *,
        query: str,
        material_id: str = "",
        allowed_material_ids: set[str] | None = None,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        if material_id and material_id not in self._allowed:
            return []
        return self._inner.search_annotations_fts(
            query=query,
            material_id=material_id,
            allowed_material_ids=self._merge(allowed_material_ids),
            limit=limit,
        )
