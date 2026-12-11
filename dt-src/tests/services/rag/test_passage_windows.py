from copy import deepcopy
from pathlib import Path

from deeptutor.services.rag.chunk_types import (
    Document,
    NodeRelationship,
    NodeWithScore,
    RelatedNodeInfo,
    TextNode,
)
import pytest

from deeptutor.services.rag.pipelines.native.passage_windows import (
    PageEvidenceCatalog,
    PassageWindowBuilder,
    alternating_page_seeds,
    markdown_blocks,
)
from deeptutor.services.rag.pipelines.native.source_context import format_source_context


def node(identity, text, start=0, *, page=0, book="book.pdf", digest="a" * 64):
    meta = {
        "document_key": book,
        "file_name": book,
        "file_path": str(Path.cwd() / "raw" / book),
        "source_digest": digest,
        "source_schema_version": 1,
        "page_index": page,
        "page": page + 1,
        "page_count": 20,
        "page_status": "searchable",
        "parser_signature": "parse1",
    }
    return TextNode(
        id_=identity,
        text=text,
        metadata=meta,
        start_char_idx=start,
        end_char_idx=start + len(text),
        relationships={
            NodeRelationship.SOURCE: RelatedNodeInfo(
                node_id=f"parent-{book}-{page}", metadata=deepcopy(meta), hash="b" * 64
            )
        },
    )


def hit(n):
    return NodeWithScore(node=n, score=0.5)


@pytest.mark.parametrize(
    "block",
    [
        "$$\nx^2\n\n+ y^2\n$$",
        "\\[\nx^2\n\n+ y^2\n\\]",
        "\\begin{equation}\nx^2\n\n+ y^2\n\\end{equation}",
        "```python\nprint('$')\n\nx = 1\n```",
        "~~~~text\n$$ unfinished inside code\n\nend\n~~~~",
        "The inline $x\n\n+y$ is one paragraph.",
    ],
)
def test_math_and_code_are_indivisible_with_exact_offsets(block):
    text = "Intro.\n\n" + block + "\n\nAfter."
    spans, problem = markdown_blocks(text)
    assert problem is None
    assert [text[a:b] for a, b in spans] == ["Intro.", block, "After."]


@pytest.mark.parametrize(
    "text",
    [
        "$$\nx=1",
        "\\[\nx=1",
        "price $5",
        "```python\nx=1",
        "\\begin{align}\nx\n\\end{equation}",
        "x\n\\]",
        "$$\n\\[x\\]\n$$",
    ],
)
def test_unbalanced_or_ambiguous_markup_requires_faithful_fallback(text):
    spans, problem = markdown_blocks(text)
    assert not spans and problem
    source = node("n", text)
    values, diag = PassageWindowBuilder(PageEvidenceCatalog([source]), len).build(
        "x", [hit(source)]
    )
    assert values == [] and diag["requires_original_retrieval_fallback"]


def test_crlf_offsets_and_inline_code_dollar_are_preserved():
    text = "First `$price` paragraph.\r\n\r\n$$\r\nx = 1\r\n$$\r\n\r\nLast."
    spans, problem = markdown_blocks(text)
    assert problem is None
    assert [text[a:b] for a, b in spans] == [
        "First `$price` paragraph.",
        "$$\r\nx = 1\r\n$$",
        "Last.",
    ]


def test_contiguous_overlap_is_merged_without_source_mutation():
    sources = [node("a", "alpha beta gamma"), node("b", "gamma delta epsilon", 11)]
    frozen = [s.model_dump() for s in sources]
    values, diag = PassageWindowBuilder(PageEvidenceCatalog(sources), len).build(
        "delta", [hit(sources[0])]
    )
    assert not diag["requires_original_retrieval_fallback"]
    assert values[0].node.text == "alpha beta gamma delta epsilon"
    info = values[0].node.metadata["evidence_window"]
    assert info["source_start_char_idx"] == 0 and info["source_end_char_idx"] == 30
    assert {p["node_id"] for p in info["source_parts"]} == {"a", "b"}
    values[0].node.metadata["page_index"] = 9
    assert [s.model_dump() for s in sources] == frozen


def test_windows_never_join_across_missing_indexed_bytes():
    sources = [node("a", "alpha evidence", 0), node("b", "beta evidence", 100)]
    values, diag = PassageWindowBuilder(PageEvidenceCatalog(sources), len).build(
        "evidence", [hit(sources[0])]
    )
    assert not diag["requires_original_retrieval_fallback"]
    assert {v.node.text for v in values} == {"alpha evidence", "beta evidence"}
    assert {v.node.metadata["evidence_window"]["source_start_char_idx"] for v in values} == {0, 100}


def test_stale_hit_and_conflicting_overlap_are_not_treated_as_verified():
    source = node("a", "source evidence")
    catalog = PageEvidenceCatalog([source])
    changed = source.model_copy(deep=True)
    changed.text = "another answer"
    values, diag = PassageWindowBuilder(catalog, len).build("answer", [hit(changed)])
    assert not values and diag["fallback_reasons"][0]["reason"] == "changed_source_node"
    catalog = PageEvidenceCatalog([node("x", "abcde"), node("y", "WRONG", 2)])
    assert set(catalog.issues) == {"x", "y"}


def test_query_focus_changes_only_verbatim_window_selection():
    paragraphs = [f"Topic{index} " + (f"detail{index} " * 16) for index in range(8)]
    text = "\n\n".join(paragraphs)
    source = node("source", text)
    builder = PassageWindowBuilder(PageEvidenceCatalog([source]), len)
    first, _ = builder.build("Topic0 detail0", [hit(source)], window_token_limit=650)
    last, _ = builder.build("Topic7 detail7", [hit(source)], window_token_limit=650)
    assert first[0].node.text != last[0].node.text
    assert "Topic0" in first[0].node.text and "Topic7" in last[0].node.text
    for values in [first, last]:
        assert len(values) <= 2
        for v in values:
            info = v.node.metadata["evidence_window"]
            assert text[info["source_start_char_idx"] : info["source_end_char_idx"]] == v.node.text
            assert len(format_source_context(v.node.text, v.node.metadata, position=1)) <= 650
            assert info["original_page_complete"] is False


def test_long_formula_is_not_chopped_to_fit():
    formula = "$$\n" + "x+y+" * 300 + "z\n$$"
    source = node("formula", formula)
    values, diag = PassageWindowBuilder(PageEvidenceCatalog([source]), len).build(
        "x", [hit(source)], window_token_limit=600
    )
    assert not values and diag["requires_original_retrieval_fallback"]
    assert "atomic_block_exceeds_window_budget" in diag["fallback_reasons"][0]["issues"]


def visual(source):
    return TextNode(
        id_="figure",
        text="figure",
        metadata={
            "content_type": "source_visual",
            "visual_asset_id": "c" * 64,
            "source_document_id": "a" * 64,
            "file_name": "book.pdf",
            "file_path": source.metadata["file_path"],
            "page": 1,
            "source_locator": "blocks.json#/1",
        },
    )


def record():
    return {
        "asset_id": "c" * 64,
        "source_document_id": "a" * 64,
        "source_path": "book.pdf",
        "page_index": 0,
        "page_number": 1,
        "source_locator": "blocks.json#/1",
    }


def test_visual_page_requires_matching_manifest_and_keeps_text_provenance():
    source = node("text", "Actual page text.")
    picture = visual(source)
    empty, diag = PassageWindowBuilder(PageEvidenceCatalog([source]), len).build(
        "page", [hit(picture)]
    )
    assert empty == [] and diag["requires_original_retrieval_fallback"]
    catalog = PageEvidenceCatalog([source], visual_records={"c" * 64: record()})
    values, diag = PassageWindowBuilder(catalog, len).build("page", [hit(picture)])
    assert len(values) == 1 and not diag["requires_original_retrieval_fallback"]
    assert values[0].node.text == source.text
    assert "visual_asset_id" not in values[0].node.metadata
    assert values[0].node.metadata["evidence_window"]["seed_node_ids"] == ["figure"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_path", "other.pdf"),
        ("source_document_id", "d" * 64),
        ("source_locator", "blocks.json#/2"),
        ("page_index", 1),
        ("page_number", 2),
    ],
)
def test_visual_cross_book_and_locator_mismatch_do_not_merge(field, value):
    source = node("text", "Actual source.")
    info = record()
    info[field] = value
    catalog = PageEvidenceCatalog([source], visual_records={"c" * 64: info})
    values, diag = PassageWindowBuilder(catalog, len).build("source", [hit(visual(source))])
    assert not values and diag["requires_original_retrieval_fallback"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"page_limit": True},
        {"page_limit": 13},
        {"windows_per_page": 3},
        {"window_token_limit": 0},
        {"window_token_limit": 65536},
    ],
)
def test_limits_are_bounded(kwargs):
    builder = PassageWindowBuilder(PageEvidenceCatalog([]), len)
    with pytest.raises(ValueError):
        builder.build("query", [], **kwargs)


def test_counter_rejects_noninteger_output():
    source = node("n", "valid text")
    with pytest.raises(ValueError):
        PassageWindowBuilder(PageEvidenceCatalog([source]), lambda text: True).build(
            "text", [hit(source)]
        )


def parent_fragments(text, gap_start, gap_end):
    fragments = [node("left", text[:gap_start]), node("right", text[gap_end:], gap_end)]
    parent = fragments[0].source_node
    digest = Document(id_=parent.node_id, text=text, metadata=deepcopy(parent.metadata)).hash
    for fragment in fragments:
        fragment.relationships[NodeRelationship.SOURCE].hash = digest
    return fragments, parent.node_id


def test_verified_parent_recovers_only_actual_gap_bytes_and_intact_formula():
    text = "Before.\n\n$$\nx^2 + y^2\n$$\n\nAfter."
    gap = text.index(" + ")
    fragments, parent_id = parent_fragments(text, gap, gap + 1)
    frozen = [n.model_dump() for n in fragments]
    without, diag = PassageWindowBuilder(PageEvidenceCatalog(fragments), len).build(
        "formula", [hit(fragments[0])]
    )
    assert not without and diag["requires_original_retrieval_fallback"]
    catalog = PageEvidenceCatalog(fragments, parent_texts={parent_id: text})
    values, diag = PassageWindowBuilder(catalog, len).build("formula", [hit(fragments[0])])
    assert len(values) == 1 and values[0].node.text == text
    info = values[0].node.metadata["evidence_window"]
    assert info["parent_text_verified"] and info["source_basis"] == "verified_indexed_parent"
    assert info["parent_content_hash"] == fragments[0].source_node.hash
    assert [n.model_dump() for n in fragments] == frozen


def test_short_fitting_span_retains_assumptions_before_matching_tail():
    text = "Assume independent samples.\n\n$$\nx^2 + y^2\n$$\n\nVariance result."
    source = node("short", text)
    values, diag = PassageWindowBuilder(PageEvidenceCatalog([source]), len).build(
        "variance", [hit(source)]
    )
    assert not diag["requires_original_retrieval_fallback"]
    assert len(values) == 1 and values[0].node.text == text


@pytest.mark.parametrize("mutation", ["text", "offset", "parent_metadata", "parent_hash"])
def test_parent_disagreement_never_fills_index_gaps(mutation):
    text = "alpha MISSING beta"
    fragments, parent_id = parent_fragments(text, 5, 14)
    parent_text = text
    if mutation == "text":
        parent_text = "alpha INVENTED beta"
    elif mutation == "offset":
        fragments[1].text = "BETA"
    elif mutation == "parent_metadata":
        for f in fragments:
            f.relationships[NodeRelationship.SOURCE].metadata["title"] = "altered"
    else:
        for f in fragments:
            f.relationships[NodeRelationship.SOURCE].hash = "f" * 64
    catalog = PageEvidenceCatalog(fragments, parent_texts={parent_id: parent_text})
    assert catalog.parent_issues[parent_id] in {
        "parent_content_hash_mismatch",
        "parent_child_offsets_mismatch",
    }
    values, _ = PassageWindowBuilder(catalog, len).build("alpha beta", [hit(fragments[0])])
    assert all(not v.node.metadata["evidence_window"]["parent_text_verified"] for v in values)
    assert all("MISSING" not in v.node.text and "INVENTED" not in v.node.text for v in values)


def test_verified_parent_may_supply_real_unindexed_text_with_explicit_provenance():
    text = "alpha MISSING beta"
    fragments, parent_id = parent_fragments(text, 5, 14)
    catalog = PageEvidenceCatalog(fragments, parent_texts={parent_id: text})
    values, diag = PassageWindowBuilder(catalog, len).build("missing", [hit(fragments[0])])
    assert not diag["requires_original_retrieval_fallback"]
    assert values[0].node.text == text
    assert values[0].node.metadata["evidence_window"]["source_basis"] == "verified_indexed_parent"
    assert values[0].node.metadata["evidence_window"]["original_page_complete"] is False


def test_channel_seeds_alternate_and_do_not_spend_slots_on_same_page():
    a = node("a", "alpha", page=0)
    a2 = node("a2", "beta", start=20, page=0)
    b = node("b", "bravo", page=1)
    c = node("c", "charlie", page=2)
    d = node("d", "delta", page=3)
    nodes = [a, a2, b, c, d]
    frozen = [n.model_dump() for n in nodes]
    groups = [[hit(a), hit(a2), hit(c)], [hit(b), hit(a), hit(d)]]
    seeds = alternating_page_seeds(PageEvidenceCatalog(nodes), groups, page_limit=4)
    assert [s.node.node_id for s in seeds] == ["a", "b", "c", "d"]
    assert [n.model_dump() for n in nodes] == frozen


def test_channel_seeds_keep_same_page_number_from_different_books():
    a = node("a", "alpha", book="one.pdf")
    b = node("b", "beta", book="two.pdf", digest="d" * 64)
    seeds = alternating_page_seeds(PageEvidenceCatalog([a, b]), [[hit(a)], [hit(b)]])
    assert [s.node.node_id for s in seeds] == ["a", "b"]


def test_unverified_visual_seed_does_not_collapse_into_a_text_page():
    source = node("text", "source")
    picture = visual(source)
    catalog = PageEvidenceCatalog([source])
    seeds = alternating_page_seeds(catalog, [[hit(picture)], [hit(source)]])
    assert len(seeds) == 2
    _, diag = PassageWindowBuilder(catalog, len).build("source", seeds)
    assert diag["requires_original_retrieval_fallback"]
    assert diag["fallback_reasons"][0]["reason"] == "unverified_visual_manifest"


@pytest.mark.parametrize("limit", [True, 0, 13, 1.5])
def test_channel_page_budget_is_bounded(limit):
    with pytest.raises(ValueError):
        alternating_page_seeds(PageEvidenceCatalog([]), [], page_limit=limit)
