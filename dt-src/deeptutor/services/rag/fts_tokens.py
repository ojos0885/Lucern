"""Lossless lexical identities for FTS5's unicode61 tokenizer."""

from __future__ import annotations

import hashlib
from itertools import zip_longest

from deeptutor.reading.bilingual_query import expand_bilingual_terms
from deeptutor.services.rag.pipelines.native.lexical_tokenizer import (
    lexical_query_tokens,
    tokenize_lexical,
)

_PREFIXES = {"word": "w", "math": "m", "sym": "s", "num": "n", "c1": "c1", "c2": "c2", "c3": "c3"}
_REFERENCES = {"exercise": "ex", "章": "ch", "节": "sec"}
_STOPWORDS = frozenset(
    """a about above according across after along an and are as at
based been before being below between book by calculate can chapter compare
compute context could derive describe determine did document does during example explain
find following for from give given had has have how identify in
into is list material may might must of on only onto or
over page paper please prove provide question section shall should show source
state text textbook that the these this those through to under upon
using was were what when where which who whom whose why will
with within without would 一下 一个 中的 么是 什么 以下 以及 依据
关于 其中 分析 列出 原文 可以 哪个 哪些 如何 应该 怎么 怎样
我们 指出 描述 教材 文章 是什 是否 本文 根据 比较 的是 章节
结合 给出 解释 说明 请问 这个 这里 那个 问题 需要 页码""".split()
)


def encode_fts_tokens(text: str, *, query: bool = False) -> list[str]:
    tokens = lexical_query_tokens(text) if query else tokenize_lexical(text)
    encoded = []
    for token in tokens:
        category, _, value = token.partition(":")
        if category == "expr":
            digest = hashlib.sha1(value.encode("utf8"), usedforsecurity=False).hexdigest()[:10]
            encoded.append("e_" + digest)
        elif category == "reference":
            kind, _, number = value.partition(":")
            if kind in _REFERENCES:
                encoded.append(f"r_{_REFERENCES[kind]}_{number.replace('.', '_')}")
        elif category in _PREFIXES:
            encoded.append(f"{_PREFIXES[category]}_{value.replace('.', '_')}")
    return encoded


def query_terms(
    text: str, *, max_terms: int = 24, expand_bilingual: bool = True, document_frequency=None
) -> list[str]:
    groups = {}
    for term in encode_fts_tokens(text, query=True):
        category, _, value = term.partition("_")
        if (
            category not in {"w", "c1", "c2", "c3"}
            or value.casefold() not in _STOPWORDS
            or (len(text.strip()) == 1 and text.strip().casefold() == value.casefold())
        ):
            groups.setdefault(category, {})[term] = None
    if expand_bilingual:
        anchors = [
            term
            for phrase in expand_bilingual_terms(text, max_added=8)
            for term in encode_fts_tokens(phrase, query=True)
            if term.startswith("w_") and term[2:] not in _STOPWORDS
        ]
        groups["anchors"] = dict.fromkeys(anchors[:6])
    df = (
        document_frequency({term for bucket in groups.values() for term in bucket})
        if document_frequency
        else {}
    )
    # Preserve lexical type, bilingual round-robin and index rarity. For equally
    # frequent English terms, prefer informative words over short query scaffolding.
    buckets = [
        sorted(
            values,
            key=lambda term: (
                df.get(term, float("inf")),
                -min(len(term) - 2, 7) if category == "w" else 0,
            ),
        )
        for category, values in groups.items()
    ]
    chosen = dict.fromkeys(term for row in zip_longest(*buckets) for term in row if term)
    return list(chosen)[: max(0, max_terms)]


def build_fts_match(text: str, **options) -> str:
    return " OR ".join(f'"{term}"' for term in query_terms(text, **options))
