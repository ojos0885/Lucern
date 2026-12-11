"""Resolved runtime configuration for voice (TTS / STT) providers.

These dataclasses are the read-side adapter between the model catalog
(``services.tts`` / ``services.stt``) and the HTTP adapters. They mirror the
shape of :class:`ResolvedEmbeddingConfig` so a single OpenAI-compatible
adapter can cover OpenAI, Groq, SiliconFlow, OpenRouter, Azure OpenAI and
local vLLM/LM Studio by swapping ``base_url`` + ``api_key`` + ``model``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

# Auth header styles understood by the OpenAI-compatible adapter.
AUTH_BEARER = "bearer"  # Authorization: Bearer <key>  (OpenAI, Groq, SiliconFlow, OpenRouter)
AUTH_API_KEY_HEADER = "api_key_header"  # api-key: <key>  (Azure OpenAI)
AUTH_TOKEN = "token"  # Authorization: Token <key>  (reserved for Deepgram-style)
AUTH_NONE = "none"  # Local keyless endpoints (local_onnx, os_native, local_openai_tts)

_ALLOWED_LOOPBACK_TTS_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_loopback_tts_url(raw_url: str) -> str:
    """Strictly allow only loopback HTTP(S) URLs for local OpenAI-compatible TTS."""
    candidate = (raw_url or "").strip()
    if not candidate:
        raise ValueError("Enter a local loopback speech endpoint URL (e.g. http://127.0.0.1:8080/v1).")
    if any(ch.isspace() for ch in candidate):
        raise ValueError("Speech endpoint URL must not contain whitespace.")
    try:
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid local HTTP/HTTPS speech endpoint URL.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Local speech endpoint URL must use http or https.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Local speech endpoint URL must not contain embedded credentials.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in _ALLOWED_LOOPBACK_TTS_HOSTS:
        raise ValueError(
            "Local OpenAI-compatible TTS only permits loopback addresses (127.0.0.1, localhost, ::1)."
        )
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Speech endpoint port must be between 1 and 65535.")
    return candidate

# STT request encodings.
STT_MULTIPART = "multipart"  # OpenAI/Groq/SiliconFlow/Azure: file upload + form fields
STT_BASE64_JSON = "base64_json"  # OpenRouter: {model, input_audio:{data,format}}

# OpenAI caps speech input at 4096 chars; keep a safe generic ceiling.
DEFAULT_MAX_INPUT_CHARS = 4096
DEFAULT_TTS_REQUEST_TIMEOUT = 60
TTS_REQUEST_TIMEOUT_MIN = 5
TTS_REQUEST_TIMEOUT_MAX = 600


def resolve_tts_request_timeout(value: object) -> int:
    """An unset catalog field keeps the historical default; invalid edits fail loudly."""
    if value is None or value == "":
        return DEFAULT_TTS_REQUEST_TIMEOUT
    try:
        timeout = int(str(value).strip())
    except (TypeError, ValueError):
        timeout = 0
    if not TTS_REQUEST_TIMEOUT_MIN <= timeout <= TTS_REQUEST_TIMEOUT_MAX:
        raise ValueError(
            f"Speech request timeout must be a whole number between "
            f"{TTS_REQUEST_TIMEOUT_MIN} and {TTS_REQUEST_TIMEOUT_MAX} seconds."
        )
    return timeout


@dataclass(slots=True)
class TTSConfig:
    """Resolved text-to-speech configuration for one synthesis call."""

    model: str
    provider_name: str = "openai"
    adapter: str = "openai_compat"
    auth_style: str = AUTH_BEARER
    api_key: str = ""
    app_id: str = ""  # Volcengine legacy Speech application; empty uses X-Api-Key.
    resource_id: str = ""
    base_url: str = ""
    api_version: str | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)
    voice: str = ""
    response_format: str = "mp3"
    speed: float | None = None
    language: str | None = None
    sample_rate: int = 24000
    instructions: str = ""
    max_input_chars: int = DEFAULT_MAX_INPUT_CHARS
    request_timeout: int = DEFAULT_TTS_REQUEST_TIMEOUT


@dataclass(slots=True)
class STTConfig:
    """Resolved speech-to-text configuration for one transcription call."""

    model: str
    provider_name: str = "openai"
    adapter: str = "openai_compat"
    request_style: str = STT_MULTIPART
    auth_style: str = AUTH_BEARER
    api_key: str = ""
    app_id: str = ""  # Volcengine legacy Speech application; empty uses X-Api-Key.
    resource_id: str = ""
    base_url: str = ""
    api_version: str | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)
    language: str | None = None
    request_timeout: int = 120


__all__ = [
    "AUTH_BEARER",
    "AUTH_API_KEY_HEADER",
    "AUTH_TOKEN",
    "AUTH_NONE",
    "STT_MULTIPART",
    "STT_BASE64_JSON",
    "DEFAULT_MAX_INPUT_CHARS",
    "TTSConfig",
    "STTConfig",
    "validate_loopback_tts_url",
]
