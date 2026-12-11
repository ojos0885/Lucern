"""Source binding, cache isolation and selected-book image regression controls."""

from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace

from deeptutor.services.rag.chunk_types import (
    Document,
    MockEmbedding,
    NodeRelationship,
    NodeWithScore,
    TextNode,
)
import pytest

from deeptutor.services.rag.pipelines.native import evidence_runtime as runtime
from deeptutor.services.rag.pipelines.native import retrievers
from deeptutor.services.rag.pipelines.native.evidence_selection import EvidenceSelection
from deeptutor.services.rag.pipelines.native.passage_windows import PageEvidenceCatalog
from deeptutor.services.rag.pipelines.native.retrievers import NativeVectorIndex as VectorStoreIndex


def fixture(tmp_path, text="A definition.\n\nChapter title", *, book="book.pdf"):
    kb = tmp_path / "knowledge_bases/kb"
    storage = kb / "version-1"
    storage.mkdir(parents=True, exist_ok=True)
    root = tmp_path / "parse_cache"
    meta = dict(
        document_key=book,
        source_digest="a" * 64,
        source_schema_version=1,
        page_index=0,
        page_count=1,
        parser_signature="b" * 16,
        file_path=str(kb / "raw" / book),
        file_name=book,
        page_status="searchable",
    )
    parent = Document(id_="parent", text=text, metadata=meta)
    body = text.split("\n\n")[0]
    child = TextNode(
        id_="child",
        text=body,
        metadata=deepcopy(meta),
        start_char_idx=0,
        end_char_idx=len(body),
        embedding=[1.0, 0.0, 0.0, 0.0],
        relationships={NodeRelationship.SOURCE: parent.as_related_node_info()},
    )
    work = runtime.signature_dir(root, "a" * 16, "b" * 16)
    (work / "doc/auto").mkdir(parents=True, exist_ok=True)
    (work / "manifest.json").write_text(
        json.dumps(dict(created_at="now", source_hash="a" * 16, signature="b" * 16)),
        encoding="utf8",
    )
    content = work / "doc/auto/book_content_list.json"
    content.write_text(
        json.dumps(
            [
                dict(type="header" if t == "Chapter title" else "text", page_idx=0, text=t)
                for t in text.split("\n\n")
            ]
        ),
        encoding="utf8",
    )
    return child, parent, kb, storage, root, content


def test_runtime_restores_only_hash_matched_parent(tmp_path):
    child, parent, kb, storage, root, content = fixture(tmp_path)
    before = child.to_dict()
    catalog, headers = runtime.source_catalog([child], kb, root)
    page = catalog.resolve(child)[0]
    assert page.parent_text_verified and page.text == parent.text
    assert headers["parent"]["headers"][0]["text"] == "Chapter title"
    assert child.to_dict() == before
    blocks = json.loads(content.read_text())
    blocks[0]["text"] = "Changed cached source"
    content.write_text(json.dumps(blocks), encoding="utf8")
    catalog, headers = runtime.source_catalog([child], kb, root)
    page = catalog.resolve(child)[0]
    assert not page.parent_text_verified and page.text == child.text
    assert catalog.parent_issues["parent"] == "parent_content_hash_mismatch" and not headers


@pytest.mark.parametrize("change", ["signature", "digest", "unfinished", "ambiguous"])
def test_untrusted_cache_retains_indexed_source(tmp_path, change):
    child, parent, kb, storage, root, content = fixture(tmp_path)
    manifest = content.parent.parent.parent / "manifest.json"
    value = json.loads(manifest.read_text())
    if change == "signature":
        value["signature"] = "c" * 16
    elif change == "digest":
        value["source_digest"] = "d" * 64
    elif change == "unfinished":
        value["created_at"] = ""
    else:
        (content.parent / "extra_content_list.json").write_bytes(content.read_bytes())
    manifest.write_text(json.dumps(value), encoding="utf8")
    catalog, headers = runtime.source_catalog([child], kb, root)
    assert catalog.resolve(child)[0].text == child.text and not headers


def test_retrieved_legacy_table_uses_local_rows_and_preserves_the_original_index(tmp_path):
    old_text = ("Merged rows from two pages. " * 4).strip()
    child, parent, kb, _, cache, _ = fixture(tmp_path, text=old_text)
    catalog, _ = runtime.source_catalog([child], kb, cache)
    new_text = "First-page row."
    selector = EvidenceSelection(catalog, len, table_pages={(parent.id_, parent.hash): new_text})
    hit = NodeWithScore(node=child, score=0.5)
    before = hit.to_dict()
    fixed = selector.restore_page_tables([hit, hit])
    assert len(fixed) == 1 and fixed[0].node.text == new_text
    assert fixed[0].node.metadata["page_table_source"] == "page_local"
    assert fixed[0].node.node_id != child.node_id and fixed[0].score == 0.5
    assert hit.to_dict() == before
    other = EvidenceSelection(catalog, len, table_pages={(parent.id_, "0" * 64): new_text})
    assert other.restore_page_tables([hit])[0] is hit
    longer = EvidenceSelection(catalog, len, table_pages={(parent.id_, parent.hash): "a" * 240})
    partial = longer.restore_page_tables([hit])[0].node
    assert partial.text == "a" * len(old_text)
    assert partial.metadata["page_table_source"] == "page_local_partial"


def test_owner_context_and_cache_clear_are_enforced(tmp_path):
    child, parent, kb, storage, root, content = fixture(tmp_path)
    index = SimpleNamespace(docstore=SimpleNamespace(docs={"child": child}))
    runtime.clear_evidence_cache()
    first = runtime.evidence_selector(index, storage, (kb, root))
    assert runtime.evidence_selector(index, storage, (kb, root)) is first
    with pytest.raises(ValueError, match="outside"):
        runtime.evidence_selector(index, tmp_path / "foreign", (kb, root))
    runtime.clear_evidence_cache()
    assert runtime.evidence_selector(index, storage, (kb, root)) is not first


def test_ranking_is_one_call_original_bytes_and_output_provenance(tmp_path):
    child, parent, kb, storage, root, content = fixture(tmp_path)
    index = SimpleNamespace(docstore=SimpleNamespace(docs={"child": child}))
    before = child.to_dict()
    calls = []
    hits = [NodeWithScore(node=child, score=0.5)]

    def rank(query, inputs, **kwargs):
        calls.append((query, inputs, kwargs))
        assert inputs[-1].node.text == child.text
        return [NodeWithScore(node=h.node, score=1 - i / 10) for i, h in enumerate(inputs)]

    result = runtime.rank_evidence(
        index, storage, (kb, root), "question", hits, [hits], top_k=5, model_name="test", rank=rank
    )
    assert len(calls) == 1 and result[0].node.text == parent.text
    assert calls[0][2]["windowing"] is True
    assert result[0].node.metadata["evidence_window"]["original_page_complete"]
    assert result[0].node.metadata["evidence_selection"]["reference_context_tokens"] <= 10240
    assert child.to_dict() == before


def test_incomplete_rank_response_is_not_published(tmp_path):
    child, parent, kb, storage, root, content = fixture(tmp_path)
    index = SimpleNamespace(docstore=SimpleNamespace(docs={"child": child}))
    hits = [NodeWithScore(node=child, score=1)]
    with pytest.raises(ValueError, match="Incomplete"):
        runtime.rank_evidence(
            index,
            storage,
            (kb, root),
            "q",
            hits,
            [hits],
            top_k=5,
            model_name="test",
            rank=lambda *a, **kw: [],
        )


def test_only_the_returned_window_keeps_the_matched_formula_span(tmp_path):
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline as LlamaIndexPipeline
    from deeptutor.services.rag.pipelines.native.source_context import visible_formula_locator

    formula = "Chi-square additivity for independent variables\n\n$$X+Y\\sim\\chi^2_{r+s}$$"
    page = "Previous topic.\n\n" + formula + "\n\nNext topic."
    child, _, kb, storage, root, _ = fixture(tmp_path, page)
    index = SimpleNamespace(docstore=SimpleNamespace(docs={"child": child}))
    hits = [NodeWithScore(node=child, score=0.9)]

    def retrieve(query):
        nodes = runtime.rank_evidence(
            index, storage, (kb, root), query, hits, [hits], top_k=5, model_name="test",
            rank=lambda _, inputs, **kw: [NodeWithScore(node=hit.node, score=0.9) for hit in inputs],
        )
        return LlamaIndexPipeline._nodes_to_result(None, query, nodes)

    result = retrieve("What is the sum of two independent chi-square variables?")
    row = result["sources"][0]
    assert row["evidence_text"] == page
    span = row["evidence_window"]["matched_formula"]
    assert page[span["start"]:span["end"]] == formula
    assert span["sha256"] == hashlib.sha256(formula.encode()).hexdigest()
    assert visible_formula_locator(result["content"], result["sources"]) == (1, "")
    qualified = retrieve("What is the mean of a noncentral chi-square distribution?")
    assert visible_formula_locator(qualified["content"], qualified["sources"]) is None
    assert "evidence_window" not in child.metadata


def test_selected_book_retains_verified_images_excludes_other_books(tmp_path):
    child, parent, kb, storage, root, content = fixture(tmp_path)
    asset = "c" * 64
    record = dict(
        asset_id=asset,
        source_document_id="a" * 64,
        source_path="book.pdf",
        source_locator="blocks.json#/0",
        page_index=0,
        page_number=1,
    )
    visual = TextNode(
        id_="visual",
        text="Formula from the selected book",
        embedding=[1.0, 0.0, 0.0, 0.0],
        metadata=dict(
            content_type="source_visual",
            visual_asset_id=asset,
            source_document_id="a" * 64,
            file_name="book.pdf",
            file_path=str(kb / "raw/book.pdf"),
            source_locator="blocks.json#/0",
            page=1,
        ),
    )
    foreign = visual.model_copy(deep=True)
    foreign.id_ = "foreign"
    foreign.metadata["source_document_id"] = "d" * 64
    other = child.model_copy(deep=True)
    other.id_ = "other"
    other.metadata["document_key"] = "other.pdf"
    index = VectorStoreIndex(
        nodes=[child, visual, foreign, other], embed_model=MockEmbedding(embed_dim=4)
    )
    before = {k: v.to_dict() for k, v in index.docstore.docs.items()}
    scoped = retrievers._scoped_index(index, ("book.pdf",), {asset: record})
    assert set(scoped.docstore.docs) == {"child", "visual"}
    page = retrievers._scoped_index(index, ("book.pdf",), {asset: record}, page_window=(1, 1))
    assert set(page.docstore.docs) == {"child", "visual"}
    assert retrievers._scoped_index(index, ("book.pdf",), {asset: record}, page_window=(2, 2)) is None
    assert {k: v.to_dict() for k, v in index.docstore.docs.items()} == before


def test_cutoff_tie_retains_both_sources_under_same_budget(tmp_path):
    children = []
    parents = {}
    for page in range(7):
        child, parent, *_ = fixture(tmp_path / str(page), text=f"Complete source {page}.")
        child.id_ = f"child-{page}"
        parent.id_ = f"parent-{page}"
        child.relationships[NodeRelationship.SOURCE] = parent.as_related_node_info()
        children.append(child)
        parents[parent.node_id] = parent.text
    catalog = PageEvidenceCatalog(children, parent_texts=parents)
    selector = EvidenceSelection(catalog, len)

    def hit(order):
        return [NodeWithScore(node=children[i], score=0.9 - i / 100) for i in order]

    original, window = hit([0, 1, 3, 5, 2, 4, 6]), hit([0, 1, 2, 4, 3, 5, 6])
    before = [n.to_dict() for n in children]
    selected, diag = selector.select_fused(original, window, top_k=5)
    assert len(selected) == 6 and diag["rank_boundary_tie_extra"] == 1
    assert diag["reference_context_tokens"] <= 10240 and all(
        selector.page_for(h.node) for h in selected
    )
    assert [n.to_dict() for n in children] == before


def test_source_gaps_are_never_filled_from_unverified_cache(tmp_path):
    child, parent, *_ = fixture(tmp_path, text="Left evidence.\n\nMissing gap.\n\nRight evidence.")
    right = child.model_copy(deep=True)
    right.id_ = "right"
    right.text = "Right evidence."
    right.start_char_idx = parent.text.index(right.text)
    right.end_char_idx = len(parent.text)
    catalog = PageEvidenceCatalog([child, right])
    selector = EvidenceSelection(catalog, len)
    selected, _ = selector.select_fused(
        [NodeWithScore(node=child, score=1)], [NodeWithScore(node=right, score=1)]
    )
    assert all("Missing gap." not in h.node.text for h in selected)
    assert not selected[0].node.metadata["evidence_window"]["original_page_complete"]


@pytest.mark.parametrize("case", ["same_book", "other_book", "not_recalled", "unverified_parent"])
def test_next_page_requires_recall_and_same_verified_source_snapshot(tmp_path, case):
    nodes, parents = [], {}
    for index, body in enumerate(["Example starts here.", "Its exact calculation continues here."]):
        metadata = dict(
            document_key="book.pdf",
            source_digest="a" * 64,
            source_schema_version=1,
            page_index=index,
            page_count=2,
            parser_signature="b" * 16,
            page_status="searchable",
            file_path=str(tmp_path / "raw/book.pdf"),
        )
        if index == 1 and case == "other_book":
            metadata.update(
                document_key="other.pdf",
                source_digest="c" * 64,
                file_path=str(tmp_path / "raw/other.pdf"),
            )
        parent = Document(id_=f"p{index}", text=body, metadata=metadata)
        node = TextNode(
            id_=f"c{index}",
            text=body,
            metadata=deepcopy(metadata),
            start_char_idx=0,
            end_char_idx=len(body),
            relationships={NodeRelationship.SOURCE: parent.as_related_node_info()},
        )
        nodes.append(node)
        if index == 0 or case != "unverified_parent":
            parents[parent.node_id] = body
    selector = EvidenceSelection(PageEvidenceCatalog(nodes, parent_texts=parents), len)
    hits = [NodeWithScore(node=n, score=0.9 - i / 10) for i, n in enumerate(nodes)]
    selected, diag = selector.select_fused(
        hits, hits[:1] if case == "not_recalled" else hits, top_k=1, recall_anchor=hits[0]
    )
    assert diag["recalled_adjacent_page_preserved"] == (case == "same_book")
    assert len(selected) == (2 if case == "same_book" else 1)
    if case == "same_book":
        assert [h.node.metadata["page_index"] for h in selected] == [0, 1]
        assert [h.node.text for h in selected] == [n.text for n in nodes]


@pytest.mark.parametrize("kwargs", [{"top_k": True}, {"top_k": 21}, {"context_tokens": True}])
def test_fused_bounds_not_bypassed_by_tie_extension(kwargs):
    selector = EvidenceSelection(PageEvidenceCatalog([]), len)
    with pytest.raises(ValueError):
        selector.select_fused([], [], **kwargs)
