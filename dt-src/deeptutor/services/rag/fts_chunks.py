"""Persistent collection links and stable chunk identities shared with the vector slab."""

from __future__ import annotations

from contextlib import closing, nullcontext
from dataclasses import dataclass
import json
from typing import Iterable

from deeptutor.services.rag.fts_tokens import build_fts_match, encode_fts_tokens

CHUNK_SCHEMA = """
CREATE TABLE IF NOT EXISTS fts_collection_documents(kb_id TEXT NOT NULL, doc_id TEXT NOT NULL,
    PRIMARY KEY(kb_id,doc_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS fts_doc_collections ON fts_collection_documents(doc_id,kb_id);
CREATE TABLE IF NOT EXISTS fts_chunk_versions(doc_id TEXT PRIMARY KEY, revision TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fts_chunk_locators(chunk_id TEXT NOT NULL UNIQUE, doc_id TEXT NOT NULL,
    locator INTEGER NOT NULL, id INTEGER PRIMARY KEY);
CREATE INDEX IF NOT EXISTS fts_chunks_per_page ON fts_chunk_locators(doc_id,locator);
CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_fts USING fts5(body UNINDEXED,search_tokens,
    tokenize="unicode61 remove_diacritics 0 tokenchars '_'");
CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_vocab USING fts5vocab(doc_chunks_fts,'row');
"""


@dataclass(frozen=True, slots=True)
class FtsHit:
    doc_id: str
    locator: int
    chunk_id: str
    text: str
    score: float


class ChunkSearch:
    def attach_document(self, *, kb_id: str, doc_id: str) -> None:
        with closing(self._connect()) as con, con:
            con.execute(
                "INSERT OR IGNORE INTO fts_collection_documents VALUES(?,?)", (kb_id, doc_id)
            )

    def replace_chunks(
        self, *, kb_id: str, doc_id: str, revision: str, chunks: Iterable[tuple[str, int, str]]
    ) -> int:
        """Replace one revision atomically. A repeated association consumes zero input rows."""
        with closing(self._connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "INSERT OR IGNORE INTO fts_collection_documents VALUES(?,?)", (kb_id, doc_id)
            )
            current = con.execute(
                "SELECT revision FROM fts_chunk_versions WHERE doc_id=?", (doc_id,)
            ).fetchone()
            if current and current[0] == str(revision):
                return 0
            self._remove_chunks(con, doc_id)
            count = self._insert_chunks(con, doc_id, chunks)
            con.execute(
                "INSERT OR REPLACE INTO fts_chunk_versions VALUES(?,?)", (doc_id, str(revision))
            )
            return count

    @staticmethod
    def _insert_chunks(con, doc_id, chunks):
        count = 0
        for chunk_id, locator, body in chunks:
            if not chunk_id or int(locator) < 1:
                raise ValueError("A chunk needs an identity and a positive physical locator")
            cursor = con.execute(
                "INSERT INTO fts_chunk_locators(chunk_id,doc_id,locator) VALUES(?,?,?)",
                (chunk_id, doc_id, locator),
            )
            con.execute(
                "INSERT INTO doc_chunks_fts(rowid,body,search_tokens) VALUES(?,?,?)",
                (cursor.lastrowid, body, " ".join(encode_fts_tokens(body))),
            )
            count += 1
        return count

    @staticmethod
    def _remove_chunks(con, doc_id):
        con.execute(
            "DELETE FROM doc_chunks_fts WHERE rowid IN (SELECT id FROM fts_chunk_locators WHERE doc_id=?)",
            (doc_id,),
        )
        con.execute("DELETE FROM fts_chunk_locators WHERE doc_id=?", (doc_id,))

    def replace_chunk_page(
        self, *, doc_id: str, locator: int, revision: str, chunks: Iterable[tuple[str, int, str]]
    ) -> int:
        """OCR replacement touches only postings on the changed page."""
        with closing(self._connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "DELETE FROM doc_chunks_fts WHERE rowid IN (SELECT id FROM fts_chunk_locators WHERE doc_id=? AND locator=?)",
                (doc_id, locator),
            )
            con.execute(
                "DELETE FROM fts_chunk_locators WHERE doc_id=? AND locator=?", (doc_id, locator)
            )

            def page_rows():
                for chunk_id, page, body in chunks:
                    if page != locator:
                        raise ValueError("Chunk locator does not match the changed page")
                    yield chunk_id, page, body

            count = self._insert_chunks(con, doc_id, page_rows())
            con.execute(
                "INSERT OR REPLACE INTO fts_chunk_versions VALUES(?,?)", (doc_id, str(revision))
            )
            return count

    def detach_document(self, *, kb_id: str, doc_id: str) -> None:
        with closing(self._connect()) as con, con:
            con.execute(
                "DELETE FROM fts_collection_documents WHERE kb_id=? AND doc_id=?", (kb_id, doc_id)
            )
            if not con.execute(
                "SELECT 1 FROM fts_collection_documents WHERE doc_id=? LIMIT 1", (doc_id,)
            ).fetchone():
                self._remove_chunks(con, doc_id)
                con.execute("DELETE FROM fts_chunk_versions WHERE doc_id=?", (doc_id,))

    def search_pages(self, query, *, allowed_doc_ids, page_window=None, top_k=10):
        if not allowed_doc_ids:
            return []
        low, high = page_window or (1, 2**31 - 1)
        with closing(self._connect()) as con:
            match = build_fts_match(query, document_frequency=self._document_frequency)
            if not match:
                return []
            rows = con.execute(
                """SELECT material_id,CAST(locator AS INTEGER),'',body,-bm25(doc_units_fts) AS score FROM doc_units_fts
                WHERE doc_units_fts MATCH ? AND material_id IN (SELECT value FROM json_each(?)) AND CAST(locator AS INTEGER) BETWEEN ? AND ?
                ORDER BY score DESC,material_id,CAST(locator AS INTEGER) LIMIT ?""",
                (match, json.dumps(sorted(allowed_doc_ids)), low, high, max(1, min(top_k, 128))),
            )
            return [FtsHit(*row) for row in rows]

    def lexical_weights(self, query):
        from math import log1p

        from deeptutor.services.rag.fts_tokens import query_terms

        terms = query_terms(query, expand_bilingual=False)
        with closing(self._connect()) as con:
            total = con.execute("SELECT count(*) FROM fts_chunk_locators").fetchone()[0]
            df = dict(
                con.execute(
                    "SELECT term,doc FROM doc_chunks_vocab WHERE term IN (SELECT value FROM json_each(?))",
                    (json.dumps(terms),),
                )
            )
        return {
            term: log1p((max(1, total) - freq + 0.5) / (freq + 0.5))
            for term in terms
            if (freq := df.get(term)) is not None
        }

    def idf_weights_for_terms(self, query_or_terms) -> dict[str, float]:
        """Zero-drift smoothed IDF weights mapped to raw lexical tokens (OOV -> ``log(N+1)+1``)."""
        import time

        from deeptutor.services.rag.abstention_calibrator import (
            compute_smoothed_idf,
            raw_token_to_fts_term,
        )
        from deeptutor.services.rag.pipelines.native.lexical_tokenizer import tokenize_lexical

        if isinstance(query_or_terms, str):
            raw_tokens = list(dict.fromkeys(tokenize_lexical(query_or_terms)))
        else:
            raw_tokens = list(dict.fromkeys(str(t) for t in (query_or_terms or ()) if t))
        if not raw_tokens:
            return {}
        fts_map = {tok: ft for tok in raw_tokens if (ft := raw_token_to_fts_term(tok))}
        now = time.monotonic()
        cached_total = getattr(self, "_idf_total_docs_cache", None)
        with closing(self._connect()) as con:
            if cached_total is not None and (now - cached_total[0]) < 60.0:
                total = cached_total[1]
            else:
                total = int(con.execute("SELECT count(*) FROM fts_chunk_locators").fetchone()[0] or 0)
                self._idf_total_docs_cache = (now, total)
            fts_terms = sorted(set(fts_map.values()))
            df = (
                dict(
                    con.execute(
                        "SELECT term,doc FROM doc_chunks_vocab WHERE term IN (SELECT value FROM json_each(?))",
                        (json.dumps(fts_terms),),
                    )
                )
                if fts_terms
                else {}
            )
        oov_idf = compute_smoothed_idf(0, total)
        weights: dict[str, float] = {
            "__oov_idf__": oov_idf,
            "__total_docs__": float(max(1, total)),
        }
        for tok, fts_term in fts_map.items():
            freq = int(df.get(fts_term, 0) or 0)
            weights[tok] = compute_smoothed_idf(freq, total)
        return weights

    def search_chunks(
        self, query: str, *, kb_ids, allowed_doc_ids, top_k=10, page_window=None, _connection=None
    ) -> list[FtsHit]:
        if not kb_ids or allowed_doc_ids is not None and not allowed_doc_ids:
            return []
        low, high = page_window or (0, 2_147_483_647)
        scope = None if allowed_doc_ids is None else json.dumps(sorted(allowed_doc_ids))
        with (
            nullcontext(_connection) if _connection is not None else closing(self._connect())
        ) as con:

            def df(terms):
                return dict(
                    con.execute(
                        "SELECT term,doc FROM doc_chunks_vocab WHERE term IN (SELECT value FROM json_each(?))",
                        (json.dumps(sorted(terms)),),
                    )
                )

            match = build_fts_match(query, document_frequency=df)
            if not match:
                return []
            rows = con.execute(
                """SELECT c.doc_id,c.locator,c.chunk_id,f.body, -bm25(doc_chunks_fts) AS score
                FROM doc_chunks_fts AS f JOIN fts_chunk_locators c ON c.id=f.rowid
                WHERE doc_chunks_fts MATCH ? AND c.locator BETWEEN ? AND ?
                AND c.doc_id IN (SELECT doc_id FROM fts_collection_documents WHERE kb_id IN (SELECT value FROM json_each(?)))
                AND (? IS NULL OR c.doc_id IN (SELECT value FROM json_each(?)))
                ORDER BY score DESC,c.chunk_id LIMIT ?""",
                (
                    match,
                    low,
                    high,
                    json.dumps(sorted(kb_ids)),
                    scope,
                    scope,
                    max(1, min(int(top_k), 128)),
                ),
            )
            return [FtsHit(*row) for row in rows]
