"""Pure-stdlib compatibility helpers for eval citation & hedging dimensions."""

from __future__ import annotations

import re
from typing import Any

_REFERENCE = re.compile(r'\[(?:\d+|CIT-[\d-]+)\]\(#ref-([a-z\d-]+)(?: "[^"]*")?\)', re.I)
_QUOTE = re.compile(r'“([^”\n]{8,500})”|(?<!\w)"([^"\n]{8,500})"(?!\w)')

_HEDGING_RULES_EN: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"\b(proves?|proven)\b", re.I),
        "Overclaim verb",
        "Prefer 'demonstrates under our experimental setting', 'provides evidence that', or 'indicates' unless stating a formal mathematical proof.",
    ),
    (
        re.compile(r"\b(undoubtedly|indisputably|obviously|clearly proves?)\b", re.I),
        "Unhedged certainty adverb",
        "Remove absolutist adverbs or replace with 'strongly suggests' / 'consistently indicates'.",
    ),
    (
        re.compile(r"\b(always outperforms?|never fails?|completely solves?|eliminates all)\b", re.I),
        "Universal quantifier overclaim",
        "Scope claim to tested benchmarks (e.g., 'outperforms baselines across the evaluated benchmarks').",
    ),
    (
        re.compile(r"\b(revolutionary|groundbreaking|paradigm[\s-]shifting)\b", re.I),
        "Promotional hype language",
        "Replace subjective hype with concrete measurable deltas (e.g., '+3.2% F1', '2.1x lower latency').",
    ),
]

_HEDGING_RULES_ZH: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"(绝对证明|彻底证明|完全证明)"),
        "过度断言动词",
        "建议替换为“在实验设定下表明”、“提供了支持证据”或“验证了”（数学定理证明除外）。",
    ),
    (
        re.compile(r"(毫无疑问|显然|不言而喻|必然导致)"),
        "绝对化语气词",
        "建议弱化为“实验结果显示”、“在一定条件下倾向于”或直接给出定量证据。",
    ),
    (
        re.compile(r"(彻底解决|完全超越|永远优于|全面碾压)"),
        "全称夸大表述",
        "建议限定适用范围（如“在所评估的基准数据集上显著优于基线模型”）。",
    ),
    (
        re.compile(r"(颠覆性|划时代|史无前例)"),
        "宣传性形容词",
        "学术论文建议使用客观定量指标替代主观夸赞。",
    ),
]


def normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def reference_rows(report: str, citations: dict[str, Any]) -> list[dict[str, Any]]:
    records = {key.casefold(): value for key, value in citations.items()}
    rows = []
    for line in report.splitlines():
        markers = list(_REFERENCE.finditer(line))
        for index, marker in enumerate(markers):
            key = marker.group(1).casefold()
            record = records.get(key) or {}
            sources = []
            for field in ("sources", "web_sources", "papers"):
                for item in record.get(field) or ():
                    if isinstance(item, dict) and not (
                        item.get("is_retracted") or item.get("is_withdrawn")
                    ):
                        sources.append(item)
            segment = line[markers[index - 1].end() if index else 0 : marker.start()].strip()
            quotes = [a or b for a, b in _QUOTE.findall(segment)]
            excerpts = [
                " ".join(
                    str(source.get(k) or "")
                    for k in ("abstract", "content", "snippet", "content_preview")
                )
                for source in sources
            ]
            unmatched = [
                quote
                for quote in quotes
                if not any(normalize(quote) in normalize(excerpt) for excerpt in excerpts)
            ]
            rows.append(
                {
                    "citation_id": key.upper(),
                    "claim": segment,
                    "sources": sources,
                    "status": "unmatched_quote"
                    if unmatched
                    else "source_linked"
                    if sources
                    else "unverified",
                    "unmatched_quotes": unmatched,
                }
            )
    return rows


def check_academic_hedging(markdown_text: str, *, language: str = "en") -> dict[str, Any]:
    """0-Token deterministic overclaim & academic hedging linter for EN and ZH drafts."""
    lines = (markdown_text or "").splitlines()
    findings: list[dict[str, Any]] = []
    rules = [*_HEDGING_RULES_EN, *_HEDGING_RULES_ZH]

    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("```") or stripped.startswith("|"):
            continue
        for pattern, category, suggestion in rules:
            for match in pattern.finditer(stripped):
                findings.append(
                    {
                        "line": lineno,
                        "phrase": match.group(0),
                        "category": category,
                        "suggestion": suggestion,
                        "context": stripped[:180],
                    }
                )
                if len(findings) >= 30:
                    break
            if len(findings) >= 30:
                break
        if len(findings) >= 30:
            break

    return {
        "language": language,
        "findings_count": len(findings),
        "findings": findings,
        "zero_token": True,
    }
