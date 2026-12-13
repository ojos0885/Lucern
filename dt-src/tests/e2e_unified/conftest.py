"""Shared fixtures for the unified opaque-box E2E test suite."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
import uuid

import pytest

from tests.e2e_unified.helpers import seed_reading_material

_E2E_AUTH_SECRET = "e2e-deterministic-auth-secret-0123456789abcdef"


class _AttrDict(dict):
    """Dict whose keys are also accessible as attributes."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


def _reset_runtime_singletons() -> None:
    """Reset process-wide async/loop-bound singletons between TestClient lifespans."""
    from deeptutor.api import main as api_main
    from deeptutor.api import warmup
    from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
    from deeptutor.app import container as container_module
    from deeptutor.events.event_bus import EventBus
    from deeptutor.multi_user import paths
    from deeptutor.runtime.resource_guard import reset_resource_guard
    from deeptutor.services.github_source import sync_service as github_sync_service
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice import background_scheduler
    from deeptutor.services.session import turn_runtime
    from deeptutor.services.web_source import scheduler as web_source_scheduler

    EventBus.reset()
    background_scheduler._SINGLETON = None
    web_source_scheduler._scheduler = None
    github_sync_service._sync_service = None
    ProgressBroadcaster._instance = None
    ProgressBroadcaster._connections = {}
    ProgressBroadcaster._lock = asyncio.Lock()
    reset_resource_guard()

    with warmup._LOCK:
        warmup._THREAD = None
        warmup._STATE.update(
            {
                "status": "idle",
                "stage": "",
                "kb": "",
                "progress": 0,
                "started_at": None,
                "finished_at": None,
                "seconds": None,
                "search_seconds": None,
                "warmed": [],
                "failures": [],
                "error": "",
                "fast_accel": None,
            }
        )

    with turn_runtime._runtime_lock:
        turn_runtime._runtime_instances.clear()

    container_module._default_container = None
    api_main.app.state.application_container = None
    api_main.app.state.background_supervisor = None
    api_main.app.state.practice_bg_scheduler = None
    api_main.app.state.ready = False
    api_main.app.state.desktop_warmup_pending = False

    paths._path_services = {}
    PathService.reset_instance()


@pytest.fixture
def e2e_env(mu_isolated_root, isolated_vault_paths, tmp_path, monkeypatch) -> dict[str, Path]:
    """Isolate multi-user paths, runtime home, PathService caches, telemetry, and workspace roots."""
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.services import auth as auth_service
    from deeptutor.services import config as config_package
    from deeptutor.services.config import loader as config_loader
    from deeptutor.services.settings import beta_telemetry

    root = mu_isolated_root.resolve()
    data_root = (root / "data").resolve()
    user_root = (data_root / "user").resolve()
    settings_dir = (user_root / "settings").resolve()
    workspace_root = (user_root / "workspace").resolve()
    artifacts_dir = (tmp_path / "artifacts").resolve()

    for directory in (settings_dir, workspace_root, artifacts_dir):
        directory.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DEEPTUTOR_HOME", str(root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    monkeypatch.setenv("DEEPTUTOR_WORKSPACE_ALLOWED_ROOTS", str(root))
    monkeypatch.setenv("DEEPTUTOR_WARMUP", "0")
    monkeypatch.setattr(config_package, "PROJECT_ROOT", root)
    monkeypatch.setattr(config_loader, "PROJECT_ROOT", root)
    _reset_runtime_singletons()
    from deeptutor.api import main as api_main

    api_main._ensure_minimal_config_files()
    api_main._ensure_home_initialized_sync()
    api_main._write_migration_stamp()

    telemetry_db = (data_root / "beta_funnel_telemetry.sqlite3").resolve()
    monkeypatch.setattr(beta_telemetry, "default_telemetry_db_path", lambda: telemetry_db)

    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    auth_router.reset_login_rate_limiter()

    yield {
        "root": root,
        "data_root": data_root,
        "settings_dir": settings_dir,
        "workspace_root": workspace_root,
        "artifacts_dir": artifacts_dir,
        "tmp_path": tmp_path.resolve(),
        "telemetry_db_path": telemetry_db,
    }

    auth_router.reset_login_rate_limiter()
    _reset_runtime_singletons()


@pytest.fixture
def e2e_client(e2e_env, monkeypatch):
    """Yield ``(TestClient, e2e_env)`` running in local-admin mode (``AUTH_ENABLED=False``)."""
    from fastapi.testclient import TestClient

    from deeptutor.api import main as api_main
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.services import auth as auth_service

    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    auth_router.reset_login_rate_limiter()
    _reset_runtime_singletons()

    with TestClient(api_main.app) as client:
        yield client, e2e_env

    _reset_runtime_singletons()
    auth_router.reset_login_rate_limiter()


@pytest.fixture
def e2e_auth_app(e2e_env, monkeypatch):
    """Yield an auth-enabled TestClient harness with ``seed_user`` and ``make_headers``."""
    from fastapi.testclient import TestClient

    from deeptutor.api import main as api_main
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.multi_user import identity
    from deeptutor.services import auth as auth_service

    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", _E2E_AUTH_SECRET)
    auth_router.reset_login_rate_limiter()
    _reset_runtime_singletons()

    def seed_user(
        username: str,
        password: str = "password1234",
        role: str = "user",
        *,
        preset: str | None = None,
    ) -> dict[str, Any]:
        actual_preset = preset or ("learner" if role == "learner" else "standard")
        actual_role = "user" if role == "learner" else role
        record = identity.save_user(
            username,
            auth_service.hash_password(password),
            role=actual_role,  # type: ignore[arg-type]
            preset=actual_preset,  # type: ignore[arg-type]
        )
        if record.get("role") != actual_role:
            identity.set_role(username, actual_role)  # type: ignore[arg-type]
            record = identity.get_user(username) or record
        if record.get("preset") != actual_preset:
            identity.set_preset(username, actual_preset)  # type: ignore[arg-type]
            record = identity.get_user(username) or record
        return record

    def make_headers(
        username: str,
        role: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, str]:
        record = identity.get_user(username)
        resolved_role = role if role is not None else str((record or {}).get("role") or "user")
        user_id = str((record or {}).get("id") or "") or None
        token = auth_service.create_token(username, resolved_role, user_id)
        hdrs = {"Authorization": f"Bearer {token}"}
        if workspace_id is not None:
            hdrs["X-DeepTutor-Workspace"] = workspace_id
        return hdrs

    with TestClient(api_main.app) as client:
        yield _AttrDict(
            client=client,
            env=e2e_env,
            seed_user=seed_user,
            make_headers=make_headers,
        )

    _reset_runtime_singletons()
    auth_router.reset_login_rate_limiter()


@pytest.fixture
def isolated_workspace(e2e_client) -> dict[str, Any]:
    """Create and register a real isolated workspace directory and reading seeder."""
    client, env = e2e_client
    ws_dir = (env["data_root"] / "user" / "workspaces" / f"ws_{uuid.uuid4().hex[:10]}").resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)
    resp = client.post(
        "/api/settings/workspace/registrations",
        json={"name": f"E2E Workspace {ws_dir.name}", "path": str(ws_dir)},
    )
    assert resp.status_code == 200, resp.text
    workspace = resp.json()["workspace"]
    workspace_id = workspace["workspace_id"]

    def seed_material(
        *,
        title: str,
        pages_text: list[str] | tuple[str, ...],
        material_kind: str = "textbook",
        material_id: str | None = None,
    ) -> dict[str, Any]:
        return seed_reading_material(
            env,
            title=title,
            pages_text=pages_text,
            material_kind=material_kind,
            material_id=material_id,
            workspace_id=workspace_id,
        )

    return {
        "workspace_id": workspace_id,
        "workspace_path": Path(workspace["path"]),
        "workspace": workspace,
        "headers": {"X-DeepTutor-Workspace": workspace_id},
        "client": client,
        "env": env,
        "seed_material": seed_material,
    }
