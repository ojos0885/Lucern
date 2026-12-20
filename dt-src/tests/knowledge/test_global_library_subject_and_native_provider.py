"""Tests for global account:kb:* library, provenance_label, PATCH /subject, readiness & smooth native transition."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
import pytest

from deeptutor.core.errors import AccessError
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.multi_user.context import reset_current_user, set_current_user
from deeptutor.multi_user.grants import save_grant
from deeptutor.multi_user.identity import save_user
from deeptutor.multi_user.knowledge_access import (
    account_kb_manager,
    current_kb_manager,
    list_visible_knowledge_bases,
)
from deeptutor.multi_user.models import CurrentUser, UserScope
from deeptutor.multi_user.paths import admin_scope, get_account_path_service
from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService
from deeptutor.services.config.runtime_settings import RuntimeSettingsService
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.chunk_types import Document, MockEmbedding, Settings
from deeptutor.services.rag.factory import (
    DEFAULT_PROVIDER,
    KNOWN_PROVIDERS,
    LEGACY_LLAMAINDEX_PROVIDER,
    NATIVE_PROVIDER,
    PAGEINDEX_OSS_PROVIDER,
    normalize_provider_name,
    retired_provider_notice,
    version_matches_provider,
)
from deeptutor.services.rag.index_probe import has_ready_provider_index, inspect_provider_index
from deeptutor.services.rag.index_versioning import EmbeddingSignature, write_version_meta
from deeptutor.services.rag.pipelines.native import storage
from deeptutor.services.rag.service import RAGService
from deeptutor.services.workspace import ContentWorkspaceService
from deeptutor.services.workspace.context import workspace_context


@pytest.fixture(autouse=True)
def _isolate_test_runtime(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
):
    from deeptutor.multi_user import knowledge_access, paths as mu_paths
    from deeptutor.services.path_service import PathService
    from deeptutor.services.workspace import service as workspace_service_mod

    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    monkeypatch.setenv("DEEPTUTOR_USER_DIR", str(mu_isolated_root / "data" / "user"))
    PathService.reset_instance()
    mu_paths._path_services.clear()
    knowledge_access._manager_for.cache_clear()
    monkeypatch.setattr(workspace_service_mod, "_service", ContentWorkspaceService())
    yield
    PathService.reset_instance()
    mu_paths._path_services.clear()
    knowledge_access._manager_for.cache_clear()


@pytest.fixture
def as_user(mu_isolated_root: Path):
    @contextmanager
    def _scope(uid: str, *, role: str = "user", username: str | None = None):
        scope = (
            admin_scope()
            if role == "admin"
            else UserScope(
                kind="user",
                user_id=uid,
                root=(mu_isolated_root / "data" / "users" / uid).resolve(),
            )
        )
        token = set_current_user(
            CurrentUser(id=uid, username=username or uid, role=role, scope=scope)
        )
        try:
            yield
        finally:
            reset_current_user(token)

    return _scope


def _build_test_app() -> FastAPI:
    from deeptutor.api.routers import auth, dashboard, knowledge

    app = FastAPI()

    @app.exception_handler(AccessError)
    async def _access_error_handler(_request, exc: AccessError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    app.include_router(knowledge.router, prefix="/api", dependencies=[Depends(auth.require_auth)])
    app.include_router(
        dashboard.router, prefix="/api/dashboard", dependencies=[Depends(auth.require_auth)]
    )
    return app


def test_create_kb_in_workspace_defaults_to_global_account_and_is_visible(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import auth, knowledge
    from deeptutor.services import config as config_module

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    monkeypatch.setattr(config_module, "load_config_with_main", lambda *_args: {})
    monkeypatch.setattr(knowledge, "_assert_provider_ready", lambda *_args: None)

    ws = ContentWorkspaceService().create_workspace("初中数学")
    ws_id = ws["workspace_id"]

    with TestClient(_build_test_app()) as client:
        create_resp = client.post(
            "/api/knowledge-bases",
            data={"name": "prob-stats-zju4"},
            headers={"x-deeptutor-workspace": ws_id},
        )
        assert create_resp.status_code == 200, create_resp.text
        created = create_resp.json()
        assert created["id"] == "account:kb:prob-stats-zju4"

        account_root = get_account_path_service().get_knowledge_bases_root()
        assert (account_root / "prob-stats-zju4").is_dir()
        with workspace_context(ws_id):
            assert not (current_kb_manager().base_dir / "prob-stats-zju4").exists()

        # Visible in both workspace-scoped listing and resource_library=true (library_viewer active)
        ws_list = client.get(
            "/api/knowledge-bases",
            headers={"x-deeptutor-workspace": ws_id},
        )
        assert ws_list.status_code == 200
        ws_rows = {row["name"]: row for row in ws_list.json()}
        assert "prob-stats-zju4" in ws_rows
        assert ws_rows["prob-stats-zju4"]["id"] == "account:kb:prob-stats-zju4"
        assert ws_rows["prob-stats-zju4"]["provenance_label"] == ""
        assert ws_rows["prob-stats-zju4"]["metadata"]["rag_provider"] == "native"

        lib_list = client.get(
            "/api/knowledge-bases?resource_library=true",
            headers={"x-deeptutor-workspace": ws_id},
        )
        assert lib_list.status_code == 200
        lib_rows = {row["name"]: row for row in lib_list.json()}
        assert "prob-stats-zju4" in lib_rows
        assert lib_rows["prob-stats-zju4"]["id"] == "account:kb:prob-stats-zju4"
        assert lib_rows["prob-stats-zju4"]["provenance_label"] == ""


def test_personal_kbs_have_empty_provenance_while_dashboard_falls_back(
    as_user, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import auth
    from deeptutor.services import auth as auth_service

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)

    with as_user("operator", role="admin"):
        ws = ContentWorkspaceService().create_workspace("初中数学")
        ws_id = ws["workspace_id"]
        acct_mgr = account_kb_manager()
        (acct_mgr.base_dir / "global-book" / "raw").mkdir(parents=True)
        acct_mgr.update_kb_status("global-book", "ready")
        with workspace_context(ws_id):
            ws_mgr = current_kb_manager()
            (ws_mgr.base_dir / "ws-book" / "raw").mkdir(parents=True)
            ws_mgr.update_kb_status("ws-book", "ready")

        # Direct list_visible_knowledge_bases in workspace without allowlist includes account:kb:*
        with workspace_context(ws_id):
            rows = {row["id"]: row for row in list_visible_knowledge_bases()}
            assert "account:kb:global-book" in rows
            assert rows["account:kb:global-book"]["provenance_label"] == ""
            assert rows["user:kb:ws-book"]["provenance_label"] == "" if "user:kb:ws-book" in rows else rows["admin:kb:ws-book"]["provenance_label"] == ""

        # Allowlist-scoped workspace preserves strict allowlist
        restricted = ContentWorkspaceService().create_workspace(
            "Restricted", resources={"knowledge_bases": ["account:kb:global-book"]}
        )
        with workspace_context(restricted["workspace_id"]):
            restricted_rows = list_visible_knowledge_bases()
            assert [r["id"] for r in restricted_rows] == ["account:kb:global-book"]

        # Dashboard source-library falls back cleanly when provenance_label == ""
        with TestClient(_build_test_app()) as client:
            dash_resp = client.get(
                "/api/dashboard/source-library/knowledge",
                headers={"x-deeptutor-workspace": ws_id},
            )
            assert dash_resp.status_code == 200
            by_id = {item["id"]: item for item in dash_resp.json()["items"]}
            assert by_id["account:kb:global-book"]["provenance_label"] == ""
            assert by_id["account:kb:global-book"]["content_workspace_name"] == "Account library"


def test_patch_subject_persists_and_rejects_invalid_or_assigned(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import auth
    from deeptutor.services import auth as auth_service

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)

    acct_mgr = account_kb_manager()
    (acct_mgr.base_dir / "zju-prob" / "raw").mkdir(parents=True)
    acct_mgr.update_kb_status("zju-prob", "ready")

    with TestClient(_build_test_app()) as client:
        ok = client.patch("/api/knowledge-bases/zju-prob/subject", json={"subject_id": "u_prob"})
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body == {
            "kb_id": "account:kb:zju-prob",
            "kb_name": "zju-prob",
            "subject_id": "u_prob",
            "subject_source": "user_override",
            "rag_provider": "native",
            "provenance_label": "",
        }

        bad_subj = client.patch(
            "/api/knowledge-bases/zju-prob/subject",
            json={"subject_id": "not_a_subject"},
        )
        assert bad_subj.status_code == 422

        missing = client.patch(
            "/api/knowledge-bases/does-not-exist/subject",
            json={"subject_id": "u_prob"},
        )
        assert missing.status_code == 404

        # Reload manager from disk and inspect list & detail endpoints
        reloaded = KnowledgeBaseManager(base_dir=str(acct_mgr.base_dir))
        info = reloaded.get_info("zju-prob")
        assert info["subject_id"] == "u_prob"
        assert info["subject_source"] == "user_override"
        assert info["metadata"]["subject_id"] == "u_prob"
        assert info["metadata"]["subject_source"] == "user_override"

        list_resp = client.get("/api/knowledge-bases")
        assert list_resp.status_code == 200
        item = next(row for row in list_resp.json() if row["name"] == "zju-prob")
        assert item["subject_id"] == "u_prob"
        assert item["subject_source"] == "user_override"
        assert item["metadata"]["subject_id"] == "u_prob"

        detail_resp = client.get("/api/knowledge-bases/zju-prob")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["subject_id"] == "u_prob"
        assert detail_resp.json()["subject_source"] == "user_override"
        assert detail_resp.json()["provenance_label"] == ""

        # A workspace cannot silently write through a shared alias.
        active_ws = ContentWorkspaceService().create_workspace("概率论空间")
        ws_patch = client.patch(
            "/api/knowledge-bases/zju-prob/subject",
            json={"subject_id": "u_calc"},
            headers={"x-deeptutor-workspace": active_ws["workspace_id"]},
        )
        assert ws_patch.status_code == 409
        assert "account:kb:zju-prob" in ws_patch.json()["detail"]
        assert client.get("/api/knowledge-bases/zju-prob").json()["subject_id"] == "u_prob"
        ws_patch = client.patch(
            "/api/knowledge-bases/account:kb:zju-prob/subject",
            json={"subject_id": "u_calc"},
            headers={"x-deeptutor-workspace": active_ws["workspace_id"]},
        )
        assert ws_patch.status_code == 200, ws_patch.text
        assert ws_patch.json()["subject_id"] == "u_calc"
        assert ws_patch.json()["subject_source"] == "user_override"
        ws_detail = client.get(
            "/api/knowledge-bases/zju-prob",
            headers={"x-deeptutor-workspace": active_ws["workspace_id"]},
        )
        assert ws_detail.status_code == 200
        assert ws_detail.json()["subject_id"] == "u_calc"

    # Read-only assigned admin KB must reject PATCH /subject with 403
    admin_mgr = KnowledgeBaseManager(base_dir=str(mu_isolated_root / "data" / "knowledge_bases"))
    (admin_mgr.base_dir / "shared-atlas" / "raw").mkdir(parents=True)
    admin_mgr.update_kb_status("shared-atlas", "ready")

    save_user("operator", "pw-hash", role="admin")
    student = save_user("student", "pw-hash", role="user")
    assert student["role"] == "user"
    save_grant(student["id"], {"knowledge_bases": [{"resource_id": "admin:kb:shared-atlas"}]})
    token_payload = auth_service.TokenPayload(username="student", role="user", user_id=student["id"])
    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth, "decode_token", lambda _tok: token_payload)

    with TestClient(_build_test_app()) as client:
        denied = client.patch(
            "/api/knowledge-bases/admin:kb:shared-atlas/subject",
            json={"subject_id": "u_calc"},
            headers={"Authorization": "Bearer student-tok"},
        )
        assert denied.status_code == 403


def test_honest_readiness_state_distinguishes_scanned_smart_toc_and_full_text(
    mu_isolated_root: Path,
) -> None:
    acct_root = get_account_path_service()
    kb_base = acct_root.get_knowledge_bases_root()
    mgr = KnowledgeBaseManager(base_dir=str(kb_base))
    hub = DocumentHub(acct_root.get_user_root())

    # 1. Scanned PDF with no outline -> scan_unindexed (even when status == "ready" & doc-ir-index exists)
    scan_dir = kb_base / "scan-empty"
    (scan_dir / "raw").mkdir(parents=True)
    scan_pdf = scan_dir / "raw" / "scan.pdf"
    scan_pdf.write_bytes(b"%PDF-1.4\n%fake-scan")
    from deeptutor.reading.extract import Extraction
    from deeptutor.reading.models import OutlineEntry

    scan_doc_id = hub.register(
        scan_pdf,
        extraction=Extraction(
            units=("", "", ""),
            unit="page",
            extractor="pymupdf",
            has_raw_view=True,
            title="Scan Book",
            render_mode="pdf",
        ),
    )
    hub.attach(scan_doc_id, "kb", "scan-empty")
    (scan_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": [scan_doc_id]}),
        encoding="utf-8",
    )
    mgr.update_kb_status("scan-empty", "ready")
    scan_info = mgr.get_info("scan-empty")
    assert scan_info["readiness_state"] == "scan_unindexed"
    assert scan_info["searchable_text_ratio"] == 0.0
    assert scan_info["outline_count"] == 0

    # 2. Scanned PDF with Smart TOC -> smart_toc_ready
    toc_dir = kb_base / "scan-smart-toc"
    (toc_dir / "raw").mkdir(parents=True)
    toc_pdf = toc_dir / "raw" / "toc.pdf"
    toc_pdf.write_bytes(b"%PDF-1.4\n%fake-smart-toc")
    toc_doc_id = hub.register(
        toc_pdf,
        extraction=Extraction(
            units=("", "", ""),
            unit="page",
            extractor="pymupdf",
            has_raw_view=True,
            title="Smart TOC Book",
            render_mode="pdf",
            outline=(
                OutlineEntry(locator=1, title="第1章 随机事件与概率", level=1, synthesised=False),
                OutlineEntry(locator=2, title="1.5 条件概率", level=2, synthesised=False),
            ),
        ),
    )
    with hub.connect() as conn:
        raw_meta = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (toc_doc_id,)
        ).fetchone()[0]
        meta = json.loads(raw_meta)
        meta["toc_source"] = "vision_smart_toc"
        meta["printed_page_offset"] = 10
        conn.execute(
            "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
            (json.dumps(meta), toc_doc_id),
        )
    hub.attach(toc_doc_id, "kb", "scan-smart-toc")
    mgr.update_kb_status("scan-smart-toc", "ready")
    toc_info = mgr.get_info("scan-smart-toc")
    assert toc_info["readiness_state"] == "smart_toc_ready"
    assert toc_info["toc_source"] == "vision_smart_toc"
    assert toc_info["printed_page_offset"] == 10
    assert toc_info["outline_count"] == 2

    # 3. Full-text PDF -> full_text_ready
    full_dir = kb_base / "full-text"
    (full_dir / "raw").mkdir(parents=True)
    full_pdf = full_dir / "raw" / "full.pdf"
    full_pdf.write_bytes(b"%PDF-1.4\n%fake-full")
    full_doc_id = hub.register(
        full_pdf,
        extraction=Extraction(
            units=("Chapter 1 Probability", "Conditional probability theorem"),
            unit="page",
            extractor="mineru",
            has_raw_view=True,
            title="Full Book",
            render_mode="pdf",
        ),
    )
    hub.attach(full_doc_id, "kb", "full-text")
    mgr.update_kb_status("full-text", "ready")
    full_info = mgr.get_info("full-text")
    assert full_info["readiness_state"] == "full_text_ready"
    assert full_info["searchable_text_ratio"] == 1.0


def test_smooth_llamaindex_to_native_transition_zero_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert DEFAULT_PROVIDER == "native"
    assert NATIVE_PROVIDER == "native"
    assert LEGACY_LLAMAINDEX_PROVIDER == "llamaindex"
    assert KNOWN_PROVIDERS == frozenset({"native", "pageindex-oss"})
    assert normalize_provider_name("llamaindex") == "native"
    assert normalize_provider_name("LlamaIndex") == "native"
    assert normalize_provider_name("") == "native"
    assert normalize_provider_name(None) == "native"
    assert retired_provider_notice("llamaindex") is None
    assert retired_provider_notice("native") is None
    assert version_matches_provider({"provider": "llamaindex", "signature": "legacy"}, "native") is True

    # Build a genuine on-disk legacy KB using llamaindex_storage/ + rag_provider="llamaindex"
    base_dir = tmp_path / "kbs"
    kb_dir = base_dir / "legacy-prob"
    (kb_dir / "raw").mkdir(parents=True)
    legacy_store = kb_dir / "llamaindex_storage"
    legacy_store.mkdir()

    monkeypatch.setattr(Settings, "_embed_model", MockEmbedding(embed_dim=4))
    storage.create_lexical_only_index(
        [Document(text="Conditional probability P(A|B) = P(AB)/P(B).")],
        legacy_store,
        show_progress=False,
    )
    (kb_dir / "metadata.json").write_text(
        json.dumps({"name": "legacy-prob", "rag_provider": "llamaindex", "needs_reindex": False}),
        encoding="utf-8",
    )
    (base_dir / "kb_config.json").write_text(
        json.dumps(
            {
                "defaults": {"default_kb": "legacy-prob", "rag_provider": "llamaindex"},
                "knowledge_bases": {
                    "legacy-prob": {
                        "path": "legacy-prob",
                        "rag_provider": "llamaindex",
                        "needs_reindex": False,
                        "status": "ready",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    assert has_ready_provider_index(kb_dir, "native") is True
    assert inspect_provider_index("llamaindex", legacy_store).ready is True

    mgr = KnowledgeBaseManager(base_dir=str(base_dir))
    info = mgr.get_info("legacy-prob")
    assert info["status"] == "ready"
    assert info["metadata"]["rag_provider"] == "native"
    assert info["metadata"]["needs_reindex"] is False
    assert "retired_provider_notice" not in info["metadata"]
    assert info["statistics"]["rag_initialized"] is True
    assert info["statistics"]["rag_provider"] == "native"
    assert info["statistics"]["needs_reindex"] is False
    assert info["statistics"]["active_match"] is True

    # Auto-registration without kb_config.json also preserves needs_reindex == False
    auto_base = tmp_path / "auto_kbs"
    auto_kb = auto_base / "auto-legacy"
    (auto_kb / "raw").mkdir(parents=True)
    auto_store = auto_kb / "llamaindex_storage"
    auto_store.mkdir()
    storage.create_lexical_only_index(
        [Document(text="Bayes theorem P(A|B) calculation.")],
        auto_store,
        show_progress=False,
    )
    (auto_kb / "metadata.json").write_text(
        json.dumps({"name": "auto-legacy", "rag_provider": "llamaindex"}),
        encoding="utf-8",
    )
    auto_mgr = KnowledgeBaseManager(base_dir=str(auto_base))
    assert "auto-legacy" in auto_mgr.list_knowledge_bases()
    auto_info = auto_mgr.get_info("auto-legacy")
    assert auto_info["status"] == "ready"
    assert auto_info["metadata"]["rag_provider"] == "native"
    assert auto_info["metadata"]["needs_reindex"] is False

    # KnowledgeBaseConfigService preserves needs_reindex == False on reload & sync_from_metadata
    cfg_svc = KnowledgeBaseConfigService(base_dir / "kb_config.json")
    cfg_svc.sync_from_metadata("legacy-prob", base_dir)
    loaded_cfg = cfg_svc.get_kb_config("legacy-prob")
    assert loaded_cfg["rag_provider"] == "native"
    assert loaded_cfg["needs_reindex"] is False

    # Read-only retrieval against legacy llamaindex_storage/ succeeds via RAGService
    svc = RAGService(kb_base_dir=str(base_dir))
    assert svc._resolve_provider("legacy-prob") == "native"
    search_res = asyncio.run(svc.search("conditional probability", "legacy-prob"))
    assert search_res["provider"] == "native"
    assert not search_res.get("needs_reindex")
    assert search_res["sources"]

    # New version meta writes "native"
    sig = EmbeddingSignature("openai", "text-embed", 4, "https://embed.test", "")
    new_ver = kb_dir / "version-1"
    new_ver.mkdir()
    (new_ver / ".building.json").write_text(json.dumps({"state": "building"}), encoding="utf-8")
    (new_ver / "docstore.json").write_text("{}", encoding="utf-8")
    (new_ver / "index_store.json").write_text("{}", encoding="utf-8")
    write_version_meta(kb_dir, sig, storage_dir=new_ver)
    written_meta = json.loads((new_ver / "meta.json").read_text(encoding="utf-8"))
    assert written_meta["provider"] == "native"


def test_native_and_llamaindex_pipeline_config_aliases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import auth
    from deeptutor.services import config as config_module

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    runtime_svc = RuntimeSettingsService(tmp_path, process_env={})
    monkeypatch.setattr(config_module, "get_runtime_settings_service", lambda: runtime_svc)

    with TestClient(_build_test_app()) as client:
        native_get = client.get("/api/knowledge-bases/rag-pipelines/native/config")
        legacy_get = client.get("/api/knowledge-bases/rag-pipelines/llamaindex/config")
        assert native_get.status_code == 200
        assert legacy_get.status_code == 200
        assert native_get.json() == legacy_get.json()

        put_resp = client.put(
            "/api/knowledge-bases/rag-pipelines/native/config",
            json={"top_k": 9},
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["top_k"] == 9
        assert client.get("/api/knowledge-bases/rag-pipelines/llamaindex/config").json()["top_k"] == 9
