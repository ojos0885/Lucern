"""A digital book must jump to body headings, never its index or a running head."""

from types import SimpleNamespace

import pytest

from deeptutor.reading.smart_toc import extract_text_layer_smart_toc


def _extract(*pages, **options):
    return extract_text_layer_smart_toc(
        SimpleNamespace(render_mode="pdf", unit="page", units=pages, **options)
    )


@pytest.mark.parametrize("label", ["Contents", "Table of Contents", "目 录", "CONTENTS:"])
def test_short_index_headers_prose_and_decimals_never_become_destinations(label):
    result = _extract(
        "River Field Notes",
        f"{label}\nChapter 1 River levels  1\nChapter 2 Flow rates  3",
        "Chapter 1 River levels\n1.1 Reading a gauge\nChapter 2 discusses flow rates.\n"
        "3.14 is an approximation of pi.\n3.14 × r²\n0.25 kg of sand",
        "Chapter 1 River levels\n1.2 Choosing an interval",
        "Chapter 2 Flow rates\n2.1 Average change",
        "CHAPTER 2   FLOW RATES\n2.2 Limits of the data",
    )
    assert result.toc_source == "parse_cache"
    assert [(e.title, e.start_page, e.end_page) for e in result.entries] == [
        ("Chapter 1 River levels", 3, 4),
        ("1.1 Reading a gauge", 3, 3),
        ("1.2 Choosing an interval", 4, 4),
        ("Chapter 2 Flow rates", 5, 6),
        ("2.1 Average change", 5, 5),
        ("2.2 Limits of the data", 6, 6),
    ]
    for start in (0, 3):
        parent, a, b = result.entries[start : start + 3]
        assert parent.parent_id is None and a.parent_id == b.parent_id == parent.node_id


def test_repeated_sections_are_scoped_to_a_chapter_and_anchors_are_physical():
    result = _extract(
        "封面",
        "第一章 读水尺\n第一节 准备\n1.1 记录起点",
        "第一章 读水尺\n第一节 准备\n1.2 对准时刻",
        "第二章 变化率\n第一节 准备\n2.1 平均变化率",
        "第二章 变化率\n2.2 数据的局限",
        formula_review_pages=(4,),
    )
    assert [e.start_page for e in result.entries] == [2, 2, 2, 3, 4, 4, 4, 5]
    assert result.entries[5].parent_id == result.entries[4].node_id


def test_ordinary_paragraphs_and_short_printed_lists_are_not_outlines():
    result = _extract(
        "Part III describes the data.\nChapter 1 introduces the task.\nAppendix contains proofs.",
        "3.14 is close to pi\n1.25 km per minute\n2.50 + 1.30\n第六章介绍了水位的变化。",
        "Chapter 1 Observations  3\nChapter 2 Results  6",
    )
    assert not result.entries


def test_compact_real_headings_and_uncertain_scan_boundaries_are_preserved():
    pages = ("Part II: Limits\n§ 3.2 One-sided limits", "Appendix A: Tables\n§ 4.1 Values")
    assert [e.level for e in _extract(*pages).entries] == [1, 2, 1, 2]
    assert not _extract(*pages, scan_empty_pages=(1,)).entries
    assert not _extract(*pages, garbled_text_pages=(2,)).entries
