"""Redact credentials at logging and diagnostics boundaries without opening the vault."""

from __future__ import annotations

import logging
import re
import sys
import threading
import traceback

from deeptutor.utils.secrets_vault import LIVE_SECRETS

MARKER = "[REDACTED]"
_SECRET_KEYS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "api-key",
        "x-goog-api-key",
        "x-deeptutor-instance",
        "cookie",
        "set-cookie",
        "dt_lan_token",
        "api_key",
        "api_token",
        "reranker_api_key",
        "webhook_url",
        "password",
        "client_secret",
        "auth_secret",
        "send_key",
        "kek_b64",
        "access_token",
        "passphrase",
    }
)
_NAMES = "|".join(re.escape(s) for s in sorted(_SECRET_KEYS, key=len, reverse=True))
_PEM = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----.*?(?:-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----|\Z)",
    re.S,
)
_TOKENS = re.compile(
    r"(?:dt_(?:clip|lan)_[\w-]{12,}|(?:dc|lxp)_[\w-]{16,}"
    r"|lucern-vault:v\d+:[0-9a-f]{8}:[a-zA-Z0-9+/=_-]{16,}"
    r"|lucern-dpapi:v\d+:[a-zA-Z0-9+/=_-]{16,}|enc:(?:dpapi|local):v\d+:[a-zA-Z0-9+/=_-]{16,}"
    r"|sk-(?:proj-|ant-(?:api\d{2}-)?|or-v1-)?[A-Za-z0-9_-]{16,}"
    r"|AIza[A-Za-z0-9_-]{35}|gsk_[\w-]{20,}|hf_[A-Za-z0-9]{20,}|gh[pousrh]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{22,}|tvly-[\w-]{16,}|AKIA[0-9A-Z]{16}"
    r"|\b[0-9a-f]{32}\.[A-Za-z0-9]{12,32}\b|\bSCT[A-Za-z0-9]{16,}\b"
    r"|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}\b)",
    re.ASCII,
)
_WEBHOOK = re.compile(
    r"https?://(?:api\.day\.app/|(?:open\.)?(?:feishu\.cn|larksuite\.com)/open-apis/bot/v2/hook/"
    r"|qyapi\.weixin\.qq\.com/cgi-bin/webhook/|sctapi\.ftqq\.com/|oapi\.dingtalk\.com/robot/"
    r"|hooks\.slack\.com/services/|(?:canary\.|ptb\.)?discord(?:app)?\.com/api(?:/v\d+)?/webhooks/)"
    r"""[^\s<>'",)}]*""",
    re.I,
)
_USERINFO = re.compile(r"(\b[A-Za-z][\w+.-]*://)[^/@\s]+@", re.ASCII)
_QUERY = re.compile(
    r"""([?&](?:api[_-]?key|api[_-]?token|token|access[_-]?token|id[_-]?token|refresh[_-]?token|key|secret|password|passwd|pwd|sig|sign|ticket|code|samlresponse|samlrequest|auth|st|session[_-]?id|sessdata|bili_jct|bduss|x-amz-signature|x-amz-credential|x-amz-security-token)=)[^&#\s<>'"]+""",
    re.I,
)
_HEADER = re.compile(
    r"^([ \t]*(?:authorization|proxy-authorization|cookie|set-cookie|x-api-key|api-key|x-goog-api-key|x-deeptutor-instance)[ \t]*:[ \t]*)[^\r\n]+",
    re.I | re.M,
)
_KV_PREFIX = rf"""(?<![\w-])((?:["']?(?:{_NAMES})["']?)[ \t]*[:=][ \t]*)"""
_CONTAINERS = re.compile(_KV_PREFIX + r"(?=[{\[])", re.I)
_KV = re.compile(
    rf"""(?<![\w-])((?:["']?(?:{_NAMES})["']?)[ \t]*[:=][ \t]*)"""
    r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:Bearer|Basic)[ \t]+[^\s,;&}\]"']+|\[REDACTED\]|[^\s,;&}\]"']+)""",
    re.I,
)
_PLACEHOLDERS = {"***", "***REDACTED***", "no-key", "sk-no-key-required", MARKER}


def _kv_replacement(match):
    old = match.group(0)[len(match[1]) :]
    if old.strip("'\"") in _PLACEHOLDERS:
        return match[0]
    quote = old[0] if old[0] in "\"'" else ""
    return match[1] + quote + MARKER + quote


def _redact_containers(text):
    """Skip balanced JSON/Python container values without exposing array items in log reprs."""
    pieces = []
    pos = 0
    while match := _CONTAINERS.search(text, pos):
        pieces.append(text[pos : match.end()])
        pos = match.end()
        if text.startswith(MARKER, pos):
            pieces.append(MARKER)
            pos += len(MARKER)
            continue
        depth, quote, escaped = 0, "", False
        for ch in text[pos:]:
            pos += 1
            if quote:
                if escaped:
                    escaped = False
                elif ch == chr(92):
                    escaped = True
                elif ch == quote:
                    quote = ""
            elif ch in ("'", '"'):
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
                if depth == 0:
                    break
        pieces.append(MARKER)
    if not pieces:
        return text
    pieces.append(text[pos:])
    return "".join(pieces)


def redact_text(text: str) -> str:
    text = LIVE_SECRETS.redact(str(text), MARKER)
    text = _PEM.sub(MARKER, text)
    text = _WEBHOOK.sub(MARKER, text)
    text = _USERINFO.sub(lambda m: m[1] + MARKER + "@", text)
    text = _TOKENS.sub(lambda m: m[0] if m[0] == "sk-no-key-required" else MARKER, text)
    text = _QUERY.sub(lambda m: m[1] + MARKER, text)
    text = _redact_containers(text)
    text = _HEADER.sub(lambda m: m[1] + MARKER, text)
    return _KV.sub(_kv_replacement, text)


def contains_secret(text: str) -> bool:
    return redact_text(text) != text


def redact_value(value):
    if isinstance(value, dict):
        return {
            redact_text(str(k)): (
                MARKER if str(k).lower() in _SECRET_KEYS and v else redact_value(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [redact_value(v) for v in value]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return redact_text(str(value))


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and record.args:
            try:
                formatted = record.getMessage()
            except Exception:
                formatted = "[unformattable log message]"
            redacted_msg = redact_text(str(record.msg))
            redacted_args = tuple(redact_value(a) for a in record.args)
            try:
                formatted_after = str(redacted_msg) % redacted_args
            except Exception:
                record.msg, record.args = redact_text(formatted), ()
            else:
                if contains_secret(formatted_after):
                    record.msg, record.args = redact_text(formatted), ()
                else:
                    record.msg, record.args = redacted_msg, redacted_args
        else:
            try:
                text = record.getMessage()
            except Exception:
                text = "[unformattable log message]"
            record.msg, record.args = redact_text(text), ()
        record.name = redact_text(record.name)
        if record.exc_text or record.exc_info:
            details = record.exc_text or logging.Formatter().formatException(record.exc_info)
            record.exc_text = redact_text(details)
            record.exc_info = None
        if record.stack_info:
            record.stack_info = redact_text(record.stack_info)
        if hasattr(record, "log_context"):
            record.log_context = redact_value(record.log_context)
        return True


def install_exception_hooks():
    def report(exc_type, value, tb):
        stream = sys.stderr
        if stream is not None:
            stream.write(redact_text("".join(traceback.format_exception(exc_type, value, tb))))

    sys.excepthook = report
    threading.excepthook = lambda args: report(args.exc_type, args.exc_value, args.exc_traceback)
    sys.unraisablehook = lambda args: report(args.exc_type, args.exc_value, args.exc_traceback)
