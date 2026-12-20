"""Model-tier, intent, and anti-abuse gating for inline teaching microcards.

Controls on-demand Learn-About-style inline microcards (`misconception`,
`stop_think`, `quick_check`) without reintroducing bureaucratic prompt
templates, bloating KV-Cache Zone A, or polluting plain Q&A / smalltalk /
direct-escape / local 7B-14B turns.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Literal

from deeptutor.core.context import UnifiedContext
from deeptutor.services.cognition.response_scope import (
    declines_quiz,
    has_explicit_quick_check_request,
    reply_scope,
    turn_reply_scope,
)
from deeptutor.services.llm.model_tier import (
    TIER_FRONTIER,
    TIER_LOCAL,
    ModelTier,
    resolve_model_tier,
)
from deeptutor.visualizers.inline_gating import is_pure_text_lookup_query
from deeptutor.visualizers.protocol import VISUALIZE_MODE_KEY

MicrocardKind = Literal["misconception", "stop_think", "quick_check"]

MICROCARD_CAPABILITIES: frozenset[str] = frozenset(
    {
        "",
        "chat",
        "immersive_reading",
        "mastery_path",
        "deep_solve",
    }
)

_DIRECT_ESCAPE_RE = re.compile(
    r"(?:别绕弯子|不要绕弯|别废话.{0,12}(?:答案|结论|结果|步骤)|"
    r"直接给(?:我)?(?:个|一个)?(?:完整)?(?:答案|解|结论|步骤|结果)|"
    r"直接告诉(?:我)?|直接说(?:答案|结论)|先直接说结论|快点给答案|急着交|马上考试|明天就考|两小时后考试|"
    r"不用引导|不要追问|别卖关子|直接出结果|"
    r"\b(?:just\s+give\s+me\s+(?:the\s+)?(?:direct\s+)?(?:answer|solution|result)|"
    r"skip\s+(?:the\s+)?(?:hints?|socratic|questions?)|"
    r"don['’]?t\s+quiz\s+me|no\s+(?:hints?|quiz|cards?)|"
    r"exam\s+(?:is\s+)?in\s+\w+\s+(?:hours?|minutes?)|straight\s+to\s+the\s+(?:answer|solution))\b)",
    re.IGNORECASE,
)

_CARD_OPT_OUT_RE = re.compile(
    r"(?:不要(?:发|给|出|加|用)?(?:微?卡片|小测|翻面卡|对照卡|测验卡)|"
    r"别(?:发|给|出|加|用)?(?:微?卡片|小测|翻面卡|对照卡)|"
    r"纯文字|只用(?:文字|一句话|两句话|三句话|几句话)|"
    r"用?(?:一句话|两句话|三句话)(?:就行|概括|总结|回答|说明|说说|介绍|讲讲)|"
    r"\b(?:plain\s+)?text\s+only\b|\bno\s+(?:micro)?cards?\b)",
    re.IGNORECASE,
)

_SMALLTALK_TOKEN = (
    r"(?:你好|您好|嗨|哈喽|早安|早上好|中午好|下午好|晚上好|晚安|谢谢|多谢|感谢|辛苦了|"
    r"好的|好哒|收到|明白|明白了|懂了|知道了|没问题|ok|okay|哈哈+|嘿嘿|嗯嗯|哦哦|再见|拜拜|"
    r"今天天气怎么样|讲个笑话|陪我聊聊天|聊聊日常|你叫什么名字|你是谁|"
    r"hi|hello|hey|good\s+(?:morning|afternoon|evening|night)|thanks?|thank\s+you|"
    r"继续|接着讲|继续讲|continue|go\s+on|keep\s+going|got\s+it|sure|cool|nice|lol|haha+|bye|goodbye|how\s+are\s+you|tell\s+me\s+a\s+joke)"
    r"[呀啊哦呢哈啦嘛吧]*"
)

_SMALLTALK_RE = re.compile(
    rf"^{_SMALLTALK_TOKEN}(?:[\s!！?？。.,，~～]+{_SMALLTALK_TOKEN})*[\s!！?？。.,，~～]*$",
    re.IGNORECASE,
)

_MISCONCEPTION_CUE_RE = re.compile(
    r"(?:为什么.{0,24}(?:不能用|不对|不成立|不是|还是|反而|不一样|错在哪|会错)|"
    r"(?:是不是|难道不是).{0,24}(?:就一定|总是|等价|说明)|"
    r"(?:一直搞混|分不清|容易混|误区|误解|陷阱|反例|尖点|不可导|假阳性|基率|"
    r"混为一谈|越算越|哪一步|拐弯了|错了)|"
    r"\b(?:misconception|keep\s+mixing\s+up|confus(?:e|ed|ing)|why\s+(?:can['’]?t|doesn['’]?t|isn['’]?t|is\s+it\s+not)|"
    r"counterexample|pitfall|trap|fallacy|where\s+did\s+i\s+slip)\b)",
    re.IGNORECASE,
)

_PERSONA_HEADING_RE = re.compile(r"^###\s+persona:\s*([^\r\n]+?)\s*$", re.IGNORECASE | re.MULTILINE)


_PLAIN_SHORT_FACT_RE = re.compile(
    r"^(?:.{0,12}(?:哪一年|几几年|首都是|作者是谁|是什么朝代|哪个朝代|哪位(?:诗人|作家|作者)|全称是什么|英文怎么说|中文怎么说|怎么读|怎么拼)|"
    r"(?:who\s+wrote|what\s+year\s+was|capital\s+of|what\s+does\s+\w+\s+stand\s+for|how\s+do\s+you\s+spell)\b)",
    re.IGNORECASE,
)

_LUCERN_CARD_FENCE_RE = re.compile(
    r"```lucern-card[ \t]*\r?\n([\s\S]*?)\r?\n?```",
    re.IGNORECASE,
)

_LATEX_FBR_COMMANDS: frozenset[str] = frozenset(
    {
        "frac",
        "forall",
        "flat",
        "fbox",
        "frown",
        "beta",
        "begin",
        "binom",
        "bar",
        "big",
        "bigg",
        "bigl",
        "bigr",
        "Big",
        "Bigg",
        "bigcup",
        "bigcap",
        "bigoplus",
        "bigotimes",
        "bigvee",
        "bigwedge",
        "bigsqcup",
        "bigodot",
        "biguplus",
        "boxed",
        "bold",
        "boldsymbol",
        "bmatrix",
        "bot",
        "bullet",
        "bmod",
        "right",
        "rightarrow",
        "Rightarrow",
        "rightharpoonup",
        "rightharpoondown",
        "rightleftharpoons",
        "rho",
        "rangle",
        "rbrace",
        "rbrack",
        "rceil",
        "rfloor",
        "rvert",
        "rVert",
        "rm",
        "mathrm",
    }
)

_LATEX_NT_COMMANDS: frozenset[str] = frozenset(
    {
        "text",
        "textbf",
        "textit",
        "textrm",
        "texttt",
        "textsf",
        "textnormal",
        "textstyle",
        "therefore",
        "thickapprox",
        "thinspace",
        "times",
        "theta",
        "tau",
        "tan",
        "tanh",
        "tfrac",
        "tilde",
        "triangle",
        "top",
        "to",
        "neq",
        "nabla",
        "neg",
        "notin",
        "not",
        "nless",
        "ngtr",
        "nleq",
        "ngeq",
        "nrightarrow",
        "newline",
        "noindent",
        "normalsize",
        "nu",
        "ni",
        "natural",
    }
)

_MANGLED_CONTROL_LATEX_REPAIRS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\x0c(rac|orall|lat|box|rown)\b"), r"\\f\1"),
    (
        re.compile(
            r"\x08(eta|egin|inom|ar|ig(?:g|l|r|cup|cap|oplus|otimes|vee|wedge|sqcup|odot|uplus)?|"
            r"oxed|old(?:symbol)?|matrix|ot|ullet|mod)\b"
        ),
        r"\\b\1",
    ),
    (
        re.compile(
            r"\r(ight(?:arrow|harpoonup|harpoondown|leftharpoons)?|ho|angle|brace|brack|ceil|floor|vert|Vert|m|athrm)\b"
        ),
        r"\\r\1",
    ),
)


@dataclass(frozen=True, slots=True)
class MicrocardGateDecision:
    """Resolved per-turn decision on whether to offer optional teaching microcards."""

    enabled: bool
    tier: ModelTier
    reason: str
    suggested_kind: MicrocardKind | None = None
    quiz_only: bool = False

    def to_metadata(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "tier": self.tier,
            "reason": self.reason,
            "suggested_kind": self.suggested_kind,
        }


def is_direct_escape_request(text: str) -> bool:
    """Return True when the learner explicitly wants a direct answer without stops/cards."""
    cleaned = str(text or "").strip()
    return bool(cleaned and _DIRECT_ESCAPE_RE.search(cleaned))


def is_smalltalk_or_plain_fact(text: str) -> bool:
    """Return True for casual chitchat, acknowledgments, or one-line factual lookups."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return True
    if _SMALLTALK_RE.match(cleaned):
        return True
    if _PLAIN_SHORT_FACT_RE.match(cleaned):
        return True
    return False


def _resolve_tier(
    context: UnifiedContext,
    *,
    binding: str = "",
    model: str = "",
    base_url: str | None = None,
) -> ModelTier:
    meta = context.metadata if isinstance(context.metadata, dict) else {}
    explicit_tier = str(meta.get("_model_tier") or "").strip().lower()
    if explicit_tier in {"frontier", "mid", "local_7b_14b"}:
        return explicit_tier  # type: ignore[return-value]

    eff_binding = str(binding or "").strip()
    eff_model = str(model or "").strip()
    eff_base_url = base_url
    if not eff_model:
        try:
            from deeptutor.services.llm.config import get_llm_config

            cfg = get_llm_config()
            eff_binding = eff_binding or str(getattr(cfg, "binding", "") or "")
            eff_model = str(getattr(cfg, "model", "") or "")
            if eff_base_url is None:
                eff_base_url = getattr(cfg, "base_url", None)
        except Exception:
            return TIER_FRONTIER

    if not eff_model and not eff_binding:
        return TIER_FRONTIER

    profile = resolve_model_tier(
        eff_binding or "openai",
        eff_model,
        base_url=eff_base_url,
        metadata=meta,
    )
    return profile.tier


def resolve_microcards_gate(
    context: UnifiedContext,
    *,
    binding: str = "",
    model: str = "",
    base_url: str | None = None,
) -> MicrocardGateDecision:
    """Decide whether optional inline teaching microcards may be offered on this turn."""
    meta = context.metadata if isinstance(context.metadata, dict) else {}
    tier = _resolve_tier(
        context,
        binding=binding,
        model=model,
        base_url=base_url,
    )

    if meta.get("microcards_disabled") or meta.get("companion_strip_tools"):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_by_config")
    if meta.get("companion_mode") == "companion_life":
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_companion_life")
    if meta.get(VISUALIZE_MODE_KEY):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_visualize_mode")
    if meta.get("partner_id"):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_partner")
    user_text = str(context.user_message or "").strip()
    origin_text = str(meta.get("feynman_origin_question") or "").strip()
    effective_text = f"{origin_text}\n{user_text}".strip() if origin_text else user_text
    explicit_quiz = has_explicit_quick_check_request(effective_text)

    is_strict_textbook = bool(
        meta.get("strict_textbook")
        or str(meta.get("explanation_move") or "").strip() == "strict_textbook"
    )
    is_brief_page_lookup = bool(
        meta.get("is_page_lookup_stage1")
        or context.extension("reading").get("brief_page_answer")
    )
    if is_strict_textbook or (is_brief_page_lookup and not explicit_quiz):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_strict_lookup")
    if meta.get("pedagogy_stage") == "feynman_invite":
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_feynman_invite")

    cap = str(context.active_capability or "").strip().lower()
    if cap not in MICROCARD_CAPABILITIES:
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_capability")

    if tier == TIER_LOCAL:
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_local_tier")

    if not effective_text:
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_empty")
    if _CARD_OPT_OUT_RE.search(user_text) or declines_quiz(user_text):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_user_opt_out")
    if not explicit_quiz and is_direct_escape_request(user_text):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_direct_escape")
    if not explicit_quiz and is_pure_text_lookup_query(effective_text):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_lookup")
    if not explicit_quiz and is_smalltalk_or_plain_fact(effective_text):
        return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_smalltalk_or_fact")

    # v1.4.2 P1-1: Suppress 606-char microcard schema injection during active
    # peer/teacher personas, emotional/affective support, tired farewells, and
    # poetic/curiosity chats (unless the learner explicitly requested a quiz).
    if not explicit_quiz:
        active_persona = str(meta.get("active_persona") or "").strip().lower()
        if not active_persona and context.persona_context:
            m_persona = _PERSONA_HEADING_RE.search(context.persona_context)
            if m_persona:
                active_persona = m_persona.group(1).strip().lower()
        if active_persona in ("peer", "teacher"):
            return MicrocardGateDecision(
                enabled=False,
                tier=tier,
                reason=f"disabled_persona_{active_persona}",
            )

        from deeptutor.services.cognition.pedagogy_policy import (
            detect_affective_state,
            is_tired_farewell,
        )

        if is_tired_farewell(user_text):
            return MicrocardGateDecision(
                enabled=False,
                tier=tier,
                reason="disabled_tired_farewell",
            )
        affective_state = str(meta.get("affective_state") or "").strip()
        if not affective_state or affective_state == "none":
            affective_state = detect_affective_state(effective_text)
        if affective_state == "wonder_or_curiosity":
            return MicrocardGateDecision(
                enabled=False,
                tier=tier,
                reason="disabled_curiosity_chat",
            )
        if affective_state in (
            "shame_or_self_doubt",
            "exam_panic_or_burnout",
            "vulnerable_reassurance",
        ):
            return MicrocardGateDecision(
                enabled=False,
                tier=tier,
                reason="disabled_affective_support",
            )

        from deeptutor.services.cognition.explanation_router import is_plain_talk_request

        if (
            meta.get("plain_talk_mode")
            or meta.get("reply_scope")
            or is_plain_talk_request(user_text)
            or reply_scope(user_text)
        ):
            return MicrocardGateDecision(enabled=False, tier=tier, reason="disabled_low_load")

    suggested: MicrocardKind | None = None
    if explicit_quiz:
        suggested = "quick_check"
    elif _MISCONCEPTION_CUE_RE.search(effective_text):
        suggested = "misconception"

    return MicrocardGateDecision(
        enabled=True,
        tier=tier,
        reason=f"{tier}_on_demand",
        suggested_kind=suggested,
        quiz_only=explicit_quiz
        and (
            meta.get("reply_scope") == "quiz_only"
            or turn_reply_scope(effective_text) == "quiz_only"
        ),
    )


def build_microcards_runtime_hint(
    language: str,
    decision: MicrocardGateDecision,
) -> str:
    """Build a compact runtime snapshot hint for optional microcards (Zone B/C, never Zone A)."""
    if not decision.enabled:
        return ""
    zh = str(language or "en").lower().startswith("zh")
    if zh:
        if decision.suggested_kind == "quick_check":
            instruction = (
                "只输出 1 张 `quick_check` 题卡，直接从代码围栏开始。题卡前后都不写正文，题目所需条件写进题干。"
                if decision.quiz_only
                else "输出 1 张 `quick_check` 题卡。只有学习者还要求讲解时，才在题卡前给出相应的讲解。"
            )
            return (
                f"{instruction}\n"
                "- 必须使用一个 ` ```lucern-card ` 严格 JSON 代码块，含 2–4 个选项。核实题目有且只有一个正确选项，"
                "为各项写出具体反馈。别在标题或正文中写「答案：/解析：」，判断与解释只放在 `correct` 和 `feedback` 中。\n"
                "- JSON 字符串内 LaTeX 反斜杠双写（如 `$\\\\frac{1}{2}$`），百分号在公式内写 `\\\\%`：\n"
                '  `{"type":"quick_check","title":"可选短标题","question":"题干","options":[{"id":"A","label":"选项","correct":false,"feedback":"针对该干扰项的定制纠偏"},{"id":"B","label":"选项","correct":true,"feedback":"简洁确认"}]}`'
            )
        if decision.suggested_kind == "misconception":
            cue = "仅当确实存在两种易混的解释且正文尚未对照时，才考虑 1 张 `misconception` 卡。"
        else:
            cue = "默认只用短段。解释、核对、追问已解决时就停，不重复正文，也不要自动出题。"
        return (
            "可选对话微卡片（极克制、绝非每轮必出；单轮至多 1 张，严禁破坏真人老师自然口语声线）：\n"
            f"- {cue}\n"
            "- 仅在真正比纯文字更有教学价值时，在自然段之间插入 1 个 ` ```lucern-card ` 严格 JSON 代码块（JSON 字符串内 LaTeX 反斜杠双写，如 `$\\\\frac{1}{2}$`，百分号在公式内写 `\\\\%`）：\n"
            '  1) 常见误区对照：`{"type":"misconception","title":"可选短标题","trap":"直觉陷阱","truth":"严谨结论","example":"可选最小反例"}`\n'
            '  2) 停顿想一想翻面卡：`{"type":"stop_think","title":"可选短标题","prompt":"思考题","hint":"可选提示","reveal":"点击揭晓的解析"}`\n'
            '  3) 随堂验真小测（2–4选）：`{"type":"quick_check","title":"可选短标题","question":"题干","options":[{"id":"A","label":"选项","correct":false,"feedback":"针对该干扰项的定制纠偏"},{"id":"B","label":"选项","correct":true,"feedback":"简洁确认"}]}`'
        )

    if decision.suggested_kind == "quick_check":
        instruction = (
            "Return only one `quick_check` card. Start with the code fence. No prose before or after. "
            "Put all necessary information in the stem."
            if decision.quiz_only
            else "You MUST append 1 interactive `quick_check` card. Start with the card unless the learner "
            "also asked for an explanation. Only in that case, explain first."
        )
        return (
            f"{instruction}\n"
            "- Write strict JSON inside one ` ```lucern-card ` fenced block. Verify there is exactly one correct "
            "choice among 2–4 options. Give each distractor specific feedback. Do not reveal 'Answer:' or "
            "'Explanation:' in the title or prose. Use only `correct` and `feedback` for solutions.\n"
            "- Double-escape LaTeX backslashes in JSON strings (e.g. `$\\\\frac{1}{2}$`) and write `\\\\%` inside math:\n"
            '  `{"type":"quick_check","title":"optional","question":"stem","options":[{"id":"A","label":"choice","correct":false,"feedback":"targeted distractor correction"},{"id":"B","label":"choice","correct":true,"feedback":"brief confirmation"}]}`'
        )
    if decision.suggested_kind == "misconception":
        cue = "This turn looks like a classic conceptual misconception; if a crisp side-by-side contrast helps, one optional `misconception` card fits well."
    else:
        cue = "Plain short conversational paragraphs remain the default—never force a card."
    return (
        "Optional inline microcards (strictly on-demand, NEVER mandatory; at most 1 per reply; preserve natural human-tutor voice):\n"
        f"- {cue}\n"
        "- Only when clearly better than plain prose, place one strict JSON ` ```lucern-card ` fenced block between paragraphs (double-escape LaTeX backslashes in JSON strings, e.g. `$\\\\frac{1}{2}$`, and write `\\\\%` inside math):\n"
        '  1) Common misconception: `{"type":"misconception","title":"optional","trap":"intuitive trap","truth":"rigorous takeaway","example":"optional minimal counterexample"}`\n'
        '  2) Stop & think flip card: `{"type":"stop_think","title":"optional","prompt":"question","hint":"optional","reveal":"hidden explanation"}`\n'
        '  3) Quick check (2-4 options): `{"type":"quick_check","title":"optional","question":"stem","options":[{"id":"A","label":"choice","correct":false,"feedback":"targeted distractor correction"},{"id":"B","label":"choice","correct":true,"feedback":"brief confirmation"}]}`'
    )


def _restore_mangled_latex_escapes(value: str) -> str:
    out = value
    for pattern, repl in _MANGLED_CONTROL_LATEX_REPAIRS:
        out = pattern.sub(repl, out)
    return out


def _repair_json_latex_escapes(raw: str) -> str:
    """Repair single-escaped LaTeX backslashes & trailing commas inside JSON text.

    Tracks inline/display math delimiters inside JSON string literals so single-escaped
    LaTeX commands (e.g. ``\\frac``, ``\\rightarrow``, ``\\boxed``, ``\\textbf``, ``\\neq``,
    ``\\notin``) are preserved without corrupting genuine prose escapes like ``\\nin``
    or ``\\nnotably``.
    """
    out: list[str] = []
    in_string = False
    math_delim: str | None = None
    i = 0
    n = len(raw)
    valid_json_escapes = {'"', "\\", "/", "b", "f", "n", "r", "t", "u"}
    while i < n:
        ch = raw[i]
        if not in_string:
            if ch == '"':
                in_string = True
                math_delim = None
            out.append(ch)
            i += 1
            continue
        if ch == '"':
            in_string = False
            math_delim = None
            out.append(ch)
            i += 1
            continue
        if ch == "$":
            if raw[i : i + 2] == "$$":
                if math_delim == "$$":
                    math_delim = None
                elif math_delim is None:
                    math_delim = "$$"
                out.append("$$")
                i += 2
                continue
            if math_delim == "$":
                math_delim = None
            elif math_delim is None:
                math_delim = "$"
            out.append("$")
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "\\":
                # Already-escaped backslash: preserve literal \\$ without toggling math mode
                if i + 2 < n and raw[i + 2] == "$":
                    out.append("\\\\$")
                    i += 3
                    continue
                # Check for \\( \\) \\[ \\] math delimiters
                if i + 2 < n and raw[i + 2] in "()[]":
                    bracket = raw[i + 2]
                    if bracket == "(" and math_delim is None:
                        math_delim = "\\("
                    elif bracket == ")" and math_delim == "\\(":
                        math_delim = None
                    elif bracket == "[" and math_delim is None:
                        math_delim = "\\["
                    elif bracket == "]" and math_delim == "\\[":
                        math_delim = None
                out.append("\\\\")
                i += 2
                continue
            if nxt in "()[]":
                if nxt == "(" and math_delim is None:
                    math_delim = "\\("
                elif nxt == ")" and math_delim == "\\(":
                    math_delim = None
                elif nxt == "[" and math_delim is None:
                    math_delim = "\\["
                elif nxt == "]" and math_delim == "\\[":
                    math_delim = None
                out.append("\\\\")
                out.append(nxt)
                i += 2
                continue
            if nxt == "u":
                hex_part = raw[i + 2 : i + 6]
                if len(hex_part) == 4 and all(c in "0123456789abcdefABCDEF" for c in hex_part):
                    out.append(raw[i : i + 6])
                    i += 6
                    continue
                out.append("\\\\u")
                i += 2
                continue
            if nxt in {"b", "f", "n", "r", "t"}:
                j = i + 2
                while j < n and raw[j].isalpha():
                    j += 1
                cmd = raw[i + 1 : j]
                is_latex = (
                    (nxt in {"b", "f", "r"} and cmd in _LATEX_FBR_COMMANDS)
                    or (math_delim is not None and nxt in {"n", "t"} and cmd in _LATEX_NT_COMMANDS)
                )
                if is_latex:
                    out.append("\\\\")
                    out.append(nxt)
                    i += 2
                    continue
            if nxt in valid_json_escapes:
                out.append(ch)
                out.append(nxt)
                i += 2
                continue
            out.append("\\\\")
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    repaired = "".join(out)
    repaired = re.sub(r",(\s*[}\]])", r"\1", repaired)
    return repaired


def _parse_card_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if not text:
        return None
    parsed: Any = None
    repaired = _repair_json_latex_escapes(text)
    try:
        parsed = json.loads(repaired)
    except Exception:
        try:
            parsed = json.loads(text)
        except Exception:
            return None
    if not isinstance(parsed, dict):
        return None

    def _clean(obj: Any) -> Any:
        if isinstance(obj, str):
            return _restore_mangled_latex_escapes(obj).strip()
        if isinstance(obj, list):
            return [_clean(item) for item in obj]
        if isinstance(obj, dict):
            return {k: _clean(v) for k, v in obj.items()}
        return obj

    cleaned = _clean(parsed)
    raw_card_type = str(cleaned.get("type") or "").strip().lower()
    card_type = {
        "common_misconception": "misconception",
        "stop_and_think": "stop_think",
    }.get(raw_card_type, raw_card_type)
    if card_type == "misconception":
        trap = str(cleaned.get("trap") or cleaned.get("misconception") or "").strip()
        truth = str(cleaned.get("truth") or cleaned.get("correction") or "").strip()
        if not trap or not truth:
            return None
        return {
            "type": "misconception",
            "title": str(cleaned.get("title") or "").strip(),
            "trap": trap,
            "truth": truth,
            "example": str(cleaned.get("example") or "").strip(),
        }
    if card_type == "stop_think":
        prompt = str(cleaned.get("prompt") or cleaned.get("question") or "").strip()
        reveal = str(cleaned.get("reveal") or cleaned.get("answer") or "").strip()
        if not prompt or not reveal:
            return None
        return {
            "type": "stop_think",
            "title": str(cleaned.get("title") or "").strip(),
            "prompt": prompt,
            "hint": str(cleaned.get("hint") or "").strip(),
            "reveal": reveal,
        }
    if card_type == "quick_check":
        question = str(cleaned.get("question") or cleaned.get("prompt") or "").strip()
        raw_opts = cleaned.get("options")
        fallback_correct_id = str(
            cleaned.get("correct_id") or cleaned.get("answer_id") or ""
        ).strip().upper()
        if not question or not isinstance(raw_opts, list):
            return None
        options: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(raw_opts[:4]):
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or item.get("text") or "").strip()
            if not label:
                continue
            raw_opt_id = str(item.get("id") or "").strip()[:8]
            opt_id = raw_opt_id if raw_opt_id and raw_opt_id.upper() not in seen_ids else ""
            if not opt_id:
                for letter_idx in range(idx, 8):
                    candidate_id = chr(ord("A") + letter_idx)
                    if candidate_id not in seen_ids:
                        opt_id = candidate_id
                        break
            seen_ids.add(opt_id.upper())
            options.append(
                {
                    "id": opt_id,
                    "label": label,
                    "correct": bool(item.get("correct"))
                    or (bool(fallback_correct_id) and opt_id.upper() == fallback_correct_id),
                    "feedback": str(item.get("feedback") or item.get("explanation") or "").strip(),
                }
            )
        if len(options) < 2 or not any(o["correct"] for o in options):
            return None
        return {
            "type": "quick_check",
            "title": str(cleaned.get("title") or "").strip(),
            "question": question,
            "options": options,
        }
    return None


def extract_teaching_microcards(markdown: str) -> list[dict[str, Any]]:
    """Extract all valid ``lucern-card`` microcards from assistant markdown."""
    cards: list[dict[str, Any]] = []
    for match in _LUCERN_CARD_FENCE_RE.finditer(str(markdown or "")):
        card = _parse_card_json(match.group(1))
        if card is not None:
            cards.append(card)
    return cards


__all__ = [
    "MICROCARD_CAPABILITIES",
    "MicrocardGateDecision",
    "MicrocardKind",
    "build_microcards_runtime_hint",
    "extract_teaching_microcards",
    "has_explicit_quick_check_request",
    "is_direct_escape_request",
    "is_smalltalk_or_plain_fact",
    "resolve_microcards_gate",
]
