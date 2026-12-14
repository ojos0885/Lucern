"""Mastery scoring policy — intentionally simple and swappable.

``compute_mastery`` maps a knowledge point's attempt history to a 0..1 mastery
score. The current policy is a recency-weighted accuracy with a low-confidence
cap: a single lucky answer cannot "master" a point — mastery is capped until
there is enough evidence.

This is the one place the pedagogy math lives. To plug in a richer model
(e.g. an IRT/BKT estimate or a tuned spec), replace ``compute_mastery`` alone;
callers (`LearningService.calculate_mastery`) need not change.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import math
import re
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from deeptutor.learning.models import LearningProgress

# Recency weights for the most recent attempts (oldest -> newest). Newer
# attempts count more, so recovery after early mistakes is rewarded.
_RECENCY_WEIGHTS: tuple[float, ...] = (0.5, 0.7, 0.85, 0.95, 1.0)

# Mastery cannot exceed this until enough attempts accumulate, so one or two
# correct answers cannot declare a point "mastered".
_CONFIDENCE_CAP: dict[int, float] = {1: 0.5, 2: 0.8}

MIN_INDEPENDENT_VERIFICATIONS: int = 2
MIN_UNPROMPTED_RECALL_VERIFICATIONS: int = 1
DUAL_VERIFICATION_PASS_THRESHOLD: float = 0.8

# ZPD dual-track mastery honesty caps:
# - Assisted passes (with hints, step scaffolding, or worked-example reference)
#   can advance learner progress & confidence up to ZPD_ASSISTED_SCORE_CAP,
#   strictly below DUAL_VERIFICATION_PASS_THRESHOLD so assisted success alone
#   never claims or caps out independent mastery.
# - An unassisted failure after assisted passes visibly pulls the headline score
#   back under ZPD_LAPSE_SCORE_CAP until remediation + clean independent retry.
ZPD_ASSISTED_SCORE_CAP: float = 0.72
ZPD_LAPSE_SCORE_CAP: float = 0.55
ZPD_FRUSTRATION_FAIL_STREAK: int = 3

ZpdAttemptKind = Literal[
    "independent_pass",
    "assisted_pass",
    "independent_fail",
    "assisted_fail",
]
ZpdMasteryTrack = Literal[
    "unseen",
    "frustrated_step_down",
    "scaffolding_needed",
    "assisted_progress",
    "independent_emerging",
    "independent_mastered",
]
ZpdStepDownLevel = Literal[
    "none",
    "worked_example_demo",
    "prerequisite_bridge",
]
NextVerificationAction = Literal[
    "start_guided_scaffold",
    "continue_scaffold_step",
    "step_down_worked_example_or_prereq",
    "verify_independent_parallel",
    "verify_different_angle",
    "remediate_after_independent_lapse",
    "maintain_spaced_review",
]


def compute_mastery(correctness: list[bool | float]) -> float:
    """Return a 0..1 mastery score from a knowledge point's attempt outcomes.

    Args:
        correctness: per-attempt correctness or bounded partial credit, chronologically.
    """
    if not correctness:
        return 0.0
    recent = correctness[-len(_RECENCY_WEIGHTS) :]
    weights = _RECENCY_WEIGHTS[-len(recent) :]

    def _clamp_credit(raw: bool | float) -> float:
        if isinstance(raw, bool):
            return 1.0 if raw else 0.0
        val = float(raw)
        if not math.isfinite(val):
            return 0.0
        return max(0.0, min(1.0, val))

    score = sum(
        w * _clamp_credit(c) for c, w in zip(recent, weights, strict=True)
    ) / sum(weights)
    return min(score, _CONFIDENCE_CAP.get(len(recent), 1.0))


@dataclass(frozen=True)
class VerificationAttempt:
    """One recorded verification attempt for M8-A / ZPD dual-track gating."""

    passed: bool | float
    independent: bool = True
    unprompted_recall: bool = True
    after_direct_explanation: bool = False
    angle: str = "canonical"
    hint_level_used: int = 0
    scaffold_assisted: bool = False
    worked_example_referenced: bool = False
    parallel_unseen: bool | None = None
    problem_id: str = ""
    response_text: str = ""
    problem_stem: str = ""
    stem_echo_or_boilerplate: bool = False
    retry_after_hint: bool = False


_ECHO_PUNCT_RE = re.compile(
    r"[\s$\\,.;:!?，。；：！？、·\-—_()（）\[\]【】\"'`~～…|]+"
)
_ECHO_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]")

# Hollow meta-talk / cliché phrases that carry zero actual problem-solving evidence.
# Intentionally avoids bare True/False / Yes/No / option tokens so concise valid
# answers ("A", "2", "x = 1", "True", "收敛") are never misclassified.
_EXACT_BOILERPLATE_NORM: frozenset[str] = frozenset(
    {
        "懂了",
        "明白了",
        "我知道了",
        "知道了",
        "理解了",
        "了解了",
        "清楚了",
        "会了",
        "掌握了",
        "学会了",
        "搞懂了",
        "搞明白了",
        "原来如此",
        "思路清晰",
        "思路清晰了",
        "思路明确",
        "思路明确了",
        "差不多懂了",
        "大概明白了",
        "好的",
        "好的老师",
        "谢谢老师",
        "收到",
        "同意",
        "嗯",
        "嗯嗯",
        "哦",
        "哦哦",
        "略",
        "如题",
        "如题所示",
        "如题所示的",
        "如上所示",
        "同上",
        "易证",
        "易得",
        "显而易见",
        "显而易见的",
        "显然",
        "显然的",
        "不言而喻",
        "一目了然",
        "同理",
        "同理可得",
        "同理可证",
        "综上所述",
        "代入公式",
        "代入公式即可",
        "直接套公式",
        "套公式",
        "套公式就行",
        "套公式即可",
        "按公式算",
        "按公式算就行",
        "按公式计算就行",
        "按步骤推导",
        "按步骤推导即可",
        "按步骤算就行",
        "照着提示做",
        "照着提示做就行",
        "按照提示做就行",
        "我知道怎么做了",
        "就是这样",
        "就是这样算",
        "就是这样算的",
        "根据题意可得",
        "根据题意可知",
        "gotit",
        "gotcha",
        "isee",
        "iunderstand",
        "understood",
        "makessense",
        "thatmakessense",
        "makestotalsense",
        "ok",
        "okay",
        "soundsgood",
        "allclear",
        "crystalclear",
        "trivial",
        "trivially",
        "obvious",
        "obviously",
        "selfevident",
        "straightforward",
        "easy",
        "asstated",
        "asstatedintheproblem",
        "asabove",
        "seeabove",
        "sameasabove",
        "applytheformula",
        "plugintheformula",
        "plugintotheformula",
        "justplugintheformula",
        "justplugintotheformula",
        "justapplytheformula",
        "justusetheformula",
        "usetheformula",
        "bytheformula",
        "bythetheorem",
        "followthehint",
        "followthesteps",
        "iknowhowtodoit",
        "done",
    }
)

_EN_CLICHE_ATOM = (
    r"(?:(?:just|so|too|very|quite|pretty|really|totally|completely|super|simply|merely)\s+){0,2}"
    r"(?:"
    r"(?<!non-)obvious(?:ly)?"
    r"|(?<!non-)trivial(?:ly)?(?!\s+(?:solution|solutions|subgroup|subspace|topology|zero|zeros|case|root|roots|representation|equilibrium|ideal|bundle|ring|group|vector|homomorphism|isomorphism|extension|character|measure|metric|partition|divisor|factor|bound|knot|module|algebra|manifold|element|matrix|function|map|graph|tree|code)\b)"
    r"|self[\s-](?:evident|explanatory)"
    r"|straightforward"
    r"|easy(?!\s+(?:axis|axes|plane|direction|magnetization)\b)"
    r")"
)

_BOILERPLATE_PHRASE_RE = re.compile(
    r"(?:"
    r"老师(?:讲|说|分析|写|给)?(?:得|的)?(?:很|挺|非常|太)?(?:清楚|明白|透彻|有道理|好|对)了?"
    r"|(?:好的|谢谢|多谢)老师"
    r"|我?(?:差不多|大概|基本|完全|彻底|已经|现在)?(?:懂了|明白了|知道了|理解了|会了|清楚了|了解了|掌握了|学会了|搞懂了|搞明白了)"
    r"|(?:那?我)?(?:这就|马上|现在|接下来)(?:去|来)?(?:算|做|写|解|推|试试|试一下)"
    r"|(?:这(?:道|个)?题)?(?:其实|本来|原来|无非)?就是(?:考|考查|考察)(?:这|那)?个?(?:知识点|考点|公式|定理|概念|方法)(?:嘛|吧|呀|啊)?"
    r"|(?:这(?:道|个)?题)(?:很|挺|太|非常|真|确实)?简单(?:的|了|嘛|啊)?"
    r"|(?:很|挺|太|非常|真|确实)简单(?:的|了|嘛|啊)?(?=$|[\s，。；！？,.!?])"
    r"|(?:很|非常|挺|太|真|比较)?容易(?:的|了|嘛|吧|啊)?(?=$|[\s，。；！？,.!?])"
    r"|(?:很|非常|挺|太)?容易(?:得出|看出|证明|求得|得到|知道|推导|算出来|理解)(?:的|了)?"
    r"|(?:思路|方向|步骤|方法)(?:已经)?(?:很|挺|非常)?(?:清晰|明确|清楚|明白了?)了?"
    r"|(?:略去|省去|省略)(?:过程|步骤|推导|计算|证明)?|(?:过程|步骤|推导|计算|证明|解法)略"
    r"|(?:见|看|参照|参考)(?:教材|课本|书上|讲义|上文|上面|题干|原题|例题)(?:即可|就行|就行了|吧)?"
    r"|(?:上面|前面|刚才)(?:讲|说|写|给|提)过?的(?:那样|那个|方法|公式|步骤|结论)?"
    r"|原来如此|收到|同意|好的|嗯+|哦+|略"
    r"|(?:直接|只要|只需要|只需|就是|就)?(?:套用?|代入?|按|按照|根据|使用|用|照着|顺着)"
    r"(?:这个|一下|上面(?:的)?|刚才(?:讲|给|说)?(?:的)?|常规(?:的)?){0,2}(?:公式|定理|定义|法则|步骤|提示|题意|条件|方法|思路)"
    r"(?:来|去)?(?:一步步|逐步|慢慢)?(?:算|计算|求|推导|化简|解|做|写|代入)?(?:就(?:行|可以|好了|完了|能(?:算|求|做|推)?出来了?)|即可|可得|可证|就行|就行了|即可得到(?:答案|结果)?)?(?:了|的)?"
    r"|(?:直接|只要|只需要|只需|就是|就)?(?:套用?|代入?|计算|算|做|写|推|推导|照抄|照着写)(?:一下)?(?:就(?:行|可以|好了|完了|能(?:算|求|做|推)?出来了?)|即可|可得|可证|就行了)(?:了|的)?"
    r"|同理(?:可得|可证)?|(?:很|非常|太|再)?显而易见(?:的|了|嘛|吧|啊)?|(?:很|非常|太)?显然(?:的|易[见得证]|如此|成立|可得|可证|了|嘛|吧|啊)?|不言而喻(?:的)?|一目了然(?:的)?|易(?:证|得)|综上所述|如(?:题|上)(?:所示)?(?:的)?|同上(?:题|所示)?|就是这样(?:算的?)?|我知道怎么做了"
    r"|(?:这道|这个|这|本|原)?(?:题目|题干|原题|题)(?:(?:其实)?(?:说|说了|给了|给出|已知|让我|让我们|要求(?:我们)?|问的是|问|就是求)|的)?"
    r"|根据题意(?:可知|可得)?"
    r"|\b(?:(?:(?:it|that|this)\s+is|(?:it|that)'s)\s+(?:an?\s+)?"
    + _EN_CLICHE_ATOM
    + r"(?:\s*(?:,|and|or)\s*"
    + _EN_CLICHE_ATOM
    + r"){0,2}(?:\s+one)?(?:\s+(?:to\s+(?:compute|calculate|get|find|solve|see|show|prove|verify|derive|do)|from\s+(?:the\s+)?(?:problem|question|stem|above|given|textbook|definition|theorem)|by\s+(?:inspection|observation|definition|symmetry)))?(?=\s*(?:$|[.,;!?]))"
    r"|(?:an?\s+)?"
    + _EN_CLICHE_ATOM
    + r"(?:\s*(?:,|and|or)\s*"
    + _EN_CLICHE_ATOM
    + r"){0,2}(?:\s+one)?(?:\s+(?:to\s+(?:compute|calculate|get|find|solve|see|show|prove|verify|derive|do)|from\s+(?:the\s+)?(?:problem|question|stem|above|given|textbook|definition|theorem)|by\s+(?:inspection|observation|definition|symmetry)))?"
    r"|got\s+it|gotcha|i\s+see(?:\s+what\s+you\s+mean)?|i\s+understand|understood"
    r"|(?:that\s+)?makes\s+(?:total\s+|complete\s+|perfect\s+)?sense(?:\s+now)?"
    r"|now\s+i\s+(?:get|see|understand)\s+it|i\s+get\s+it(?:\s+now)?"
    r"|ok(?:ay)?|sounds\s+good|all\s+clear|crystal\s+clear|same\s+as\s+above|as\s+above|see\s+above"
    r"|left\s+(?:as\s+an?\s+exercise|to\s+the\s+reader)"
    r"|(?:as\s+)?(?:stated|shown|given|mentioned|derived|proved|proven|explained)(?:\s+(?:above|below|earlier|before|in\s+the\s+(?:problem|question|textbook|book|notes|example)))?"
    r"|(?:see|check|refer\s+to|in)\s+(?:the\s+)?(?:textbook|book|notes|problem|question|above|below|example)"
    r"|from\s+(?:the\s+)?(?:problem|question|stem|above|textbook)|by\s+inspection"
    r"|i\s+know\s+how\s+to\s+do\s+it"
    r"|the\s+(?:problem|question)\s+(?:says|states|asks)|given\s+that"
    r"|(?:i\s+)?(?:will|can|could|'ll)\s+(?:just\s+|simply\s+)?(?:follow\s+the\s+(?:steps|hint)|solve\s+it(?:\s+(?:using|with|by)\s+the\s+(?:formula|steps|hint|theorem|method))?)"
    r"|(?:(?:to|just|simply|merely)\s+){0,2}(?:apply(?:ing)?|us(?:e|ing)|plug(?:ging)?\s+in(?:to)?|follow(?:ing)?|substitut(?:e|ing)\s+in(?:to)?)\s+(?:the\s+|this\s+|that\s+)?(?:formula|theorem|definition|hint|steps|method|rule|equation)s?"
    r"|to\s+(?:solve|compute|find|get)\s+it(?:\s+now)?|by\s+the\s+(?:formula|theorem))\b"
    r")",
    re.IGNORECASE,
)

_ECHO_CONNECTOR_RE = re.compile(
    r"(?:"
    r"(?:最小值|最大值|极小值|极大值|答案|结果|解集|实数解|解|值|极限|概率|导数|积分|斜率|范围|区间)\s*(?:应该|应当|肯定|一定|必然|其实|本来|无非|大概|可能|就|都|也){0,2}(?:(?:是|为|等于)\s*(?::|：)?|=|≈|∈|:|：)"
    r"|我们|就是|其实|本来|寻找|找|求|求解|计算|所以|因此|综上|并且|而且|以及|答案|答|解|是什么|是多少|怎么(?:求|做|算|解)|如何(?:求|做|算|解)|嘛|吧|呀|啊|呢|哈"
    r"|\b(?:(?:the|this|that)\s+)?(?:final\s+)?(?:answer|result|solution|minimum(?:\s+value)?|maximum(?:\s+value)?|min|max|value|root|limit|derivative|integral|probability|slope|range)(?:\s+(?:(?:must|should|will|would|can)\s+be|is|equals?)\b\s*(?::|=)?|\s*(?:=|:))"
    r"|\b(?:what\s+is|how\s+to\s+(?:find|solve|compute))\b"
    r")",
    re.IGNORECASE,
)

_ZH_ANSWER_CLAIM_RE = re.compile(
    r"(?:最小值|最大值|极小值|极大值|答案|结果|解集|实数解|解|值|极限|概率|导数|积分|斜率|范围|区间|速度|加速度|质量|浓度|压强|温度|面积|体积|长度|电流|电压|电阻|周期|频率|个数|条数|次数)\s*(?:(?:是|为|等于)\s*(?::|：)?|=|≈|∈|:|：)\s*([^\s，。；！？,;]+)",
)
_EN_ANSWER_CLAIM_RE = re.compile(
    r"\b(?:answer|result|minimum(?:\s+value)?|maximum(?:\s+value)?|min|max|limit|value|probability|solution|root|slope|integral|derivative|range)(?:\s+(?:is|equals?)\b\s*(?::|=)?|\s*(?:=|:))\s*([^\s,;.!?]+)"
    r"|(?<!\bwhat\s)(?<!\bwhere\s)\b(?:is|equals?)\s+([\-+]?\d+(?:\.\d+)?(?:/\d+)?)\b",
    re.IGNORECASE,
)
_EQUATION_CLAIM_RE = re.compile(
    r"([A-Za-z0-9_()^'/\[\]\\{}\s.+\-*]+?)\s*(?:=|≈)\s*([\-+]?[A-Za-z0-9_()^'/\[\]\\{}\.]+)",
)
_HOLLOW_CLAIM_VALUES: frozenset[str] = frozenset(
    {
        "?",
        "？",
        "多少",
        "什么",
        "未知",
        "待求",
        "x",
        "unknown",
        "what",
        "的",
        "了",
        "并且",
        "而且",
        "以及",
    }
)
_EN_STOPWORD_CLAIM_VALUES: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
        "to",
        "of",
        "in",
        "on",
        "at",
        "by",
        "for",
        "from",
        "with",
        "as",
        "that",
        "this",
        "it",
        "be",
        "is",
        "are",
        "was",
        "were",
        "just",
        "simply",
        "very",
        "so",
        "really",
        "quite",
        "pretty",
        "too",
        "only",
        "merely",
        "already",
    }
)
_CLAUSE_END_RE = re.compile(r"[，。；！？,;!\?\n]")
_CHOICE_DISJUNCTION_ZH_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9]{1,8})\s*还是\s*([\u4e00-\u9fffA-Za-z0-9]{1,8})"
)
_CHOICE_WHICH_ZH_RE = re.compile(r"(?:与|和|跟).{1,12}?哪个(?:是|为)")
_CHOICE_DISJUNCTION_EN_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*)?)\s+or\s+(?:the\s+|an?\s+)?([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*)?)\b",
    re.IGNORECASE,
)
_INTERROGATIVE_OR_DISJUNCTION_RE = re.compile(
    r"[?？]|还是|或者|哪个|是否|\b(?:or|which|whether)\b",
    re.IGNORECASE,
)


def _norm_echo_text(text: str) -> str:
    return _ECHO_PUNCT_RE.sub("", str(text or "").casefold())


def _extract_echo_units(text: str) -> list[str]:
    clean = str(text or "").casefold().replace("$", " ").replace("\\", " ")
    return _ECHO_TOKEN_RE.findall(clean)


def _is_hollow_claim_value(val_raw: str) -> bool:
    """Return True when a claimed answer token is empty, hollow, or boilerplate cliché."""
    val_norm = _norm_echo_text(val_raw)
    if not val_norm or val_norm in _HOLLOW_CLAIM_VALUES or val_norm in _EXACT_BOILERPLATE_NORM:
        return True
    stripped = _BOILERPLATE_PHRASE_RE.sub(" ", val_raw)
    if not _norm_echo_text(stripped):
        return True
    return not _norm_echo_text(_ECHO_CONNECTOR_RE.sub(" ", stripped))


def _is_stem_echoed_clause(clause_raw: str, val_raw: str, norm_stem: str) -> bool:
    """Return True when the post-cue claim merely echoes an expression/clause from *norm_stem*."""
    if not norm_stem:
        return False
    clause_norm = _norm_echo_text(clause_raw)
    val_norm = _norm_echo_text(val_raw)
    # Never treat short pure-numeric/single-letter answers ("2", "-3", "A") as stem echoes.
    if re.fullmatch(r"[\-+]?\d+(?:\.\d+)?(?:/\d+)?|[A-Za-z]", val_raw.strip()):
        if not re.match(r"^\s*(?:=|≈)", clause_raw[len(val_raw) :]):
            return False
    if len(clause_norm) >= 4 and clause_norm in norm_stem:
        return True
    if len(val_norm) >= 4 and val_norm in norm_stem:
        return True
    return False


def _is_selective_choice_answer(raw_resp: str, raw_stem: str) -> bool:
    """Return True when *raw_stem* is an explicit A-or-B/which choice and *raw_resp* selects one side."""
    if not raw_stem or _INTERROGATIVE_OR_DISJUNCTION_RE.search(raw_resp):
        return False

    resp_low = raw_resp.casefold()
    zh_choice = _CHOICE_DISJUNCTION_ZH_RE.search(raw_stem)
    if zh_choice is not None:
        left_raw, right_raw = zh_choice.group(1), zh_choice.group(2)
        opt_len = min(len(left_raw), len(right_raw))
        left_opt = left_raw[-opt_len:] if opt_len >= 1 else left_raw
        right_opt = right_raw[:opt_len] if opt_len >= 1 else right_raw
        has_left = bool(left_opt) and left_opt.casefold() in resp_low
        has_right = bool(right_opt) and right_opt.casefold() in resp_low
        if has_left ^ has_right:
            return True

    if _CHOICE_WHICH_ZH_RE.search(raw_stem) and ("是" in raw_resp or "为" in raw_resp):
        if "与" not in raw_resp and "和" not in raw_resp:
            return True

    is_en_q = "?" in raw_stem or bool(
        re.match(r"^\s*(?:is|are|does|do|can|will|would|which|whether)\b", raw_stem, re.IGNORECASE)
    )
    if is_en_q:
        for match in _CHOICE_DISJUNCTION_EN_RE.finditer(raw_stem):
            left_words = [w.casefold() for w in match.group(1).split()]
            right_words = [w.casefold() for w in match.group(2).split()]
            left_only = [w for w in left_words if w not in right_words and w not in _EN_STOPWORD_CLAIM_VALUES]
            right_only = [w for w in right_words if w not in left_words and w not in _EN_STOPWORD_CLAIM_VALUES]
            if not left_only or not right_only:
                continue

            def _word_matches(word: str) -> bool:
                stem_prefix = word[:-1] if len(word) >= 5 and word.endswith("e") else word
                return bool(
                    re.search(rf"(?<![a-z-]){re.escape(stem_prefix)}[a-z]*(?![a-z-])", resp_low)
                )

            has_left = any(_word_matches(w) for w in left_only)
            has_right = any(_word_matches(w) for w in right_only)
            if has_left ^ has_right:
                return True
    return False


def _has_new_answer_claim(raw_resp: str, raw_stem: str) -> bool:
    """Return True when *raw_resp* asserts a concrete answer/value/equation not stated in *raw_stem*."""
    norm_stem = _norm_echo_text(raw_stem)
    for pattern in (_ZH_ANSWER_CLAIM_RE, _EN_ANSWER_CLAIM_RE):
        for match in pattern.finditer(raw_resp):
            raw_group = next((g for g in match.groups() if g is not None), "")
            val_raw = raw_group.strip().strip(".,;!?，。；！？")
            tail_raw = raw_resp[match.end() :]
            end_m = _CLAUSE_END_RE.search(tail_raw)
            clause_tail = tail_raw[: end_m.start()] if end_m else tail_raw
            clause_raw = f"{val_raw}{clause_tail}".strip()

            # Resolve English function-word prefixes ("the zero vector", "to the left")
            # while never allowing bare stopwords ("the", "to", "a") to pose as answers.
            if pattern is _EN_ANSWER_CLAIM_RE and val_raw.casefold() in _EN_STOPWORD_CLAIM_VALUES:
                is_single_upper_choice = len(val_raw) == 1 and val_raw.isupper() and not clause_tail.strip()
                if not is_single_upper_choice:
                    tail_tokens = [
                        tok.strip(".,;!?")
                        for tok in clause_tail.split()
                        if tok.strip(".,;!?")
                        and tok.strip(".,;!?").casefold() not in _EN_STOPWORD_CLAIM_VALUES
                    ]
                    if not tail_tokens:
                        continue
                    val_raw = tail_tokens[0]

            if _is_hollow_claim_value(val_raw) or _is_hollow_claim_value(clause_raw):
                continue
            if _is_stem_echoed_clause(clause_raw, val_raw, norm_stem):
                continue
            claim_norm = _norm_echo_text(match.group(0))
            if claim_norm and claim_norm not in norm_stem:
                return True

    for match in _EQUATION_CLAIM_RE.finditer(raw_resp):
        lhs = _norm_echo_text(match.group(1))
        rhs_raw = match.group(2)
        rhs = _norm_echo_text(rhs_raw)
        if not lhs or not rhs or _is_hollow_claim_value(rhs_raw):
            continue
        eq_fp = f"{lhs}={rhs}"
        if eq_fp not in norm_stem and f"={rhs}" not in norm_stem:
            return True
    return False


def is_stem_echo_or_boilerplate(
    response_text: str,
    problem_stem: str = "",
) -> bool:
    """Return True when *response_text* is pure boilerplate/cliché or merely echoes *problem_stem*.

    Designed to block weak-grader false positives where a learner writes "懂了/套公式就行"
    or copies/paraphrases the prompt text without supplying any genuine derivation or answer,
    while never rejecting legitimate short answers ("A", "2", "x = 1", "True", "收敛", "clear")
    or substantive solutions that restate the givens before stating the answer.
    """
    raw_resp = str(response_text or "").strip()
    if not raw_resp:
        return False

    norm_resp = _norm_echo_text(raw_resp)
    if not norm_resp:
        return True
    if norm_resp in _EXACT_BOILERPLATE_NORM:
        return True

    stripped_resp = _BOILERPLATE_PHRASE_RE.sub(" ", raw_resp)
    residual_norm = _norm_echo_text(stripped_resp)
    if not residual_norm:
        return True

    # Strip trailing interjections/connectors & empty answer cues when checking pure boilerplate remnants
    echo_body = _ECHO_CONNECTOR_RE.sub(" ", stripped_resp)
    echo_norm = _norm_echo_text(echo_body)
    if not echo_norm:
        return True

    raw_stem = str(problem_stem or "").strip()
    if _has_new_answer_claim(stripped_resp, raw_stem):
        return False

    if not raw_stem:
        return False

    if _is_selective_choice_answer(stripped_resp, raw_stem):
        return False

    norm_stem = _norm_echo_text(raw_stem)
    if len(norm_stem) < 8:
        return False

    # Never flag concise atomic answers (e.g. "x=1", "2", "A", "H2O") as stem echoes.
    if len(echo_norm) < 6:
        return False

    if (
        residual_norm in norm_stem
        and (len(residual_norm) >= 8 or len(residual_norm) / len(norm_stem) >= 0.45)
    ) or (
        echo_norm in norm_stem
        and (len(echo_norm) >= 8 or len(echo_norm) / len(norm_stem) >= 0.45)
    ):
        return True

    resp_units = _extract_echo_units(echo_body)
    stem_units = _extract_echo_units(raw_stem)
    if not resp_units or not stem_units:
        return False

    stem_unit_set = set(stem_units)
    matched = sum(1 for u in resp_units if u in stem_unit_set)
    novel = [u for u in resp_units if u not in stem_unit_set]
    in_stem_ratio = matched / len(resp_units)
    coverage = len(set(resp_units) & stem_unit_set) / len(stem_unit_set)
    return (
        len(echo_norm) >= 8
        and in_stem_ratio >= 0.78
        and len(novel) <= 3
        and coverage >= 0.45
    )


def _coerce_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no"}:
            return False
    return None


def _coerce_nonneg_int(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    try:
        parsed = float(value)
        if not math.isfinite(parsed):
            return 0
        return max(0, int(parsed))
    except (TypeError, ValueError):
        return 0


def _coerce_passed_value(value: Any) -> bool | float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        val = float(value)
        if not math.isfinite(val):
            return False
        return max(0.0, min(1.0, val))
    if isinstance(value, str):
        low = value.strip().lower()
        if not low:
            return None
        if low in {"true", "yes", "correct", "pass", "passed"}:
            return True
        if low in {"false", "no", "incorrect", "wrong", "fail", "failed"}:
            return False
        if low == "partial":
            return 0.5
        try:
            val = float(low)
            if not math.isfinite(val):
                return False
            return max(0.0, min(1.0, val))
        except ValueError:
            return None
    return None


def _first_present_bool(
    *values: Any,
    default: bool = False,
) -> bool:
    for val in values:
        coerced = _coerce_optional_bool(val)
        if coerced is not None:
            return coerced
    return default


def _any_truthy_flag(*values: Any) -> bool:
    return any(_coerce_optional_bool(val) is True for val in values)


def _is_stem_echo_attempt(attempt: VerificationAttempt) -> bool:
    return bool(attempt.stem_echo_or_boilerplate) or is_stem_echo_or_boilerplate(
        attempt.response_text, attempt.problem_stem
    )


def _is_non_independent_repeat(attempt: VerificationAttempt) -> bool:
    return bool(attempt.retry_after_hint) or attempt.parallel_unseen is False


def _attempt_consumed_assistance(attempt: VerificationAttempt) -> bool:
    """Return True when the attempt genuinely consumed hints, scaffolding, or worked-example aid."""
    explicit_aid = (
        _coerce_nonneg_int(attempt.hint_level_used) > 0
        or bool(attempt.scaffold_assisted)
        or bool(attempt.worked_example_referenced)
    )
    if attempt.stem_echo_or_boilerplate:
        return explicit_aid
    return explicit_aid or not bool(attempt.independent)


def _effective_independent(attempt: VerificationAttempt) -> bool:
    """Return True iff *attempt* had zero hints, zero scaffolding, zero worked-example aid,
    is not a stem-echo/boilerplate reply, and is not a post-hint / non-parallel repeat."""
    return (
        bool(attempt.independent)
        and _coerce_nonneg_int(attempt.hint_level_used) == 0
        and not bool(attempt.scaffold_assisted)
        and not bool(attempt.worked_example_referenced)
        and not _is_stem_echo_attempt(attempt)
        and not _is_non_independent_repeat(attempt)
    )


def _normalize_verification_attempt(
    attempt: VerificationAttempt | Mapping[str, Any],
) -> VerificationAttempt:
    if isinstance(attempt, VerificationAttempt):
        echo = _is_stem_echo_attempt(attempt)
        eff_passed: bool | float = False if echo else attempt.passed
        eff_ind = False if echo else _effective_independent(attempt)
        eff_unprompted = bool(attempt.unprompted_recall) and eff_ind
        eff_hint = _coerce_nonneg_int(attempt.hint_level_used)
        if (
            eff_passed == attempt.passed
            and eff_ind == attempt.independent
            and eff_unprompted == attempt.unprompted_recall
            and echo == attempt.stem_echo_or_boilerplate
            and eff_hint == attempt.hint_level_used
        ):
            return attempt
        return VerificationAttempt(
            passed=eff_passed,
            independent=eff_ind,
            unprompted_recall=eff_unprompted,
            after_direct_explanation=attempt.after_direct_explanation,
            angle=attempt.angle,
            hint_level_used=eff_hint,
            scaffold_assisted=bool(attempt.scaffold_assisted),
            worked_example_referenced=bool(attempt.worked_example_referenced),
            parallel_unseen=attempt.parallel_unseen,
            problem_id=str(attempt.problem_id or "").strip(),
            response_text=str(attempt.response_text or ""),
            problem_stem=str(attempt.problem_stem or ""),
            stem_echo_or_boilerplate=echo,
            retry_after_hint=bool(attempt.retry_after_hint),
        )
    return verification_attempt_from_event(attempt)


def _resolve_sequence_attempts(
    attempts: Sequence[VerificationAttempt | Mapping[str, Any]],
) -> list[VerificationAttempt]:
    """Normalize attempts chronologically and taint any repeat of a previously hinted problem.

    If a learner consumes hints/scaffolding/worked-example aid on ``problem_id="P1"``
    (or on an identical ``problem_stem``, or on an anonymous hinted problem not followed
    by an explicit ``parallel_unseen=True`` / new problem identity) and subsequently
    re-answers claiming ``independent=True``, the repeat is downgraded to
    ``independent=False, retry_after_hint=True, parallel_unseen=False`` so it is never
    misclassified as an ``independent_pass``.
    """
    resolved: list[VerificationAttempt] = []
    hinted_problem_ids: set[str] = set()
    hinted_stem_fps: set[str] = set()
    anonymous_hint_pending = False
    for raw in attempts:
        norm = _normalize_verification_attempt(raw)
        pid = str(norm.problem_id or "").strip()
        stem_fp = _norm_echo_text(norm.problem_stem)
        matches_hinted_problem = (bool(pid) and pid in hinted_problem_ids) or (
            len(stem_fp) >= 4 and stem_fp in hinted_stem_fps
        )
        unverified_post_hint_retry = (
            anonymous_hint_pending
            and not pid
            and len(stem_fp) < 4
            and norm.parallel_unseen is not True
            and not norm.stem_echo_or_boilerplate
            and _effective_independent(norm)
        )
        if matches_hinted_problem or unverified_post_hint_retry:
            norm = VerificationAttempt(
                passed=norm.passed,
                independent=False,
                unprompted_recall=False,
                after_direct_explanation=norm.after_direct_explanation,
                angle=norm.angle,
                hint_level_used=norm.hint_level_used,
                scaffold_assisted=True,
                worked_example_referenced=norm.worked_example_referenced,
                parallel_unseen=False,
                problem_id=pid,
                response_text=norm.response_text,
                problem_stem=norm.problem_stem,
                stem_echo_or_boilerplate=norm.stem_echo_or_boilerplate,
                retry_after_hint=True,
            )
        elif norm.parallel_unseen is True or pid or len(stem_fp) >= 4:
            anonymous_hint_pending = False

        if _attempt_consumed_assistance(norm):
            if pid:
                hinted_problem_ids.add(pid)
            if len(stem_fp) >= 4:
                hinted_stem_fps.add(stem_fp)
            if (
                not pid
                and len(stem_fp) < 4
                and (
                    _coerce_nonneg_int(norm.hint_level_used) > 0
                    or bool(norm.worked_example_referenced)
                    or (bool(norm.scaffold_assisted) and not _is_passing_outcome(norm.passed))
                )
            ):
                anonymous_hint_pending = True
        resolved.append(norm)
    return resolved


def verification_attempt_from_event(
    event: Mapping[str, Any],
    *,
    passed: bool | float | None = None,
    angle: str = "canonical",
) -> VerificationAttempt:
    """Construct a VerificationAttempt from a practice review or legacy mastery event.

    Asymmetric Cognitive Trust & ZPD Assistance Firewall:
    - Any event marked ``self_report=True``, ``trust_tier == "L1_flashcard"``,
      or ``grading_tier == "self_report"`` is strictly forced to
      ``independent=False, unprompted_recall=False`` so it never earns promotion
      credit toward L2 mastery or Boss unlock.
    - Any explicit assistance signal (``hint_level_used > 0``, ``hints_used > 0``,
      ``answer_revealed=True``, ``assisted=True``, ``scaffold_assisted=True``,
      ``sub_scaffold_answered=True``, ``worked_example_referenced=True``)
      likewise forces ``independent=False, unprompted_recall=False`` even if a
      caller also sets ``independent=True``.
    - Legacy records omitting assistance/independence keys degrade smoothly to
      ``independent=True, unprompted_recall=True`` without breaking old data.
    """
    raw_outcome = event.get("outcome")
    if isinstance(raw_outcome, Mapping):
        outcome: Mapping[str, Any] = raw_outcome
    elif isinstance(event.get("outcome_json"), str):
        try:
            parsed = json.loads(str(event["outcome_json"]) or "{}")
            outcome = parsed if isinstance(parsed, Mapping) else {}
        except ValueError:
            outcome = {}
    else:
        outcome = {}

    is_l1_self_report = (
        _any_truthy_flag(event.get("self_report"), outcome.get("self_report"))
        or event.get("trust_tier") == "L1_flashcard"
        or outcome.get("trust_tier") == "L1_flashcard"
        or event.get("grading_tier") == "self_report"
        or outcome.get("grading_tier") == "self_report"
    )

    resolved_passed: bool | float = False
    if passed is not None:
        coerced_explicit = _coerce_passed_value(passed)
        resolved_passed = coerced_explicit if coerced_explicit is not None else False
    else:
        for candidate in (
            outcome.get("correct"),
            event.get("passed"),
            event.get("is_correct"),
            event.get("correct"),
            event.get("result"),
            outcome.get("result"),
        ):
            coerced = _coerce_passed_value(candidate)
            if coerced is not None:
                resolved_passed = coerced
                break

    resolved_angle = str(
        event.get("angle") or outcome.get("angle") or angle or "canonical"
    )
    after_direct = _first_present_bool(
        event.get("after_direct_explanation"),
        outcome.get("after_direct_explanation"),
        default=False,
    )
    hint_flag_used = _any_truthy_flag(
        event.get("hints_used") if isinstance(event.get("hints_used"), bool) else None,
        outcome.get("hints_used") if isinstance(outcome.get("hints_used"), bool) else None,
        event.get("hint_used"),
        outcome.get("hint_used"),
    )
    hint_level = max(
        _coerce_nonneg_int(event.get("hint_level_used")),
        _coerce_nonneg_int(outcome.get("hint_level_used")),
        _coerce_nonneg_int(event.get("hints_used")),
        _coerce_nonneg_int(outcome.get("hints_used")),
        1 if hint_flag_used else 0,
    )
    revealed = _any_truthy_flag(
        event.get("answer_revealed"),
        outcome.get("answer_revealed"),
    )
    scaffold_assisted = _any_truthy_flag(
        event.get("assisted"),
        outcome.get("assisted"),
        event.get("scaffold_assisted"),
        outcome.get("scaffold_assisted"),
        event.get("sub_scaffold_answered"),
        outcome.get("sub_scaffold_answered"),
    )
    worked_example_ref = _any_truthy_flag(
        event.get("worked_example_referenced"),
        outcome.get("worked_example_referenced"),
        event.get("after_worked_example"),
        outcome.get("after_worked_example"),
        event.get("worked_example_revealed"),
        outcome.get("worked_example_revealed"),
    )
    parallel_unseen = _coerce_optional_bool(
        event.get("parallel_unseen")
        if event.get("parallel_unseen") is not None
        else (
            outcome.get("parallel_unseen")
            if outcome.get("parallel_unseen") is not None
            else (
                event.get("unseen")
                if event.get("unseen") is not None
                else outcome.get("unseen")
            )
        )
    )
    problem_id = str(
        event.get("problem_id")
        or outcome.get("problem_id")
        or event.get("question_id")
        or outcome.get("question_id")
        or event.get("item_id")
        or outcome.get("item_id")
        or ""
    ).strip()
    response_text = str(
        event.get("response_text")
        or outcome.get("response_text")
        or event.get("user_answer")
        or outcome.get("user_answer")
        or event.get("student_answer")
        or outcome.get("student_answer")
        or event.get("answer_text")
        or outcome.get("answer_text")
        or ""
    )
    problem_stem = str(
        event.get("problem_stem")
        or outcome.get("problem_stem")
        or event.get("question_stem")
        or outcome.get("question_stem")
        or event.get("stem")
        or outcome.get("stem")
        or ""
    )
    retry_after_hint = _any_truthy_flag(
        event.get("retry_after_hint"),
        outcome.get("retry_after_hint"),
        event.get("reanswered_after_hint"),
        outcome.get("reanswered_after_hint"),
        event.get("same_problem_after_hint"),
        outcome.get("same_problem_after_hint"),
        event.get("same_problem_retry"),
        outcome.get("same_problem_retry"),
        event.get("prior_hint_consumed"),
        outcome.get("prior_hint_consumed"),
    )
    stem_echo = _any_truthy_flag(
        event.get("stem_echo_or_boilerplate"),
        outcome.get("stem_echo_or_boilerplate"),
        event.get("stem_echo"),
        outcome.get("stem_echo"),
        event.get("is_stem_echo"),
        outcome.get("is_stem_echo"),
        event.get("boilerplate_reply"),
        outcome.get("boilerplate_reply"),
        event.get("is_boilerplate"),
        outcome.get("is_boilerplate"),
        event.get("rote_echo"),
        outcome.get("rote_echo"),
    ) or is_stem_echo_or_boilerplate(response_text, problem_stem)

    if stem_echo:
        return VerificationAttempt(
            passed=False,
            independent=False,
            unprompted_recall=False,
            after_direct_explanation=after_direct,
            angle=resolved_angle,
            hint_level_used=hint_level,
            scaffold_assisted=scaffold_assisted or revealed,
            worked_example_referenced=worked_example_ref,
            parallel_unseen=parallel_unseen,
            problem_id=problem_id,
            response_text=response_text,
            problem_stem=problem_stem,
            stem_echo_or_boilerplate=True,
            retry_after_hint=retry_after_hint,
        )

    if is_l1_self_report:
        return VerificationAttempt(
            passed=resolved_passed,
            independent=False,
            unprompted_recall=False,
            after_direct_explanation=after_direct,
            angle=resolved_angle,
            hint_level_used=hint_level,
            scaffold_assisted=True,
            worked_example_referenced=worked_example_ref,
            parallel_unseen=parallel_unseen,
            problem_id=problem_id,
            response_text=response_text,
            problem_stem=problem_stem,
            stem_echo_or_boilerplate=False,
            retry_after_hint=retry_after_hint,
        )

    explicitly_assisted = (
        hint_level > 0
        or revealed
        or scaffold_assisted
        or worked_example_ref
        or retry_after_hint
        or parallel_unseen is False
    )
    raw_independent = _first_present_bool(
        event.get("independent"),
        outcome.get("independent"),
        default=not explicitly_assisted,
    )
    raw_unprompted = _first_present_bool(
        event.get("unprompted_recall"),
        outcome.get("unprompted_recall"),
        default=not explicitly_assisted,
    )
    independent = False if explicitly_assisted else raw_independent
    unprompted = False if explicitly_assisted else (raw_unprompted and independent)
    return VerificationAttempt(
        passed=resolved_passed,
        independent=independent,
        unprompted_recall=unprompted,
        after_direct_explanation=after_direct,
        angle=resolved_angle,
        hint_level_used=hint_level,
        scaffold_assisted=scaffold_assisted or revealed,
        worked_example_referenced=worked_example_ref,
        parallel_unseen=parallel_unseen,
        problem_id=problem_id,
        response_text=response_text,
        problem_stem=problem_stem,
        stem_echo_or_boilerplate=False,
        retry_after_hint=retry_after_hint,
    )


@dataclass(frozen=True)
class DualVerificationDecision:
    """Outcome of M8-A dual independent verification & different-angle re-test."""

    eligible_for_promotion: bool
    score: float
    independent_pass_count: int
    unprompted_recall_pass_count: int
    requires_different_angle_retest: bool
    different_angle_passed: bool
    reason: str


def _is_passing_outcome(passed: bool | float) -> bool:
    if isinstance(passed, bool):
        return passed
    val = float(passed)
    return math.isfinite(val) and val >= 0.9


def _normalize_angle(angle: str) -> str:
    return " ".join(str(angle or "").strip().casefold().split()) or "canonical"


def needs_different_angle_retest(
    attempts: Sequence[VerificationAttempt],
    *,
    direct_explanation_given: bool = False,
    explained_angle: str = "canonical",
) -> bool:
    """Return True when a direct explanation requires a passing unprompted re-test from a new angle."""
    after_indices = [i for i, a in enumerate(attempts) if a.after_direct_explanation]
    had_direct = bool(direct_explanation_given) or bool(after_indices)
    if not had_direct:
        return False

    base_angle = _normalize_angle(explained_angle)
    relevant_attempts = attempts[after_indices[0] :] if after_indices else attempts
    for attempt in relevant_attempts:
        eff_ind = _effective_independent(attempt)
        if (
            eff_ind
            and attempt.unprompted_recall
            and _is_passing_outcome(attempt.passed)
            and _normalize_angle(attempt.angle) != base_angle
        ):
            return False
    return True


def evaluate_dual_verification(
    attempts: Sequence[VerificationAttempt],
    *,
    direct_explanation_given: bool = False,
    explained_angle: str = "canonical",
    threshold: float = DUAL_VERIFICATION_PASS_THRESHOLD,
    min_independent: int = MIN_INDEPENDENT_VERIFICATIONS,
    min_unprompted: int = MIN_UNPROMPTED_RECALL_VERIFICATIONS,
) -> DualVerificationDecision:
    """Evaluate M8-A dual independent verification discipline for mastery promotion.

    Enforces:
    1. Hinted/assisted attempts (``independent=False`` or any hint/scaffold/worked-example aid),
       stem-echo/boilerplate replies, and post-hint/non-parallel same-problem repeats
       earn zero promotion credit.
    2. Promotion requires ``>= min_independent`` passing independent verifications.
    3. Promotion requires ``>= min_unprompted`` passing unprompted recall checks.
    4. When a direct explanation was delivered, an unprompted passing re-test from
       a different angle than ``explained_angle`` is mandatory before promotion.
    """
    resolved = _resolve_sequence_attempts(attempts)
    independent_attempts = [a for a in resolved if _effective_independent(a)]
    score = compute_mastery([a.passed for a in independent_attempts])
    independent_pass_count = sum(
        1 for a in independent_attempts if _is_passing_outcome(a.passed)
    )
    unprompted_recall_pass_count = sum(
        1 for a in independent_attempts if a.unprompted_recall and _is_passing_outcome(a.passed)
    )
    had_direct = bool(direct_explanation_given) or any(
        a.after_direct_explanation for a in resolved
    )
    retest_needed = needs_different_angle_retest(
        resolved,
        direct_explanation_given=direct_explanation_given,
        explained_angle=explained_angle,
    )
    different_angle_passed = had_direct and not retest_needed

    if independent_pass_count < min_independent:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=min(score, DUAL_VERIFICATION_PASS_THRESHOLD),
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=retest_needed,
            different_angle_passed=different_angle_passed,
            reason="insufficient_independent_verifications",
        )
    if unprompted_recall_pass_count < min_unprompted:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=min(score, DUAL_VERIFICATION_PASS_THRESHOLD),
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=retest_needed,
            different_angle_passed=different_angle_passed,
            reason="missing_unprompted_recall",
        )
    if retest_needed:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=min(score, DUAL_VERIFICATION_PASS_THRESHOLD),
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=True,
            different_angle_passed=False,
            reason="requires_different_angle_retest",
        )
    if score + 1e-9 < threshold:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=score,
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=False,
            different_angle_passed=different_angle_passed,
            reason="score_below_threshold",
        )
    return DualVerificationDecision(
        eligible_for_promotion=True,
        score=round(score, 6),
        independent_pass_count=independent_pass_count,
        unprompted_recall_pass_count=unprompted_recall_pass_count,
        requires_different_angle_retest=False,
        different_angle_passed=different_angle_passed,
        reason="verified",
    )


def classify_zpd_attempt(
    attempt: VerificationAttempt | Mapping[str, Any],
) -> ZpdAttemptKind:
    """Classify one attempt into ``independent_pass`` / ``assisted_pass`` / fail tracks.

    An attempt qualifies as ``independent_pass`` only when it passes without
    hints, scaffolding, worked-example aid, prompted recall, stem-echo/boilerplate
    filler, or post-hint/non-parallel repeat of the original problem.
    """
    norm = _normalize_verification_attempt(attempt)
    if norm.stem_echo_or_boilerplate:
        return "assisted_fail"
    passed = _is_passing_outcome(norm.passed)
    is_clean_independent = norm.independent and norm.unprompted_recall
    if is_clean_independent:
        return "independent_pass" if passed else "independent_fail"
    return "assisted_pass" if passed else "assisted_fail"


@dataclass(frozen=True)
class ZpdDualTrackSummary:
    """Honest ZPD dual-track mastery state separating assisted vs independent passes."""

    track: ZpdMasteryTrack
    assisted_mastery_score: float
    independent_mastery_score: float
    effective_mastery_score: float
    independent_mastery_unlocked: bool
    assisted_pass_count: int
    assisted_fail_count: int
    independent_pass_count: int
    independent_fail_count: int
    parallel_unseen_independent_pass_count: int
    consecutive_assisted_passes: int
    consecutive_independent_passes: int
    recent_independent_lapse: bool
    confidence_feedback_zh: str
    confidence_feedback_en: str
    next_verification_action: NextVerificationAction
    next_verification_signal_zh: str
    next_verification_signal_en: str
    dual_verification: DualVerificationDecision
    consecutive_failures: int = 0
    consecutive_assisted_failures: int = 0
    frustration_triggered: bool = False
    step_down_ladder_level: ZpdStepDownLevel = "none"
    stem_echo_rejected_count: int = 0
    post_hint_repeat_count: int = 0


def evaluate_zpd_dual_track(
    attempts: Sequence[VerificationAttempt | Mapping[str, Any]],
    *,
    direct_explanation_given: bool = False,
    explained_angle: str = "canonical",
    threshold: float = DUAL_VERIFICATION_PASS_THRESHOLD,
    min_independent: int = MIN_INDEPENDENT_VERIFICATIONS,
    min_unprompted: int = MIN_UNPROMPTED_RECALL_VERIFICATIONS,
    require_explicit_parallel_unseen: bool = False,
) -> ZpdDualTrackSummary:
    """Compute honest ZPD dual-track mastery from chronological verification attempts.

    Invariants:
    1. ``assisted_pass`` advances assisted progress & confidence feedback, but is
       strictly capped at ``ZPD_ASSISTED_SCORE_CAP`` (< ``DUAL_VERIFICATION_PASS_THRESHOLD``)
       and NEVER unlocks ``independent_mastery_unlocked``.
    2. ``independent_mastery_score`` is derived strictly from non-assisted attempts.
    3. Stem-echo/boilerplate replies and post-hint or explicit non-parallel repeats
       (``parallel_unseen=False``, ``retry_after_hint=True``, or repeating a previously
       hinted ``problem_id``) are NEVER misclassified as ``independent_pass``.
    4. >= ``ZPD_FRUSTRATION_FAIL_STREAK`` (3) consecutive failures or assisted failures
       trigger ``frustration_triggered=True`` with a clear step-down ladder signal
       (``step_down_worked_example_or_prereq``) to prevent questioning-loop deadlocks.
    5. A trailing independent failure (``recent_independent_lapse=True``) revokes
       independent mastery unlock until remediation + clean independent verification.
    6. Legacy attempts lacking assistance/parallel fields degrade smoothly without
       breaking existing mastery progression semantics.
    """
    normalized = _resolve_sequence_attempts(attempts)
    dual_decision = evaluate_dual_verification(
        normalized,
        direct_explanation_given=direct_explanation_given,
        explained_angle=explained_angle,
        threshold=threshold,
        min_independent=min_independent,
        min_unprompted=min_unprompted,
    )

    if not normalized:
        return ZpdDualTrackSummary(
            track="unseen",
            assisted_mastery_score=0.0,
            independent_mastery_score=0.0,
            effective_mastery_score=0.0,
            independent_mastery_unlocked=False,
            assisted_pass_count=0,
            assisted_fail_count=0,
            independent_pass_count=0,
            independent_fail_count=0,
            parallel_unseen_independent_pass_count=0,
            consecutive_assisted_passes=0,
            consecutive_independent_passes=0,
            recent_independent_lapse=False,
            confidence_feedback_zh="尚未开始该考点的作答，先从直观例题与分步引导起步即可。",
            confidence_feedback_en="No attempts recorded yet; start with a worked example and guided steps.",
            next_verification_action="start_guided_scaffold",
            next_verification_signal_zh="完成分步引导后，再做 1 道无提示平行新题检验独立掌握。",
            next_verification_signal_en="Finish the guided step practice, then verify with an unassisted parallel problem.",
            dual_verification=dual_decision,
        )

    kinds = [classify_zpd_attempt(a) for a in normalized]
    assisted_pass_count = sum(1 for k in kinds if k == "assisted_pass")
    assisted_fail_count = sum(1 for k in kinds if k == "assisted_fail")
    independent_pass_count = sum(1 for k in kinds if k == "independent_pass")
    independent_fail_count = sum(1 for k in kinds if k == "independent_fail")
    stem_echo_rejected_count = sum(1 for a in normalized if a.stem_echo_or_boilerplate)
    post_hint_repeat_count = sum(
        1
        for a in normalized
        if (a.retry_after_hint or a.parallel_unseen is False)
        and not a.stem_echo_or_boilerplate
    )

    independent_passing_attempts = [
        a for a, k in zip(normalized, kinds, strict=True) if k == "independent_pass"
    ]
    parallel_unseen_pass_count = sum(
        1 for a in independent_passing_attempts if a.parallel_unseen is True
    )

    non_mastered_cap = min(ZPD_ASSISTED_SCORE_CAP, max(0.0, threshold - 0.05))

    # Assisted track score reflects real progress inside the learner's ZPD,
    # strictly capped below independent mastery threshold.
    assisted_raw = compute_mastery([a.passed for a in normalized])
    assisted_score = round(min(assisted_raw, non_mastered_cap), 4)

    # Independent track score uses ONLY clean unassisted, unprompted attempts
    # (consistent with classify_zpd_attempt so prompted-only, stem-echo, or
    # post-hint repeat attempts never inflate it).
    clean_independent_attempts = [
        a for a in normalized if a.independent and a.unprompted_recall
    ]
    independent_score = round(
        compute_mastery([a.passed for a in clean_independent_attempts]), 4
    )

    # Trailing streaks
    consecutive_assisted = 0
    for k in reversed(kinds):
        if k == "assisted_pass":
            consecutive_assisted += 1
        else:
            break

    consecutive_independent = 0
    for k in reversed(kinds):
        if k == "independent_pass":
            consecutive_independent += 1
        else:
            break

    consecutive_failures = 0
    for k in reversed(kinds):
        if k in {"assisted_fail", "independent_fail"}:
            consecutive_failures += 1
        else:
            break

    consecutive_assisted_failures = 0
    for k in reversed(kinds):
        if k == "assisted_fail":
            consecutive_assisted_failures += 1
        else:
            break

    frustration_triggered = consecutive_failures >= ZPD_FRUSTRATION_FAIL_STREAK
    step_down_level: ZpdStepDownLevel
    if not frustration_triggered:
        step_down_level = "none"
    elif (
        consecutive_assisted_failures >= ZPD_FRUSTRATION_FAIL_STREAK
        or consecutive_failures >= ZPD_FRUSTRATION_FAIL_STREAK + 1
    ):
        step_down_level = "prerequisite_bridge"
    else:
        step_down_level = "worked_example_demo"

    # Detect whether the most recent independent attempt failed.
    latest_independent_kind: ZpdAttemptKind | None = None
    for k in reversed(kinds):
        if k in {"independent_pass", "independent_fail"}:
            latest_independent_kind = k
            break
    recent_independent_lapse = latest_independent_kind == "independent_fail"

    # Parallel unseen honesty check:
    # - If require_explicit_parallel_unseen=True, require >=1 parallel_unseen=True pass.
    # - Otherwise, legacy records (parallel_unseen=None) degrade smoothly, while
    #   explicit non-parallel repeats (parallel_unseen=False) are already excluded
    #   from independent_pass.
    explicit_same_problem_only = (
        parallel_unseen_pass_count == 0
        and bool(independent_passing_attempts)
        and all(a.parallel_unseen is False for a in independent_passing_attempts)
    )
    missing_required_parallel = (
        require_explicit_parallel_unseen and parallel_unseen_pass_count < 1
    ) or explicit_same_problem_only

    independent_unlocked = (
        dual_decision.eligible_for_promotion
        and independent_pass_count >= min_independent
        and independent_score + 1e-9 >= threshold
        and not frustration_triggered
        and not recent_independent_lapse
        and not missing_required_parallel
    )

    if independent_unlocked:
        track: ZpdMasteryTrack = "independent_mastered"
        effective_score = round(independent_score, 4)
        next_action: NextVerificationAction = "maintain_spaced_review"
        fb_zh = (
            f"已连续 {max(1, consecutive_independent)} 次无提示独立做对，"
            "你已经稳定具备独立迁移解题能力。"
        )
        fb_en = (
            f"Solved {max(1, consecutive_independent)} unassisted check(s) in a row; "
            "independent mastery is solidly verified."
        )
        sig_zh = "已达成独立掌握，后续按间隔复习节奏轻量回顾即可保持稳固。"
        sig_en = "Independent mastery verified; maintain retention with lightweight spaced reviews."
    elif frustration_triggered:
        track = "frustrated_step_down"
        effective_score = round(min(assisted_score, ZPD_LAPSE_SCORE_CAP), 4)
        next_action = "step_down_worked_example_or_prereq"
        if step_down_level == "prerequisite_bridge":
            fb_zh = (
                f"这个考点已经连续卡壳 {consecutive_failures} 次，先暂停追问——"
                "我们退回一步补齐前置直觉并看一遍完整示范例题，稳住手感再练。"
            )
            fb_en = (
                f"Hit {consecutive_failures} consecutive snags on this concept—pausing questions "
                "to step down to a prerequisite bridge and a full worked example first."
            )
            sig_zh = (
                "已触发降级台阶：停止循环提问，切换至前置概念速通与完整示范例题，"
                "看懂后再从最简分步微练重启。"
            )
            sig_en = (
                "Step-down triggered: exit circular questioning, switch to a prerequisite bridge "
                "plus a complete worked demo, then restart with one minimal guided step."
            )
        else:
            fb_zh = (
                f"这里连续出错 {consecutive_failures} 次，先不急着继续追问，"
                "换回一道带关键转折批注的完整示范例题把起手动作看清。"
            )
            fb_en = (
                f"Missed {consecutive_failures} attempts in a row—pausing quiz prompts "
                "to walk through a complete annotated worked example first."
            )
            sig_zh = (
                "已触发降级台阶：暂停循环追问，先展示完整标准示范例题与核心起手动作，"
                "再从低门槛单步演练重启。"
            )
            sig_en = (
                "Step-down triggered: pause questioning loops, present a full worked example "
                "highlighting the opening move, then restart with one low-friction step."
            )
    elif recent_independent_lapse:
        track = "independent_emerging" if independent_pass_count > 0 else "scaffolding_needed"
        if independent_pass_count > 0:
            effective_score = round(min(independent_score, non_mastered_cap), 4)
        else:
            effective_score = round(
                min(assisted_score * 0.75, ZPD_LAPSE_SCORE_CAP), 4
            )
        next_action = "remediate_after_independent_lapse"
        if assisted_pass_count > 0:
            fb_zh = (
                "有提示时你能顺畅推进，但去掉提示后在关键步骤出现回落，"
                "说明思路接近稳固、只差独立起手这一步。"
            )
            fb_en = (
                "Guided steps went smoothly, while the unassisted check slipped—you are close "
                "and mainly need to lock in the independent opening step."
            )
        else:
            fb_zh = "这次无提示独立检验出现失误，已回退到定向补漏，先把卡点理顺再复测。"
            fb_en = "The unassisted check missed a key step; review the snag briefly and retry independently."
        sig_zh = "先针对刚才卡住的环节做 1 步定向复盘，随后重做 1 道无提示平行新题。"
        sig_en = "Review the missed step once, then retry a fresh unassisted parallel problem."
    elif dual_decision.requires_different_angle_retest and independent_pass_count >= min_independent:
        track = "independent_emerging"
        effective_score = round(min(max(independent_score, assisted_score), non_mastered_cap), 4)
        next_action = "verify_different_angle"
        fb_zh = "你已经能按原角度独立做对，下一步只需换一个设问角度确认真正迁移。"
        fb_en = "You solved the standard angle independently; verify transfer from a fresh angle next."
        sig_zh = "再完成 1 道不同角度的无提示新题即可正式解锁独立掌握。"
        sig_en = "Complete 1 unassisted problem from a different angle to unlock independent mastery."
    elif independent_pass_count > 0:
        track = "independent_emerging"
        effective_score = round(min(max(independent_score, assisted_score), non_mastered_cap), 4)
        next_action = "verify_independent_parallel"
        remaining = max(1, min_independent - independent_pass_count)
        if missing_required_parallel:
            fb_zh = "原题已经能独立完成，但还需要用一道全新的平行题确认不是照搬记忆。"
            fb_en = "You solved the original item without hints; now confirm on a fresh parallel item."
            sig_zh = "请完成 1 道无提示平行新题，通过后即可封顶独立掌握。"
            sig_en = "Solve 1 unseen parallel problem with zero hints to unlock independent mastery."
        else:
            fb_zh = (
                f"已经完成 {independent_pass_count} 次无提示独立过关，独立解题能力正在成形。"
            )
            fb_en = (
                f"Completed {independent_pass_count} unassisted pass(es); "
                "independent mastery is emerging steadily."
            )
            sig_zh = f"再无提示独立做对 {remaining} 道平行新题，即可解锁独立掌握。"
            sig_en = f"Pass {remaining} more unassisted parallel problem(s) to unlock independent mastery."
    elif assisted_pass_count > 0:
        track = "assisted_progress"
        effective_score = assisted_score
        next_action = "verify_independent_parallel"
        if post_hint_repeat_count > 0:
            fb_zh = (
                "看过提示后重答原题能帮你巩固步骤，但仍需用全新的无提示平行题验证真正独立掌握。"
            )
            fb_en = (
                "Re-answering the original item after hints consolidates the steps, "
                "while independent mastery still requires a fresh unassisted parallel problem."
            )
            sig_zh = "提示消耗后的原题重答不计入独立过关；请无提示完成 1 道全新平行题正式检验。"
            sig_en = (
                "Re-answering a hinted item does not count as independent mastery; "
                "solve a brand-new unassisted parallel problem next."
            )
        else:
            fb_zh = (
                f"在提示或分步引导下已做对 {assisted_pass_count} 次，说明这一考点正处在你的可突破区间内。"
            )
            fb_en = (
                f"Completed {assisted_pass_count} guided pass(es) with hints—this concept is right "
                "inside your growth zone."
            )
            sig_zh = "受助过关暂不封顶独立掌握；接下来独立完成无提示平行新题即可正式晋级。"
            sig_en = (
                "Guided passes build momentum without inflating independent mastery; "
                "solve an unassisted parallel problem next to promote."
            )
    else:
        track = "scaffolding_needed"
        effective_score = assisted_score
        next_action = "continue_scaffold_step"
        if stem_echo_rejected_count > 0 and kinds[-1] == "assisted_fail" and normalized[-1].stem_echo_or_boilerplate:
            fb_zh = "刚才的回答主要是复述题干或套话，还没看到你的具体起手步骤。"
            fb_en = "That reply mostly echoed the prompt or filler phrasing without showing your concrete step."
            sig_zh = "请直接写出第一步的关键式子、判断依据或具体数值，我们顺着你的思路往下推。"
            sig_en = "Write your actual opening equation, reason, or value so we can verify your step."
        else:
            fb_zh = "目前在引导下仍有卡壳，先放慢一步拆解核心条件与起手思路。"
            fb_en = "Still hitting snags even with guidance; slow down and unpack the core condition step by step."
            sig_zh = "先跟着分步引导完成当前拆解，稳定后再尝试无提示平行新题。"
            sig_en = "Work through the guided breakdown first, then move to an unassisted parallel check."

    return ZpdDualTrackSummary(
        track=track,
        assisted_mastery_score=assisted_score,
        independent_mastery_score=independent_score,
        effective_mastery_score=effective_score,
        independent_mastery_unlocked=independent_unlocked,
        assisted_pass_count=assisted_pass_count,
        assisted_fail_count=assisted_fail_count,
        independent_pass_count=independent_pass_count,
        independent_fail_count=independent_fail_count,
        parallel_unseen_independent_pass_count=parallel_unseen_pass_count,
        consecutive_assisted_passes=consecutive_assisted,
        consecutive_independent_passes=consecutive_independent,
        recent_independent_lapse=recent_independent_lapse,
        confidence_feedback_zh=fb_zh,
        confidence_feedback_en=fb_en,
        next_verification_action=next_action,
        next_verification_signal_zh=sig_zh,
        next_verification_signal_en=sig_en,
        dual_verification=dual_decision,
        consecutive_failures=consecutive_failures,
        consecutive_assisted_failures=consecutive_assisted_failures,
        frustration_triggered=frustration_triggered,
        step_down_ladder_level=step_down_level,
        stem_echo_rejected_count=stem_echo_rejected_count,
        post_hint_repeat_count=post_hint_repeat_count,
    )


def _check_detour_eligibility(
    progress: LearningProgress,
    target_kc_id: str,
    *,
    parent_kp_id: str = "",
    enforce_backward_only: bool = True,
) -> tuple[bool, str]:
    """Check whether *target_kc_id* is eligible for prerequisite detour.

    Returns ``(False, "folded_tier_blocked")``, ``(False, "forward_target_blocked")``,
    or ``(True, "")``.
    """
    from collections import deque

    from deeptutor.learning.policy import (
        is_kp_folded,
        is_kp_kaoyan_pruned,
        resolve_active_objective,
    )

    target_id = str(target_kc_id or "").strip()
    if not target_id:
        return False, "forward_target_blocked"

    if is_kp_folded(progress, target_id) or is_kp_kaoyan_pruned(progress, target_id):
        return False, "folded_tier_blocked"

    parent_raw = str(parent_kp_id or "").strip()
    if not enforce_backward_only or not parent_raw:
        return True, ""

    parent_kp, _, _ = resolve_active_objective(progress, parent_raw)
    parent_kc_id = (parent_kp.atlas_kc_id or parent_kp.id) if parent_kp is not None else parent_raw
    if parent_kc_id.startswith("detour:"):
        parts = parent_kc_id.split(":", 2)
        if len(parts) == 3 and parts[2]:
            parent_kc_id = parts[2]

    if target_id == parent_raw or target_id == parent_kc_id:
        return False, "forward_target_blocked"

    prereqs_by_id: dict[str, set[str]] = {}
    pos_by_id: dict[str, tuple[int, int]] = {}
    for mod in sorted(progress.modules, key=lambda m: m.order):
        for idx, kp in enumerate(mod.knowledge_points):
            ids = [kp.id]
            if kp.atlas_kc_id and kp.atlas_kc_id != kp.id:
                ids.append(kp.atlas_kc_id)
            p_set = set(kp.prerequisite_ids or ()) | set(kp.atlas_prerequisite_ids or ())
            for kid in ids:
                pos_by_id[kid] = (int(mod.order), idx)
                prereqs_by_id.setdefault(kid, set()).update(p_set)

    reg = None
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
    except Exception:
        reg = None

    def _ancestors(start: str) -> set[str]:
        visited: set[str] = set()
        queue: deque[str] = deque([start])
        hops = 0
        while queue and hops < 256:
            cur = queue.popleft()
            hops += 1
            preds = set(prereqs_by_id.get(cur, ()))
            if reg is not None:
                try:
                    lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
                    kc_spec = lookup(cur)
                    preds.update(getattr(kc_spec, "prerequisite_ids", ()) or ())
                except Exception:
                    pass
            for pred in preds:
                if pred and pred != start and pred not in visited:
                    visited.add(pred)
                    queue.append(pred)
        return visited

    target_canon = target_id
    if reg is not None:
        try:
            lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
            target_canon = str(getattr(lookup(target_id), "atlas_kc_id", target_id) or target_id)
        except Exception:
            target_canon = target_id

    if target_canon != target_id and (
        is_kp_folded(progress, target_canon) or is_kp_kaoyan_pruned(progress, target_canon)
    ):
        return False, "folded_tier_blocked"

    target_ancestors = _ancestors(target_id)
    if parent_raw in target_ancestors or parent_kc_id in target_ancestors:
        return False, "forward_target_blocked"

    parent_ancestors = _ancestors(parent_kc_id) | _ancestors(parent_raw)
    if target_id in parent_ancestors or target_canon in parent_ancestors:
        return True, ""

    parent_pos = pos_by_id.get(parent_raw) or pos_by_id.get(parent_kc_id)
    target_pos = pos_by_id.get(target_id)
    if parent_pos is not None and target_pos is not None:
        if target_pos >= parent_pos:
            return False, "forward_target_blocked"
        return True, ""

    if reg is not None:
        try:
            lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
            p_spec = lookup(parent_kc_id)
            t_spec = lookup(target_id)
        except Exception:
            p_spec = None
            t_spec = None
        if p_spec is not None and t_spec is not None:
            p_subj = str(getattr(p_spec, "subject_id", "") or "")
            t_subj = str(getattr(t_spec, "subject_id", "") or "")
            p_canon = str(getattr(p_spec, "atlas_kc_id", parent_kc_id) or parent_kc_id)
            t_canon = str(getattr(t_spec, "atlas_kc_id", target_id) or target_id)
            if (
                p_subj
                and t_subj
                and p_subj != t_subj
                and target_id not in parent_ancestors
                and t_canon not in parent_ancestors
            ):
                return False, "forward_target_blocked"
            band_rank = {"junior_high": 1, "high_school": 2, "university": 3}
            p_band = band_rank.get(str(getattr(p_spec, "grade_band", "") or ""), 0)
            t_band = band_rank.get(str(getattr(t_spec, "grade_band", "") or ""), 0)
            if p_band and t_band and t_band > p_band:
                return False, "forward_target_blocked"
            if p_subj == t_subj and p_subj:
                p_sem = int(getattr(p_spec, "semester_order", 1) or 1)
                t_sem = int(getattr(t_spec, "semester_order", 1) or 1)
                if t_sem > p_sem:
                    return False, "forward_target_blocked"
                if t_sem == p_sem:
                    subj_kcs = [
                        kc.atlas_kc_id for kc in reg.iter_subject_kcs(p_spec.subject_id)
                    ]
                    if p_canon in subj_kcs and t_canon in subj_kcs:
                        if subj_kcs.index(t_canon) >= subj_kcs.index(p_canon):
                            return False, "forward_target_blocked"

    return True, ""


def project_learner_mastery_from_evidence(
    evidence_events: Sequence[Any],
    *,
    prerequisite_penalty_weight: float = 0.25,
) -> dict[str, dict[str, Any]]:
    """Deterministically project per-KC mastery state from append-only learning evidence.

    EduGraph Stage 2 Dual-Role Grounding & Explicit Abstention invariant:
    - Each event updates ``question_target_kc`` (or ``knowledge_point_id``) with the
      observed item outcome (``correct=1.0``, ``partial=0.5``, ``incorrect=0.0``).
    - ONLY when ``learner_issue_status == "grounded"`` and ``learner_issue_kc`` is
      explicitly populated (and differs from ``question_target_kc``) on a non-correct
      outcome is a bounded remediation signal recorded against ``learner_issue_kc``.
    - When ``learner_issue_status == "abstained"`` (e.g., option-only wrong answer with
      no step/misconception grounding), prerequisite KCs are STRICTLY untouched (0 penalty).
    """
    ordered = sorted(
        evidence_events,
        key=lambda ev: (
            float(getattr(ev, "timestamp", 0.0) if not isinstance(ev, Mapping) else ev.get("timestamp", 0.0)),
            str(getattr(ev, "evidence_id", "") if not isinstance(ev, Mapping) else ev.get("evidence_id", "")),
        ),
    )

    outcomes_by_kc: dict[str, list[float]] = {}
    grounded_issue_hits: dict[str, int] = {}
    abstained_events_by_kc: dict[str, int] = {}
    misconceptions_by_kc: dict[str, list[str]] = {}

    penalty = max(0.0, min(1.0, float(prerequisite_penalty_weight)))
    credit_map = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}

    for ev in ordered:
        is_map = isinstance(ev, Mapping)
        target_kc = str(
            (ev.get("question_target_kc") or ev.get("knowledge_point_id") or "")
            if is_map
            else (getattr(ev, "question_target_kc", "") or getattr(ev, "knowledge_point_id", ""))
        ).strip()
        if not target_kc:
            continue
        raw_res = str((ev.get("result") if is_map else getattr(ev, "result", "incorrect")) or "incorrect").strip()
        credit = credit_map.get(raw_res, 0.0)
        outcomes_by_kc.setdefault(target_kc, []).append(credit)

        misc = str((ev.get("misconception_code") if is_map else getattr(ev, "misconception_code", "")) or "").strip()
        if misc:
            bucket = misconceptions_by_kc.setdefault(target_kc, [])
            if misc not in bucket:
                bucket.append(misc)

        issue_status = str(
            (ev.get("learner_issue_status") if is_map else getattr(ev, "learner_issue_status", "abstained"))
            or "abstained"
        ).strip().lower()
        issue_kc = str(
            (ev.get("learner_issue_kc") if is_map else getattr(ev, "learner_issue_kc", None)) or ""
        ).strip()

        if issue_status == "grounded" and issue_kc and issue_kc != target_kc:
            if raw_res != "correct":
                grounded_issue_hits[issue_kc] = grounded_issue_hits.get(issue_kc, 0) + 1
                # Ensure unseen prereq appears in projection without fabricating positive credit
                outcomes_by_kc.setdefault(issue_kc, [])
                if misc:
                    ibucket = misconceptions_by_kc.setdefault(issue_kc, [])
                    if misc not in ibucket:
                        ibucket.append(misc)
        elif issue_status != "grounded" or not issue_kc:
            # Explicit abstention: record target outcome only, NEVER deduct prerequisite KCs
            abstained_events_by_kc[target_kc] = abstained_events_by_kc.get(target_kc, 0) + 1

    projected: dict[str, dict[str, Any]] = {}
    for kc_id, series in sorted(outcomes_by_kc.items()):
        base_score = compute_mastery(series) if series else 0.0
        hits = grounded_issue_hits.get(kc_id, 0)
        # Apply bounded multiplicative deduction ONLY for explicitly grounded root-cause hits
        # (never inflates event_count or lifts _CONFIDENCE_CAP).
        adjusted_score = base_score * ((1.0 - penalty) ** hits) if hits > 0 and penalty > 0.0 else base_score
        projected[kc_id] = {
            "kc_id": kc_id,
            "mastery_score": round(max(0.0, min(1.0, adjusted_score)), 4),
            "event_count": len(series),
            "grounded_issue_hits": hits,
            "abstained_event_count": abstained_events_by_kc.get(kc_id, 0),
            "misconception_codes": misconceptions_by_kc.get(kc_id, []),
        }
    return projected


__all__ = [
    "DUAL_VERIFICATION_PASS_THRESHOLD",
    "DualVerificationDecision",
    "MIN_INDEPENDENT_VERIFICATIONS",
    "MIN_UNPROMPTED_RECALL_VERIFICATIONS",
    "NextVerificationAction",
    "VerificationAttempt",
    "ZPD_ASSISTED_SCORE_CAP",
    "ZPD_FRUSTRATION_FAIL_STREAK",
    "ZPD_LAPSE_SCORE_CAP",
    "ZpdAttemptKind",
    "ZpdDualTrackSummary",
    "ZpdMasteryTrack",
    "ZpdStepDownLevel",
    "_check_detour_eligibility",
    "classify_zpd_attempt",
    "compute_mastery",
    "evaluate_dual_verification",
    "evaluate_zpd_dual_track",
    "is_stem_echo_or_boilerplate",
    "needs_different_angle_retest",
    "project_learner_mastery_from_evidence",
    "verification_attempt_from_event",
]
