from copy import deepcopy
from types import SimpleNamespace

from deeptutor.services.rag.chunk_types import Document, NodeRelationship, NodeWithScore, TextNode
import pytest

from deeptutor.services.rag.pipelines.native.coverage_windows import (
    CoverageWindowBuilder,
    coverage_windows,
)
from deeptutor.services.rag.pipelines.native.passage_windows import (
    PageEvidenceCatalog,
    markdown_blocks,
)


def page(text):
    return SimpleNamespace(
        text=text,
        spans=((0, len(text)),),
        metadata={
            "page_index": 0,
            "page_count": 1,
            "document_key": "doc.pdf",
            "source_digest": "a" * 64,
            "source_schema_version": 1,
            "page_status": "searchable",
        },
    )


def verified(text, identity="doc"):
    meta = {
        "document_key": identity + ".pdf",
        "source_digest": "a" * 64,
        "source_schema_version": 1,
        "page_index": 0,
        "page_count": 1,
        "parser_signature": "p",
        "file_path": "D:/book.pdf",
        "page_status": "searchable",
    }
    parent = Document(id_=identity, text=text, metadata=meta)
    child = TextNode(
        id_=identity + "-child",
        text=text,
        metadata=deepcopy(meta),
        start_char_idx=0,
        end_char_idx=len(text),
        relationships={NodeRelationship.SOURCE: parent.as_related_node_info()},
    )
    return child, PageEvidenceCatalog([child], parent_texts={identity: text})


def test_every_paragraph_covered_without_query_or_lexical_filter():
    # The 512-character budget includes the untrusted-document envelope.
    # Each paragraph fits individually, while adjacent paragraphs require two windows.
    text = "\n\n".join([str(i) + " " + ("abc " * 40) for i in range(6)])
    p = page(text)
    windows, issues = coverage_windows(p, len, token_limit=512)
    assert not issues and 1 < len(windows) <= 8
    blocks, error = markdown_blocks(text)
    assert error is None
    assert all(any(w["start"] <= lo and hi <= w["end"] for w in windows) for lo, hi in blocks)
    assert all(text[w["start"] : w["end"]] == w["text"] and w["tokens"] <= 512 for w in windows)
    assert windows[0]["start"] == 0 and windows[-1]["end"] == len(text.rstrip())


def test_whole_short_page_is_not_replaced_by_footer():
    text = "Definition with assumptions.\n\n$$x^2+y^2$$\n\n12"
    windows, issues = coverage_windows(page(text), len, token_limit=512)
    assert not issues and [w["text"] for w in windows] == [text]


@pytest.mark.parametrize(
    "text", ["$$\nunclosed", "```python\nunclosed", "\\begin{align}\nx\\end{equation}"]
)
def test_ambiguous_math_or_code_requires_fallback(text):
    windows, issues = coverage_windows(page(text), len)
    assert not windows and issues


def test_atomic_formula_is_never_split_to_fit():
    text = "Intro\n\n$$\n" + "x " * 300 + "\n$$\n\nAfter"
    windows, issues = coverage_windows(page(text), len, token_limit=512)
    assert not windows and issues == ["atomic_block_exceeds_window_budget"]


def test_excess_windows_fail_whole_page_instead_of_silent_truncation():
    text = "\n\n".join(["x" * 300 for _ in range(5)])
    windows, issues = coverage_windows(page(text), len, token_limit=768, max_windows=2)
    assert not windows and issues == ["page_window_limit_exceeded"]


def test_source_gap_is_never_filled():
    p = SimpleNamespace(text="First.\n\nSecond.", spans=((10, 16), (30, 37)), metadata={})
    windows, issues = coverage_windows(p, len, token_limit=512)
    assert not issues
    assert [(w["start"], w["end"], w["text"]) for w in windows] == [
        (10, 16, "First."),
        (30, 37, "Second."),
    ]


def test_original_nodes_and_cache_cannot_be_modified_through_output():
    child, catalog = verified("First complete paragraph.\n\nSecond paragraph.")
    before = child.to_dict()
    builder = CoverageWindowBuilder(catalog, len, cache_pages=1)
    one, _ = builder.build([NodeWithScore(node=child, score=0.5)])
    expected = one[0].node.to_dict()
    one[0].node.text = "mutated"
    one[0].node.metadata["evidence_window"]["source_parts"].clear()
    two, diag = builder.build([NodeWithScore(node=child, score=0.5)])
    assert two[0].node.to_dict() == expected and child.to_dict() == before
    assert diag["cache_hits"] == 1 and diag["cache_misses"] == 1


def test_changed_source_node_rejected():
    child, catalog = verified("Complete evidence.")
    child.text = "Altered evidence."
    output, diag = CoverageWindowBuilder(catalog, len).build([NodeWithScore(node=child, score=1)])
    assert not output and diag["requires_original_retrieval_fallback"]


def test_invalid_limits_and_zero_cache():
    child, catalog = verified("Complete evidence.")
    builder = CoverageWindowBuilder(catalog, len, cache_pages=0)
    hits = [NodeWithScore(node=child, score=1)]
    builder.build(hits)
    builder.build(hits)
    assert builder.cache_hits == 0 and builder.cache_misses == 2 and not builder._cache
    for kwargs in [{"page_limit": True}, {"windows_per_page": 9}, {"window_token_limit": 64}]:
        with pytest.raises(ValueError):
            builder.build(hits, **kwargs)


def test_lru_cache_is_bounded_and_source_identity_changes_key():
    a, ca = verified("A evidence.", "a")
    b, cb = verified("B evidence.", "b")
    builder = CoverageWindowBuilder(ca, len, cache_pages=1)
    pa, _ = ca.resolve(a)
    pb, _ = cb.resolve(b)
    builder._windows(pa, 512, 8)
    builder._windows(pb, 512, 8)
    builder._windows(pa, 512, 8)
    assert len(builder._cache) == 1 and builder.cache_misses == 3
