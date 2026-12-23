"""Offline release check for both installed Document IR retrieval paths.

Exercise real PDF ingestion, FTS, the vector slab, fusion, grounding and ACLs.
Use a corpus-fitted character TF-IDF baseline to keep this a local integration
test. This does not measure the quality of a hosted semantic embedding model.
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter, defaultdict
from contextlib import ExitStack
import json
from math import log
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter
from deeptutor.services.rag.vector_slab import VectorSlab
from deeptutor.services.storage.sqlite_conn import close_thread_local_connections


def _terms(text):
    terms = Counter()
    for token in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.casefold()):
        if token.isascii():
            terms[token] += 1
        else:
            terms.update(token)
            terms.update(token[i : i + 2] for i in range(len(token) - 1))
    return terms


def _fit(pages):
    counts = Counter(term for page in pages for term in _terms(page["text"]))
    weights = {term: 1 + log((len(pages) + 1) / (df + 1)) for term, df in sorted(counts.items())}

    def encode(text):
        tf = _terms(text)
        return [tf[term] * weight for term, weight in weights.items()]

    return len(weights), encode


def _index(root, hub, fts, vectors, encode, pages):
    docs = {}
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    for i, (name, items) in enumerate(pages.items()):
        file = root / f"book-{i}.pdf"
        pdf = Canvas(str(file), pagesize=(1200, 842))
        for locator, text in enumerate(items, start=1):
            pdf.setFont("Helvetica" if text.isascii() else "STSong-Light", 11)
            pdf.drawString(20, 760, text)
            pdf.showPage()
        pdf.save()
        doc_id = hub.register(file)
        docs[name] = doc_id
        hub.attach(doc_id, "kb", "course")
        chunks = list(hub.iter_chunks(doc_id))
        assert {c["locator"] for c in chunks} == set(range(1, len(items) + 1)), name
        fts.replace_chunks(
            kb_id="course",
            doc_id=doc_id,
            revision="1",
            chunks=((c["chunk_id"], c["locator"], c["text"]) for c in chunks),
        )
        vectors.append(
            kb_id="course",
            doc_id=doc_id,
            chunk_ids=[c["chunk_id"] for c in chunks],
            vectors=[encode(c["text"]) for c in chunks],
            metadata=[{"locator": c["locator"]} for c in chunks],
        )
    return docs


async def compare(dataset, root, cleanup):
    pages = defaultdict(list)
    for row in dataset["chunks"]:
        entries = pages[row["doc_id"]]
        assert row["locator"] == len(entries) + 1
        entries.append(row["text"])
    questions = dataset["questions"]
    assert pages and questions
    assert any(case.get("allowed_docs") == [] and not case["relevant"] for case in questions)
    assert any(case.get("page_window") and case["relevant"] for case in questions)
    assert {case["query"].isascii() for case in questions} == {True, False}
    hub = DocumentHub(root / "library")
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    dim, encode = _fit(dataset["chunks"])
    vectors = VectorSlab(
        root / "vectors", embed_sig_hash="tfidf", chunk_policy_hash="page", dim=dim
    )
    cleanup.callback(vectors.close)
    docs = _index(root, hub, fts, vectors, encode, pages)
    names = {v: k for k, v in docs.items()}
    results = []
    for number, case in enumerate(questions, 1):
        allowed = frozenset(docs[k] for k in case.get("allowed_docs", docs))
        window = tuple(case["page_window"]) if case.get("page_window") else None
        query = case["query"]
        expected = set(case["relevant"])
        for mode in ("lexical", "vector"):
            candidates = []

            async def search(_hub, text, **scope):
                hits = vectors.search(encode(text), **scope)
                candidates.extend(hits)
                return hits

            scope = RetrievalScope(
                frozenset({"course"}),
                allowed,
                page_window=window,
                mode_hint=mode,
                embedding_ready=mode == "vector",
            )
            router = DocumentRetrievalRouter(hub, fts, vector_search=search)
            bundle = await router.retrieve(scope, query, TurnRetrievalBudget(max_hops=0))
            for hit in candidates:
                assert hit.doc_id in allowed
                assert not window or window[0] <= hit.locator <= window[1]
            for src in bundle.sources:
                assert src["doc_id"] in allowed
                assert not window or window[0] <= src["locator"] <= window[1]
            ranking = [f"{names[s['doc_id']]}:{s['locator']}" for s in bundle.sources]
            if expected:
                ok = (
                    bool(ranking)
                    and ranking[0] in expected
                    and expected.issubset(ranking)
                    and all(
                        term in bundle.sources[0]["evidence_text"] for term in case["answer_terms"]
                    )
                    and not bundle.fallback_reason
                    and (
                        (mode == "lexical" and bundle.stage == 1 and not candidates)
                        or (
                            mode == "vector"
                            and bundle.stage == 2
                            and any(
                                f"{names[hit.doc_id]}:{hit.locator}" in expected
                                for hit in candidates
                            )
                        )
                    )
                )
            else:
                ok = not ranking and not candidates and not bundle.fallback_reason
            results.append(
                {
                    "case": number,
                    "mode": mode,
                    "ranked": ranking,
                    "expected": sorted(expected),
                    "stage": bundle.stage,
                    "vector_hits": len(candidates),
                    "fallback": bundle.fallback_reason,
                    "passed": ok,
                }
            )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--require-all", action="store_true")
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    with TemporaryDirectory() as home, ExitStack() as cleanup:
        root = Path(home)
        cleanup.callback(close_thread_local_connections, root)
        results = asyncio.run(compare(dataset, root, cleanup))
    failed = [r for r in results if not r["passed"]]
    print(json.dumps({"checks": len(results), "failures": failed}, ensure_ascii=False))
    args.output.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return int(bool(args.require_all and failed))


if __name__ == "__main__":
    raise SystemExit(main())
