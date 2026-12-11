"""Credential persistence through the production runtime and knowledge-base services."""

import asyncio
import base64
from copy import deepcopy
import json
import os
from types import SimpleNamespace

import pytest

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService
from deeptutor.services.config.runtime_settings import RuntimeSettingsService
from deeptutor.services.config.vault_settings import read_kb_config, write_kb_config
from deeptutor.services.rag.provider_binding import load_kb_config_entry
from deeptutor.utils.secrets_vault import REDACTED, SecretUnavailable, key_id


def raw(path):
    return json.loads(path.read_text("utf-8"))


def test_five_runtime_domains_preserve_opaque_fields_on_locked_nonsecret_saves(unlocked_test_vault):
    vault = unlocked_test_vault
    service = RuntimeSettingsService(get_runtime_data_root() / "user/settings", process_env={})
    long_key = "L" * 400
    documents = {
        "llamaindex": {
            "reranker_api_key": long_key,
            "reranker_api_url": "https://api:local-token@host.test/r",
        },
        "ima": {"api_key": "local-ima-value"},
        "lightrag_server": {
            "server_url": "https://only-token@host.test",
            "api_key": "local-knowledge-value",
        },
        "integrations": {"turn_coordination": {"redis_url": "redis://:local-pass@host.test/1"}},
        "document_parsing": {
            "engines": {
                "mineru": {"api_token": ["pool-one", "pool-two"]},
                "docling": {"api_token": "docling-key"},
            }
        },
    }
    before = {}
    for domain, doc in documents.items():
        getattr(service, f"save_{domain}")(doc)
        before[domain] = raw(service.path_for(domain))
    assert len(before["llamaindex"]["reranker_api_key"]) > 400
    assert service.load_llamaindex()["reranker_api_key"] == long_key
    for domain, path, value in [
        ("ima", ["api_key"], "local-ima-value"),
        ("lightrag_server", ["server_url"], "https://only-token@host.test"),
        ("integrations", ["turn_coordination", "redis_url"], "redis://:local-pass@host.test/1"),
        ("document_parsing", ["engines", "docling", "api_token"], "docling-key"),
    ]:
        stored = before[domain]
        for key in path:
            stored = stored[key]
        assert stored.startswith("lucern-vault:v1:")
        assert vault.unseal(stored, aad_scope=f"runtime_settings:{domain}") == value
    pool = before["document_parsing"]["engines"]["mineru"]["api_token"]
    assert all(token.startswith("lucern-vault:v1:") for token in pool)
    assert len(set(pool)) == 2

    vault.apply_bootstrap({"status": "locked", "kid": vault.status()["kid"]})
    for domain in documents:
        save = getattr(service, f"save_{domain}")
        save({})
        assert raw(service.path_for(domain)) == before[domain]
    service.save_mineru({"mode": "cloud"})
    assert raw(service.path_for("document_parsing"))["engines"]["mineru"]["api_token"] == pool
    assert service.load_llamaindex()["reranker_api_key"] == ""
    assert any(i["reason"] == "vault_locked" for i in vault.status()["issues"])
    with pytest.raises(SecretUnavailable):
        service.save_ima({"api_key": "caller-replacement"})
    assert raw(service.path_for("ima")) == before["ima"]


def test_wrong_device_redacted_and_corrupt_json_do_not_destroy_stored_credentials(
    unlocked_test_vault,
):
    vault = unlocked_test_vault
    service = RuntimeSettingsService(get_runtime_data_root() / "user/settings", process_env={})
    service.save_ima({"api_key": "original-key"})
    path = service.path_for("ima")
    original = raw(path)["api_key"]
    other = os.urandom(32)
    vault.apply_bootstrap(
        {"status": "unlocked", "kid": key_id(other), "kek_b64": base64.b64encode(other).decode()}
    )
    assert service.load_ima()["api_key"] == ""
    assert any(i["reason"] == "wrong_device" for i in vault.status()["issues"])
    service.save_ima({"client_id": "new-client"})
    assert raw(path)["api_key"] == original
    path.write_text(json.dumps({"api_key": REDACTED}), encoding="utf-8")
    assert service.load_ima()["api_key"] == ""
    assert raw(path)["api_key"] == REDACTED
    assert any(i["reason"] == "redacted_backup" for i in vault.status()["issues"])
    path.write_bytes(b"invalid JSON")
    assert service.load_ima()["api_key"] == ""
    assert path.read_bytes() == b"invalid JSON"
    with pytest.raises(SecretUnavailable):
        service.save_ima({"client_id": "safe"})
    assert path.read_bytes() == b"invalid JSON"


def test_two_kb_writers_and_provider_share_one_private_representation(unlocked_test_vault):
    root = get_runtime_data_root() / "users/reader/knowledge_bases"
    path = root / "kb_config.json"
    service = KnowledgeBaseConfigService(path)
    service.set_kb_config("book", {"api_key": "kb-local-secret", "description": "before"})
    original = raw(path)["knowledge_bases"]["book"]["api_key"]
    assert original.startswith("lucern-vault:v1:")
    assert load_kb_config_entry(root, "book")["api_key"] == "kb-local-secret"
    stale = read_kb_config(path)
    change = deepcopy(stale)
    change["knowledge_bases"]["book"]["description"] = "after"
    service.set_kb_config("new", {"description": "concurrent"})
    write_kb_config(path, change, previous=stale)
    assert set(raw(path)["knowledge_bases"]) == {"book", "new"}
    assert service.get_kb_config("book")["description"] == "after"
    unlocked_test_vault.apply_bootstrap(
        {"status": "locked", "kid": unlocked_test_vault.status()["kid"]}
    )
    assert load_kb_config_entry(root, "book")["api_key"] == ""
    service.set_kb_config("book", {"search_mode": "hybrid"})
    assert raw(path)["knowledge_bases"]["book"]["api_key"] == original


@pytest.mark.asyncio
async def test_unlock_refresh_migrates_existing_user_files_and_coalesces_pending_work(
    unlocked_test_vault,
):
    from deeptutor.services.config.vault_refresh import enqueue_vault_refresh

    root = get_runtime_data_root()
    path = root / "users/reader/user/settings/ima.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"api_key":"legacy-user-key"}', encoding="utf-8")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    status = unlocked_test_vault.status()
    enqueue_vault_refresh(request, status)
    first = request.app.state.vault_refresh_task
    enqueue_vault_refresh(request, status)
    assert request.app.state.vault_refresh_task is first
    await first
    assert raw(path)["api_key"].startswith("lucern-vault:v1:")
    assert not (root / "user/settings/ima.json").exists()
    assert not (path.parent / "webdav_sync.json").exists()
