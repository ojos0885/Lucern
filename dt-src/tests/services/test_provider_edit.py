"""Upgrade compatibility and provider-scoped saves on real catalog files."""

from copy import deepcopy

import pytest

from deeptutor.services.config.model_catalog import ModelCatalogService, redact_catalog_secrets
from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
from deeptutor.services.settings.provider_edit import merge_provider_edit


def legacy(tmp_path):
    store = ModelCatalogService(tmp_path / "model_catalog.json")
    catalog = store.load()
    catalog["future_extension"] = {"keep": True}
    for service in ("llm", "task", "embedding"):
        catalog["services"][service].update(
            {
                "active_profile_id": service + "-first",
                "active_model_id": service + "-model",
                "profiles": [
                    {
                        "id": service + "-first",
                        "name": "My account",
                        "binding": "custom",
                        "api_key": "test-old-key",
                        "base_url": "https://example.invalid/v1",
                        "extra_headers": {"X-Account": "test-secret-header"},
                        "future_profile": [1, 2],
                        "models": [
                            {
                                "id": service + "-model",
                                "model": "existing-model",
                                "context_window": "65536",
                                "future_model": {"temperature": 0.3},
                            }
                        ],
                    }
                ],
            }
        )
    return store, store.save(catalog)


def test_old_catalog_round_trip_keeps_all_configuration(tmp_path):
    store, current = legacy(tmp_path)
    original = deepcopy(current)
    profile = redact_catalog_secrets(current)["services"]["llm"]["profiles"][0]
    merged = merge_provider_edit(current, "llm", profile)
    assert store.save(merged) == original
    assert store.load() == original
    assert current == original


def test_save_one_provider_keeps_siblings_other_services_and_unknown_fields(tmp_path):
    store, current = legacy(tmp_path)
    sibling = deepcopy(current["services"]["llm"]["profiles"][0])
    sibling["id"] = "second-account"
    sibling["models"][0]["id"] = "second-model"
    current["services"]["llm"]["profiles"].append(sibling)
    current = store.save(current)
    changed = redact_catalog_secrets(current)["services"]["llm"]["profiles"][1]
    changed["models"][0]["model"] = "new-model"
    result = store.save(merge_provider_edit(current, "llm", changed))
    assert result["services"]["llm"]["active_profile_id"] == "llm-first"
    assert result["services"]["llm"]["profiles"][0] == current["services"]["llm"]["profiles"][0]
    assert result["services"]["task"] == current["services"]["task"]
    assert result["services"]["embedding"] == current["services"]["embedding"]
    assert result["future_extension"] == current["future_extension"]
    assert result["services"]["llm"]["profiles"][1]["extra_headers"] == sibling["extra_headers"]


def test_saved_draft_key_wins_and_shared_key_updates_existing_connection(tmp_path):
    store, current = legacy(tmp_path)
    current["connections"] = [
        {
            "id": "account",
            "provider": "custom",
            "name": "Account",
            "api_key": "test-live",
            "base_url": "",
        }
    ]
    for service in ("llm", "embedding"):
        current["services"][service]["profiles"][0]["connection_id"] = "account"
    current = store.save(current)
    parked = deepcopy(current)
    parked["connections"][0]["api_key"] = "test-rotated"
    public = redact_catalog_secrets(parked)
    merged = merge_provider_edit(
        current,
        "llm",
        public["services"]["llm"]["profiles"][0],
        connection=public["connections"][0],
        stored_draft=parked,
    )
    result = store.save(merged)
    assert result["connections"][0]["api_key"] == "test-rotated"
    for service in ("llm", "embedding"):
        assert result["services"][service]["profiles"][0]["api_key"] == "test-rotated"
        assert (
            result["services"][service]["active_model_id"]
            == current["services"][service]["active_model_id"]
        )


def test_unrelated_connection_cannot_be_updated(tmp_path):
    _, current = legacy(tmp_path)
    with pytest.raises(ValueError, match="connection"):
        merge_provider_edit(
            current, "llm", current["services"]["llm"]["profiles"][0], connection={"id": "other"}
        )


def test_task_reference_reuses_credentials_and_keeps_legacy_models(tmp_path):
    store, current = legacy(tmp_path)
    before = deepcopy(current["services"]["task"]["profiles"])
    task = current["services"]["task"]
    task["mode"] = "reference"
    task["selection"] = {"profile_id": "llm-first", "model_id": "llm-model"}
    current["services"]["llm"]["profiles"][0]["api_key"] = "test-new-credential"
    saved = store.save(current)
    config = resolve_llm_runtime_config(saved, service=store, service_name="task")
    assert config.api_key == "test-new-credential"
    assert saved["services"]["task"]["profiles"] == before
    task["mode"] = "inherit"
    from deeptutor.services.model_selection.tasks import task_service_configured

    assert not task_service_configured(current)
    assert store.save(current)["services"]["task"]["profiles"] == before


@pytest.mark.asyncio
async def test_provider_api_preserves_other_saved_drafts_and_restores_draft_secret(
    tmp_path, monkeypatch
):
    import contextlib

    from deeptutor.api.routers.settings_domains import catalog as settings_catalog
    from deeptutor.api.routers.settings_domains import common as settings_common
    from deeptutor.api.routers.settings_domains import diagnostics as settings_diagnostics
    from deeptutor.services.config.settings_draft import SettingsDraftService

    store, current = legacy(tmp_path)
    drafts = SettingsDraftService(tmp_path / "draft.json")
    parked = deepcopy(current)
    parked["services"]["llm"]["profiles"][0]["api_key"] = "test-draft-key"
    parked["services"]["embedding"]["profiles"][0]["models"][0]["model"] = "unsaved-embedding"
    drafts.save({"catalog": parked, "extensions": {"appearance": {"preserved": True}}})
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(settings_common, "get_model_catalog_service", lambda: store)
    monkeypatch.setattr(settings_common, "get_settings_draft_service", lambda: drafts)
    monkeypatch.setattr(settings_catalog, "_runtime_catalog_write", contextlib.nullcontext)
    profile = redact_catalog_secrets(parked)["services"]["llm"]["profiles"][0]
    profile["models"][0]["model"] = "edited-model"
    result = await settings_catalog.apply_provider_edit(
        settings_catalog.ProviderEditPayload(service="llm", profile=profile)
    )
    assert result["catalog"]["services"]["llm"]["profiles"][0]["api_key"] == "***"
    assert store.load()["services"]["llm"]["profiles"][0]["api_key"] == "test-draft-key"
    assert store.load()["services"]["embedding"] == current["services"]["embedding"]
    assert (
        drafts.load()["catalog"]["services"]["embedding"]["profiles"][0]["models"][0]["model"]
        == "unsaved-embedding"
    )
    assert drafts.load()["extensions"] == {"appearance": {"preserved": True}}


@pytest.mark.asyncio
async def test_model_probe_uses_draft_key_without_saving_or_changing_default(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from deeptutor.api.routers.settings_domains import catalog as settings_catalog
    from deeptutor.api.routers.settings_domains import common as settings_common
    from deeptutor.api.routers.settings_domains import diagnostics as settings_diagnostics
    from deeptutor.services.config.settings_draft import SettingsDraftService

    store, current = legacy(tmp_path)
    drafts = SettingsDraftService(tmp_path / "draft.json")
    parked = deepcopy(current)
    parked["services"]["task"]["profiles"][0]["api_key"] = "test-new-task-key"
    drafts.save({"catalog": parked})
    received = []
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(settings_common, "get_model_catalog_service", lambda: store)
    monkeypatch.setattr(settings_common, "get_settings_draft_service", lambda: drafts)
    monkeypatch.setattr(
        settings_diagnostics,
        "get_config_test_runner",
        lambda: SimpleNamespace(
            start=lambda service, catalog: (
                received.append((service, catalog)) or SimpleNamespace(id="test-run")
            )
        ),
    )
    await settings_diagnostics.start_service_test(
        "task", settings_common.CatalogPayload(catalog=redact_catalog_secrets(parked))
    )
    assert received[0][0] == "task"
    assert received[0][1]["services"]["task"]["profiles"][0]["api_key"] == "test-new-task-key"
    assert store.load() == current


@pytest.mark.asyncio
async def test_task_choice_rejects_missing_reference_without_writing(tmp_path, monkeypatch):
    from fastapi import HTTPException

    from deeptutor.api.routers.settings_domains import catalog as settings_catalog
    from deeptutor.api.routers.settings_domains import common as settings_common
    from deeptutor.api.routers.settings_domains import diagnostics as settings_diagnostics
    from deeptutor.services.config.settings_draft import SettingsDraftService

    store, current = legacy(tmp_path)
    drafts = SettingsDraftService(tmp_path / "draft.json")
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(settings_common, "get_model_catalog_service", lambda: store)
    monkeypatch.setattr(settings_common, "get_settings_draft_service", lambda: drafts)
    task = deepcopy(current["services"]["task"])
    task.update(mode="reference", selection={"profile_id": "not-saved", "model_id": "missing"})
    with pytest.raises(HTTPException) as error:
        await settings_catalog.apply_catalog_service(
            settings_catalog.CatalogServicePayload(service="task", config=task)
        )
    assert error.value.status_code == 400
    assert store.load() == current


def test_partial_edit_preserves_models_extensions_and_fresh_live_fields(tmp_path):
    store, initial = legacy(tmp_path)
    before = initial["services"]["llm"]["profiles"][0]
    patch = {"id": before["id"], "label": "Renamed"}
    preview = merge_provider_edit(initial, "llm", patch)
    patch["models"] = []  # A caller mutating its payload later cannot expand the edit.
    store.update(lambda c: c["services"]["llm"]["profiles"][0].update(name="Newer name"))
    saved = store.save(preview)["services"]["llm"]["profiles"][0]
    assert saved == {**before, "name": "Newer name", "label": "Renamed"}
    assert type(deepcopy(preview)) is dict


def test_explicit_empty_values_are_not_treated_as_omitted(tmp_path):
    store, current = legacy(tmp_path)
    patch = {"id": "llm-first", "models": [], "api_key": "", "extra_headers": {}}
    saved = store.save(merge_provider_edit(current, "llm", patch))
    changed = saved["services"]["llm"]["profiles"][0]
    assert all(changed[k] == value for k, value in patch.items())
    assert changed["future_profile"] == [1, 2]


def test_switch_connection_does_not_restore_the_old_owner(tmp_path):
    store, current = legacy(tmp_path)
    current["connections"] = [
        {"id": key, "provider": "custom", "api_key": "fixture-" + key}
        for key in ("one", "two")
    ]
    current["services"]["llm"]["profiles"][0]["connection_id"] = "one"
    current = store.save(current)
    patch = {"id": "llm-first", "connection_id": "two", "api_key": "***"}
    link = {"id": "two", "name": "Second", "api_key": "***"}
    proposed = merge_provider_edit(current, "llm", patch, connection=link, stored_draft=current)
    saved = store.save(proposed)
    profile = saved["services"]["llm"]["profiles"][0]
    assert profile["connection_id"] == "two"
    assert profile["api_key"] == current["connections"][1]["api_key"]
    assert saved["connections"][0] == current["connections"][0]
    assert profile["models"] == current["services"]["llm"]["profiles"][0]["models"]


@pytest.mark.parametrize(
    "patch",
    [
        {"id": "new", "api_key": "***"},
        {"id": "llm-first", "binding": "other", "api_key": "***"},
        {"id": "llm-first", "base_url": "https://other.invalid", "api_key": "***"},
        {"id": "llm-first", "base_url": "https://other.invalid"},
    ],
)
def test_unmatched_credentials_are_never_inherited(tmp_path, patch):
    store, current = legacy(tmp_path)
    with pytest.raises(ValueError, match="credentials"):
        merge_provider_edit(current, "llm", patch)
    assert store.load() == current


@pytest.mark.asyncio
@pytest.mark.parametrize("has_extensions", [False, True])
async def test_provider_route_rejects_stale_draft_clear_or_save(
    tmp_path, monkeypatch, has_extensions
):
    import contextlib

    from deeptutor.api.routers.settings_domains import catalog as routes
    from deeptutor.api.routers.settings_domains import common
    from deeptutor.core.errors import AccessError
    from deeptutor.services.config.settings_draft import SettingsDraftService

    store, _ = legacy(tmp_path)
    drafts = SettingsDraftService(tmp_path / "draft.json")
    monkeypatch.setattr("deeptutor.services.config.settings_draft._now", lambda: "same-second")
    if has_extensions:
        drafts.save({"extensions": {"future": "first"}})
    monkeypatch.setattr(common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(common, "get_model_catalog_service", lambda: store)
    monkeypatch.setattr(common, "get_settings_draft_service", lambda: drafts)
    monkeypatch.setattr(routes, "_runtime_catalog_write", contextlib.nullcontext)
    apply = store.apply

    def apply_then_concurrent_draft(proposal):
        result = apply(proposal)
        # A second client advances the same file before this request's cleanup.
        SettingsDraftService(drafts.path).save({"extensions": {"future": "newer"}})
        return result

    monkeypatch.setattr(store, "apply", apply_then_concurrent_draft)
    with pytest.raises(AccessError) as error:
        await routes.apply_provider_edit(
            routes.ProviderEditPayload(service="llm", profile={"id": "llm-first", "label": "Done"})
        )
    assert error.value.status_code == 409
    assert drafts.load()["extensions"] == {"future": "newer"}
    assert store.load()["services"]["llm"]["profiles"][0]["label"] == "Done"


@pytest.mark.asyncio
async def test_two_provider_route_calls_with_the_same_snapshot_both_survive(tmp_path, monkeypatch):
    import asyncio
    import contextlib
    from threading import Barrier

    from deeptutor.api.routers.settings_domains import catalog as routes
    from deeptutor.api.routers.settings_domains import common
    from deeptutor.services.config.settings_draft import SettingsDraftService

    store, current = legacy(tmp_path)
    drafts = SettingsDraftService(tmp_path / "draft.json")
    monkeypatch.setattr(common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(common, "get_model_catalog_service", lambda: store)
    monkeypatch.setattr(common, "get_settings_draft_service", lambda: drafts)
    monkeypatch.setattr(routes, "_runtime_catalog_write", contextlib.nullcontext)
    apply = store.apply
    ready = Barrier(2, timeout=10)

    def commit(proposal):
        ready.wait()
        return apply(proposal)

    monkeypatch.setattr(store, "apply", commit)
    names = ("llm", "embedding")
    await asyncio.gather(
        *(
            routes.apply_provider_edit(
                routes.ProviderEditPayload(
                    service=name, profile={"id": name + "-first", "label": name}
                )
            )
            for name in names
        )
    )
    saved = store.load()
    for name in names:
        profile = saved["services"][name]["profiles"][0]
        assert profile["label"] == name
        assert profile["models"] == current["services"][name]["profiles"][0]["models"]


def test_stale_rename_after_provider_removal_cannot_resurrect_it(tmp_path):
    from deeptutor.core.errors import AccessError

    store, saved = legacy(tmp_path)
    pending = merge_provider_edit(saved, "llm", {"id": "llm-first", "label": "Late"})
    store.update(lambda catalog: catalog["services"]["llm"]["profiles"].clear())
    with pytest.raises(AccessError) as conflict:
        store.apply(pending)
    assert conflict.value.status_code == 409
    assert not store.load()["services"]["llm"]["profiles"]
