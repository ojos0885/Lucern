"""Durability, recovery and purpose separation of the local credential vault."""

import base64
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess

import pytest

from deeptutor.utils import secret_box
from deeptutor.utils import secrets_vault as vault


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    home = tmp_path / "workspace"
    path = tmp_path / "private" / "kek.json"
    for name in (
        "LUCERN_VAULT_KEY",
        "LUCERN_VAULT_KEY_FILE",
        "LUCERN_VAULT_PASSPHRASE_FILE",
        "DEEPTUTOR_VAULT_STDIN",
        "LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(home / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(path))
    return path


def test_empty_read_and_status_leave_no_files(isolated):
    service = vault.SecretsVault(isolated)
    assert service.status()["status"] == "unconfigured"
    assert service.read_field("", aad_scope="model_catalog", file="catalog", field="key") == ""
    assert not isolated.parent.exists()
    with pytest.raises(vault.VaultIntegrityError):
        vault.SecretsVault(Path(isolated.parents[1], "workspace/data/kek.json"))


def test_purpose_ciphertext_authenticated_and_verified(isolated):
    service = vault.SecretsVault(isolated)
    status = service.add_passphrase_slot("local test phrase")
    assert status["slots"] == ["passphrase"]
    raw = isolated.read_text()
    assert "local test phrase" not in raw
    token = service.seal("sample-secret-value", aad_scope="runtime_settings:llamaindex")
    assert vault.ciphertext_kid(token) == status["kid"]
    assert "sample-secret-value" not in token and "=" not in token
    assert service.unseal(token, aad_scope="runtime_settings:llamaindex") == "sample-secret-value"
    with pytest.raises(vault.VaultIntegrityError):
        service.unseal(token, aad_scope="model_catalog")
    parts = token.split(":")
    payload = bytearray(base64.urlsafe_b64decode(parts[-1] + "=" * (-len(parts[-1]) % 4)))
    payload[-1] ^= 1
    parts[-1] = base64.urlsafe_b64encode(payload).rstrip(b"=").decode()
    with pytest.raises(vault.VaultIntegrityError):
        service.unseal(":".join(parts), aad_scope="runtime_settings:llamaindex")
    with pytest.raises(ValueError):
        service.seal("test", aad_scope="undefined")
    assert service.live.redact("before sample-secret-value after") == "before [REDACTED] after"
    service.lock()
    assert not service.live.contains("sample-secret-value")
    assert service.status()["status"] == "locked"


def test_new_passphrase_preserves_existing_ciphertext(isolated):
    original = vault.SecretsVault(isolated)
    original.add_passphrase_slot("original test phrase")
    token = original.seal("existing local test credential", aad_scope="model_catalog")
    kid = original.status()["kid"]
    original.add_passphrase_slot("changed test phrase")
    restored = vault.SecretsVault(isolated)
    with pytest.raises(vault.VaultLockedError):
        restored.unlock_with_passphrase("original test phrase")
    assert restored.unlock_with_passphrase("changed test phrase")["kid"] == kid
    assert restored.unseal(token, aad_scope="model_catalog") == "existing local test credential"
    assert (
        restored.seal_field(
            "existing local test credential",
            previous=token,
            supplied=True,
            aad_scope="model_catalog",
            file="catalog",
            field="key",
        )
        == token
    )


def test_external_reset_disables_stale_writer_and_retains_opaque_credentials(isolated):
    old, other = vault.SecretsVault(isolated), vault.SecretsVault(isolated)
    kid = old.add_passphrase_slot("old test phrase")["kid"]
    token = old.seal("previous credential", aad_scope="due_reminders")
    with pytest.raises(vault.VaultConflictError):
        other.reset(confirmed=True, expected_kid="ffffffff", passphrase="new test phrase")
    assert other.reset(confirmed=True, expected_kid=kid, passphrase="new test phrase")["kid"] != kid
    with pytest.raises(vault.SecretUnavailable):
        old.seal("write after external reset", aad_scope="due_reminders")
    assert other.read_field(token, aad_scope="due_reminders", file="reminders", field="hook") == ""
    assert other.registry.issues() == [
        {"file": "reminders", "field": "hook", "reason": "wrong_device"}
    ]
    assert (
        old.seal_field(
            "",
            previous=token,
            supplied=False,
            aad_scope="due_reminders",
            file="reminders",
            field="hook",
        )
        == token
    )
    assert "" == other.read_field(
        vault.REDACTED, aad_scope="due_reminders", file="reminders", field="hook"
    )
    assert other.registry.issues()[0]["reason"] == "redacted_backup"


def test_existing_unreadable_envelope_cannot_create_another_key(isolated):
    original = vault.SecretsVault(isolated)
    original.add_passphrase_slot("only test phrase")
    content = isolated.read_bytes()
    locked = vault.SecretsVault(isolated)
    with pytest.raises(vault.VaultLockedError):
        locked.add_passphrase_slot("not recovery material")
    with pytest.raises(vault.VaultLockedError):
        locked.seal("attempted edit", aad_scope="kb_config")
    assert isolated.read_bytes() == content
    isolated.unlink()
    with pytest.raises(vault.VaultLockedError):
        original.seal("another edit", aad_scope="kb_config")
    assert not isolated.exists()


def test_concurrent_publish_has_only_one_winner(isolated):
    def publish(phrase):
        try:
            return vault.SecretsVault(isolated).add_passphrase_slot(phrase)["kid"]
        except (vault.VaultLockedError, vault.VaultConflictError):
            return None

    phrases = ["first sample phrase", "second sample phrase"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(publish, phrases))
    (winner,) = [i for i, result in enumerate(results) if result is not None]
    assert (
        vault.SecretsVault(isolated).unlock_with_passphrase(phrases[winner])["kid"]
        == results[winner]
    )


def test_lru_quotes_and_placeholder_exclusion():
    live = vault.LiveSecretRegistry()
    live.register("test/one&two")
    assert live.redact("a test%2Fone%26two") == "a [REDACTED]"
    for value in ("***", vault.REDACTED, "no-key", "sk-no-key-required", "small"):
        live.register(value)
        assert live.redact(value) == value
    for n in range(256):
        live.register(f"distinct test credential:{n}")
    assert live.redact("test/one&two") == "test/one&two"


def test_legacy_whole_file_migrates_once_under_the_correct_purpose(isolated):
    svc = vault.get_vault()
    svc.add_passphrase_slot("test storage phrase")
    path = isolated.parent / "skill_hub_auth.json"
    path.write_text('{"value":"sample secret"}', encoding="utf8")
    assert secret_box.read_protected_text(path) == '{"value":"sample secret"}'
    sealed = path.read_bytes()
    assert sealed.startswith(vault.PREFIX.encode()) and b"sample secret" not in sealed
    assert secret_box.read_protected_text(path) == '{"value":"sample secret"}'
    assert path.read_bytes() == sealed
    with pytest.raises(vault.VaultIntegrityError):
        svc.unseal(sealed.decode(), aad_scope="auth_secret")


def test_linked_directory_is_never_read_or_mutated(isolated, monkeypatch):
    from deeptutor.utils import secret_files

    base = isolated.parents[1]
    outside, alias = base / "external", base / "junction"
    outside.mkdir()
    if os.name == "nt":
        tools, _ = secret_files._acl_tools()
        subprocess.run(
            [str(tools.parent / "cmd.exe"), "/d", "/c", "mklink", "/j", str(alias), str(outside)],
            check=True,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        alias.symlink_to(outside, target_is_directory=True)
    payload = b"0123456789" * 3 + b"ab"
    (outside / "input").write_bytes(payload)
    (outside / "input").chmod(0o600)
    linked = vault.SecretsVault(alias / "missing" / "kek.json")
    assert linked.status()["status"] == "locked"
    with pytest.raises(vault.SecretUnavailable):
        linked.add_passphrase_slot("rejected test phrase")
    for env in ("LUCERN_VAULT_KEY_FILE", "LUCERN_VAULT_PASSPHRASE_FILE"):
        with monkeypatch.context() as ctx:
            ctx.setenv(env, str(alias / "input"))
            with pytest.raises(vault.SecretUnavailable):
                vault.SecretsVault(isolated).seal("a new value", aad_scope="model_catalog")
    with pytest.raises(vault.SecretUnavailable):
        secret_box.read_protected_text(alias / "input")
    with pytest.raises(vault.SecretUnavailable):
        secret_box.write_protected_text(alias / "missing" / "auth_secret", "a new value")
    assert set(outside.iterdir()) == {outside / "input"}
    assert (outside / "input").read_bytes() == payload
    assert not isolated.parent.exists()


def test_failed_desktop_unlock_leaves_current_master_key_and_registry_intact(isolated):
    svc = vault.SecretsVault(isolated)
    key = b"f" * 32
    kid = vault.key_id(key)
    svc.apply_bootstrap({"status": "locked", "kid": kid})
    svc.unlock_from_desktop(kid, base64.b64encode(key).decode("ascii"))
    token = svc.seal("active sample credential", aad_scope="auth_secret")
    foreign = b"x" * 32
    with pytest.raises(vault.WrongDeviceKeyError):
        svc.unlock_from_desktop(vault.key_id(foreign), base64.b64encode(foreign).decode("ascii"))
    assert svc.status()["status"] == "unlocked"
    assert svc.live.contains("active sample credential")
    assert svc.unseal(token, aad_scope="auth_secret") == "active sample credential"


def test_desktop_live_reset_requires_committed_envelope_and_matching_previous_kid(isolated):
    svc = vault.SecretsVault(isolated)
    first, next_key = b"d" * 32, b"e" * 32
    kid1, kid2 = vault.key_id(first), vault.key_id(next_key)

    def frame(key):
        return base64.b64encode(key).decode("ascii")

    first_env = vault._new_envelope(first, "passphrase", vault._wrap(first, "first test phrase"))
    vault._publish(isolated, None, first_env)
    svc.apply_bootstrap({"status": "unlocked", "kid": kid1, "kek_b64": frame(first)})
    with pytest.raises(vault.WrongDeviceKeyError):
        svc.unlock_from_desktop(kid2, frame(next_key), previous_kid=kid1)
    next_env = vault._new_envelope(
        next_key, "passphrase", vault._wrap(next_key, "next test phrase")
    )
    vault._publish(isolated, first_env, next_env)
    for prior in (None, "ffffffff"):
        with pytest.raises(vault.WrongDeviceKeyError):
            svc.unlock_from_desktop(kid2, frame(next_key), previous_kid=prior)
    svc.unlock_from_desktop(kid2, frame(next_key), previous_kid=kid1)
    assert svc.status()["kid"] == kid2
    assert svc.status()["status"] == "unlocked"


def test_interactive_phrase_creation_and_unlock_rejects_unmatched_confirmation(
    isolated, monkeypatch
):
    import getpass
    import sys

    svc = vault.SecretsVault(isolated)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: pytest.fail("prompted without a TTY"))
    with pytest.raises(vault.VaultLockedError):
        svc.unlock_interactively(create=True)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(
        ["first test phrase", "different test phrase", "new test phrase", "new test phrase"]
    )
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))
    with pytest.raises(vault.VaultLockedError):
        svc.unlock_interactively(create=True)
    assert not isolated.exists()
    kid = svc.unlock_interactively(create=True)["kid"]
    token = svc.seal("existing private token", aad_scope="model_catalog")
    svc = vault.SecretsVault(isolated)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: "new test phrase")
    assert svc.unlock_interactively()["kid"] == kid
    assert svc.unseal(token, aad_scope="model_catalog") == "existing private token"


def test_interactive_unlock_declines_electron_only_envelope_before_prompt(isolated, monkeypatch):
    import getpass
    import sys

    env = vault._new_envelope(b"x" * 32, "electron_safestorage", {"wrapped_kek_b64": "eA=="})
    vault._publish(isolated, None, env)
    original = isolated.read_bytes()
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(
        getpass, "getpass", lambda prompt: pytest.fail("prompted for absent passphrase slot")
    )
    with pytest.raises(vault.VaultLockedError):
        vault.SecretsVault(isolated).unlock_interactively(create=True)
    assert isolated.read_bytes() == original


def test_explicit_lock_prevents_lazy_keyfile_reopen_and_hides_absolute_status_paths(
    isolated, monkeypatch
):
    source = isolated.parents[1] / "test-key.bin"
    source.write_bytes(b"k" * 32)
    source.chmod(0o600)
    monkeypatch.setenv("LUCERN_VAULT_KEY_FILE", str(source))
    svc = vault.SecretsVault(isolated)
    saved = svc.seal("example private credential", aad_scope="model_catalog")
    svc.lock()
    assert svc.status()["status"] == "locked"
    assert svc.read_field(saved, aad_scope="model_catalog", file=source, field="key") == ""
    assert svc.status()["issues"] == [
        {"file": source.name, "field": "key", "reason": "vault_locked"}
    ]
    assert not svc.live.contains("example private credential")


def test_publisher_refuses_clear_key_in_a_wrapped_slot_and_unexpected_metadata(isolated):
    key = b"x" * 32
    slot = {"wrapped_kek_b64": base64.b64encode(key).decode()}
    data = vault._new_envelope(key, "windows_dpapi", slot)
    with pytest.raises(vault.VaultIntegrityError):
        vault._publish(isolated, None, data)
    for bad in (
        vault._new_envelope(
            key, "electron_safestorage", {"backend_hint": "basic_text", "wrapped_kek_b64": "eA=="}
        ),
        {**data, "created_at": "arbitrary private metadata"},
    ):
        with pytest.raises(vault.VaultIntegrityError):
            vault._publish(isolated, None, bad)
    assert not isolated.parent.exists()
