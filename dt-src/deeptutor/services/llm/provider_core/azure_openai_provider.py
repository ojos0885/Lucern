"""Azure OpenAI provider backed by the OpenAI SDK Responses API."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit
import uuid

from deeptutor.services.llm.error_mapping import provider_error_fields
from deeptutor.services.llm.openai_http_client import openai_client_kwargs
from deeptutor.services.llm.openai_model_policy import (
    apply_gpt6_request_policy,
    gpt6_family,
    openai_reasoning_effort,
)
from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse
from deeptutor.services.llm.provider_core.openai_responses import (
    adapt_chat_kwargs_to_responses,
    consume_sdk_stream,
    convert_messages,
    convert_tool_choice,
    convert_tools,
    parse_response_output,
)
from deeptutor.services.llm.provider_core.openai_stream import managed_openai_stream
from deeptutor.services.llm.provider_core.response_recovery import (
    _SemanticProgress,
    guarded_responses,
    responses_owner,
)
from deeptutor.services.llm.stream_timeout import get_stream_idle_timeout_seconds

_ENDPOINT_SUFFIXES = (
    "/chat/completions",
    "/completions",
    "/responses",
    "/embeddings",
)
_DEPLOYMENT_SEGMENT = re.compile(r"/deployments/[^/]+")


def normalize_azure_base_url(api_base: str) -> str:
    """Reduce any Azure OpenAI endpoint spelling to the ``/openai/v1`` surface.

    The portal hands out classic endpoints such as
    ``https://res.openai.azure.com/openai/deployments/<name>/chat/completions``
    (often with ``?api-version=``). Appending ``/openai/v1`` to those verbatim
    yields an unreachable path, so chat answered ``404 Resource not found``
    while the settings probe — which builds classic URLs — kept passing.
    """
    raw = (api_base or "").strip()
    if not raw:
        return raw
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = f"https://{raw}"

    parsed = urlsplit(raw)
    path = parsed.path.rstrip("/")

    stripped = True
    while stripped:
        stripped = False
        for suffix in _ENDPOINT_SUFFIXES:
            if path.endswith(suffix):
                path = path[: -len(suffix)].rstrip("/")
                stripped = True

    path = _DEPLOYMENT_SEGMENT.sub("", path).rstrip("/")
    for surface in ("/openai/v1", "/openai"):
        if path.endswith(surface):
            path = path[: -len(surface)].rstrip("/")
            break

    return urlunsplit((parsed.scheme, parsed.netloc, f"{path}/openai/v1/", "", ""))


def AsyncOpenAI(**kwargs: Any) -> Any:
    """Construct the optional SDK client only for an active Azure route."""
    from openai import AsyncOpenAI as Client

    return Client(**kwargs)


class AzureOpenAIProvider(LLMProvider):
    """Azure OpenAI provider using the Responses API."""

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "gpt-5.2-chat",
        extra_headers: dict[str, str] | None = None,
        api_version: str | None = None,
        llm_network: dict[str, str] | None = None,
    ):
        super().__init__(api_key, api_base)
        self.default_model = default_model
        self.extra_headers = extra_headers or {}

        if not api_key:
            raise ValueError("Azure OpenAI api_key is required")
        if not api_base:
            raise ValueError("Azure OpenAI api_base is required")

        base_url = normalize_azure_base_url(api_base)

        # Azure authenticates API keys through ``api-key``; the SDK only sends
        # ``Authorization: Bearer``, which the service reserves for Entra tokens.
        headers = {"x-session-affinity": uuid.uuid4().hex, "api-key": api_key}
        if extra_headers:
            headers.update(extra_headers)

        # The ``/openai/v1`` surface supersedes ``?api-version=``, so a classic
        # dated version configured for the probe's URL would be rejected here.
        # Only ``preview`` is forwarded, since Azure still gates preview-only
        # Responses features behind it.
        default_query = (
            {"api-version": "preview"} if (api_version or "").strip().lower() == "preview" else None
        )

        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            default_headers=headers,
            default_query=default_query,
            max_retries=0,
            **openai_client_kwargs(base_url=base_url, llm_network=llm_network),
        )

    @staticmethod
    def _supports_temperature(
        deployment_name: str,
        reasoning_effort: str | None = None,
    ) -> bool:
        reasoning_effort = openai_reasoning_effort(deployment_name, reasoning_effort)
        if reasoning_effort and (reasoning_effort.lower() != "none" or gpt6_family(deployment_name)):
            return False
        name = deployment_name.lower()
        return not any(token in name for token in ("gpt-5", "o1", "o3", "o4"))

    def _build_body(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        model: str | None,
        max_tokens: int,
        temperature: float,
        reasoning_effort: str | None,
        tool_choice: str | dict[str, Any] | None,
    ) -> dict[str, Any]:
        deployment = model or self.default_model
        instructions, input_items = convert_messages(self._sanitize_empty_content(messages))

        body: dict[str, Any] = {
            "model": deployment,
            "instructions": instructions or None,
            "input": input_items,
            "max_output_tokens": max(1, max_tokens),
            "store": False,
            "stream": False,
        }
        if self._supports_temperature(deployment, reasoning_effort):
            body["temperature"] = temperature
        if reasoning_effort and reasoning_effort.lower() != "none":
            body["reasoning"] = {"effort": reasoning_effort}
            body["include"] = ["reasoning.encrypted_content"]
        if tools:
            body["tools"] = convert_tools(tools)
            body["tool_choice"] = convert_tool_choice(tool_choice) or "auto"
        return body

    @staticmethod
    def _handle_error(exc: Exception) -> LLMResponse:
        return LLMResponse.from_error(exc)

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        **extra_kwargs: Any,
    ) -> LLMResponse:
        body = self._build_body(
            messages,
            tools,
            model,
            max_tokens,
            temperature,
            reasoning_effort,
            tool_choice,
        )
        body.update(adapt_chat_kwargs_to_responses(extra_kwargs))
        apply_gpt6_request_policy(body, model or self.default_model, responses=True)
        try:
            return parse_response_output(await self._client.responses.create(**body))
        except Exception as exc:
            return self._handle_error(exc)

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        on_content_delta: Callable[[str], Awaitable[None]] | None = None,
        on_reasoning_delta: Callable[[str], Awaitable[None]] | None = None,
        **extra_kwargs: Any,
    ) -> LLMResponse:
        body = self._build_body(
            messages,
            tools,
            model,
            max_tokens,
            temperature,
            reasoning_effort,
            tool_choice,
        )
        body.update(adapt_chat_kwargs_to_responses(extra_kwargs))
        body["stream"] = True
        idle_timeout_s = get_stream_idle_timeout_seconds()
        apply_gpt6_request_policy(body, model or self.default_model, responses=True)
        # The SDK exposes retrieve even on stateless endpoints. Never turn on
        # storage just to enable recovery, or create a replacement operation.
        from deeptutor.services.llm.exceptions import LLMOperationPaused
        from deeptutor.services.llm.request_compat import is_transient_transport_error

        owner = responses_owner(self._client)
        responses = self._client.responses
        retrieve = getattr(responses, "retrieve", None) if body.get("store") is True else None
        try:
            stream = await responses.create(**body)
        except Exception as exc:
            if is_transient_transport_error(exc):
                raise LLMOperationPaused("the create outcome is unknown") from None
            return self._handle_error(exc)

        seen_text: list[str] = []
        seen_reasoning: list[str] = []
        terminal_fields: dict[str, Any] = {}
        progress = _SemanticProgress()

        async def emit_text(delta: str) -> None:
            seen_text.append(delta)
            progress.note_output()
            if on_content_delta:
                await on_content_delta(delta)

        async def emit_reasoning(delta: str) -> None:
            seen_reasoning.append(delta)
            progress.note_output()
            if on_reasoning_delta:
                await on_reasoning_delta(delta)

        async def note_arguments(_call_id: str, _name: str, arguments: str) -> None:
            if arguments:
                progress.note_output()

        async with managed_openai_stream(stream):
            try:
                if responses_owner(self._client) != owner:
                    raise LLMOperationPaused("operation owner changed")
                content, tools_out, finish, usage, reasoning = await consume_sdk_stream(
                    guarded_responses(
                        stream,
                        progress=progress,
                        retrieve=retrieve,
                        owner=lambda: responses_owner(self._client),
                        idle_s=idle_timeout_s,
                    ),
                    emit_text,
                    on_reasoning_delta=emit_reasoning,
                    on_tool_args_delta=note_arguments,
                    terminal_fields=terminal_fields,
                )
            except Exception as exc:
                # Preserve only observed deltas. In particular an item.done
                # preceding a broken response is never an executable call.
                return LLMResponse(
                    content="".join(seen_text) or None,
                    reasoning_content="".join(seen_reasoning) or None,
                    finish_reason="interrupted",
                    provider_specific_fields={
                        **provider_error_fields(exc), "stream_opened": True,
                        "retryable": False, "interruption": type(exc).__name__,
                    },
                )
        return LLMResponse(
            content=content or None,
            tool_calls=tools_out,
            finish_reason=finish,
            usage=usage,
            reasoning_content=reasoning,
            provider_specific_fields=terminal_fields,
        )

    def get_default_model(self) -> str:
        return self.default_model
