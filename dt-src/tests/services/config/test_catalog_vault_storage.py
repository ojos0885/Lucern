"""Storage contracts for catalog, draft and whole-file credential rewrites."""

from copy import deepcopy
import json

import pytest

from deeptutor.services.config.model_catalog import (
    CatalogCredentialOriginError,
    ModelCatalogService,
)
from deeptutor.services.config.settings_draft import SettingsDraftService, redact_draft
from deeptutor.utils import secret_box
from deeptutor.utils.secrets_vault import (
    PREFIX,
    REDACTED,
    SecretsVault,
    SecretUnavailable,
    get_vault,
)


@pytest.fixture
def storage(tmp_path, monkeypatch):
    for name in (
        "DEEPTUTOR_VAULT_STDIN",
        "LUCERN_VAULT_KEY",
        "LUCERN_VAULT_PASSPHRASE_FILE",
        "LUCERN_VAULT_KEY_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "workspace"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(home / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault/kek.json"))
    get_vault().add_passphrase_slot("original fixture passphrase")
    folder = home / "data/user/settings"
    return ModelCatalogService(folder / "model_catalog.json"), SettingsDraftService(
        folder / "settings_draft.json"
    )


def connection(name, secret):
    return {
        "id": name,
        "name": name,
        "binding": "openai",
        "base_url": "https://same.example/v1",
        "api_key": secret,
        "extra_headers": {"Authorization": "header fixture " + name},
    }


def test_locked_catalog_preserves_credentials_by_stable_id_and_rejects_provider_rebinding(storage):
    service, _ = storage
    one, two = connection("first", "credential-one"), connection("second", "credential-two")
    catalog = service.load()
    catalog["connections"] = [one, two]
    service.save(catalog)
    original = json.loads(service.path.read_text())
    get_vault().lock()
    opened = service.load()
    assert all(c["api_key"] == "" for c in opened["connections"])
    opened["connections"].reverse()
    opened["connections"][0]["name"] = "renamed"
    service.save(opened)
    retained = json.loads(service.path.read_text())["connections"]
    for new, old in zip(retained, reversed(original["connections"]), strict=True):
        assert new["id"] == old["id"]
        assert new["api_key"] == old["api_key"] and new["extra_headers"] == old["extra_headers"]
    changed = deepcopy(opened)
    changed["connections"][0]["base_url"] = "https://new.example/v1"
    before = service.path.read_bytes()
    with pytest.raises(CatalogCredentialOriginError):
        service.save(changed)
    assert service.path.read_bytes() == before


def test_draft_protects_all_extensions_and_keeps_owner_apply_values(storage):
    _, draft = storage
    ext = {
        "mineru": {"api_token": ["first fixture", "second fixture"]},
        "remote": {
            "redis_url": "redis://:fixture-password@localhost:6379",
            "send_key": "fixture-send-key",
            "webhook_url": "https://hooks.example/fixture",
            "plain_url": "https://safe.example/",
        },
    }
    draft.save({"catalog": None, "extensions": ext})
    protected = json.loads(draft.path.read_text())["extensions"]
    assert all(value.startswith(PREFIX) for value in protected["mineru"]["api_token"])
    for field in ("redis_url", "send_key", "webhook_url"):
        token = protected["remote"][field]
        assert token.startswith(PREFIX)
        with pytest.raises(SecretUnavailable):
            get_vault().unseal(token, aad_scope="model_catalog")
    assert protected["remote"]["plain_url"] == ext["remote"]["plain_url"]
    assert redact_draft(draft.load())["extensions"] == ext
    raw = json.loads(draft.path.read_text())
    raw["extensions"]["remote"]["send_key"] = REDACTED
    draft.path.write_text(json.dumps(raw), encoding="utf8")
    restored = draft.load()
    assert restored["extensions"]["remote"]["send_key"] == ""
    get_vault().lock()
    restored = draft.load()
    restored["extensions"]["remote"]["plain_url"] = "https://updated.example"
    draft.save(restored)
    retained = json.loads(draft.path.read_text())["extensions"]
    assert retained["remote"]["send_key"] == REDACTED
    assert retained["mineru"]["api_token"] == protected["mineru"]["api_token"]


@pytest.mark.parametrize("migrate", [True, False])
def test_whole_file_publish_aborts_if_another_process_rotates_after_encryption(
    storage, monkeypatch, migrate
):
    service, _ = storage
    path = service.path.parent / "skill_hub_auth.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    initial = "preexisting test credential"
    if migrate:
        path.write_text(initial, encoding="utf8")
    else:
        secret_box.write_protected_text(path, initial)
    retained = path.read_bytes()
    current = get_vault()
    old_kid = current.status()["kid"]
    original = secret_box.seal

    def rotate_after_seal(text, *, aad_scope):
        result = original(text, aad_scope=aad_scope)
        SecretsVault(current.path).reset(
            confirmed=True, expected_kid=old_kid, passphrase="new test passphrase"
        )
        return result

    monkeypatch.setattr(secret_box, "seal", rotate_after_seal)
    with pytest.raises(SecretUnavailable):
        if migrate:
            secret_box.read_protected_text(path)
        else:
            secret_box.write_protected_text(path, "explicit replacement")
    assert path.read_bytes() == retained


def test_new_unidentified_draft_profile_does_not_inherit_a_positional_credential(storage):
    _, draft = storage
    draft.save(
        {
            "catalog": {"connections": [connection("prior-id", "prior fixture key")]},
            "extensions": {},
        }
    )
    draft.save(
        {"catalog": {"connections": [{"name": "New profile", "api_key": "***"}]}, "extensions": {}}
    )
    assert draft.load()["catalog"]["connections"][0]["api_key"] == ""


def test_explicit_removal_of_a_whole_private_record_requires_an_unlocked_vault(storage):
    _, draft = storage
    draft.save(
        {
            "catalog": {"connections": [connection("prior-id", "prior fixture key")]},
            "extensions": {},
        }
    )
    original = draft.path.read_bytes()
    get_vault().lock()
    with pytest.raises(SecretUnavailable):
        draft.clear()
    with pytest.raises(SecretUnavailable):
        draft.save({"catalog": {"connections": []}, "extensions": {}})
    assert draft.path.read_bytes() == original
