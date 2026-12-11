"""Find a named distribution property and its displayed equation in verified source bytes."""

from __future__ import annotations

from functools import lru_cache
import re

# These are spelling/notation aliases, never answers, page numbers or corpus IDs.
_CHI = r"卡(?:平)?方|(?:\\chi|χ)\s*(?:²|\^\s*\{?\s*2\s*\}?)|\bchi[-\s]square(?:d)?\b"
_DISTRIBUTIONS = (
    _CHI,
    r"正态分布|高斯分布|\b(?:normal|gaussian)\s+distribution\b",
    r"泊松分布|\bpoisson\s+distribution\b",
    r"二项分布|\bbinomial\s+distribution\b",
    r"均匀分布|\buniform\s+distribution\b",
    r"指数分布|\bexponential\s+distribution\b",
)
# Qualified distributions and statistics can have different equations. Their
# original semantic search remains available without an exact-heading preference.
_QUALIFIER = re.compile(
    r"非中心|非中央|截断|加权|混合|复合|条件(?:期望|均值|方差)|协方差|"
    r"对数正态|负二项|拟合|检验|(?:non[- ]?central|truncated|weighted|conditional|"
    r"covariance|mixture|log[- ]?normal|negative binomial|goodness.of.fit)\b",
    re.I,
)
_SUBJECTS = tuple(re.compile(pattern, re.I) for pattern in _DISTRIBUTIONS)
_PROPERTIES = (
    re.compile(r"(?:数学)?期望|均值|平均值|\b(?:mean|expectation)\b", re.I),
    re.compile(r"方差|\bvariance\b", re.I),
    re.compile(r"可加性|相加|加起来|独立.{0,8}(?:之和|求和)|\b(?:additivity|sum)\b", re.I),
)
# A property heading must be followed immediately by its own equation, with at
# most the remainder of the heading paragraph in between. Skip tables and TOCs.
_EQUATION = re.compile(r"[^\r\n]{0,850}\r?\n(?:[ \t]*\r?\n)*[ \t]*\$\$(.{1,1600}?)\$\$", re.S)
_LABEL = r"(?:(?:数学)?期望|均值|平均值|方差|可加性|mean|expectation|variance|additivity)"
_SEPARATOR = r"(?:[ \t、，,和与及]|and){0,8}"
_NUMBER = r"[0-9]{1,4}(?:\.[0-9]{1,4}){0,3}[a-zA-Z]?"
EQUATION_TAG = re.compile(r"\\tag\s*\{\s*(" + _NUMBER + r")\s*\}")
_EQUATION_REFERENCE = re.compile(r"[（(]\s*(" + _NUMBER + r")\s*[)）]")
_DERIVATION = re.compile(r"证明|推导|推求|论证|\b(?:proof|prove[ds]?|deriv(?:e[ds]?|ation))\b", re.I)
_SKIP_DERIVATION = re.compile(
    r"(?:无需|无须|不必|不用|不要|不需要|省略)(?:提供|给出|详细)?(?:证明|推导|推求|论证)"
    r"|\b(?:without|skip|omit|no) (?:a |the )?(?:proof|derivation)\b",
    re.I,
)


def asks_for_derivation(query: str) -> bool:
    return bool(_DERIVATION.search(_SKIP_DERIVATION.sub("", query)))


def external_equation_references(text: str) -> set[str]:
    """Numbered references in this passage whose displayed equation is elsewhere."""
    return set(_EQUATION_REFERENCE.findall(text)).difference(EQUATION_TAG.findall(text))


def distribution_property(query):
    if not isinstance(query, str) or len(query) > 1200 or _QUALIFIER.search(query):
        return None
    subjects = [i for i, pattern in enumerate(_SUBJECTS) if pattern.search(query)]
    properties = frozenset(i for i, pattern in enumerate(_PROPERTIES) if pattern.search(query))
    if len(subjects) == 1 and properties:
        return subjects[0], properties
    return None


@lru_cache(maxsize=len(_SUBJECTS))
def _heading(subject):
    return re.compile(
        r"^[ \t#$]*(?:"
        + _DISTRIBUTIONS[subject]
        + r")[$ \t]*(?:分布|distribution)?[ \t的:：-]*(?P<label>"
        + _LABEL
        + r"(?:"
        + _SEPARATOR
        + _LABEL
        + r")*)",
        re.I | re.M,
    )


def locate_property(pages, intent):
    """Return an unambiguous, exact passage from the current index snapshot."""
    subject, requested = intent
    result = None
    heading = _heading(subject)
    for page in pages:
        if not page.parent_text_verified:
            continue
        spans = {}
        for match in heading.finditer(page.text):
            matches = {i for i in requested if _PROPERTIES[i].search(match["label"])}
            if not matches:
                continue
            equation = _EQUATION.match(page.text, match.end())
            if not equation or not re.search(r"=|\\sim\b|∼", equation[1]):
                continue
            for prop in matches:
                spans.setdefault(prop, (match.start(), equation.end()))
        if requested.issubset(spans):
            start = min(pos[0] for pos in spans.values())
            end = max(pos[1] for pos in spans.values())
            if end - start > 4000:
                continue
            if result is not None:
                return None
            result = page, start, end
    return result
