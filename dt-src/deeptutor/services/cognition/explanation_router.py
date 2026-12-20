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

# Pre-compiled deterministic intent patterns split by script (zh / en) so pure
# ASCII inputs never scan Chinese alternations and pure CJK inputs never scan
# English alternations, guaranteeing <1ms worst-case SLA even on 40k-char probes.
_ASCII_ALPHA_RE = re.compile(r"[a-z]", re.ASCII)

_MISCONCEPTION_ZH_RE = re.compile(
    r"(?:"
    r"错在哪|哪里错|错在哪里|为什么错|为什么不能|为什么不对|为什么不行|"
    r"常见误区|误区|总以为|容易混|难道不是|岂不是|不是应该|不就是|"
    r"一定成立吗|总是成立|是不是总是|是不是一定"
    r")",
    re.ASCII,
)
_MISCONCEPTION_EN_RE = re.compile(
    r"(?:"
    r"\bmisconception\b|\bcommon\s+mistake\b|\bfallac(?:y|ies)\b|\bpitfall\b|"
    r"\bwhere\s+did\s+i\s+go\s+wrong\b|\bwhy\s+(?:is|are)\s+[^.!?\n]{1,40}\bwrong\b|"
    r"\bwhy\s+can['’]?t\b|\bwhy\s+doesn['’]?t\b|\bwhy\s+not\s+just\b|"
    r"\balways\s+hold\b|\bconfus(?:ed|ing)\s+about\b"
    r")",
    re.ASCII,
)

_WHY_INVENT_ZH_RE = re.compile(
    r"(?:"
    r"为什么[^，。？！?!\n]{0,16}(?:发明|引入|定义|构造|提出|设计|学这?个?|建立|需要)|"
    r"干嘛要|动机是什么|有什么动机|怎么想出来的|怎么来的|由来是什么|"
    r"有什么意义|意义是什么|为什么会有"
    r")",
    re.ASCII,
)
_WHY_INVENT_EN_RE = re.compile(
    r"(?:"
    r"\bwhy\s+(?:[^.!?\s]+\s+){0,7}(?:invent(?:ed)?|introduce(?:d)?|define(?:d)?|propose(?:d)?|need(?:ed)?|construct(?:ed)?|create(?:d)?|formulate(?:d)?|design(?:ed)?)\b|"
    r"\bmotivation\b|\borigin\s+of\b|\bwhat\s+is\s+the\s+point\s+of\b|"
    r"\bwhere\s+does\s+[^.!?\n]{1,40}\bcome\s+from\b"
    r")",
    re.ASCII,
)

_DISTINGUISH_ZH_RE = re.compile(
    r"(?:"
    r"区别|有什么不同|有何不同|对比|比较|异同|联系与区别|辨析|"
    r"怎么区分|如何区分|差异|差在哪|差在哪里|反例|正反例"
    r")",
    re.ASCII,
)
_DISTINGUISH_EN_RE = re.compile(
    r"(?:"
    r"\bdifference\s+between\b|\bdistinguish\b|\bcompare\b|\bcontrast\b|"
    r"\bversus\b|\bvs\.?\b|\bcounterexample\b|"
    r"\bhow\s+(?:does|do|is|are)\s+[^.!?\n]{1,40}\bdiffer\b"
    r")",
    re.ASCII,
)

_LOOKUP_ZH_RE = re.compile(
    r"(?:"
    r"第\s*\d+\s*页|第几页|哪一页|在哪[里儿页]|目录|章节号|哪一[章节]|"
    r"原文怎么写|原文定义|只查定义|仅查定义|只找位置"
    r")",
    re.ASCII,
)
_LOOKUP_EN_RE = re.compile(
    r"(?:"
    r"\bwhat\s+page\b|\bwhich\s+page\b|\bwhich\s+section\b|\bpage\s+\d+\b|"
    r"\btable\s+of\s+contents\b|\bexact\s+quote\b|\bverbatim\b|"
    r"\bjust\s+the\s+definition\b|\bwhere\s+is\s+[^.!?\n]{1,40}\bdefined\b"
    r")",
    re.ASCII,
)

_DEEP_EXPLAIN_OVERRIDE_ZH_RE = re.compile(
    r"(?:"
    r"直观|通俗|原理|机制|为什么|大白话|讲人话|说人话|类比|怎么理解|如何理解|"
    r"干嘛的|干嘛用的|干什么用|干啥的|干啥用的|零基础|零高数|越看越懵|"
    r"什么意思|啥意思|什么含义|含义是什么|讲什么|怎么算|如何计算|怎么求|如何求"
    r")",
    re.ASCII,
)
_DEEP_EXPLAIN_OVERRIDE_EN_RE = re.compile(
    r"(?:"
    r"\bexplain(?:s|ed|ing)?\b|\bintuiti(?:on|ve)\b|\bwhy\b|\banalogy\b|\bplain\b|"
    r"\bmeaning\s+of\b|\bwhat\s+(?:does|do)\s+[^.!?\n]{1,40}\bmean\b|"
    r"\bhow\s+to\s+(?:compute|calculate|solve|understand|apply|use|derive|prove)\b"
    r")",
    re.ASCII,
)

_PLAIN_TALK_ZH_FAST_CUES: tuple[str, ...] = (
    "人话",
    "白话",
    "通俗",
    "零基础",
    "零高数",
    "零数学",
    "小白",
    "干嘛",
    "干什么",
    "干啥",
    "别",
    "不要",
    "不用公式",
    "看不懂",
    "能听懂",
    "能看懂",
    "讲给",
    "说给",
    "小学",
    "年级",
    "太抽象",
    "太复杂",
    "简单点",
    "越看越",
    "懵了",
)
_PLAIN_TALK_EN_FAST_CUES: tuple[str, ...] = (
    "plain",
    "can understand",
    "explain to",
    "simple",
    "eli5",
    "like i",
    "no ",
    "without ",
    "zero ",
)
_PLAIN_TALK_ZH_RE = re.compile(
    r"(?:"
    r"讲人话|说人话|大白话|人话(?:讲|说|解释)|"
    r"(?:能听懂|能看懂)的(?:话|语言|方式|例子)|(?:讲给|说给)(?:小学|初中|高中|中学)生听|"
    r"我(?:是|在读|上|现在读|才上)?(?:小学)?[一二三四五六1-6]年级|"
    r"太抽象了|(?:别|不要)一次(?:性)?(?:塞|讲|说|给)太多|(?:讲|说)简单点|"
    r"通俗(?:地|一点|易懂|讲|说|解释|聊聊)?|"
    r"零基础|零高数|零数学|小白(?:视角|也能听懂)?|"
    r"干嘛的|干嘛用的|干什么用的|干啥的|干啥用的|"
    r"别(?:甩|用|上|堆)(?:公式|积分|符号|术语|黑话)|不要(?:甩|用|上|堆)?(?:公式|积分|符号|术语|黑话)|"
    r"不用公式|别用[^\n。？！?]{0,10}(?:吓我|公式|符号)|"
    r"看不懂(?:百科|定义|教材|公式)|越看越懵|越看越晕|看懵了|听懵了"
    r")",
    re.ASCII,
)
_PLAIN_TALK_EN_RE = re.compile(
    r"(?:"
    r"\b(?:plain\s+(?:english|language|talk)|in\s+(?:plain|simple)\s+(?:english|words|terms|language)|"
    r"(?:child|kid|beginner|(?:high |middle |elementary )?school (?:student|pupil)) can understand|"
    r"explain to (?:a |an )?(?:child|kid|beginner)|eli5|like\s+i['’]?m\s+(?:5|five)|"
    r"no\s+(?:formulas?|equations?|jargon|integrals?|scary)|"
    r"without\s+(?:formulas?|equations?|jargon)|"
    r"zero\s+(?:math|calculus|background))\b"
    r")",
    re.ASCII,
)


def _match_bilingual(
    scan_text: str,
    zh_re: re.Pattern[str],
    en_re: re.Pattern[str],
    *,
    has_non_ascii: bool,
    has_ascii_alpha: bool,
) -> bool:
    if has_non_ascii and zh_re.search(scan_text):
        return True
    if has_ascii_alpha and en_re.search(scan_text):
        return True
    return False


def _has_plain_talk_cue(
    scan_text: str,
    *,
    has_non_ascii: bool | None = None,
    has_ascii_alpha: bool | None = None,
) -> bool:
    if not scan_text:
        return False
    non_ascii = (not scan_text.isascii()) if has_non_ascii is None else has_non_ascii
    if non_ascii and any(tok in scan_text for tok in _PLAIN_TALK_ZH_FAST_CUES):
        if _PLAIN_TALK_ZH_RE.search(scan_text):
            return True
    ascii_alpha = (
        bool(_ASCII_ALPHA_RE.search(scan_text)) if has_ascii_alpha is None else has_ascii_alpha
    )
    if ascii_alpha and any(tok in scan_text for tok in _PLAIN_TALK_EN_FAST_CUES):
        if _PLAIN_TALK_EN_RE.search(scan_text):
            return True
    return False


def is_plain_talk_request(user_text: str) -> bool:
    """Return True when the learner explicitly asks for plain-language / zero-formula intuition."""
    cleaned = str(user_text or "").strip()
    if not cleaned:
        return False
    window = (cleaned[:700] + "\n" + cleaned[-300:]) if len(cleaned) > 1000 else cleaned
    return _has_plain_talk_cue(window.lower())


_PROMPT_BLOCKS_ZH: dict[str, str] = {
    "explain": (
        "[讲解路由: explain] "
        "用自然口语短段讲清：先一句大白话点破直觉，再给一个具体小例子或类比。"
        "类比中先说清比较的量，追问沿用原来的量。若换了量，先分别回答这两种含义。结论依赖的条件别漏掉；"
        "常规学习再自然衔接定义，有教材依据时附 [p.N]。若用户要求大白话或零公式，把正式符号收进 `<details>` 而非强塞正文。"
    ),
    "explain_plain_talk": (
        "[讲解路由: explain] "
        "用 1 个身边画面或小数字说明原因。类比前后沿用同一组量和单位，若换了量先指出区别。说清成立条件，不预设总会成立；"
        "正文绝不强塞正式定义或公式，如需展示统一收进 `<details>` 折叠块；"
        "不可避免的专业词首次出现当场用白话翻译，有教材依据时附 [p.N]。"
    ),
    "why_invent": (
        "[讲解路由: why_invent] "
        "用自然叙事讲清来龙去脉：先看旧方法在哪儿卡住失效，再引出为何不得不引入这个新概念，"
        "最后落回定义和成立条件。引用教材结论时附 [p.N]，与直觉背景区分清楚。"
    ),
    "why_invent_plain_talk": (
        "[讲解路由: why_invent] "
        "极致讲人话：先用身边画面讲清旧方法在哪儿卡住，再用大白话引出为什么要发明这个新概念；"
        "正文绝不强塞严格定义或公式，如需正式写法统一收进 `<details>` 折叠块；"
        "专业词首次出现当场翻译，有据再附 [p.N]。"
    ),
    "distinguish": (
        "[讲解路由: distinguish] "
        "选一个具体例子，只改一个关键条件，说明两个概念各自哪里变了、哪里没变。"
        "用一句话说明怎么分辨。有教材依据时附 [p.N]。"
    ),
    "misconception": (
        "[讲解路由: misconception] "
        "先不带评判地说出为什么那种错觉听起来很诱人，再从学习者认同的直觉出发用一个小例子温和击穿它，"
        "最后说明结论和适用条件。有教材依据时附 [p.N]。"
    ),
    "lookup": (
        "[讲解路由: lookup] "
        "直截了当回答所查定义、公式或位置，有教材依据时附 [p.N]，答完即止，不额外铺垫类比或拓展例题。"
    ),
    "strict_textbook": (
        "[讲解路由: strict_textbook] "
        "严格依据教材原文表述定义、条件、定理与推导并逐一附核实 [p.N]，不加通俗类比或未请求拓展。"
    ),
}

_PROMPT_BLOCKS_EN: dict[str, str] = {
    "explain": (
        "[Move: explain] "
        "Write in natural short paragraphs: lead with plain intuition and one concrete example or analogy. "
        "Keep the same variables across turns. If the learner switches quantities, distinguish both meanings before concluding. "
        "Cite [p.N] when grounded."
    ),
    "explain_plain_talk": (
        "[Move: explain] "
        "Plain-talk mode: lead with one everyday scene or tiny numbers, then explain why it works in plain words. "
        "Keep formal equations out of the main body (fold into <details> if helpful), "
        "translate jargon on first use, and cite [p.N] when grounded."
    ),
    "why_invent": (
        "[Move: why_invent] "
        "Show where the older tool breaks down and why that forces the new idea, "
        "then give the definition and conditions. Cite [p.N] when grounded."
    ),
    "why_invent_plain_talk": (
        "[Move: why_invent] "
        "Plain-talk mode: use one everyday scene to show where the old tool broke down and why the new idea was needed. "
        "Keep formal definitions and math out of the main body (fold into <details>), "
        "translate jargon inline, and cite [p.N] when grounded."
    ),
    "distinguish": (
        "[Move: distinguish] "
        "Use the same example twice, changing one condition. Show what changes and what stays fixed. "
        "Say how to tell them apart. Cite [p.N] when grounded."
    ),
    "misconception": (
        "[Move: misconception] "
        "Validate without judgment why the tempting guess feels right, break it gently with a concrete bridge example, "
        "then state the rule and its limits. Cite [p.N] when grounded."
    ),
    "lookup": (
        "[Move: lookup] "
        "Give the requested definition, formula, or location directly. Cite [p.N] when grounded. Stop there."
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


def _select_prompt_block(
    block_key: str,
    language: str,
    *,
    plain_talk: bool = False,
) -> str:
    zh = str(language or "en").lower().startswith("zh")
    blocks = _PROMPT_BLOCKS_ZH if zh else _PROMPT_BLOCKS_EN
    if plain_talk and block_key in ("explain", "why_invent"):
        return _cap_prompt_block(blocks[f"{block_key}_plain_talk"])
    base = blocks.get(block_key, blocks["explain"])
    if plain_talk and block_key in ("distinguish", "misconception"):
        suffix = (
            "全程守住大白话，专业词首次出现当场翻译，正式公式收进 `<details>` 折叠块。"
            if zh
            else " Keep plain words, translate jargon inline, and fold math into <details>."
        )
        return _cap_prompt_block(base + suffix)
    return _cap_prompt_block(base)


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

    text = str(user_text or "").strip()
    window = (text[:700] + "\n" + text[-300:]) if len(text) > 1000 else text
    scan_text = window.lower()
    has_non_ascii = not scan_text.isascii()
    has_ascii_alpha = bool(_ASCII_ALPHA_RE.search(scan_text))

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
        plain_talk_requested = block_key != "strict_textbook" and _has_plain_talk_cue(
            scan_text,
            has_non_ascii=has_non_ascii,
            has_ascii_alpha=has_ascii_alpha,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return ExplanationRouteDecision(
            move=move,
            explicit_move=normalized_explicit,
            source="explicit",
            preserve_scaffolds_in_grounded_review=preserve,
            prompt_block=_select_prompt_block(
                block_key,
                language,
                plain_talk=plain_talk_requested,
            ),
            elapsed_ms=elapsed_ms,
        )

    if is_page_lookup:
        move = "lookup"
    else:
        if _match_bilingual(
            scan_text,
            _MISCONCEPTION_ZH_RE,
            _MISCONCEPTION_EN_RE,
            has_non_ascii=has_non_ascii,
            has_ascii_alpha=has_ascii_alpha,
        ):
            move = "misconception"
        elif _match_bilingual(
            scan_text,
            _WHY_INVENT_ZH_RE,
            _WHY_INVENT_EN_RE,
            has_non_ascii=has_non_ascii,
            has_ascii_alpha=has_ascii_alpha,
        ):
            move = "why_invent"
        elif _match_bilingual(
            scan_text,
            _DISTINGUISH_ZH_RE,
            _DISTINGUISH_EN_RE,
            has_non_ascii=has_non_ascii,
            has_ascii_alpha=has_ascii_alpha,
        ):
            move = "distinguish"
        elif _match_bilingual(
            scan_text,
            _LOOKUP_ZH_RE,
            _LOOKUP_EN_RE,
            has_non_ascii=has_non_ascii,
            has_ascii_alpha=has_ascii_alpha,
        ) and not _match_bilingual(
            scan_text,
            _DEEP_EXPLAIN_OVERRIDE_ZH_RE,
            _DEEP_EXPLAIN_OVERRIDE_EN_RE,
            has_non_ascii=has_non_ascii,
            has_ascii_alpha=has_ascii_alpha,
        ):
            move = "lookup"
        else:
            move = "explain"

    plain_talk_requested = move != "lookup" and _has_plain_talk_cue(
        scan_text,
        has_non_ascii=has_non_ascii,
        has_ascii_alpha=has_ascii_alpha,
    )
    preserve = move != "lookup"
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return ExplanationRouteDecision(
        move=move,
        explicit_move=None,
        source="heuristic",
        preserve_scaffolds_in_grounded_review=preserve,
        prompt_block=_select_prompt_block(
            move,
            language,
            plain_talk=plain_talk_requested,
        ),
        elapsed_ms=elapsed_ms,
    )


__all__ = [
    "ExplanationMove",
    "ExplanationMoveKind",
    "ExplanationRouteDecision",
    "ExplicitExplanationMove",
    "MAX_EXPLANATION_SNAPSHOT_CHARS",
    "is_plain_talk_request",
    "route_explanation_move",
]
