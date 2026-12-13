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
        "[讲解路由: explain] "
        "用自然口语短段讲清：先一句大白话点破直觉，再给一个具体小例子或类比并顺口交代类比失效边界，"
        "最后自然落回严格定义、公式与 [p.N]，不要堆机械标签或模板标题。"
    ),
    "why_invent": (
        "[讲解路由: why_invent] "
        "用自然叙事讲清来龙去脉：先看旧方法在哪儿卡住失效，再引出为何不得不引入这个新概念，"
        "最后落回严格定义、成立条件与 [p.N]，把直觉背景和教材结论区分清楚。"
    ),
    "distinguish": (
        "[讲解路由: distinguish] "
        "用只差一个关键条件的正例与临界反例对照讲透，让学习者一眼看出该条件为何少不得，"
        "再自然收束到判别准则与教材依据 [p.N]。"
    ),
    "misconception": (
        "[讲解路由: misconception] "
        "先不带评判地说出为什么那种错觉听起来很诱人，再从学习者认同的直觉出发用一个小例子温和击穿它，"
        "最后立起清晰结论、边界条件与 [p.N]。"
    ),
    "lookup": (
        "[讲解路由: lookup] "
        "直截了当回答所查定义、公式或位置并附 [p.N]，答完即止，不额外铺垫类比或拓展例题。"
    ),
    "strict_textbook": (
        "[讲解路由: strict_textbook] "
        "严格依据教材原文表述定义、条件、定理与推导并逐一附核实 [p.N]，不加通俗类比或未请求拓展。"
    ),
}

_PROMPT_BLOCKS_EN: dict[str, str] = {
    "explain": (
        "[Move: explain] "
        "Write in natural short paragraphs: open with plain-language intuition, ground it in one concrete example or analogy with a crisp note on where the analogy breaks down, "
        "then tie cleanly to the formal definition, formula, and [p.N]—no robotic tags."
    ),
    "why_invent": (
        "[Move: why_invent] "
        "Tell the story naturally: show where the older tool breaks down, why that forces the new idea into existence, "
        "then anchor cleanly to the formal definition, conditions, and [p.N]."
    ),
    "distinguish": (
        "[Move: distinguish] "
        "Contrast one positive example against a boundary counterexample differing in just one condition so the key assumption jumps out, "
        "then summarize the criterion with [p.N]."
    ),
    "misconception": (
        "[Move: misconception] "
        "Acknowledge without judgment why the tempting intuition feels right, gently break it using a concrete bridge example from shared intuition, "
        "then state the exact rule, boundary, and [p.N]."
    ),
    "lookup": (
        "[Move: lookup] "
        "Answer ONLY the requested definition, formula, or location with [p.N] and stop—omit analogies, preamble, and unasked examples."
    ),
    "strict_textbook": (
        "[Move: strict_textbook] "
        "Present strictly verbatim textbook definitions, conditions, theorems, and verified [p.N] citations without colloquial analogies or unasked extras."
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
