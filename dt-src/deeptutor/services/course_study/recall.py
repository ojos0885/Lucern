"""Local reading checks. A literal source match is not independent mastery."""

from __future__ import annotations

import re
import time

from .access import check_excerpt
from .models import ReadingAnswer, ReadingChoice, ReadingRecall, StudyNote, StudySettings
from .progress_models import SaveReadingRecall
from .store import StudyError, StudyRecords, StudyStore, check_version, digest

# These are alternative words, not true/false statements about a subject.
# The only question is which expression occurs in the cited sentence.
_CONTRASTS = (
    ("极大", "极小", "最大", "最小"),
    ("不会改变", "会改变"),
    ("不改变", "改变"),
    ("必要条件", "充分条件", "充要条件"),
    ("线性无关", "线性相关"),
    ("有向图", "无向图"),
    ("正比", "反比"),
    ("零状态", "零输入"),
    ("单调递增", "单调递减"),
    ("大于等于", "小于等于"),
    ("增加", "减少"),
    ("收敛", "发散"),
    ("maximal", "maximum", "minimal", "minimum"),
    ("necessary", "sufficient"),
    ("dependent", "independent"),
    ("directed", "undirected"),
    ("increases", "decreases"),
    ("continuous", "discrete"),
    ("parallel", "perpendicular"),
    ("converges", "diverges"),
    ("injective", "surjective", "bijective"),
)
_TERMS = {word: options for options in _CONTRASTS for word in options}
_WORD = re.compile(
    "|".join(
        rf"\b{re.escape(term)}\b" if term.isascii() else re.escape(term)
        for term in sorted(_TERMS, key=len, reverse=True)
    )
)


def _cue(note: StudyNote, key: str) -> tuple[ReadingChoice | None, str]:
    for idx, source in enumerate(note.citations):
        if source.role not in {"lecture", "textbook"}:
            continue
        for sentence in re.split(r"(?<=[。！？!?])|(?<=\.)\s+|[\r\n]+", source.quote):
            text = sentence.strip()
            if not 9 <= len(text) <= 230 or any(c in text for c in "$`\\[]{}"):
                continue
            found = list(_WORD.finditer(text))
            if not found:
                continue
            # Prefer the more specific contrast (e.g. maximal vs maximum)
            # to a generic category that appears earlier in the same line.
            unique = [item for item in found if text.count(item.group()) == 1]
            if not unique:
                continue
            hit = min(unique, key=lambda m: _CONTRASTS.index(_TERMS[m.group()]))
            word = hit.group()
            start, end = hit.span()
            options = sorted(_TERMS[word], key=lambda token: digest([key, token]))
            return ReadingChoice(
                citation=idx, before=text[:start], after=text[end:], options=options
            ), word
    return None, ""


def _prose(value: str) -> str:
    # Ignore only a harmless sentence stop after a word. Preserve numbers,
    # negation, mathematical signs, punctuation inside a formula and factorials.
    return re.sub(r"(?<=[a-zA-Z\u3400-\u9fff])[。.]$", "", value.strip())


def _read(records: StudyRecords, note: StudyNote) -> tuple[ReadingRecall, str]:
    key = (
        "card_"
        + digest(
            [
                "quote-v1",
                _prose(note.question),
                _prose(note.text),
                note.explanation,
                [
                    (s.material_id, s.revision, s.role, s.locator, s.offset, s.quote)
                    for s in note.citations
                ],
            ]
        )[:32]
    )
    recall = records.get("reading_recall", ReadingRecall, key) or ReadingRecall(card_id=key)
    recall.question, word = _cue(note, key)
    return recall, word


def visible_note(
    store: StudyStore, records: StudyRecords, settings: StudySettings, note: StudyNote
) -> StudyNote:
    try:
        for source in note.citations:
            check_excerpt(store, settings, source)
    except StudyError:
        return StudyNote(
            note_id=note.note_id,
            saved_at=note.saved_at,
            text="",
            question="",
            explanation="",
            citations=[],
            unavailable=True,
        )
    review, _ = _read(records, note)
    return note.model_copy(update={"recall": review})


def record_recall(
    store: StudyStore,
    records: StudyRecords,
    body: SaveReadingRecall,
    expected: int,
    request_id: str,
    *,
    replay: bool,
) -> ReadingRecall:
    note = records.require("note", StudyNote, body.note_id)
    _, settings = records.settings()
    for source in note.citations:
        check_excerpt(store, settings, source)
    current, word = _read(records, note)
    if body.card_id != current.card_id:
        raise StudyError("source_changed", 409)
    if replay:
        return current
    check_version(expected, current.version)
    now = time.time()
    if body.rating is not None:
        current.rating = body.rating
        current.rated_at = now
    else:
        if (
            not current.question
            or not body.selection
            or body.selection not in current.question.options
        ):
            raise StudyError("invalid_choice")
        answer = ReadingAnswer(
            selection=body.selection, matches=body.selection == word, saved_at=now
        )
        current.recent = [answer, *current.recent[:5]]
        current.attempts += 1
    current.version += 1
    # Keep observations separate from the bounded, reopenable reading view.
    # Do not write to the exam scheduler, mastery, marks or coverage.
    records.put("recall_event", body, request_id)
    records.put("reading_recall", current.model_copy(update={"question": None}), current.card_id)
    return current
