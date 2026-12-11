from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
from pathlib import Path

from deeptutor.services.rag.chunk_types import Document, NodeRelationship, NodeWithScore, TextNode
import pytest

from deeptutor.services.rag.pipelines.native.evidence_runtime import page_headers
from deeptutor.services.rag.pipelines.native.evidence_selection import EvidenceSelection
from deeptutor.services.rag.pipelines.native.passage_windows import PageEvidenceCatalog


def fixture(texts):
    children = []
    parents = {}
    headers = {}
    for page, text in enumerate(texts):
        meta = {
            "document_key": "book.pdf",
            "source_digest": "a" * 64,
            "source_schema_version": 1,
            "page_index": page,
            "page_count": len(texts),
            "parser_signature": "p",
            "file_path": str(Path.cwd() / "raw/book.pdf"),
            "file_name": "book.pdf",
            "page_status": "searchable",
        }
        parent = Document(id_=f"parent-{page}", text=text, metadata=meta)
        child = TextNode(
            id_=f"child-{page}",
            text=text,
            metadata=deepcopy(meta),
            start_char_idx=0,
            end_char_idx=len(text),
            relationships={NodeRelationship.SOURCE: parent.as_related_node_info()},
        )
        parents[parent.node_id] = text
        children.append(child)
        headers[parent.node_id] = {
            "parent_content_hash": parent.hash,
            "headers": page_headers(
                text, page, [{"type": "header", "page_idx": page, "text": "Chapter title"}]
            ),
        }
    catalog = PageEvidenceCatalog(children, parent_texts=parents)
    return children, EvidenceSelection(catalog, len, headers=headers)


def hits(nodes):
    return [NodeWithScore(node=n, score=1 - i / 100) for i, n in enumerate(nodes)]


def test_failed_large_page_retains_original_without_discarding_other_page():
    nodes, selector = fixture(["A definition.\n\nChapter title", "$$" + "x " * 700 + "$$"])
    before = [n.to_dict() for n in nodes]
    candidates, diag = selector.prepare([hits(nodes)])
    assert len(candidates) == 2
    assert candidates[1].node.text == nodes[1].text
    assert candidates[1].node.metadata["evidence_coverage"] == "original_fragment_fallback"
    assert diag["original_fragment_fallback_ids"] == ["child-1"]
    assert not diag["query_fallback_required"]
    assert [n.to_dict() for n in nodes] == before


def test_unknown_pdf_image_does_not_displace_located_evidence():
    nodes, selector = fixture(["Complete evidence."])
    unknown = TextNode(
        id_="image",
        text="Picture caption",
        metadata={
            "content_type": "source_visual",
            "file_name": "book.pdf",
            "file_path": str(Path.cwd() / "raw/book.pdf"),
            "source_document_id": "a" * 64,
            "visual_asset_id": "b" * 64,
            "page": "",
        },
    )
    candidates, diag = selector.prepare([hits([unknown, *nodes])])
    assert len(candidates) == 1 and candidates[0].node.metadata.get("evidence_window")
    assert diag["excluded_candidates"] == [
        {"node_id": "image", "reason": "pdf_image_without_verified_page"}
    ]


def test_non_pdf_legacy_source_retained_without_guessed_page():
    nodes, selector = fixture(["Complete evidence."])
    other = TextNode(
        id_="legacy",
        text="EPUB evidence",
        metadata={"content_type": "source_visual", "file_name": "book.epub"},
    )
    candidates, diag = selector.prepare([hits([*nodes, other])])
    assert len(candidates) == 2 and candidates[-1].node.text == "EPUB evidence"
    assert candidates[-1].node.metadata.get("page_index") is None


def test_verified_header_only_changes_ranking_copy():
    nodes, selector = fixture(
        ["Definition.\n\n" + "x " * 300 + "\n\n" + "y " * 300 + "\n\nChapter title"]
    )
    candidates, _ = selector.prepare([hits(nodes)])
    body = next(h for h in candidates if "Chapter title" not in h.node.text)
    before = body.node.to_dict()
    copies = selector.ranking_copies([body])
    assert copies[0].node.text == "Chapter title\n\n" + body.node.text
    assert body.node.to_dict() == before


@pytest.mark.parametrize(
    "field,value", [("text", "Forged header"), ("start", 999999), ("text_sha256", "0" * 64)]
)
def test_header_not_verified_against_parent_is_not_added(field, value):
    nodes, selector = fixture(
        ["Definition.\n\n" + "x " * 300 + "\n\n" + "y " * 300 + "\n\nChapter title"]
    )
    selector.headers["parent-0"]["headers"][0][field] = value
    candidates, _ = selector.prepare([hits(nodes)])
    body = next(h for h in candidates if "Chapter title" not in h.node.text)
    assert selector.ranking_copies([body])[0].node.text == body.node.text


def test_changed_window_is_rejected_and_not_returned():
    nodes, selector = fixture(["Complete evidence."])
    candidates, _ = selector.prepare([hits(nodes)])
    candidates[0].node.text = "Wrong evidence"
    with pytest.raises(ValueError):
        selector.ranking_copies(candidates)
    selected, diag = selector.select(candidates)
    assert not selected and diag["budget_skips"]


def test_distinct_pages_and_expansion_preserve_order_and_original_bytes():
    text = "\n\n".join([str(i) + " " + ("x" * 300) for i in range(3)])
    nodes, selector = fixture([text, "Another page."])
    candidates, _ = selector.prepare([hits(nodes)])
    first = [h for h in candidates if h.node.metadata["page_index"] == 0]
    second = [h for h in candidates if h.node.metadata["page_index"] == 1]
    assert len(first) >= 2
    ranked = [*first, *second]
    base, _ = selector.select(ranked, top_k=2)
    expanded, diag = selector.select(ranked, top_k=2, expand=True)
    assert [h.node.metadata["page_index"] for h in base] == [0, 1]
    assert [h.node.metadata["page_index"] for h in expanded] == [0, 1]
    assert diag["expansions"] and diag["reference_context_tokens"] <= 5120
    for hit in expanded:
        info = hit.node.metadata["evidence_window"]
        source = nodes[hit.node.metadata["page_index"]].text
        assert source[info["source_start_char_idx"] : info["source_end_char_idx"]] == hit.node.text
        assert hashlib.sha256(hit.node.text.encode()).hexdigest() == info["source_text_sha256"]


def test_no_budget_overflow_or_inplace_source_mutation():
    text = "\n\n".join(["x" * 300 for _ in range(3)])
    nodes, selector = fixture([text, "Another page."])
    candidates, _ = selector.prepare([hits(nodes)])
    before = [h.node.to_dict() for h in candidates]
    selected, diag = selector.select(candidates, top_k=2, context_tokens=1024, expand=True)
    assert diag["reference_context_tokens"] <= 1024 and selected
    assert [h.node.to_dict() for h in candidates] == before


def test_parallel_window_cache_does_not_race():
    nodes, selector = fixture(["Complete evidence."])

    def build(_):
        return [h.node.to_dict() for h in selector.prepare([hits(nodes)])[0]]

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(build, range(32)))
    assert all(x == results[0] for x in results)
    assert selector.builder.cache_misses == 1 and selector.builder.cache_hits == 31


@pytest.mark.parametrize(
    "kwargs", [{"top_k": True}, {"top_k": 21}, {"context_tokens": 512}, {"context_tokens": True}]
)
def test_invalid_selection_bounds(kwargs):
    _, selector = fixture(["Evidence."])
    with pytest.raises(ValueError):
        selector.select([], **kwargs)



def test_whole_book_formula_reserves_a_verified_source_in_a_bounded_pool():
    text = "$\\chi ^ { 2 }$ 分布的数学期望和方差 若自由度为 n，则有\n\n$$\nE(X)=n, D(X)=2n\n$$"
    nodes, selector = fixture([f"An unrelated appendix entry {i}." for i in range(12)] + [text])
    query = "卡方分布的均值和方差是什么？"
    formula = selector.formula_window(query)
    assert formula is not None
    assert formula.node.text == text
    assert selector.page_for(formula.node).metadata["page_index"] == 12
    ordinary, _ = selector.prepare([hits(nodes[:12])])
    assert all(selector.page_for(hit.node).metadata["page_index"] != 12 for hit in ordinary)
    prepared, _ = selector.prepare([hits(nodes[:12])], formula=formula)
    assert len({selector.group(hit.node) for hit in prepared}) == 12
    assert sum(hit.node.node_id == formula.node.node_id for hit in prepared) == 1
    assert len(prepared) <= 96


@pytest.mark.parametrize(
    "query", ["非中心卡方分布的方差", "负二项分布的期望", "卡方拟合中红移的方差"]
)
def test_qualified_statistics_do_not_receive_a_simpler_property(query):
    _, selector = fixture(["卡方分布的方差\n\n$$D(X)=a$$", "二项分布的期望\n\n$$E(X)=b$$"])
    assert selector.formula_window(query) is None


def test_formula_requires_unambiguous_verified_source_in_selected_document():
    original = "正态分布的方差\n\n$$D(X)=v$$"
    nodes, selector = fixture([original, original])
    assert selector.formula_window("正态分布的方差") is None
    assert fixture(["正态分布的方差，见附录"])[1].formula_window("正态分布的方差") is None
    scoped = EvidenceSelection(PageEvidenceCatalog([nodes[0]]), len)
    assert scoped.formula_window("正态分布的方差") is None


def test_proof_question_brings_in_one_verified_cross_reference_without_another_search(monkeypatch):
    from deeptutor.services.rag.pipelines.native import evidence_runtime
    from deeptutor.services.rag.pipelines.native.formula_lookup import asks_for_derivation

    prior = "A different expression.\n\n$$f(x)=a+b\\tag{8.2}$$\n\nWe now derive equation (8.2)."
    current = "Applying the earlier result yields equation (8.2).\n\nChi-square mean\n\n$$E(X)=n\\tag{8.4}$$"
    nodes, selector = fixture([prior, current])
    monkeypatch.setattr(evidence_runtime, "evidence_selector", lambda *_: selector)
    candidates = hits(nodes[1:])

    def search(query):
        return evidence_runtime.rank_evidence(
            None, None, (), query, candidates, [candidates], top_k=5, model_name="test",
            rank=lambda _, inputs, **kw: hits([h.node for h in inputs]),
        )

    question = "What is the chi-square mean? Does that paragraph prove the other expression?"
    result = search(question)
    assert [h.node.metadata["page_index"] for h in result] == [1, 0]
    assert "(8.2)" in result[0].node.text and "derive equation (8.2)" in result[1].node.text
    assert selector.page_for(result[1].node).parent_text_verified
    assert result[1].node.metadata["evidence_selection"]["reference_context_tokens"] <= 10240
    assert len(search("What is the chi-square mean under these conditions?")) == 1
    assert not asks_for_derivation("无需证明，正态分布的期望是多少？")
    assert asks_for_derivation("均值旁的那一段也推导了另一个公式吗？")
    partial = EvidenceSelection(PageEvidenceCatalog([nodes[1]], parent_texts={"parent-1": current}), len)
    assert partial.adjacent_cited_equation(partial.page_for(nodes[1])) is None
    other = selector.page_for(nodes[0])
    monkeypatch.setitem(other.metadata, "source_digest", "b" * 64)
    assert len(search(question)) == 1


def test_same_filename_in_different_directories_cannot_cross_a_selected_scope(tmp_path):
    parts, parents = [], {}
    for folder, digest, value in [("class-a", "a" * 64, "a"), ("class-b", "b" * 64, "b")]:
        text = f"泊松分布的方差\n\n$$D(X)={value}$$"
        meta = {
            "document_key": folder + "/notes.pdf",
            "file_name": "notes.pdf",
            "file_path": str(tmp_path / folder / "notes.pdf"),
            "source_digest": digest,
            "source_schema_version": 1,
            "page_status": "searchable",
            "parser_signature": "p",
            "page_index": 0,
            "page_count": 1,
        }
        parent = Document(id_=folder, text=text, metadata=meta)
        parents[folder] = text
        parts.append(
            TextNode(
                id_=folder + "-child",
                text=text,
                start_char_idx=0,
                end_char_idx=len(text),
                metadata=deepcopy(meta),
                relationships={NodeRelationship.SOURCE: parent.as_related_node_info()},
            )
        )
    combined = EvidenceSelection(PageEvidenceCatalog(parts, parent_texts=parents), len)
    assert combined.formula_window("泊松分布的方差") is None
    for node in parts:
        sel = EvidenceSelection(PageEvidenceCatalog([node], parent_texts=parents), len)
        answer = sel.formula_window("泊松分布的方差")
        assert answer.node.text == node.text
        assert answer.node.metadata["document_key"] == node.metadata["document_key"]
        assert answer.node.metadata["source_digest"] == node.metadata["source_digest"]
