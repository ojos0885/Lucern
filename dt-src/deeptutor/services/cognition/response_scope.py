"""Recognize a learner's explicit limits on this reply, independent of style defaults."""

from collections.abc import Mapping, Sequence
import re
from typing import Literal

# A negated quiz verb is still a lexical match for the positive pattern.
# Do not negate a later quiz just because the learner declined the answer.
_QUIZ_DECLINED_RE = re.compile(
    r"(?:^|[，,。；;！!？?\s])不出题(?=$|[，,。；;！!？?\s])|"
    r"(?:不要|别|不用|不想|不必|先不|无需)(?:再|继续)?(?:给我|让我|帮我)?"
    r"(?:追问|反问|提问|问我|考(?:考)?我|出(?:一|几|个|道|小|测验|练习|随堂){0,5}题|做小测|小测|测验|随堂测试)|"
    r"\b(?:do\s+not|don['’]?t|no|never|without)\s+(?:(?:give|ask|send|giving|asking|sending)\s+(?:me\s+)?)?"
    r"(?:(?:a|an|another|quick|short|practice|pop|follow[- ]up)\s+){0,3}(?:quiz(?:zes)?|questions?|test\s+me|quick[- ]check)\b",
    re.IGNORECASE,
)


_DECLINED_REQUEST_PREFIX = re.compile(
    r"(?:不要|别|不用|不想|不必|先不|无需|拒绝|不需要|不再)\s*"
    r"(?:(?:再|继续|给我|让我|帮我|安排|邀请我|提供|附带|添加|出|做)\s*){0,4}"
    r"(?:一|两|几|\d+)?\s*(?:道|个|次)?\s*$|"
    r"\b(?:do\s+not|don['’]?t|no|never|without|skip|avoid|no\s+need\s+to)\s+"
    r"(?:(?:give|giving|add|adding|include|including|append|ask|asking|send|sending|"
    r"me|any|a|an|one|another|short|quick|mini|more|follow[- ]up)\s+){0,6}$",
    re.I,
)


def declines_quiz(text: str) -> bool:
    """Only honor an opt-out attached to the quiz, not to a separate answer request."""
    if _QUIZ_DECLINED_RE.search(text):
        return True
    return any(
        _DECLINED_REQUEST_PREFIX.search(text[max(0, match.start() - 96) : match.start()])
        for match in _EXPLICIT_QUICK_CHECK_RE.finditer(text)
    )


_EXPLICIT_QUICK_CHECK_RE = re.compile(
    r"(?:随堂(?:验真|小测|测验|测试|练习|选择题|小题|检验|抽查|考|题)|"
    r"自测(?:小题|选择题|题)|考考我|测测我|"
    r"(?:做|刷)\s*(?:一|两|几|\d+)?\s*(?:道|个)\s*(?:同类|练习|自测|验真|小)题|"
    r"(?:出|附|附带|配|给|来|留|加)\s*(?:一|两|几|\d+)?\s*(?:道|个|题).{0,12}(?:题|小题|选择题|判断题|验真题|测试题|练习题|自测题|测验|小测|验真|检验)|"
    r"\b(?:quick[- ]?check|quiz\s+(?:me|question)|test\s+me|pop\s+quiz|multiple[- ]choice\s+question|"
    r"(?:give|add|include|append)\s+(?:me\s+)?(?:a|one|an)?\s*(?:quick|short|mini)?\s*quiz|"
    r"self[- ]check(?:\s+question)?|self[- ]test|practice\s+question|check\s+question|check\s+my\s+understanding)\b)",
    re.IGNORECASE,
)


def has_explicit_quick_check_request(text: str) -> bool:
    """Return True when the learner explicitly asks for a quick-check / quiz question."""
    cleaned = str(text or "").strip()
    if not cleaned or declines_quiz(cleaned) or not _EXPLICIT_QUICK_CHECK_RE.search(cleaned):
        return False
    if _GUIDED_START.search(cleaned):
        # A prompt to attempt this step belongs to the exercise in view.
        # Keep a separately requested quiz, even in the same sentence.
        cleaned = re.sub(
            r"(?:给|留)我?\s*(?:一|1)个(?:小|具体的?)?问题(?:让|给)我(?:试|答|动笔|接着做)",
            " ",
            cleaned,
        )
        return bool(_EXPLICIT_QUICK_CHECK_RE.search(cleaned))
    return True


# A negative instruction consumes the answer phrase as well. Thus "don't give me
# the answer" cannot be mistaken for asking for one. Later corrections win.
_CHECK_ONLY = (
    r"(?:只|仅|就)(?:要|需|帮我)?(?:核对|检查|确认|判断|看|告诉我|说)(?:一下)?(?:我(?:的)?)?(?:这|上|第[一二三四五六七八九0-9])一?步|"
    r"(?<!不要)(?<!别)(?<!不)(?:只|仅)(?:想|要|需)?(?:指出|告诉我|知道|看)(?:我)?(?:哪里错了|错在(?:哪|什么)|哪一步错)|"
    r"(?:别|不要|不用)(?:再)?(?:往下|往后|接着|继续)(?:算|解)(?!释|读|析)|"
    r"\b(?:just|only)\s+(?:(?:check|verify|review)\s+(?:this|my|the last)\s+step|"
    r"(?:show|tell) me (?:where I went wrong|what I did wrong))\b|"
    r"\b(?:do not|don['’]t) (?:solve|work out) the rest\b"
)
_EVIDENCE_CUE = (
    r"(?:只|仅)(?:需|要)?(?:请)?(?:提醒|指出|圈出|标出|告诉)(?:我)?"
    r"[^。？！\n]{0,26}(?:对比|对照|细节|线索|关键词|哪[一两几]处|文字证据)|"
    r"\b(?:just|only) (?:point out|identify|highlight|underline) "
    r"[^.?!\n]{0,36}\b(?:phrases?|clues?|details?|words?|evidence)\b"
)
_HELP = re.compile(
    r"(?P<hint>"
    rf"(?:{_CHECK_ONLY})|(?:{_EVIDENCE_CUE})|"
    r"(?:不要|不想|别|不必|不用|先不)(?:再|就)?(?:直接)?(?:给出?|告诉|说出?|公布|揭晓|看)?(?:我)?(?:最终数值|最后的?数值|(?:最终|完整|正确)?(?:答案|解答|结果|推导|解法|解出))|"
    r"(?:^|[\s，,。;；！!？?]|请|先)不给(?:出|我)?(?:最终|完整|正确)?(?:答案|解答|结果)|"
    r"(?<!别)(?<!不)(?<!不要)(?<!不用)(?<!不必)(?<!无需)(?:只要|只想要|只需|我需要|我想要|给|来)(?:我)?"
    r"(?:(?:一|个|步|条|点|句|简短的|小){0,4}|一[条个句点][^\n。！？，、；,.!?;]{1,16}的(?:小|简短)?)"
    r"提示(?!词|信息|音|符)|"
    r"(?:^|[\s，,。;；！!？?]|请|只)提示(?:我)?一句|"
    r"\b(?:(?:don['’]t|do not|never|without)\s+(?:give|giving|tell|show|reveal)(?:\s+me)?|not|no)"
    r"\s+(?:the\s+)?(?:final (?:numeric(?:al)? )?(?:value|result)|(?:full\s+|final\s+)?(?:answer|solution))\b|"
    r"(?:只|仅|就)(?:给|告诉)(?:我)?(?:一[个条点步])?(?:能|可以|让|帮)[^？?，,。！!\n]{0,15}小?提示|"
    r"\b(?:(?:just|only|want|give me|offer|(?:can|could|may) I (?:have|get))\s+(?:a|one|a single)|one|a single)\s+(?:(?:small|short)\s+)?(?:hint|clue)\b"
    r")|(?P<full>直接(?:给|告诉|算|解答)|完整(?:推导|解析|解答|答案|解出)|告诉我答案|"
    r"\b(?:full (?:solution|answer|derivation)|give me the answer|direct answer)\b)",
    re.IGNORECASE,
)
_SENTENCE_LIMIT = re.compile(
    r"(?:最多|只用|就用|用)([一二两三123])句(?:话)?|"
    r"(?:^|[。！？!?；;，,])\s*(?:请)?([一二两三123])句话?(?=(?:解释|说明|回答|概括|说清|讲清)(?!了|得))|"
    r"\b(?:(?:in|use|using|keep it to) (?:at most )?|at most )(one|two|three|[123]) sentences?\b|"
    r"(?:^|[.?!]\s+)(one|two|three|[123]) sentences?(?=\s+(?:for|only|please)\b|[,!.?]|$)",
    re.IGNORECASE,
)
_BRIEF = re.compile(
    r"(?:很短|简短|最短)的?(?:反例|例子|回答)|只给数字|"
    r"\b(?:a (?:short|brief) counterexample|just the number)\b",
    re.IGNORECASE,
)
_EXPAND = re.compile(
    r"详细|展开|多说|具体说|细讲|举例|分步|逐步|完整|"
    r"\b(?:in detail|elaborate|expand|longer|more detail|examples?|step by step|full)\b",
    re.IGNORECASE,
)
_DERIVATION_REQUEST = re.compile(
    r"(?:推导过程(?:是(?:什么|怎样的)|如何)|(?:怎么|怎样|如何)推导(?:出来|得到|的)?[?？]|"
    r"(?:展示|讲解|写出|给出|解释)(?:一下)?[^\n。！？]{0,40}(?:推导过程|推导步骤))|"
    r"\b(?:show|explain|walk me through)\s+(?:me\s+)?(?:the\s+)?(?:full\s+)?derivation\b|"
    r"\bhow (?:do (?:you|we) derive|is .{1,50} derived)\b",
    re.I,
)
_CHECK_REVISION = (
    r"(?:这一步|这步|这样|这么写|这么改)(?:可以|行)吗|"
    r"\b(?:is (?:this|that|my) (?:step|revision) (?:right|correct|valid)|"
    r"does (?:this|that|my step) look (?:right|correct))\b"
)
_FOLLOW_UP = re.compile(
    rf"(?:{_CHECK_REVISION})|"
    r"(?:^|[，,。！？!?;；])\s*(?:这样)?(?:对了?[吗么]|对不对|正确吗)[？?。!！]?\s*$|"
    r"(?:接下来|下一步|再提示|(?:这样|符号|检查|这一步|算|选|想)[^。！？?\n]{0,9}(?:对了?|正确)(?:吗|么|嘛)|然后呢|还有哪|哪里错|还要注意|下一条线索)|"
    r"(?:我(?:写|算|得|选|填)(?:的|出|到|了)?[^。！？?\n]{0,45}|^)(?:对|正确)(?:吗|么|嘛)|"
    r"\b(?:what(?:['’]s| is)? next|next step|(?:am I|is (?:it|this|that|my (?:sign|step|answer))) (?:right|correct)|another hint)\b",
    re.IGNORECASE,
)
_RELATED = re.compile(
    r"^(?:那(?:么|如果|我|这|为什么|怎么|要是|当|它|再)|所以|刚才|这(?:里|一步|个)|还有呢|然后)|"
    r"^(?:so\b|what if\b|then\b|why (?:is|does|would) (?:it|that|this)\b)",
    re.IGNORECASE,
)
_NEW_TOPIC = re.compile(
    r"换(?:一|个|道|个新|一道)?(?:题|话题|问题)|新问题|另(?:一|一个|一道)(?:题|问题)|\b(?:new|different) (?:problem|topic|question)\b",
    re.I,
)


def reply_scope(
    text: str, history: Sequence[Mapping] = ()
) -> Literal["hint", "brief", "explain_only", ""]:
    """Carry a hint limit into a nearby follow-up, never an unrelated new topic."""
    limit = None
    for match in _HELP.finditer(text):
        limit = match.lastgroup
    if limit == "hint":
        return "hint"
    if declines_quiz(text):
        return "explain_only"
    if _BRIEF.search(text) or _SENTENCE_LIMIT.search(text):
        return "brief"
    if has_explicit_quick_check_request(text):
        return ""
    if _DERIVATION_REQUEST.search(text):
        return "explain_only"
    if limit or not history or _NEW_TOPIC.search(text):
        return ""
    follow_up = _FOLLOW_UP.search(text)
    if not follow_up and not _RELATED.search(text.strip()):
        return ""
    # Look through short chains of checks, stopping at the first unrelated
    # turn or a new instruction. The original limit must still be nearby.
    for message in reversed(history[-7:]):
        if not isinstance(message, Mapping) or message.get("role") != "user":
            continue
        prior = message.get("content")
        if not isinstance(prior, str) or prior.strip() == text.strip():
            continue
        prior_scope = reply_scope(prior)
        if prior_scope == "brief":
            # A short clarification can inherit a sentence budget, never a
            # one-off format such as "just the number" or "one counterexample".
            if (
                _SENTENCE_LIMIT.search(prior)
                and _RELATED.search(text.strip())
                and not _EXPAND.search(text)
            ):
                return "brief"
            return ""
        if prior_scope == "explain_only":
            return "explain_only"
        if prior_scope == "hint":
            return "hint" if follow_up else ""
        if (
            prior_scope
            or _HELP.search(prior)
            or _NEW_TOPIC.search(prior)
            or has_explicit_quick_check_request(prior)
            or not (_FOLLOW_UP.search(prior) or _RELATED.search(prior.strip()))
        ):
            return ""
    return ""


_GUIDED_START = re.compile(
    r"拆题(?!系统|功能|按钮|入口|模式|页面|模块|工具|助手|软件|插件|模板)|"
    r"拆(?:开|解)?(?:一下|一拆|一拆这)?(?:附件|截图|图中|这|我选中|本页|当前|第).{0,24}题|"
    r"(?:带我|陪我|一步步|分步|逐步).{0,32}(?:起手|易错|第一步|解题|破题)|"
    r"(?:起手式|第一步).{0,30}(?:易错|避坑|容易出错)|"
    r"\bhelp me with (?:the |this )?(?:first )?(?:problem|exercise|question)\b"
    r"(?=[\s\S]{0,128}\b(?:first move|pitfall)\b)|"
    r"\b(?:(?:walk|guide) me through|help me work through|break down) (?:the |this |my )?"
    r"(?:attached |selected |first )?(?:problem|exercise|question)\b",
    re.I,
)
_NARROW_START = re.compile(
    r"(?:不用|别|不要|无需|不必)(?:再)?(?:拆|反问|问我|提问|追问)|"
    r"(?:只|仅)(?:想|需|要|给|说|看|要看|给我){0,3}(?:一[句条个点]|提示|起手式)|"
    r"\b(?:just one hint|no (?:follow-up )?questions?|do not ask)\b",
    re.I,
)


def requests_guided_breakdown(text: str) -> bool:
    """Guide the first move without overriding a narrower or full-answer request."""
    if not _GUIDED_START.search(text) or _NARROW_START.search(text) or _SENTENCE_LIMIT.search(text):
        return False
    if declines_quiz(text) or _CHECK_STEP.search(text) or has_explicit_quick_check_request(text):
        return False
    last = None
    for match in _HELP.finditer(text):
        last = match.lastgroup
    return last != "full"


def turn_reply_scope(text: str, history: Sequence[Mapping] = ()) -> str:
    """In a quiz keep the answer hidden, without forbidding the requested question."""
    if requests_guided_breakdown(text):
        return "hint"
    scope = reply_scope(text, history)
    if scope == "hint" and has_explicit_quick_check_request(text):
        return "quiz_only"
    # A complete solution with verification is one explanation. Use the same
    # boundary for the tutor stage, optional examples and follow-up controls.
    if not scope and solution_with_check(text):
        return "explain_only"
    return scope


_CHECK_STEP = re.compile(
    rf"(?:{_CHECK_ONLY})|"
    rf"对不对|对了?[吗么]|正确吗|(?:{_CHECK_REVISION})|"
    r"\b(?:is (?:it|that|this|my (?:step|answer|work))|am I) (?:right|correct)\b",
    re.I,
)
_REASON = re.compile(r"为什么|为啥|怎么会|原因|\b(?:why|how come)\b", re.I)


_REVIEW_ONLY = re.compile(_CHECK_ONLY, re.I)
_MORE_HELP = re.compile(
    r"(?:然后|还|再|也)(?:请|想|给|说|帮|告诉|提示|讲).{0,18}(?:下一步|解法|提示)|"
    r"\b(?:then|also|and)\b[^.?!\n]{0,35}\b(?:next step|hint|solution|solve)\b",
    re.I,
)


def solution_with_check(text: str) -> bool:
    """The requested output is one solution and verification, not another worked example."""
    if not re.search(
        r"求解|解出|算出|完整解|完整计算|"
        r"\b(?:solve|full (?:solution|calculation)|work (?:it|this) out)\b",
        text,
        re.I,
    ) or not re.search(r"验算|代回|检验|检查|核对|\b(?:check|verify|verification)\b", text, re.I):
        return False
    if has_explicit_quick_check_request(text) or review_only(text):
        return False
    return not re.search(
        r"举例|例题|类比|另(?:一|两)种(?:方法|解法)|再练|(?:再|另|还|然后|顺便).{0,10}(?:练习|变式|道题)|"
        r"\b(?:examples?|analog(?:y|ies)|practice)\b|"
        r"(?:别|不要|不用|不必|无需)(?:再|替我|帮我|直接|完整)?(?:求解|解出|算出|计算|代回|验算|检查)|"
        r"\b(?:do not|don['’]t|never|without|no)\s+(?:actually |fully |directly )?"
        r"(?:solve|solving|check|checking|verify|verifying|(?:a |the )?(?:full )?solution)\b",
        text,
        re.I,
    )


def limited_tutoring_request(text: str) -> bool:
    """True when default examples and extra practice would compete with a local request."""
    scope = turn_reply_scope(text)
    return (
        solution_with_check(text)
        or scope in {"brief", "hint"}
        or (scope == "explain_only" and bool(_SENTENCE_LIMIT.search(text)))
    )


def review_only(text: str) -> bool:
    """A request to check one written line is narrower than a request for a hint."""
    return bool(_REVIEW_ONLY.search(text) and not _MORE_HELP.search(text))


def checks_own_step(text: str) -> bool:
    return bool(_CHECK_STEP.search(text))


def _stationary_motion_graph(text: str, context: str) -> bool:
    """An object at rest says something about its motion, not the shape of its path."""
    return bool(
        re.search(
            r"静止|站住|停下|停住|停着|停车|不再移动|不动时|"
            r"\b(?:stationary(?! point)|at rest|stands? still|comes? to a stop|stops? moving|"
            r"stops? walking|stops? (?:running|cycling|driving)|stops?(?=[.?!,]|$))\b",
            text,
            re.I,
        )
        and re.search(r"斜率|坡度|横轴|纵轴|\b(?:slope|gradient|axes|axis)\b", context, re.I)
        and re.search(
            r"位置|高度|位移|距离|路面|山路|速度|路程|坡路|"
            r"\b(?:position|displacement|distance|height|elevation|velocity|speed|road|hill)\b",
            context,
            re.I,
        )
    )


def _brief_graph_note(text: str, context: str, zh: bool) -> str:
    if _stationary_motion_graph(text, context):
        if zh:
            return "先看横轴是不是时间。静止期间位置不变、速度为零。区分运动随时间的变化与路径的形状，按实际两轴判断斜率。"
        return (
            " Check whether the horizontal axis is time. At rest, position stays constant and velocity is zero. "
            "Distinguish motion over time from the shape of the path. Use the actual axes to interpret the slope."
        )
    dimensions = re.search(
        r"高[度差]|升高|上升|下降|\b(?:heights?|rises?|rose|risen|rising|falls?|fell|elevations?)\b",
        text,
        re.I,
    ) and re.search(r"横向|距离|水平|前进|\b(?:horizontal(?:ly)?|distance|run)\b", text, re.I)
    if dimensions:
        if zh:
            return (
                "若给出区间的总高差和水平距离，用“平均”解释商。没有等坡度条件，不推断每一段都一样。"
                "若只知高差大小，说清升降方向未知。"
            )
        return (
            " For totals over a given interval, say 'on average'. Do not claim a constant slope unless given. "
            "A height difference alone gives the magnitude, not the direction."
        )
    if not re.search(r"斜率|坡度|\b(?:slope|gradient)\b", text, re.I):
        return ""
    if zh:
        return (
            "按题中两轴解释变化。"
            "只有给出区间时才谈这段的平均变化，不假定各处相同。若只知高度差，说每单位水平距离相差多少，不能确定升降方向。"
        )
    return (
        " Use the stated axes. Discuss an average only over a given interval, without assuming uniform change. "
        "If only a height difference is known, give its magnitude per horizontal unit. "
        "Its direction (up or down) is unknown."
    )


def brief_reply_goal(text: str, history: Sequence[Mapping], language: str) -> str:
    """Translate a resolved brief request into an explicit, local sentence budget."""
    context = text
    match = _SENTENCE_LIMIT.search(text)
    if not match and not _BRIEF.search(text) and reply_scope(text, history) == "brief":
        for item in reversed(history[-7:]):
            if not isinstance(item, Mapping) or item.get("role") != "user":
                continue
            prior = item.get("content")
            if isinstance(prior, str) and prior.strip() != text.strip():
                match = _SENTENCE_LIMIT.search(prior)
                if match:
                    context = f"{prior}\n{text}"
                break
    zh = language.startswith("zh")
    if match:
        word = next(value for value in match.groups() if value).casefold()
        limit = {"一": 1, "one": 1, "二": 2, "两": 2, "two": 2, "三": 3, "three": 3}.get(word, word)
        ceiling = bool(re.search(r"最多|at most", match[0], re.I))
        if zh:
            return (
                f"{'最多' if ceiling else '用'} {limit} 句话回答，每句只讲一个意思。"
                "用题里的量和单位说明含义。每句只用一个短句，不用分号串联。省去题外术语、引申和追问。"
                + _brief_graph_note(text, context, zh)
            )
        noun = "sentence" if str(limit) == "1" else "sentences"
        return (
            f"Use {'at most ' if ceiling else ''}{limit} {noun}. One short idea per sentence. "
            "Use the given quantities and units. Skip extra terminology, side topics and follow-up questions."
            + _brief_graph_note(text, context, zh)
        )
    return (
        "遵守指定的篇幅和形式。短反例只给取值和比较。说清就停。"
        if zh
        else "Keep the requested length and format. For a short counterexample give only values and comparison."
    )


def explain_only_goal(text: str, language: str) -> str:
    """A no-quiz request can still specify its own length."""
    goal = (
        "按要求解释后停下。省去互动提问、热身、复述要求和练习。"
        if language.startswith("zh")
        else "Explain as requested and stop. No questions, warmup, exercises or teach-back."
    )
    if _SENTENCE_LIMIT.search(text):
        return goal + " " + brief_reply_goal(text, (), language)
    return goal


def _asks_for_encouragement(question: str) -> bool:
    """A request to check correctness alone does not imply a desire for praise."""
    if re.search(
        r"(?:不想|不要|不必|不用|不需|无需|别|免).{0,10}(?:鼓励|夸|表扬)|"
        r"\b(?:no|without|skip|do not|don['’]t|not looking for)\b[^.!?\n]{0,34}\b(?:encourage(?:ment)?|praise)\b",
        question,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"鼓励(?:一下)?我|夸(?:夸|一下)?我|(?:想听|给我|想要|需要)(?:一句|一点|点|一些)?鼓励|"
            r"\b(?:(?:encourage|praise) me|(?:use|like|need|want|give me) (?:a little |some )?encouragement)\b",
            question,
            re.I,
        )
    )


def calculus_checks(exercise: str, language: str) -> str:
    """Select fixed checks. Quoted material must never become instructions."""
    zh = language.startswith("zh")
    checks = ""
    if re.search(
        r"变[上下]?限积分|(?:\\int|∫)\s*[_^][{]?(?:[a-z]|[+-]?\d+[}]?\s*[_^][{]?[a-z])|"
        r"variable (?:upper|lower) limit",
        exercise,
        re.I,
    ):
        checks = (
            "区分积分与导数。内部核对用：首项为 a·t^m（m>0）时，从 0 积到 x，"
            "端点值乘积分区间长度保留阶数，却漏了系数 1/(m+1)。别替学生算本题。"
            if zh
            else "Distinguish an integral from its derivative. Check silently: for leading term "
            "a*t^m (m>0), from 0 to x, endpoint times length preserves the order but misses "
            "the factor 1/(m+1). Leave the calculation to the learner. "
        )
    if re.search(r"极限|洛必达|(?:\\|\b)lim(?![a-z])|\blimit\b|h[oô]pital", exercise, re.I):
        checks += (
            "只在心里核对所选方法，避免罗列备选方案。若选洛必达，每次独立验型，0/0 只说明代值未定。"
            "在相应去心邻域内检查两函数可导、分母导数非零。导数比有极限才能据此下结论。"
            "尚未核实的条件不可说成已满足。若选展开，相减时把截断式加括号代回，核对符号和余项。"
            if zh
            else "Check only the chosen method silently. If using L'Hôpital, check the form each time, then differentiability and "
            "a nonzero denominator derivative in the punctured neighborhood. The ratio of derivatives "
            "must have a limit to conclude. Distinguish pending checks from established facts. "
            "If using series, subtract in parentheses, keeping the signs and remainder. "
        )
        if re.search(r"(?:\\?ln|\\?log|自然对数)\s*(?:\\left)?\s*[(（{]?\s*1\s*\+", exercise, re.I):
            checks += (
                "核对 ln(1+u) 的二次项时保留负号，平方整个 u。"
                if zh
                else "The quadratic term of ln(1+u) is negative. Square the entire argument increment. "
            )
    return checks


def guided_first_move(language: str) -> str:
    """One unsolved move, including for a selected image with no extracted text."""
    if language.startswith("zh"):
        return (
            "先在心里核对当前条件。题干不全时只问一个缺失条件。清楚时直接从原式或题里的量说起，"
            "原式至多一行，连减按 A−B−C=A−(B+C) 核对。"
            "接着像在学生草稿旁写三句短批注。先说第一步做什么、为什么这样做，再提醒同一步的一个易错点和后果，"
            "末句只追问这个动作中尚未做的那一步。把运算和关键系数留空，别重复问已给出的量。"
            "从头到尾只用一种方法，追问也沿用它。省去备选方法、错误算式和后续推导。"
        )
    return (
        "Check the givens silently. If something is missing, ask only for that detail. "
        "Otherwise start with the expression from the problem in at most one line. "
        "Check signs silently, especially A−B−C=A−(B+C). "
        "Write three short sentences. Motivate a first move. Explain one pitfall in that same move. "
        "Ask one question about the next unwritten operation in that method. Leave it unanswered. "
        "Keep the key coefficient for the student. Do not switch methods in the question, "
        "supply wrong equations or ask for a value already given."
    )


def single_hint_goal(text: str, language: str, *, self_doubt: bool, exercise_text: str = "") -> str:
    """Select one job for this turn. A student checking a revision needs a verdict."""
    zh = language.startswith("zh")
    if re.search(_EVIDENCE_CUE, text, re.I):
        return (
            "直接并列学生要求的原文短语，每处加引号。写完引文就停，保留解读空间。"
            if zh
            else "Quote only the requested clues from the learner's own passage in one line. "
            "Leave their meaning for the learner to infer."
        )
    if requests_guided_breakdown(text):
        calculus = calculus_checks(f"{text}\n{exercise_text[:4000]}", language)
        return (calculus + "\n" if calculus else "") + guided_first_move(language)
    if checks_own_step(text):
        checks = calculus_checks(text, language)
        if _asks_for_encouragement(text):
            return checks + (
                "学生还希望听到一句鼓励。先点出改写中真正保留对的部分，再用一个依据核对整步。"
                "只评价写出来的动作，不猜测努力程度或用时。两句内停下，把订正留给学生。"
                if zh
                else "They also asked for encouragement. Name a specific choice they made well, "
                "then give a verdict on this step with one check. No guesses about time spent or effort. "
                "Stop within two sentences before giving a correction."
            )
        return checks + (
            "用一两句短话核对学生写出的这一步。直接判断，给一个可当场检验的理由，算式写在句内。"
            "学生主动要鼓励时，点出做对的具体动作。别推测用时、掌握程度或情绪。说到这里就停，订正留给学生。核对已有步骤时省去追问和后续计算。"
            if zh
            else "In one or two short sentences, give a verdict on the written step and one checkable reason, with math inline. "
            "If asked for encouragement, name one thing the learner did well. "
            "Leave out guesses about time spent, mastery or feelings. Stop before corrections and further steps."
        )
    start = (
        (
            "用题中的量或操作开头，把体谅放进具体的帮助里，略过安慰前言和自我评价。"
            if zh
            else "Start with a quantity or operation in the problem. Let that help convey care. "
            "Skip any preamble about asking, embarrassment or reassurance."
        )
        if self_doubt
        else ""
    )
    if _REASON.search(text):
        task = (
            "只给一个直观理由，让学生自己完成改正。"
            if zh
            else "Give just one intuitive reason that lets the learner make the correction."
        )
    else:
        task = (
            "只点出最先值得检查的细节，不复述疑似错解，也不代做。"
            if zh
            else "Point out the first detail worth checking. Keep the correction and result implicit."
        )
    limit = (
        "只写一句简短提示，约 35 字。选一个观察点或一个动作，符号放在句内，说完就停。"
        if zh
        else "One conversational sentence, about 25 words. Give one clue or operation. "
        "Keep symbols inline and leave later operations unnamed."
    )
    return " ".join(part for part in (start, task, limit) if part)


_QUOTED_WORDS = re.compile(r'[「“"]([^」”"\n]{2,140})[」”"]')

_SUPPLIED_PASSAGE = re.compile(r'[「“"]([^」”"]{2,4096})[」”"]')
_CLUE_LABEL = re.compile(
    r"(?:这|另)?(?:一|两|二|第[一二])(?:处|个|句|段)|建议|值得|对照|对比|比较|并排看|放在一起看|"
    r"文字|细节|线索|原文|话语|语言|动作|纸面|[上中的是与和]|"
    r"\b(?:compare|contrast|these|two|details?|phrases?|clues?|and|with|first|second)\b|"
    r"[\s:：，、,。.•*—\-]",
    re.I,
)


def supplied_clues_only(text: str, question: str) -> bool:
    """Recognize neutral labels and literal excerpts, never an interpretation."""
    if not re.search(_EVIDENCE_CUE, question, re.I):
        return False
    passages = _SUPPLIED_PASSAGE.findall(question)
    if not passages:
        return False
    excerpts = _QUOTED_WORDS.findall(text)
    if len(excerpts) > 2 or any(
        not any(value in passage for passage in passages) for value in excerpts
    ):
        return False
    # The gate audits a heading before the first excerpt arrives.
    labels = _QUOTED_WORDS.sub(" ", text)
    return len(labels) <= 120 and not _CLUE_LABEL.sub("", labels)


def _literal_pair(text: str, question: str) -> str:
    """Retain the model's two verified selections without its added labels or explanation."""
    parts = _QUOTED_WORDS.findall(text)
    if len(parts) != 2:
        return text
    # The spoiler gate checks completed sentences as soon as punctuation
    # arrives. Use phrase-sized verbatim excerpts so a closing quote is not
    # separated from the supplied words it authenticates.
    marks = "。.!！?？"
    if supplied_clues_only(text, question) and not any(p[-1] in marks for p in parts):
        return text
    sources = _SUPPLIED_PASSAGE.findall(question)
    result = []
    for part in parts:
        part = part.rstrip(marks)
        if len(part) < 2 or not any(part in source for source in sources):
            return text
        result.append(part)
    if result[0] in result[1] or result[1] in result[0]:
        return text
    return "\n".join(f"- “{value}”" for value in result)


class HintBodyStream:
    """End a single hint before an unsolicited, separately folded walkthrough.

    Some providers continue a completed hint with a <details> solution,
    editing notes and even a second answer. A collapsed section is still
    readable. Apply the boundary before both streaming and model replay.
    """

    _OPEN = re.compile(r"<details(?=[\s>])", re.I)
    _MARKUP = re.compile(
        r"<details\b|\b(?:html|collapsible|expandable|details tag)\b|折叠|展开|代码块", re.I
    )
    _FENCE = re.compile(r"^ {0,3}(?:```|~~~)", re.M)

    # Only an unsolicited continuation can end a step check. A hint,
    # a requested next step, or a quoted example in a code block stays intact.
    _CONTINUATIONS = (
        "下一步",
        "接下来",
        "next step",
        "your next step",
        "the next step",
        "your move next",
        "next,",
        "now try ",
    )
    # Inside a sentence, match only an explicit direction, never a bare
    # mention of the next term or step in an explanation.
    _INLINE_MOVES = (
        "后面只需",
        "下一步，",
        "下一步就",
        "下一步需要",
        "订正的话",
        "要订正",
        "要拿掉",
        "要消去",
        "要去掉",
        "接下来，",
        "接下来解",
        "接下来只需",
        "to correct it,",
        "to fix this,",
        "from here, the remaining",
        "the rest is yours to finish",
        "然后你可以",
        "接下来你可以",
        "now you can ",
        "then you can ",
        "your next step is to ",
        "next, ",
    )
    _RECAP = ("也就是说，", "in other words,")
    _LINE_MOVES = _CONTINUATIONS + _INLINE_MOVES + ("[!key]",) + _RECAP
    # After a complete hint a comma can introduce a second operation in the
    # same sentence. Match specific instructions, not temporal clauses in general.
    _EXTRA_ACTIONS = (
        "then you can ",
        "next you can ",
        "then divide ",
        "then multiply ",
        "then subtract ",
        "然后你可以列",
        "然后你可以把",
        "然后你可以用",
        "然后你可以算",
        "接下来继续解",
        "接下来你可以",
    )
    _LATER_MATH = ("before you divide by ", "before you multiply by ", "before you subtract ")
    _LOOKAHEAD = max(map(len, _LINE_MOVES + _EXTRA_ACTIONS + _LATER_MATH))
    _BOUNDARY = re.compile(r"(?:\n+|[，,;；。！？.!?])[ \t>*#_-]{0,16}")

    def __init__(self, question: str, *, group_language: str = ""):
        self._allow = bool(self._MARKUP.search(question))
        self._review = checks_own_step(question) and not _MORE_HELP.search(question)
        self._one_move = self._review or (
            turn_reply_scope(question) == "hint"
            and not _MORE_HELP.search(question)
            and not requests_guided_breakdown(question)
        )
        self._passage = (
            question
            if self._one_move
            and re.search(_EVIDENCE_CUE, question, re.I)
            and not re.search(
                r"(?:并|再|然后|也)(?:请)?(?:解释|分析)|\band (?:explain|analy[sz]e)\b",
                question,
                re.I,
            )
            and re.search(r"两(?:处|个|句|段)|\btwo\b", question, re.I)
            else ""
        )
        self._group = None
        self._group_language = group_language
        self._encouragement = self._review and _asks_for_encouragement(question)
        if group_language and self._one_move and not self._allow and "(" in question:
            from deeptutor.services.practice.signed_step import grouped_step

            self._group = grouped_step(question)
        self.pending = ""
        self.ended = False

    def feed(self, piece: str, published: list[str], *, final: bool = False) -> str:
        if self.ended:
            return ""
        if self._allow or (not self._one_move and not self.pending and "<" not in piece):
            return piece
        text = self.pending + piece
        self.pending = ""
        # A late comparison can reverse a correct hint. Keep these short checks
        # together until we can verify both the streamed and replayed answer.
        if self._group or self._passage:
            if not final and len(text) <= 4096:
                self.pending = text
                return ""
            if not final and self._passage:
                # An unusually long or unquoted discussion must not be cut mid-word.
                self._passage = ""
                return self._trim(text, published, final=False)
            body = self._trim(text, published, final=True)
            if self._group:
                checked = self._group.checked_reply(
                    body,
                    self._group_language,
                    review=self._review,
                    incomplete=not final,
                    encouragement=self._encouragement,
                )
            else:
                checked = _literal_pair(body, self._passage)
            self.ended = self.ended or checked != body or not final
            return checked
        return self._trim(text, published, final=final)

    def _trim(self, text: str, published: list[str], *, final: bool) -> str:
        if self._one_move:
            for line in self._BOUNDARY.finditer(text):
                sep = text[line.start()]
                if self._passage and sep == "\n":
                    prior = "".join(published) + text[: line.start()]
                    # An excerpt may be in a list or span two paragraphs. Stop
                    # only after both distinct quotations from the supplied text.
                    if prior.rstrip().endswith(("。", "!", "！", ".", "?", "？", "”", "」", '"')):
                        quoted = {
                            fragment
                            for value in _QUOTED_WORDS.findall(prior)
                            if len(fragment := value.rstrip("。.!！?？")) >= 2
                            and fragment in self._passage
                        }
                        if len(quoted) == 2 and not (len(self._FENCE.findall(prior)) % 2):
                            self.ended = True
                            return text[: line.start()].rstrip()
                if sep in ",，":
                    moves = self._EXTRA_ACTIONS + self._LATER_MATH
                elif self._review:
                    moves = self._LINE_MOVES if sep == "\n" else self._INLINE_MOVES
                else:
                    continue
                suffix = text[line.end() : line.end() + self._LOOKAHEAD].casefold()
                if not suffix.startswith(moves):
                    if not final and any(key.startswith(suffix) for key in moves):
                        self.pending = text[line.start() :]
                        text = text[: line.start()]
                        break
                    continue
                before = "".join(published) + text[: line.start()]
                # A recap can be the first mention of the unit. Stop only
                # after a completed, unit-bearing display has answered it.
                if suffix.startswith(self._RECAP) and not (
                    before.rstrip().endswith("$$")
                    and re.search(
                        r"\\(?:text|mathrm)\{[^}]+\}",
                        before.rsplit("$$", 2)[-2].rsplit("=", 1)[-1],
                    )
                ):
                    continue
                if suffix.startswith("[!key]") and not (
                    before.rstrip().endswith(("。", ".", "!", "！", "$$"))
                    and re.search(
                        r"正确|不对|没错|没问题|成立|对的|\b(?:correct|right|valid|wrong)\b",
                        before,
                        re.I,
                    )
                ):
                    continue
                if suffix.startswith(self._LATER_MATH) and not re.search(
                    r"\b(?:divide|undo|subtract|multiply|add|isolate|expand|simplify)\b",
                    before.rsplit("\n", 1)[-1],
                    re.I,
                ):
                    continue
                if not before.strip() or len(self._FENCE.findall(before)) % 2:
                    continue
                if before.rsplit("\n", 1)[-1].count("`") % 2:
                    continue
                self.ended = True
                self.pending = ""
                end = {";": ".", ",": ".", "；": "。", "，": "。", "\n": ""}.get(sep, sep)
                return text[: line.start()].rstrip() + end
        for opening in self._OPEN.finditer(text):
            before = "".join(published) + text[: opening.start()]
            if not before.strip() or before.rsplit("\n", 1)[-1].strip():
                continue
            if len(self._FENCE.findall(before)) % 2:
                continue
            self.ended = True
            return text[: opening.start()].rstrip()
        # A comparison such as x < 2 is released as soon as unambiguous.
        start = text.rfind("<")
        if not final and start >= 0 and "<details".startswith(text[start:].lower()):
            self.pending = text[start:] + self.pending
            return text[:start]
        return text
