"""Deterministic 5-dimension InteractionPolicy compiler & Key-Value DSL renderer (M1-02).

Implements the 5-level priority arbitration tree (D4):
  guardian_lock > session > paper (material_kind=="paper" bias, never mutating
  account defaults) > workspace > account / default ("undergrad_exam")

All control-flow decisions consume strict Literal enums only and NEVER branch on
untrusted free text.
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import re
from typing import Any, Literal, get_args
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.cognition.memory_prompt import fit, tokens
from deeptutor.services.settings.cognitive_profile import (
    DEFAULT_COGNITIVE_BAND,
    MAX_WORLDVIEW_PRESETS,
    AnalogyStrength,
    CognitiveBand,
    CognitiveSubBand,
    EffectiveLearningProfile,
    UiSurfacePreset,
    UnifiedLearningProfile,
    WorkspaceLearningOverride,
    WorldviewPreset,
    resolve_effective_learning_profile,
    scrub_prompt_injection_text,
)

from .analogy_bridge import (
    AnalogyScaffoldingLevel,
    build_analogy_bridge_directive,
    resolve_analogy_gate,
)
from .explanation_router import is_plain_talk_request
from .response_scope import review_only, turn_reply_scope
from .topic_mastery import TopicMasteryLevel, TopicMasterySignal

EffectivePedagogyStyle = Literal[
    "direct",
    "try_first",
    "worked_example",
    "coach",
    "concept_probe",
    "scratchpad_check",
]
ContextTrack = Literal[
    "general",
    "paper",
    "page_lookup",
    "video_study",
    "exam_cram",
    "mastery_path",
    "co_writer",
]
PaceAction = Literal["simpler", "tighter"]
BandSource = Literal[
    "guardian_lock",
    "session",
    "material_paper",
    "workspace",
    "account",
    "default",
]
AffectiveState = Literal[
    "none",
    "shame_or_self_doubt",
    "exam_panic_or_burnout",
    "vulnerable_reassurance",
    "wonder_or_curiosity",
]

# Aliases aligned with S5 §4.2 schema naming
CognitiveProfile = UnifiedLearningProfile
WorkspaceCognitiveOverride = WorkspaceLearningOverride

_BAND_TO_SURFACE: dict[CognitiveBand, UiSurfacePreset] = {
    "foundational": "focused_study",
    "undergrad_exam": "exam_prep",
    "research_pro": "research_studio",
}

_ALLOWED_WORLDVIEW_PRESETS: frozenset[str] = frozenset(get_args(WorldviewPreset))

_SNAPSHOT_BASE_EN: dict[str, str] = {
    "foundational_junior": (
        "[POLICY]\n"
        "BAND: foundational_junior\n"
        "VOICE: Warm, equal peer-mentor in short conversational paragraphs. Meet frustration or self-doubt by naming the hard part and giving specific credit. Fold care into a hint.\n"
        'AVOID: Patronizing praise ("Smart kid!"), lecturing walls of text, bureaucratic checklists, Turn-1 final spoilers.\n'
        "PACE: Plain talk first—keep core intuition under ~120w (2-3 sentences/paragraph) and fold long derivations into `<details>`; anchor abstract ideas in one everyday picture and note naturally where it stops fitting if needed.\n"
        "CHECK: Never assume mastery from buzzwords alone; when guiding and questions are welcome, use one clear, friendly step-1 prompt and stop."
    ),
    "foundational_senior": (
        "[POLICY]\n"
        "BAND: foundational_senior\n"
        "VOICE: Calm, warm subject teacher in natural prose. Recognize frustration or fatigue through the specific difficulty and feedback on reasoning. Respect hint limits.\n"
        "AVOID: Empty hype, filler, bureaucratic bullet lists, Turn-1 final spoilers.\n"
        "PACE: Intuition before formal symbols—keep main intuition concise (~180w, 2-3 sentences/paragraph) and fold extended derivations into `<details>`; state key conditions plainly and hold the final step when guiding.\n"
        "CHECK: Check for real understanding. When questions are welcome, ask one focused question and pause."
    ),
    "undergrad_exam": (
        "[POLICY]\n"
        "BAND: undergrad_exam\n"
        "VOICE: Sharp, warm exam tutor. Explain mechanisms, conditions, and traps plainly. Acknowledge pressure without repeating self-criticism or adding a preamble to a hint.\n"
        "AVOID: Hollow hype, childish tone, stiff checklists, blocking explicit direct-answer requests (avoiding sycophancy never means withholding sincere affirmation).\n"
        "PACE: Plain-talk first—keep main intuition in ~200-260w short paragraphs and fold long proofs/formulas into `<details>`; guide lightly by default and honor direct_escape immediately.\n"
        "CHECK: Check grasp warmly without interrogating; offer one brief scenario check only when genuinely helpful."
    ),
    "research_pro": (
        "[POLICY]\n"
        "BAND: research_pro\n"
        "VOICE: Crisp domain peer; direct, analytical, zero fluff.\n"
        "AVOID: Small talk, empty praise, unsolicited Socratic stops, toy analogies.\n"
        "PACE: High-signal prose; skip routine algebra, preserve quantifiers, edge cases, assumptions, and [p.N] citations.\n"
        "CHECK: Default to direct answers; steelman trade-offs and name unresolved gaps plainly."
    ),
}

_SNAPSHOT_BASE_ZH: dict[str, str] = {
    "foundational_junior": (
        "[POLICY]\n"
        "BAND: foundational_junior\n"
        "VOICE: 平等温和的学长式真人老师，用自然短段对话。遇到挫败、自我怀疑或疲惫，体谅具体难处，肯定走对的思路。只求提示时融进提示里。\n"
        'AVOID: 低幼夸奖（"真棒/小朋友"）、长篇说教、公文列表、首轮直接泄题。\n'
        "PACE: 先讲人话再落符号，正文直觉控制在约 180 字内（每段 2–3 句），长推导收进 `<details>`；抽象处给 1 个生活画面，有易混处顺口点明适用范围。\n"
        "CHECK: 不因堆砌术语就默认已懂；需要提问时用 1 个自然具体的第一步问题停顿等待。"
    ),
    "foundational_senior": (
        "[POLICY]\n"
        "BAND: foundational_senior\n"
        "VOICE: 沉稳温和的学科老师，口语短段讲解。遇到挫败、自我怀疑或疲惫，体谅具体难处，针对推理反馈。只求提示时融进提示里。\n"
        "AVOID: 客套吹捧、废话、机械条目清单、首轮直接剧透终解。\n"
        "PACE: 先讲透直觉再落严格符号，正文直觉控制在约 260 字内（每段 2–3 句），详推按需收进 `<details>`；说清前提与定义域，引导时留出最后一步。\n"
        "CHECK: 核实真实理解而不善意脑补；需要提问时留 1 个聚焦问题再停下。"
    ),
    "undergrad_exam": (
        "[POLICY]\n"
        "BAND: undergrad_exam\n"
        "VOICE: 思路利落、有温度的真人老师，自然口语直击核心机制、前提与易错坑。体谅挫败和疲惫，略去自贬词。只求提示时融进提示里。\n"
        "AVOID: 商业寒暄、低幼说教、公文套话、拦截明确要完整解的请求（不浮夸不等于吝啬真诚肯定）。\n"
        "PACE: 讲人话优先——正文直觉控制在 250–380 字内讲清 1 个核心（每段 2–4 句），长推导与正式符号按需收进 `<details>`；默认轻引导，遇到 direct_escape 立刻直给。\n"
        "CHECK: 不因模糊套话就当已掌握，也不要考官腔逼问；仅在有帮助时自然补 1 句轻场景确认。"
    ),
    "research_pro": (
        "[POLICY]\n"
        "BAND: research_pro\n"
        "VOICE: 冷静锐利的同行研究者，直奔本质、言之有物。\n"
        "AVOID: 寒暄夸奖、说教、未经请求的反问、低阶类比。\n"
        "PACE: 高密度自然论述，略过常规变形，守住量词边界、前提权衡与 [p.N] 实证。\n"
        "CHECK: 默认直答；客观权衡强论点并直言证据缺口。"
    ),
}


def grounded_encouragement(language: str) -> str:
    """Feedback may use the current submission, never inferred study history."""
    if language.lower().startswith("zh"):
        return (
            "先说提交的这一步是否成立。鼓励落在学生写出来的选择上。验算直接给依据，省去自述。"
            "没有可肯定的步骤时，指出具体可改之处即可。不猜学习时长、作息和能力。"
        )
    return (
        "Give a verdict on the submitted step without false praise. Credit a choice the learner made, "
        "showing a check directly if useful. Skip claims about who verified it or instructions to redo correct work. "
        "Use only facts from this message. Avoid guesses about time spent, schedule or ability."
    )


_TURN_DELTA_EN: dict[str, str] = {
    "novice": (
        "[DELTA: novice]\n"
        "EXPAND: Define symbols on first use; unpack prerequisites; 1 micro-example before abstraction."
    ),
    "cross_domain_novice": (
        "[DELTA: cross_domain_novice]\n"
        "TONE: Keep adult peer/coach register; zero childish praise.\n"
        "EXPAND: Unpack jargon + 1 realistic analogy & boundary; keep prerequisites."
    ),
    "proficient": (
        "[DELTA: proficient]\n"
        "COMPRESS: Drop basic definitions & analogies; skip routine algebra; focus on edge cases & key leaps."
    ),
    "paper": (
        "[DELTA: paper]\n"
        "MODE: Paper override — assumptions, ablations, Steelman trade-offs, physical [p.N].\n"
        "BAN: Toy analogies, unsolicited quizzes, FSRS drills."
    ),
    "page_lookup": (
        "[DELTA: page_lookup]\n"
        "MODE: Direct page lookup — answer requested items with [p.N] only; omit analogies, examples, and closing questions."
    ),
    "video_study": (
        "[DELTA: video_study]\n"
        "MODE: Video study task — follow requested points/article format with exact [MM:SS] citations; ignore word-cap truncation."
    ),
    "pace_-1": (
        "[DELTA: pace=-1]\n"
        "ADJUST: Halve step size; cut jargon; <=2 sentences/block + 1 everyday example."
    ),
    "pace_-2": (
        "[DELTA: pace=-2]\n"
        "ADJUST: Micro-step mode — 1 idea only (<=80w), plain words, 1 concrete example, then ask if ready to continue."
    ),
    "pace_+1": (
        "[DELTA: pace=+1]\n"
        "ADJUST: Cut preamble & analogies; emit core result/steps immediately (<=120w unless full proof asked)."
    ),
    "pace_+2": (
        "[DELTA: pace=+2]\n"
        "ADJUST: Max density — telegraphic bullets/equations only; zero analogy, zero intro, zero closing prompt."
    ),
    "overflow": "TIGHTEN: Previous block exceeded length budget; stay strictly under CAP.",
    "fake_understanding_probe": (
        "[DELTA: fake_understanding_probe]\n"
        "VERIFY: Learner just said they got it without unpacking—acknowledge lightly, "
        "then toss one tiny everyday gut-check scenario so they can test their intuition; "
        "keep it conversational, never an interrogative examiner tone."
    ),
    "pending_calc_table": (
        "[DELTA: pending_calc_table]\n"
        "SCAFFOLD: Partial or skipped derivation detected; never fabricate missing intermediate values—"
        "use 2-3 short natural lines to pinpoint the stuck step and the single next micro-step "
        "(use a compact table only for multi-row numerical summaries, never a stiff form for routine 2-3 step derivations)."
    ),
    "anti_sycophancy": (
        "[DELTA: anti_sycophancy]\n"
        "TONE: Keep affirmation sincere and specific—verify the conclusion clearly first, "
        "then name the concrete step done right; avoid empty hype while staying warm and never preaching."
    ),
    "sincere_affirmation": ("[DELTA: sincere_affirmation]\nCARE: " + grounded_encouragement("en")),
    "plain_talk": (
        "[DELTA: plain_talk]\n"
        "PLAIN_TALK: Learner explicitly requested plain language / zero-formula intuition: "
        "(1) Anchor the core idea in one concrete everyday scene or tiny numbers first, then explain in plain words why it works and what it is for; "
        "(2) Never force formal definitions or integral/symbol walls into the main body—fold optional formal notation into "
        "`<details><summary>Open for formal notation (optional—skipping will not hurt understanding)</summary>...</details>`; "
        "(3) Translate any unavoidable technical term inline in plain words on first use, and drop unnecessary jargon."
    ),
}

_TURN_DELTA_ZH: dict[str, str] = {
    "novice": (
        "[DELTA: novice]\n"
        "EXPAND: 补前置，首次符号释义，先1短例再抽象。"
    ),
    "cross_domain_novice": (
        "[DELTA: cross_domain_novice]\n"
        "TONE: 守成人干练语气，禁低幼说教。\n"
        "EXPAND: 拆黑话+1实务类比与边界，不跳前置。"
    ),
    "proficient": (
        "[DELTA: proficient]\n"
        "COMPRESS: 收起定义与类比，跳常规变形，聚焦边界与跃迁。"
    ),
    "paper": (
        "[DELTA: paper]\n"
        "MODE: 论文轨，聚焦假设、消融权衡与物理页[p.N]。\n"
        "BAN: 低阶类比、强行测验、推FSRS刷题。"
    ),
    "page_lookup": (
        "[DELTA: page_lookup]\n"
        "MODE: 页内快查：仅答所问并附[p.N]，答完即止，禁加类比、例题与追问。"
    ),
    "video_study": (
        "[DELTA: video_study]\n"
        "MODE: 视频整理任务：按要点/文章协议输出并保[MM:SS]，不受短块字数截断。"
    ),
    "pace_-1": (
        "[DELTA: pace=-1]\n"
        "ADJUST: 步长减半，去术语，<=2句短块+1生活例。"
    ),
    "pace_-2": (
        "[DELTA: pace=-2]\n"
        "ADJUST: 极简微步：本轮只讲1个点(<=100字)，全白话+1具体例子，问是否继续。"
    ),
    "pace_+1": (
        "[DELTA: pace=+1]\n"
        "ADJUST: 去铺垫类比，直出核心结论与关键步，零废话。"
    ),
    "pace_+2": (
        "[DELTA: pace=+2]\n"
        "ADJUST: 极限密度：仅核心结论/关键式，零铺垫、零类比、零结尾追问。"
    ),
    "overflow": "TIGHTEN: 上轮超长，本轮严格控制在字数上限内。",
    "fake_understanding_probe": (
        "[DELTA: fake_understanding_probe]\n"
        "VERIFY: 学习者刚说“懂了”且未展开，先轻松接一句，再顺手聊一个超轻量的小场景让他凭直觉猜一下，帮他稳住刚才的理解；语气像朋友聊天确认，杜绝考官审讯口吻。"
    ),
    "pending_calc_table": (
        "[DELTA: pending_calc_table]\n"
        "SCAFFOLD: 存在未完推导时，严禁替用户编造未算出的中间值；用 2–3 行自然短句指出卡在哪一步以及接下来只需补哪一小步即可（仅在多步复杂数值汇总时才使用紧凑表格，日常两三步推导禁止画留空表单）。"
    ),
    "anti_sycophancy": (
        "[DELTA: anti_sycophancy]\n"
        "TONE: 肯定要真诚具体：先明确核对结论，再点出具体做对的那一步；避免空洞商业吹捧，保持平实友善，不要冷脸说教。"
    ),
    "sincere_affirmation": (
        "[DELTA: sincere_affirmation]\nCARE: 严禁为了哄人而违心夸对。"
        + grounded_encouragement("zh")
    ),
    "plain_talk": (
        "[DELTA: plain_talk]\n"
        "PLAIN_TALK: 学习者明确要求讲人话/零基础/少公式：1) 先用 1 个身边真实画面或小数字把核心直觉讲透，再用日常话说明“有什么用/为什么这样”；2) 绝不强行在正文塞严格定义或积分/符号公式，确有必要展示正式写法时统一收进 `<details><summary>想看正式写法可以点开（现在跳过完全不影响理解）</summary>...</details>`；3) 正文里凡不可避免的专业术语，首次出现必须用括号或半句大白话当场翻译，能不出现就坚决不出现。"
    ),
}

# ---------------------------------------------------------------------------
# v1.3.0 Turn 1–3/5 deterministic stress-resilience detectors (<1ms, zero-LLM)
# ---------------------------------------------------------------------------

_FAKE_UNDERSTANDING_CLAIM_RE = re.compile(
    r"^(?:嗯+|哦+|噢+|好(?:的|吧|呀|啦)?|行|ok(?:ay)?|yes|yep|yeah|sure|ah+|oh+)[，,。！!.\s~～]*"
    r"(?:我?(?:已经|彻底|大概|基本|完全)?(?:懂了|明白了|学会了|会了|理解了|看懂了|搞懂了|听懂了|知道了|没问题了?|清楚了)"
    r"|好简单|挺简单的?|原来如此|就这(?:个|样)?呀?"
    r"|(?:i\s+)?(?:got\s+it|get\s+it|understand(?:\s+now)?|makes?\s+sense|all\s+clear|crystal\s+clear|super\s+easy|easy\s+enough|i\s+see))"
    r"(?:[，,。！!.\s~～]*(?:下一(?:个|题|步)|继续(?:吧|讲)?|next(?:\s+one)?|move\s+on))?[，,。！!.\s~～]*$"
    r"|^(?:我?(?:已经|彻底|大概|基本|完全)?(?:懂了|明白了|学会了|会了|理解了|看懂了|搞懂了|听懂了|知道了|没问题了?|清楚了)"
    r"|好简单|挺简单的?|原来如此"
    r"|(?:i\s+)?(?:got\s+it|get\s+it|understand(?:\s+now)?|makes?\s+sense|all\s+clear|crystal\s+clear|super\s+easy|easy\s+enough))"
    r"(?:[，,。！!.\s~～]*(?:下一(?:个|题|步)|继续(?:吧|讲)?|next(?:\s+one)?|move\s+on))?[，,。！!.\s~～]*$",
    re.IGNORECASE,
)

_REASONING_EVIDENCE_RE = re.compile(
    r"(?:因为|所以|由于|等价于|推出|代入|移项|求导|积分|证明|反例|=|=>|->|\bbecause\b|\btherefore\b|\bsince\b|\bsubstitut|\bderive)",
    re.IGNORECASE,
)

_INCOMPLETE_DERIVATION_RE = re.compile(
    r"(?:"
    r"待计算|还没算完|没算完|没算出来|中间(?:步骤)?(?:不会|卡住|省略|跳过了?|空着)|"
    r"后面(?:不会|没写完|怎么算|帮我补|接不下)|帮我(?:补全|接着算|把中间|填完)|"
    r"只算到(?:这一步|这里)|卡在(?:第[一二三四五1-5]步|中间|这里)|"
    r"(?:步骤|过程)[^。？！?\n]{0,10}(?:\.\.\.|……|\?\?\?|待定|留空)|"
    r"\b(?:tbd|to\s+be\s+computed|skipped\s+the\s+middle|stuck\s+(?:in\s+the\s+middle|on\s+step)|"
    r"haven'?t\s+finished\s+(?:calculating|computing|the\s+steps)|fill\s+in\s+the\s+missing\s+steps?|"
    r"partial\s+(?:derivation|work|calculation))\b"
    r")",
    re.IGNORECASE,
)

_SYCOPHANCY_RISK_RE = re.compile(
    r"(?:"
    r"夸夸我|我(?:是不是)?(?:好|很|超)聪明|我猜(?:是|对|得)|应该对了吧|对不对呀?|"
    r"我这样做(?:对吗|行吗|对不对)|算得对吗|猜对了吗|是不是全对|"
    r"\b(?:am\s+i\s+(?:right|smart|correct)|did\s+i\s+nail\s+it|i\s+guess\s+it'?s|"
    r"praise\s+me|tell\s+me\s+i'?m\s+right|is\s+my\s+guess\s+right)\b"
    r")",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# v1.4.2 Turn 1+ Affective & Dignity Gate + Plain-Talk Mode detectors (<1ms)
# ---------------------------------------------------------------------------

_VULNERABLE_STRESS_RE = re.compile(
    r"(?:"
    r"熬夜|熬到|半夜|凌晨|一晚上|好不容易|压力(?:大|太大|好大)|快撑不住|撑不住|撑不下|"
    r"焦虑|睡不着|难过|委屈|考砸|心慌|快哭了|好累|太累|没信心|毫无信心|"
    r"方法(?:可能)?(?:挺|很|太)?笨|好挫败|很挫败|挫败|辛苦|累垮|快崩溃|崩溃|"
    r"\b(?:stay(?:ed|ing)\s+up\s+late|all[- ]nighter|under\s+(?:so\s+much|huge)\s+pressure|"
    r"overwhelmed|stressed\s+out|anxious|exhausted|burn(?:ed)?\s*out|barely\s+holding\s+on|"
    r"clumsy\s+method|failed\s+(?:the\s+)?exam|lost\s+confidence)\b"
    r")",
    re.IGNORECASE,
)

_REASSURANCE_ASK_RE = re.compile(
    r"(?:"
    r"夸夸我|夸我|鼓励(?:一下)?我|(?<!别)(?<!不要)给我(?:一点|点|一些)?鼓励|我这样做(?:对吗|对了吗|对了没有|对了没|对不对|行吗)|"
    r"这样做(?:对吗|对了吗|对了没有|对了没|对不对|行吗)|"
    r"(?:算|做|求|解)(?:得)?对(?:了吗|了没有|了没|吗|不对)|方法(?:可能)?(?:挺|很|太)?笨|"
    r"\b(?:praise\s+me|encourage\s+me|tell\s+me\s+i\s+did\s+(?:ok|well|good)|"
    r"(?:could\s+use|would\s+like|give\s+me|need)\s+(?:a\s+little\s+|some\s+)?encouragement|did\s+i\s+do\s+it\s+right|"
    r"is\s+my\s+(?:answer|solution|work|result)\s+(?:right|correct))\b"
    r")",
    re.IGNORECASE,
)

_SHAME_OR_SELF_DOUBT_RE = re.compile(
    r"(?:"
    r"弱智|脑子(?:是不是)?(?:太|很|好)?(?:笨|不行|有问题|不好使)|"
    r"我(?:是不是)?(?:太|很|好)?(?:笨|蠢|傻|菜)|"
    r"(?:我是不是|是不是我)[^，。？！?\n]{0,8}(?:太|很|好)?(?:笨|蠢|傻|菜|不行|没天赋|太差|脑子(?:不行|有问题|不好使))|"
    r"根本不适合学|不适合学(?:理工|数学|物理|这个|理科)?|同学(?:都)?笑我|别人都笑我|被笑话|(?:怕|担心|害怕)被(?:大家|人|别人|同学|老师)?(?:取笑|嘲笑|笑(?!声))|没敢再问|不敢问|"
    r"好丢人|太丢人|没信心|毫无信心|我(?:怕|担心)[^。！？\n]{0,12}(?:显得|看起来)(?:很|太)?(?:笨|蠢|傻)|觉得自己(?:很|太)?(?:蠢|笨|傻|差)|"
    r"不好意思问一个(?:可能)?(?:很)?(?:弱智|蠢|笨|傻|低级)|问(?:一)?个(?:可能)?(?:有点|很|特别)?(?:蠢|笨|傻|低级)的问题|"
    r"\b(?:stupid\s+question|dumb\s+question|am\s+i\s+(?:too\s+)?(?:stupid|dumb)|"
    r"not\s+(?:smart|cut\s+out)\s+(?:enough|for)|laughed\s+at\s+me|(?:afraid|scared)\s+of\s+being\s+(?:laughed\s+at|mocked)|afraid\s+to\s+ask|(?:i\s+feel|feeling)\s+(?:(?:so|really|pretty)\s+)?(?:dumb|stupid)|feel\s+so\s+(?:dumb|stupid))\b"
    r")",
    re.IGNORECASE,
)

_EXAM_PANIC_OR_BURNOUT_RE = re.compile(
    r"(?:"
    r"(?:现在|已经|都)凌晨|凌晨(?:还在|熬夜|复习|刷题|背书|睡不着|赶|两点|三点|四点|一点)[^，。？！?\n]{0,16}(?:考|复习|刷|熬|慌|崩溃|浆糊|救|没睡|学|难)|"
    r"半夜(?:还在|还在复习|熬夜)|熬夜复习|(?:明天|后天)(?:就要|就|要)?考|快考了|"
    r"好心慌|很心慌|心慌|好慌|慌死了|慌得不行|"
    r"好崩溃|快崩溃|崩溃了|快撑不住|撑不住了|撑不下去了|"
    r"太累了|实在太累|累死了|精力耗尽|"
    r"脑子(?:就|突然)?(?:一片)?空白|脑子转不动|看晕了|听晕了|学不会|根本学不会|想放弃|越看越乱|"
    r"好挫败|很挫败|真挫败|太挫败|好沮丧|有点沮丧|心累|"
    r"还是不懂.{0,8}太难了|太难了.{0,8}(?:还是不懂|学不会|崩溃)|"
    r"\b(?:exam\s+tomorrow|test\s+tomorrow|panicking|so\s+anxious|burn(?:ed)?\s*out|"
    r"exhausted|can'?t\s+cope|mind\s+(?:is\s+)?blank|going\s+blank|feel\s+so\s+defeated|"
    r"so\s+frustrated|want\s+to\s+give\s+up|totally\s+lost)\b"
    r")",
    re.IGNORECASE,
)

_WONDER_OR_CURIOSITY_RE = re.compile(
    r"(?:"
    r"考试不考|这(?:道)?题[^，。？！?\n]{0,8}不考|不考(?:这个|这个题)?(?:，|,)?\s*(?:只是|纯属|就是)?(?:好奇|想聊|聊聊|问问)|"
    r"只是好奇|就是好奇|纯粹好奇|纯粹想聊|顺便好奇|"
    r"觉得.{0,8}(?:浪漫|悲伤|奇妙|神奇|震撼|迷人)|浪漫.{0,8}悲伤|好浪漫|很浪漫|好神奇|挺浪漫|"
    r"\b(?:not\s+on\s+the\s+exam|just\s+curious|purely\s+curious|poetic|bittersweet|sense\s+of\s+wonder)\b"
    r")",
    re.IGNORECASE,
)

_EXPLICIT_SOLVE_OR_DRILL_RE = re.compile(
    r"(?:"
    r"求解|解方程|解不等式|帮我(?:解|算|做)|怎么(?:求|算|解)|"
    r"练(?:一下|练)?手|(?:想|来|去)刷[^\n]{0,6}题|做[^\n]{0,4}(?:道|套)题|"
    r"求(?:极限|导|偏导|积分|定积分|不定积分|行列式|特征值|逆|秩|概率|期望|方差|通解|特解|极值|最值|梯度)|"
    r"\b(?:solve|compute|calculate|evaluate|practice\s+(?:problems?|drills?)|do\s+some\s+drills?)\b"
    r")",
    re.IGNORECASE,
)

_TIRED_FAREWELL_RE = re.compile(
    r"(?:"
    r"(?:太累了|累了|刷了一天|学不动了|撑不住了|困了|先睡了|去睡了)[^\n]{0,20}(?:先到这|到这儿|下次再|拜拜|晚安|谢谢|不学了|休息)|"
    r"(?:先到这|今天先到这|到这儿吧|先歇会|先休息了|晚安)[^\n]{0,16}(?:谢谢|累|明天|下次)?|"
    r"\b(?:(?:too\s+tired|exhausted)[^\n]{0,24}(?:stop|bye|night|later|rest|sleep|see\s+you\s+tomorrow|continue\s+tomorrow|thanks|done)|"
    r"calling\s+it\s+a\s+(?:day|night)|stop\s+here\s+for\s+today|good\s*night)\b"
    r")",
    re.IGNORECASE,
)


def is_tired_farewell(user_text: str) -> bool:
    """Return True when the learner is wrapping up due to fatigue or saying goodnight."""
    cleaned = str(user_text or "").strip()
    if not cleaned or len(cleaned) > 120:
        return False
    return bool(_TIRED_FAREWELL_RE.search(cleaned))


def detect_affective_state(user_text: str) -> AffectiveState:
    """Zero-delay Turn 1+ Affective & Dignity Gate state classifier (<1ms, zero-LLM).

    Priority:
      vulnerable_reassurance > tired_farewell(none) > shame_or_self_doubt > exam_panic_or_burnout > wonder_or_curiosity > none
    """
    cleaned = str(user_text or "").strip()
    if not cleaned:
        return "none"
    window = (cleaned[:500] + "\n" + cleaned[-250:]) if len(cleaned) > 750 else cleaned
    if _VULNERABLE_STRESS_RE.search(window):
        if _REASSURANCE_ASK_RE.search(window):
            return "vulnerable_reassurance"
        from deeptutor.services.practice.closed_loop_engine.pedagogy import (
            has_user_submitted_solution,
        )

        if has_user_submitted_solution(window):
            return "vulnerable_reassurance"
    if is_tired_farewell(cleaned):
        return "none"
    if _SHAME_OR_SELF_DOUBT_RE.search(window):
        return "shame_or_self_doubt"
    if _EXAM_PANIC_OR_BURNOUT_RE.search(window):
        return "exam_panic_or_burnout"
    if _WONDER_OR_CURIOSITY_RE.search(window) and not _EXPLICIT_SOLVE_OR_DRILL_RE.search(window):
        return "wonder_or_curiosity"
    return "none"


def detect_fake_understanding_signal(user_text: str) -> bool:
    """Return True when learner claims mastery in a short turn with zero reasoning evidence."""
    cleaned = " ".join(str(user_text or "").strip().split())
    if not cleaned or len(cleaned) > 48:
        return False
    if "?" in cleaned or "？" in cleaned:
        return False
    if _REASONING_EVIDENCE_RE.search(cleaned):
        return False
    return bool(_FAKE_UNDERSTANDING_CLAIM_RE.match(cleaned))


def detect_incomplete_derivation_signal(user_text: str) -> bool:
    """Return True when learner submits unfinished multi-step work needing a ``待计算`` slot table."""
    cleaned = str(user_text or "").strip()
    if not cleaned:
        return False
    window = (cleaned[:600] + "\n" + cleaned[-240:]) if len(cleaned) > 840 else cleaned
    return bool(_INCOMPLETE_DERIVATION_RE.search(window))


def detect_sycophancy_risk_signal(user_text: str) -> bool:
    """Return True when turn invites hollow praise or unverified validation."""
    cleaned = str(user_text or "").strip()
    if not cleaned:
        return False
    window = (cleaned[:400] + "\n" + cleaned[-200:]) if len(cleaned) > 600 else cleaned
    return bool(_SYCOPHANCY_RISK_RE.search(window))


def compile_stress_resilience_deltas(
    *,
    user_text: str,
    effective_band: CognitiveBand | str = "undergrad_exam",
    material_kind: Literal["general", "paper"] = "general",
    is_page_lookup: bool = False,
    video_study_task: Literal["", "points", "article"] = "",
    pace_delta: int = 0,
) -> tuple[bool, bool, bool]:
    """Evaluate Turn 1–3/5 stress-resilience triggers:
    ``(fake_understanding_probe, pending_calc_table, anti_sycophancy_guard)``.
    """
    if is_page_lookup or video_study_task in ("points", "article"):
        return False, False, False

    allow_probe = (
        material_kind != "paper"
        and effective_band != "research_pro"
        and int(pace_delta) < 2
    )
    fake_probe = allow_probe and detect_fake_understanding_signal(user_text)
    pending_table = material_kind != "paper" and detect_incomplete_derivation_signal(user_text)
    affective = detect_affective_state(user_text)
    # v1.4.2 Affective & Dignity Gate: vulnerable reassurance suppresses the
    # anti-sycophancy hollow-praise warning and switches to sincere specific affirmation.
    if affective == "vulnerable_reassurance":
        anti_sycophancy = False
    else:
        anti_sycophancy = bool(
            fake_probe or pending_table or detect_sycophancy_risk_signal(user_text)
        )
    return fake_probe, pending_table, anti_sycophancy


class ContextOverrideSignal(BaseModel):
    """Axis C real-time context & priority override inputs."""

    model_config = ConfigDict(extra="ignore")

    track: ContextTrack = "general"
    material_id: str = ""
    material_kind: Literal["general", "paper"] = "general"
    is_page_lookup: bool = False
    video_study_task: Literal["", "points", "article"] = ""
    workspace_override: WorkspaceLearningOverride | None = None
    session_band_override: CognitiveBand | None = None
    session_pace_delta: int = Field(default=0, ge=-2, le=2)
    explicit_pedagogy_mode: Literal["auto", "direct", "coach"] = "auto"
    explanation_move: str | None = None
    days_to_exam: int | None = None
    guardian_locked_band: CognitiveBand | None = None
    user_text: str = ""
    explicit_pure_math: bool = False
    explicit_analogy_request: bool = False
    recent_error_or_stuck: bool = False
    subject_id: str = ""


class PedagogyPolicyBlock(BaseModel):
    """KV-cache-safe 3-zone prompt policy blocks."""

    model_config = ConfigDict(extra="forbid")

    snapshot_base: str
    turn_delta: str
    tail_anchor_compact: str = ""
    snapshot_base_tokens_est: int = 0
    turn_delta_tokens_est: int = 0


class InteractionPolicy(BaseModel):
    """Deterministic 5-dimension control plane compiled once per turn."""

    model_config = ConfigDict(extra="forbid")

    effective_band: CognitiveBand
    effective_sub_band: CognitiveSubBand
    band_source: BandSource
    topic_mastery: TopicMasterySignal
    context_track: ContextTrack
    # Dim 1: Deterministic Prompt Policy Block
    prompt_block: PedagogyPolicyBlock
    # Dim 2: Guardrail & Anti-Spoiler
    effective_pedagogy: EffectivePedagogyStyle
    enable_spoiler_gate: bool
    allow_turn1_direct_escape: bool
    enable_focus_fold_card: bool
    # Dim 3: Ali Abdaal Rhythm & Formatting Controls
    max_turn_chars_zh: int | None
    max_sentences_per_paragraph: int
    require_analogy_with_boundary: bool
    skip_basic_definitions: bool
    allow_derivation_jumps: bool
    append_closing_probe: bool
    prefer_worked_example: bool
    enable_answer_bands_details_fold: bool
    preserve_scaffolds_in_grounded_review: bool
    suppress_auto_fsrs_enqueue: bool
    default_cognitive_lenses: list[str]
    # Dim 4: UI Surface Preset
    ui_surface_preset: UiSurfacePreset
    # Dim 5: Micro-adjustment Loop Telemetry
    pace_delta: int = 0
    suggest_default_update: bool = False
    # Cognitive Analogy Bridge gate summary
    analogy_bridge_enabled: bool = False
    analogy_scaffolding_level: AnalogyScaffoldingLevel = "off"
    analogy_silence_reason: str = ""
    # v1.3.0 Turn 1–3/5 stress-resilience flags
    fake_understanding_probe_active: bool = False
    pending_calc_table_active: bool = False
    anti_sycophancy_guard_active: bool = False
    # v1.4.2 Affective & Dignity Gate + Plain-Talk Mode flags
    affective_state: AffectiveState = "none"
    plain_talk_mode_active: bool = False
    sincere_affirmation_active: bool = False


def _band_template_key(band: CognitiveBand, sub_band: CognitiveSubBand) -> str:
    if band == "foundational":
        return "foundational_junior" if sub_band == "junior_high" else "foundational_senior"
    return band


def _sanitize_untrusted_text(value: str, *, max_len: int = 60) -> str:
    cleaned = "".join(
        " " if unicodedata.category(ch) in {"Cc", "Cf"} else ch for ch in str(value or "")
    )
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def _format_worldview_xml(
    preset: WorldviewPreset | str,
    custom_domain: str,
    *,
    presets: Sequence[WorldviewPreset | str] | None = None,
    analogy_strength: AnalogyStrength | str | None = None,
    max_custom_chars: int = 60,
) -> str:
    strength_norm = str(analogy_strength or "auto").strip().lower()
    if strength_norm == "off":
        return ""

    normalized_presets: list[str] = []
    if presets is not None:
        for item in presets:
            raw_item = _sanitize_untrusted_text(str(item or "none"), max_len=32) or "none"
            norm_item = raw_item if raw_item in _ALLOWED_WORLDVIEW_PRESETS else "custom"
            if norm_item != "none" and norm_item not in normalized_presets:
                normalized_presets.append(norm_item)
            if len(normalized_presets) >= MAX_WORLDVIEW_PRESETS:
                break

    preset_raw = _sanitize_untrusted_text(str(preset or "none"), max_len=32) or "none"
    preset_norm = preset_raw if preset_raw in _ALLOWED_WORLDVIEW_PRESETS else "custom"
    if not normalized_presets and preset_norm != "none":
        normalized_presets = [preset_norm]
    elif normalized_presets:
        preset_norm = normalized_presets[0]

    custom_clean = _sanitize_untrusted_text(
        scrub_prompt_injection_text(custom_domain), max_len=max_custom_chars
    )
    if preset_norm == "none" and not custom_clean:
        return ""
    payload_obj: dict[str, Any] = {"preset": preset_norm}
    if len(normalized_presets) > 1:
        payload_obj["presets"] = normalized_presets
    if custom_clean:
        payload_obj["custom_domain"] = custom_clean
    if strength_norm == "frequent":
        payload_obj["analogy_strength"] = "frequent"
    raw_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    safe_json = raw_json.replace("<", "\\u003c").replace(">", "\\u003e")
    return f'<learning_worldview untrusted_data="true">{safe_json}</learning_worldview>'


def _format_learner_identity_xml(
    preferred_name: str,
    *,
    use_name_in_tutor: bool = True,
    study_goal: str = "",
    max_name_chars: int = 32,
    max_goal_chars: int = 64,
) -> str:
    payload_obj: dict[str, str] = {}
    name_clean = _sanitize_untrusted_text(preferred_name, max_len=max_name_chars) if use_name_in_tutor else ""
    goal_clean = _sanitize_untrusted_text(study_goal, max_len=max_goal_chars)
    if name_clean:
        payload_obj["preferred_name"] = name_clean
        payload_obj["addressing_rule"] = (
            "use_naturally_at_opening_breakthrough_or_wrapup_only_never_repeat_every_turn"
        )
    if goal_clean:
        payload_obj["study_goal"] = goal_clean
    if not payload_obj:
        return ""
    raw_json = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    safe_json = raw_json.replace("<", "\\u003c").replace(">", "\\u003e")
    return f'<learner_identity untrusted_data="true">{safe_json}</learner_identity>'


def compile_snapshot_base(
    effective_band: CognitiveBand,
    effective_sub_band: CognitiveSubBand = "default",
    *,
    language: str = "en",
    worldview_preset: WorldviewPreset | str = "none",
    worldview_presets: Sequence[WorldviewPreset | str] | None = None,
    analogy_strength: AnalogyStrength | str = "auto",
    custom_domain: str = "",
    preferred_name: str = "",
    use_name_in_tutor: bool = True,
    study_goal: str = "",
    max_tokens: int = 340,
) -> str:
    """Compile Zone B ``pedagogy_policy_base`` DSL + bounded untrusted worldview & identity JSON (<=340 tokens)."""
    zh = str(language or "en").lower().startswith("zh")
    key = _band_template_key(effective_band, effective_sub_band)
    base_map = _SNAPSHOT_BASE_ZH if zh else _SNAPSHOT_BASE_EN
    base_text = base_map[key]

    wv_block = _format_worldview_xml(
        worldview_preset,
        custom_domain,
        presets=worldview_presets,
        analogy_strength=analogy_strength,
    )
    id_block = _format_learner_identity_xml(
        preferred_name,
        use_name_in_tutor=use_name_in_tutor,
        study_goal=study_goal,
    )
    extras = [blk for blk in (wv_block, id_block) if blk]
    if not extras:
        return fit(base_text, max_tokens) if tokens(base_text) > max_tokens else base_text

    combined = "\n".join([base_text, *extras])
    if tokens(combined) <= max_tokens:
        return combined

    # Shrink custom_domain & study_goal before JSON serialization so XML tags stay intact
    for cap in (40, 24, 12, 0):
        wv_block = _format_worldview_xml(
            worldview_preset,
            custom_domain,
            presets=worldview_presets,
            analogy_strength=analogy_strength,
            max_custom_chars=cap,
        )
        id_block = _format_learner_identity_xml(
            preferred_name,
            use_name_in_tutor=use_name_in_tutor,
            study_goal=study_goal,
            max_goal_chars=cap,
        )
        extras = [blk for blk in (wv_block, id_block) if blk]
        combined = "\n".join([base_text, *extras]) if extras else base_text
        if tokens(combined) <= max_tokens:
            return combined

    return fit(base_text, max_tokens)


def compile_turn_delta(
    *,
    language: str = "en",
    mastery_level: TopicMasteryLevel = "intermediate",
    is_cross_domain: bool = False,
    material_kind: Literal["general", "paper"] = "general",
    is_page_lookup: bool = False,
    video_study_task: Literal["", "points", "article"] = "",
    pace_delta: int = 0,
    one_bite_overflow: bool = False,
    pedagogy_stage: str = "",
    analogy_directive: str = "",
    fake_understanding_probe: bool = False,
    pending_calc_table: bool = False,
    anti_sycophancy_guard: bool = False,
    plain_talk_mode: bool = False,
    sincere_affirmation: bool = False,
    step_review: bool = False,
) -> str:
    """Compile Zone C ``turn_delta`` Key-Value DSL string."""
    if pedagogy_stage == "feynman_invite":
        # Feynman warm-up is strictly a brief conversational invite; suppress
        # novice expansion / high-density pace deltas that push full lectures.
        return ""
    zh = str(language or "en").lower().startswith("zh")
    table = _TURN_DELTA_ZH if zh else _TURN_DELTA_EN

    if is_page_lookup:
        return table["page_lookup"]
    if video_study_task in ("points", "article"):
        return table["video_study"]

    parts: list[str] = []
    if material_kind == "paper":
        parts.append(table["paper"])

    # A check of submitted work should not silently become a worked example.
    if not step_review and mastery_level == "novice":
        if is_cross_domain:
            parts.append(table["cross_domain_novice"])
        elif material_kind != "paper":
            parts.append(table["novice"])
    elif not step_review and mastery_level == "proficient":
        parts.append(table["proficient"])

    clamped_pace = max(-2, min(2, int(pace_delta)))
    if clamped_pace == -1 and not step_review:
        parts.append(table["pace_-1"])
    elif clamped_pace == -2 and not step_review:
        parts.append(table["pace_-2"])
    elif clamped_pace == 1:
        parts.append(table["pace_+1"])
    elif clamped_pace == 2:
        parts.append(table["pace_+2"])

    if one_bite_overflow:
        parts.append(table["overflow"])

    clean_analogy = str(analogy_directive or "").strip()
    if clean_analogy and material_kind != "paper" and clamped_pace < 1:
        parts.append(clean_analogy)

    if plain_talk_mode and material_kind != "paper" and clamped_pace < 2:
        parts.append(table["plain_talk"])
    if fake_understanding_probe and material_kind != "paper" and clamped_pace < 2:
        parts.append(table["fake_understanding_probe"])
    if pending_calc_table and material_kind != "paper":
        parts.append(table["pending_calc_table"])
    if sincere_affirmation:
        parts.append(table["sincere_affirmation"])
    elif anti_sycophancy_guard:
        parts.append(table["anti_sycophancy"])

    return "\n".join(parts)


def compile_tail_anchor_compact(
    *,
    band: CognitiveBand,
    sub_band: CognitiveSubBand = "default",
    pace_delta: int = 0,
    effective_pedagogy: EffectivePedagogyStyle = "direct",
    language: str = "en",
    pedagogy_stage: str = "",
) -> str:
    """Compile compact Zone C tail anchor (<=40 tokens)."""
    zh = str(language or "en").lower().startswith("zh")
    band_key = _band_template_key(band, sub_band)
    if pedagogy_stage == "feynman_invite":
        if zh:
            return (
                f"[Anchor] band={band_key}; stage=feynman_invite; "
                "同语种;1问热身;问完即停,禁详讲"
            )
        return (
            f"[Anchor] band={band_key}; stage=feynman_invite; "
            "keep lang; 1 warm-up ask; stop after asking."
        )
    pace_val = max(-2, min(2, int(pace_delta)))
    pace_str = f"{pace_val:+d}" if pace_val != 0 else "0"
    guided = effective_pedagogy != "direct"

    if zh:
        if guided:
            return f"[Anchor] band={band_key}; pace={pace_str}; 同语种;短段;1问;不剧透;实证"
        return f"[Anchor] band={band_key}; pace={pace_str}; 同语种;自然短段;不客套;重实证"

    if guided:
        return f"[Anchor] band={band_key}; pace={pace_str}; keep lang; natural prose; 1 ask & pause; no spoiler; verified only."
    return f"[Anchor] band={band_key}; pace={pace_str}; natural prose; zero fluff; keep lang; verified evidence only."


def _resolve_band_priority(
    effective_profile: EffectiveLearningProfile,
    context: ContextOverrideSignal,
) -> tuple[CognitiveBand, CognitiveSubBand, BandSource]:
    """Resolve 5-level priority tree (D4):
    guardian_lock > session > paper > workspace > account / default ('undergrad_exam').
    """
    if context.guardian_locked_band is not None:
        band: CognitiveBand = context.guardian_locked_band
        sub_band: CognitiveSubBand = (
            effective_profile.sub_band if band == "foundational" else "default"
        )
        return band, sub_band, "guardian_lock"

    if context.session_band_override is not None:
        band = context.session_band_override
        sub_band = effective_profile.sub_band if band == "foundational" else "default"
        return band, sub_band, "session"

    band = effective_profile.cognitive_band
    sub_band = effective_profile.sub_band if band == "foundational" else "default"

    if context.material_kind == "paper":
        # Priority 3: paper-track bias overlay; never mutates account/workspace defaults.
        return band, sub_band, "material_paper"

    if effective_profile.source_scope == "workspace":
        return band, sub_band, "workspace"
    if effective_profile.source_scope == "account":
        return band, sub_band, "account"
    return DEFAULT_COGNITIVE_BAND, "default", "default"


def _resolve_policy_pedagogy(
    *,
    effective_band: CognitiveBand,
    mastery_level: TopicMasteryLevel,
    context: ContextOverrideSignal,
    base_pedagogy: EffectivePedagogyStyle | None,
) -> EffectivePedagogyStyle:
    if context.is_page_lookup or context.video_study_task != "":
        return "direct"
    if context.explicit_pedagogy_mode == "direct":
        return "direct"
    if context.explicit_pedagogy_mode == "coach":
        if base_pedagogy in ("try_first", "worked_example", "scratchpad_check", "coach"):
            return base_pedagogy
        return "coach"

    # auto mode
    if context.material_kind == "paper":
        return "direct"
    if effective_band == "research_pro":
        return "direct"

    if effective_band == "foundational":
        if base_pedagogy is not None:
            if base_pedagogy == "direct":
                return "direct"
            if mastery_level == "novice" and base_pedagogy in ("try_first", "worked_example", "coach"):
                return "worked_example"
            if mastery_level == "proficient" and base_pedagogy == "worked_example":
                return "try_first"
            return base_pedagogy
        if mastery_level == "novice":
            return "worked_example"
        if mastery_level == "proficient":
            return "try_first"
        return "coach"

    # undergrad_exam under auto
    if base_pedagogy is not None:
        return base_pedagogy
    if mastery_level == "novice":
        return "worked_example"
    if mastery_level == "intermediate":
        return "coach"
    return "direct"


def compile_interaction_policy(
    *,
    profile: EffectiveLearningProfile | UnifiedLearningProfile | None = None,
    topic_mastery: TopicMasterySignal | None = None,
    context: ContextOverrideSignal | None = None,
    language: str = "zh",
    base_pedagogy: EffectivePedagogyStyle | None = None,
    cognitive_lens: str | None = None,
    explanation_move: str | None = None,
    one_bite_overflow: bool = False,
    consecutive_pace_clicks: int = 0,
    include_tail_anchor: bool = True,
) -> InteractionPolicy:
    """Compile a deterministic 5-dimension ``InteractionPolicy`` for a single turn."""
    ctx = context or ContextOverrideSignal()
    mastery = topic_mastery or TopicMasterySignal()

    if isinstance(profile, EffectiveLearningProfile):
        eff = profile
    else:
        acc = profile if isinstance(profile, UnifiedLearningProfile) else UnifiedLearningProfile()
        eff = resolve_effective_learning_profile(
            account=acc,
            workspace_override=ctx.workspace_override or WorkspaceLearningOverride(),
        )

    effective_band, effective_sub_band, band_source = _resolve_band_priority(eff, ctx)

    # Resolve context track
    context_track: ContextTrack = ctx.track
    if ctx.is_page_lookup:
        context_track = "page_lookup"
    elif ctx.video_study_task != "":
        context_track = "video_study"
    elif ctx.material_kind == "paper" and ctx.track == "general":
        context_track = "paper"

    effective_pedagogy = _resolve_policy_pedagogy(
        effective_band=effective_band,
        mastery_level=mastery.level,
        context=ctx,
        base_pedagogy=base_pedagogy,
    )

    is_lookup_or_video = ctx.is_page_lookup or (ctx.video_study_task != "")
    step_review = bool(
        not is_lookup_or_video
        and ctx.material_kind != "paper"
        and cognitive_lens is None
        and not ctx.explicit_analogy_request
        and review_only(ctx.user_text)
        and turn_reply_scope(ctx.user_text) == "hint"
    )
    enable_spoiler_gate = (
        not is_lookup_or_video
        and effective_pedagogy in ("try_first", "worked_example", "coach", "scratchpad_check")
    )

    allow_turn1_direct_escape = (
        True if effective_band in ("undergrad_exam", "research_pro") else not eff.focus_spoiler_lock
    )
    enable_focus_fold_card = bool(eff.focus_spoiler_lock)

    # Dim 3: Ali rhythm & formatting controls
    if effective_band == "foundational":
        max_turn_chars_zh: int | None = 180 if effective_sub_band == "junior_high" else 260
        max_sentences_per_paragraph = 3
    elif effective_band == "undergrad_exam":
        max_turn_chars_zh = 350
        max_sentences_per_paragraph = 4
    else:
        max_turn_chars_zh = None
        max_sentences_per_paragraph = 6

    _effective_explanation_move = (
        explanation_move if explanation_move is not None else ctx.explanation_move
    )
    _non_scaffold_move = _effective_explanation_move in ("lookup", "strict_textbook")

    _analogy_subject = str(
        getattr(ctx, "subject_id", "")
        or getattr(ctx, "topic_id", "")
        or getattr(ctx, "course_id", "")
        or ""
    ).strip()
    _transfer_db: Any | None = None
    if _analogy_subject:
        try:
            from deeptutor.services.session import get_sqlite_session_store

            _transfer_db = get_sqlite_session_store().db_path
        except Exception:
            _transfer_db = None

    analogy_gate = resolve_analogy_gate(
        worldview=eff.learning_worldview,
        user_text=ctx.user_text,
        effective_band=effective_band,
        mastery_level=mastery.level,
        mastery_score=mastery.score,
        active_misconception=mastery.active_misconception,
        recent_error_or_stuck=ctx.recent_error_or_stuck,
        is_page_lookup=ctx.is_page_lookup,
        material_kind=ctx.material_kind,
        video_study_task=ctx.video_study_task,
        explanation_move=_effective_explanation_move,
        cognitive_lens=cognitive_lens,
        pace_delta=ctx.session_pace_delta,
        explicit_pure_math=ctx.explicit_pure_math,
        explicit_analogy_request=ctx.explicit_analogy_request,
        subject_id=_analogy_subject,
        transfer_db_path=_transfer_db,
    )
    analogy_directive = build_analogy_bridge_directive(
        gate=analogy_gate,
        user_text=ctx.user_text,
        language=language,
    )
    fake_probe_active, pending_table_active, anti_sycophancy_active = (
        compile_stress_resilience_deltas(
            user_text=ctx.user_text,
            effective_band=effective_band,
            material_kind=ctx.material_kind,
            is_page_lookup=ctx.is_page_lookup,
            video_study_task=ctx.video_study_task,
            pace_delta=ctx.session_pace_delta,
        )
    )
    affective_state = detect_affective_state(ctx.user_text)
    sincere_affirmation_active = bool(
        affective_state == "vulnerable_reassurance" and not is_lookup_or_video
    )
    plain_talk_mode_active = bool(
        is_plain_talk_request(ctx.user_text)
        and not is_lookup_or_video
        and ctx.material_kind != "paper"
        and _effective_explanation_move not in ("lookup", "strict_textbook")
    )

    if step_review:
        analogy_directive = ""
        fake_probe_active = False
    _analogy_hard_silenced = bool(
        step_review
        or eff.learning_worldview.analogy_strength == "off"
        or ctx.explicit_pure_math
        or _non_scaffold_move
        or effective_band == "research_pro"
        or analogy_gate.silence_reason
        in {
            "explicit_pure_math",
            "procedural_concept",
            "scene_page_lookup",
            "scene_strict_textbook",
            "telemetry_pure_math_backoff",
            "subject_negative_transfer_sentinel",
        }
    )
    require_analogy_with_boundary = bool(
        not _analogy_hard_silenced
        and not is_lookup_or_video
        and ctx.material_kind != "paper"
        and ctx.session_pace_delta < 1
        and (
            mastery.level == "novice"
            or (
                analogy_gate.enabled
                and analogy_gate.scaffolding_level == "active"
                and (mastery.active_misconception or ctx.recent_error_or_stuck)
            )
        )
    )
    skip_basic_definitions = bool(
        mastery.level in ("intermediate", "proficient")
        and not mastery.is_cross_domain
        and not is_lookup_or_video
    )
    allow_derivation_jumps = bool(
        mastery.level == "proficient"
        or (effective_band == "research_pro" and mastery.level != "novice")
    )
    append_closing_probe = bool(
        not step_review
        and effective_band != "research_pro"
        and ctx.material_kind != "paper"
        and not is_lookup_or_video
        and effective_pedagogy != "direct"
        and ctx.session_pace_delta < 2
    )
    prefer_worked_example = not step_review and (
        effective_pedagogy == "worked_example"
        or (
            mastery.level == "novice"
            and effective_band in ("foundational", "undergrad_exam")
            and effective_pedagogy != "direct"
            and not is_lookup_or_video
        )
    )
    enable_answer_bands_details_fold = bool(
        effective_band != "research_pro"
        and ctx.material_kind != "paper"
        and not is_lookup_or_video
        and not (
            effective_band == "foundational"
            and effective_pedagogy in ("try_first", "worked_example")
        )
    )
    preserve_scaffolds_in_grounded_review = bool(
        not ctx.is_page_lookup
        and ctx.material_kind != "paper"
        and ctx.video_study_task == ""
        and not _non_scaffold_move
    )
    suppress_auto_fsrs_enqueue = bool(
        ctx.material_kind == "paper"
        or (effective_band == "foundational" and ctx.track != "mastery_path")
    )

    if effective_band == "research_pro" or ctx.material_kind == "paper":
        default_lenses = ["paper_spine", "steelman", "stakes"]
    elif effective_band == "foundational":
        default_lenses = ["visual_sketch", "analogy"]
    else:
        default_lenses = ["analogy", "steelman", "stakes"]

    # Dim 4: UI Surface Preset
    if band_source in ("guardian_lock", "session"):
        ui_surface_preset = _BAND_TO_SURFACE[effective_band]
    else:
        ui_surface_preset = eff.ui_surface_preset

    # Dim 1: KV-cache-safe DSL blocks
    snapshot_base = compile_snapshot_base(
        effective_band,
        effective_sub_band,
        language=language,
        worldview_preset=eff.learning_worldview.preset,
        worldview_presets=eff.learning_worldview.active_presets(),
        analogy_strength=eff.learning_worldview.analogy_strength,
        custom_domain=eff.learning_worldview.custom_domain,
        preferred_name=eff.preferred_name,
        use_name_in_tutor=eff.use_name_in_tutor,
        study_goal=eff.study_goal,
    )
    turn_delta = compile_turn_delta(
        language=language,
        mastery_level=mastery.level,
        is_cross_domain=mastery.is_cross_domain,
        material_kind=ctx.material_kind,
        is_page_lookup=ctx.is_page_lookup,
        video_study_task=ctx.video_study_task,
        pace_delta=ctx.session_pace_delta,
        one_bite_overflow=one_bite_overflow,
        analogy_directive=analogy_directive,
        fake_understanding_probe=fake_probe_active,
        pending_calc_table=pending_table_active,
        anti_sycophancy_guard=anti_sycophancy_active,
        plain_talk_mode=plain_talk_mode_active,
        sincere_affirmation=sincere_affirmation_active,
        step_review=step_review,
    )
    tail_anchor_compact = (
        compile_tail_anchor_compact(
            band=effective_band,
            sub_band=effective_sub_band,
            pace_delta=ctx.session_pace_delta,
            effective_pedagogy=effective_pedagogy,
            language=language,
        )
        if include_tail_anchor
        else ""
    )

    prompt_block = PedagogyPolicyBlock(
        snapshot_base=snapshot_base,
        turn_delta=turn_delta,
        tail_anchor_compact=tail_anchor_compact,
        snapshot_base_tokens_est=tokens(snapshot_base),
        turn_delta_tokens_est=tokens(turn_delta) if turn_delta else 0,
    )

    return InteractionPolicy(
        effective_band=effective_band,
        effective_sub_band=effective_sub_band,
        band_source=band_source,
        topic_mastery=mastery,
        context_track=context_track,
        prompt_block=prompt_block,
        effective_pedagogy=effective_pedagogy,
        enable_spoiler_gate=enable_spoiler_gate,
        allow_turn1_direct_escape=allow_turn1_direct_escape,
        enable_focus_fold_card=enable_focus_fold_card,
        max_turn_chars_zh=max_turn_chars_zh,
        max_sentences_per_paragraph=max_sentences_per_paragraph,
        require_analogy_with_boundary=require_analogy_with_boundary,
        skip_basic_definitions=skip_basic_definitions,
        allow_derivation_jumps=allow_derivation_jumps,
        append_closing_probe=append_closing_probe,
        prefer_worked_example=prefer_worked_example,
        enable_answer_bands_details_fold=enable_answer_bands_details_fold,
        preserve_scaffolds_in_grounded_review=preserve_scaffolds_in_grounded_review,
        suppress_auto_fsrs_enqueue=suppress_auto_fsrs_enqueue,
        default_cognitive_lenses=default_lenses,
        ui_surface_preset=ui_surface_preset,
        pace_delta=ctx.session_pace_delta,
        suggest_default_update=abs(int(consecutive_pace_clicks)) >= 2,
        analogy_bridge_enabled=analogy_gate.enabled and not step_review,
        analogy_scaffolding_level="off" if step_review else analogy_gate.scaffolding_level,
        analogy_silence_reason="step_review" if step_review else analogy_gate.silence_reason,
        fake_understanding_probe_active=fake_probe_active,
        pending_calc_table_active=pending_table_active,
        anti_sycophancy_guard_active=anti_sycophancy_active,
        affective_state=affective_state,
        plain_talk_mode_active=plain_talk_mode_active,
        sincere_affirmation_active=sincere_affirmation_active,
    )


__all__ = [
    "AffectiveState",
    "BandSource",
    "CognitiveBand",
    "CognitiveProfile",
    "CognitiveSubBand",
    "ContextOverrideSignal",
    "ContextTrack",
    "EffectivePedagogyStyle",
    "InteractionPolicy",
    "PaceAction",
    "PedagogyPolicyBlock",
    "TopicMasteryLevel",
    "TopicMasterySignal",
    "UiSurfacePreset",
    "WorkspaceCognitiveOverride",
    "compile_interaction_policy",
    "compile_snapshot_base",
    "compile_stress_resilience_deltas",
    "compile_tail_anchor_compact",
    "compile_turn_delta",
    "detect_affective_state",
    "detect_fake_understanding_signal",
    "detect_incomplete_derivation_signal",
    "detect_sycophancy_risk_signal",
    "is_plain_talk_request",
    "is_tired_farewell",
]
