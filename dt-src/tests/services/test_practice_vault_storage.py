import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pytest

from deeptutor.services.practice import due_reminders, webdav_sync
from deeptutor.utils.secret_files import ensure_private_file
from deeptutor.utils.secrets_vault import PREFIX, REDACTED, get_vault


def test_locked_and_redacted_fields_survive_nonsecret_changes(tmp_path, isolated_vault_paths):
    vault = get_vault()
    vault.add_passphrase_slot("ephemeral local phrase")
    reminder = tmp_path / "settings/due_reminders.json"
    webdav = reminder.with_name("webdav_sync.json")
    reminder.parent.mkdir()
    hook = vault.seal("https://example.test/a-sample", aad_scope="due_reminders")
    password = vault.seal("local app password", aad_scope="webdav_sync")
    reminder.write_text(json.dumps({"webhook_url": hook}), encoding="utf-8")
    webdav.write_text(json.dumps({"password": password, "base_url": REDACTED}), encoding="utf-8")
    vault.lock()
    assert not due_reminders.save_reminder_config({"enabled": False}, config_path=reminder)["has_webhook"]
    public = webdav_sync.save_webdav_config({"auto_sync": False}, config_path=webdav)
    assert not public["has_password"] and not public["base_url"]
    assert json.loads(reminder.read_text())["webhook_url"] == hook
    disk = json.loads(webdav.read_text())
    assert disk["password"] == password and disk["base_url"] == REDACTED
    assert {item["reason"] for item in vault.status()["issues"]} == {"redacted_backup", "vault_locked"}
    vault.unlock_with_passphrase("ephemeral local phrase")
    assert webdav_sync.load_webdav_config_raw(config_path=webdav)["password"] == "local app password"


def test_webdav_publishes_verified_v2_migration_before_removing_its_key(
    tmp_path, unlocked_test_vault, monkeypatch
):
    target = tmp_path / "settings/webdav_sync.json"
    target.parent.mkdir()
    legacy = target.with_name(".webdav-master.key")
    key, nonce = os.urandom(32), os.urandom(12)
    legacy.write_bytes(key)
    ensure_private_file(legacy)
    plain = b"temporary migration sample"
    old = "enc:local:v2:" + base64.b64encode(
        nonce + AESGCM(key).encrypt(nonce, plain, b"lucern.webdav.local.v2")
    ).decode("ascii")
    url = "https://user:sample@example.test/dav/"
    target.write_text(json.dumps({"password": old, "base_url": url}), encoding="utf-8")
    original = target.read_bytes()

    def fail_write(*args):
        raise PermissionError("simulated write interruption")

    with monkeypatch.context() as patch:
        patch.setattr(webdav_sync, "write_private_text", fail_write)
        with pytest.raises(PermissionError):
            webdav_sync.load_webdav_config_raw(config_path=target)
    assert legacy.read_bytes() == key and target.read_bytes() == original
    raw = webdav_sync.load_webdav_config_raw(config_path=target)
    assert raw["password"] == plain.decode() and raw["base_url"] == url
    assert not legacy.exists()
    result = json.loads(target.read_text())
    assert result["password"].startswith(PREFIX) and result["base_url"].startswith(PREFIX)
    public = webdav_sync.load_webdav_config_public(config_path=target, backup_dir=tmp_path / "backups")
    assert public["base_url"] == "https://***@example.test/dav/"
    webdav_sync.save_webdav_config({"base_url": public["base_url"], "auto_sync": False}, config_path=target)
    assert json.loads(target.read_text())["base_url"] == result["base_url"]
