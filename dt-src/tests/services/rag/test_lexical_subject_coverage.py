"""Lexical-only confidence uses passage language and distinct subject terms."""

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

from deeptutor.services.rag.pipelines.native.rerank import lexical_hit_supports_query


def test_inflected_subject_words_count_as_evidence():
    passage = NodeWithScore(node=TextNode(text=(
        "The sensor records acoustic signals every hour. Each station stores one record per hour."
    )), score=1.0)

    assert lexical_hit_supports_query("What hourly recordings capture acoustic signals at the stations?", passage)
    assert not lexical_hit_supports_query("Which station tracked the largest landslide and measured its velocity?", passage)


def test_year_and_request_words_alone_do_not_establish_a_subject():
    passage = NodeWithScore(node=TextNode(text="The team measured monthly interest in 2019."), score=2.0)

    assert not lexical_hit_supports_query("Which volcano's summit elevation changed in 2019? Give the measured elevation change.", passage)
