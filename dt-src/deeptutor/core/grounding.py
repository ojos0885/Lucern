"""Deterministic guard for turns that ask about a textbook nobody mounted.

A brand-new conversation carries ``knowledge_bases: []``, and chat still ships
the workspace tools plus ``exec``. So "What does the book say about the
derivative of x^2? Cite the page." used to be answered by listing the
workspace, opening a stray screenshot left over from some earlier session and
running ``pip list`` / environment scans — a *silent downgrade*: 8 tool calls,
129 seconds, and a conclusion ("the workspace only holds one scanned page")
that directly contradicts what the same question gets in the conversation that
has the book mounted.

The fix has to be deterministic, because "the model will remember it has no
book" is exactly what failed. Two independent hooks, both driven by
:func:`turn_guard_notice` / :func:`withheld_tools`:

* ``services/session/turns/executor.py`` injects the notice as a per-turn
  sidebar prompt block, next to the T2 ``_format_search_scope`` hint;
* ``agents/loop/pipeline.py`` withholds ``exec`` and the ``workspace_*``
  surface for that turn, so hunting the filesystem for the textbook is not on
  the menu at all. The learner is asked to mount the book instead.

Both hooks are deliberately narrow. A turn is *ungrounded* only when it has no
knowledge base **and** no open book / reading document (those carry their own
text context) **and** the message reads like a textbook lookup — a page
citation, "the textbook", a chapter, an exercise number. "Solve this problem"
or "explain Fourier" on their own never suppresses a tool.
"""

from __future__ import annotations

from collections.abc import Iterable
import re
from typing import Any

#: Tools hidden for an ungrounded textbook lookup. ``exec`` is what turned
#: "find the book" into ``pip list`` and an environment-variable scan; the
#: ``workspace_*`` surface is what turned it into "the workspace only holds one
#: scanned page". Both answer a different question than the book does.
WITHHELD_TOOL_NAMES: tuple[str, ...] = (
    "exec",
    "workspace_list",
    "workspace_read",
    "workspace_search",
    "workspace_present",
    "workspace_export",
)

#: Strong textbook-lookup signals. A page reference is the clearest one: it
#: cannot be satisfied without the book, which is precisely the failure mode.
_STRONG_PATTERNS: tuple[re.Pattern[str], ...] = (
    # page citations, both orders and both scripts
    re.compile(r"\bpages?\s*(?:#|no\.?)?\s*\d+", re.IGNORECASE),
    re.compile(r"\bcite\s+the\s+page\b", re.IGNORECASE),
    re.compile(r"\bpage\s+(?:citation|cited|reference)\b", re.IGNORECASE),
    re.compile(r"第\s*[0-9一二三四五六七八九十百零]+\s*页"),
    re.compile(r"页\s*码"),
    re.compile(r"第\s*[0-9一二三四五六七八九十百零]+\s*题"),
    re.compile(r"题\s*号"),
    # "the book" / a named textbook
    re.compile(r"\b(?:the|this|that|your)\s+(?:book|textbook)\b", re.IGNORECASE),
    re.compile(r"\btextbook\b", re.IGNORECASE),
    re.compile(r"教\s*材"),
    re.compile(r"课\s*本"),
    re.compile(r"书\s*中"),
    re.compile(r"这\s*本\s*书"),
    re.compile(r"引\s*文"),
    re.compile(r"引\s*用"),
)

#: Weaker signals: a chapter/section/exercise mention. Enough to attach the
#: notice's conditional line, not enough to strip a tool from the turn.
_WEAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bchapter\b", re.IGNORECASE),
    re.compile(r"\bsection\s+\d", re.IGNORECASE),
    re.compile(r"\bexercises?\b", re.IGNORECASE),
    re.compile(r"\bproblem\s+\d", re.IGNORECASE),
    re.compile(r"章\s*节"),
    re.compile(r"第\s*[0-9一二三四五六七八九十]+\s*章"),
    re.compile(r"本\s*章"),
    re.compile(r"习\s*题"),
    re.compile(r"例\s*题"),
)

#: An explicit request to use the local machine. The learner who says "run it"
#: or "look in the workspace" is not asking about a textbook, so the gate stays
#: out of the way even when a book word also appears.
_LOCAL_TOOL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bexec\b", re.IGNORECASE),
    re.compile(r"\bshell\b", re.IGNORECASE),
    re.compile(r"\bworkspace\b", re.IGNORECASE),
    re.compile(r"\brun\s+(?:this|it|the)\b", re.IGNORECASE),
    re.compile(r"\bscript\b", re.IGNORECASE),
    re.compile(r"命\s*令"),
    re.compile(r"运\s*行"),
    re.compile(r"脚\s*本"),
    re.compile(r"工\s*作\s*区"),
)

_NOTICE_ZH = (
    "本轮没有挂载教材/知识库。若用户的问题涉及教材内容、页码、题号或引用，"
    "回答的第一句必须原话说「本轮没有挂载教材，无法给出页码」，"
    "然后请用户在输入框挂载教材/知识库；"
    "不要用 workspace 文件列表、本次会话里此前的截图或附件、或 shell 结果替代教材检索"
    "——它们不是教材，据此作答会给出与教材不符的结论。"
)

_NOTICE_ZH_ESCALATED = (
    "本轮这个问题就属于教材/页码类：第一句原样输出「本轮没有挂载教材，无法给出页码」，"
    "然后请学习者挂载，不要先去翻工作区或跑命令。"
)

_NOTICE_EN = (
    "This turn has no textbook/knowledge base mounted. If the question is about "
    "textbook content, a page number, an exercise number or a citation, your FIRST "
    'sentence must be, verbatim: "No textbook is mounted this turn, so I cannot give '
    'a page number." Then ask the learner to mount it. Do not substitute workspace '
    "file listings, screenshots or attachments from earlier in this conversation, or "
    "shell output for textbook retrieval \u2014 they are not the textbook, and answering "
    "from them produces a conclusion that contradicts the book."
)

_NOTICE_EN_ESCALATED = (
    "This question is exactly that kind: open with that sentence verbatim, then ask "
    "the learner to mount the book, instead of browsing the workspace or running "
    "commands first."
)


def _as_names(value: Any) -> list[str]:
    """Normalise a KB / reference list to non-empty strings."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        value = list(value.values())
    if not isinstance(value, Iterable):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = (
                item.get("name")
                or item.get("id")
                or item.get("ref_id")
                or item.get("book_id")
                or item.get("material_id")
                or ""
            )
        text = str(item or "").strip()
        if text:
            out.append(text)
    return out


def has_textbook_grounding(
    knowledge_bases: Any = None,
    book_references: Any = None,
    reading_references: Any = None,
    *,
    reading_material_id: Any = None,
) -> bool:
    """Whether this turn already carries text the textbook question can use.

    A mounted knowledge base is the normal case. A book reference (the reader's
    open book) and a reading document both carry their own retrieved text, so a
    turn holding either is grounded too — telling that learner "no textbook is
    mounted" would be false.
    """
    return bool(
        _as_names(knowledge_bases)
        or _as_names(book_references)
        or _as_names(reading_references)
        or (isinstance(reading_material_id, str) and reading_material_id.strip())
    )


def is_textbook_lookup_question(text: str) -> bool:
    """Strong signal: the message asks for book content, a page or a citation."""
    body = str(text or "")
    if not body.strip():
        return False
    return any(pattern.search(body) for pattern in _STRONG_PATTERNS)


def mentions_textbook_weakly(text: str) -> bool:
    """Weak signal: a chapter, section or exercise mention without a page."""
    body = str(text or "")
    if not body.strip():
        return False
    return any(pattern.search(body) for pattern in _WEAK_PATTERNS)


def asks_for_local_tools(text: str) -> bool:
    """The learner explicitly wants the machine, not the book."""
    body = str(text or "")
    if not body.strip():
        return False
    return any(pattern.search(body) for pattern in _LOCAL_TOOL_PATTERNS)


def turn_guard_notice(
    *,
    knowledge_bases: Any = None,
    book_references: Any = None,
    reading_references: Any = None,
    reading_material_id: Any = None,
    user_text: str = "",
    language: str = "en",
    has_current_attachment: bool = False,
) -> str:
    """The per-turn notice, or ``""`` when the turn is grounded / unrelated.

    Returns the conditional block for any ungrounded turn, and adds one
    imperative sentence when the question itself is a textbook lookup.
    """
    if has_textbook_grounding(
        knowledge_bases,
        book_references,
        reading_references,
        reading_material_id=reading_material_id,
    ):
        return ""
    text = str(user_text or "")
    if has_current_attachment and re.search(
        r"附件|附图|截图|照片|图中|图片|上传|\b(?:attached|attachment|image|photo|screenshot|upload)\b",
        text,
        re.I,
    ):
        # In "the first problem in this attachment" the ordinal selects
        # local content. Preserve independent book, page and citation cues.
        text = re.sub(
            r"第\s*[0-9一二三四五六七八九十百零]+\s*题|\b(?:problem|exercise)\s+\d+\b",
            " ",
            text,
            flags=re.I,
        )
    strong = is_textbook_lookup_question(text)
    if strong and _QUOTED_TERM.search(text):
        # In a passage to analyse, a page number can be *part of the story*.
        # Keep the original tool restrictions and any actual source request.
        task = _QUOTED_TERM.sub(" ", text)
        if (
            re.search(
                r"分析|对照|对比|修辞|语气|翻译|措辞|\b(?:analy[sz]e|contrast|translate|wording)\b",
                task,
                re.I,
            )
            and not is_textbook_lookup_question(task)
            and not mentions_textbook_weakly(task)
            and not re.search(
                r"查找|查证|原书|出处|哪.{0,3}页|第几页|定位|原文在|核实|来源|"
                r"\b(?:source|find|look up|verify|cite|citation|pages?|where)\b",
                task,
                re.I,
            )
        ):
            return ""
    if not strong and not mentions_textbook_weakly(text):
        # Nothing in the message is about a book: stay silent rather than
        # announce the missing textbook to every ordinary chat turn.
        return ""
    zh = str(language or "").strip().lower().startswith("zh")
    if zh:
        notice = _NOTICE_ZH
        if strong:
            notice = f"{notice}\n{_NOTICE_ZH_ESCALATED}"
        return notice
    notice = _NOTICE_EN
    if strong:
        notice = f"{notice}\n{_NOTICE_EN_ESCALATED}"
    return notice


_QUOTED_TERM = re.compile(r'“[^”\n]{2,120}”|‘[^’\n]{2,120}’|「[^」\n]{2,120}」|"[^"\n]{2,120}"')
_PRESENCE_QUERY = re.compile(
    r"有没有|是否(?:有|提到|提及|介绍|涉及|讲|收录)|有无|能否找到|能找到.{0,12}(?:吗|原文)|"
    r"(?:有|找到)(?:依据|原文|证据)(?:才|再)引用|\bcite only if (?:supported|found)\b|"
    r"\b(?:mention|discuss|cover|define|contain)s?\b",
    re.I,
)
_COMPOUND_QUERY = re.compile(
    r"分别|比较|对比|以及|同时|另外|然后|再举|并(?:把|将|请)|(?:请|可以|允许)(?:用|结合|补充)?课外|"
    r"\b(?:compare|both|also|outside knowledge|external sources?)\b",
    re.I,
)
_SOURCE_ONLY_CLAUSE = re.compile(
    r"(?:请)?(?:只|仅)(?:查阅?|检索|依据|根据|参考|使用)[^，,；;。]{0,50}(?:教材|课本|资料|材料|这本书|本书|原文)|"
    r"(?:please\s+)?(?:only\s+(?:use|consult|search|check)|(?:use|consult|search|check)\s+only)\s+"
    r"[^,;.]{0,60}\b(?:books?|textbooks?|sources?|materials?)",
    re.I,
)
_VERIFY_CLAUSE = re.compile(
    r"(?:请)?(?:说明|核实|核对|确认)?(?:能否找到|是否(?:有|能找到)|有没有)"
    r"(?:讲解|解释|说明|支持|讨论|涉及)?(?:这一|这个|这项|该)?(?:问题|概念|说法|结论)?"
    r"(?:的)?(?:教材)?(?:原文|依据|段落)|"
    r"(?:is there|can you find) (?:a|any) (?:passage|evidence)(?: (?:explaining|supporting) (?:it|this))?",
    re.I,
)


_BOOK_PLACE = (
    r"(?:在)?(?:这本|那本|本|该|所选的?|选中的?)?(?:教材|课本|书|资料|原文)(?:里|中|上|内)?"
)
_MISSING_TEXT = (
    r"(?:相关的?|对应的?|明确的?|支持性的?)?(?:教材|书中)?(?:原文|依据|证据|段落|内容|说明)"
)
_ZH_MISS = (
    rf"(?:{_BOOK_PLACE})?(?:(?:找|查|检索|搜)不到|(?:没(?:有)?|未(?:能)?)(?:找到|查到|检索到|给出|提到|提及|涉及|讲[过到]?|写[明到]?)|没有|无)"
    rf"(?:{_MISSING_TEXT})?(?:的?话)?"
)
_EN_OBJECT = r"(?:it|this|that|anything|(?:any |a |the )?(?:supporting |relevant |direct )?(?:evidence|passage|text|support))"
_EN_BOOK = r"(?:in (?:the |this |that |the selected |the attached )?(?:book|textbook|text|material|source))"
_EN_MISS = (
    rf"(?:you (?:can(?:not|['’]t)|could(?: not|n['’]t)|do(?: not|n['’]t)) (?:find|locate|see) {_EN_OBJECT}"
    rf"|there (?:is|was) no (?:supporting |relevant |direct )?(?:evidence|passage|text|support)"
    rf"|(?:it(?: is|['’]s) )?not (?:found|covered|mentioned|discussed)"
    rf"|it (?:is not|isn['’]t) {_EN_BOOK}|it['’]s not {_EN_BOOK}"
    rf"|(?:the|this) (?:book|textbook|text) (?:does not|doesn['’]t) (?:cover|mention|discuss|contain) {_EN_OBJECT}"
    rf"|not)(?: {_EN_BOOK})?"
)
_BRIEF_LOOKUP_TAIL = re.compile(
    rf"(?:^|[。！？!?；;，,：:.\n])\s*(?:"
    rf"(?:若(?:是)?|如果|要是|假如|如)?\s*(?P<zh_miss>{_ZH_MISS})(?:的(?:那|这|该)?(?:一?项|一?部分|子问))?\s*[，,]?\s*(?:那就|就)?(?:请)?"
    rf"(?:直说|(?:直接|简短地?|简单地?|一句话|只需|只要|如实|明确)(?:说(?:明)?|告诉我|回答|告知)"
    rf"|(?:说(?:明)?|回答|告诉我|告知)(?=[‘“「\"]?{_ZH_MISS}))"
    rf"(?:[‘“「\"]?{_ZH_MISS}[’”」\"]?)?(?:即可|就好|就行|就可以)?"
    rf"|if\s+(?P<en_miss>{_EN_MISS})(?: for (?:one|a|that) (?:part|subquestion))?\s*[,，]?\s*(?:then )?(?:please )?(?:just |simply |briefly )?"
    rf"(?:(?:say|state|tell me) (?:so|that|you (?:could(?: not|n['’]t)|can(?:not|['’]t)) find it)|tell me)"
    rf"(?: directly| briefly)?)\s*[。.!！]?\s*$",
    re.I,
)
_ATTACHED_SOURCE_ONLY = re.compile(
    r"(?:请)?(?:只|仅)(?:查阅?|检索|据|依据|根据|参考|使用)(?:本|这本|该|所选的?|选中的?|已选的?)?"
    r"(?:教材|课本|书|资料|材料|原文)|"
    r"(?:please )?(?:only (?:use|consult|search|check)|(?:use|consult|search|check) only) "
    r"(?:(?:the|this|that) )?(?:(?:selected|attached|provided) )?(?:book|textbook|source|material)",
    re.I,
)


def brief_book_lookup_query(question: str) -> str | None:
    """Remove a trailing response instruction, preserving the entire subject and every subquestion."""
    tail = _BRIEF_LOOKUP_TAIL.search(question)
    if not tail:
        return None
    body = question[: tail.start()].strip()
    # A title or a quoted example can mention a textbook or the instruction itself.
    quoted = list(_QUOTED_TERM.finditer(question)) + list(re.finditer(r"《[^》]*》", question))
    if any(span.start() <= tail.start() < span.end() for span in quoted):
        return None
    unquoted = _QUOTED_TERM.sub("", re.sub(r"《[^》]*》", "", body))
    # A selected book supplies the ordinary chat scope even if the learner
    # doesn't repeat its name. Leave explicit requests for another resource alone.
    if (asks_for_local_tools(unquoted) and not is_textbook_lookup_question(unquoted)) or re.search(
        r"(?:我的|哪个)文件夹|(?:上网|在网上|去网上)(?:查|找|搜)|"
        r"\b(?:search the web|(?:in|search|open) (?:my |the )?(?:folder|directory|local files))\b",
        unquoted,
        re.I,
    ):
        return None
    # “If not” can refer to a mathematical condition rather than a search.
    missing = tail["zh_miss"] or tail["en_miss"]
    if re.fullmatch(r"(?:没有|无)(?:的?话)?|not", missing, re.I) and not re.search(
        r"(?:书|教材|课本|资料)[中里上]?(?:是否|有无|有没有|有没)|能否(?:查到|找到)|"
        r"\b(?:does (?:this|the|that) (?:selected )?(?:book|textbook)|can you find|is there (?:a|any) passage)\b",
        unquoted,
        re.I,
    ):
        return None
    # Strip only a standalone source restriction. Keep title, page ranges, relations,
    # comparisons and quotations in the remaining question even if one looks like a search term.
    parts = re.split(r"[，,。！？!?；;：:\n]|\.\s+", body, maxsplit=1)
    prefix = parts[0].strip()
    if _ATTACHED_SOURCE_ONLY.fullmatch(prefix):
        body = parts[1].strip() if len(parts) == 2 else ""
    return body or None


def seed_lookup_query(question: str) -> str:
    """Extract one source lookup while keeping the full learner request for the answer."""
    if len(question) > 350:
        return question
    matches = list(_QUOTED_TERM.finditer(question))
    if len(matches) == 1:
        quoted = matches[0]
        rest = question[: quoted.start()] + question[quoted.end() :]
        if (
            (
                is_textbook_lookup_question(rest)
                or re.search(r"资料|原文|材料|\b(?:material|source)\b", rest, re.I)
            )
            and _PRESENCE_QUERY.search(rest)
            and not _COMPOUND_QUERY.search(rest)
            and len(re.findall(r"[?？]", rest)) <= 1
        ):
            return quoted.group()[1:-1].strip() or question
    elif not matches and not _COMPOUND_QUERY.search(question):
        # A source restriction, one unquoted question, and a request to locate
        # the passage. Full-match the outer clauses so no other task is dropped.
        clauses = [
            part.strip().removesuffix(".")
            for part in re.split(r"[。！？!?：:]|(?<=\.)\s+", question)
            if part.strip()
        ]
        if (
            len(clauses) == 3
            and _SOURCE_ONLY_CLAUSE.fullmatch(clauses[0])
            and not re.search(r"\band\b", clauses[0], re.I)
            and _VERIFY_CLAUSE.fullmatch(clauses[2])
        ):
            return clauses[1]
    return question


def should_withhold_local_tools(
    *,
    knowledge_bases: Any = None,
    book_references: Any = None,
    reading_references: Any = None,
    reading_material_id: Any = None,
    user_text: str = "",
) -> bool:
    """Whether this turn should not be offered ``exec`` / ``workspace_*``.

    Narrow on purpose — see the module docstring. Only a strong textbook lookup
    with nothing mounted qualifies, and an explicit "run it / look in the
    workspace" request always wins.
    """
    if has_textbook_grounding(
        knowledge_bases,
        book_references,
        reading_references,
        reading_material_id=reading_material_id,
    ):
        return False
    text = str(user_text or "")
    if asks_for_local_tools(text):
        return False
    return is_textbook_lookup_question(text)
