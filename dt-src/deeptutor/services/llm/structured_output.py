"""Four-stage constrained structured-output pipeline (M10 §4.4).

Stage 0: Tier & mode-granular capability selection + portable schema normalization
Stage 1: Primary call with HTTP 400 constrained-decoding downgrade + parse_json_response()
Stage 2: Single-round low-token targeted JSON repair (<= 600 tokens, max_repairs=1 on Mid/Local)
Stage 3: Deterministic fallback signal + ModelTierCircuitBreaker telemetry
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import inspect
import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from deeptutor.services.llm.capabilities import (
    disable_response_format_at_runtime,
    is_response_format_disabled_at_runtime,
    supports_response_format,
)
from deeptutor.services.llm.model_tier import (
    ModelTier,
    ThinkBudgetPolicy,
    get_model_tier_circuit_breaker,
    load_local_compact_prompts,
    resolve_model_tier,
)
from deeptutor.services.llm.portable_gbnf import (
    compile_json_schema_to_gbnf,
    is_portable_gbnf_eligible,
)
from deeptutor.services.llm.request_compat import (
    error_text,
    is_response_format_unsupported,
)
from deeptutor.utils.json_parser import parse_json_response

logger = logging.getLogger(__name__)

StructuredOutputMode = Literal[
    "json_schema",
    "ollama_format_schema",
    "llama_cpp_gbnf",
    "json_object",
    "prompt_only",
]

_STRIP_SCHEMA_KEYS = frozenset({"pattern", "format", "$schema", "examples", "default"})


@dataclass(frozen=True)
class StructuredOutputResult:
    """Outcome from :func:`generate_structured_json`."""

    ok: bool
    data: Any
    model: str
    raw_text: str
    mode_used: StructuredOutputMode
    repairs_used: int
    used_fallback: bool
    error: str | None = None
    tier: ModelTier = "mid"


def normalize_portable_json_schema(
    schema: dict[str, Any] | type[BaseModel],
    *,
    max_depth: int = 3,
) -> dict[str, Any]:
    """Inline ``$defs``/``$ref``, unwrap nullable ``anyOf``, strip risky keys, and cap depth."""
    if isinstance(schema, type) and issubclass(schema, BaseModel):
        raw = schema.model_json_schema()
    elif isinstance(schema, dict):
        raw = dict(schema)
    else:
        raise TypeError("schema must be a dict or Pydantic BaseModel subclass")

    defs: dict[str, Any] = {}
    for def_key in ("$defs", "definitions"):
        if isinstance(raw.get(def_key), dict):
            defs.update(raw[def_key])

    def _walk(node: Any, depth: int, seen_refs: frozenset[str]) -> Any:
        if not isinstance(node, dict):
            return node

        # Resolve local $ref with cycle guard
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/"):
            ref_name = ref.rsplit("/", 1)[-1]
            if ref_name in seen_refs or ref_name not in defs:
                return {"type": "object", "additionalProperties": False}
            merged = dict(defs[ref_name])
            for k, v in node.items():
                if k != "$ref":
                    merged[k] = v
            return _walk(merged, depth, seen_refs | {ref_name})

        # Unwrap nullable anyOf: [T, {"type": "null"}]
        if isinstance(node.get("anyOf"), list):
            branches = node["anyOf"]
            non_null = [b for b in branches if isinstance(b, dict) and b.get("type") != "null"]
            if len(non_null) == 1:
                resolved = _walk(non_null[0], depth, seen_refs)
                if isinstance(resolved, dict):
                    for k, v in node.items():
                        if k not in {"anyOf", "$defs", "definitions"} and k not in _STRIP_SCHEMA_KEYS:
                            resolved.setdefault(k, v)
                return resolved

        cleaned: dict[str, Any] = {}
        for k, v in node.items():
            if k in _STRIP_SCHEMA_KEYS or k in {"$defs", "definitions"}:
                continue
            cleaned[k] = v

        node_type = cleaned.get("type")
        if isinstance(node_type, list):
            non_null_t = [t for t in node_type if t != "null"]
            if len(non_null_t) == 1:
                cleaned["type"] = non_null_t[0]

        is_obj = cleaned.get("type") == "object" or "properties" in cleaned
        is_arr = cleaned.get("type") == "array" or "items" in cleaned

        if depth >= max_depth and (is_obj or is_arr):
            if is_arr:
                return {"type": "array", "items": {"type": "string"}}
            return {"type": "object", "additionalProperties": False}

        if is_obj:
            cleaned["type"] = "object"
            cleaned["additionalProperties"] = False
            props = cleaned.get("properties")
            if isinstance(props, dict):
                cleaned["properties"] = {
                    str(pk): _walk(pv, depth + 1, seen_refs) for pk, pv in props.items()
                }
            if isinstance(cleaned.get("required"), list):
                cleaned["required"] = [str(r) for r in cleaned["required"]]
            elif isinstance(cleaned.get("properties"), dict):
                cleaned["required"] = list(cleaned["properties"].keys())
        elif is_arr:
            cleaned["type"] = "array"
            if isinstance(cleaned.get("items"), dict):
                cleaned["items"] = _walk(cleaned["items"], depth, seen_refs)

        return cleaned

    result = _walk(raw, 0, frozenset())
    return result if isinstance(result, dict) else {"type": "object", "additionalProperties": False}


def _schema_skeleton_summary(norm_schema: dict[str, Any] | None) -> str:
    if not isinstance(norm_schema, dict):
        return "{}"
    props = norm_schema.get("properties")
    if isinstance(props, dict):
        summary = {
            k: (v.get("type", "any") if isinstance(v, dict) else "any")
            for k, v in props.items()
        }
        return json.dumps(summary, ensure_ascii=False)[:800]
    return json.dumps({"type": norm_schema.get("type", "object")}, ensure_ascii=False)[:800]


def _build_mode_ladder(
    *,
    binding: str | None,
    model: str | None,
    base_url: str | None,
    norm_schema: dict[str, Any] | None,
    purpose: str,
    max_depth: int,
) -> list[StructuredOutputMode]:
    b_low = (binding or "").strip().lower()
    candidates: list[StructuredOutputMode] = []
    if b_low == "ollama":
        if norm_schema is not None:
            candidates.append("ollama_format_schema")
        candidates.append("json_object")
    elif b_low == "llama_cpp":
        if norm_schema is not None:
            candidates.append("json_schema")
            if is_portable_gbnf_eligible(norm_schema, purpose=purpose, max_depth=max_depth):
                candidates.append("llama_cpp_gbnf")
        candidates.append("json_object")
    else:
        if norm_schema is not None:
            candidates.append("json_schema")
        candidates.append("json_object")

    filtered: list[StructuredOutputMode] = []
    for mode in candidates:
        cache_mode = "json_schema" if mode == "ollama_format_schema" else mode
        if is_response_format_disabled_at_runtime(
            binding, model, mode=cache_mode, base_url=base_url
        ):
            continue
        if mode in {"json_schema", "ollama_format_schema", "json_object"}:
            if binding and not supports_response_format(
                binding, model, mode=cache_mode, base_url=base_url
            ):
                continue
        filtered.append(mode)

    if "prompt_only" not in filtered:
        filtered.append("prompt_only")
    return filtered


def _mode_request_kwargs(
    mode: StructuredOutputMode,
    *,
    norm_schema: dict[str, Any] | None,
    purpose: str,
    max_depth: int,
) -> dict[str, Any]:
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", purpose or "structured_output")[:48] or "structured_output"
    if mode in {"json_schema", "ollama_format_schema"} and norm_schema is not None:
        return {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": safe_name, "strict": True, "schema": norm_schema},
            }
        }
    if mode == "llama_cpp_gbnf" and norm_schema is not None:
        grammar = compile_json_schema_to_gbnf(norm_schema, max_depth=max_depth)
        return {"extra_body": {"grammar": grammar}}
    if mode == "json_object":
        return {"response_format": {"type": "json_object"}}
    return {}


def _is_constrained_400_error(exc: Exception) -> bool:
    if is_response_format_unsupported(exc):
        return True
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    txt = error_text(exc)
    if status == 400 and any(
        tok in txt for tok in ("response_format", "json_schema", "json_object", "grammar", "format", "schema")
    ):
        return True
    return "grammar" in txt and ("unsupported" in txt or "invalid" in txt or "not supported" in txt)


def _validate_parsed(
    raw_text: str,
    *,
    schema: dict[str, Any] | type[BaseModel] | None,
    norm_schema: dict[str, Any] | None,
) -> tuple[bool, Any, str | None]:
    parsed = parse_json_response(raw_text, fallback=None)
    if parsed is None:
        return False, None, "Failed to parse JSON payload from response"
    if isinstance(schema, type) and issubclass(schema, BaseModel):
        try:
            validated = schema.model_validate(parsed)
            return True, validated.model_dump(), None
        except ValidationError as err:
            return False, None, str(err)[:400]
    if isinstance(norm_schema, dict):
        expected_type = norm_schema.get("type")
        if expected_type == "object":
            if not isinstance(parsed, dict):
                return False, None, f"Expected JSON object, got {type(parsed).__name__}"
            missing = [
                k for k in (norm_schema.get("required") or []) if k not in parsed
            ]
            if missing:
                return False, None, f"Missing required fields: {', '.join(missing[:6])}"
        elif expected_type == "array" and not isinstance(parsed, list):
            return False, None, f"Expected JSON array, got {type(parsed).__name__}"
    return True, parsed, None


def _build_repair_prompt(
    *,
    raw_text: str,
    validation_error: str,
    norm_schema: dict[str, Any] | None,
    language: str,
) -> str:
    prompts = load_local_compact_prompts()
    tpl_map = prompts.get("local_repair_template") if isinstance(prompts, dict) else {}
    lang_key = "zh" if str(language or "").lower().startswith("zh") else "en"
    tpl = str(
        (tpl_map or {}).get(lang_key)
        or (tpl_map or {}).get("en")
        or (
            "Fix the invalid JSON below to match the schema. Return ONLY valid JSON.\n"
            "Schema fields: {schema_skeleton}\n"
            "Validation error: {validation_errors}\n"
            "Broken output:\n{broken_snippet}"
        )
    )
    return tpl.format(
        schema_skeleton=_schema_skeleton_summary(norm_schema),
        validation_errors=(validation_error or "Invalid JSON")[:400],
        broken_snippet=(raw_text or "")[:2500],
    )


def _filter_callable_kwargs(fn: Callable[..., Any], payload: dict[str, Any]) -> dict[str, Any]:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return payload
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return payload
    return {k: v for k, v in payload.items() if k in params}


async def _default_async_llm_call(
    *,
    prompt: str,
    system_prompt: str,
    model: str | None,
    binding: str | None,
    base_url: str | None,
    max_tokens: int,
    temperature: float,
    timeout: float,
    reasoning_effort: str | None,
    response_format: dict[str, Any] | None = None,
    extra_body: dict[str, Any] | None = None,
    **_unused: Any,
) -> str:
    from deeptutor.services.llm.factory import complete

    call_kwargs: dict[str, Any] = {
        "prompt": prompt,
        "system_prompt": system_prompt,
        "model": model,
        "binding": binding,
        "base_url": base_url,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if reasoning_effort is not None:
        call_kwargs["reasoning_effort"] = reasoning_effort
    if response_format is not None:
        call_kwargs["response_format"] = response_format
    if extra_body is not None:
        call_kwargs["extra_body"] = extra_body
    return await asyncio.wait_for(complete(**call_kwargs), timeout=timeout)


def _timeout_for_tier(tier: ModelTier, is_reasoning: bool, explicit_timeout: float | None) -> float:
    if explicit_timeout is not None and explicit_timeout > 0:
        return float(explicit_timeout)
    if tier == "frontier":
        return 30.0
    if tier == "mid":
        return 35.0
    return 60.0 if is_reasoning else 45.0


async def generate_structured_json(
    prompt: str,
    *,
    schema: dict[str, Any] | type[BaseModel] | None = None,
    binding: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    system_prompt: str | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    temperature: float = 0.0,
    purpose: str = "",
    metadata: dict[str, Any] | None = None,
    llm_call: Callable[..., Awaitable[str]] | None = None,
    max_repairs: int | None = None,
) -> StructuredOutputResult:
    """Execute the 4-stage constrained structured JSON pipeline asynchronously."""
    meta = metadata if isinstance(metadata, dict) else {}
    language = str(meta.get("language") or "en")
    tier_profile = resolve_model_tier(binding, model, base_url=base_url, metadata=meta)
    eff_max_repairs = tier_profile.max_repairs if max_repairs is None else max(0, int(max_repairs))
    norm_schema = (
        normalize_portable_json_schema(schema, max_depth=tier_profile.max_schema_depth)
        if schema is not None
        else None
    )
    ladder = _build_mode_ladder(
        binding=binding,
        model=model,
        base_url=base_url,
        norm_schema=norm_schema,
        purpose=purpose,
        max_depth=tier_profile.max_schema_depth,
    )
    budget = ThinkBudgetPolicy.resolve_turn_budget(
        prompt,
        binding,
        model,
        task_mode="structured_json",
        requested_max_tokens=max_tokens or (1024 if tier_profile.tier == "local_7b_14b" else 1600),
        base_url=base_url,
        metadata=meta,
        language=language,
    )
    eff_system = system_prompt or "You are a helpful assistant that outputs strictly valid JSON."
    if budget.thinking_guard_hint and budget.thinking_guard_hint not in eff_system:
        eff_system = f"{eff_system}\n{budget.thinking_guard_hint}"
    eff_timeout = _timeout_for_tier(tier_profile.tier, tier_profile.is_reasoning, timeout)

    caller = llm_call or _default_async_llm_call
    mode_used: StructuredOutputMode = ladder[-1]
    raw_text = ""
    last_error: str | None = None
    transport_ok = False

    # Stage 1: Primary call with HTTP 400 mode downgrade (does NOT consume max_repairs)
    for mode in ladder:
        mode_used = mode
        mode_kw = _mode_request_kwargs(
            mode,
            norm_schema=norm_schema,
            purpose=purpose,
            max_depth=tier_profile.max_schema_depth,
        )
        call_payload = {
            "prompt": prompt,
            "system_prompt": eff_system,
            "model": model,
            "binding": binding,
            "base_url": base_url,
            "max_tokens": budget.max_tokens,
            "temperature": temperature,
            "timeout": eff_timeout,
            "reasoning_effort": budget.reasoning_effort,
            "mode": mode,
            **mode_kw,
        }
        try:
            raw_text = str(await caller(**_filter_callable_kwargs(caller, call_payload)) or "")
            transport_ok = True
            break
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            if mode != "prompt_only" and _is_constrained_400_error(exc):
                cache_mode = "json_schema" if mode == "ollama_format_schema" else mode
                disable_response_format_at_runtime(
                    binding, model, mode=cache_mode, base_url=base_url
                )
                continue
            break

    repairs_used = 0
    if transport_ok:
        ok, data, val_err = _validate_parsed(raw_text, schema=schema, norm_schema=norm_schema)
        if ok:
            if model and not meta.get("skip_circuit_breaker"):
                get_model_tier_circuit_breaker().record(binding, base_url, model, success=True)
            return StructuredOutputResult(
                ok=True,
                data=data,
                model=str(model or ""),
                raw_text=raw_text,
                mode_used=mode_used,
                repairs_used=0,
                used_fallback=False,
                error=None,
                tier=tier_profile.tier,
            )
        last_error = val_err

        # Stage 2: Single-round low-token repair
        off_effort = ThinkBudgetPolicy.lowest_non_thinking_effort(binding, model)
        repair_kw = _mode_request_kwargs(
            mode_used,
            norm_schema=norm_schema,
            purpose=purpose,
            max_depth=tier_profile.max_schema_depth,
        )
        while repairs_used < eff_max_repairs:
            repairs_used += 1
            repair_prompt = _build_repair_prompt(
                raw_text=raw_text,
                validation_error=last_error or "Invalid JSON",
                norm_schema=norm_schema,
                language=language,
            )
            repair_payload = {
                "prompt": repair_prompt,
                "system_prompt": "Return strictly valid JSON only.",
                "model": model,
                "binding": binding,
                "base_url": base_url,
                "max_tokens": min(budget.max_tokens, 600 if not tier_profile.is_reasoning else 1024),
                "temperature": 0.0,
                "timeout": eff_timeout,
                "reasoning_effort": off_effort,
                "mode": mode_used,
                **repair_kw,
            }
            try:
                raw_text = str(
                    await caller(**_filter_callable_kwargs(caller, repair_payload)) or ""
                )
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                break
            ok, data, val_err = _validate_parsed(raw_text, schema=schema, norm_schema=norm_schema)
            if ok:
                if model and not meta.get("skip_circuit_breaker"):
                    get_model_tier_circuit_breaker().record(binding, base_url, model, success=True)
                return StructuredOutputResult(
                    ok=True,
                    data=data,
                    model=str(model or ""),
                    raw_text=raw_text,
                    mode_used=mode_used,
                    repairs_used=repairs_used,
                    used_fallback=False,
                    error=None,
                    tier=tier_profile.tier,
                )
            last_error = val_err

    # Stage 3: Fallback telemetry
    if model and not meta.get("skip_circuit_breaker"):
        get_model_tier_circuit_breaker().record(binding, base_url, model, success=False)
    return StructuredOutputResult(
        ok=False,
        data=None,
        model=str(model or ""),
        raw_text=raw_text,
        mode_used=mode_used,
        repairs_used=repairs_used,
        used_fallback=True,
        error=last_error or "Structured output generation failed",
        tier=tier_profile.tier,
    )


def generate_structured_json_sync(
    prompt: str,
    *,
    schema: dict[str, Any] | type[BaseModel] | None = None,
    binding: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    system_prompt: str | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    temperature: float = 0.0,
    purpose: str = "",
    metadata: dict[str, Any] | None = None,
    sync_llm_call: Callable[..., str] | None = None,
    max_repairs: int | None = None,
) -> StructuredOutputResult:
    """Synchronous wrapper for :func:`generate_structured_json`."""
    async_adapter: Callable[..., Awaitable[str]] | None = None
    if sync_llm_call is not None:

        async def _wrapped(**kwargs: Any) -> str:
            return sync_llm_call(**_filter_callable_kwargs(sync_llm_call, kwargs))

        async_adapter = _wrapped

    coro = generate_structured_json(
        prompt,
        schema=schema,
        binding=binding,
        model=model,
        base_url=base_url,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        timeout=timeout,
        temperature=temperature,
        purpose=purpose,
        metadata=metadata,
        llm_call=async_adapter,
        max_repairs=max_repairs,
    )
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


__all__ = [
    "StructuredOutputMode",
    "StructuredOutputResult",
    "generate_structured_json",
    "generate_structured_json_sync",
    "normalize_portable_json_schema",
]
