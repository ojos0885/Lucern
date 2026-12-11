from __future__ import annotations

import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from deeptutor.services.embedding.config import get_embedding_config
from deeptutor.services.rag import embedding_binding as binding
from deeptutor.services.rag.embedding_signature import signature_from_config
from deeptutor.services.rag.service import RAGService


@pytest.fixture
def catalog(monkeypatch):
    value = {
        "version": 1,
        "services": {
            "embedding": {
                "active_profile_id": "p",
                "active_model_id": "a",
                "profiles": [
                    {
                        "id": "p",
                        "name": "Provider",
                        "binding": "openai",
                        "api_key": "original-key",
                        "base_url": "https://example.test/v1/embeddings",
                        "models": [
                            {"id": "a", "model": "embed-a", "dimension": "2"},
                            {"id": "b", "model": "embed-b", "dimension": "3"},
                        ],
                    }
                ],
            }
        },
    }
    from deeptutor.services import config
    from deeptutor.services.config import provider_runtime

    monkeypatch.setattr(
        config, "get_model_catalog_service", lambda: SimpleNamespace(load=lambda: deepcopy(value))
    )
    monkeypatch.setattr(binding, "load_catalog", lambda: deepcopy(value))
    monkeypatch.setattr(
        provider_runtime,
        "_load_catalog",
        lambda supplied: supplied if supplied is not None else deepcopy(value),
    )
    return value


def selection(model="a"):
    return {"profile_id": "p", "model_id": model}


def write_entry(root, name="kb", model="a", **overrides):
    config = get_embedding_config(selection(model))
    entry = {
        "path": name,
        "rag_provider": "llamaindex",
        "status": "ready",
        **binding.binding_fields(selection(model), config),
        **overrides,
    }
    path = root / "kb_config.json"
    payload = json.loads(path.read_text()) if path.exists() else {"knowledge_bases": {}}
    payload["knowledge_bases"][name] = entry
    path.write_text(json.dumps(payload))
    (root / name / "raw").mkdir(parents=True, exist_ok=True)
    return entry


def read_entry(root, name="kb"):
    return json.loads((root / "kb_config.json").read_text())["knowledge_bases"][name]


def test_default_change_and_key_rotation_do_not_invalidate_binding(catalog, tmp_path):
    entry = write_entry(tmp_path)
    catalog["services"]["embedding"]["active_model_id"] = "b"
    catalog["services"]["embedding"]["profiles"][0]["api_key"] = "rotated-key"
    state, config = binding.binding_status(entry)
    assert state == "ready"
    assert config.model == "embed-a"
    assert config.api_key == "rotated-key"
    assert "original-key" not in json.dumps(entry)


def test_deleted_or_edited_model_does_not_fall_back(catalog, tmp_path):
    entry = write_entry(tmp_path)
    catalog["services"]["embedding"]["profiles"][0]["models"][0]["model"] = "other-space"
    assert binding.binding_status(entry)[0] == "changed"
    catalog["services"]["embedding"]["profiles"][0]["models"].pop(0)
    assert binding.binding_status(entry)[0] == "missing"
    with pytest.raises(ValueError, match="deleted"):
        get_embedding_config(selection())


def test_legacy_binding_follows_index_not_new_default(catalog, tmp_path):
    entry = write_entry(tmp_path)
    entry.pop("embedding_selection")
    entry["embedding_mismatch"] = True
    entry["needs_reindex"] = True
    catalog["services"]["embedding"]["active_model_id"] = "b"
    entries = {"kb": entry}
    binding.reconcile_bindings(entries, tmp_path)
    assert entry["embedding_selection"] == selection()
    assert entry["embedding_status"] == "ready"
    assert not entry["needs_reindex"]


def test_legacy_placeholder_signature_can_migrate_without_reindex(catalog, tmp_path):
    entry = write_entry(tmp_path)
    entry.pop("embedding_selection")
    entry["embedding_signature"] = "legacy"
    catalog["services"]["embedding"]["active_model_id"] = "b"
    assert binding.migrate_binding(entry, tmp_path / "kb")
    assert entry["embedding_selection"] == selection("a")


@pytest.mark.asyncio
async def test_service_isolates_concurrent_kbs_and_preserves_failed_rebuild(catalog, tmp_path):
    write_entry(tmp_path, "a", "a")
    write_entry(tmp_path, "b", "b")
    reached = asyncio.Event()
    seen = []

    class Pipeline:
        async def search(self, query, kb_name, **kwargs):
            seen.append(get_embedding_config().model)
            if len(seen) == 2:
                reached.set()
            await reached.wait()
            return {"answer": get_embedding_config().model}

        async def initialize(self, **kwargs):
            assert get_embedding_config().model == "embed-b"
            raise RuntimeError("provider failed")

    service = RAGService(kb_base_dir=str(tmp_path))
    service._pipelines["llamaindex"] = Pipeline()
    results = await asyncio.gather(service.search("query", "a"), service.search("query", "b"))
    assert [row["answer"] for row in results] == ["embed-a", "embed-b"]
    with pytest.raises(RuntimeError, match="provider failed"):
        await service.initialize("a", ["source"], embedding_selection=selection("b"))
    assert read_entry(tmp_path, "a")["embedding_selection"] == selection("a")
    assert get_embedding_config().model == "embed-a"


@pytest.mark.asyncio
async def test_missing_binding_returns_actionable_search_error(catalog, tmp_path):
    write_entry(tmp_path)
    catalog["services"]["embedding"]["profiles"][0]["models"].pop(0)
    result = await RAGService(kb_base_dir=str(tmp_path)).search("question", "kb")
    assert result["error_type"] == "embedding_binding_unavailable"
    assert "deleted" in result["answer"]


@pytest.mark.asyncio
async def test_real_llamaindex_create_search_append_and_rebuild_use_bound_model(
    catalog, tmp_path, monkeypatch
):
    from deeptutor.services.rag.chunk_types import Document

    from deeptutor.services.embedding import client as clients
    from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline
    from deeptutor.services.rag.pipelines.native.storage import clear_index_cache

    calls = []

    class Client:
        def __init__(self, config):
            self.config = config

        async def embed(self, texts, **kwargs):
            calls.append((self.config.model, self.config.api_key, kwargs.get("input_type")))
            if callback := kwargs.get("progress_callback"):
                callback(1, 1)
            return [[1.0] + [0.0] * (self.config.dim - 1) for _ in texts]

    class Loader:
        async def load(self, files, **kwargs):
            await asyncio.sleep(0)
            return [Document(text=f"Useful study material from {path}") for path in files]

    monkeypatch.setattr(clients, "EmbeddingClient", Client)
    clients.reset_embedding_client()
    clear_index_cache()

    write_entry(tmp_path)
    service = RAGService(kb_base_dir=str(tmp_path))
    service._pipelines["llamaindex"] = LlamaIndexPipeline(str(tmp_path), document_loader=Loader())
    assert await service.initialize("kb", ["first"])
    original = read_entry(tmp_path)["embedding_signature"]
    catalog["services"]["embedding"]["active_model_id"] = "b"
    catalog["services"]["embedding"]["profiles"][0]["api_key"] = "new-key"
    calls.clear()
    result = await service.search("study", "kb")
    assert result.get("error_type") is None
    assert result["sources"]
    assert await service.add_documents("kb", ["second"])
    assert calls and all(model == "embed-a" and key == "new-key" for model, key, _ in calls)
    assert read_entry(tmp_path)["embedding_signature"] == original
    assert await service.initialize("kb", ["first", "second"], embedding_selection=selection("b"))
    assert read_entry(tmp_path)["embedding_selection"] == selection("b")
    assert {p.name for p in (tmp_path / "kb").glob("version-*")} == {"version-2", "version-3"}
    assert (tmp_path / "kb" / "version-2" / "vector_slab.json").is_file()
    assert (await service.search("study", "kb"))["sources"]
    clients.reset_embedding_client()
    clear_index_cache()


@pytest.mark.asyncio
async def test_reindex_admits_explicit_model_without_changing_old_binding(
    catalog, tmp_path, monkeypatch
):
    from fastapi import BackgroundTasks

    from deeptutor.api.routers import knowledge
    from deeptutor.knowledge.manager import KnowledgeBaseManager

    write_entry(tmp_path)
    (tmp_path / "kb" / "raw" / "note.txt").write_text("study material")
    monkeypatch.setattr(knowledge, "kb_manager", KnowledgeBaseManager(str(tmp_path)))
    tasks = BackgroundTasks()
    result = await knowledge.reindex_knowledge_base(
        "kb", tasks, indexing_llm="", embedding_model=json.dumps(selection("b"))
    )
    assert not result["noop"]
    assert tasks.tasks[0].kwargs["embedding_selection"] == selection("b")
    assert tasks.tasks[0].kwargs["embedding_config"].model == "embed-b"
    assert read_entry(tmp_path)["embedding_selection"] == selection("a")
    assert catalog["services"]["embedding"]["active_model_id"] == "a"


@pytest.mark.asyncio
async def test_empty_kb_can_replace_deleted_model_without_starting_indexing(
    catalog, tmp_path, monkeypatch
):
    from fastapi import BackgroundTasks

    from deeptutor.api.routers import knowledge
    from deeptutor.knowledge.manager import KnowledgeBaseManager

    write_entry(tmp_path)
    catalog["services"]["embedding"]["profiles"][0]["models"].pop(0)
    catalog["services"]["embedding"]["active_model_id"] = "b"
    monkeypatch.setattr(knowledge, "kb_manager", KnowledgeBaseManager(str(tmp_path)))
    tasks = BackgroundTasks()
    result = await knowledge.reindex_knowledge_base(
        "kb", tasks, indexing_llm="", embedding_model=json.dumps(selection("b"))
    )
    assert result["noop"] and not tasks.tasks
    assert binding.binding_status(read_entry(tmp_path))[0] == "ready"
    assert read_entry(tmp_path)["embedding_selection"] == selection("b")


@pytest.mark.asyncio
async def test_old_full_config_updates_preserve_binding(catalog, tmp_path, monkeypatch):
    from fastapi import HTTPException

    from deeptutor.api.routers import knowledge
    from deeptutor.services import config
    from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService

    write_entry(tmp_path)
    service = KnowledgeBaseConfigService(tmp_path / "kb_config.json")
    monkeypatch.setattr(config, "get_kb_config_service", lambda: service)
    payload = {**service.get_kb_config("kb"), "search_mode": "local"}
    assert (await knowledge.update_kb_config("kb", payload))["status"] == "success"
    assert read_entry(tmp_path)["embedding_selection"] == selection("a")
    with pytest.raises(HTTPException) as exc:
        await knowledge.update_kb_config("kb", {**payload, "embedding_selection": selection("b")})
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_usage_includes_legacy_bindings_without_mutating_them(catalog, tmp_path, monkeypatch):
    from deeptutor.api.routers import knowledge
    from deeptutor.knowledge.manager import KnowledgeBaseManager
    from deeptutor.multi_user import paths
    from deeptutor.services import workspace
    from deeptutor.services.path_service import PathService

    write_entry(tmp_path)
    manager = KnowledgeBaseManager(str(tmp_path))
    monkeypatch.setattr(knowledge, "kb_manager", manager)
    monkeypatch.setattr(paths, "get_account_path_service", lambda: PathService(tmp_path))
    monkeypatch.setattr(
        workspace,
        "get_content_workspace_service",
        lambda: SimpleNamespace(
            list_workspaces=lambda: [
                {"workspace_id": "system", "kind": "system", "status": "ready"},
                {"workspace_id": "session", "kind": "session", "status": "ready"},
                {"workspace_id": "missing", "kind": "workspace", "status": "missing"},
            ]
        ),
    )
    payload = json.loads((tmp_path / "kb_config.json").read_text())
    payload["knowledge_bases"]["kb"].pop("embedding_selection")
    (tmp_path / "kb_config.json").write_text(json.dumps(payload))
    before = (tmp_path / "kb_config.json").read_bytes()
    result = await knowledge.get_embedding_usage()
    assert result["knowledge_bases"] == [{"name": "kb", "workspace_name": "", **selection()}]
    assert (tmp_path / "kb_config.json").read_bytes() == before


@pytest.mark.parametrize("explicit", [False, True])
def test_create_binds_selected_or_default_model_and_preserves_global_default(
    catalog, tmp_path, monkeypatch, explicit
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers import knowledge
    from deeptutor.knowledge.manager import KnowledgeBaseManager

    monkeypatch.setattr(knowledge, "kb_manager", KnowledgeBaseManager(str(tmp_path)))
    app = FastAPI()
    app.include_router(knowledge.router, prefix="/api")
    data = {"name": "new", "rag_provider": "llamaindex"}
    if explicit:
        data["embedding_model"] = json.dumps(selection("b"))
    with TestClient(app) as client:
        response = client.post("/api/knowledge-bases", data=data)
    assert response.status_code == 200, response.text
    assert read_entry(tmp_path, "new")["embedding_selection"] == selection("b" if explicit else "a")
    assert catalog["services"]["embedding"]["active_model_id"] == "a"
