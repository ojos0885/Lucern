from __future__ import annotations

import asyncio
import hashlib
import importlib
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.routing import Match

from deeptutor.api.routers.auth import _learning_surface_for_path
from deeptutor.multi_user.context import (
    get_current_user_or_none,
    reset_current_user,
    set_current_user,
)
from deeptutor.multi_user.models import CurrentUser, UserScope
import deeptutor.services.config as config_module
from deeptutor.services.config.runtime_settings import RuntimeSettingsService

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
except Exception:  # pragma: no cover - optional dependency in lightweight envs
    FastAPI = None
    TestClient = None

pytestmark = pytest.mark.skipif(
    FastAPI is None or TestClient is None, reason="fastapi not installed"
)

if FastAPI is not None and TestClient is not None:
    knowledge_router_module = importlib.import_module("deeptutor.api.routers.knowledge")
    router = knowledge_router_module.router
else:  # pragma: no cover - optional dependency in lightweight envs
    knowledge_router_module = None
    router = None


def _build_app() -> FastAPI:
    if FastAPI is None or router is None:  # pragma: no cover - guarded by pytestmark
        raise RuntimeError("fastapi is not installed")
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return app


def _materialized_routes(app: "FastAPI"):
    """Flatten app routes, materializing new-fastapi lazy ``_IncludedRouter``.

    Recent FastAPI (>=0.130) turns ``include_router`` into lazy wrappers whose
    ``original_router``/``include_context`` carry the prefix; ``app.routes``
    only exposes real routes after mounting. Same flatten pattern as
    ``tests/video_learning/test_router.py``. Method matching is not modelled —
    every surface checked here is a GET reading route.
    """
    from starlette.routing import compile_path

    for route in app.router.routes:
        nested = getattr(route, "original_router", None)
        if nested is None:
            yield route
            continue
        ctx = getattr(route, "include_context", None)
        prefix = str(getattr(ctx, "prefix", "") or "")
        for inner in nested.routes:
            template = prefix + str(getattr(inner, "path", ""))
            path_regex, _, _ = compile_path(template)

            def _matches(scope, _rx=path_regex):
                if _rx.match(scope.get("path", "")):
                    return (Match.FULL, {})
                return (Match.NONE, None)

            yield SimpleNamespace(path=template, matches=_matches)


@pytest.mark.parametrize(
    ("path", "route_path", "surface"),
    [
        ("/api/knowledge-bases", "/api/knowledge-bases", "reading"),
        (
            "/api/knowledge-bases/list",
            "/api/knowledge-bases/list",
            "reading",
        ),
        ("/api/knowledge-bases/demo", "/api/knowledge-bases/{kb_name}", "reading"),
        ("/api/knowledge-bases/demo/files", "/api/knowledge-bases/{kb_name}/files", "reading"),
        (
            "/api/knowledge-bases/demo/files/a.pdf",
            "/api/knowledge-bases/{kb_name}/files/{filename:path}",
            "reading",
        ),
        (
            "/api/knowledge-bases/demo/file-preview-text/a.pdf",
            "/api/knowledge-bases/{kb_name}/file-preview-text/{filename:path}",
            "reading",
        ),
        (
            "/api/knowledge-bases/demo/visual-assets/abc123",
            "/api/knowledge-bases/{kb_name}/visual-assets/{asset_id}",
            "reading",
        ),
        (
            "/api/knowledge-bases/demo/progress",
            "/api/knowledge-bases/{kb_name}/progress",
            "reading",
        ),
        ("/api/knowledge-bases/health", "/api/knowledge-bases/health", ""),
        ("/api/knowledge-bases/configs", "/api/knowledge-bases/configs", ""),
        (
            "/api/knowledge-bases/rag-pipelines/native/config",
            "/api/knowledge-bases/rag-pipelines/native/config",
            "",
        ),
        (
            "/api/knowledge-bases/rag-pipelines/llamaindex/config",
            "/api/knowledge-bases/rag-pipelines/llamaindex/config",
            "",
        ),
        ("/api/knowledge-bases/demo/config", "/api/knowledge-bases/{kb_name}/config", ""),
        (
            "/api/knowledge-bases/demo/github-sources",
            "/api/knowledge-bases/{kb_name}/github-sources",
            "",
        ),
    ],
)
def test_learner_surface_uses_actual_kb_route_template(
    path: str, route_path: str, surface: str
) -> None:
    app = _build_app()
    scope = {"type": "http", "method": "GET", "path": path, "root_path": ""}
    matched = next(
        route for route in _materialized_routes(app) if route.matches(scope)[0] is Match.FULL
    )
    assert matched.path == route_path
    assert _learning_surface_for_path(path, "GET", route_path=matched.path) == surface


def test_knowledge_source_error_translation_is_consistent_and_sanitized() -> None:
    translate = knowledge_router_module._knowledge_source_errors

    with pytest.raises(HTTPException) as invalid:
        with translate("demo", validation_status=400):
            raise ValueError("invalid source")
    assert invalid.value.status_code == 400
    assert invalid.value.detail == "invalid source"

    with pytest.raises(HTTPException) as missing:
        with translate("demo"):
            raise ValueError("implementation-specific text")
    assert missing.value.status_code == 404
    assert missing.value.detail == "KB 'demo' not found"

    expected = HTTPException(status_code=409, detail="busy")
    with pytest.raises(HTTPException) as preserved:
        with translate("demo"):
            raise expected
    assert preserved.value is expected

    with pytest.raises(HTTPException) as unexpected:
        with translate("demo"):
            raise RuntimeError("internal secret")
    assert unexpected.value.status_code == 500
    assert unexpected.value.detail == "Knowledge source operation failed"


class _FakeKBManager:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.base_dir / "kb_config.json"
        self.config: dict[str, dict] = {"knowledge_bases": {}}

    def _load_config(self) -> dict:
        return self.config

    def _save_config(self) -> None:
        pass

    def list_knowledge_bases(self) -> list[str]:
        return sorted(self.config.get("knowledge_bases", {}).keys())

    def update_kb_status(self, name: str, status: str, progress: dict | None = None) -> None:
        entry = self.config.setdefault("knowledge_bases", {}).setdefault(name, {"path": name})
        entry["status"] = status
        entry["progress"] = progress or {}

    def get_default(self, *, available_names: list[str] | None = None) -> str | None:
        names = available_names if available_names is not None else self.list_knowledge_bases()
        return names[0] if names else None

    def get_knowledge_base_path(self, name: str) -> Path:
        kb_dir = self.base_dir / name
        kb_dir.mkdir(parents=True, exist_ok=True)
        return kb_dir

    def register_lightrag_server_kb(
        self,
        name: str,
        server_url: str,
        *,
        api_key: str = "",
        search_mode: str = "",
        description: str = "",
    ) -> dict:
        if name in self.config.get("knowledge_bases", {}):
            raise ValueError(f"A knowledge base named '{name}' already exists.")
        entry = {
            "path": name,
            "type": "lightrag_server",
            "rag_provider": "lightrag-server",
            "server_url": server_url,
            "api_key": api_key,
            "status": "ready",
        }
        if search_mode:
            entry["search_mode"] = search_mode
        self.config.setdefault("knowledge_bases", {})[name] = entry
        return entry

    def register_weknora_kb(
        self,
        name: str,
        server_url: str,
        api_key: str,
        knowledge_base_id: str,
        *,
        description: str = "",
    ) -> dict:
        if name in self.config.get("knowledge_bases", {}):
            raise ValueError(f"A knowledge base named '{name}' already exists.")
        entry = {
            "path": name,
            "type": "weknora",
            "rag_provider": "weknora",
            "server_url": server_url,
            "api_key": api_key,
            "knowledge_base_id": knowledge_base_id,
            "status": "ready",
        }
        self.config.setdefault("knowledge_bases", {})[name] = entry
        return entry


class _FakeInitializer:
    def __init__(self, kb_name: str, base_dir: str, **_kwargs) -> None:
        self.kb_name = kb_name
        self.base_dir = base_dir
        self.kb_dir = Path(base_dir) / kb_name
        self.raw_dir = self.kb_dir / "raw"
        self.progress_tracker = _kwargs.get("progress_tracker")

    def create_directory_structure(self) -> None:
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    def _register_to_config(self) -> None:
        pass


def _upload_payload() -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", ("demo.txt", b"hello", "text/plain"))]


def _invalid_upload_payload() -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", ("archive.unsupported", b"binary", "application/octet-stream"))]


def _uppercase_upload_payload() -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", ("报告.PDF", b"%PDF-1.4\n", "application/pdf"))]


def _write_ready_llamaindex_version(kb_dir: Path) -> None:
    version_dir = kb_dir / "version-1"
    version_dir.mkdir(parents=True, exist_ok=True)
    (version_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (version_dir / "index_store.json").write_text("{}", encoding="utf-8")
    (version_dir / "meta.json").write_text(
        json.dumps({"provider": "llamaindex", "signature": "sig", "version": "version-1"}),
        encoding="utf-8",
    )


def test_rag_providers_lists_native_and_pageindex() -> None:
    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/rag-providers")

    assert response.status_code == 200
    payload = response.json()
    by_id = {p["id"]: p for p in payload["providers"]}
    assert set(by_id) == {"native", "pageindex-oss"}
    assert by_id["native"]["requires_api_key"] is False
    assert by_id["pageindex-oss"]["requires_api_key"] is False
    assert not by_id["native"].get("modes")






























def _real_manager(monkeypatch, tmp_path: Path):
    from deeptutor.knowledge.manager import KnowledgeBaseManager

    manager = KnowledgeBaseManager(base_dir=str(tmp_path / "kbs"))
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    return manager








def test_supported_file_types_returns_upload_policy(monkeypatch) -> None:
    monkeypatch.setattr(
        knowledge_router_module.FileTypeRouter,
        "accepted_upload_extensions",
        classmethod(lambda cls: {".pdf", ".md", ".docx"}),
    )
    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/supported-file-types")
    assert response.status_code == 200
    payload = response.json()
    assert payload["extensions"] == [".docx", ".marginpkg", ".md", ".mn4", ".pdf"]
    assert payload["max_file_size_bytes"] > 0
    assert ".pdf" in payload["accept"]
    assert ".doc" not in payload["extensions"]
    assert payload["allow_any_extension"] is False


def test_supported_file_types_can_delegate_all_extensions(monkeypatch) -> None:
    monkeypatch.setattr(
        knowledge_router_module.FileTypeRouter,
        "accepted_upload_extensions",
        classmethod(lambda cls: set()),
    )

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/supported-file-types")

    assert response.status_code == 200
    payload = response.json()
    assert payload["allow_any_extension"] is True
    assert payload["extensions"] == []
    assert payload["accept"] == ""






def test_create_kb_does_not_require_llm_precheck(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "KnowledgeBaseInitializer", _FakeInitializer)
    # Patch the source module, not the router's namespace: the router does not
    # import this symbol at all, so a `raising=False` patch on it would create
    # an attribute nobody reads and the guard would pass no matter what.
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: (_ for _ in ()).throw(RuntimeError("should not be called")),
    )

    async def _noop_init_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_initialization_task", _noop_init_task)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "kb-new", "rag_provider": "llamaindex"},
            files=_upload_payload(),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "kb-new"
    assert isinstance(body.get("task_id"), str) and body["task_id"]
    assert manager.config["knowledge_bases"]["kb-new"]["rag_provider"] == "native"
    assert manager.config["knowledge_bases"]["kb-new"]["needs_reindex"] is False


def test_create_coerces_legacy_provider_to_native(monkeypatch, tmp_path: Path) -> None:
    """Unknown/removed provider strings silently normalize to native."""
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    async def _noop_init_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_initialization_task", _noop_init_task)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "kb-legacy", "rag_provider": "raganything"},
            files=_upload_payload(),
        )

    assert response.status_code == 200
    assert manager.config["knowledge_bases"]["kb-legacy"]["rag_provider"] == "native"


def test_create_preserves_known_nondefault_provider(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "KnowledgeBaseInitializer", _FakeInitializer)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")
    preflight = importlib.import_module("deeptutor.services.rag.preflight")
    monkeypatch.setattr(preflight, "engine_preflight", lambda _provider: {"ok": True, "checks": []})

    async def _noop_init_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_initialization_task", _noop_init_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "kb-page", "rag_provider": "pageindex-oss"},
            files=[("files", ("demo.pdf", b"%PDF-1.4\n", "application/pdf"))],
        )

    assert response.status_code == 200
    assert manager.config["knowledge_bases"]["kb-page"]["rag_provider"] == "pageindex-oss"


def test_create_rejects_invalid_files_before_registering_kb(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "kb-invalid", "rag_provider": "llamaindex"},
            files=_invalid_upload_payload(),
        )

    assert response.status_code == 400
    assert "unsupported file type" in response.json()["detail"].lower()
    assert "kb-invalid" not in manager.config["knowledge_bases"]


def test_create_rejects_invalid_kb_name_before_registering_kb(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "bad/name", "rag_provider": "llamaindex"},
            files=_upload_payload(),
        )

    assert response.status_code == 400
    assert "reserved characters" in response.json()["detail"].lower()
    assert manager.config["knowledge_bases"] == {}


def test_create_normalizes_uploaded_extension_to_lowercase(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "KnowledgeBaseInitializer", _FakeInitializer)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")
    preflight = importlib.import_module("deeptutor.services.rag.preflight")
    monkeypatch.setattr(preflight, "engine_preflight", lambda _provider: {"ok": True, "checks": []})

    async def _noop_init_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_initialization_task", _noop_init_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "kb-uppercase", "rag_provider": "llamaindex"},
            files=_uppercase_upload_payload(),
        )

    assert response.status_code == 200
    assert response.json()["files"] == ["报告.pdf"]
    assert (tmp_path / "knowledge_bases" / "kb-uppercase" / "raw" / "报告.pdf").exists()


@pytest.mark.parametrize(("role", "fail"), [("user", False), ("admin", True)])
def test_initialization_task_installs_owner_scope_and_restores_caller(
    monkeypatch, tmp_path: Path, role: str, fail: bool
) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["kb"] = {"path": "kb", "status": "initializing"}
    raw_dir = manager.base_dir / "kb" / "raw"
    raw_dir.mkdir(parents=True)
    owner = CurrentUser(
        id=f"owner-{role}",
        username=f"owner-{role}",
        role=role,
        scope=UserScope(kind=role, user_id=f"owner-{role}", root=tmp_path / "owner"),
    )
    ambient = CurrentUser(
        id="ambient",
        username="ambient",
        role="user",
        scope=UserScope(kind="user", user_id="ambient", root=tmp_path / "ambient"),
    )

    async def process_documents():
        assert get_current_user_or_none() == owner
        if fail:
            raise RuntimeError("indexing failed")

    tracker = SimpleNamespace(task_id=None, update=lambda *_args, **_kwargs: None)
    initializer = SimpleNamespace(
        owner=owner,
        progress_tracker=tracker,
        kb_name="kb",
        base_dir=manager.base_dir,
        raw_dir=raw_dir,
        process_documents=process_documents,
        index_published=False,
    )
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    token = set_current_user(ambient)
    try:
        asyncio.run(
            knowledge_router_module.run_initialization_task(
                initializer, f"owner-scope-{role}-{fail}"
            )
        )
        assert get_current_user_or_none() == ambient
    finally:
        reset_current_user(token)


def test_upload_returns_409_when_kb_needs_reindex(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["legacy-kb"] = {
        "path": "legacy-kb",
        "rag_provider": "llamaindex",
        "needs_reindex": True,
        "status": "needs_reindex",
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/legacy-kb/upload", files=_upload_payload())

    assert response.status_code == 409
    assert "needs reindex" in response.json()["detail"].lower()


def test_upload_ready_kb_returns_task_id(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["ready-kb"] = {
        "path": "ready-kb",
        "rag_provider": "llamaindex",
        "needs_reindex": False,
        "status": "ready",
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/ready-kb/upload", files=_upload_payload())

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body.get("task_id"), str) and body["task_id"]


def test_upload_flips_ready_kb_to_processing_before_dispatch(monkeypatch, tmp_path: Path) -> None:
    """An existing ready KB must not keep reporting ``ready`` between the
    accepted upload response and the background task's first progress write."""
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["ready-kb"] = {
        "path": "ready-kb",
        "rag_provider": "llamaindex",
        "needs_reindex": False,
        "status": "ready",
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/ready-kb/upload", files=_upload_payload())

    assert response.status_code == 200
    entry = manager.config["knowledge_bases"]["ready-kb"]
    assert entry["status"] == "processing"
    # Stage must be a member of the frontend's LIVE_PROGRESS_STAGES set.
    assert entry["progress"]["stage"] == "starting"
    assert entry["progress"]["task_id"] == response.json()["task_id"]


def test_upload_task_marks_provider_failures_as_error(monkeypatch, tmp_path: Path) -> None:
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    _write_ready_llamaindex_version(kb_dir)
    (base_dir / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "kb": {
                        "path": "kb",
                        "rag_provider": "llamaindex",
                        "status": "ready",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    source = tmp_path / "bad.txt"
    source.write_text("bad", encoding="utf-8")

    class _FailingRagService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, *_args, **_kwargs) -> bool:
            raise RuntimeError("parse failed loudly")

    monkeypatch.setattr(
        "deeptutor.knowledge.add_documents.RAGService",
        _FailingRagService,
    )

    asyncio.run(
        knowledge_router_module.run_upload_processing_task(
            kb_name="kb",
            base_dir=str(base_dir),
            uploaded_file_paths=[str(source)],
            task_id="upload-failure-test",
            rag_provider="llamaindex",
        )
    )

    persisted = json.loads((base_dir / "kb_config.json").read_text(encoding="utf-8"))
    entry = persisted["knowledge_bases"]["kb"]
    assert entry["status"] == "error"
    assert "parse failed loudly" in entry["last_error"]
    assert entry["progress"]["stage"] == "error"
    assert entry["progress"]["indexed_count"] == 0


def test_upload_task_bootstraps_empty_llamaindex_kb(monkeypatch, tmp_path: Path) -> None:
    """An empty LlamaIndex KB (no version-N) must accept its first upload (#1481)."""
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    (kb_dir / "metadata.json").write_text(
        json.dumps({"rag_provider": "llamaindex", "needs_reindex": False}),
        encoding="utf-8",
    )
    (base_dir / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "kb": {
                        "path": "kb",
                        "rag_provider": "llamaindex",
                        "status": "ready",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    source = tmp_path / "README.md"
    source.write_text("hello", encoding="utf-8")

    class _SuccessfulRagService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, *_args, **_kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "deeptutor.knowledge.add_documents.RAGService",
        _SuccessfulRagService,
    )

    asyncio.run(
        knowledge_router_module.run_upload_processing_task(
            kb_name="kb",
            base_dir=str(base_dir),
            uploaded_file_paths=[str(source)],
            task_id="upload-empty-kb-bootstrap",
            rag_provider="llamaindex",
        )
    )

    persisted = json.loads((base_dir / "kb_config.json").read_text(encoding="utf-8"))
    entry = persisted["knowledge_bases"]["kb"]
    assert entry["status"] == "ready"
    assert "last_error" not in entry
    assert entry.get("last_indexed_count") == 1
    assert entry.get("last_indexed_action") == "upload"
    metadata = json.loads((kb_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata.get("file_hashes")


def test_upload_task_with_folder_root_preserves_subfolder_structure(
    monkeypatch, tmp_path: Path
) -> None:
    """A linked-folder sync (folder_root set) stages a nested file under the
    same relative subpath in raw/, instead of flattening it to its basename
    and colliding with a same-named file from another subfolder (#866)."""
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    _write_ready_llamaindex_version(kb_dir)
    (base_dir / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "kb": {
                        "path": "kb",
                        "rag_provider": "llamaindex",
                        "status": "ready",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    linked_folder = tmp_path / "linked"
    (linked_folder / "sub").mkdir(parents=True)
    doc = linked_folder / "sub" / "note.md"
    doc.write_text("hello", encoding="utf-8")

    class _SucceedingRagService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, *_args, **_kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "deeptutor.knowledge.add_documents.RAGService",
        _SucceedingRagService,
    )

    asyncio.run(
        knowledge_router_module.run_upload_processing_task(
            kb_name="kb",
            base_dir=str(base_dir),
            uploaded_file_paths=[str(doc)],
            task_id="folder-sync-test",
            rag_provider="llamaindex",
            folder_root=str(linked_folder),
        )
    )

    assert (raw_dir / "sub" / "note.md").read_text(encoding="utf-8") == "hello"
    assert not (raw_dir / "note.md").exists()


def test_list_files_accepts_default_alias(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["actual-kb"] = {
        "path": "actual-kb",
        "status": "ready",
    }
    raw_dir = manager.base_dir / "actual-kb" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "demo.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/default/files")

    assert response.status_code == 200
    assert response.json()["files"][0]["name"] == "demo.txt"


def test_list_fallback_reports_error_status(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["broken-kb"] = {
        "path": "broken-kb",
        "status": "ready",
    }
    (manager.base_dir / "broken-kb").mkdir(parents=True)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases")

    assert response.status_code == 200
    [item] = response.json()
    assert item["status"] == "error"
    assert item["progress"]["stage"] == "error"
    assert "get_info" in item["progress"]["error"]


def test_list_reuses_manager_config_snapshot(monkeypatch, tmp_path: Path) -> None:
    class _CountingKBManager:
        def __init__(self) -> None:
            self.base_dir = tmp_path / "knowledge_bases"
            self.base_dir.mkdir(parents=True)
            self.names = ["kb-a", "kb-b", "kb-c"]
            self.list_calls = 0
            self.default_calls = 0
            self.info_calls: list[tuple[str, bool, str | None]] = []

        def list_knowledge_bases(self) -> list[str]:
            self.list_calls += 1
            return self.names

        def get_default(self, *, available_names: list[str] | None = None) -> str:
            self.default_calls += 1
            assert available_names == self.names
            return self.names[0]

        def get_info(
            self,
            name: str,
            *,
            refresh_config: bool,
            default_name: str | None,
        ) -> dict:
            self.info_calls.append((name, refresh_config, default_name))
            return {
                "name": name,
                "path": str(self.base_dir / name),
                "is_default": name == default_name,
                "statistics": {},
                "metadata": {"name": name},
                "status": "ready",
                "progress": None,
            }

    manager = _CountingKBManager()
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "list_visible_kb_access", lambda: [])

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == manager.names
    assert manager.list_calls == 1
    assert manager.default_calls == 1
    assert manager.info_calls == [(name, False, "kb-a") for name in manager.names]


def _ready_kb_manager(tmp_path: Path, name: str = "kb") -> "_FakeKBManager":
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"][name] = {
        "path": name,
        "rag_provider": "llamaindex",
        "needs_reindex": False,
        "status": "ready",
    }
    (manager.base_dir / name / "raw").mkdir(parents=True, exist_ok=True)
    return manager


def test_create_folder_makes_subdir(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/kb/folders", json={"path": "Papers/2024"})

    assert response.status_code == 200
    assert response.json()["path"] == "Papers/2024"
    assert (manager.base_dir / "kb" / "raw" / "Papers" / "2024").is_dir()


def test_create_folder_rejects_traversal(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/kb/folders", json={"path": "../escape"})

    assert response.status_code == 400


def test_list_files_returns_nested_tree(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    raw = manager.base_dir / "kb" / "raw"
    (raw / "Papers").mkdir(parents=True)
    (raw / "Papers" / "a.pdf").write_text("%PDF-1.4\n", encoding="utf-8")
    (raw / "root.txt").write_text("hi", encoding="utf-8")
    (raw / "Empty").mkdir()
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/kb/files")

    assert response.status_code == 200
    entries = {e["name"]: e for e in response.json()["files"]}
    assert entries["Papers"]["type"] == "folder"
    assert entries["Empty"]["type"] == "folder"  # empty folder still shows
    assert entries["Papers/a.pdf"]["type"] == "file"
    assert entries["root.txt"]["type"] == "file"


def test_remote_kb_file_listing_is_empty_without_creating_local_storage(
    monkeypatch, tmp_path: Path
) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.register_lightrag_server_kb("remote", "http://localhost:9621")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/remote/files")

    assert response.status_code == 200
    assert response.json() == {"files": []}
    assert not (manager.base_dir / "remote").exists()


@pytest.mark.parametrize(
    ("method", "url", "kwargs"),
    [
        ("get", "/api/knowledge-bases/remote/files/demo.txt", {}),
        ("get", "/api/knowledge-bases/remote/file-preview-text/demo.txt", {}),
        ("delete", "/api/knowledge-bases/remote/files/demo.txt", {}),
        ("post", "/api/knowledge-bases/remote/folders", {"json": {"path": "notes"}}),
        (
            "post",
            "/api/knowledge-bases/remote/files/move",
            {"json": {"source": "demo.txt", "dest_folder": "notes"}},
        ),
        ("post", "/api/knowledge-bases/remote/upload", {"files": _upload_payload()}),
    ],
)
def test_remote_kb_rejects_local_file_operations_without_creating_storage(
    monkeypatch, tmp_path: Path, method: str, url: str, kwargs: dict
) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.register_lightrag_server_kb("remote", "http://localhost:9621")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = getattr(client, method)(url, **kwargs)

    assert response.status_code == 409
    assert "external resource" in response.json()["detail"]
    assert not (manager.base_dir / "remote").exists()


def test_list_files_returns_404_for_unknown_kb_without_creating_storage(
    monkeypatch, tmp_path: Path
) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/missing/files")

    assert response.status_code == 404
    assert not (manager.base_dir / "missing").exists()


def test_raw_file_download_rejects_traversal(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    (manager.base_dir / "secret.txt").write_text("secret", encoding="utf-8")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/kb/files/%2E%2E/secret.txt")

    assert response.status_code == 403


def test_upload_preserves_folder_structure(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/kb/upload",
            files=[("files", ("note.txt", b"hi", "text/plain"))],
            data={"rel_paths": "MyFolder/sub/note.txt"},
        )

    assert response.status_code == 200
    assert (manager.base_dir / "kb" / "raw" / "MyFolder" / "sub" / "note.txt").is_file()


def test_upload_allows_same_filename_in_different_folders(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/kb/upload",
            files=[
                ("files", ("note.txt", b"one", "text/plain")),
                ("files", ("note.txt", b"two", "text/plain")),
            ],
            data={"rel_paths": ["ModuleA/note.txt", "ModuleB/note.txt"]},
        )

    assert response.status_code == 200
    assert (manager.base_dir / "kb" / "raw" / "ModuleA" / "note.txt").is_file()
    assert (manager.base_dir / "kb" / "raw" / "ModuleB" / "note.txt").is_file()


def test_upload_places_a_batch_under_dest_subdir(monkeypatch, tmp_path: Path) -> None:
    """A folder pick reports paths relative to the chosen directory, so its
    ancestors never reach the server. dest_subdir re-attaches the batch where
    it belongs instead of stacking every batch at the KB root (#866)."""
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/kb/upload",
            files=[("files", ("README.txt", b"cli", "text/plain"))],
            data={
                "rel_paths": "DingTalkCLI/README.txt",
                "dest_subdir": "AppDev",
            },
        )

    assert response.status_code == 200
    raw = manager.base_dir / "kb" / "raw"
    assert (raw / "AppDev" / "DingTalkCLI" / "README.txt").is_file()
    assert not (raw / "DingTalkCLI").exists()


def test_upload_dest_subdir_refuses_traversal(monkeypatch, tmp_path: Path) -> None:
    """dest_subdir is caller-supplied, so it goes through the same guard as a
    directory upload's own relative path — it can never escape raw/."""
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/kb/upload",
            files=[("files", ("note.txt", b"hi", "text/plain"))],
            data={"dest_subdir": "../../escaped"},
        )

    assert response.status_code == 400
    assert not (manager.base_dir.parent / "escaped").exists()


def test_upload_without_dest_subdir_is_unchanged(monkeypatch, tmp_path: Path) -> None:
    """The parameter is optional; omitting it keeps the previous placement."""
    manager = _ready_kb_manager(tmp_path)
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    async def _noop_upload_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_upload_processing_task", _noop_upload_task)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/kb/upload",
            files=[("files", ("note.txt", b"hi", "text/plain"))],
            data={"rel_paths": "Folder/note.txt"},
        )

    assert response.status_code == 200
    assert (manager.base_dir / "kb" / "raw" / "Folder" / "note.txt").is_file()


def test_move_file_into_folder(monkeypatch, tmp_path: Path) -> None:
    manager = _ready_kb_manager(tmp_path)
    raw = manager.base_dir / "kb" / "raw"
    (raw / "demo.txt").write_text("hi", encoding="utf-8")
    (raw / "Papers").mkdir()
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/kb/files/move",
            json={"source": "demo.txt", "dest_folder": "Papers"},
        )

    assert response.status_code == 200
    assert (raw / "Papers" / "demo.txt").is_file()
    assert not (raw / "demo.txt").exists()


def test_list_files_preserves_kb_named_default(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["actual-kb"] = {
        "path": "actual-kb",
        "status": "ready",
    }
    manager.config["knowledge_bases"]["default"] = {
        "path": "default",
        "status": "ready",
    }
    actual_raw = manager.base_dir / "actual-kb" / "raw"
    actual_raw.mkdir(parents=True)
    (actual_raw / "actual.txt").write_text("hello", encoding="utf-8")
    default_raw = manager.base_dir / "default" / "raw"
    default_raw.mkdir(parents=True)
    (default_raw / "default.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/default/files")

    assert response.status_code == 200
    assert response.json()["files"][0]["name"] == "default.txt"


def test_file_preview_text_accepts_default_alias(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["actual-kb"] = {
        "path": "actual-kb",
        "status": "ready",
    }
    raw_dir = manager.base_dir / "actual-kb" / "raw"
    raw_dir.mkdir(parents=True)
    target = raw_dir / "slides.pptx"
    target.write_bytes(b"PK\x03\x04")
    calls: dict[str, object] = {}

    def _fake_extract(path: Path, **kwargs) -> str:
        calls["path"] = path
        calls["kwargs"] = kwargs
        return "--- Slide 1 ---\nTitle"

    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "extract_text_from_path", _fake_extract)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/default/file-preview-text/slides.pptx")

    assert response.status_code == 200
    assert response.text == "--- Slide 1 ---\nTitle"
    assert calls["path"] == target
    assert calls["kwargs"]["max_chars"] == 200_000


def test_file_preview_text_returns_422_for_extraction_errors(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["actual-kb"] = {
        "path": "actual-kb",
        "status": "ready",
    }
    raw_dir = manager.base_dir / "actual-kb" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "slides.pptx").write_bytes(b"PK\x03\x04")
    extraction_error = knowledge_router_module.DocumentExtractionError

    def _fake_extract(*_args, **_kwargs) -> str:
        raise extraction_error("slides.pptx: no extractable text")

    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "extract_text_from_path", _fake_extract)

    with TestClient(_build_app()) as client:
        response = client.get("/api/knowledge-bases/actual-kb/file-preview-text/slides.pptx")

    assert response.status_code == 422
    assert "no extractable text" in response.json()["detail"]


def test_reindex_accepts_default_alias(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    (manager.base_dir / "actual-kb").mkdir(parents=True, exist_ok=True)
    manager.config["knowledge_bases"]["actual-kb"] = {
        "path": "actual-kb",
        "status": "ready",
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", manager.base_dir)

    class _Signature:
        def hash(self) -> str:
            return "sig"

    embedding_signature = importlib.import_module("deeptutor.services.rag.embedding_signature")
    index_versioning = importlib.import_module("deeptutor.services.rag.index_versioning")
    monkeypatch.setattr(
        embedding_signature, "signature_from_embedding_config", lambda: _Signature()
    )
    monkeypatch.setattr(index_versioning, "find_matching_version", lambda *_args, **_kwargs: None)

    async def _noop_reindex_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_reindex_task", _noop_reindex_task)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/default/reindex")

    assert response.status_code == 200
    body = response.json()
    assert body["noop"] is False
    assert isinstance(body.get("task_id"), str) and body["task_id"]
    assert manager.config["knowledge_bases"]["actual-kb"]["status"] == "initializing"


def test_reindex_error_status_bypasses_existing_match_noop(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    (manager.base_dir / "failed-kb").mkdir(parents=True, exist_ok=True)
    manager.config["knowledge_bases"]["failed-kb"] = {
        "path": "failed-kb",
        "status": "error",
        "progress": {"stage": "error", "message": "previous indexing failed"},
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", manager.base_dir)

    class _Signature:
        def hash(self) -> str:
            return "sig"

    embedding_signature = importlib.import_module("deeptutor.services.rag.embedding_signature")
    index_versioning = importlib.import_module("deeptutor.services.rag.index_versioning")
    monkeypatch.setattr(
        embedding_signature, "signature_from_embedding_config", lambda: _Signature()
    )
    monkeypatch.setattr(
        index_versioning,
        "find_matching_version",
        lambda *_args, **_kwargs: {"layout": "flat", "ready": True},
    )

    async def _noop_reindex_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_reindex_task", _noop_reindex_task)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/failed-kb/reindex")

    assert response.status_code == 200
    body = response.json()
    assert body["noop"] is False
    assert isinstance(body.get("task_id"), str) and body["task_id"]
    assert manager.config["knowledge_bases"]["failed-kb"]["status"] == "initializing"




def test_reindex_records_only_files_confirmed_in_llamaindex(monkeypatch, tmp_path: Path) -> None:
    """A reindexed file is a duplicate; one skipped by parsing remains retryable (#1481)."""
    from deeptutor.knowledge.add_documents import DocumentAdder

    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    indexed = raw_dir / "indexed.txt"
    skipped = raw_dir / "skipped.txt"
    indexed.write_text("indexed content", encoding="utf-8")
    skipped.write_text("parse failed", encoding="utf-8")
    (kb_dir / "metadata.json").write_text(
        json.dumps({"file_hashes": {"removed.txt": "stale"}}), encoding="utf-8"
    )
    (base_dir / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "kb": {"path": "kb", "rag_provider": "llamaindex", "status": "processing"}
                }
            }
        ),
        encoding="utf-8",
    )

    class _SuccessfulRagService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def initialize(self, *_args, **kwargs) -> bool:
            kwargs["indexed_file_callback"]([str(indexed)])
            _write_ready_llamaindex_version(kb_dir)
            return True

    rag_service_module = importlib.import_module("deeptutor.services.rag.service")
    monkeypatch.setattr(rag_service_module, "RAGService", _SuccessfulRagService)

    asyncio.run(
        knowledge_router_module.run_reindex_task(
            kb_name="kb",
            base_dir=str(base_dir),
            task_id="reindex-hashes-test",
            signature_hash="sig",
        )
    )

    metadata = json.loads((kb_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["file_hashes"] == {
        "indexed.txt": hashlib.sha256(b"indexed content").hexdigest()
    }
    assert metadata["last_indexed_count"] == 1
    progress = json.loads((kb_dir / ".progress.json").read_text(encoding="utf-8"))
    assert progress["indexed_count"] == 1
    adder = DocumentAdder("kb", base_dir=str(base_dir), rag_provider="llamaindex")
    duplicate = tmp_path / "indexed.txt"
    duplicate.write_text("indexed content", encoding="utf-8")
    retry = tmp_path / "skipped.txt"
    retry.write_text("parse failed", encoding="utf-8")
    assert adder.add_documents([str(duplicate)]) == []
    assert adder.add_documents([str(retry)]) == [skipped]








def test_retry_error_status_queues_reindex(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    (manager.base_dir / "failed-kb").mkdir(parents=True, exist_ok=True)
    manager.config["knowledge_bases"]["failed-kb"] = {
        "path": "failed-kb",
        "status": "error",
        "progress": {"stage": "error", "message": "previous indexing failed"},
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", manager.base_dir)

    class _Signature:
        def hash(self) -> str:
            return "sig"

    embedding_signature = importlib.import_module("deeptutor.services.rag.embedding_signature")
    index_versioning = importlib.import_module("deeptutor.services.rag.index_versioning")
    monkeypatch.setattr(
        embedding_signature, "signature_from_embedding_config", lambda: _Signature()
    )
    monkeypatch.setattr(
        index_versioning,
        "find_matching_version",
        lambda *_args, **_kwargs: {"layout": "flat", "ready": True},
    )

    async def _noop_reindex_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_reindex_task", _noop_reindex_task)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/failed-kb/retry")

    assert response.status_code == 200
    body = response.json()
    assert body["noop"] is False
    assert isinstance(body.get("task_id"), str) and body["task_id"]
    assert manager.config["knowledge_bases"]["failed-kb"]["status"] == "initializing"


def test_retry_rejects_non_error_kb(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["ready-kb"] = {
        "path": "ready-kb",
        "status": "ready",
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", manager.base_dir)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/ready-kb/retry")

    assert response.status_code == 409
    assert "not in an error state" in response.json()["detail"]


def test_reindex_bypasses_existing_match_when_vectors_are_invalid(
    monkeypatch, tmp_path: Path
) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    manager.config["knowledge_bases"]["bad-index-kb"] = {
        "path": "bad-index-kb",
        "status": "ready",
    }
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", manager.base_dir)

    class _Signature:
        def hash(self) -> str:
            return "sig"

    kb_dir = manager.base_dir / "bad-index-kb"
    version_dir = kb_dir / "version-1"
    version_dir.mkdir(parents=True)
    (version_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (version_dir / "index_store.json").write_text("{}", encoding="utf-8")
    (version_dir / "meta.json").write_text(
        json.dumps({"signature": "sig", "version": "version-1"}),
        encoding="utf-8",
    )
    (version_dir / "default__vector_store.json").write_text(
        json.dumps({"embedding_dict": {"bad-node": [0.1, None, 0.3]}}),
        encoding="utf-8",
    )

    embedding_signature = importlib.import_module("deeptutor.services.rag.embedding_signature")
    monkeypatch.setattr(
        embedding_signature, "signature_from_embedding_config", lambda: _Signature()
    )

    async def _noop_reindex_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_reindex_task", _noop_reindex_task)

    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/bad-index-kb/reindex")

    assert response.status_code == 200
    body = response.json()
    assert body["noop"] is False
    assert isinstance(body.get("task_id"), str) and body["task_id"]
    assert manager.config["knowledge_bases"]["bad-index-kb"]["status"] == "initializing"


def test_update_config_coerces_legacy_provider_to_llamaindex() -> None:
    """Legacy `rag_provider` values are accepted and normalized to llamaindex."""

    class _FakeConfigService:
        def __init__(self) -> None:
            self.config: dict = {}

        def set_kb_config(self, kb_name: str, config: dict) -> None:
            self.kb_name = kb_name
            self.config = config

        def get_kb_config(self, _kb_name: str) -> dict:
            return self.config

    fake_service = _FakeConfigService()

    config_module = importlib.import_module("deeptutor.services.config")
    app = _build_app()

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(config_module, "get_kb_config_service", lambda: fake_service)
        with TestClient(app) as client:
            response = client.put(
                "/api/knowledge-bases/demo/config",
                json={"rag_provider": "raganything"},
            )

    assert response.status_code in {200, 204}
    assert fake_service.config.get("rag_provider") == "native"


def test_update_config_preserves_known_provider() -> None:
    class _FakeConfigService:
        def __init__(self) -> None:
            self.config: dict = {}

        def set_kb_config(self, kb_name: str, config: dict) -> None:
            self.kb_name = kb_name
            self.config = config

        def get_kb_config(self, _kb_name: str) -> dict:
            return self.config

    fake_service = _FakeConfigService()

    config_module = importlib.import_module("deeptutor.services.config")
    app = _build_app()

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(config_module, "get_kb_config_service", lambda: fake_service)
        with TestClient(app) as client:
            response = client.put(
                "/api/knowledge-bases/demo/config",
                json={"rag_provider": "pageindex-oss"},
            )

    assert response.status_code in {200, 204}
    assert fake_service.config.get("rag_provider") == "pageindex-oss"


def test_update_config_rejects_provider_change_for_ready_index(monkeypatch, tmp_path: Path) -> None:
    kb_dir = tmp_path / "demo"
    kb_dir.mkdir(parents=True)
    _write_ready_llamaindex_version(kb_dir)

    class _FakeConfigService:
        def __init__(self) -> None:
            self.config: dict = {"rag_provider": "native"}

        def set_kb_config(self, kb_name: str, config: dict) -> None:
            self.kb_name = kb_name
            self.config.update(config)

        def get_kb_config(self, _kb_name: str) -> dict:
            return dict(self.config)

    fake_service = _FakeConfigService()
    config_module = importlib.import_module("deeptutor.services.config")

    monkeypatch.setattr(config_module, "get_kb_config_service", lambda: fake_service)
    monkeypatch.setattr(knowledge_router_module, "_current_kb_base_dir", lambda: tmp_path)

    with TestClient(_build_app()) as client:
        response = client.put(
            "/api/knowledge-bases/demo/config",
            json={"rag_provider": "pageindex-oss"},
        )

    assert response.status_code == 409
    assert "ready native index" in response.json()["detail"]
    assert fake_service.config["rag_provider"] == "native"


def test_rag_providers_marks_linkable() -> None:
    with TestClient(_build_app()) as client:
        providers = client.get("/api/knowledge-bases/rag-providers").json()["providers"]
    by_id = {p["id"]: p for p in providers}
    assert by_id["native"]["linkable"] is True
    assert by_id["pageindex-oss"]["linkable"] is False


def test_probe_folder_endpoint_finds_ready_index(tmp_path: Path) -> None:
    version = tmp_path / "version-1"
    version.mkdir()
    (version / "docstore.json").write_text("{}", encoding="utf-8")
    (version / "index_store.json").write_text("{}", encoding="utf-8")
    (version / "meta.json").write_text(
        json.dumps({"version": "version-1", "signature": "x", "layout": "flat"}),
        encoding="utf-8",
    )

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/probe-folder",
            json={"folder_path": str(tmp_path), "rag_provider": "llamaindex"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["version"] == "version-1"


def test_probe_folder_endpoint_rejects_pageindex(tmp_path: Path) -> None:
    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases/probe-folder",
            json={"folder_path": str(tmp_path), "rag_provider": "pageindex"},
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["error"]


















def test_assert_not_connected_kb_blocks_connected_writes() -> None:
    from fastapi import HTTPException

    guard = knowledge_router_module._assert_not_connected_kb
    for kind in ("linked", "obsidian", "lightrag_server", "weknora"):
        with pytest.raises(HTTPException) as excinfo:
            guard("kb", {"type": kind})
        assert excinfo.value.status_code == 409
    # An ordinary KB is writable — the guard is a no-op.
    guard("kb", {"path": "kb", "status": "ready"})


def _write_upload_task_kb(tmp_path: Path) -> Path:
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "kb"
    (kb_dir / "raw").mkdir(parents=True)
    _write_ready_llamaindex_version(kb_dir)
    (base_dir / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "kb": {
                        "path": "kb",
                        "rag_provider": "llamaindex",
                        "status": "ready",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return base_dir


def test_create_pageindex_oss_persists_optional_mode(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "KnowledgeBaseInitializer", _FakeInitializer)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")
    preflight = importlib.import_module("deeptutor.services.rag.preflight")
    monkeypatch.setattr(preflight, "engine_preflight", lambda _provider: {"ok": True, "checks": []})

    async def _noop_init_task(*_args, **_kwargs):
        return None

    monkeypatch.setattr(knowledge_router_module, "run_initialization_task", _noop_init_task)
    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={
                "name": "kb-oss",
                "rag_provider": "pageindex-oss",
                "pageindex_mode": "standard",
            },
            files=[("files", ("demo.pdf", b"%PDF-1.4\n", "application/pdf"))],
        )

    assert response.status_code == 200
    entry = manager.config["knowledge_bases"]["kb-oss"]
    assert entry["rag_provider"] == "pageindex-oss"
    assert entry["pageindex_mode"] == "standard"






def test_create_rejects_indexing_selection_for_other_provider_before_registration(
    monkeypatch, tmp_path: Path
) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", manager.base_dir)

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={
                "name": "wrong-provider",
                "rag_provider": "llamaindex",
                "indexing_llm": json.dumps({"profile_id": "profile-1", "model_id": "model-1"}),
            },
        )

    assert response.status_code == 400
    assert manager.config["knowledge_bases"] == {}








def test_create_pageindex_oss_rejects_unparsed_formats(monkeypatch, tmp_path: Path) -> None:
    manager = _FakeKBManager(tmp_path / "knowledge_bases")
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_kb_base_dir", tmp_path / "knowledge_bases")
    preflight = importlib.import_module("deeptutor.services.rag.preflight")
    monkeypatch.setattr(preflight, "engine_preflight", lambda _provider: {"ok": True, "checks": []})

    with TestClient(_build_app()) as client:
        response = client.post(
            "/api/knowledge-bases",
            data={"name": "kb-oss-binary", "rag_provider": "pageindex-oss"},
            files=[
                (
                    "files",
                    (
                        "demo.binary",
                        b"placeholder",
                        "application/octet-stream",
                    ),
                )
            ],
        )

    assert response.status_code == 400
    assert ".pdf" in response.json()["detail"]
    assert "kb-oss-binary" not in manager.config["knowledge_bases"]


def test_upload_progress_counts_completed_files_and_reports_reliable_stages(
    monkeypatch, tmp_path: Path
) -> None:
    base_dir = _write_upload_task_kb(tmp_path)
    source = tmp_path / "ok.txt"
    source.write_text("ok", encoding="utf-8")

    class _SuccessfulRagService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, *_args, **_kwargs) -> bool:
            return True

    monkeypatch.setattr(
        "deeptutor.knowledge.add_documents.RAGService",
        _SuccessfulRagService,
    )
    updates: list[tuple[str, int, int]] = []
    original_update = knowledge_router_module.ProgressTracker.update

    def _record_update(self, stage, message="", current=0, total=0, **kwargs):
        # Producers name a template plus its values so the web log box can
        # translate; record the line a consumer actually sees, which is what
        # this test is about.
        from deeptutor.knowledge.progress_tracker import render_message_template

        key = kwargs.get("message_key")
        rendered = message or (
            render_message_template(key, kwargs.get("message_params") or {}) if key else ""
        )
        updates.append((rendered, current, total))
        return original_update(
            self,
            stage,
            message,
            current=current,
            total=total,
            **kwargs,
        )

    monkeypatch.setattr(knowledge_router_module.ProgressTracker, "update", _record_update)

    asyncio.run(
        knowledge_router_module.run_upload_processing_task(
            kb_name="kb",
            base_dir=str(base_dir),
            uploaded_file_paths=[str(source)],
            task_id="upload-progress-test",
            rag_provider="llamaindex",
        )
    )

    assert updates == [
        ("Validating 1 file(s)...", 0, 1),
        ("Staged 1 new file(s)", 0, 1),
        ("Indexing ok.txt", 0, 1),
        ("Indexed ok.txt", 1, 1),
        ("Saving metadata...", 1, 1),
        ("Successfully processed 1 files!", 1, 1),
    ]






def test_llamaindex_config_endpoint_round_trips_vector_index_knobs(
    monkeypatch, tmp_path: Path
) -> None:
    """The vector-index form depends on every field surviving a save/reload."""
    service = RuntimeSettingsService(tmp_path, process_env={})
    monkeypatch.setattr(config_module, "get_runtime_settings_service", lambda: service)

    client = TestClient(_build_app())
    initial = client.get("/api/knowledge-bases/rag-pipelines/llamaindex/config")
    assert initial.status_code == 200
    assert initial.json()["vector_index_type"] == "flat"

    saved = client.put(
        "/api/knowledge-bases/rag-pipelines/llamaindex/config",
        json={
            "vector_index_type": "hnsw",
            "hnsw_m": 24,
            "hnsw_ef_construction": 128,
            "hnsw_ef_search": 48,
        },
    )
    assert saved.status_code == 200
    assert saved.json()["vector_index_type"] == "hnsw"
    assert saved.json()["hnsw_m"] == 24
    assert saved.json()["hnsw_ef_construction"] == 128
    assert saved.json()["hnsw_ef_search"] == 48

    again = client.get("/api/knowledge-bases/rag-pipelines/llamaindex/config").json()
    assert again["vector_index_type"] == "hnsw"
    assert again["hnsw_ef_search"] == 48


def test_llamaindex_config_endpoint_round_trips_reranker_knobs(monkeypatch, tmp_path: Path) -> None:
    """The reranker form depends on both fields surviving save/reload."""
    service = RuntimeSettingsService(tmp_path, process_env={})
    monkeypatch.setattr(config_module, "get_runtime_settings_service", lambda: service)

    client = TestClient(_build_app())
    initial = client.get("/api/knowledge-bases/rag-pipelines/llamaindex/config")
    assert initial.status_code == 200
    assert initial.json()["reranker_model"] == ""
    assert initial.json()["rerank_top_k"] == 20

    saved = client.put(
        "/api/knowledge-bases/rag-pipelines/llamaindex/config",
        json={
            "reranker_model": " BAAI/bge-reranker-base ",
            "rerank_top_k": 25,
        },
    )
    assert saved.status_code == 200
    assert saved.json()["reranker_model"] == "BAAI/bge-reranker-base"
    assert saved.json()["rerank_top_k"] == 25

    again = client.get("/api/knowledge-bases/rag-pipelines/llamaindex/config").json()
    assert again["reranker_model"] == "BAAI/bge-reranker-base"
    assert again["rerank_top_k"] == 25










def test_delete_by_body_reaches_a_name_the_path_route_cannot(monkeypatch, tmp_path: Path) -> None:
    """A slash in the name breaks path addressing, not the manager.

    uvicorn percent-decodes the request path before routing, so ``%2F`` is a
    real separator by the time Starlette matches ``{kb_name}`` — compiled to
    ``[^/]+``, which cannot span it. Names like this were registered before
    the ``register_*`` methods validated one, and the only way out was hand
    editing ``kb_config.json``. Deleting by body sidesteps the path entirely.
    """
    manager = _real_manager(monkeypatch, tmp_path)
    # Written straight into the config: registering it through the manager is
    # exactly what is refused now, and the point is to clean up what predates
    # that guard.
    manager.config.setdefault("knowledge_bases", {})["数学/物理"] = {
        "path": "数学/物理",
        "type": "weknora",
        "server_url": "http://localhost:8080",
        "knowledge_base_id": "kb-1",
    }
    manager._save_config()

    with TestClient(_build_app()) as client:
        stranded = client.delete("/api/knowledge-bases/数学/物理")
        assert stranded.status_code == 404

        removed = client.post("/api/knowledge-bases/delete", json={"name": "数学/物理"})

    assert removed.status_code == 200
    assert "数学/物理" not in manager._load_config().get("knowledge_bases", {})


def test_delete_reports_a_missing_knowledge_base_as_404(monkeypatch, tmp_path: Path) -> None:
    """The catch-all used to swallow the 404 and answer 500 with it inside."""
    _real_manager(monkeypatch, tmp_path)
    with TestClient(_build_app()) as client:
        response = client.post("/api/knowledge-bases/delete", json={"name": "never-created"})
    assert response.status_code == 404


def test_delete_kb_file_success_and_traversal(monkeypatch, tmp_path: Path) -> None:
    manager = _real_manager(monkeypatch, tmp_path)
    kb_dir = tmp_path / "kbs" / "chem"
    kb_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    test_file = raw_dir / "notes.txt"
    test_file.write_text("chemical reaction formulas")
    manager.config.setdefault("knowledge_bases", {})["chem"] = {
        "rag_provider": "llamaindex",
        "status": "ready",
    }
    manager._save_config()

    with TestClient(_build_app()) as client:
        # Non-existent file
        res_404 = client.delete("/api/knowledge-bases/chem/files/nonexistent.txt")
        assert res_404.status_code == 404

        # Successful deletion
        res_ok = client.delete("/api/knowledge-bases/chem/files/notes.txt")
        assert res_ok.status_code == 200
        assert res_ok.json()["status"] == "ok"
        assert not test_file.exists()


@pytest.mark.parametrize("first_upload_fails", [False, True])
def test_create_empty_llamaindex_kb_then_upload_and_retry(
    monkeypatch, tmp_path, first_upload_fails
):
    """The Web's empty-KB workflow can index, retry, and add another file (#1458)."""
    from fastapi import BackgroundTasks

    from deeptutor.knowledge.manager import KnowledgeBaseManager
    from deeptutor.knowledge.progress_tracker import ProgressTracker

    base = tmp_path / "knowledge_bases"
    base.mkdir()
    manager = KnowledgeBaseManager(base_dir=str(base))
    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_router_module, "_current_kb_base_dir", lambda: base)
    monkeypatch.setattr(knowledge_router_module, "_assert_provider_ready", lambda *_a, **_k: None)
    calls = []

    class Rag:
        def __init__(self, *_a, **_k):
            pass

        async def add_documents(self, kb_name, files, **_kwargs):
            calls.append(list(files))
            if first_upload_fails and len(calls) == 1:
                raise RuntimeError("temporary indexing failure")
            version = base / kb_name / "version-1"
            version.mkdir(exist_ok=True)
            for name in ("docstore.json", "index_store.json"):
                (version / name).write_text("{}")
            (version / "meta.json").write_text(
                json.dumps({"provider": "llamaindex", "version": "version-1"})
            )
            return True

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", Rag)

    async def workflow():
        await knowledge_router_module.create_knowledge_base(
            BackgroundTasks(),
            name="Medicine",
            files=[],
            rag_provider="llamaindex",
            pageindex_mode="",
            search_mode="",
            rel_paths=None,
            indexing_llm="",
        )
        kb_dir = base / "Medicine"
        assert not (kb_dir / "version-1").exists()
        source = kb_dir / "raw" / "first.txt"
        source.write_text("First document", encoding="utf-8")

        async def upload(file, task):
            await knowledge_router_module.run_upload_processing_task(
                "Medicine", str(base), [str(file)], task, rag_provider="llamaindex"
            )

        await upload(source, "empty-kb-first")
        if first_upload_fails:
            assert ProgressTracker("Medicine", base).get_progress()["stage"] == "error"
            metadata = json.loads((kb_dir / "metadata.json").read_text())
            assert not metadata.get("file_hashes", {}).get("first.txt")
            await upload(source, "empty-kb-retry")
        assert ProgressTracker("Medicine", base).get_progress()["stage"] == "completed"
        second = kb_dir / "raw" / "second.txt"
        second.write_text("Second document", encoding="utf-8")
        await upload(second, "empty-kb-second")
        assert ProgressTracker("Medicine", base).get_progress()["stage"] == "completed"
        metadata = json.loads((kb_dir / "metadata.json").read_text())
        assert set(metadata["file_hashes"]) == {"first.txt", "second.txt"}
        assert len(calls) == (3 if first_upload_fails else 2)

    asyncio.run(workflow())


@pytest.mark.asyncio
async def test_slow_catalog_read_leaves_event_loop_responsive(monkeypatch):
    """The single-worker API can serve other work during disk probes (#1711)."""
    import asyncio
    from contextvars import ContextVar
    from threading import Event

    started, release = Event(), Event()
    request_scope = ContextVar("test_catalog_scope", default="missing")

    def slow_list():
        assert request_scope.get() == "workspace-user"
        started.set()
        assert release.wait(timeout=2)
        return []

    monkeypatch.setattr(knowledge_router_module, "_list_knowledge_bases", slow_list)
    token = request_scope.set("workspace-user")
    task = asyncio.create_task(knowledge_router_module.list_knowledge_bases())
    try:
        await asyncio.wait_for(asyncio.to_thread(started.wait), timeout=1)
        # This await must run while the filesystem worker is still blocked.
        await asyncio.sleep(0)
        assert not task.done()
    finally:
        release.set()
        request_scope.reset(token)
    assert await task == []


@pytest.mark.asyncio
async def test_health_counts_registry_without_constructing_index_manager(tmp_path, monkeypatch):
    config = tmp_path / "kb_config.json"
    config.write_text(json.dumps({"knowledge_bases": {"one": {}, "two": {}}}))
    monkeypatch.setattr(knowledge_router_module, "current_kb_base_dir", lambda: tmp_path)

    def unexpected_manager():
        raise AssertionError("health must not initialize or probe indexes")

    monkeypatch.setattr(knowledge_router_module, "get_kb_manager", unexpected_manager)
    result = await knowledge_router_module.health_check()
    assert result["status"] == "ok"
    assert result["knowledge_bases_count"] == 2


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/knowledge-bases/missing-kb"),
        ("DELETE", "/api/knowledge-bases/missing-kb"),
        ("PUT", "/api/knowledge-bases/default/missing-kb"),
        ("GET", "/api/knowledge-bases/missing-kb/progress"),
        ("POST", "/api/knowledge-bases/missing-kb/progress/clear"),
        ("POST", "/api/knowledge-bases/missing-kb/reindex"),
        ("POST", "/api/knowledge-bases/missing-kb/retry"),
        ("GET", "/api/knowledge-bases/missing-kb/linked-folders"),
        ("DELETE", "/api/knowledge-bases/missing-kb/linked-folders/x"),
        ("POST", "/api/knowledge-bases/missing-kb/sync-folder/x"),
        ("GET", "/api/knowledge-bases/missing-kb/github-sources"),
        ("DELETE", "/api/knowledge-bases/missing-kb/github-source/x"),
        ("POST", "/api/knowledge-bases/missing-kb/sync-github"),
        ("GET", "/api/knowledge-bases/missing-kb/web-sources"),
        ("GET", "/api/knowledge-bases/missing-kb/web-source-sync"),
        ("DELETE", "/api/knowledge-bases/missing-kb/web-source/x"),
        ("POST", "/api/knowledge-bases/missing-kb/web-source/x/cancel"),
        ("GET", "/api/knowledge-bases/missing-kb/web-source/x/pairings"),
        ("POST", "/api/knowledge-bases/missing-kb/web-source/x/retry"),
        ("POST", "/api/knowledge-bases/missing-kb/sync-web"),
    ],
)
def test_missing_kb_returns_404_instead_of_500(method: str, path: str) -> None:
    """The resolver raises ``AccessError``; the routes' re-raise guards must let it
    reach the app handler instead of their ``except Exception`` turning it into 500."""
    from deeptutor.api.main import app

    response = TestClient(app, raise_server_exceptions=False).request(method, path, json={})

    assert response.status_code == 404, response.text
