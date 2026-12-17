"""Resolve allowed model references and attribute the actual transport for each attempt."""

from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import replace
import sqlite3
from time import time
from typing import Any, Callable

from deeptutor.services.keypool import parse_retry_after
from deeptutor.services.llm.attribution import (
    attribution_for_config,
    call_attribution_scope,
    current_call_attribution,
)
from deeptutor.services.llm.local_concurrency import is_local_llm_target

from .policy import ModelReference, ModelRouter, Strategy, Tier, task_tier
from .settings import get_policy

_router = ModelRouter()
_routing = ContextVar("model_routing_active", default=False)
channel_switched_sink: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar(
    "channel_switched_sink", default=None
)


@contextmanager
def channel_switched_scope(sink: Callable[[dict[str, Any]], None] | None):
    token = channel_switched_sink.set(sink)
    try:
        yield
    finally:
        channel_switched_sink.reset(token)


def _reference(option, tiers):
    profile, model = option["profile_id"], option["model_id"]
    local = is_local_llm_target(option.get("provider"), option.get("base_url"))
    suggested = (
        Tier.LOCAL
        if local
        else Tier.REASONING
        if option.get("declared_reasoning")
        else Tier.BALANCED
    )
    tier = tiers.get((profile, model), suggested)
    from deeptutor.services.llm.capabilities import supports_vision_declared

    vision = option.get("supports_vision")
    if vision is None:
        vision = supports_vision_declared(
            option.get("declared_vision"),
            option.get("provider") or "",
            option.get("model") or model,
        )
    return ModelReference(
        profile, model, tier, local, bool(vision), option.get("linked_provider_id")
    )


def _level():
    from deeptutor.services.llm.usage_ledger import ledger_path
    from deeptutor.services.settings.billing_policy import read_policy

    from .budget import level

    budget = read_policy().get("budget")
    path = ledger_path()
    if not budget or not path.exists():
        return 0
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='usage_rollup_state'"
        ).fetchone():
            return 0
        return level(conn, budget, time())


def _cooldown_error(plan):
    from deeptutor.core.response_languages import current_reply_language
    from deeptutor.services.llm.exceptions import LLMCircuitBreakerError
    from deeptutor.services.llm.turn_errors import failure_text

    delay = getattr(plan, "retry_after_seconds", None)
    failure = LLMCircuitBreakerError(
        failure_text(
            current_reply_language(),
            {"error_code": plan.reason, "retry_after_seconds": delay},
        )
    )
    failure.error_code = plan.reason
    failure.retryable = True
    failure.retry_after_seconds = delay
    return failure


def _transient(exc):
    import httpx

    from deeptutor.services.llm.error_mapping import http_status
    from deeptutor.services.llm.exceptions import LLMProviderTransportError

    if (getattr(exc, "partial_response", False) or getattr(exc, "stream_opened", False)
            or getattr(exc, "retryable", None) is False):
        return False
    status = http_status(exc)
    if status is not None:
        return status in (408, 429) or 500 <= status < 600
    return isinstance(exc, (TimeoutError, httpx.TimeoutException, LLMProviderTransportError))


def _extract_retry_after(exc: Exception) -> float | None:
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is None:
        headers = getattr(getattr(exc, "response", None), "headers", None)
        if headers is None:
            headers = getattr(exc, "headers", None)
        return parse_retry_after(headers)
    try:
        return float(retry_after)
    except (TypeError, ValueError):
        return None


def _emit_channel_switched(
    on_channel_switched: Callable[[dict[str, Any]], None] | None,
    *,
    from_provider: str,
    to_provider: str,
    to_model: str,
    reason: str,
) -> None:
    payload = {
        "type": "channel_switched",
        "from_provider": str(from_provider or ""),
        "to_provider": str(to_provider or ""),
        "to_model": str(to_model or ""),
        "reason": reason,
    }
    for callback in dict.fromkeys(
        cb for cb in (on_channel_switched, channel_switched_sink.get()) if cb is not None
    ):
        try:
            callback(payload)
        except Exception:
            pass


_JSON_TASK_HINTS = (
    "json",
    "extract",
    "router",
    "grade",
    "verify",
    "quiz",
    "card",
    "classify",
    "outline",
)


def apply_model_capability_policy(config, *, task_kind: str = ""):
    """B14 + M10: Wire ``ModelTierProfile`` & ``infer_model_capability_profile()`` into routed LLM configs."""
    model_name = str(getattr(config, "model", "") or "")
    if not model_name:
        return config
    from deeptutor.services.llm.model_tier import ThinkBudgetPolicy, resolve_model_tier
    from deeptutor.services.local_runtime_probe import infer_model_capability_profile

    binding = getattr(config, "binding", None)
    base_url = getattr(config, "effective_url", None) or getattr(config, "base_url", None)
    tier_profile = resolve_model_tier(
        binding,
        model_name,
        base_url=base_url,
        metadata=getattr(config, "metadata", None),
    )
    profile = infer_model_capability_profile(model_name)
    updates: dict = {}
    is_json_task = any(tok in (task_kind or "").lower() for tok in _JSON_TASK_HINTS)
    if (
        is_json_task
        and (tier_profile.disable_thinking_for_json or profile.get("disable_thinking_for_json"))
        and not getattr(config, "reasoning_effort", None)
    ):
        effort = ThinkBudgetPolicy.lowest_non_thinking_effort(binding, model_name)
        if effort:
            updates["reasoning_effort"] = effort
    min_tokens = int(profile.get("min_json_max_tokens") or 0)
    if tier_profile.is_reasoning and is_json_task:
        min_tokens = max(min_tokens, 2048)
    cur_max = getattr(config, "max_tokens", None)
    if is_json_task and isinstance(cur_max, int) and min_tokens > cur_max:
        updates["max_tokens"] = min_tokens
    if updates:
        try:
            return replace(config, **updates)
        except TypeError:
            return config
    return config


async def run_routed(
    primary,
    invoke,
    *,
    interactive=False,
    require_vision=False,
    output_started=None,
    on_channel_switched=None,
):
    """A returned stream belongs to its chosen transport; never replay partial output."""
    explicit = not getattr(primary, "profile_id", None) or not getattr(primary, "model_id", None)
    if _routing.get():
        return await invoke(primary)

    from deeptutor.services.onboarding.trial_quota import invoke_with_trial_quota

    async def attempt(config):
        return await invoke_with_trial_quota(config, invoke, config)

    if explicit:
        task = current_call_attribution().get("task_kind") or "chat"
        primary = apply_model_capability_policy(primary, task_kind=task)
        if not require_vision:
            return await attempt(primary)
        from deeptutor.services.llm.capabilities import supports_vision

        if supports_vision(primary.binding, primary.model):
            return await attempt(primary)
    from deeptutor.multi_user.context import current_account_id, get_current_user_or_none
    from deeptutor.multi_user.model_access import allowed_llm_options, apply_allowed_llm_selection
    from deeptutor.services.llm.metrics import current_operation, current_usage
    from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts
    from deeptutor.services.model_selection.runtime import resolve_llm_config_for_selection

    from .budget import BudgetExceeded

    def _filter_non_admin_fallbacks(cfg):
        raw_fallbacks = getattr(cfg, "fallback_configs", ()) or ()
        if not raw_fallbacks or getattr(cfg, "service_name", None) not in {None, "llm"}:
            return cfg
        user = get_current_user_or_none()
        if user is None or user.is_admin:
            return cfg
        allowed_pairs = {
            (str(opt.get("profile_id") or ""), str(opt.get("model_id") or ""))
            for opt in allowed_llm_options().get("options", []) or []
            if opt.get("profile_id") and opt.get("model_id")
        }
        kept = tuple(
            fb
            for fb in raw_fallbacks
            if (
                str(getattr(fb, "profile_id", None) or ""),
                str(getattr(fb, "model_id", None) or ""),
            )
            in allowed_pairs
        )
        if len(kept) == len(raw_fallbacks):
            return cfg
        try:
            return replace(cfg, fallback_configs=kept)
        except TypeError:
            return cfg

    owner = current_account_id()
    policy = get_policy()
    strategy = Strategy(policy["strategy"])
    level = _level()
    selection = dict(
        profile_id=getattr(primary, "profile_id", None), model_id=getattr(primary, "model_id", None)
    )
    if not explicit and getattr(primary, "service_name", None) in {None, "llm"}:
        apply_allowed_llm_selection(selection)
        primary = _filter_non_admin_fallbacks(primary)
    if (
        strategy == Strategy.SINGLE
        and level < 2
        and not require_vision
        and getattr(primary, "fallback_configs", ())
    ):
        task = current_call_attribution().get("task_kind") or "chat"
        primary = apply_model_capability_policy(primary, task_kind=task)
        tier = task_tier(task)
        marker = _routing.set(True)
        try:
            with call_attribution_scope(tier=tier.value, modality="llm"):
                return await attempt(primary)
        finally:
            _routing.reset(marker)
    if strategy == Strategy.SINGLE and level < 2 and not require_vision:
        task = current_call_attribution().get("task_kind") or "chat"
        primary = apply_model_capability_policy(primary, task_kind=task)
        tier = Tier.VISION if require_vision else task_tier(task)
        ref = ModelReference(
            primary.profile_id,
            primary.model_id,
            tier,
            local=is_local_llm_target(
                getattr(primary, "binding", None),
                getattr(primary, "effective_url", None) or getattr(primary, "base_url", None),
            ),
            supports_vision=False,
            linked_provider_id=getattr(primary, "linked_provider_id", None),
        )
        plan = _router.plan(
            owner=owner, session_id="", task=task, strategy=strategy, primary=ref, candidates=(ref,)
        )
        if plan.reason == "provider_cooldown":
            raise _cooldown_error(plan)
        marker = _routing.set(True)
        try:
            with call_attribution_scope(tier=tier.value, modality="llm"):
                result = await attempt(primary)
        except Exception as exc:
            if _transient(exc) and not (output_started and output_started()):
                _router.transient_failure(
                    owner, ref.circuit_id, retry_after=_extract_retry_after(exc)
                )
            raise
        else:
            _router.succeeded(owner, "", tier, ref)
            return result
        finally:
            _routing.reset(marker)
    options = allowed_llm_options()["options"]
    tiers = {(m["profile_id"], m["model_id"]): Tier(m["tier"]) for m in policy["models"]}
    refs = [_reference(o, tiers) for o in options]
    default = next(
        (r for r in refs if r.key == (selection["profile_id"], selection["model_id"])), None
    )
    if default is None and not explicit:
        # A dedicated task profile is already authorized by its owning resolver.
        if getattr(primary, "service_name", None) != "task":
            raise PermissionError("This model is no longer available to your account")
        from deeptutor.services.llm.capabilities import supports_vision

        binding = primary.binding
        default = ModelReference(
            *selection.values(),
            Tier.FAST,
            is_local_llm_target(
                binding,
                getattr(primary, "effective_url", None) or getattr(primary, "base_url", None),
            ),
            supports_vision(binding, primary.model),
        )
    meta = current_call_attribution()
    task = "vision_ocr" if require_vision else meta.get("task_kind") or "chat"
    collector = current_usage.get() or current_operation.get()
    session = getattr(collector, "session_id", "") or ""
    preferred = default
    if require_vision and (default is None or not default.supports_vision):
        from deeptutor.services.config.runtime_settings import load_document_parsing_settings

        image_selection = (load_document_parsing_settings() or {}).get(
            "image_description_model"
        ) or {}
        image_key = (image_selection.get("profile_id"), image_selection.get("model_id"))
        preferred = next(
            (ref for ref in refs if ref.key == image_key and ref.supports_vision), default
        )
    plan = _router.plan(
        owner=owner,
        session_id=session,
        task=task,
        strategy=strategy,
        primary=preferred,
        candidates=refs,
        override=(
            Tier(policy["tasks"][task]) if task in policy["tasks"] and not require_vision else None
        ),
        budget_level=level,
        interactive=interactive,
    )
    if not plan.attempts:
        if plan.reason == "provider_cooldown":
            raise _cooldown_error(plan)
        if plan.reason == "budget_exceeded":
            raise BudgetExceeded("monthly_budget_exceeded")
        raise ValueError(plan.reason)
    marker = _routing.set(True)
    try:
        failed_providers = set()
        last_failure = None
        prev_ref: ModelReference | None = None
        switch_reason = "transient_error"
        for index, ref in enumerate(plan.attempts):
            if ref.circuit_id in failed_providers:
                continue
            if ref == default:
                config = primary
            else:
                selection = apply_allowed_llm_selection(
                    dict(profile_id=ref.provider_id, model_id=ref.model_id)
                )
                config = resolve_llm_config_for_selection(selection)
            from deeptutor.services.llm.config import (
                preserve_failover_reasoning_effort,
                requires_medium_reasoning_floor,
            )

            if (
                level >= 2
                and index == 0
                and not requires_medium_reasoning_floor(config.model)
                and not getattr(config, "fallback_configs", ())
            ):
                supported = supported_reasoning_efforts(config.binding, config.model)
                effort = next((e for e in ("none", "minimal", "low") if e in supported), None)
                if effort:
                    config = replace(config, reasoning_effort=effort)
            config = apply_model_capability_policy(config, task_kind=task)
            if index > 0:
                config = preserve_failover_reasoning_effort(
                    getattr(primary, "reasoning_effort", None),
                    config,
                )
            if strategy == Strategy.FREE_FAILOVER and index > 0 and prev_ref is not None:
                _emit_channel_switched(
                    on_channel_switched,
                    from_provider=prev_ref.provider_id,
                    to_provider=ref.provider_id,
                    to_model=getattr(config, "model", None) or ref.model_id,
                    reason=switch_reason,
                )
            reason = (
                "free_model_failover"
                if (index and strategy == Strategy.FREE_FAILOVER)
                else ("provider_retry" if index else "budget_downgrade" if level >= 2 else None)
            )
            with call_attribution_scope(
                **{
                    **attribution_for_config(config),
                    "tier": plan.tier.value,
                    "modality": "llm",
                    "selection_origin": "model_router",
                    "fallback_reason": reason,
                }
            ):
                try:
                    result = await attempt(config)
                except Exception as exc:
                    if (output_started and output_started()) or not _transient(exc):
                        raise
                    retry_after = _extract_retry_after(exc)
                    backoff = (30.0, 120.0, 300.0) if strategy == Strategy.FREE_FAILOVER else None
                    _router.transient_failure(
                        owner,
                        ref.circuit_id,
                        retry_after=retry_after,
                        backoff_schedule=backoff,
                    )
                    failed_providers.add(ref.circuit_id)
                    prev_ref = ref
                    status = getattr(exc, "status_code", None) or getattr(
                        getattr(exc, "response", None), "status_code", None
                    )
                    switch_reason = "rate_limited" if status == 429 else "transient_error"
                    last_failure = exc
                else:
                    _router.succeeded(owner, session, plan.tier, ref)
                    return result
        if last_failure is not None:
            raise last_failure
    finally:
        _routing.reset(marker)
