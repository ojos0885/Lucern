"""Offline regressions for the reviewed local-installation patches.

All state is synthetic. HTTP/provider calls are replaced before use.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
import io
import json
from pathlib import Path
import posixpath
import ssl
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(
    "results",
    [
        [{"index": 0, "logit": 1}, {"index": 0, "logit": 2}],
        [{"index": -1, "logit": 1}, {"index": 1, "logit": 2}],
        [{"index": 0, "logit": 1}, {"index": 2, "logit": 2}],
        [{"index": True, "logit": 1}, {"index": 0, "logit": 2}],
        [{"index": 0, "logit": float("nan")}, {"index": 1, "logit": 2}],
        [{"index": 0}, {"index": 1, "logit": 2}],
        [{"index": 0, "relevance_score": 1.5}, {"index": 1, "logit": 2}],
        [{"index": 0, "logit": 1}],
    ],
)
def test_remote_rerank_rejects_malformed_mapping(monkeypatch, results):
    from deeptutor.services.rag.pipelines.native import rerank

    monkeypatch.setattr(
        rerank,
        "_configured_open",
        lambda *a, **k: io.BytesIO(json.dumps({"results": results}).encode()),
    )
    with pytest.raises(ValueError):
        rerank._remote_rerank_logits("http://example.invalid/rerank", "q", ["a", "b"], "fake")


def test_remote_rerank_reorders_by_index_and_preserves_probability(monkeypatch):
    from deeptutor.services.rag.pipelines.native import rerank

    results = [{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.1}]
    monkeypatch.setattr(
        rerank,
        "_configured_open",
        lambda *a, **k: io.BytesIO(json.dumps({"results": results}).encode()),
    )
    values = rerank._remote_rerank_logits("http://example.invalid/rerank", "q", ["a", "b"], "fake")
    assert [rerank._sigmoid(value) for value in values] == pytest.approx([0.1, 0.9])


def test_custom_rerank_loader_never_uses_http(monkeypatch):
    from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

    from deeptutor.services.rag.pipelines.native import rerank

    monkeypatch.setattr(
        rerank, "_remote_rerank_logits", lambda *a: pytest.fail("Unexpected HTTP path")
    )
    model = SimpleNamespace(predict=lambda pairs, *, activation_fct: [-4, 4])
    nodes = [NodeWithScore(node=TextNode(text=text)) for text in ("a", "b")]
    ranked = rerank.rerank_nodes("q", nodes, top_k=1, model_name="offline", loader=lambda _: model)
    assert ranked[0].node.text == "b"


def test_remote_rerank_failure_uses_local_fallback(monkeypatch):
    from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode

    from deeptutor.services.rag.pipelines.native import rerank

    monkeypatch.setattr(rerank, "remote_rerank_enabled", lambda: True)

    def unavailable(*args):
        raise ValueError("malformed provider response")

    monkeypatch.setattr(rerank, "_remote_rerank_logits", unavailable)
    sentinel = [object()]
    monkeypatch.setattr(rerank, "_ORIGINAL_RERANK_NODES", lambda *a, **kw: sentinel)
    assert (
        rerank.rerank_nodes(
            "q", [NodeWithScore(node=TextNode(text="a"))], top_k=1, model_name="fake"
        )
        is sentinel
    )


def test_embedding_tls_context_reused_and_explicit_ca_failure_is_not_ignored(monkeypatch):
    from deeptutor.services.embedding.adapters import openai_compatible as adapter

    monkeypatch.setattr(adapter, "_SSL_CONTEXT", None)
    monkeypatch.setattr(adapter, "_SSL_CONTEXT_KEY", None)
    monkeypatch.setenv("SSL_CERT_FILE", "synthetic-ca.pem")
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    calls = []

    def context(**kwargs):
        calls.append(kwargs)
        if kwargs["cafile"] == "missing-ca.pem":
            raise FileNotFoundError("synthetic missing CA")
        return object()

    monkeypatch.setattr(ssl, "create_default_context", context)
    first = adapter._shared_ssl_context()
    assert adapter._shared_ssl_context() is first
    assert len(calls) == 1
    monkeypatch.setenv("SSL_CERT_FILE", "missing-ca.pem")
    with pytest.raises(FileNotFoundError):
        adapter._shared_ssl_context()
    assert calls[-1]["cafile"] == "missing-ca.pem"


def test_visual_index_preserves_first_block_and_host_case_semantics(monkeypatch):
    from deeptutor.services.rag import visual_assets as module

    # Exercise POSIX identity even when these regressions run on Windows.
    monkeypatch.setattr(module, "os", SimpleNamespace(path=posixpath))
    blocks = [
        {"img_path": "/book/Figure.png", "caption": "first"},
        {"img_path": "/book/Figure.png", "caption": "duplicate"},
        {"img_path": "/book/figure.png", "caption": "different file"},
    ]
    index = module._block_index(blocks)
    assert len(index) == 2
    assert index[module._asset_key(Path("/book/Figure.png"))] == 0


def _embedding_client(monkeypatch, adapter):
    from deeptutor.services.embedding import client as module
    from deeptutor.services.embedding.config import EmbeddingConfig

    monkeypatch.setattr(module, "_resolve_adapter_class", lambda _: lambda config: adapter)
    return module.EmbeddingClient(
        EmbeddingConfig(
            model="fake",
            api_key="synthetic",
            base_url="http://example.invalid/v1/embeddings",
            batch_size=1,
            dim=2,
        )
    )


@pytest.mark.asyncio
async def test_parallel_embedding_order_progress_and_limit(monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_EMBED_CONCURRENCY", "2")
    active = 0
    maximum = 0
    finished = []

    async def embed(request):
        nonlocal active, maximum
        index = int(request.texts[0])
        active += 1
        maximum = max(maximum, active)
        try:
            await asyncio.sleep(0.03 if index == 0 else 0)
            finished.append(index)
            return SimpleNamespace(embeddings=[[float(index), 1.0]])
        finally:
            active -= 1

    client = _embedding_client(monkeypatch, SimpleNamespace(embed=embed))
    progress = []
    vectors = await client.embed(
        ["0", "1", "2"], progress_callback=lambda done, total: progress.append((done, total))
    )
    assert finished[0] == 1
    assert maximum == 2
    assert [vector[0] for vector in vectors] == [0, 1, 2]
    assert progress == [(1, 3), (2, 3), (3, 3)]


@pytest.mark.asyncio
async def test_invalid_embedding_response_cancels_and_drains_pending_batches(monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_EMBED_CONCURRENCY", "2")
    cancelled = asyncio.Event()

    async def embed(request):
        if request.texts == ["bad"]:
            await asyncio.sleep(0)
            return SimpleNamespace(embeddings=[])
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    client = _embedding_client(monkeypatch, SimpleNamespace(embed=embed))
    with pytest.raises(ValueError):
        await asyncio.wait_for(client.embed(["bad", "blocked", "queued"]), timeout=1)
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_password_change_uses_atomic_identity_update_and_preserves_fields(
    tmp_path, monkeypatch
):
    from deeptutor.multi_user import identity
    from deeptutor.services import auth

    monkeypatch.setattr(identity, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(identity, "LEGACY_USERS_FILE", tmp_path / "absent-legacy.json")
    monkeypatch.setattr(auth, "AUTH_USERNAME", "")
    monkeypatch.setattr(auth, "AUTH_PASSWORD_HASH", "")
    monkeypatch.setattr(auth, "hash_password", lambda _: "synthetic-new-hash")
    identity.save_user("learner", "synthetic-old-hash", role="user", preset="learner")
    before = deepcopy(identity.get_user("learner"))
    assert auth.set_password("learner", "synthetic-new-password")
    after = identity.get_user("learner")
    assert after.pop("hash") == "synthetic-new-hash"
    assert after.pop("token_version", 1) == before.pop("token_version", 1) + 1
    before.pop("hash")
    assert after == before


@pytest.mark.asyncio
async def test_bootstrap_password_route_returns_409_without_reassigning_identity(monkeypatch):
    from fastapi import HTTPException, Response

    from deeptutor.api.routers import auth as routes
    from deeptutor.multi_user import identity
    from deeptutor.services import auth

    payload = auth.TokenPayload(username="bootstrap", role="admin", user_id="env-admin")
    monkeypatch.setattr(routes, "AUTH_ENABLED", True)
    monkeypatch.setattr(routes, "_require_profile_identity", lambda _: payload)
    monkeypatch.setattr(routes, "authenticate", lambda *a: payload)
    monkeypatch.setattr(
        identity,
        "load_users",
        lambda *a: {"bootstrap": {"id": "env-admin", "hash": "old", "role": "admin"}},
    )
    monkeypatch.setattr(
        identity,
        "set_password",
        lambda *a: pytest.fail("Bootstrap overlay must not be materialized"),
    )
    with pytest.raises(HTTPException) as error:
        # The profile API has a separate password handler. Exercise the
        # intended legacy route even when its Python name is shadowed.
        endpoint = next(route.endpoint for route in routes.router.routes if route.path == "/password")
        await endpoint(
            routes.ChangePasswordRequest(current_password="old", new_password="new-password"),
            Response(),
            payload,
        )
    assert error.value.status_code in {400, 409}


def test_case_insensitive_login_is_unambiguous_and_keeps_canonical_identity(monkeypatch):
    from deeptutor.services import auth

    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth, "verify_password", lambda *a: True)
    users = {"Alice": {"id": "u-a", "hash": "fake", "role": "user"}}
    monkeypatch.setattr(auth, "_load_users", lambda: users)
    assert auth.authenticate(" ALICE ", "fake").username == "Alice"
    users["alice"] = {"id": "u-b", "hash": "fake", "role": "user"}
    assert auth.authenticate("ALICE", "fake") is None
    assert auth.authenticate("Alice", "fake").user_id == "u-a"


def test_warmup_public_state_redacted_and_restart_requires_admin(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api import warmup
    from deeptutor.api.routers import auth

    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    internal = {
        "status": "error",
        "stage": "PRIVATE-BOOK",
        "kb": "PRIVATE-BOOK",
        "error": "SECRET-ENDPOINT",
        "failures": [{"kb": "PRIVATE-BOOK", "error": "SECRET-ENDPOINT"}],
        "warmed": [],
        "progress": 100,
        "frontend_ready": True,
    }
    monkeypatch.setattr(warmup, "get_state", lambda: internal)
    started = []
    monkeypatch.setattr(warmup, "start_background", lambda: started.append(True))
    app = FastAPI()
    app.include_router(warmup.router)
    with TestClient(app) as client:
        response = client.get("/api/warmup")
        assert response.status_code == 200
        assert "PRIVATE-BOOK" not in response.text and "SECRET-ENDPOINT" not in response.text
        assert response.json()["failure_count"] == 1
        assert client.post("/api/warmup").status_code == 401
        assert not started
        from deeptutor.services.auth import TokenPayload

        app.dependency_overrides[auth.require_auth] = lambda: TokenPayload(
            username="ordinary", role="user", user_id="u-ordinary"
        )
        assert client.post("/api/warmup").status_code == 403
        assert not started
        app.dependency_overrides.pop(auth.require_auth)
        app.dependency_overrides[auth.require_admin] = lambda: object()
        assert client.post("/api/warmup").status_code == 200
        assert started == [True]


@pytest.mark.asyncio
async def test_account_page_uses_configured_port(monkeypatch):
    from deeptutor.api.account_page import account_page

    monkeypatch.setenv("FRONTEND_PORT", "4567")
    response = await account_page()
    assert 'frontendUrl.port = "4567"' in response.body.decode()
    assert "http://' + location.hostname + ':3782" not in response.body.decode()


@pytest.mark.parametrize("binding", ["dashscope", "aliyun", "bailian"])
def test_embedding_catalog_aliases_use_native_models_endpoint(binding):
    from deeptutor.services.settings.provider_probe import discovery_request

    url, query = discovery_request(
        binding,
        "https://dashscope-intl.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding",
    )
    assert url == "https://dashscope-intl.aliyuncs.com/api/v1/models"
    assert query == {"page_no": 1, "page_size": 100}


def test_suggestion_pool_rotates_three_without_new_model_calls(tmp_path, monkeypatch):
    from deeptutor.services import suggestions

    monkeypatch.setattr(suggestions, "_cache_path", lambda: tmp_path / "starters.json")
    pool = suggestions._sanitize(
        json.dumps(
            [{"label": f"Explain concept {i}", "prompt": f"Explain concept {i}"} for i in range(9)]
        )
    )
    assert len(pool) == 9
    windows = [suggestions._rotated(pool) for _ in range(4)]
    assert [len(window) for window in windows] == [3] * 4
    assert len({item.label for window in windows[:3] for item in window}) == 9
    assert windows[0] == windows[3]


def test_windows_detached_launcher_selects_pythonw_without_running_it(tmp_path, monkeypatch):
    from deeptutor.runtime import launcher

    python = tmp_path / "python.exe"
    pythonw = tmp_path / "pythonw.exe"
    python.write_bytes(b"synthetic executable")
    pythonw.write_bytes(b"synthetic executable")
    monkeypatch.setattr(launcher, "sys", SimpleNamespace(executable=str(python), platform="win32"))
    monkeypatch.setattr(launcher, "_is_pid_alive", lambda _: False)
    monkeypatch.setattr(launcher, "_log", lambda _: None)
    captured = []
    monkeypatch.setattr(
        launcher.subprocess,
        "Popen",
        lambda command, **kw: captured.append((command, kw)) or SimpleNamespace(pid=12345),
    )
    launcher._launch_detached(tmp_path, dev=False, open_browser=False)
    assert captured[0][0][0] == str(pythonw)
    assert captured[0][1]["shell"] is False


@pytest.mark.asyncio
async def test_registration_opt_in_keeps_nonfirst_role_and_rejects_case_collision(monkeypatch):
    from fastapi import HTTPException, Response

    from deeptutor.api.routers import auth

    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth, "is_first_user", lambda: False)
    monkeypatch.setattr(auth, "_require_private_frontend", lambda _: None)
    users = [{"username": "existing", "id": "u-0", "role": "admin"}]
    monkeypatch.setattr(auth, "list_users", lambda: users)
    monkeypatch.setattr(
        auth,
        "add_user",
        lambda name, password: users.append({"username": name, "id": "u-1", "role": "user"}),
    )
    body = auth.RegisterRequest(username="newuser", password="valid-password")
    monkeypatch.setattr(auth, "ALLOW_REGISTRATION", False)
    with pytest.raises(HTTPException) as closed:
        await auth.register(body, None, Response())
    assert closed.value.status_code == 403
    monkeypatch.setattr(auth, "ALLOW_REGISTRATION", True)
    result = await auth.register(body, None, Response())
    assert result["role"] == "user" and result["is_first_user"] is False
    with pytest.raises(HTTPException) as duplicate:
        await auth.register(
            auth.RegisterRequest(username="NEWUSER", password="valid-password"), None, Response()
        )
    assert duplicate.value.status_code == 409


def test_password_change_validates_utf8_bcrypt_boundary():
    from pydantic import ValidationError

    from deeptutor.api.routers.auth import ChangePasswordRequest

    assert ChangePasswordRequest(current_password="old", new_password="界" * 24)
    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password="old", new_password="界" * 25)


@pytest.mark.asyncio
async def test_continue_learning_uses_ready_material_and_latest_eligible_chat(monkeypatch):
    from deeptutor import reading
    from deeptutor.api.routers import dashboard
    from deeptutor.services import session

    ready = SimpleNamespace(
        material_id="book", content_id="book", title="Synthetic book", filename="book.pdf",
        last_opened_at=2, render_mode="pdf", duration_seconds=0,
    )
    catalog = SimpleNamespace(resume_candidates=lambda: [(ready, "")])
    store = SimpleNamespace(
        saved_position=lambda *a, **kw: SimpleNamespace(locator=2, percentage=0.2, updated_at=10, source_anchor=""),
        manifest=lambda _: SimpleNamespace(unit_count=5, unit="page", render_mode="pdf"),
    )
    monkeypatch.setattr(reading, "ReadingCatalogStore", lambda: catalog)
    monkeypatch.setattr(reading, "ReadingStore", lambda: store)

    async def sessions(*, limit, offset):
        return [
            {"session_id": "reading", "capability": "immersive_reading"},
            {"session_id": "chat", "capability": "chat", "title": "Synthetic chat"},
        ][:limit]

    monkeypatch.setattr(
        session, "get_session_store", lambda: SimpleNamespace(list_sessions=sessions)
    )
    result = await dashboard.get_continue_learning()
    assert result["resume"]["material"]["material_id"] == "book"
    assert result["resume"]["material"]["page"] == 2
    assert result["session"]["session_id"] == "chat"
    store.saved_position = lambda *a, **kw: None
    result = await dashboard.get_continue_learning()
    assert result["resume"]["saved_at"] is None
    assert result["resume"]["material"]["percentage"] == 0
