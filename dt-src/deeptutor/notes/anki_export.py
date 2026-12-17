"""Render notebook flashcards as Anki's tab-separated import text.

The format follows Anki 2.1.55+ header lines so File -> Import creates Basic
notes in a deck named after each note. GUIDs are the stable review ``card_id``
values, so a later import updates the same cards instead of duplicating them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
import json
import re
from typing import Any

from deeptutor.notes.doc_store import CoWriterDocument, CoWriterStorage
from deeptutor.notes.review import page_cards

ANKI_HEADERS: tuple[str, ...] = (
    "#separator:tab",
    "#html:true",
    "#notetype:Basic",
    "#deck column:3",
    "#tags column:4",
    "#guid column:5",
)

_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC = re.compile(
    r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)|(?<![A-Za-z0-9_])_(?!_)(.+?)(?<!_)_(?![A-Za-z0-9_])"
)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_SLUG_SPLIT = re.compile(r"[^\w]+", flags=re.UNICODE)
_SLOT = re.compile(r"\x00(\d+)\x00")

# Export privacy sanitization patterns (deliberately safe for $10 prices and LaTeX math).
_LOCAL_LOOPBACK_URL_RE = re.compile(
    r"(?i)\b(?:https?|wss?)://(?:127\.0\.0\.1|localhost|\[::1\]|0\.0\.0\.0)"
    r"(?::\d{1,5})?(?:/[^\s\"'<>)\]}]*|\?[^\s\"'<>)\]}]*)?"
)
_LOCAL_LOOPBACK_HOST_TOKEN_RE = re.compile(
    r"(?i)(?:"
    r"(?<![0-9.])127\.0\.0\.1(?::\d{1,5})?(?:(?:/|\?)[^\s\"'<>)\]}]*)?(?![0-9.])"
    r"|\blocalhost(?::\d{1,5}(?:(?:/|\?)[^\s\"'<>)\]}]*)?|(?:(?:/|\?)[^\s\"'<>)\]}]+))"
    r"|\[::1\](?::\d{1,5}(?:(?:/|\?)[^\s\"'<>)\]}]*)?|(?:(?:/|\?)[^\s\"'<>)\]}]+))"
    r")"
)
_URL_SECRET_QUERY_PARAM_RE = re.compile(
    r"(?i)([?&])(token|access_token|auth_token|refresh_token|session_token|"
    r"api_key|apikey|secret|sid|tarn_pocket_sid|key)=([^&#\s\"'<>)\]}]{6,})"
)
_POCKET_SID_RE = re.compile(r"(?i)\btarn_pocket_sid\s*=\s*[^\s;\"'<>)\]}&]+")
_BEARER_TOKEN_RE = re.compile(r"(?i)\bBearer[ \t]+[A-Za-z0-9._~+/=-]{8,}")
_BASIC_AUTH_RE = re.compile(r"(?i)\bAuthorization[ \t]*:[ \t]*Basic[ \t]+[A-Za-z0-9+/=]{8,}")
# Match sk- API keys (hyphenated) without touching Lucern sync tags `lucern::sk_<hash>`.
_API_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"sk-(?:proj-|ant-|live-|test-|svcacct-|or-v1-)?[A-Za-z0-9_-]{12,}"
    r"|AIza[0-9A-Za-z_-]{20,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|hf_[A-Za-z0-9]{20,}"
    r"|gsk_[A-Za-z0-9]{20,}"
    r"|pplx-[A-Za-z0-9]{20,}"
    r"|AKIA[0-9A-Z]{16}(?![A-Za-z0-9])"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r")"
)
_JWT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
)
_SECRET_KV_RE = re.compile(
    r"(?i)\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|"
    r"secret[_-]?key|session[_-]?token|client[_-]?secret|private[_-]?key)\s*[:=]\s*"
    r"[\"']?[A-Za-z0-9._~+/=-]{8,}[\"']?"
)
_EMAIL_RE = re.compile(
    r"(?i)(?:mailto:(?://)?|mailto%3a)?"
    r"(?<![A-Za-z0-9._%+-])"
    r"[A-Za-z0-9._+-]+(?:@|&#0*64;|&#[xX]0*40;|%40)"
    r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}(?![A-Za-z0-9-])"
)
_ACCOUNT_KV_RE = re.compile(
    r"(?i)\b(?:owner_id|user_id|account_id|account_name|username|login_name|"
    r"user_email|owner_email)\s*[:=]\s*[\"']?[^\s\"'`,;)}\]]+[\"']?"
)
_INTERNAL_ACCOUNT_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:owner|user|usr|acct|uid)_[A-Za-z0-9_-]{6,}"
)
_PATH_SEG_NO_SEP = r"[^\\/\s\"'<>|)\]}]+"
_PATH_DIR_SEG_WITH_SPACE = rf"{_PATH_SEG_NO_SEP}(?:[ ]{_PATH_SEG_NO_SEP}){{0,3}}"
_HOST_PATH_SCRUB_RE = re.compile(
    r"(?i)"
    # 1. file:// URIs (2 or 3 slashes, optional localhost, drive letter or /Users|/home)
    r"(?:file://(?:localhost)?(?:/+[A-Za-z]:[/\\]|/+(?:Users|home)/|[A-Za-z]:[/\\])"
    rf"(?:{_PATH_DIR_SEG_WITH_SPACE}[/\\]+)*{_PATH_SEG_NO_SEP}?)"
    # 2. UNC network paths (\\host\Users\..., \\host\home\..., \\host\c$\...)
    r"|(?:(?<![A-Za-z0-9_/\\])\\{2,4}[A-Za-z0-9._-]+\\{1,4}"
    r"(?:Users|home|Documents and Settings|[A-Za-z]\$)"
    rf"(?:\\{{1,4}}(?:{_PATH_DIR_SEG_WITH_SPACE}\\{{1,4}})*{_PATH_SEG_NO_SEP})?)"
    # 3. WSL / GitBash / Cygwin Windows mounts (/mnt/c/Users/..., /c/Users/...)
    r"|(?:(?<![A-Za-z0-9_/\\])/(?:mnt/|cygdrive/)?[A-Za-z]/(?:Users|Documents and Settings)"
    rf"(?:/(?:{_PATH_DIR_SEG_WITH_SPACE}/)*{_PATH_SEG_NO_SEP})?)"
    # 4. Windows drive paths (1-4 backslashes for raw/JSON-escaped paths, or forward slashes)
    r"|(?:(?<![A-Za-z0-9_/\\])(?:(?:\\{2,4}|/{2})\?(?:\\{1,4}|/))?[A-Za-z]:(?:\\{1,4}|/)"
    r"(?:Users|Documents and Settings|AppData|ProgramData|Windows)"
    rf"(?:(?:\\{{1,4}}|/)(?:{_PATH_DIR_SEG_WITH_SPACE}(?:\\{{1,4}}|/))*{_PATH_SEG_NO_SEP})?)"
    # 5. macOS / Linux home paths (/Users/<name>/..., /home/<name>/...)
    rf"|(?:(?<![A-Za-z0-9_/\\])/(?:Users|home)/(?:{_PATH_DIR_SEG_WITH_SPACE}/)*{_PATH_SEG_NO_SEP})"
)
_REDACTION_MARKER_RE = re.compile(
    r"\[(?:redacted(?:-[a-z]+)?|local-url|local-path)\]",
    re.IGNORECASE,
)
_GENERIC_ACCOUNT_STOPWORDS = frozenset(
    {
        "local",
        "default",
        "guest",
        "admin",
        "user",
        "owner",
        "none",
        "null",
        "anonymous",
        "system",
        "practice",
        "import",
        "lucern",
    }
)
EXPORT_PII_ROW_KEYS: frozenset[str] = frozenset(
    {
        "owner_id",
        "user_id",
        "account_id",
        "account_name",
        "username",
        "login_name",
        "email",
        "user_email",
        "owner_email",
        "api_key",
        "access_token",
        "auth_token",
        "session_token",
    }
)


def extract_row_privacy_identifiers(row: Mapping[str, Any] | None) -> tuple[str, ...]:
    """Collect non-generic account/owner values embedded on a raw row for targeted scrubbing."""
    if not isinstance(row, Mapping):
        return ()
    found: list[str] = []
    seen: set[str] = set()
    for key in EXPORT_PII_ROW_KEYS:
        raw = row.get(key)
        if not isinstance(raw, str):
            continue
        val = raw.strip()
        if len(val) < 4 or val.lower() in _GENERIC_ACCOUNT_STOPWORDS:
            continue
        low = val.lower()
        if low not in seen:
            seen.add(low)
            found.append(val)
    return tuple(found)


def scrub_export_privacy(
    value: Any,
    *,
    extra_redactions: Sequence[str] = (),
) -> str:
    """Scrub host paths, emails, account/owner IDs, loopback URLs/tokens, and API keys.

    Preserves legitimate math formulas (``$...$``, ``$$...$$``, LaTeX commands)
    and currency values like ``$10``.
    """
    text = str(value or "")
    if not text:
        return ""

    # 1. Loopback URLs & local/URL session tokens
    text = _LOCAL_LOOPBACK_URL_RE.sub("[local-url]", text)
    text = _LOCAL_LOOPBACK_HOST_TOKEN_RE.sub("[local-url]", text)
    text = _URL_SECRET_QUERY_PARAM_RE.sub(r"\1\2=[redacted-token]", text)
    text = _POCKET_SID_RE.sub("[redacted-token]", text)

    # 2. Bearer / Basic Auth / JWT / API keys / explicit secret k=v assignments
    text = _BEARER_TOKEN_RE.sub("Bearer [redacted]", text)
    text = _BASIC_AUTH_RE.sub("Authorization: Basic [redacted]", text)
    text = _JWT_TOKEN_RE.sub("[redacted-token]", text)
    text = _API_KEY_RE.sub("[redacted-key]", text)
    text = _SECRET_KV_RE.sub("[redacted-secret]", text)

    # 3. Emails and account/owner_id tokens
    text = _EMAIL_RE.sub("[redacted-email]", text)
    text = _ACCOUNT_KV_RE.sub("[redacted-account]", text)
    text = _INTERNAL_ACCOUNT_ID_RE.sub("[redacted-account]", text)

    # 4. Local host filesystem paths (basename-only for files; never emit home username)
    def _replace_path(match: re.Match[str]) -> str:
        raw = match.group(0)
        trailing = ""
        while raw and raw[-1] in ".,;:!?，。；：！？":
            trailing = raw[-1] + trailing
            raw = raw[:-1]
        trimmed = raw.rstrip("/\\")
        if not trimmed:
            return trailing
        parts = [p for p in re.split(r"[\\/]+", trimmed) if p]
        if not parts:
            return f"[local-path]{trailing}"
        last = parts[-1]
        last_low = last.lower()
        prev_low = parts[-2].lower() if len(parts) >= 2 else ""
        if (
            prev_low in {"users", "home", "documents and settings"}
            or last_low in {"users", "home", "appdata", "programdata", "windows"}
            or re.fullmatch(r"[a-z][:$]", last_low)
        ):
            return f"[local-path]{trailing}"
        return f"{last}{trailing}"

    text = _HOST_PATH_SCRUB_RE.sub(_replace_path, text)

    # 5. Caller-supplied explicit account identifiers (e.g. row's owner_id/username)
    for ident in extra_redactions:
        token = str(ident or "").strip()
        if len(token) < 4 or token.lower() in _GENERIC_ACCOUNT_STOPWORDS:
            continue
        pattern = re.compile(
            rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])",
            re.IGNORECASE,
        )
        text = pattern.sub("[redacted-account]", text)

    return text

# LucernMeta is a non-rendered Anki field. Never deserialize arbitrary row
# attributes (in particular local IDs, permissions, or review state) from it.
MAX_LUCERN_META = 512 * 1024


def practice_deck_path(value: object) -> list[str]:
    if isinstance(value, str):
        value = value.split("::")
    if not isinstance(value, list) or not 1 <= len(value) <= 32:
        raise ValueError("Invalid Anki deck hierarchy")
    if (
        any(
            not isinstance(level, str)
            or not level.strip()
            or len(level) > 256
            or "::" in level
            or _CONTROL_CHARS.search(level)
            for level in value
        )
        or len("::".join(value)) > 1024
    ):
        raise ValueError("Invalid Anki deck name")
    return [level.strip() for level in value]


def practice_metadata(data: dict) -> dict:
    """Validate both sides of the APKG boundary before using structured fields."""
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("Unsupported LucernMeta version")
    if not isinstance(data.get("deck_path"), list):
        raise ValueError("LucernMeta deck_path must be an array")
    result = {"version": 1, "deck_path": practice_deck_path(data.get("deck_path"))}
    for field in (
        "sync_key",
        "question_type",
        "question",
        "correct_answer",
        "explanation",
        "citation",
        "source",
    ):
        value = data.get(field)
        if not isinstance(value, str) or len(value) > 20_000 or "\x00" in value or "\x1f" in value:
            raise ValueError(f"Invalid LucernMeta {field}")
        result[field] = value
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", result["sync_key"]):
        raise ValueError("Invalid LucernMeta sync key")
    if not result["question"].strip() or not 1 <= len(result["question_type"]) <= 64:
        raise ValueError("Invalid LucernMeta question")
    choices = data.get("options")
    if (
        not isinstance(choices, dict)
        or len(choices) > 10
        or any(
            not isinstance(k, str)
            or not k.strip()
            or len(k) > 32
            or _CONTROL_CHARS.search(k)
            or not isinstance(v, str)
            or not v.strip()
            or len(v) > 20_000
            or "\x00" in v
            or "\x1f" in v
            for k, v in choices.items()
        )
        or len({k.strip().upper() for k in choices}) != len(choices)
    ):
        raise ValueError("Invalid LucernMeta options")
    result["options"] = choices
    return result


def encode_practice_metadata(item: Mapping, deck_path: list[str], sync_key: str) -> str:
    extra_ids = extract_row_privacy_identifiers(item)

    def _clean(val: Any) -> str:
        return scrub_export_privacy(val, extra_redactions=extra_ids)

    raw_options = item.get("options", {})
    clean_options = (
        {str(k): _clean(v) for k, v in raw_options.items()}
        if isinstance(raw_options, dict)
        else raw_options
    )
    clean_deck_path = [_clean(seg) or "Lucern" for seg in deck_path]
    clean_question = _clean(item["question"]).strip() or "[redacted]"
    kind = item.get("question_type") or ("single_choice" if clean_options else "short_answer")
    meta = practice_metadata(
        {
            "version": 1,
            "sync_key": sync_key,
            "deck_path": clean_deck_path,
            "question_type": "single_choice" if kind == "choice" else kind,
            "question": clean_question,
            "options": clean_options,
            "correct_answer": _clean(item.get("correct_answer", "")),
            "explanation": _clean(item.get("explanation", "")),
            "citation": _clean(item.get("citation", "")),
            "source": _clean(item.get("source", "")),
        }
    )
    # Anki treats fields as HTML. Preserve literal markup and entities as JSON escapes.
    encoded = json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
    encoded = encoded.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    if len(encoded) > MAX_LUCERN_META:
        raise ValueError("LucernMeta exceeds the per-card limit")
    return encoded


def deck_name(title: str) -> str:
    """Return the Anki deck name ``DeepTutor::<note title>``.

    Args:
        title: Note title. ``::`` is replaced so it cannot create extra decks.

    Returns:
        A sanitised hierarchical deck name.
    """
    scrubbed = scrub_export_privacy(title or "")
    cleaned = _CONTROL_CHARS.sub("", scrubbed.strip()) or "Untitled"
    cleaned = cleaned.replace("::", " — ")
    return f"DeepTutor::{cleaned}"


def note_tags(title: str) -> str:
    """Return space-separated Anki tags for a note.

    Args:
        title: Note title, turned into a slug after the ``deeptutor`` tag.

    Returns:
        ``deeptutor`` plus an optional title slug.
    """
    scrubbed = _REDACTION_MARKER_RE.sub(" ", scrub_export_privacy(title or ""))
    slug = _SLUG_SPLIT.sub("-", scrubbed.strip())
    slug = re.sub(r"-{2,}", "-", slug).strip("-").lower()
    if not slug or slug == "deeptutor":
        return "deeptutor"
    return f"deeptutor {slug}"


def markdown_to_anki_html(text: str) -> str:
    """Convert card Markdown to minimal HTML Anki can import safely.

    Paragraphs, bold, italic, code, and line breaks are preserved. ``$...$`` /
    ``$$...$$`` become Anki MathJax ``\\(...\\)`` / ``\\[...\\]``. Existing
    markup is escaped so it cannot run as HTML.

    Args:
        text: Flashcard front or back, as stored on the note.

    Returns:
        HTML with no raw tab or newline characters.
    """
    if not text:
        return ""
    scrubbed = scrub_export_privacy(text)
    normalized = scrubbed.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    slots: list[str] = []

    def stash(fragment: str) -> str:
        slots.append(fragment)
        return f"\x00{len(slots) - 1}\x00"

    from deeptutor.utils.latex.macros import expand_macros
    from deeptutor.utils.latex.mhchem import expand_mhchem
    from deeptutor.utils.latex.scanner import scan_spans

    parts = []
    for span in scan_spans(normalized):
        if span.kind == "math":
            latex = html.escape(expand_mhchem(expand_macros(span.body)))
            parts.append(stash(r"\[" + latex + r"\]" if span.display else r"\(" + latex + r"\)"))
        elif span.kind == "code":
            raw = span.body
            if "\n" in raw:
                lines = raw.splitlines()[1:]
                if lines and re.fullmatch(r"\s*(?:\x60{3,}|~{3,})\s*", lines[-1]):
                    lines.pop()
                parts.append(stash("<pre><code>" + html.escape("\n".join(lines)) + "</code></pre>"))
            else:
                parts.append(stash("<code>" + html.escape(raw.strip(chr(96))) + "</code>"))
        else:
            parts.append(span.body)
    protected = "".join(parts)
    escaped = html.escape(protected)
    marked = _BOLD.sub(lambda match: f"<b>{match.group(1) or match.group(2)}</b>", escaped)
    marked = _ITALIC.sub(lambda match: f"<i>{match.group(1) or match.group(2)}</i>", marked)
    html_body = _paragraphs(marked)
    html_body = _SLOT.sub(lambda match: slots[int(match.group(1))], html_body)
    return _anki_field(html_body)


def cards_from_document(doc: CoWriterDocument) -> list[dict[str, Any]]:
    """Return flashcards from one note, skipping malformed blocks.

    Args:
        doc: Loaded notebook page.

    Returns:
        Cards in ``page_cards`` order.
    """
    return list(page_cards(doc))


def cards_from_storage(storage: CoWriterStorage) -> list[dict[str, Any]]:
    """Return flashcards from every note in the active workspace.

    Args:
        storage: Per-user notebook store.

    Returns:
        Cards grouped by the store's document list order.
    """
    cards: list[dict[str, Any]] = []
    for summary in storage.list_documents():
        doc = storage.load_document(summary.id)
        if doc is None:
            continue
        cards.extend(page_cards(doc))
    return cards


def render_anki_export(cards: Sequence[Mapping[str, Any]]) -> str:
    """Render cards as Anki 2.1.55+ tab-separated import text.

    Args:
        cards: Mapping with ``front``, ``back``, ``page_title``, and ``card_id``.

    Returns:
        UTF-8 text with header lines, one row per card, and a trailing newline.
    """
    lines = list(ANKI_HEADERS)
    batch_redactions: list[str] = []
    seen_ids: set[str] = set()
    for card in cards:
        for ident in extract_row_privacy_identifiers(card):
            low = ident.lower()
            if low not in seen_ids:
                seen_ids.add(low)
                batch_redactions.append(ident)
    global_ids = tuple(batch_redactions)
    for card in cards:
        extra_ids = tuple(dict.fromkeys((*extract_row_privacy_identifiers(card), *global_ids)))
        title = scrub_export_privacy(str(card.get("page_title", "")), extra_redactions=extra_ids)
        front = markdown_to_anki_html(
            scrub_export_privacy(str(card.get("front", "")), extra_redactions=extra_ids)
        )
        back = markdown_to_anki_html(
            scrub_export_privacy(str(card.get("back", "")), extra_redactions=extra_ids)
        )
        deck = _anki_field(deck_name(title))
        tags = _anki_field(note_tags(title))
        guid = _anki_field(
            scrub_export_privacy(str(card.get("card_id", "")), extra_redactions=extra_ids)
        )
        lines.append("\t".join((front, back, deck, tags, guid)))
    return "\n".join(lines) + "\n"


def _paragraphs(text: str) -> str:
    chunks = re.split(r"\n{2,}", text.strip())
    parts = [f"<p>{chunk.replace(chr(10), '<br>')}</p>" for chunk in chunks if chunk != ""]
    return "".join(parts)


def _anki_field(value: str) -> str:
    return value.replace("\t", " ").replace("\r", "").replace("\n", "")
