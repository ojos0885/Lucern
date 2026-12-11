"""GPT-6 wire constraints shared by services and agentic clients.

Source: https://developers.openai.com/api/docs/guides/latest-model
Keep gateway-specific protocols outside this OpenAI request policy.
"""
from __future__ import annotations

import re
from typing import Any

_MODEL = re.compile(r"^(gpt-6-astra|gpt-6\.1-sol|gpt-6\.1-terra|gpt-6-sol|gpt-6-luna)(?:-\d{4}-\d{2}-\d{2})?$")
_NO_OFF = {"gpt-6-astra", "gpt-6.1-sol"}
_TOOLS_RESPONSES_ONLY = _NO_OFF | {"gpt-6.1-terra"}


def gpt6_family(model: str | None) -> str | None:
    match = _MODEL.fullmatch(str(model or "").strip().lower().removeprefix("openai/"))
    return match.group(1) if match else None


def openai_reasoning_effort(model: str | None, effort: str | None) -> str | None:
    family = gpt6_family(model)
    if not family or effort is None or effort == "":
        return effort
    value = str(effort).strip().lower()
    if value in {"minimal", "minimum"} or (family in _NO_OFF and value == "none"):
        return "low"
    return value


def tools_require_responses(model: str | None, effort: str | None) -> bool:
    family = gpt6_family(model)
    return bool(family and (family in _TOOLS_RESPONSES_ONLY or effort != "none"))


def apply_gpt6_request_policy(body: dict[str, Any], model: str | None, *, responses: bool) -> None:
    """Apply after merging call overrides, so aliases cannot restore bad fields."""
    if not gpt6_family(model):
        return
    reasoning = dict(body.get("reasoning") or {}) if responses else {}
    effort = openai_reasoning_effort(model, reasoning.get("effort") if responses else body.get("reasoning_effort"))
    if effort:
        if responses:
            reasoning["effort"] = effort
            body["reasoning"] = reasoning
        else:
            body["reasoning_effort"] = effort
    # Omission is the model's reasoning default, not an off request.
    if effort != "none":
        for key in ("temperature", "top_p", "top_logprobs", "logprobs"):
            body.pop(key, None)
        if responses:
            include = [key for key in body.get("include", []) if key != "message.output_text.logprobs"]
            if "reasoning.encrypted_content" not in include:
                include.append("reasoning.encrypted_content")
            body["include"] = include
