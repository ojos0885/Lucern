"""Account and provider boundaries exercised through the same selectors as application calls."""

from types import SimpleNamespace

import pytest


def test_member_helper_inherits_granted_model_without_loading_admin_task_credentials(monkeypatch):
    from deeptutor.multi_user import context, model_access
    from deeptutor.services.llm import config
    from deeptutor.services.model_selection import runtime, tasks

    user = SimpleNamespace(is_admin=False, id="learner-a")
    monkeypatch.setattr(context, "get_current_user_or_none", lambda: user)
    selection = {"profile_id": "assigned", "model_id": "lesson"}
    monkeypatch.setattr(model_access, "allowed_llm_options", lambda: {"active": selection})
    resolved = object()
    selected = []

    def resolve(ref):
        selected.append(ref)
        return resolved

    monkeypatch.setattr(runtime, "resolve_llm_config_for_selection", resolve)
    with tasks.task_llm_scope(tasks.TaskKind.NOTEBOOK_SUMMARY) as override:
        assert override is None
        assert config.get_llm_config() is resolved
        assert selected == [selection]
    monkeypatch.setattr(model_access, "allowed_llm_options", lambda: {"active": None})
    with pytest.raises(PermissionError):
        config.get_llm_config()


def test_one_connection_cools_down_all_of_its_profiles_for_only_its_owner():
    from deeptutor.services.model_router.policy import ModelReference, ModelRouter, Strategy, Tier

    router = ModelRouter(clock=lambda: 12)
    profiles = [
        ModelReference(name, "m", Tier.BALANCED, linked_provider_id="connection:upstream")
        for name in ("math", "reading")
    ]
    alternate = ModelReference("local", "m", Tier.LOCAL, local=True)

    def options(owner):
        return router.plan(
            owner=owner,
            session_id="study",
            strategy=Strategy.SMART_SAVER,
            task="chat",
            primary=profiles[0],
            candidates=[*profiles, alternate],
        ).attempts

    router.transient_failure("a", "connection:upstream", retry_after=60)
    assert options("a") == (alternate,)
    assert all(ref in options("b") for ref in profiles)
