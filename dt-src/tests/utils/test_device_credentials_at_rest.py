import concurrent.futures
import json
import os

import pytest

from deeptutor.multi_user import identity
from deeptutor.services.backup.engine import _redacted_payload
from deeptutor.services.config.model_catalog import ModelCatalogService, redact_catalog_secrets
from deeptutor.utils import secret_box

pytestmark = pytest.mark.usefixtures("unlocked_test_vault")


def test_legacy_signing_identity_survives_migration_and_parallel_start(tmp_path, monkeypatch):
    old, current = tmp_path / "old" / "auth_secret", tmp_path / "auth" / "auth_secret"
    old.parent.mkdir()
    old.write_text("fixture-signing-key", encoding="utf-8")
    monkeypatch.setattr(identity, "migrate_legacy_multi_user_tree", lambda: None)
    monkeypatch.setattr(identity, "LEGACY_SECRET_FILE", old)
    monkeypatch.setattr(identity, "SECRET_FILE", current)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        assert (
            list(pool.map(lambda _: identity.load_or_create_auth_secret(), range(8)))
            == ["fixture-signing-key"] * 8
        )
    assert current.read_text().startswith(secret_box.PREFIX)
    assert "fixture-signing-key" not in current.read_text()
    assert old.read_text().startswith(secret_box.PREFIX)
    assert "fixture-signing-key" not in old.read_text()
    current.write_text(secret_box.PREFIX + "broken envelope!", encoding="utf-8")
    before = current.read_bytes()
    with pytest.raises(secret_box.SecretUnavailable):
        identity.load_or_create_auth_secret()
    assert current.read_bytes() == before


def test_legacy_catalog_migrates_credentials_preserves_settings_and_redacts_exports(tmp_path):
    catalog = {
        "version": 1,
        "services": {
            "llm": {
                "profiles": [
                    {
                        "id": "profile-1",
                        "name": "Visible profile",
                        "binding": "openai",
                        "api_key": "fixture-api-key",
                        "extra_headers": {"X-Organization": "fixture-tenant-value"},
                    }
                ]
            }
        },
    }
    path = tmp_path / "model_catalog.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    service = ModelCatalogService(path)
    loaded = service.load()
    profile = loaded["services"]["llm"]["profiles"][0]
    assert (profile["api_key"], profile["extra_headers"]["X-Organization"]) == (
        "fixture-api-key",
        "fixture-tenant-value",
    )
    assert redact_catalog_secrets(loaded)["services"]["llm"]["profiles"][0]["api_key"] == "***"
    disk = path.read_text(encoding="utf-8")
    assert "Visible profile" in disk
    assert secret_box.PREFIX in disk
    assert "fixture-api-key" not in disk
    assert "fixture-tenant-value" not in disk
    assert ModelCatalogService(path).load() == loaded
    assert path.read_text(encoding="utf-8") == disk  # Successful reads do not re-encrypt.
    clean = _redacted_payload(path, "user/settings/model_catalog.json")
    assert clean and not any(value in clean for value in (b"fixture-", secret_box.PREFIX.encode()))


@pytest.mark.skipif(os.name != "nt", reason="Checks the Windows account SID and DPAPI envelope")
def test_windows_dpapi_and_exact_current_user_file_acl(tmp_path):
    import win32api
    import win32con
    import win32security

    path = tmp_path / "skill_hub_auth.json"
    secret_box.write_protected_text(path, '{"tokens":{"sample":"fixture-token"}}')
    assert path.read_text().startswith(secret_box.PREFIX)
    assert "fixture-token" in secret_box.read_protected_text(path)
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    finally:
        token.Close()
    descriptor = win32security.GetNamedSecurityInfo(
        str(path), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION
    )
    dacl = descriptor.GetSecurityDescriptorDacl()
    assert dacl.GetAceCount() == 1
    assert str(dacl.GetAce(0)[2]) == str(sid)
    assert _redacted_payload(path, "user/settings/skill_hub_auth.json") == b"{}\n"


def test_retired_mcp_private_stores_are_migrated_without_touching_neighbors(tmp_path):
    files = [
        tmp_path / "user-mcp" / "learner.json",
        tmp_path / "user-secrets" / "learner" / "private" / "mcp" / "source.json",
    ]
    for path in files:
        path.parent.mkdir(parents=True)
        path.write_text('{"secret":"fixture-mcp"}', encoding="utf-8")
    neighbor = files[0].with_name("notes.md")
    neighbor.write_text("study notes")
    secret_box.protect_legacy_mcp_files(tmp_path)
    assert all(
        "fixture-mcp" not in path.read_text()
        and "fixture-mcp" in secret_box.read_protected_text(path)
        for path in files
    )
    assert neighbor.read_text() == "study notes"


def test_webdav_read_upgrades_legacy_envelopes_without_changing_settings(tmp_path, monkeypatch):
    from deeptutor.services.practice import webdav_sync

    target = tmp_path / "webdav.json"
    import base64
    import hashlib
    import hmac

    key = webdav_sync._local_machine_key()
    nonce = b"0" * 16
    ciphertext = webdav_sync._decode_legacy_local(b"fixture-password", key, nonce)
    tag = hmac.digest(key, nonce + ciphertext, hashlib.sha256)
    envelope = "enc:local:v1:" + base64.b64encode(nonce + tag + ciphertext).decode()
    assert envelope.startswith("enc:local:v1:")
    target.write_text(json.dumps({"username": "learner", "password": envelope}), encoding="utf-8")
    config = webdav_sync.load_webdav_config_raw(config_path=target)
    assert (config["username"], config["password"]) == ("learner", "fixture-password")
    migrated = target.read_bytes()
    assert secret_box.PREFIX.encode() in migrated and b"fixture-password" not in migrated
    assert webdav_sync.load_webdav_config_raw(config_path=target)["password"] == "fixture-password"
    assert target.read_bytes() == migrated
