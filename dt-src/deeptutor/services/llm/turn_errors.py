"""Public turn failures are rendered from bounded evidence, never provider text."""

from __future__ import annotations

from collections.abc import Mapping
import math
import re
from typing import Any

from .error_mapping import RETRYABLE_HTTP_STATUSES, http_status, retry_after_seconds
from .rate_limit_evidence import MAX_RETRY_AFTER_SECONDS
from .utils import local_endpoint_address, unreachable_endpoint_hint


def failure_fields(values: Mapping[str, Any]) -> dict[str, Any]:
    """The same allowlist applies to new exceptions and old journal entries."""
    fields: dict[str, Any] = {}
    code = values.get("error_code")
    if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{0,80}", code):
        fields["error_code"] = code
    for key in ("retryable", "partial_response"):
        if isinstance(values.get(key), bool):
            fields[key] = values[key]
    status = values.get("http_status", values.get("status_code"))
    if type(status) is int and 100 <= status <= 599:
        fields["http_status"] = status
    delay = values.get("retry_after_seconds")
    if type(delay) in (int, float) and 0 < delay <= MAX_RETRY_AFTER_SECONDS:
        fields["retry_after_seconds"] = float(delay)
    if code == "provider_transport" and not fields.get("partial_response"):
        address = local_endpoint_address(values.get("local_endpoint"))
        if address:
            fields["local_endpoint"] = address
    return fields


def exception_fields(exc: Exception) -> dict[str, Any]:
    fields = {
        key: getattr(exc, key, None)
        for key in ("error_code", "retryable", "partial_response", "local_endpoint")
    }
    status = getattr(exc, "http_status", None) or http_status(exc)
    fields["http_status"] = status
    if type(status) is int and 400 <= status <= 599:
        fields["retryable"] = status in RETRYABLE_HTTP_STATUSES and fields["retryable"] is not False
    delay = getattr(exc, "retry_after_seconds", None)
    if delay is None:
        try:
            delay = retry_after_seconds(exc)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            # A closed response or malformed header cannot erase the terminal event.
            delay = None
    fields["retry_after_seconds"] = delay
    return failure_fields(fields)


def failure_text(language: str, metadata: Mapping[str, Any]) -> str:
    """Render both live and replayed failures without using the previous message."""
    zh = language.startswith("zh")
    fields = failure_fields(metadata)
    code = fields.get("error_code")
    http = fields.get("http_status")
    if metadata.get("status") == "cancelled":
        return "本轮已取消。" if zh else "Turn cancelled"
    if code == "server_shutdown":
        return (
            "服务正在关闭，本轮回答已中断。请稍后重试。"
            if zh
            else "Server shutdown interrupted this turn"
        )
    if code == "worker_lost":
        return (
            "处理本轮请求的服务已断开，请重新生成回答。"
            if zh
            else "The worker handling this turn disconnected. Regenerate the answer to retry."
        )
    if code == "capability_incomplete":
        from deeptutor.services.prompt.lookup import prompt_text
        from deeptutor.services.prompt.manager import get_prompt_manager

        prompts = get_prompt_manager().load_prompts(
            "capabilities", "turn_status", language=language
        )
        return prompt_text(prompts, ("notices", "capability_incomplete"))
    if code == "provider_operation_paused":
        return (
            "模型请求状态未确定，已暂停自动重试。请先检查请求结果。"
            if zh
            else "The model request may still be running. Automatic retry is paused. Check the result first."
        )
    if code in {"context_length_exceeded", "history_budget_exceeded"}:
        return (
            "本轮内容超出模型的上下文窗口。请缩短输入、减少附件或选择上下文更长的模型。"
            if zh
            else "This turn exceeds the model's context window. Shorten the input, remove attachments or use a larger context window."
        )
    if code == "reasoning_budget_exhausted":
        return (
            "模型在给出答案前用完了推理预算。请缩小问题范围后重试。"
            if zh
            else "The model ran out of reasoning budget before answering. Narrow the question and try again."
        )
    if code == "provider_cooldown":
        message = "模型服务正在冷却。" if zh else "The model provider is temporarily cooling down."
    elif http in (401, 403):
        return (
            "模型服务拒绝了访问。请检查凭据和模型权限。"
            if zh
            else "The model provider denied access. Check the credentials and model permissions."
        )
    elif http == 429:
        message = "模型服务已限流。" if zh else "The model provider is rate limiting requests."
    elif fields.get("partial_response"):
        message = (
            "模型服务中断了本次回答。" if zh else "The model provider interrupted this response."
        )
    elif http and http >= 500:
        message = "模型服务暂时不可用。" if zh else "The model provider is temporarily unavailable."
    elif http == 408:
        message = "模型请求超时。" if zh else "The model request timed out."
    elif http and 400 <= http < 500:
        return (
            "模型服务拒绝了请求。请检查输入和模型设置。"
            if zh
            else "The model provider rejected the request. Check the input and model settings."
        )
    elif code == "provider_transport":
        message = "无法连接模型服务。" if zh else "Unable to reach the model provider."
    else:
        message = "本轮回答未能完成。" if zh else "This turn could not be completed."

    delay = fields.get("retry_after_seconds")
    if delay:
        seconds = math.ceil(delay)
        message += (
            f"请在 {seconds} 秒后重试。"
            if zh
            else f" Retry in {seconds} second{'s' if seconds != 1 else ''}."
        )
    elif fields.get("retryable") is not False:
        message += "请重试。" if zh else " Please retry."
    if fields.get("local_endpoint"):
        hint = unreachable_endpoint_hint(fields["local_endpoint"], language)
        if hint:
            message += " " + hint
    return message


def terminal_failure_metadata(
    kind: str, metadata: Mapping[str, Any], *, status: str = "", code: str = ""
) -> dict[str, Any] | None:
    """Old journals can store the failure only on the turn, outside the event."""
    if kind not in ("error", "done"):
        return None
    failed = status in ("failed", "cancelled")
    if not (
        failed
        or metadata.get("status") in ("failed", "cancelled")
        or (kind == "error" and metadata.get("turn_terminal"))
    ):
        return None
    result = dict(metadata)
    if failed:
        result.setdefault("status", status)
        if code:
            result.setdefault("error_code", code)
    return result


def localized_terminal(
    kind: str, language: str, metadata: Mapping[str, Any]
) -> tuple[str, dict[str, Any]]:
    """Retain protocol fields and DONE bookkeeping, replacing legacy diagnostics."""
    fields = failure_fields(metadata)
    keys = ("status", "turn_terminal", "synthesized", "assistant_content_offset")
    if kind == "done":
        # Keep the turn's normal reconciliation data, never arbitrary provider
        # fields (including unrecognized legacy spellings of a response body).
        keys += (
            "user_message_id",
            "assistant_message_id",
            "usage_summary",
            "capability_route",
            "turn_pedagogy_meta",
            "trust_posture_meta",
            "turn_latency",
            "turn_guard",
        )
    public = {key: metadata[key] for key in keys if key in metadata}
    public.update(fields)
    message = failure_text(language, public)
    if "error" in metadata:
        public["error"] = message
    return message if kind == "error" else "", public
