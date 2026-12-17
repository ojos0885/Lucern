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
    r"(?::\d{1,5})?(?:/[^\s\"'<>)\]}，。；：！？（）【】「」《》、]*|\?[^\s\"'<>)\]}，。；：！？（）【】「」《》、]*)?"
)
_LOCAL_LOOPBACK_HOST_TOKEN_RE = re.compile(
    r"(?i)(?:"
    r"(?<![0-9.])127\.0\.0\.1(?::\d{1,5})?(?:(?:/|\?)[^\s\"'<>)\]}，。；：！？（）【】「」《》、]*)?(?![0-9.])"
    r"|\blocalhost(?::\d{1,5}(?:(?:/|\?)[^\s\"'<>)\]}，。；：！？（）【】「」《》、]*)?|(?:(?:/|\?)[^\s\"'<>)\]}，。；：！？（）【】「」《》、]+))"
    r"|\[::1\](?::\d{1,5}(?:(?:/|\?)[^\s\"'<>)\]}，。；：！？（）【】「」《》、]*)?|(?:(?:/|\?)[^\s\"'<>)\]}，。；：！？（）【】「」《》、]+))"
    r")"
)
_URL_SECRET_QUERY_PARAM_RE = re.compile(
    r"(?i)([?&])(token|access_token|auth_token|refresh_token|session_token|"
    r"api_key|apikey|secret|sid|tarn_pocket_sid|key)=([^&#\s\"'<>)\]}，。；：！？（）【】「」《》、]{6,})"
)
_POCKET_SID_RE = re.compile(r"(?i)\btarn_pocket_sid\s*=\s*[^\s;\"'<>)\]}&，。；：！？（）【】「」《》、]+")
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
_HOST_PATH_ROOT_RE = re.compile(
    r"(?i)"
    # 1. file:// URIs (2 or 3 slashes, optional localhost, drive letter or /Users|/home)
    r"(?P<file>file://(?:localhost)?(?:/+[A-Za-z]:(?P<file_sep>[/\\])|/+(?:Users|home)/|[A-Za-z]:(?P<file_sep2>[/\\])))"
    # 2. UNC network paths (\\host\Users\..., \\host\home\..., \\host\c$\...)
    r"|(?P<unc>(?<![A-Za-z0-9_/\\])\\{2,4}[A-Za-z0-9._-]+\\{1,4}"
    r"(?:Users|home|Documents and Settings|[A-Za-z]\$)"
    r"(?=\\|$|[\s\"'<>()[\]{}$=:;,?!.，。；：！？（）【】「」《》、·]))"
    # 3. WSL / GitBash / Cygwin Windows mounts (/mnt/c/Users/..., /c/Users/...)
    r"|(?P<wsl>(?<![A-Za-z0-9_/\\])/(?:mnt/|cygdrive/)?[A-Za-z]/(?:Users|Documents and Settings)"
    r"(?=/|$|[\s\"'<>()[\]{}$=:;,?!.，。；：！？（）【】「」《》、·]))"
    # 4. Windows drive paths (1-4 backslashes for raw/JSON-escaped paths, or forward slashes)
    r"|(?P<win>(?<![A-Za-z0-9_/\\])(?:(?:\\{2,4}|/{2})\?(?:\\{1,4}|/))?[A-Za-z]:(?P<win_sep>\\{1,4}|/)"
    r"(?:Users|Documents and Settings|AppData|ProgramData|Windows)"
    r"(?=[\\/]|$|[\s\"'<>()[\]{}$=:;,?!.，。；：！？（）【】「」《》、·]))"
    # 5. macOS / Linux home paths (/Users/<name>/..., /home/<name>/...)
    r"|(?P<posix>(?<![A-Za-z0-9_/\\])/(?:Users|home)/"
    r"(?=[^\\/\s\"'<>|()[\]{}$=:;,?*!，。；：！？（）【】「」《》、·]))"
)
_PATH_SEG_CHAR_RE = re.compile(
    r"[^\\/\s\"'<>|()[\]{}$=:;,?*!，。；：！？（）【】「」《》、·]+"
)
_PATH_PAREN_TAG_RE = re.compile(r"\([A-Za-z0-9_.+-]{1,24}\)")
_PATH_FILE_EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{1,5}$")
_CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_PATH_FILE_EXT_BEFORE_CJK_RE = re.compile(
    r"\.([A-Za-z][A-Za-z0-9]{1,5})(?=[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af])"
)
_ASCII_PREFIX_BEFORE_CJK_RE = re.compile(
    r"^([A-Za-z0-9._-]+)(?=[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af])"
)
_TERMINAL_FILE_EXTS = frozenset(
    {
        "pdf",
        "md",
        "txt",
        "doc",
        "docx",
        "ppt",
        "pptx",
        "xls",
        "xlsx",
        "csv",
        "json",
        "yaml",
        "yml",
        "xml",
        "html",
        "htm",
        "png",
        "jpg",
        "jpeg",
        "webp",
        "gif",
        "svg",
        "bmp",
        "apkg",
        "tex",
        "py",
        "js",
        "ts",
        "tsx",
        "jsx",
        "zip",
        "tar",
        "gz",
        "epub",
        "mp3",
        "mp4",
        "wav",
        "log",
        "ini",
        "cfg",
        "toml",
        "sql",
        "sqlite",
        "sqlite3",
        "db",
        "exe",
        "dmg",
        "pkg",
        "rtf",
        "odt",
        "ods",
        "odp",
    }
)
_COMMON_HOME_SUBDIRS = frozenset(
    {
        "desktop",
        "documents",
        "downloads",
        "appdata",
        "library",
        "pictures",
        "music",
        "videos",
        "onedrive",
        "dropbox",
        "icloud",
        "workspace",
        "projects",
        "notes",
    }
)
_PATH_PROSE_STOPWORDS = frozenset(
    {
        "and",
        "or",
        "where",
        "when",
        "then",
        "than",
        "for",
        "with",
        "from",
        "has",
        "have",
        "had",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "to",
        "in",
        "on",
        "at",
        "by",
        "as",
        "if",
        "that",
        "this",
        "these",
        "those",
        "the",
        "a",
        "an",
        "of",
        "into",
        "onto",
        "about",
        "after",
        "before",
        "while",
        "until",
        "since",
        "because",
        "therefore",
        "hence",
        "thus",
        "but",
        "not",
        "no",
        "yes",
        "so",
        "yet",
        "nor",
        "solve",
        "compute",
        "find",
        "calculate",
        "evaluate",
        "simplify",
        "prove",
        "show",
        "let",
        "given",
        "suppose",
        "assume",
        "note",
        "see",
        "check",
        "refer",
        "compare",
        "using",
        "via",
        "price",
        "cost",
        "formula",
        "equation",
        "ratio",
        "value",
        "result",
        "answer",
    }
)
_PATH_SLASH_PROSE_LEFT = frozenset(
    {
        "and",
        "or",
        "yes",
        "no",
        "true",
        "false",
        "on",
        "off",
        "if",
        "per",
        "vs",
        "min",
        "max",
        "in",
        "out",
        "read",
        "write",
    }
)
_PATH_BACKSLASH_RUN_RE = re.compile(r"\\{1,4}")
_PATH_SLASH_RUN_RE = re.compile(r"/+")


def _has_terminal_file_ext(seg: str) -> bool:
    trimmed = seg.rstrip(".")
    m = _PATH_FILE_EXT_RE.search(trimmed)
    return bool(m is not None and m.start() > 0 and trimmed[m.start() + 1 :].lower() in _TERMINAL_FILE_EXTS)


def _trim_seg_before_cjk_prose(
    text: str,
    seg_start: int,
    seg: str,
    *,
    sep: str,
    allow_mixed: bool,
    is_user_seg: bool,
) -> tuple[str, int, bool]:
    """Stop a path segment cleanly before immediately-attached CJK prose (no space)."""
    m_ext = _PATH_FILE_EXT_BEFORE_CJK_RE.search(seg)
    if m_ext is not None and m_ext.start() > 0 and m_ext.group(1).lower() in _TERMINAL_FILE_EXTS:
        return seg[: m_ext.end()], seg_start + m_ext.end(), True
    if is_user_seg:
        m_asc = _ASCII_PREFIX_BEFORE_CJK_RE.match(seg)
        if m_asc is not None:
            seg_end = seg_start + len(seg)
            if _match_path_sep(text, seg_end, sep, allow_mixed=allow_mixed) <= seg_end:
                return m_asc.group(1), seg_start + m_asc.end(), True
    return seg, seg_start + len(seg), False


def _match_path_sep(text: str, pos: int, sep: str, *, allow_mixed: bool) -> int:
    if pos >= len(text):
        return pos
    if sep == "\\":
        m = _PATH_BACKSLASH_RUN_RE.match(text, pos)
        if m is not None:
            return m.end()
        if allow_mixed and text[pos] == "/":
            return pos + 1
        return pos
    m = _PATH_SLASH_RUN_RE.match(text, pos)
    return m.end() if m is not None else pos


def _has_spaced_child_sep(text: str, pos: int, sep: str) -> bool:
    """Return True if *pos* is followed by 1-2 spaced dir/paren tokens and another *sep* + segment."""
    n = len(text)
    scan = pos
    words: list[str] = []
    for _ in range(2):
        if scan >= n or text[scan] != " ":
            break
        wm = _PATH_SEG_CHAR_RE.match(text, scan + 1)
        if wm is None:
            pm = _PATH_PAREN_TAG_RE.match(text, scan + 1)
            if pm is None:
                break
            w = pm.group(0)
            scan = pm.end()
        else:
            w = wm.group(0)
            scan = wm.end()
            if w.lower() in _PATH_PROSE_STOPWORDS:
                break
            if _has_terminal_file_ext(w):
                break
        words.append(w)
        sep_end = _match_path_sep(text, scan, sep, allow_mixed=False)
        if sep_end <= scan:
            continue
        nxt = _PATH_SEG_CHAR_RE.match(text, sep_end)
        if nxt is None:
            break
        nxt_seg = nxt.group(0)
        if len(words[-1]) <= 2 and len(nxt_seg) <= 2:
            continue
        return True
    return False


def _try_bridge_spaced_dir_segment(
    text: str,
    space_pos: int,
    tok: str,
    sep: str,
    *,
    is_user_seg: bool,
) -> tuple[str, int] | None:
    """Bridge 1-2 space-separated words inside a directory name (e.g. ``Alice Secret``)
    only when followed by the same path separator and a plausible child path entry.

    Never bridges past terminal filenames (``hw.pdf``), prose connectors, or into
    math/LaTeX divisions like ``$x/y$``, ``a/b``, or ``\\frac{1}{2}``.
    """
    if not is_user_seg and _has_terminal_file_ext(tok):
        return None
    if tok.endswith(".") and not is_user_seg and len(tok) > 4:
        return None
    n = len(text)
    scan = space_pos
    words: list[str] = []
    has_paren_word = False
    for _ in range(2):
        if scan >= n or text[scan] != " ":
            break
        wm = _PATH_SEG_CHAR_RE.match(text, scan + 1)
        if wm is None:
            pm = _PATH_PAREN_TAG_RE.match(text, scan + 1)
            if pm is None:
                break
            w = pm.group(0)
            scan = pm.end()
            has_paren_word = True
        else:
            w = wm.group(0)
            scan = wm.end()
            if _has_terminal_file_ext(w) or (
                _PATH_FILE_EXT_BEFORE_CJK_RE.search(w) is not None
                and _PATH_FILE_EXT_BEFORE_CJK_RE.search(w).group(1).lower() in _TERMINAL_FILE_EXTS  # type: ignore[union-attr]
            ):
                break
            if w.endswith(".") and not is_user_seg:
                break
        words.append(w)

        sep_end = _match_path_sep(text, scan, sep, allow_mixed=False)
        if sep_end <= scan:
            continue
        after_m = _PATH_SEG_CHAR_RE.match(text, sep_end)
        if after_m is None:
            break
        after_raw = after_m.group(0)
        after_seg, after_end, after_cjk_ext = _trim_seg_before_cjk_prose(
            text,
            after_m.start(),
            after_raw,
            sep=sep,
            allow_mixed=False,
            is_user_seg=False,
        )
        has_further_sep = (not after_cjk_ext) and (
            _match_path_sep(text, after_end, sep, allow_mixed=False) > after_end
            or _has_spaced_child_sep(text, after_end, sep)
        )
        after_has_ext = after_cjk_ext or bool(_PATH_FILE_EXT_RE.search(after_seg.rstrip(".")))

        low_words = [x.lower() for x in words]
        is_docs_and_settings = tok.lower() == "documents" and low_words == ["and", "settings"]
        if not is_docs_and_settings and any(lw in _PATH_PROSE_STOPWORDS for lw in low_words):
            continue

        if (tok.endswith(".") or has_paren_word) and not (has_further_sep or after_has_ext):
            continue

        if not has_further_sep and not after_has_ext:
            last_w = words[-1]
            if last_w.lower() in _PATH_SLASH_PROSE_LEFT:
                continue
            if after_seg.isdigit():
                continue
            if len(last_w) <= 2 and len(after_seg) <= 2:
                continue
            if sep == "\\" and len(last_w) == 1 and last_w.isalpha() and last_w.islower():
                continue
            if not is_docs_and_settings and any(
                w.isascii() and w.islower() for w in words
            ):
                continue
            if not is_user_seg:
                if sep == "/" or not after_seg[0].isupper():
                    continue
                if not (tok[0].isupper() or _CJK_CHAR_RE.search(tok)):
                    continue
            else:
                if after_seg.lower() not in _COMMON_HOME_SUBDIRS and not (
                    tok[0].isupper()
                    and all(w[0].isupper() for w in words)
                    and after_seg[0].isupper()
                ):
                    continue

        return f"{tok} {' '.join(words)}", sep_end
    return None


def _consume_trailing_sep(text: str, pos: int, sep_end: int, sep: str) -> int:
    """Consume trailing path separator while preserving an odd backslash escaping ``\"`` in JSON."""
    if sep == "\\" and sep_end < len(text) and text[sep_end] == '"':
        bs_count = sep_end - pos
        if bs_count % 2 == 1:
            return sep_end - 1
    return sep_end


def _format_scrubbed_host_path(raw: str) -> str:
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


def _scrub_host_paths(text: str) -> str:
    """Scrub local host filesystem paths in O(n) time without eating adjacent prose or math."""
    n = len(text)
    cursor = 0
    out: list[str] = []
    while cursor < n:
        m = _HOST_PATH_ROOT_RE.search(text, cursor)
        if m is None:
            out.append(text[cursor:])
            break
        out.append(text[cursor : m.start()])

        root_text = m.group(0)
        if m.group("unc") is not None:
            sep = "\\"
            allow_mixed_contig = False
        elif m.group("win") is not None:
            sep = "\\" if "\\" in (m.group("win_sep") or "") else "/"
            allow_mixed_contig = True
        elif m.group("file") is not None:
            fsep = m.group("file_sep") or m.group("file_sep2") or "/"
            sep = "\\" if fsep == "\\" else "/"
            allow_mixed_contig = False
        else:
            sep = "/"
            allow_mixed_contig = False

        root_parts = [p for p in re.split(r"[\\/]+", root_text.rstrip("/\\")) if p]
        prev_seg_low = root_parts[-1].lower() if root_parts else ""
        pos = m.end()
        expect_seg = root_text.endswith(("/", "\\"))

        if not expect_seg:
            sep_end = _match_path_sep(text, pos, sep, allow_mixed=allow_mixed_contig)
            if sep_end > pos:
                next_seg = _PATH_SEG_CHAR_RE.match(text, sep_end)
                if next_seg is not None:
                    pos = sep_end
                    expect_seg = True
                else:
                    pos = _consume_trailing_sep(text, pos, sep_end, sep)

        while expect_seg and pos < n:
            seg_m = _PATH_SEG_CHAR_RE.match(text, pos)
            if seg_m is None:
                break
            is_user_seg = prev_seg_low in {"users", "home", "documents and settings"}
            tok, pos, stop_now = _trim_seg_before_cjk_prose(
                text,
                seg_m.start(),
                seg_m.group(0),
                sep=sep,
                allow_mixed=allow_mixed_contig,
                is_user_seg=is_user_seg,
            )
            if stop_now:
                break
            if not is_user_seg and _has_terminal_file_ext(tok):
                break

            sep_end = _match_path_sep(text, pos, sep, allow_mixed=allow_mixed_contig)
            if sep_end > pos:
                prev_seg_low = tok.lower()
                next_seg = _PATH_SEG_CHAR_RE.match(text, sep_end)
                if next_seg is not None:
                    pos = sep_end
                    continue
                pos = _consume_trailing_sep(text, pos, sep_end, sep)
                break

            if pos < n and text[pos] == " ":
                bridged = _try_bridge_spaced_dir_segment(
                    text,
                    pos,
                    tok,
                    sep,
                    is_user_seg=is_user_seg,
                )
                if bridged is not None:
                    full_seg, next_pos = bridged
                    prev_seg_low = full_seg.lower()
                    pos = next_pos
                    continue
            break

        out.append(_format_scrubbed_host_path(text[m.start() : pos]))
        cursor = pos
    return "".join(out)


_REDACTION_MARKER_RE = re.compile(
    r"\[(?:redacted(?:-[a-z]+)?|local-url|local-path)\]",
    re.IGNORECASE,
)
_GENERIC_ACCOUNT_STOPWORDS = frozenset(
    {
        "local",
        "local-admin",
        "local_admin",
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


def extract_active_user_privacy_identifiers() -> tuple[str, ...]:
    """Collect non-generic account identifiers from the active request CurrentUser, if any."""
    try:
        from deeptutor.multi_user.context import get_current_user_or_none

        user = get_current_user_or_none()
    except Exception:
        return ()
    if user is None:
        return ()
    found: list[str] = []
    seen: set[str] = set()
    for attr in ("username", "id", "email"):
        raw = getattr(user, attr, None)
        if not isinstance(raw, str):
            continue
        val = raw.strip()
        low = val.lower()
        if len(val) < 4 or low in _GENERIC_ACCOUNT_STOPWORDS:
            continue
        if low not in seen:
            seen.add(low)
            found.append(val)
    return tuple(found)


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
    text = _scrub_host_paths(text)

    # 5. Caller-supplied explicit account identifiers (e.g. row's owner_id/username),
    # applied longest-first outside existing redaction markers and never inside LaTeX macros.
    ordered_idents: list[str] = []
    seen_idents: set[str] = set()
    for ident in extra_redactions:
        token = str(ident or "").strip()
        low = token.lower()
        if len(token) < 4 or low in _GENERIC_ACCOUNT_STOPWORDS or low in seen_idents:
            continue
        seen_idents.add(low)
        ordered_idents.append(token)
    ordered_idents.sort(key=lambda s: (-len(s), s.lower()))

    for token in ordered_idents:
        # Pure ASCII-alpha tokens must never match LaTeX control sequences like \frac or \sqrt.
        lb = r"(?<![A-Za-z0-9_\\])" if (token.isascii() and token.isalpha()) else r"(?<![A-Za-z0-9_])"
        pattern = re.compile(rf"{lb}{re.escape(token)}(?![A-Za-z0-9_])", re.IGNORECASE)
        out_chunks: list[str] = []
        last_idx = 0
        for marker_m in _REDACTION_MARKER_RE.finditer(text):
            out_chunks.append(pattern.sub("[redacted-account]", text[last_idx : marker_m.start()]))
            out_chunks.append(marker_m.group(0))
            last_idx = marker_m.end()
        out_chunks.append(pattern.sub("[redacted-account]", text[last_idx:]))
        text = "".join(out_chunks)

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
    extra_ids = tuple(
        dict.fromkeys(
            (*extract_active_user_privacy_identifiers(), *extract_row_privacy_identifiers(item))
        )
    )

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
    scrubbed = scrub_export_privacy(
        title or "",
        extra_redactions=extract_active_user_privacy_identifiers(),
    )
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
    scrubbed = _REDACTION_MARKER_RE.sub(
        " ",
        scrub_export_privacy(
            title or "",
            extra_redactions=extract_active_user_privacy_identifiers(),
        ),
    )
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
    scrubbed = scrub_export_privacy(
        text,
        extra_redactions=extract_active_user_privacy_identifiers(),
    )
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
    for ident in extract_active_user_privacy_identifiers():
        low = ident.lower()
        if low not in seen_ids:
            seen_ids.add(low)
            batch_redactions.append(ident)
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
