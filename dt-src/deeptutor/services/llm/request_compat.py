"""Provider-error classifiers used by retry and graceful-degradation paths."""

from __future__ import annotations

import asyncio
import inspect
import re

import httpx

from .error_mapping import http_status, rejection_body
from .exceptions import LLMProviderTransportError, LLMTimeoutError


def _exception_chain(exc: Exception):
    """Yield an exception and its wrapped causes without looping forever."""
    pending = [exc]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        nested = getattr(current, "exceptions", ())
        if isinstance(nested, tuple):
            pending.extend(item for item in nested if isinstance(item, Exception))
        cause = current.__cause__ or current.__context__
        if isinstance(cause, Exception):
            pending.append(cause)


_MAX_LOGGED_ERROR_CHARS = 2000


def logged_error_text(exc: Exception) -> str:
    """``error_text`` bounded for a log line.

    The compat predicates only scan this text, but a log line is different:
    ``data/user/logs/deeptutor.jsonl`` is what a user is asked to attach to a
    bug report, and some providers echo the rejected request back — the tool
    schemas, occasionally the messages themselves. The parameter a provider
    objects to is always near the front, so cap it rather than ship an
    unbounded copy of the request into a file destined for a public issue.
    """
    text = error_text(exc)
    if len(text) <= _MAX_LOGGED_ERROR_CHARS:
        return text
    dropped = len(text) - _MAX_LOGGED_ERROR_CHARS
    return f"{text[:_MAX_LOGGED_ERROR_CHARS]}… (+{dropped} chars)"


def error_text(exc: Exception) -> str:
    """Return the best available lowercase provider error body."""
    body = rejection_body(exc) or getattr(exc, "message", None) or str(exc)
    return str(body).lower()


def _request_was_rejected(exc: Exception, statuses: tuple[int, ...] = (400, 422)) -> bool:
    """A compatibility rewrite needs a refusal before the first stream frame."""
    for error in _exception_chain(exc):
        status = http_status(error)
        if ((status is not None and status not in statuses)
                or getattr(error, "partial_response", False)
                or getattr(error, "stream_opened", False)):
            return False
    return True


def is_stream_options_unsupported(exc: Exception) -> bool:
    """Whether a provider rejected OpenAI's ``stream_options`` parameter."""
    if not _request_was_rejected(exc):
        return False
    text = error_text(exc)
    return any(
        marker in text
        for marker in (
            "stream_options",
            "stream options",
            "unknown parameter",
            "unrecognized request argument",
            "unsupported parameter",
            "extra inputs are not permitted",
            "unexpected keyword",
        )
    )


def is_response_format_unsupported(
    exc: Exception, *, mode: str | None = None, ollama: bool = False
) -> bool:
    """Only downgrade the rejected wire field/value, never invalid schema content."""
    if not _request_was_rejected(exc):
        return False
    text = re.sub(r"""["'\x60]""", "", error_text(exc))
    text = " ".join(text.split())
    if re.search(
        r"\b(?:401|403|429|unauthorized|forbidden|authentication|permission denied|"
        r"invalid (?:api[ _-]?)?key|rate[ _-]?limit(?:ed)?|quota|insufficient_quota|"
        r"image(?:s|_url)?|vision|multimodal|context[ _-]?(?:length|window)(?:_exceeded)?|"
        r"max(?:imum)?[ _-]?tokens?|too many tokens|input too long)\b|"
        r"\b(?:invalid schema|invalid json[ _]schema|schema validation|"
        r"additionalproperties|unsupported (?:schema )?keyword|schema\.properties)\b",
        text,
    ):
        return False

    # Ollama native uses "format" rather than "response_format". Its short
    # rejection has no field path. Keep that exception local to this dialect.
    if ollama:
        if mode in ("ollama_format_schema", "json_schema") and re.fullmatch(
            r"(?:\{error:\s*)?invalid format schema[.}]?", text
        ):
            return True
        if re.search(r"\b(?:json format (?:is )?(?:unsupported|not supported)|"
                     r"(?:unknown|unsupported) (?:parameter: )?format)\b", text):
            return True

    if mode == "llama_cpp_gbnf":
        target = r"(?:grammar|gbnf)"
    else:
        # LM Studio lists json_schema as an *allowed* alternative. It
        # rejects json_object, so never mark json_schema as unavailable.
        if re.search(r"\bresponse[ _]format\.type must be json_schema or text\b", text):
            return mode in (None, "json_object")
        if "specified for response_format.type is not valid" in text:
            return True
        value = {
            "json_schema": "json_schema", "ollama_format_schema": "json_schema",
            "json_object": "json_object",
        }.get(mode, r"json_(?:schema|object)")
        target = rf"(?:response[ _]format(?:\.type)?|{value})"
    # Keep the rejection and its subject adjacent. A request dump can name
    # every mode even when the only rejected parameter was temperature.
    subject = rf"\b{target}\b(?!\.\w)"
    return bool(re.search(
        rf"{subject} (?:parameter |mode |value )?(?:is |are )?(?:not supported|unsupported|not available)\b|"
        rf"\b(?:unsupported|unknown|unrecognized|unexpected) "
        rf"(?:(?:parameter|field|argument|keyword argument|request argument|value)[: ]+)?{subject}|"
        rf"\b(?:does not support|doesnt support|cannot use) (?:the )?{subject}|"
        rf"\bresponse[ _]format(?:\.type)? is not valid\b",
        text,
    ))


async def close_rejected_response(exc: Exception) -> None:
    """Release the first HTTP response before making a compatibility retry."""
    response = getattr(exc, "response", None)
    if response is None or getattr(response, "is_closed", False) is True:
        return
    close = getattr(response, "aclose", None) or getattr(response, "close", None)
    if callable(close):
        result = close()
        if inspect.isawaitable(result):
            await asyncio.wait_for(result, timeout=5)


def is_forced_tool_choice_unsupported(exc: Exception) -> bool:
    """Whether a provider rejected *naming* the tool it must call.

    Distinct from :func:`is_tool_schema_unsupported`: the provider is happy to
    receive tools, it just will not be told which one to use. DeepSeek V4 with
    thinking enabled answers ``"Thinking mode does not support this
    tool_choice"`` — so Ask Questions, whose whole first round is a forced
    ``ask_user``, failed the turn outright. Downgrading to ``"required"``
    keeps "you must call a tool" and lets the loop's own fallback wrap the
    model's question into a local card if it still writes prose.

    A malformed choice is deliberately not matched: a shape the endpoint
    cannot deserialize is a bug on our side to fix, not a capability to
    degrade around.
    """
    if not _request_was_rejected(exc):
        return False
    text = error_text(exc)
    if "tool_choice" not in text and "tool choice" not in text:
        return False
    if "missing field" in text or "failed to deserialize" in text:
        return False
    return any(
        marker in text
        for marker in (
            "does not support",
            "not supported",
            "unsupported",
            "not allowed",
            "cannot be used",
        )
    )


def is_tool_schema_unsupported(exc: Exception) -> bool:
    """Whether a provider rejected native tool/function-calling schemas.

    Deliberately avoids matching the bare substring ``\"tool\"``. Any 400 that
    merely mentions tools — or echoes the outbound request body — used to trip
    the chat loop's silent strip-and-retry path and leave the model answering
    in prose with no tools (#708). Keep markers tied to schema/parameter
    rejections; ``logged_error_text`` already captures unknowns for follow-up.
    """
    if not _request_was_rejected(exc, (400, 404, 422)):
        return False
    text = error_text(exc)
    rejected_schema = any(
        marker in text
        for marker in (
            "function_declaration",
            "function declaration",
            "function_declarations",
            "tool_choice",
            "parameters.properties",
            "unsupported parameter: tools",
            "unknown parameter: tools",
            "unknown parameter 'tools'",
            'unknown parameter "tools"',
            "unexpected keyword argument 'tools'",
            "tools is not supported",
            "tools are not supported",
            "does not support tools",
            "does not support function calling",
            "function calling is not supported",
            "tool use is not supported",
            "tool calling is not supported",
        )
    )
    if rejected_schema:
        return True
    not_found = "404_not_found" in text or "404 not_found" in text
    return not_found and any(
        marker in text
        for marker in (
            "tool schema",
            "function schema",
            "function declaration",
            "function_declaration",
            "function calling",
            "tool calling",
            "tool_choice",
        )
    )


def is_image_input_unsupported(exc: Exception) -> bool:
    """Whether a provider or model rejected multimodal message content."""
    if not _request_was_rejected(exc, (400, 415, 422)):
        return False
    text = error_text(exc)
    # GLM's dotted-path validation only indicates unsupported image content
    # when the message content type explicitly permits text and nothing else.
    text_only_content = re.search(
        r"messages(?:\[\d+\])?\.content(?:\[\d+\])?\.type"
        r"[^\n]*取值范围\s*[:：]?\s*\[\s*['\"]text['\"]\s*\]",
        text,
    )
    return bool(text_only_content) or any(
        marker in text
        for marker in (
            "image",
            "vision",
            "multimodal",
            "image_url",
            "content type",
            "must be a string",
            "expected a string",
            "expected string",
            "invalid type for 'messages",
        )
    )


def is_transient_transport_error(exc: Exception) -> bool:
    """Return whether retrying can recover a provider transport failure.

    Authentication, rate-limit, HTTP-status and response-shape errors are
    intentionally excluded. OpenAI-compatible clients wrap httpx/httpcore
    failures, so the complete exception chain is inspected.
    """
    chain = list(_exception_chain(exc))
    if any(
        getattr(error, "retryable", None) is False
        or getattr(error, "partial_response", False)
        or getattr(error, "stream_opened", False)
        or (http_status(error) is not None and not isinstance(error, LLMTimeoutError))
        for error in chain
    ):
        return False
    for current in chain:
        if isinstance(
            current,
            (
                httpx.TransportError,
                LLMProviderTransportError,
                LLMTimeoutError,
                TimeoutError,
                ConnectionError,
            ),
        ):
            return True
        error_type = type(current)
        module = error_type.__module__
        name = error_type.__name__
        if module.startswith("openai") and name in {
            "APIConnectionError",
            "APITimeoutError",
        }:
            return True
        if module.startswith("httpcore") and name in {
            "ConnectError",
            "ConnectTimeout",
            "ReadError",
            "ReadTimeout",
            "RemoteProtocolError",
            "WriteError",
            "WriteTimeout",
        }:
            return True
    return False


__all__ = [
    "error_text",
    "is_image_input_unsupported",
    "is_response_format_unsupported",
    "is_stream_options_unsupported",
    "is_transient_transport_error",
    "is_forced_tool_choice_unsupported",
    "is_tool_schema_unsupported",
]
