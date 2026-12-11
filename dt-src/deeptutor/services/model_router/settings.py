"""Store routing choices under the authenticated account's settings root."""

from deeptutor.multi_user.paths import get_owner_path_service
from deeptutor.services.llm.attribution import safe_identifier
from deeptutor.services.settings.provider_funds_store import FundsConflict, read_store, update_store

from .policy import Strategy, Tier


def _path():
    return get_owner_path_service().get_user_root() / "routing_policy.json"


def _validated(value):
    raw_strategy = value.get("strategy")
    if raw_strategy is None and value.get("free_failover_enabled") is True:
        strategy = Strategy.FREE_FAILOVER
    else:
        strategy = Strategy(raw_strategy if raw_strategy is not None else "single")
    tasks = value.get("tasks", {})
    models = value.get("models", [])
    if (
        not isinstance(tasks, dict)
        or not isinstance(models, list)
        or len(tasks) > 200
        or len(models) > 200
    ):
        raise ValueError("invalid_routing_policy")
    if any(not safe_identifier(task) for task in tasks):
        raise ValueError("invalid_task")
    pins = {}
    for model in models:
        profile = safe_identifier(model.get("profile_id"))
        name = safe_identifier(model.get("model_id"))
        if not profile or not name or (profile, name) in pins:
            raise ValueError("invalid_model_reference")
        pins[profile, name] = Tier(model["tier"]).value
    return {
        "strategy": strategy.value,
        "tasks": {key: Tier(tier).value for key, tier in tasks.items()},
        "models": [{"profile_id": k[0], "model_id": k[1], "tier": v} for k, v in pins.items()],
    }


def get_policy():
    entries = read_store(_path())["entries"]
    return {"version": entries.get("version", 0), **_validated(entries)}


def set_policy(value, *, expected_version):
    validated = _validated(value)

    def save(store):
        version = store["entries"].get("version", 0)
        if version != expected_version:
            raise FundsConflict("routing_policy_changed")
        store["entries"] = {"version": version + 1, **validated}

    return update_store(_path(), save)["entries"]
