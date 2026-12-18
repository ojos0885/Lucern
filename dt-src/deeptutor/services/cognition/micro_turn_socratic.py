"""Micro-Turn Socratic Flash Engine & Deterministic Token-Savings Telemetry (Lucern v1.4.0 Boost #7C).

Inspired by lightweight Socratic micro-turn tutoring:
1. **3-Stage State Machine**:
   - ``diagnostic``: Turn-1 single ultra-short probe to locate the learner's exact sticking point.
     NEVER leaks or spoils the final answer.
   - ``nudge``: Strictly ``<= 2`` sentences and ``<= 90`` characters per turn. No spoilers,
     no 800-character essay walls.
   - ``unlock``: Triggered when the learner nails the key step, explicitly asks for help,
     or reaches the anti-frustration nudge cap — delivers a warm, concise breakthrough.
2. **Deterministic ``TokenSavingsSummary``**:
   - Classifies each turn into ``local_zero_token`` | ``cache_hit`` | ``compact_turn``.
   - Produces calm, non-anxious human labels (strictly zero balance warnings, top-up nags,
     or countdown pressure).
"""

from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Literal

from pydantic import BaseModel, Field

MicroTurnStage = Literal["diagnostic", "nudge", "unlock"]
TokenSavingsMode = Literal["local_zero_token", "cache_hit", "compact_turn"]

MAX_MICRO_TURN_SENTENCES = 2
MAX_MICRO_TURN_CHARS = 90
MAX_UNLOCK_CHARS = 220
DEFAULT_MAX_NUDGE_TURNS = 3
DEFAULT_BASELINE_VERBOSE_TOKENS = 860

_HELP_REQUEST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:我不会|实在不会|完全不会|真的不会|还是不会|做不会|做不出来|学不会|"
        r"看不懂|听不懂|搞不懂|想不通|没思路|毫无头绪|卡住了?|求助|"
        r"直接告诉我|直接说答案|给答案|看答案|告诉我答案|放弃|提示答案|讲一下吧)",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*(?:不会|不懂|不知道)[啊呀吧啦呢。！!？?]*\s*$"),
    re.compile(
        r"\b(?:give up|don't know|dont know|no idea|stuck|help me|show (?:me )?(?:the )?answer|tell me the answer|just tell me|reveal)\b",
        re.IGNORECASE,
    ),
)

_SPOILER_LEAD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:正确|最终)?(?:答案|结论|结果)(?:就是|是|为|[:：])\s*(?:[^。！？!?\n.]|\.(?=\d))+[。！？!?.\s]*",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:the\s+)?(?:final\s+|correct\s+)?answer\s*(?:is|=|:)\s*(?:[^.!?\n]|\.(?=\d))+[.!?\s]*",
        re.IGNORECASE,
    ),
)

_EMPTY_MATH_DELIM_RE = re.compile(r"\$\s*\$|\\\(\s*\\\)|\\\[\s*\\\]")
_MEANINGFUL_TEXT_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
_LEADING_PUNCT = " 。.，,！!？?;；:：、-—"
_TRAILING_CLAUSE_PUNCT = " ,;，；、:-—。.!！…"

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?])|(?<=\.)(?=\s|$)")

_CACHEABLE_PREFIX_ZH = (
    "[LUCERN_MICRO_SOCRATIC_V1]\n"
    "ROLE: 温润克制的苏格拉底微回合学习伙伴。\n"
    "RULES: 绝不输出长篇大论；diagnostic 与 nudge 阶段严禁剧透终解，每轮严格不超过2句且不超过90字；"
    "只在 unlock 阶段温润点破核心思路。"
)

_CACHEABLE_PREFIX_EN = (
    "[LUCERN_MICRO_SOCRATIC_V1]\n"
    "ROLE: Calm, concise micro-turn Socratic study partner.\n"
    "RULES: Never emit long essays; during diagnostic and nudge stages never reveal the final answer "
    "and stay strictly within 2 sentences and 90 characters; reveal warmly only in unlock."
)


class TokenSavingsSummary(BaseModel):
    """Calm, non-anxious token efficiency telemetry for UI trust pills."""

    mode: TokenSavingsMode
    cache_hit_ratio: float = Field(ge=0.0, le=1.0)
    estimated_tokens_saved: int = Field(ge=0)
    human_label_zh: str
    human_label_en: str
    detail_zh: str
    detail_en: str


class MicroTurnPromptBundle(BaseModel):
    """Cache-aligned system prompt pieces for micro-turn Socratic mode."""

    stage: MicroTurnStage
    cacheable_system_prefix: str
    stage_directive: str
    full_system_prompt: str
    allow_answer_reveal: bool
    max_sentences: int
    max_chars: int


class MicroTurnStepResult(BaseModel):
    """Deterministic output of one micro-turn Socratic state transition."""

    stage: MicroTurnStage
    next_stage: MicroTurnStage
    turn_index: int = Field(ge=1)
    allow_answer_reveal: bool
    spoiler_redacted: bool = False
    truncated_to_budget: bool = False
    reply: str
    sentence_count: int = Field(ge=0)
    char_count: int = Field(ge=0)
    max_sentences: int = Field(ge=1)
    max_chars: int = Field(ge=1)
    prompt_bundle: MicroTurnPromptBundle
    token_savings: TokenSavingsSummary


def detect_help_request(student_response: str) -> bool:
    """Return True if the learner explicitly asks to be unblocked or shown the answer."""
    text = (student_response or "").strip()
    if not text:
        return False
    return any(pattern.search(text) for pattern in _HELP_REQUEST_PATTERNS)


def matches_key_step(student_response: str, key_step_keywords: Sequence[str] = ()) -> bool:
    """Check whether the learner's reply contains any expected key-step clue."""
    text = (student_response or "").strip().lower()
    if not text or not key_step_keywords:
        return False
    cleaned = [kw.strip().lower() for kw in key_step_keywords if kw and kw.strip()]
    if not cleaned:
        return False
    return any(kw in text for kw in cleaned)


def advance_micro_turn_stage(
    current_stage: MicroTurnStage | None,
    *,
    turn_index: int = 1,
    student_response: str = "",
    key_step_keywords: Sequence[str] = (),
    student_requested_help: bool = False,
    max_nudge_turns: int = DEFAULT_MAX_NUDGE_TURNS,
) -> MicroTurnStage:
    """Deterministic 3-stage state transition: diagnostic -> nudge -> unlock.

    Invariant:
    - Turn 1 (``current_stage is None`` or ``turn_index <= 1`` before any learner reply)
      always lands on ``diagnostic`` so the first turn NEVER spoils the answer.
    """
    safe_turn = max(1, int(turn_index or 1))
    safe_max_nudges = max(1, min(10, int(max_nudge_turns or DEFAULT_MAX_NUDGE_TURNS)))
    response = (student_response or "").strip()

    # Hard Turn-1 no-spoiler invariant: Turn 1 always lands on diagnostic even if
    # the learner opens with "I don't know" or pastes problem text containing keywords.
    if current_stage is None or (safe_turn <= 1 and current_stage == "diagnostic"):
        return "diagnostic"

    if current_stage == "unlock":
        return "unlock"

    explicit_help = bool(student_requested_help) or detect_help_request(response)
    hit_key_step = matches_key_step(response, key_step_keywords)

    if current_stage == "diagnostic":
        if explicit_help or hit_key_step:
            return "unlock"
        return "nudge"

    # current_stage == "nudge"
    # Turn 1 = diagnostic, Turn 2..(1 + max_nudge_turns) = nudge, after that unlock gently
    if explicit_help or hit_key_step or safe_turn > (1 + safe_max_nudges):
        return "unlock"
    return "nudge"


def _split_sentences(text: str) -> list[str]:
    compact = re.sub(r"\s+", " ", (text or "").strip())
    if not compact:
        return []
    raw_parts = _SENTENCE_SPLIT_RE.split(compact)
    parts = [part.strip() for part in raw_parts if part and part.strip()]
    return parts if parts else [compact]


def count_sentences(text: str) -> int:
    return len(_split_sentences(text))


def _trim_to_char_budget(text: str, max_chars: int, *, prefer_question_end: bool) -> str:
    clean = re.sub(r"\s+", " ", text.strip())
    if len(clean) <= max_chars:
        return clean
    if max_chars <= 1:
        return clean[:max_chars]

    # Try trimming at a clean clause boundary first
    slice_budget = max_chars - 1
    candidate = clean[:slice_budget].rstrip(" ,;，；、:-—")
    for sep in ("？", "?", "。", "！", "!", "；", ";", "，", ","):
        pos = candidate.rfind(sep)
        if pos >= max(12, slice_budget // 2):
            candidate = candidate[: pos + 1]
            break

    if prefer_question_end and not candidate.endswith(("？", "?")):
        end_mark = "？" if re.search(r"[\u4e00-\u9fff]", candidate) else "?"
        candidate = candidate.rstrip(_TRAILING_CLAUSE_PUNCT) + end_mark
    elif not candidate.endswith(("。", "？", "！", ".", "?", "!")):
        candidate = candidate[: max_chars - 1].rstrip(_TRAILING_CLAUSE_PUNCT) + "…"

    return candidate[:max_chars]


def _sanitize_inline_snippet(text: str) -> str:
    """Flatten sentence-breaking punctuation inside inline topic/hint snippets."""
    compact = re.sub(r"\s+", " ", (text or "").strip())
    if not compact:
        return ""
    compact = re.sub(r"[。！？!?]+", " ", compact)
    compact = re.sub(r"\.(?=\s|$)", "", compact)
    return re.sub(r"\s+", " ", compact).strip(" ,;，；:：-—")


def _default_fallback_reply(
    stage: MicroTurnStage,
    *,
    topic: str = "",
    reference_answer: str = "",
    key_step_hint: str = "",
    language: str = "zh",
) -> str:
    en = (language or "zh").lower().startswith("en")
    clean_topic = _sanitize_inline_snippet(topic)
    clean_hint = _sanitize_inline_snippet(key_step_hint)
    clean_ref = (reference_answer or "").strip()

    if stage in ("diagnostic", "nudge"):
        ref_pattern = _build_reference_answer_pattern(clean_ref)
        if clean_hint and (
            (ref_pattern is not None and ref_pattern.search(clean_hint))
            or any(p.search(clean_hint) for p in _SPOILER_LEAD_PATTERNS)
        ):
            clean_hint = ""
        if clean_topic and (
            (ref_pattern is not None and ref_pattern.search(clean_topic))
            or any(p.search(clean_topic) for p in _SPOILER_LEAD_PATTERNS)
        ):
            clean_topic = ""

    if stage == "diagnostic":
        if en:
            if clean_topic:
                return _trim_to_char_budget(
                    f"For {clean_topic}, what is the first condition or relation you spot?",
                    MAX_MICRO_TURN_CHARS,
                    prefer_question_end=True,
                )
            return "What is the first condition or relation you notice in this problem?"
        if clean_topic:
            return _trim_to_char_budget(
                f"面对「{clean_topic}」，你第一步最先想到哪个已知条件或公式？",
                MAX_MICRO_TURN_CHARS,
                prefer_question_end=True,
            )
        return "看到这道题时，你第一步最先想到哪个已知条件或关系？"

    if stage == "nudge":
        if en:
            if clean_hint:
                return _trim_to_char_budget(
                    f"Close! Focus on {clean_hint}—what follows next?",
                    MAX_MICRO_TURN_CHARS,
                    prefer_question_end=True,
                )
            return "Good start! Check the key constraint once more—what changes next?"
        if clean_hint:
            return _trim_to_char_budget(
                f"思路很接近了，试着盯住「{clean_hint}」这一步，下一步会推导出什么？",
                MAX_MICRO_TURN_CHARS,
                prefer_question_end=True,
            )
        return "方向很近了！再看一眼关键前提条件，下一步能消掉哪一项？"

    # unlock stage
    if en:
        if clean_ref:
            base = f"Nice work—here is the key step: {clean_ref}."
        elif clean_hint:
            base = f"Key breakthrough: apply {clean_hint} directly to close the argument."
        else:
            base = "Key breakthrough: connect the boundary condition to the target expression to finish cleanly."
        return _trim_to_char_budget(base, MAX_UNLOCK_CHARS, prefer_question_end=False)

    if clean_ref:
        base = f"点破关键一步：核心结论是 {clean_ref}。顺着这一步回看条件，整条推理就贯通了。"
    elif clean_hint:
        base = f"点破关键一步：抓住「{clean_hint}」即可直接收口，整条推理就完全贯通了。"
    else:
        base = "点破关键一步：把题干核心条件代入目标式，就能把最后一步稳稳收口。"
    return _trim_to_char_budget(base, MAX_UNLOCK_CHARS, prefer_question_end=False)


def _strip_outer_math_delimiters(expr: str) -> str:
    text = (expr or "").strip()
    for left, right in (("$$", "$$"), ("$", "$"), (r"\(", r"\)"), (r"\[", r"\]")):
        if len(text) > len(left) + len(right) and text.startswith(left) and text.endswith(right):
            inner = text[len(left) : len(text) - len(right)].strip()
            if inner:
                return inner
    return text


def _build_reference_answer_pattern(reference_answer: str) -> re.Pattern[str] | None:
    """Build a whitespace-flexible spoiler matcher for a reference answer."""
    ref_clean = _strip_outer_math_delimiters(reference_answer)
    if not ref_clean:
        return None
    compact_ref = re.sub(r"\s+", "", ref_clean)
    if not compact_ref:
        return None
    if len(compact_ref) == 1:
        # Guard single-char answers (e.g. "A", "0") only in explicit answer-giving contexts
        return re.compile(
            rf"(?:答案(?:就是|是|为|[:：])?|应该选|应选|选|等于|=|"
            rf"(?:the\s+)?(?:final\s+|correct\s+)?(?:answer|choice|option)\s*(?:is|=|:)?|"
            rf"(?:pick|choose|select)\s+(?:option\s+|choice\s+)?)\s*\$?{re.escape(compact_ref)}\$?(?![A-Za-z0-9_])",
            re.IGNORECASE,
        )
    tokens = re.findall(r"[A-Za-z0-9_]+(?:\.[0-9]+)?|[\u4e00-\u9fff]+|[^\s]", ref_clean)
    if not tokens:
        return None
    body = r"\s*".join(re.escape(tok) for tok in tokens)
    prefix = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", tokens[0]) else ""
    suffix = r"(?![A-Za-z0-9_])" if re.search(r"[A-Za-z0-9_]$", tokens[-1]) else ""
    return re.compile(f"{prefix}{body}{suffix}", re.IGNORECASE)


def enforce_micro_turn_constraints(
    candidate_reply: str,
    *,
    stage: MicroTurnStage,
    reference_answer: str = "",
    topic: str = "",
    key_step_hint: str = "",
    language: str = "zh",
) -> tuple[str, bool, bool]:
    """Enforce no-spoiler and strict length/sentence limits deterministically.

    Returns ``(clean_reply, spoiler_redacted, truncated_to_budget)``.
    """
    text = re.sub(r"\s+", " ", (candidate_reply or "").strip())
    spoiler_redacted = False
    truncated = False

    if not text:
        return (
            _default_fallback_reply(
                stage,
                topic=topic,
                reference_answer=reference_answer,
                key_step_hint=key_step_hint,
                language=language,
            ),
            False,
            False,
        )

    if stage in ("diagnostic", "nudge"):
        # 1. Strip explicit spoiler leads & whitespace-normalized reference answers
        for pattern in _SPOILER_LEAD_PATTERNS:
            if pattern.search(text):
                text = pattern.sub("", text)
                spoiler_redacted = True

        ref_pattern = _build_reference_answer_pattern(reference_answer)
        if ref_pattern is not None and ref_pattern.search(text):
            text = ref_pattern.sub("", text)
            spoiler_redacted = True

        if spoiler_redacted:
            text = _EMPTY_MATH_DELIM_RE.sub("", text)
            text = re.sub(r"\s+", " ", text).lstrip(_LEADING_PUNCT).rstrip(" ,;，；:：-—")

        # Filter out punctuation-only or degenerate fragments after redaction
        meaningful_chars = len(_MEANINGFUL_TEXT_RE.findall(text))
        if not text or meaningful_chars < 4:
            return (
                _default_fallback_reply(
                    stage,
                    topic=topic,
                    reference_answer=reference_answer,
                    key_step_hint=key_step_hint,
                    language=language,
                ),
                spoiler_redacted,
                False,
            )

        # 2. Enforce <= 2 sentences (1 sentence preferred in diagnostic, <= 2 max)
        max_sent = 1 if stage == "diagnostic" else MAX_MICRO_TURN_SENTENCES
        sentences = [
            s.lstrip(_LEADING_PUNCT).strip()
            for s in _split_sentences(text)
            if len(_MEANINGFUL_TEXT_RE.findall(s)) >= 2
        ]
        if not sentences:
            return (
                _default_fallback_reply(
                    stage,
                    topic=topic,
                    reference_answer=reference_answer,
                    key_step_hint=key_step_hint,
                    language=language,
                ),
                spoiler_redacted,
                False,
            )
        if len(sentences) > max_sent:
            if (
                stage == "diagnostic"
                and not sentences[0].endswith(("？", "?"))
                and len(_MEANINGFUL_TEXT_RE.findall(sentences[0])) < 6
            ):
                question_sent = next(
                    (s for s in sentences[1:] if s.endswith(("？", "?"))),
                    sentences[1],
                )
                text = question_sent.strip()
            else:
                text = " ".join(sentences[:max_sent]).strip()
            truncated = True
        else:
            text = " ".join(sentences).strip()

        # 3. Enforce <= 90 chars hard ceiling
        if len(text) > MAX_MICRO_TURN_CHARS:
            text = _trim_to_char_budget(text, MAX_MICRO_TURN_CHARS, prefer_question_end=True)
            truncated = True

        return text, spoiler_redacted, truncated

    # unlock stage: concise warm explanation, never an 800-char wall
    if len(text) > MAX_UNLOCK_CHARS:
        text = _trim_to_char_budget(text, MAX_UNLOCK_CHARS, prefer_question_end=False)
        truncated = True
    return text, spoiler_redacted, truncated


def build_micro_turn_prompt(
    stage: MicroTurnStage,
    *,
    topic: str = "",
    language: str = "zh",
) -> MicroTurnPromptBundle:
    """Build a prefix-cache-friendly system prompt for the given micro-turn stage."""
    en = (language or "zh").lower().startswith("en")
    prefix = _CACHEABLE_PREFIX_EN if en else _CACHEABLE_PREFIX_ZH
    clean_topic = (topic or "").strip()
    topic_tag = f" TOPIC={clean_topic}." if clean_topic else ""

    if stage == "diagnostic":
        directive = (
            f"[STAGE: diagnostic]{topic_tag} Ask exactly 1 ultra-short probe question (<=90 chars) "
            "to locate the learner's sticking point. Do NOT reveal the answer."
            if en
            else f"[STAGE: diagnostic]{topic_tag} 仅提1道极短探底小问（<=90字），摸清薄弱点；严禁剧透答案。"
        )
        max_sent = 1
        max_chars = MAX_MICRO_TURN_CHARS
        allow_reveal = False
    elif stage == "nudge":
        directive = (
            f"[STAGE: nudge]{topic_tag} Reply in <=2 sentences and <=90 chars with a gentle nudge "
            "toward the next step. Do NOT spoil the final answer."
            if en
            else f"[STAGE: nudge]{topic_tag} 严格<=2句且<=90字短追问，轻推下一步；绝不泄题，绝不吐长文。"
        )
        max_sent = MAX_MICRO_TURN_SENTENCES
        max_chars = MAX_MICRO_TURN_CHARS
        allow_reveal = False
    else:
        directive = (
            f"[STAGE: unlock]{topic_tag} Warmly confirm the breakthrough or unblock the learner "
            f"concisely (<= {MAX_UNLOCK_CHARS} chars) with the core takeaway."
            if en
            else f"[STAGE: unlock]{topic_tag} 温润点破核心关键步并给出简明收口（<={MAX_UNLOCK_CHARS}字）。"
        )
        max_sent = 4
        max_chars = MAX_UNLOCK_CHARS
        allow_reveal = True

    return MicroTurnPromptBundle(
        stage=stage,
        cacheable_system_prefix=prefix,
        stage_directive=directive,
        full_system_prompt=f"{prefix}\n{directive}",
        allow_answer_reveal=allow_reveal,
        max_sentences=max_sent,
        max_chars=max_chars,
    )


def compute_token_savings_summary(
    *,
    mode: TokenSavingsMode | None = None,
    total_prompt_tokens: int = 0,
    cached_prompt_tokens: int = 0,
    completion_tokens: int = 0,
    baseline_tokens: int = DEFAULT_BASELINE_VERBOSE_TOKENS,
    local_engine_name: str = "SymPy",
) -> TokenSavingsSummary:
    """Compute a deterministic, zero-anxiety ``TokenSavingsSummary``."""
    safe_prompt = max(0, int(total_prompt_tokens or 0))
    safe_cached = max(0, min(safe_prompt, int(cached_prompt_tokens or 0)))
    safe_completion = max(0, int(completion_tokens or 0))
    safe_baseline = max(0, int(baseline_tokens or 0))
    raw_engine = (local_engine_name or "").strip()

    billable_tokens = max(0, safe_prompt - safe_cached) + safe_completion
    ratio = round(safe_cached / safe_prompt, 4) if safe_prompt > 0 else 0.0

    resolved_mode: TokenSavingsMode
    if mode is not None:
        resolved_mode = mode
    elif billable_tokens == 0 and safe_prompt == 0 and safe_completion == 0:
        resolved_mode = "local_zero_token"
    elif safe_cached > 0 and ratio >= 0.25:
        resolved_mode = "cache_hit"
    else:
        resolved_mode = "compact_turn"

    if resolved_mode == "local_zero_token":
        saved = max(0, safe_baseline)
        if not raw_engine or raw_engine == "本地引擎" or raw_engine.lower() == "local engine":
            label_zh = "本地引擎零消耗"
            label_en = "Local Engine · Zero tokens"
            detail_zh = "本轮由本地确定性引擎直接完成，未消耗任何云端模型 Token。"
            detail_en = "Handled directly by the local deterministic engine with zero cloud LLM tokens."
        else:
            zh_prefix = "" if raw_engine.startswith("本地") else "本地 "
            en_prefix = "" if raw_engine.lower().startswith("local ") else "Local "
            label_zh = f"{zh_prefix}{raw_engine} 零消耗"
            label_en = f"{en_prefix}{raw_engine} · Zero tokens"
            detail_zh = f"本轮由{zh_prefix}{raw_engine} 确定性引擎直接完成，未消耗任何云端模型 Token。"
            detail_en = (
                f"Handled directly by the {en_prefix.lower()}{raw_engine} deterministic engine "
                f"with zero cloud LLM tokens."
            )
        return TokenSavingsSummary(
            mode="local_zero_token",
            cache_hit_ratio=1.0,
            estimated_tokens_saved=saved,
            human_label_zh=label_zh,
            human_label_en=label_en,
            detail_zh=detail_zh,
            detail_en=detail_en,
        )

    if resolved_mode == "cache_hit":
        effective_baseline = max(safe_baseline, safe_prompt + safe_completion)
        saved = max(safe_cached, effective_baseline - billable_tokens)
        pct = int(round(ratio * 100)) if ratio > 0 else (
            int(round((saved / effective_baseline) * 100)) if effective_baseline > 0 else 0
        )
        pct = max(1, min(99, pct))
        return TokenSavingsSummary(
            mode="cache_hit",
            cache_hit_ratio=ratio,
            estimated_tokens_saved=max(0, saved),
            human_label_zh=f"前缀缓存命中 · 本轮省约 {pct}% Token",
            human_label_en=f"Prefix cache hit · ~{pct}% tokens saved",
            detail_zh=(
                f"稳定系统前缀已复用（缓存命中 {pct}%），叠加微回合短回复，本轮约节省 {max(0, saved)} Token。"
            ),
            detail_en=(
                f"Stable prompt prefix reused ({pct}% cache hit) with concise turns, saving ~{max(0, saved)} tokens."
            ),
        )

    # compact_turn
    actual_total = safe_prompt + safe_completion
    saved = max(0, safe_baseline - actual_total) if safe_baseline > 0 else 0
    pct = int(round((saved / safe_baseline) * 100)) if safe_baseline > 0 and saved > 0 else 0
    pct = max(0, min(99, pct))
    label_zh = f"微回合精简 · 本轮省约 {pct}% Token" if pct > 0 else "微回合轻量化对话"
    label_en = f"Compact turn · ~{pct}% tokens saved" if pct > 0 else "Compact micro-turn"
    return TokenSavingsSummary(
        mode="compact_turn",
        cache_hit_ratio=ratio,
        estimated_tokens_saved=saved,
        human_label_zh=label_zh,
        human_label_en=label_en,
        detail_zh=(
            f"本轮采用微回合短追问结构，相比长篇讲义约节省 {saved} Token。"
            if saved > 0
            else "本轮采用微回合短追问结构，保持简洁专注的引导节奏。"
        ),
        detail_en=(
            f"Concise micro-turn structure saved roughly {saved} tokens compared with a long-form turn."
            if saved > 0
            else "Concise micro-turn structure keeps each prompt focused and lightweight."
        ),
    )


def run_micro_turn_step(
    *,
    current_stage: MicroTurnStage | None = None,
    turn_index: int = 1,
    topic: str = "",
    student_response: str = "",
    reference_answer: str = "",
    key_step_hint: str = "",
    key_step_keywords: Sequence[str] = (),
    student_requested_help: bool = False,
    candidate_reply: str | None = None,
    max_nudge_turns: int = DEFAULT_MAX_NUDGE_TURNS,
    language: str = "zh",
    local_zero_token: bool = True,
    total_prompt_tokens: int = 0,
    cached_prompt_tokens: int = 0,
    completion_tokens: int = 0,
    local_engine_name: str = "SymPy",
) -> MicroTurnStepResult:
    """Execute one deterministic micro-turn Socratic step and compute token savings."""
    stage = advance_micro_turn_stage(
        current_stage,
        turn_index=turn_index,
        student_response=student_response,
        key_step_keywords=key_step_keywords,
        student_requested_help=student_requested_help,
        max_nudge_turns=max_nudge_turns,
    )
    prompt_bundle = build_micro_turn_prompt(stage, topic=topic, language=language)
    reply, spoiler_redacted, truncated = enforce_micro_turn_constraints(
        candidate_reply or "",
        stage=stage,
        reference_answer=reference_answer,
        topic=topic,
        key_step_hint=key_step_hint,
        language=language,
    )
    safe_turn = max(1, int(turn_index or 1))
    safe_max_nudges = max(1, min(10, int(max_nudge_turns or DEFAULT_MAX_NUDGE_TURNS)))
    if stage == "diagnostic":
        next_stage: MicroTurnStage = "nudge"
    elif stage == "unlock":
        next_stage = "unlock"
    else:
        next_stage = "unlock" if safe_turn >= (1 + safe_max_nudges) else "nudge"

    if local_zero_token and total_prompt_tokens == 0 and completion_tokens == 0:
        savings = compute_token_savings_summary(
            mode="local_zero_token",
            local_engine_name=local_engine_name,
        )
    else:
        est_completion = completion_tokens if completion_tokens > 0 else max(12, len(reply))
        savings = compute_token_savings_summary(
            total_prompt_tokens=total_prompt_tokens,
            cached_prompt_tokens=cached_prompt_tokens,
            completion_tokens=est_completion,
            local_engine_name=local_engine_name,
        )

    return MicroTurnStepResult(
        stage=stage,
        next_stage=next_stage,
        turn_index=max(1, int(turn_index or 1)),
        allow_answer_reveal=prompt_bundle.allow_answer_reveal,
        spoiler_redacted=spoiler_redacted,
        truncated_to_budget=truncated,
        reply=reply,
        sentence_count=count_sentences(reply),
        char_count=len(reply),
        max_sentences=prompt_bundle.max_sentences,
        max_chars=prompt_bundle.max_chars,
        prompt_bundle=prompt_bundle,
        token_savings=savings,
    )
