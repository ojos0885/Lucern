"""Vault bootstrap and local maintenance capabilities stop at the backend boundary."""

import pytest

from deeptutor.utils.subprocess_env import build_sanitized_env, sanitized_process_options


@pytest.mark.parametrize("sandbox", [False, True])
def test_vault_environment_cannot_be_inherited_allowed_or_reintroduced(sandbox):
    private = {
        "LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT": "1",
        "LUCERN_VAULT": "synthetic",
        "DEEPTUTOR_VAULT": "synthetic",
        "Lucern_Vault_Key": "synthetic",
        "LUCERN_VAULT_KEY_FILE": "synthetic",
        "LUCERN_VAULT_PASSPHRASE": "synthetic",
        "LUCERN_VAULT_PASSPHRASE_FILE": "synthetic",
        "LUCERN_VAULT_PATH": "synthetic",
        "DEEPTUTOR_VAULT_STDIN": "1",
        "DEEPTUTOR_VAULT_FUTURE_SETTING": "synthetic",
        "deeptutor_desktop_instance": "synthetic",
    }
    source = {"LANG": "en", **private}
    # Some helpers intentionally allow an individual tool credential. That must
    # never grant access to the desktop vault or its local maintenance token.
    allow = tuple(key.upper() for key in private)
    assert build_sanitized_env(source, sandbox=sandbox, allow=allow) == {"LANG": "en"}
    assert build_sanitized_env({"LANG": "en"}, sandbox=sandbox, overrides=private, allow=allow) == {
        "LANG": "en"
    }
    assert sanitized_process_options({"env": source, "cwd": "example"}, allow=allow) == {
        "env": {"LANG": "en"},
        "cwd": "example",
    }
