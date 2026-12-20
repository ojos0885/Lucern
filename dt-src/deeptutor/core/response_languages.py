"""Supported reply languages used by core turn-request validation (en / zh)."""

from contextlib import contextmanager
from contextvars import ContextVar
import re

SUPPORTED_RESPONSE_LANGUAGES: tuple[str, ...] = (
    "en",
    "zh",
)

_turn_language: ContextVar[str] = ContextVar("reply_language", default="en")
_QUOTED_TEXT = re.compile(
    r"""(?P<fence>~~~|```).*?(?:(?P=fence)|\Z)|^[^\S\r\n]*>[^\n]*"""
    r"""|`[^`\n]*`|“[^“”]*”|「[^「」]*」|"[^"\n]*"|(?<!\w)'[^'\n]*'""",
    re.DOTALL | re.MULTILINE,
)
_LANGUAGE_REQUEST = re.compile(
    r"(?:^|[.!?。！？,，;；\n]|(?=请(?:你)?(?:改用|使用|用)))"
    r"[^\S\r\n]*(?:"
    r"(?:please\s+)?(?:(?:could|can|would)\s+you\s+(?:please\s+)?)?"
    r"(?:(?:answer|reply|respond|explain|write|continue|switch)\s+"
    r"(?:(?:this|that|it|me|to me)\s+)?(?:in|to|using)\s+(?:simplified\s+(?=chinese\b))?(?P<en>chinese|english)\b|"
    r"use\s+(?:simplified\s+(?=chinese\b))?(?P<use>chinese|english)(?=\s*(?:[,.!?;:]|$|to (?:answer|reply|respond)\b)))|"
    r"(?:请|麻烦)?(?:你)?(?:改用|换成|切换到|使用|用)\s*(?:简体)?(?P<zh>中文|汉语|英文|英语)"
    r"(?:来)?(?:回答|回复|作答|解释|讲解|说明|继续|输出|(?:给我|给出|说)(?:一[个点条步])?小?提示|(?=[，。！\s]|$))|"
    r"(?:请)?(?P<short>中文|英文|英语)(?:回答|回复|作答|解释|讲解)"
    r")",
    re.IGNORECASE,
)


def resolve_reply_language(default: str | None, content: str, *, fixed: str | None = None) -> str:
    """Resolve once at admission. Pasted source text does not change a preference."""
    if fixed in SUPPORTED_RESPONSE_LANGUAGES:
        return fixed
    language = (default or "en").strip().lower()
    if language == "auto":
        language = "zh" if re.search(r"[\u4e00-\u9fff]", content) else "en"
    # Quoted instructions and fenced examples are not requests to the tutor.
    prose = _QUOTED_TEXT.sub(" ", content)
    for request in _LANGUAGE_REQUEST.finditer(prose):
        name = next(group for group in request.groups() if group)
        language = "zh" if name.casefold() in ("chinese", "中文", "汉语") else "en"
    return language or "en"


def current_reply_language() -> str:
    return _turn_language.get()


@contextmanager
def reply_language_scope(language: str):
    """Carry the admitted choice through nested model calls and route changes."""
    token = _turn_language.set(language)
    try:
        yield
    finally:
        _turn_language.reset(token)


def validate_reply_language_override(value: str | None) -> str | None:
    """Validate an explicit session choice; ``None`` follows the account default."""
    if value is None:
        return None
    if value not in SUPPORTED_RESPONSE_LANGUAGES:
        raise ValueError("Unsupported reply language")
    return value
