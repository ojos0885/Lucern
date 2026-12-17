"""Quoted passages attached to a chat message.

The composer's "add to composer" and "quote reply" actions send a passage the
learner selected as an ordinary attachment of ``type == "quote"`` (UTF-8
Markdown in ``base64``). It is text the learner is pointing at, not a document
they uploaded: the turn reads it straight back and puts it in front of the
question, instead of sending it through document extraction.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
import re
from typing import Any

QUOTE_ATTACHMENT_TYPE = "quote"
# Same bound as the browser's; a longer selection is clipped, never refused.
QUOTE_MAX_CHARS = 12_000

_QUOTE_REPLY_FILENAME_RE = re.compile(
    r"^quote-reply-(?:(?P<role>assistant|user)-)?(?P<msg_id>[A-Za-z0-9._:-]+)\.(?:md|txt)$"
)


class QuotedText(str):
    """A plain string quote that also carries optional reply-provenance metadata."""

    source_message_id: str | None
    source_role: str | None
    filename: str | None

    def __new__(
        cls,
        text: str,
        *,
        source_message_id: str | None = None,
        source_role: str | None = None,
        filename: str | None = None,
    ) -> QuotedText:
        obj = super().__new__(cls, text)
        obj.source_message_id = source_message_id
        obj.source_role = source_role
        obj.filename = filename
        return obj


@dataclass(frozen=True)
class StructuredQuote:
    """A decoded quoted passage with optional source-message provenance."""

    text: str
    source_message_id: str | None = None
    source_role: str | None = None
    filename: str | None = None

    def to_meta_dict(self) -> dict[str, str]:
        meta: dict[str, str] = {}
        if self.source_message_id:
            meta["source_message_id"] = self.source_message_id
        if self.source_role:
            meta["source_role"] = self.source_role
        return meta


def is_quote(record: dict) -> bool:
    return str(record.get("type") or "") == QUOTE_ATTACHMENT_TYPE


def _extract_quote_provenance(record: dict[str, Any]) -> tuple[str | None, str | None]:
    raw_meta = record.get("quote_meta") if isinstance(record.get("quote_meta"), dict) else {}
    source_message_id = (
        str(record.get("source_message_id") or raw_meta.get("source_message_id") or "").strip()
        or None
    )
    source_role = (
        str(record.get("source_role") or raw_meta.get("source_role") or "").strip().lower()
        or None
    )
    filename = str(record.get("filename") or "").strip()
    if filename:
        match = _QUOTE_REPLY_FILENAME_RE.match(filename)
        if match:
            if not source_message_id:
                source_message_id = match.group("msg_id")
            if not source_role:
                source_role = match.group("role") or "assistant"
    if source_role not in {"assistant", "user"}:
        source_role = None
    return source_message_id, source_role


def read_structured_quotes(records: list[dict]) -> list[StructuredQuote]:
    """Decode every quote record in place and return structured quotes in order.

    Each record keeps its bytes for the attachment store and gains
    ``extracted_text`` — what the transcript shows once ``base64`` is pruned —
    plus optional ``quote_meta`` when replying to a historical message.
    """
    quotes: list[StructuredQuote] = []
    for record in records:
        if not is_quote(record):
            continue
        text = str(record.get("extracted_text") or "")
        if not text:
            try:
                text = base64.b64decode(record.get("base64") or "", validate=False).decode(
                    "utf-8", errors="replace"
                )
            except (binascii.Error, ValueError):
                text = ""
        text = text.strip()[:QUOTE_MAX_CHARS]
        source_message_id, source_role = _extract_quote_provenance(record)
        record["extracted_text"] = text
        record["extracted_chars"] = len(text)
        quote = StructuredQuote(
            text=text,
            source_message_id=source_message_id,
            source_role=source_role,
            filename=str(record.get("filename") or "") or None,
        )
        meta = quote.to_meta_dict()
        if meta:
            record["quote_meta"] = meta
        if text:
            quotes.append(quote)
    return quotes


def read_quotes(records: list[dict]) -> list[str]:
    """Decode every quote record in place and return their texts in order.

    Returns :class:`QuotedText` instances (``str`` subclasses) so callers that
    treat quotes as plain strings remain unchanged while :func:`quote_block` and
    :func:`with_quotes` preserve reply provenance in live chat turns.
    """
    return [
        QuotedText(
            quote.text,
            source_message_id=quote.source_message_id,
            source_role=quote.source_role,
            filename=quote.filename,
        )
        for quote in read_structured_quotes(records)
    ]


def quote_block(quotes: list[str]) -> str:
    """The passages as the model reads them, ahead of the learner's words."""
    if not quotes:
        return ""
    blocks: list[str] = []
    for q in quotes:
        source_message_id = getattr(q, "source_message_id", None)
        source_role = getattr(q, "source_role", None)
        header = ""
        if source_message_id:
            role_label = source_role or "assistant"
            header = f"[Reply to {role_label} message: {source_message_id}]\n"
        body = "\n".join(f"> {line}" if line else ">" for line in q.splitlines())
        blocks.append(f"{header}{body}")
    return (
        "[Quoted Passages — selected by the learner; the message below is about them]\n"
        + "\n\n".join(blocks)
    )


def structured_quote_block(quotes: list[StructuredQuote]) -> str:
    """Render structured quotes with optional message-reply provenance."""
    if not quotes:
        return ""
    rendered: list[str] = []
    for quote in quotes:
        header = ""
        if quote.source_message_id:
            role_label = quote.source_role or "assistant"
            header = f"[Reply to {role_label} message: {quote.source_message_id}]\n"
        body = "\n".join(f"> {line}" if line else ">" for line in quote.text.splitlines())
        rendered.append(f"{header}{body}")
    return (
        "[Quoted Passages — selected by the learner; the message below is about them]\n"
        + "\n\n".join(rendered)
    )


def with_quotes(user_message: str, quotes: list[str]) -> str:
    block = quote_block(quotes)
    return f"{block}\n\n{user_message}" if block else user_message


__all__ = [
    "QUOTE_ATTACHMENT_TYPE",
    "QuotedText",
    "StructuredQuote",
    "is_quote",
    "quote_block",
    "read_quotes",
    "read_structured_quotes",
    "structured_quote_block",
    "with_quotes",
]
