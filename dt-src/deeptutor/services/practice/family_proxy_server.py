"""On-demand isolated LAN HTTP listener and LLM proxy for ``family_proxy`` tokens.

Security properties:
- Default OFF: zero LAN listener until a ``family_proxy`` pairing session or
  ``lan_proxy`` setup shortcode is created.
- Binds ``0.0.0.0:0`` on an ephemeral port in a dedicated background event loop
  so FastAPI's loopback-only host (``127.0.0.1``) never opens to the LAN.
- Exposes ONLY:
  - ``POST /api/lan-pairing/claim`` (strictly ``scope == "family_proxy"`` sessions)
  - ``GET /api/family-proxy/v1/models``
  - ``GET /api/family-proxy/v1/quota``
  - ``POST /api/family-proxy/v1/chat/completions``
- Rejects all host-admin, workspace, reading, KB, and ``companion`` routes with 403/404.
- Strips ``dt_lan_`` credentials and never leaks parent API keys or upstream base URLs.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from concurrent.futures import Future
from contextlib import aclosing
import json
import logging
import re
import threading
import time
from typing import Any
from uuid import uuid4

from deeptutor.logging.redaction import redact_text as redact_log_text
from deeptutor.services.lan_pairing import (
    DEVICE_TOKEN_PREFIX,
    LanCompanionDevice,
    PairingRateLimitedError,
    PairingScopeError,
    claim_pairing_session,
    consume_family_proxy_quota,
    get_family_proxy_quota,
    has_active_family_proxy_work,
    record_family_proxy_tokens,
    verify_lan_token,
)
from deeptutor.utils.secrets_vault import LIVE_SECRETS

logger = logging.getLogger(__name__)

MAX_PROXY_BODY_BYTES = 2 * 1024 * 1024
_WATCHDOG_INTERVAL_SECONDS = 30.0
_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)

_SERVER_LOCK = threading.Lock()
_LOOP: asyncio.AbstractEventLoop | None = None
_THREAD: threading.Thread | None = None
_SERVER: asyncio.AbstractServer | None = None
_BOUND_PORT: int | None = None
_WATCHDOG_TASK: asyncio.Task[None] | None = None


class FamilyProxyError(Exception):
    """Base error for family proxy execution."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class FamilyProxyModelForbiddenError(FamilyProxyError):
    def __init__(self, detail: str = "Model is not permitted by this family proxy policy") -> None:
        super().__init__(403, detail)


class FamilyProxyQuotaExceededError(FamilyProxyError):
    def __init__(self, detail: str = "Daily family proxy request or token quota exceeded") -> None:
        super().__init__(429, detail)


class FamilyProxyUpstreamError(FamilyProxyError):
    def __init__(self, detail: str = "Parent LLM channel is unavailable") -> None:
        super().__init__(502, detail)


def sanitize_proxy_error(exc: BaseException | str) -> str:
    """Strip any parent API key, dt_lan_ token, or upstream base_url from error details."""
    text = LIVE_SECRETS.redact(str(exc), "[REDACTED]")
    text = redact_log_text(text)
    text = _URL_RE.sub("[REDACTED_URL]", text)
    return text[:240] or "Upstream request failed"


def _estimate_tokens(text: str) -> int:
    clean = str(text or "")
    if not clean:
        return 0
    return max(1, (len(clean) + 3) // 4)


def _messages_text_size(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for chunk in content:
                if isinstance(chunk, dict) and isinstance(chunk.get("text"), str):
                    parts.append(chunk["text"])
    return "\n".join(parts)


def _normalize_chat_messages(raw_messages: Any) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(raw_messages, list) or not raw_messages:
        raise FamilyProxyError(422, "messages must be a non-empty list")
    system_prompt = "You are a helpful assistant."
    cleaned: list[dict[str, Any]] = []
    for item in raw_messages:
        if not isinstance(item, dict):
            raise FamilyProxyError(422, "Each message must be an object")
        role = str(item.get("role") or "").strip().lower()
        if role not in {"system", "user", "assistant", "tool"}:
            raise FamilyProxyError(422, "Unsupported message role")
        content = item.get("content")
        if not isinstance(content, (str, list)):
            raise FamilyProxyError(422, "Message content must be a string or content list")
        if (
            role == "system"
            and isinstance(content, str)
            and system_prompt == "You are a helpful assistant."
        ):
            system_prompt = content
        cleaned.append({"role": role, "content": content})
    return system_prompt, cleaned


def _resolve_parent_llm_kwargs() -> dict[str, Any]:
    from deeptutor.services.llm.config import get_llm_config

    try:
        cfg = get_llm_config()
    except Exception as exc:
        raise FamilyProxyError(
            503, f"Parent LLM channel is not configured: {sanitize_proxy_error(exc)}"
        ) from exc

    api_key = cfg.get_api_key() if hasattr(cfg, "get_api_key") else getattr(cfg, "api_key", "")
    if not api_key and not getattr(cfg, "base_url", None):
        raise FamilyProxyError(503, "Parent LLM channel is not configured")

    return {
        "api_key": api_key,
        "base_url": getattr(cfg, "base_url", None),
        "api_version": getattr(cfg, "api_version", None),
        "binding": getattr(cfg, "binding", "openai"),
        "extra_headers": getattr(cfg, "extra_headers", None),
        "llm_network": getattr(cfg, "llm_network", None),
        "default_model": getattr(cfg, "model", ""),
    }


def _check_model_and_consume_quota(
    device: LanCompanionDevice,
    requested_model: str,
) -> str:
    model = str(requested_model or "").strip()
    allowed = tuple(device.allowed_models or ())
    if not model or (allowed and model not in allowed):
        raise FamilyProxyModelForbiddenError(
            f"Model '{model or '<empty>'}' is not permitted for this family proxy device"
        )
    if not allowed:
        raise FamilyProxyModelForbiddenError("No models are permitted for this family proxy device")
    ok, _snapshot = consume_family_proxy_quota(device.device_id, reqs=1, tokens=0)
    if not ok:
        raise FamilyProxyQuotaExceededError()
    return model


async def invoke_parent_chat_completion(
    *,
    model: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    from deeptutor.services.llm import factory

    parent = _resolve_parent_llm_kwargs()
    call_kwargs: dict[str, Any] = {}
    if temperature is not None:
        call_kwargs["temperature"] = float(temperature)
    if max_tokens is not None:
        call_kwargs["max_tokens"] = int(max_tokens)

    return await factory.complete(
        prompt="",
        system_prompt=system_prompt,
        model=model or parent["default_model"],
        api_key=parent["api_key"],
        base_url=parent["base_url"],
        api_version=parent["api_version"],
        binding=parent["binding"],
        messages=messages,
        extra_headers=parent["extra_headers"],
        llm_network=parent["llm_network"],
        **call_kwargs,
    )


async def stream_parent_chat_completion(
    *,
    model: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    temperature: float | None = None,
    max_tokens: int | None = None,
    outcome: Any = None,
) -> AsyncGenerator[str, None]:
    from deeptutor.services.llm import factory

    parent = _resolve_parent_llm_kwargs()
    call_kwargs: dict[str, Any] = {}
    if temperature is not None:
        call_kwargs["temperature"] = float(temperature)
    if max_tokens is not None:
        call_kwargs["max_tokens"] = int(max_tokens)

    chunks = factory.stream(
        prompt="",
        system_prompt=system_prompt,
        model=model or parent["default_model"],
        api_key=parent["api_key"],
        base_url=parent["base_url"],
        api_version=parent["api_version"],
        binding=parent["binding"],
        messages=messages,
        extra_headers=parent["extra_headers"],
        llm_network=parent["llm_network"],
        outcome=outcome,
        **call_kwargs,
    )
    async with aclosing(chunks):
        async for chunk in chunks:
            yield chunk


async def run_family_proxy_chat_completion(
    device: LanCompanionDevice,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Execute a non-streaming ``/api/family-proxy/v1/chat/completions`` call."""
    if device.scope != "family_proxy":
        raise FamilyProxyError(403, "Token scope must be family_proxy")

    model = _check_model_and_consume_quota(device, str(payload.get("model") or ""))
    system_prompt, messages = _normalize_chat_messages(payload.get("messages"))
    prompt_tokens = _estimate_tokens(_messages_text_size(messages))

    temperature = payload.get("temperature")
    max_tokens = payload.get("max_tokens")
    try:
        reply_text = await invoke_parent_chat_completion(
            model=model,
            system_prompt=system_prompt,
            messages=messages,
            temperature=float(temperature) if isinstance(temperature, (int, float)) else None,
            max_tokens=int(max_tokens) if isinstance(max_tokens, int) and max_tokens > 0 else None,
        )
    except FamilyProxyError:
        raise
    except Exception as exc:
        raise FamilyProxyUpstreamError(
            f"Upstream completion failed: {sanitize_proxy_error(exc)}"
        ) from exc

    completion_tokens = _estimate_tokens(reply_text)
    total_tokens = prompt_tokens + completion_tokens
    record_family_proxy_tokens(device.device_id, total_tokens)

    return {
        "id": f"chatcmpl-{uuid4().hex[:20]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": str(reply_text or "")},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
        },
    }


def prepare_family_proxy_stream(
    device: LanCompanionDevice,
    payload: dict[str, Any],
) -> tuple[str, str, list[dict[str, Any]], int, float | None, int | None]:
    """Validate model, messages, and consume daily request quota before starting SSE."""
    if device.scope != "family_proxy":
        raise FamilyProxyError(403, "Token scope must be family_proxy")
    model = _check_model_and_consume_quota(device, str(payload.get("model") or ""))
    system_prompt, messages = _normalize_chat_messages(payload.get("messages"))
    prompt_tokens = _estimate_tokens(_messages_text_size(messages))
    temperature = payload.get("temperature")
    max_tokens = payload.get("max_tokens")
    return (
        model,
        system_prompt,
        messages,
        prompt_tokens,
        float(temperature) if isinstance(temperature, (int, float)) else None,
        int(max_tokens) if isinstance(max_tokens, int) and max_tokens > 0 else None,
    )


async def stream_prepared_family_proxy_sse(
    device: LanCompanionDevice,
    *,
    model: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    prompt_tokens: int,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> AsyncGenerator[bytes, None]:
    """Stream SSE chunks for a pre-validated ``family_proxy`` chat completion."""
    completion_id = f"chatcmpl-{uuid4().hex[:20]}"
    created = int(time.time())
    from deeptutor.services.llm.types import StreamOutcome

    outcome = StreamOutcome()
    collected: list[str] = []
    try:
        chunks = stream_parent_chat_completion(
            model=model,
            system_prompt=system_prompt,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            outcome=outcome,
        )
        async with aclosing(chunks):
            async for chunk in chunks:
                if not chunk:
                    continue
                collected.append(chunk)
                event_payload = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": chunk},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(event_payload, ensure_ascii=False)}\n\n".encode("utf-8")

        done_payload = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [
                {"index": 0, "delta": {}, "finish_reason": outcome.finish_reason or "stop"}
            ],
        }
        yield f"data: {json.dumps(done_payload, ensure_ascii=False)}\n\n".encode("utf-8")
        yield b"data: [DONE]\n\n"
    except Exception as exc:
        err_payload = {
            "error": {
                "message": sanitize_proxy_error(exc),
                "type": "upstream_error",
            }
        }
        yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n".encode("utf-8")
        yield b"data: [DONE]\n\n"
    finally:
        usage = getattr(outcome, "usage", None) or {}
        total_tokens = int(usage.get("total_tokens") or 0)
        if total_tokens <= 0:
            total_tokens = prompt_tokens + _estimate_tokens("".join(collected))
        record_family_proxy_tokens(device.device_id, total_tokens)


async def iter_family_proxy_chat_sse(
    device: LanCompanionDevice,
    payload: dict[str, Any],
) -> AsyncGenerator[bytes, None]:
    """Execute a streaming SSE ``/api/family-proxy/v1/chat/completions`` call."""
    model, system_prompt, messages, prompt_tokens, temperature, max_tokens = (
        prepare_family_proxy_stream(device, payload)
    )
    async for frame in stream_prepared_family_proxy_sse(
        device,
        model=model,
        system_prompt=system_prompt,
        messages=messages,
        prompt_tokens=prompt_tokens,
        temperature=temperature,
        max_tokens=max_tokens,
    ):
        yield frame


def build_models_payload(device: LanCompanionDevice) -> dict[str, Any]:
    return {
        "object": "list",
        "data": [{"id": model_id, "object": "model"} for model_id in (device.allowed_models or ())],
    }


def build_quota_payload(device: LanCompanionDevice) -> dict[str, Any]:
    quota = get_family_proxy_quota(device.device_id)
    if quota is None:
        raise FamilyProxyError(401, "Invalid, expired, or revoked family proxy token")
    return quota


def _extract_lan_token_from_http_headers(headers: dict[str, str]) -> str:
    auth_raw = str(headers.get("authorization") or "").strip()
    if auth_raw.lower().startswith("bearer "):
        candidate = auth_raw[7:].strip()
        if candidate.startswith(DEVICE_TOKEN_PREFIX):
            return candidate
    cookie_raw = str(headers.get("cookie") or "")
    if "dt_lan_token=" in cookie_raw:
        for chunk in cookie_raw.split(";"):
            k, _, v = chunk.strip().partition("=")
            if k == "dt_lan_token" and v.startswith(DEVICE_TOKEN_PREFIX):
                return v
    return ""


async def _write_json_response(
    writer: asyncio.StreamWriter,
    status_code: int,
    reason: str,
    payload: dict[str, Any],
    *,
    extra_headers: list[tuple[str, str]] | None = None,
) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    hdrs = [
        f"HTTP/1.1 {status_code} {reason}",
        "Content-Type: application/json; charset=utf-8",
        f"Content-Length: {len(body)}",
        "Cache-Control: no-store",
        "X-Content-Type-Options: nosniff",
        "Connection: close",
    ]
    for k, v in extra_headers or []:
        hdrs.append(f"{k}: {v}")
    writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin-1") + body)
    await writer.drain()


async def _read_http_body(reader: asyncio.StreamReader, headers: dict[str, str]) -> bytes:
    length_raw = headers.get("content-length")
    transfer = headers.get("transfer-encoding")
    if transfer is not None:
        if transfer.lower() != "chunked" or length_raw is not None:
            raise FamilyProxyError(400, "Invalid Transfer-Encoding header")
        body = bytearray()
        while True:
            line = await reader.readuntil(b"\r\n")
            spec = line[:-2].partition(b";")[0]
            if (
                len(line) > 256
                or not spec
                or len(spec) > 12
                or any(c not in b"0123456789abcdefABCDEF" for c in spec)
            ):
                raise FamilyProxyError(400, "Invalid chunk length")
            size = int(spec, 16)
            if size == 0:
                await reader.readexactly(2)
                return bytes(body)
            if len(body) + size > MAX_PROXY_BODY_BYTES:
                raise FamilyProxyError(413, "Request body too large")
            body.extend(await reader.readexactly(size))
            if await reader.readexactly(2) != b"\r\n":
                raise FamilyProxyError(400, "Invalid chunk delimiter")

    if length_raw is None:
        return b""
    if not length_raw.isascii() or not length_raw.isdecimal() or len(length_raw) > 12:
        raise FamilyProxyError(400, "Invalid Content-Length header")
    size = int(length_raw)
    if size > MAX_PROXY_BODY_BYTES:
        raise FamilyProxyError(413, "Request body too large")
    return await reader.readexactly(size) if size > 0 else b""


_BLOCKED_ADMIN_PREFIXES = (
    "/api/settings",
    "/api/knowledge-bases",
    "/api/reading",
    "/api/notes",
    "/api/chat",
    "/api/setup-shortcode",
    "/api/lan-pairing/sessions",
    "/api/lan-pairing/devices",
    "/api/admin",
    "/api/auth",
    "/api/sync",
)


async def _handle_family_proxy_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10.0)
        head_text = raw_head[:-4].decode("latin-1", errors="replace")
        lines = head_text.split("\r\n")
        if not lines or len(lines[0].split(" ")) < 2:
            await _write_json_response(writer, 400, "Bad Request", {"detail": "Malformed request"})
            return

        parts = lines[0].split(" ")
        method = parts[0].upper()
        raw_target = parts[1]
        path = "/" + raw_target.split("?", 1)[0].lstrip("/")

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, _, v = line.partition(":")
                headers[k.strip().lower()] = v.strip()

        peer = writer.get_extra_info("peername")
        peer_ip = str(peer[0]) if isinstance(peer, tuple) and peer else ""

        # Strict route isolation on LAN socket.
        if path == "/api/lan-pairing/claim":
            if method != "POST":
                await _write_json_response(
                    writer, 405, "Method Not Allowed", {"detail": "Method not allowed"}
                )
                return
            body = await asyncio.wait_for(_read_http_body(reader, headers), timeout=10.0)
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                await _write_json_response(
                    writer, 400, "Bad Request", {"detail": "Invalid JSON body"}
                )
                return
            if not isinstance(data, dict):
                await _write_json_response(
                    writer, 422, "Unprocessable Entity", {"detail": "JSON object required"}
                )
                return
            pairing_code = str(data.get("pairing_code") or "")
            pin = str(data.get("pin") or "")
            device_name = str(data.get("device_name") or "")
            if len(pairing_code.strip()) < 16 or len(pin.strip()) != 6 or not pin.strip().isdigit():
                await _write_json_response(
                    writer, 422, "Unprocessable Entity", {"detail": "Invalid pairing_code or pin"}
                )
                return
            try:
                claimed = claim_pairing_session(
                    pairing_code=pairing_code,
                    pin=pin,
                    device_name=device_name,
                    client_ip=peer_ip,
                    required_scope="family_proxy",
                )
            except PairingRateLimitedError as exc:
                await _write_json_response(writer, 429, "Too Many Requests", {"detail": str(exc)})
                return
            except PairingScopeError as exc:
                await _write_json_response(writer, 403, "Forbidden", {"detail": str(exc)})
                return
            if claimed is None:
                await _write_json_response(
                    writer,
                    401,
                    "Unauthorized",
                    {"detail": "Invalid, expired, or locked pairing credentials"},
                )
                return
            cookie = f"dt_lan_token={claimed['token']}; HttpOnly; SameSite=Lax; Path=/"
            await _write_json_response(
                writer,
                200,
                "OK",
                claimed,
                extra_headers=[("Set-Cookie", cookie)],
            )
            return

        if path not in {
            "/api/family-proxy/v1/models",
            "/api/family-proxy/v1/quota",
            "/api/family-proxy/v1/chat/completions",
        }:
            if any(path == p or path.startswith(p + "/") for p in _BLOCKED_ADMIN_PREFIXES):
                await _write_json_response(
                    writer,
                    403,
                    "Forbidden",
                    {"detail": "Host endpoints are not accessible on the family proxy listener"},
                )
            else:
                await _write_json_response(writer, 404, "Not Found", {"detail": "Not found"})
            return

        token = _extract_lan_token_from_http_headers(headers)
        if not token:
            await _write_json_response(
                writer, 401, "Unauthorized", {"detail": "Missing dt_lan_ bearer token"}
            )
            return
        device = verify_lan_token(token)
        if device is None:
            await _write_json_response(
                writer, 401, "Unauthorized", {"detail": "Invalid, expired, or revoked token"}
            )
            return
        if device.scope != "family_proxy":
            await _write_json_response(
                writer,
                403,
                "Forbidden",
                {"detail": "Token scope is not family_proxy"},
            )
            return

        if path == "/api/family-proxy/v1/models":
            if method not in {"GET", "HEAD"}:
                await _write_json_response(
                    writer, 405, "Method Not Allowed", {"detail": "Method not allowed"}
                )
                return
            await _write_json_response(writer, 200, "OK", build_models_payload(device))
            return

        if path == "/api/family-proxy/v1/quota":
            if method not in {"GET", "HEAD"}:
                await _write_json_response(
                    writer, 405, "Method Not Allowed", {"detail": "Method not allowed"}
                )
                return
            await _write_json_response(writer, 200, "OK", build_quota_payload(device))
            return

        # POST /api/family-proxy/v1/chat/completions
        if method != "POST":
            await _write_json_response(
                writer, 405, "Method Not Allowed", {"detail": "Method not allowed"}
            )
            return
        body = await asyncio.wait_for(_read_http_body(reader, headers), timeout=10.0)
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            await _write_json_response(writer, 400, "Bad Request", {"detail": "Invalid JSON body"})
            return
        if not isinstance(payload, dict):
            await _write_json_response(
                writer, 422, "Unprocessable Entity", {"detail": "JSON object required"}
            )
            return

        if payload.get("stream") is True:
            # Validate model + quota BEFORE sending 200 SSE headers.
            model = _check_model_and_consume_quota(device, str(payload.get("model") or ""))
            system_prompt, messages = _normalize_chat_messages(payload.get("messages"))
            prompt_tokens = _estimate_tokens(_messages_text_size(messages))
            completion_id = f"chatcmpl-{uuid4().hex[:20]}"
            created = int(time.time())
            temperature = payload.get("temperature")
            max_tokens = payload.get("max_tokens")
            from deeptutor.services.llm.types import StreamOutcome

            outcome = StreamOutcome()
            sse_headers = [
                "HTTP/1.1 200 OK",
                "Content-Type: text/event-stream; charset=utf-8",
                "Cache-Control: no-store",
                "X-Content-Type-Options: nosniff",
                "Connection: close",
            ]
            writer.write(("\r\n".join(sse_headers) + "\r\n\r\n").encode("latin-1"))
            await writer.drain()
            collected: list[str] = []
            try:
                async for chunk in stream_parent_chat_completion(
                    model=model,
                    system_prompt=system_prompt,
                    messages=messages,
                    temperature=float(temperature)
                    if isinstance(temperature, (int, float))
                    else None,
                    max_tokens=int(max_tokens)
                    if isinstance(max_tokens, int) and max_tokens > 0
                    else None,
                    outcome=outcome,
                ):
                    if not chunk:
                        continue
                    collected.append(chunk)
                    event_payload = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "content": chunk},
                                "finish_reason": None,
                            }
                        ],
                    }
                    writer.write(
                        f"data: {json.dumps(event_payload, ensure_ascii=False)}\n\n".encode("utf-8")
                    )
                    await writer.drain()

                done_payload = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [
                        {"index": 0, "delta": {}, "finish_reason": outcome.finish_reason or "stop"}
                    ],
                }
                writer.write(
                    f"data: {json.dumps(done_payload, ensure_ascii=False)}\n\n".encode("utf-8")
                )
                writer.write(b"data: [DONE]\n\n")
                await writer.drain()
            except Exception as exc:
                err_payload = {
                    "error": {"message": sanitize_proxy_error(exc), "type": "upstream_error"}
                }
                writer.write(
                    f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n".encode("utf-8")
                )
                writer.write(b"data: [DONE]\n\n")
                await writer.drain()
            finally:
                usage = getattr(outcome, "usage", None) or {}
                total_tokens = int(usage.get("total_tokens") or 0)
                if total_tokens <= 0:
                    total_tokens = prompt_tokens + _estimate_tokens("".join(collected))
                record_family_proxy_tokens(device.device_id, total_tokens)
            return

        result = await run_family_proxy_chat_completion(device, payload)
        await _write_json_response(writer, 200, "OK", result)

    except FamilyProxyError as exc:
        reason_map = {
            400: "Bad Request",
            401: "Unauthorized",
            403: "Forbidden",
            404: "Not Found",
            413: "Payload Too Large",
            422: "Unprocessable Entity",
            429: "Too Many Requests",
            502: "Bad Gateway",
            503: "Service Unavailable",
        }
        try:
            await _write_json_response(
                writer,
                exc.status_code,
                reason_map.get(exc.status_code, "Error"),
                {"detail": exc.detail},
            )
        except Exception:
            pass
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
        pass
    except Exception as exc:
        logger.debug("Family proxy request failed: %s", sanitize_proxy_error(exc))
        try:
            await _write_json_response(
                writer,
                500,
                "Internal Server Error",
                {"detail": "Internal proxy error"},
            )
        except Exception:
            pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def _idle_watchdog() -> None:
    try:
        while True:
            await asyncio.sleep(_WATCHDOG_INTERVAL_SECONDS)
            if not has_active_family_proxy_work():
                await _stop_server_on_loop()
                return
    except asyncio.CancelledError:
        return


async def _start_server_on_loop() -> int:
    global _SERVER, _BOUND_PORT, _WATCHDOG_TASK
    if _SERVER is not None and _BOUND_PORT is not None:
        return _BOUND_PORT
    server = await asyncio.start_server(
        _handle_family_proxy_client,
        host="0.0.0.0",
        port=0,
        reuse_address=True,
    )
    sockets = server.sockets or ()
    if not sockets:
        server.close()
        await server.wait_closed()
        raise RuntimeError("Family proxy listener failed to bind socket")
    port = int(sockets[0].getsockname()[1])
    _SERVER = server
    _BOUND_PORT = port
    if _WATCHDOG_TASK is None or _WATCHDOG_TASK.done():
        _WATCHDOG_TASK = asyncio.create_task(_idle_watchdog())
    return port


async def _stop_server_on_loop() -> None:
    global _SERVER, _BOUND_PORT, _WATCHDOG_TASK
    task = _WATCHDOG_TASK
    _WATCHDOG_TASK = None
    if task is not None and task is not asyncio.current_task() and not task.done():
        task.cancel()
    server = _SERVER
    _SERVER = None
    _BOUND_PORT = None
    if server is not None:
        server.close()
        try:
            await asyncio.wait_for(server.wait_closed(), timeout=2.0)
        except Exception:
            pass


def _ensure_loop_unlocked() -> asyncio.AbstractEventLoop:
    global _LOOP, _THREAD
    if _LOOP is not None and not _LOOP.is_closed() and _THREAD is not None and _THREAD.is_alive():
        return _LOOP
    loop_ready: Future[asyncio.AbstractEventLoop] = Future()

    def _runner() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_ready.set_result(loop)
        try:
            loop.run_forever()
        finally:
            loop.close()

    thread = threading.Thread(target=_runner, name="family-proxy-lan-loop", daemon=True)
    thread.start()
    loop = loop_ready.result(timeout=5.0)
    _LOOP = loop
    _THREAD = thread
    return loop


def ensure_family_proxy_server_started() -> int:
    """Start the isolated ``0.0.0.0:0`` LAN family proxy listener if not already running."""
    with _SERVER_LOCK:
        if _BOUND_PORT is not None and _SERVER is not None:
            return _BOUND_PORT
        loop = _ensure_loop_unlocked()
        fut = asyncio.run_coroutine_threadsafe(_start_server_on_loop(), loop)
    return int(fut.result(timeout=5.0))


def get_family_proxy_port() -> int | None:
    """Return the bound port of the isolated LAN family proxy listener, or ``None``."""
    with _SERVER_LOCK:
        return _BOUND_PORT if _SERVER is not None else None


def stop_family_proxy_server() -> None:
    """Deterministically stop the isolated LAN family proxy listener."""
    global _LOOP, _THREAD
    with _SERVER_LOCK:
        loop = _LOOP
        thread = _THREAD
        if loop is None or loop.is_closed():
            _LOOP = None
            _THREAD = None
            return
        fut = asyncio.run_coroutine_threadsafe(_stop_server_on_loop(), loop)
        try:
            fut.result(timeout=5.0)
        except Exception:
            pass
        loop.call_soon_threadsafe(loop.stop)
        _LOOP = None
        _THREAD = None
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=2.0)


def stop_family_proxy_server_if_idle() -> bool:
    """Stop the LAN listener if no active non-expired ``family_proxy`` work remains."""
    if has_active_family_proxy_work():
        return False
    stop_family_proxy_server()
    return True
