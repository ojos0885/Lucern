"""Deterministic, zero-LLM Semantic-Wave 5-Move explanation intent router.

Routes learner turns (<1ms, 0 LLM calls) to one of five canonical pedagogical
moves (``explain``, ``why_invent``, ``distinguish``, ``misconception``, ``lookup``)
with explicit 1-click refinement chip overrides taking strict priority.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Literal

ExplicitExplanationMove = Literal[
    "plain_analogy",
    "counterexample",
    "why_invent",
    "strict_textbook",
]
ExplanationMove = ExplicitExplanationMove
ExplanationMoveKind = Literal[
    "explain",
    "why_invent",
    "distinguish",
    "misconception",
    "lookup",
]

MAX_EXPLANATION_SNAPSHOT_CHARS = 280

_EXPLICIT_MOVES: frozenset[str] = frozenset(
    ("plain_analogy", "counterexample", "why_invent", "strict_textbook")
)

# Pre-compiled deterministic intent patterns (zh + en; input is pre-lowercased
# and window-bounded so re.ASCII avoids Unicode table lookups on \b / \s / \d).
_MISCONCEPTION_RE = re.compile(
    r"(?:"
    r"错在哪|哪里错|错在哪里|为什么错|为什么不能|为什么不对|为什么不行|"
    r"常见误区|误区|总以为|容易混|难道不是|岂不是|不是应该|"
    r"一定成立吗|总是成立|是不是总是|是不是一定|"
    r"\bmisconception\b|\bcommon\s+mistake\b|\bfallac(?:y|ies)\b|\bpitfall\b|"
    r"\bwhere\s+did\s+i\s+go\s+wrong\b|\bwhy\s+(?:is|are)\s+[^.!?\n]{1,40}\bwrong\b|"
    r"\bwhy\s+can['’]?t\b|\bwhy\s+doesn['’]?t\b|\bwhy\s+not\s+just\b|"
    r"\balways\s+hold\b|\bconfus(?:ed|ing)\s+about\b"
    r")",
    re.ASCII,
)

_WHY_INVENT_RE = re.compile(
    r"(?:"
    r"为什么[^，。？！?!\n]{0,16}(?:发明|引入|定义|构造|提出|设计|学这?个?|建立|需要)|"
    r"干嘛要|动机是什么|有什么动机|怎么想出来的|怎么来的|由来是什么|"
    r"有什么意义|意义是什么|为什么会有|"
    r"\bwhy\s+(?:[^.!?\s]+\s+){0,7}(?:invent(?:ed)?|introduce(?:d)?|define(?:d)?|propose(?:d)?|need(?:ed)?|construct(?:ed)?|create(?:d)?|formulate(?:d)?|design(?:ed)?)\b|"
    r"\bmotivation\b|\borigin\s+of\b|\bwhat\s+is\s+the\s+point\s+of\b|"
    r"\bwhere\s+does\s+[^.!?\n]{1,40}\bcome\s+from\b"
    r")",
    re.ASCII,
)

_DISTINGUISH_RE = re.compile(
    r"(?:"
    r"区别|有什么不同|有何不同|对比|比较|异同|联系与区别|辨析|"
    r"怎么区分|如何区分|差异|反例|正反例|"
    r"\bdifference\s+between\b|\bdistinguish\b|\bcompare\b|\bcontrast\b|"
    r"\bversus\b|\bvs\.?\b|\bcounterexample\b|"
    r"\bhow\s+(?:does|do|is|are)\s+[^.!?\n]{1,40}\bdiffer\b"
    r")",
    re.ASCII,
)

_LOOKUP_RE = re.compile(
    r"(?:"
    r"第\s*\d+\s*页|第几页|哪一页|在哪[里儿页]|目录|章节号|哪一[章节]|"
    r"原文怎么写|原文定义|只查定义|仅查定义|只找位置|"
    r"\bwhat\s+page\b|\bwhich\s+page\b|\bwhich\s+section\b|\bpage\s+\d+\b|"
    r"\btable\s+of\s+contents\b|\bexact\s+quote\b|\bverbatim\b|"
    r"\bjust\s+the\s+definition\b|\bwhere\s+is\s+[^.!?\n]{1,40}\bdefined\b"
    r")",
    re.ASCII,
)

_DEEP_EXPLAIN_OVERRIDE_RE = re.compile(
    r"(?:"
    r"直观|通俗|原理|机制|为什么|大白话|类比|怎么理解|如何理解|"
    r"什么意思|啥意思|什么含义|含义是什么|讲什么|怎么算|如何计算|怎么求|如何求|"
    r"\bexplain(?:s|ed|ing)?\b|\bintuiti(?:on|ve)\b|\bwhy\b|\banalogy\b|\bplain\b|"
    r"\bmeaning\s+of\b|\bwhat\s+(?:does|do)\s+[^.!?\n]{1,40}\bmean\b|"
    r"\bhow\s+to\s+(?:compute|calculate|solve|understand|apply|use|derive|prove)\b"
    r")",
    re.ASCII,
)

_PROMPT_BLOCKS_ZH: dict[str, str] = {
    "explain": (
        "[讲解路由: explain·四层语义波] "
        "1) <=50字零术语大白话直觉；"
        "2) 1个小数字或生活类比；"
        "3) 1句「⚠️ 类比失效边界：…」标明何时不成立；"
        "4) 上浮扣回教材严格定义、公式与[p.N]（去机械[原文][推导][补充]堆叠）。"
    ),
    "why_invent": (
        "[讲解路由: why_invent·发生教学法] "
        "1) 先展示旧工具/旧方法在何处翻车失效；"
        "2) 逼出新概念或新定义的逻辑必然性；"
        "3) 扣回教材严格形式定义、前提条件与[p.N]；清晰区分直觉动机与教材原文。"
    ),
    "distinguish": (
        "[讲解路由: distinguish·最小差异对比] "
        "并排给出仅差1个关键条件的「正例」与「临界反例」，"
        "3秒点破该条件为何不可或缺，再简述判别准则与教材依据[p.N]。"
    ),
    "misconception": (
        "[讲解路由: misconception·反驳与桥接] "
        "1) 零羞耻先说出诱人错觉及为何像真的；"
        "2) 用1条从认同直觉出发的Clement桥接类比击穿错觉；"
        "3) 立起严密结论、反例边界与[p.N]。"
    ),
    "lookup": (
        "[讲解路由: lookup·极简直答] "
        "仅直接回答所查定义、公式或位置并附[p.N]；"
        "省去无关类比、背景铺垫与拓展例题。"
    ),
    "strict_textbook": (
        "[讲解路由: strict_textbook·教材严谨版] "
        "严格依教材原文表述定义、前提条件、定理与推导，逐一附核实[p.N]；"
        "不加通俗类比、生活比喻或未请求拓展。"
    ),
}

_PROMPT_BLOCKS_EN: dict[str, str] = {
    "explain": (
        "[Move: explain | Semantic Wave] "
        "1) <=50-char zero-jargon intuition; "
        "2) 1 small-number or everyday analogy; "
        "3) 1 explicit 'Analogy boundary:' sentence; "
        "4) upshift to rigorous textbook definition, formula & [p.N] (no robotic label stacking)."
    ),
    "why_invent": (
        "[Move: why_invent | Genetic Pedagogy] "
        "1) Show where the prior tool breaks down; "
        "2) derive the logical necessity forcing the new concept; "
        "3) anchor back to the formal textbook definition, conditions & [p.N]."
    ),
    "distinguish": (
        "[Move: distinguish | Minimal-Difference Pair] "
        "Place a positive example beside a boundary counterexample differing in just 1 condition "
        "so the indispensable assumption is clear fast, then cite criteria & [p.N]."
    ),
    "misconception": (
        "[Move: misconception | Refutation + Bridge] "
        "1) State the tempting intuition without judgment; "
        "2) use a Clement bridging analogy from a shared anchor to expose why it fails; "
        "3) establish the rigorous rule, boundary & [p.N]."
    ),
    "lookup": (
        "[Move: lookup | Concise Lookup] "
        "Answer ONLY the requested definition, formula, or location with [p.N]; "
        "omit extra analogies, background, and unasked examples."
    ),
    "strict_textbook": (
        "[Move: strict_textbook | Verbatim Rigor] "
        "Present strictly verbatim textbook definitions, conditions, theorems, and verified [p.N] citations; "
        "omit colloquial analogies or extra examples."
    ),
}


def _cap_prompt_block(text: str) -> str:
    if len(text) <= MAX_EXPLANATION_SNAPSHOT_CHARS:
        return text
    return text[: MAX_EXPLANATION_SNAPSHOT_CHARS - 1].rstrip() + "…"


def _select_prompt_block(block_key: str, language: str) -> str:
    blocks = _PROMPT_BLOCKS_ZH if str(language or "en").lower().startswith("zh") else _PROMPT_BLOCKS_EN
    return _cap_prompt_block(blocks.get(block_key, blocks["explain"]))


@dataclass(frozen=True, slots=True)
class ExplanationRouteDecision:
    """Result of deterministic Semantic-Wave 5-Move explanation routing."""

    move: ExplanationMoveKind
    explicit_move: ExplicitExplanationMove | None
    source: Literal["explicit", "heuristic"]
    preserve_scaffolds_in_grounded_review: bool
    prompt_block: str
    elapsed_ms: float


def route_explanation_move(
    *,
    user_text: str,
    explicit_move: ExplicitExplanationMove | str | None = None,
    language: str = "zh",
    is_page_lookup: bool = False,
) -> ExplanationRouteDecision:
    """Route a turn to one of 5 explanation moves in <1ms with zero LLM calls."""
    t0 = time.perf_counter()
    normalized_explicit: ExplicitExplanationMove | None = (
        explicit_move if explicit_move in _EXPLICIT_MOVES else None  # type: ignore[assignment]
    )

    if normalized_explicit is not None:
        if normalized_explicit == "plain_analogy":
            move: ExplanationMoveKind = "explain"
            preserve = True
            block_key = "explain"
        elif normalized_explicit == "counterexample":
            move = "distinguish"
            preserve = True
            block_key = "distinguish"
        elif normalized_explicit == "why_invent":
            move = "why_invent"
            preserve = True
            block_key = "why_invent"
        else:  # strict_textbook
            move = "lookup"
            preserve = False
            block_key = "strict_textbook"
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return ExplanationRouteDecision(
            move=move,
            explicit_move=normalized_explicit,
            source="explicit",
            preserve_scaffolds_in_grounded_review=preserve,
            prompt_block=_select_prompt_block(block_key, language),
            elapsed_ms=elapsed_ms,
        )

    text = str(user_text or "").strip()
    if is_page_lookup:
        move = "lookup"
    else:
        window = (text[:700] + "\n" + text[-300:]) if len(text) > 1000 else text
        scan_text = window.lower()
        if _MISCONCEPTION_RE.search(scan_text):
            move = "misconception"
        elif _WHY_INVENT_RE.search(scan_text):
            move = "why_invent"
        elif _DISTINGUISH_RE.search(scan_text):
            move = "distinguish"
        elif _LOOKUP_RE.search(scan_text) and not _DEEP_EXPLAIN_OVERRIDE_RE.search(scan_text):
            move = "lookup"
        else:
            move = "explain"

    preserve = move != "lookup"
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return ExplanationRouteDecision(
        move=move,
        explicit_move=None,
        source="heuristic",
        preserve_scaffolds_in_grounded_review=preserve,
        prompt_block=_select_prompt_block(move, language),
        elapsed_ms=elapsed_ms,
    )


__all__ = [
    "ExplanationMove",
    "ExplanationMoveKind",
    "ExplanationRouteDecision",
    "ExplicitExplanationMove",
    "MAX_EXPLANATION_SNAPSHOT_CHARS",
    "route_explanation_move",
]
