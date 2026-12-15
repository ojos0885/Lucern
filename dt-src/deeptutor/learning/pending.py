"""Public, stable views of pending mastery questions.

The persisted :class:`~deeptutor.learning.models.PendingQuestion` contains the
server-only expected answer. This module projects it into the smaller contract
that is safe to give to the tutor model and interactive clients. It also owns
the pure multiple-choice translations shared by registration, presentation,
and grading, so all three boundaries use the same immutable label/body map.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
import inspect
import re
from typing import TYPE_CHECKING, Any

from deeptutor.utils.text_display import decode_escaped_unicode_for_display

if TYPE_CHECKING:
    from deeptutor.learning.models import PendingQuestion


OPTION_PREFIX_RE = re.compile(
    r"^\s*([A-Z])\s*(?:[.:：、)）]\s*|(?:\s+-\s*|-\s+))(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_STEM_SUBJECT_IDS: frozenset[str] = frozenset(
    {
        "j_math",
        "j_phys",
        "j_chem",
        "h_math",
        "h_phys",
        "h_chem",
        "h_bio",
        "u_calc",
        "u_linalg",
        "u_prob",
    }
)
_CHEM_SUBJECT_IDS: frozenset[str] = frozenset({"j_chem", "h_chem"})
_PLUGIN_TO_SUBJECT: dict[str, str] = {
    "chemistry": "h_chem",
    "physics": "h_phys",
    "biology": "h_bio",
    "u_calc": "u_calc",
    "u_linalg": "u_linalg",
    "u_prob": "u_prob",
}
_INTERROGATIVE_RE = re.compile(
    r"[?？]|\b(?:why|what|how|can|could|would|explain)\b|为什么|为何|怎么|如何|什么|解释",
    re.IGNORECASE,
)


def derive_subject_id(
    *,
    subject_id: str = "",
    knowledge_point_id: str = "",
    atlas_kc_id: str = "",
    kc_id: str = "",
    verifier_plugin: str = "",
    material_title: str = "",
) -> str:
    """Derive canonical STEM subject_id from explicit ID, KC prefix, or verifier_plugin."""
    _ = material_title
    sid = str(subject_id or "").strip()
    if sid:
        return sid
    for candidate in (atlas_kc_id, knowledge_point_id, kc_id):
        val = str(candidate or "").strip()
        if not val:
            continue
        if val in _STEM_SUBJECT_IDS:
            return val
        for sep in (".", ":"):
            if sep in val:
                prefix = val.split(sep, 1)[0].strip()
                if prefix in _STEM_SUBJECT_IDS:
                    return prefix
    vp = str(verifier_plugin or "").strip().lower()
    return _PLUGIN_TO_SUBJECT.get(vp, "")


def is_chem_subject(subject_id: str = "", *, verifier_plugin: str = "") -> bool:
    """True when the subject or verifier plugin represents chemistry."""
    return (
        str(subject_id or "").strip() in _CHEM_SUBJECT_IDS
        or str(verifier_plugin or "").strip().lower() == "chemistry"
    )


@lru_cache(maxsize=128)
def _supported_kwarg_names(fn: Callable[..., Any]) -> frozenset[str] | None:
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return None
    names: list[str] = []
    for param in params:
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return None
        if param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            names.append(param.name)
    return frozenset(names)


def call_with_supported_kwargs(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Call *fn* forwarding only kwargs accepted by its live signature (0.1/0.2 safe)."""
    supported = _supported_kwarg_names(fn)
    if supported is None:
        return fn(*args, **kwargs)
    filtered = {k: v for k, v in kwargs.items() if k in supported}
    return fn(*args, **filtered)


def positional_label(index: int) -> str:
    """The label an option carries by its position: A, B, C, … then 27, 28, …"""
    return chr(ord("A") + index) if index < 26 else str(index + 1)


def _option_texts(options: list[str]) -> list[str]:
    return [text for text in (str(raw or "").strip() for raw in options) if text]


def _split_labelled(texts: list[str]) -> tuple[list[str], list[str]] | None:
    """``(labels, bodies)`` when every option carries a single-letter prefix."""
    labels: list[str] = []
    bodies: list[str] = []
    for text in texts:
        if len(text) == 1 and text.isalnum():
            # Legacy rows persisted the bare labels themselves.
            labels.append(text.upper())
            bodies.append(text)
            continue
        match = OPTION_PREFIX_RE.match(text)
        if match is None:
            return None
        labels.append(match.group(1).upper())
        bodies.append(match.group(2).strip())
    return labels, bodies


def option_label_intent(options: list[str]) -> list[str] | None:
    """The A/B/C labels the caller *meant* to give, or ``None`` if unlabelled.

    "Meant to" is decided by two things together: every option carries a
    single-letter prefix, and the first one is ``A``. A leading letter alone is
    not evidence — ``"x - 1 = 0"`` matches the prefix pattern and would
    otherwise register as option ``X`` with the body ``"1 = 0"``, which is how
    a maths question ended up with mislabelled and (once two options collided
    on one letter) duplicated choices.

    The returned labels may still be malformed — repeated or skipping a letter.
    :func:`parse_options` reads those positionally so nothing is lost, and
    registration rejects them so the model fixes the question instead.
    """
    split = _split_labelled(_option_texts(options))
    if split is None:
        return None
    labels, _ = split
    return labels if labels and labels[0] == "A" else None


def canonical_labels(count: int) -> set[str]:
    """The label set a well-formed *count*-option question must carry."""
    return {positional_label(index) for index in range(count)}


def parse_options(options: list[str]) -> dict[str, str]:
    """Map persisted option strings to their stable ``{label: body}`` form."""
    texts = _option_texts(options)
    split = _split_labelled(texts)
    if split is not None:
        labels, bodies = split
        if labels[:1] == ["A"] and set(labels) == canonical_labels(len(labels)):
            return dict(zip(labels, bodies, strict=True))
    return {positional_label(index): text for index, text in enumerate(texts)}


def has_option_bodies(options: dict[str, str]) -> bool:
    """Whether a choice map holds real answer text, not only A/B/C labels."""
    return len(options) >= 2 and all(
        value.strip() and value.strip().upper() != key.upper() for key, value in options.items()
    )


def resolve_answer(answer: str, options: dict[str, str], subject_id: str = "") -> str:
    """Resolve a label, exact body, labelled option, or unique body to its stable label."""
    candidate = str(answer or "").strip()
    if not candidate:
        return ""

    key = candidate.upper()
    if key in options:
        return key

    exact_cs = [label for label, text in options.items() if str(text or "").strip() == candidate]
    if len(exact_cs) == 1:
        return exact_cs[0]
    if len(exact_cs) > 1:
        return ""

    prefix_match = OPTION_PREFIX_RE.match(candidate)
    if prefix_match and prefix_match.group(1).upper() in options:
        return prefix_match.group(1).upper()

    if is_chem_subject(subject_id):
        return ""

    needle = candidate.casefold()
    exact_cf = [
        label for label, text in options.items() if str(text or "").strip().casefold() == needle
    ]
    if len(exact_cf) == 1:
        return exact_cf[0]
    if len(exact_cf) > 1:
        return ""
    contained = [label for label, text in options.items() if needle in str(text or "").casefold()]
    return contained[0] if len(contained) == 1 else ""


def _squeezed(value: str, *, case_sensitive: bool = False) -> str:
    """Whitespace-stripped string, optionally preserving case for chemical formulas."""
    compact = "".join(str(value or "").split())
    return compact if case_sensitive else compact.casefold()


def _mentioned_labels(text: str, labels: Iterable[str]) -> list[str]:
    """Labels named in *text* as standalone tokens, excluding chemistry/unit tokens."""
    found: list[str] = []
    for label in labels:
        pattern = rf"(?<![0-9A-Za-z°℃]){re.escape(label)}(?![0-9A-Za-z°℃₀-₉⁺⁻+-])"
        for match in re.finditer(pattern, text, re.IGNORECASE):
            prefix = text[: match.start()]
            if re.search(
                r"(?:元素|原子|分子|离子|单质|维生素|摄氏度|度|°|℃)\s*$",
                prefix,
            ):
                continue
            found.append(label)
            break
    return found


def resolve_choice_submission(
    answer: str,
    options: dict[str, str],
    subject_id: str = "",
) -> str:
    """Resolve a learner submission to the option label it picked, or ``""``."""
    candidate = str(answer or "").strip()
    if not candidate:
        return ""
    key = candidate.upper()
    if key in options:
        return key

    needle_cs = _squeezed(candidate, case_sensitive=True)
    exact_cs = [
        label for label, body in options.items() if _squeezed(body, case_sensitive=True) == needle_cs
    ]
    if len(exact_cs) == 1:
        return exact_cs[0]
    if len(exact_cs) > 1:
        return ""

    prefix_match = OPTION_PREFIX_RE.match(candidate)
    if prefix_match and prefix_match.group(1).upper() in options:
        return prefix_match.group(1).upper()

    if not is_chem_subject(subject_id):
        needle_cf = _squeezed(candidate, case_sensitive=False)
        exact_cf = [
            label
            for label, body in options.items()
            if _squeezed(body, case_sensitive=False) == needle_cf
        ]
        if len(exact_cf) == 1:
            return exact_cf[0]
        if len(exact_cf) > 1:
            return ""

    if _INTERROGATIVE_RE.search(candidate):
        return ""

    mentioned = _mentioned_labels(candidate, options)
    return mentioned[0] if len(mentioned) == 1 else ""


_BARE_INVALID_LABEL_RE = re.compile(r"^[A-Za-z][。.!！]?$")


def can_semantically_judge_choice(
    answer: str,
    options: dict[str, str],
    subject_id: str = "",
) -> bool:
    """Whether an unresolved choice reply is substantive enough for AI semantic judging.

    When deterministic label/body matching misses, a declarative paraphrase in
    the learner's own words should fall through to the AI semantic judge rather
    than returning ``ungraded`` immediately. Clarifying questions, empty text,
    ambiguous multi-option mentions (``"A or B"``), and bare out-of-range
    letters (``"E"``) stay ungraded/unreadable.
    """
    del subject_id
    candidate = str(answer or "").strip()
    if not candidate or not has_option_bodies(options):
        return False
    if _INTERROGATIVE_RE.search(candidate):
        return False
    if _BARE_INVALID_LABEL_RE.fullmatch(candidate):
        return False
    mentioned = _mentioned_labels(candidate, options)
    return len(mentioned) == 0


def is_readable_choice_answer(
    answer: str,
    options: list[str] | dict[str, str],
    subject_id: str = "",
) -> bool:
    """Whether *answer* identifies exactly one option on a choice question.

    Composer text that is a clarifying question (or otherwise unmappable) must
    not be treated as a committed pick — see mastery gate stall #1004.
    """
    option_map = parse_options(options) if isinstance(options, list) else options
    if not option_map:
        return False
    candidate = str(answer or "").strip()
    resolved = resolve_choice_submission(candidate, option_map, subject_id=subject_id)
    if not resolved:
        return False

    # Exact labels (optionally followed by declarative punctuation), labelled
    # answers, and exact option bodies are unambiguous without extra wording.
    if re.fullmatch(rf"{re.escape(resolved)}[。.!！]?", candidate, re.IGNORECASE):
        return True
    prefix_match = OPTION_PREFIX_RE.match(candidate)
    if prefix_match and prefix_match.group(1).upper() == resolved:
        return True
    chem = is_chem_subject(subject_id)
    if _squeezed(candidate, case_sensitive=chem) == _squeezed(
        option_map[resolved], case_sensitive=chem
    ):
        return True

    # Merely mentioning one label is not an answer. In particular, questions
    # such as "why is B wrong?" used to resolve to B and freeze the gate.
    if _INTERROGATIVE_RE.search(candidate):
        return False

    label = re.escape(resolved)
    return bool(
        re.search(
            rf"(?:\b(?:answer(?:\s+is)?|choose|pick|select|"
            rf"think(?:\s+it(?:'s|\s+is))?|go\s+with)\s*(?:option\s*)?{label}\b|"
            rf"(?:答案(?:是|为)?|我?选(?:择)?|应该是|我觉得是)\s*{label})",
            candidate,
            re.IGNORECASE,
        )
    )


@dataclass(frozen=True, slots=True)
class PublicPendingOption:
    """One learner-visible option; ``id`` and ``label`` are intentionally stable."""

    id: str
    label: str
    body: str

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label, "body": self.body}


@dataclass(frozen=True, slots=True)
class PublicPendingQuestion:
    """Learner-visible pending state, deliberately excluding the answer key."""

    question_id: str
    prompt: str
    question_type: str
    options: tuple[PublicPendingOption, ...] = ()
    questions: tuple[PublicPendingQuestion, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = {
            "question_id": self.question_id,
            "prompt": self.prompt,
            "question_type": self.question_type,
            "options": [option.to_dict() for option in self.options],
        }
        if self.questions:
            result["questions"] = [question.to_dict() for question in self.questions]
        return result


def public_pending_question(pending: PendingQuestion) -> PublicPendingQuestion:
    """Project persisted pending state without exposing ``expected_answer``."""
    options = (
        tuple(
            PublicPendingOption(id=option.label, label=option.label, body=option.body)
            for option in pending.options
        )
        if pending.question_type == "choice"
        else ()
    )
    return PublicPendingQuestion(
        question_id=pending.question_id,
        prompt=decode_escaped_unicode_for_display(pending.prompt),
        question_type=pending.question_type,
        questions=tuple(public_pending_question(q) for q in pending.questions),
        options=tuple(
            PublicPendingOption(
                id=option.id,
                label=decode_escaped_unicode_for_display(option.label),
                body=decode_escaped_unicode_for_display(option.body),
            )
            for option in options
        ),
    )


__all__ = [
    "OPTION_PREFIX_RE",
    "can_semantically_judge_choice",
    "canonical_labels",
    "PublicPendingOption",
    "PublicPendingQuestion",
    "has_option_bodies",
    "is_readable_choice_answer",
    "option_label_intent",
    "parse_options",
    "positional_label",
    "public_pending_question",
    "resolve_answer",
    "resolve_choice_submission",
]
