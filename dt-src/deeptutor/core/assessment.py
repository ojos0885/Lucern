"""Assessment values shared by producers, persistence, and the HTTP API."""

from typing import Literal, get_args

AssessmentSource = Literal[
    "deep_question", "mastery_path", "immersive_reading", "book", "partner_chat", "import"
]
QuestionOriginType = Literal["conversation", "external_import", "document_analysis"]
AssessmentType = Literal["quiz", "focus_check", "qualitative", "review"]
AssessmentResult = Literal["correct", "incorrect", "partial", "ungraded", "voided"]

ASSESSMENT_SOURCES = frozenset(get_args(AssessmentSource))
QUESTION_ORIGIN_TYPES = frozenset(get_args(QuestionOriginType))
ASSESSMENT_TYPES = frozenset(get_args(AssessmentType))
ASSESSMENT_RESULTS = frozenset(get_args(AssessmentResult))

_LEGACY_ORIGIN_DOCUMENT = frozenset(
    {
        "reading",
        "material",
        "immersive_reading",
        "paper",
        "video",
        "video_learning",
        "book",
        "pdf",
        "document",
    }
)
_LEGACY_ORIGIN_IMPORT = frozenset(
    {
        "import",
        "anki",
        "csv",
        "json",
        "pack",
        "study_pack",
        "curated_pack",
        "webdav",
        "sprint",
    }
)
_LEGACY_SOURCE_READING = frozenset(
    {
        "reading",
        "paper",
        "material",
        "video",
        "video_learning",
        "lecture",
        "pdf",
        "document_analysis",
    }
)
_LEGACY_SOURCE_IMPORT = frozenset(
    {
        "external_import",
        "anki",
        "pack",
        "study_pack",
        "curated_pack",
        "webdav",
    }
)
_LEGACY_SOURCE_MASTERY = frozenset(
    {
        "mastery",
        "path",
        "chapter_boss_checkpoint",
        "sprint",
    }
)
_LEGACY_SOURCE_PARTNER = frozenset({"partner", "subagent"})
_LEGACY_SOURCE_CONVERSATION = frozenset(
    {
        "chat",
        "chat_mistake_capture",
        "micro_check",
    }
)


def normalize_origin_type(
    raw: str | None,
    *,
    session_id: str | None = None,
    material_id: str | None = None,
) -> QuestionOriginType:
    """Coerce legacy or non-canonical origin_type strings into QuestionOriginType."""
    val = str(raw or "").strip().lower()
    if val in QUESTION_ORIGIN_TYPES:
        return val  # type: ignore[return-value]
    if val in _LEGACY_ORIGIN_DOCUMENT:
        return "document_analysis"
    if val in _LEGACY_ORIGIN_IMPORT:
        return "external_import"
    if str(session_id or "").strip():
        return "conversation"
    if str(material_id or "").strip():
        return "document_analysis"
    return "conversation"


def normalize_assessment_source(
    raw: str | None,
    *,
    origin_type: str | None = None,
    material_id: str | None = None,
) -> AssessmentSource:
    """Coerce legacy or non-canonical source strings into AssessmentSource."""
    val = str(raw or "").strip().lower()
    if val in ASSESSMENT_SOURCES:
        return val  # type: ignore[return-value]
    if val in _LEGACY_SOURCE_READING:
        return "immersive_reading"
    if val in _LEGACY_SOURCE_IMPORT:
        return "import"
    if val in _LEGACY_SOURCE_MASTERY:
        return "mastery_path"
    if val in _LEGACY_SOURCE_PARTNER:
        return "partner_chat"
    if val in _LEGACY_SOURCE_CONVERSATION:
        return "deep_question"
    norm_origin = str(origin_type or "").strip().lower()
    if norm_origin == "document_analysis":
        return "immersive_reading"
    if norm_origin == "external_import":
        return "import"
    if not norm_origin and str(material_id or "").strip():
        return "immersive_reading"
    return "deep_question"
