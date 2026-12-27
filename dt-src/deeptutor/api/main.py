import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import os
from pathlib import Path
import secrets
import sys
import threading
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.requests import ClientDisconnect

_desktop_routes = os.environ.get("DEEPTUTOR_DESKTOP_LAZY_ROUTERS") == "1"

if not _desktop_routes:
    from pydantic import BaseModel, ConfigDict

    class _HealthBase(BaseModel):
        model_config = ConfigDict(extra="allow", populate_by_name=True, defer_build=True)

    class RootResponse(_HealthBase):
        message: str

    class HealthLiveResponse(_HealthBase):
        status: str

    class HealthReadyResponse(_HealthBase):
        reason: str = None  # type: ignore[assignment]
        status: str


from deeptutor.api.local_origin_guard import (
    LocalOriginHostGuardMiddleware,
    build_allowed_origins,
    build_clipper_aware_cors_middleware,
)
from deeptutor.api.security_guard import install_security_guard
from deeptutor.modules.catalog import module_enabled, module_validation_snapshot
from deeptutor.services.config import (
    ensure_runtime_settings_files,
    export_runtime_settings_to_env,
)
from deeptutor.services.path_service import get_path_service

if not _desktop_routes:
    from deeptutor.logging import configure_logging

    configure_logging()
_MIGRATION_STAMP_VERSION = "v2"


def _settings_files_bootstrapped() -> bool:
    try:
        settings_dir = get_path_service().get_settings_dir()
        return (
            (settings_dir / "system.json").is_file()
            and (settings_dir / "integrations.json").is_file()
            and (settings_dir / "model_catalog.json").is_file()
        )
    except OSError:
        return False


def _user_dirs_bootstrapped() -> bool:
    try:
        paths = get_path_service()
        return (
            paths.get_public_outputs_root().is_dir()
            and paths.get_settings_file("interface").is_file()
            and paths.get_runtime_config_file("main").is_file()
            and paths.get_runtime_config_file("agents").is_file()
        )
    except OSError:
        return False


def _ensure_minimal_config_files() -> None:
    paths = get_path_service()
    main_file = paths.get_runtime_config_file("main")
    agents_file = paths.get_runtime_config_file("agents")
    interface_file = paths.get_settings_file("interface")
    if main_file.is_file() and agents_file.is_file() and interface_file.is_file():
        return
    import json

    import yaml

    from deeptutor.services.setup.init import (
        DEFAULT_AGENTS_SETTINGS,
        DEFAULT_INTERFACE_SETTINGS,
        DEFAULT_MAIN_SETTINGS,
    )

    main_file.parent.mkdir(parents=True, exist_ok=True)
    if not interface_file.is_file():
        interface_file.write_text(
            json.dumps(DEFAULT_INTERFACE_SETTINGS, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    if not main_file.is_file():
        main_file.write_text(
            yaml.safe_dump(DEFAULT_MAIN_SETTINGS, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    if not agents_file.is_file():
        agents_file.write_text(
            yaml.safe_dump(DEFAULT_AGENTS_SETTINGS, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )


def _consolidate_startup_settings_io(*, ensure_all: bool = False) -> None:
    if not ensure_all and os.environ.get("DEEPTUTOR_DESKTOP_LAZY_ROUTERS") == "1":
        if _settings_files_bootstrapped():
            export_runtime_settings_to_env(overwrite=True)
        return
    _ensure_minimal_config_files()
    if ensure_all or _settings_files_bootstrapped():
        if ensure_all:
            ensure_runtime_settings_files()
        export_runtime_settings_to_env(overwrite=True)


def _ensure_home_initialized_sync() -> None:
    if not _settings_files_bootstrapped():
        ensure_runtime_settings_files()
        export_runtime_settings_to_env(overwrite=True)
    if not _user_dirs_bootstrapped():
        try:
            from deeptutor.services.setup import init_user_directories

            init_user_directories(settings_ready=True)
        except Exception:
            user_dir = get_path_service().get_public_outputs_root()
            if not user_dir.exists():
                user_dir.mkdir(parents=True, exist_ok=True)


def _migration_stamp_path() -> Path:
    return Path(get_path_service().workspace_root) / "migrations.stamp"


def _has_legacy_v1_memory_files() -> bool:
    paths = get_path_service()
    user_root = paths.get_user_root()
    memory_dir = user_root / "memory"
    for name in ("PROFILE.md", "SOUL.md", "SUMMARY.md"):
        if (memory_dir / name).exists() or (user_root / name).exists():
            return True
    return False


def _has_existing_migration_data() -> bool:
    paths = get_path_service()
    user_root = paths.get_user_root()
    data_root = Path(paths.workspace_root)
    if (user_root / "chat_history.db").exists():
        return True
    if (user_root / "sessions").exists():
        return True
    if (data_root / "users").exists():
        return True
    return _has_legacy_v1_memory_files()


def _is_migration_stamped() -> bool:
    stamp_path = _migration_stamp_path()
    try:
        if not stamp_path.is_file():
            return False
        expected = f"{_MIGRATION_STAMP_VERSION}:{Path(get_path_service().workspace_root).resolve()}"
        if stamp_path.read_text(encoding="utf-8").strip() != expected:
            return False
        return not _has_legacy_v1_memory_files()
    except OSError:
        return False


def _write_migration_stamp() -> None:
    stamp_path = _migration_stamp_path()
    try:
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        expected = f"{_MIGRATION_STAMP_VERSION}:{Path(get_path_service().workspace_root).resolve()}"
        stamp_path.write_text(expected, encoding="utf-8")
    except OSError:
        logger.debug("Failed to write migrations.stamp", exc_info=True)


_consolidate_startup_settings_io(ensure_all=False)
logger = logging.getLogger(__name__)


class _SuppressWsNoise(logging.Filter):
    """Suppress noisy uvicorn logs for WebSocket connection churn."""

    _SUPPRESSED = ("connection open", "connection closed")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return not any(f in msg for f in self._SUPPRESSED)


logging.getLogger("uvicorn.error").addFilter(_SuppressWsNoise())

CONFIG_DRIFT_ERROR_TEMPLATE = (
    "Configuration Drift Detected: Capability tool references {drift} are not "
    "registered in the runtime tool registry. Register the missing tools or "
    "remove the stale tool names from the capability manifests."
)


def validate_tool_consistency():
    """
    Validate that capability manifests only reference tools that are actually
    registered in the runtime ``ToolRegistry``.
    """
    try:
        from deeptutor.runtime.registry.capability_registry import get_capability_registry
        from deeptutor.runtime.registry.tool_registry import get_tool_registry

        capability_registry = get_capability_registry()
        tool_registry = get_tool_registry()
        from deeptutor.tools.builtin_specs import BUILTIN_TOOL_NAMES

        available_tools = set(tool_registry.list_tools()) | set(BUILTIN_TOOL_NAMES)

        drift = capability_registry.referenced_tools() - available_tools
        if drift:
            raise RuntimeError(CONFIG_DRIFT_ERROR_TEMPLATE.format(drift=drift))
    except RuntimeError:
        logger.exception("Configuration validation failed")
        raise
    except Exception:
        logger.exception("Failed to load configuration for validation")
        raise


def _build_cors_settings() -> dict[str, object]:
    """Build explicit CORS settings without wildcard cross-origin regexes."""
    origins = build_allowed_origins()
    return {
        "allow_origins": origins,
        "allow_origin_regex": None,
        "mode": "explicit",
    }


def _warm_model_client() -> None:
    try:
        from deeptutor.services.llm import get_llm_client

        client = get_llm_client()
        logger.info("LLM client initialized: model=%s", client.config.model)
    except Exception as exc:
        logger.warning("Failed to initialize LLM client: %s", exc)


def _schedule_startup_recovery(target_app: FastAPI) -> None:
    state = target_app.state
    if getattr(state, "_startup_recovery_started", False):
        return
    runner = getattr(state, "_startup_recovery_runner", None)
    container = getattr(state, "application_container", None)
    if runner is None or container is None:
        return
    state._startup_recovery_started = True
    timer = getattr(state, "_startup_recovery_timer", None)
    if timer is not None:
        timer.cancel()
        state._startup_recovery_timer = None
    container._startup_recovery_task = asyncio.create_task(runner())


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifecycle management
    Gracefully handle startup and shutdown events, avoid CancelledError
    """
    # Execute on startup
    logger.info("Application startup")
    app.state.ready = False

    # A bounded startup snapshot avoids repeated package scans. It expires
    # before requests are served, including in contexts inherited by background tasks.
    with module_validation_snapshot():
        if not _desktop_routes:
            # Registry discovery asks about the same module dependencies across tools.
            validate_tool_consistency()

        # Build one process-level dependency graph.  Every adapter resolves turns
        # through this container, so a WebSocket cannot accidentally construct a
        # second store/runtime for the same authenticated scope.
        from deeptutor.app.container import get_application_container

        application_container = getattr(app.state, "application_container", None)
        if application_container is None:
            application_container = get_application_container()
            app.state.application_container = application_container
        await application_container.start()
        app.state._progress_ports_installed = False
        if not _desktop_routes and module_enabled("knowledge"):
            from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
            from deeptutor.api.utils.task_log_stream import get_task_stream_manager
            from deeptutor.knowledge.progress_events import install_progress_ports

            install_progress_ports(
                broadcast=ProgressBroadcaster.get_instance().broadcast,
                emit_task_event=get_task_stream_manager().emit,
            )
            app.state._progress_ports_installed = True

        async def _run_startup_migrations_and_stamp() -> None:
            migration_reports = await application_container.run_startup_data_migrations()
            legacy_reports = migration_reports["legacy_chat"]
            migrated_reports = [report for report in legacy_reports if report.get("source_hash")]
            if migrated_reports:
                logger.info(
                    "Legacy chat migration complete: imported=%s skipped=%s archived=%s",
                    sum(int(report.get("imported") or 0) for report in migrated_reports),
                    sum(int(report.get("skipped") or 0) for report in migrated_reports),
                    [report.get("archived_to", "") for report in migrated_reports],
                )
            workspace_migrated = sum(
                int(report.get("migrated") or 0)
                for report in migration_reports["workspace_preferences"]
            )
            if workspace_migrated:
                logger.info(
                    "Workspace session migration complete: migrated=%s scopes=%s",
                    workspace_migrated,
                    len(migration_reports["workspace_preferences"]),
                )

            try:
                if module_enabled("memory"):
                    from deeptutor.services.memory import (
                        migrate_partner_surface_if_needed,
                        migrate_v1_if_needed,
                    )

                    get_path_service().migrate_legacy_memory_markdown()
                    backup = migrate_v1_if_needed()
                    if backup is not None:
                        logger.info("v1 memory archived to %s", backup)
                    migrate_partner_surface_if_needed()
            except Exception as e:
                logger.warning(f"v1 memory migration failed: {e}")

            _write_migration_stamp()

        _defer_empty_home_migrations = (
            not _is_migration_stamped() and not _has_existing_migration_data()
        )
        if not _is_migration_stamped() and not _defer_empty_home_migrations:
            await _run_startup_migrations_and_stamp()

        # Local model selection also initializes on first use; desktop warms it after the UI paints.
        if not (
            os.environ.get("DEEPTUTOR_DESKTOP_WARM_AFTER_HOME") == "1"
            and os.environ.get("DEEPTUTOR_DESKTOP_INSTANCE")
        ):
            _warm_model_client()

        try:
            from deeptutor.events.event_bus import get_event_bus

            event_bus = get_event_bus()
            await event_bus.start()
            logger.info("EventBus started")
        except Exception as e:
            logger.warning(f"Failed to start EventBus: {e}")

        async def _start_background_supervisor() -> None:
            from deeptutor.services.practice.background_scheduler import (
                get_practice_background_scheduler,
            )

            practice_bg_scheduler = get_practice_background_scheduler()

            async def start_practice_scheduler():
                practice_bg_scheduler.start()
                app.state.practice_bg_scheduler = practice_bg_scheduler

            from deeptutor.modules.services import module_service_callbacks
            from deeptutor.runtime.background_leader import BackgroundLeaderSupervisor

            bg_sup = BackgroundLeaderSupervisor(
                application_container.coordinator,
                application_container.worker_id,
                start_callbacks=[
                    *module_service_callbacks("start", application_container),
                    start_practice_scheduler,
                ],
                stop_callbacks=[
                    *module_service_callbacks("stop", application_container),
                    practice_bg_scheduler.shutdown,
                ],
                recovery_callback=application_container.recover_once,
                single_worker=(
                    application_container.settings.backend_workers == 1
                    and application_container.settings.backend == "memory"
                ),
                renew_interval_seconds=application_container.settings.renew_interval_seconds,
                recovery_interval_seconds=application_container.settings.recovery_interval_seconds,
            )
            app.state.background_supervisor = bg_sup
            await bg_sup.start()

        app.state.background_supervisor = None
        if not _desktop_routes:
            await _start_background_supervisor()

        app.state.ready = True
        app.state._startup_recovery_started = False
        app.state._startup_recovery_timer = None
        application_container._startup_recovery_task = None

        async def _deferred_startup_recovery() -> None:
            try:
                if _desktop_routes:
                    from deeptutor.logging import configure_logging
                    from deeptutor.logging.redaction import SecretRedactionFilter

                    configure_logging()
                    for _h in logging.getLogger("deeptutor.access").handlers:
                        if getattr(_h, "_deeptutor_access_handler", False) and not _h.filters:
                            _h.addFilter(SecretRedactionFilter())
                    if _router_loader.index_status == "valid":
                        logger.info("Deferred API index status: %s", _router_loader.index_status)
                    else:
                        logger.warning("Deferred API index status: %s", _router_loader.index_status)
                    validate_tool_consistency()
                    if module_enabled("knowledge"):
                        from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
                        from deeptutor.api.utils.task_log_stream import get_task_stream_manager
                        from deeptutor.knowledge.progress_events import install_progress_ports

                        install_progress_ports(
                            broadcast=ProgressBroadcaster.get_instance().broadcast,
                            emit_task_event=get_task_stream_manager().emit,
                        )
                        app.state._progress_ports_installed = True
                    await _start_background_supervisor()
                if _defer_empty_home_migrations:
                    await _run_startup_migrations_and_stamp()
                if module_enabled("mastery"):
                    try:
                        from deeptutor.learning.assessment import reconcile_linked_assessments

                        recovered, failed = await reconcile_linked_assessments()
                        if recovered or failed:
                            logger.info(
                                "Linked assessment recovery: recovered=%s failed=%s",
                                recovered,
                                failed,
                            )
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logger.exception("Failed to reconcile linked assessments at startup")
                reaped = await application_container.recover_once(reap_orphaned=True)
                if reaped:
                    logger.info("Reaped %s orphaned conversation turn(s) at startup", reaped)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Startup sweep for orphaned conversation turns failed")

        app.state._startup_recovery_runner = _deferred_startup_recovery
        if _desktop_routes:
            loop = asyncio.get_running_loop()
            app.state._startup_recovery_timer = loop.call_later(
                5.0, _schedule_startup_recovery, app
            )
        else:
            _schedule_startup_recovery(app)
        app.state._bootstrap_home_task = None
        if not (_settings_files_bootstrapped() and _user_dirs_bootstrapped()):
            app.state._bootstrap_home_task = asyncio.create_task(
                asyncio.to_thread(_ensure_home_initialized_sync)
            )
        app.state.desktop_warmup_pending = os.environ.get(
            "DEEPTUTOR_DESKTOP_WARM_AFTER_HOME"
        ) == "1" and bool(os.environ.get("DEEPTUTOR_DESKTOP_INSTANCE"))
        if not app.state.desktop_warmup_pending:
            try:
                from deeptutor.api.warmup import start_background

                start_background()
            except Exception:
                logger.exception("Failed to start warm-up")
    yield

    # Execute on shutdown
    app.state.ready = False
    logger.info("Application shutdown")

    bootstrap_task = getattr(app.state, "_bootstrap_home_task", None)
    if bootstrap_task is not None and not bootstrap_task.done():
        bootstrap_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await bootstrap_task

    recovery_timer = getattr(app.state, "_startup_recovery_timer", None)
    if recovery_timer is not None:
        recovery_timer.cancel()
        app.state._startup_recovery_timer = None
    app.state._startup_recovery_runner = None

    recovery_task = getattr(application_container, "_startup_recovery_task", None)
    if recovery_task is not None and not recovery_task.done():
        recovery_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await recovery_task

    if getattr(app.state, "_progress_ports_installed", False):
        from deeptutor.knowledge.progress_events import install_progress_ports

        install_progress_ports(broadcast=None, emit_task_event=None)

    background_supervisor = getattr(app.state, "background_supervisor", None)
    if background_supervisor is not None:
        try:
            await background_supervisor.close()
            logger.info("Leader-owned background services stopped")
        except Exception as e:
            logger.warning(f"Failed to stop background leader: {e}")

    try:
        from deeptutor.app.container import close_application_container

        if getattr(app.state, "application_container", None) is application_container:
            app.state.application_container = None
        await close_application_container()
        if getattr(application_container, "_started", False):
            await application_container.close()
        logger.info("Application container closed")
    except Exception as e:
        logger.warning(f"Failed to close application container: {e}")

    # Close pooled LLM SDK clients so their keep-alive sockets and transports
    # are released deterministically instead of waiting for interpreter GC.
    try:
        from deeptutor.services.llm.provider_factory import close_runtime_provider_pool

        await close_runtime_provider_pool()
        logger.info("LLM provider pool closed")
    except Exception as e:
        logger.warning(f"Failed to close LLM provider pool: {e}")

    if "deeptutor.services.llm.local_llama_supervisor" in sys.modules:
        try:
            from deeptutor.services.llm.local_llama_supervisor import (
                is_supervisor_active,
                stop_local_llama_supervisor,
            )

            if is_supervisor_active():
                await asyncio.wait_for(stop_local_llama_supervisor(timeout_s=1.5), timeout=1.8)
                logger.info("Local llama-server supervisor stopped")
        except Exception as e:
            logger.warning(f"Failed to stop local llama-server supervisor: {e}")

    # Stop EventBus
    try:
        from deeptutor.events.event_bus import get_event_bus

        event_bus = get_event_bus()
        await event_bus.stop()
        logger.info("EventBus stopped")
    except Exception as e:
        logger.warning(f"Failed to stop EventBus: {e}")

    try:
        from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool

        checkpoint_and_close_sqlite_pool()
    except Exception as e:
        logger.warning(f"Failed to drain SQLite connection pool: {e}")


from deeptutor.services.workspace.activity import WorkspaceActivityMiddleware

app = FastAPI(
    title="Lucern API",
    version="1.0.0",
    lifespan=lifespan,
    # Disable automatic trailing slash redirects to prevent protocol downgrade issues
    # when deployed behind HTTPS reverse proxies (e.g., nginx).
    # Without this, FastAPI's 307 redirects may change HTTPS to HTTP.
    # See: https://github.com/HKUDS/DeepTutor/issues/112
    redirect_slashes=False,
)

from typing import Any as _Any

from fastapi.exceptions import RequestValidationError

from deeptutor.core.errors import AccessError
from deeptutor.modules.catalog import ModuleUnavailable
from deeptutor.runtime.resource_guard import MemoryCriticalError


def _sanitize_validation_payload(value: _Any) -> _Any:
    if isinstance(value, (bytes, bytearray)):
        return value[:128].decode("utf-8", errors="replace")
    if isinstance(value, BaseException):
        return str(value)
    if isinstance(value, dict):
        return {k: _sanitize_validation_payload(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_validation_payload(v) for v in value]
    return value


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(request: Request, exc: RequestValidationError):
    """Return clean 422 JSON even when non-UTF-8 binary payloads hit JSON endpoints."""
    if (
        request.url.path.startswith("/api/settings/vault/")
        or request.url.path == "/internal/maintenance/vault-unlock"
    ):
        return JSONResponse(
            {"detail": "Invalid vault request.", "code": "vault_invalid_request"},
            status_code=422,
            headers={"Cache-Control": "no-store"},
        )
    if request.url.path.startswith("/api/settings/"):
        # Validation input and validator context can include passwords or entire drafts.
        return JSONResponse(
            {"detail": "Invalid settings request.", "code": "settings_invalid_request"},
            status_code=422,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        status_code=422,
        content={"detail": _sanitize_validation_payload(exc.errors())},
    )


if not _desktop_routes:
    from deeptutor.utils.secrets_vault import SecretUnavailable

    @app.exception_handler(SecretUnavailable)
    async def handle_secret_unavailable(request: Request, exc: SecretUnavailable):
        from deeptutor.api.vault_handoff import secret_unavailable_response

        return secret_unavailable_response(exc)


@app.exception_handler(AccessError)
async def access_error_handler(request: Request, exc: AccessError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(ModuleUnavailable)
async def module_unavailable_handler(request: Request, exc: ModuleUnavailable):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(MemoryCriticalError)
async def memory_critical_handler(request: Request, exc: MemoryCriticalError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "detail": str(exc)},
        headers={"Retry-After": str(exc.retry_after)},
    )


app.add_middleware(WorkspaceActivityMiddleware)
from deeptutor.services.backup.maintenance import MaintenanceQuiesceMiddleware

app.add_middleware(MaintenanceQuiesceMiddleware)


@app.middleware("http")
async def json_error_boundary(request: Request, call_next):
    """Catch-all so 500s always return JSON, never Starlette's plain-text body.

    Registered as a middleware rather than an ``@app.exception_handler``: a
    handler for ``Exception`` is installed on Starlette's outermost
    ``ServerErrorMiddleware``, so its response skips every middleware added
    here — the 500 would carry no CORS headers (a cross-origin caller sees an
    opaque CORS failure instead of this body) and would never reach the access
    log below. Registered *before* ``CORSMiddleware``, this boundary sits
    inside it, so the response travels back out through the normal stack.
    """
    try:
        return await call_next(request)
    except Exception as exc:
        if "deeptutor.utils.secrets_vault" in sys.modules:
            from deeptutor.utils.secrets_vault import SecretUnavailable

            if isinstance(exc, SecretUnavailable):
                from deeptutor.api.vault_handoff import secret_unavailable_response

                return secret_unavailable_response(exc)

        from uuid import uuid4

        trace_id = uuid4().hex[:12]
        logger.error(
            "Unhandled exception [trace=%s] on %s %s: %s",
            trace_id,
            request.method,
            request.url.path,
            exc,
            exc_info=True,
        )
        expose_detail = os.environ.get("DEEPTUTOR_DEBUG_ERRORS", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }

        def _redacted_detail(error: Exception) -> str:
            from deeptutor.logging.redaction import redact_text

            return redact_text(f"{type(error).__name__}: {error}")

        return JSONResponse(
            status_code=500,
            content={
                "detail": _redacted_detail(exc)
                if expose_detail
                else f"Internal server error (trace_id={trace_id})",
                "type": type(exc).__name__ if expose_detail else "InternalServerError",
                "trace_id": trace_id,
            },
        )


# Optional fastapi-guard screening (off unless security_guard.enabled). Added
# before the access log and CORS middlewares below: Starlette makes the last-added
# middleware outermost, so CORS stays outside the guard (429/403 carry CORS
# headers) and the access log sees what the guard rejects.
install_security_guard(app)

# Access logging is funneled through this one middleware. uvicorn's own
# per-request access log is disabled on every launch path (run_server.py via
# access_log=False; the launcher and Docker via `--no-access-log`), so routine
# 200s — the chatty frontend polling of /settings, /tools, /knowledge-bases,
# etc. — never reach the logs. Routine desktop maintenance cancellations
# are also quiet, while other non-200 responses are surfaced.
#
# The `deeptutor.access` logger gets its own INFO stdout handler rather than
# leaning on the root handlers: the root console handler runs at the global log
# level (WARNING by default), which would swallow these INFO access lines.
# propagate=False keeps them from also printing through root if the global
# level is ever lowered to INFO/DEBUG.
_access_logger = logging.getLogger("deeptutor.access")
if not any(getattr(h, "_deeptutor_access_handler", False) for h in _access_logger.handlers):
    _access_handler = logging.StreamHandler(sys.stdout)
    _access_handler.setLevel(logging.INFO)
    if os.environ.get("DEEPTUTOR_DESKTOP_LAZY_ROUTERS") != "1":
        from deeptutor.logging.redaction import SecretRedactionFilter

        _access_handler.addFilter(SecretRedactionFilter())
    _access_handler.setFormatter(logging.Formatter("%(message)s"))
    _access_handler._deeptutor_access_handler = True  # type: ignore[attr-defined]
    _access_logger.addHandler(_access_handler)
    _access_logger.setLevel(logging.INFO)
    _access_logger.propagate = False


@app.middleware("http")
async def selective_access_log(request, call_next):
    response = await call_next(request)
    # An expired app login must not strand provider credentials in a callback URL.
    # Authentication still runs normally; only its failure presentation changes.
    if (
        request.url.path == "/api/video-learning/invidious/account/callback"
        and response.status_code in {401, 403}
    ):
        response = RedirectResponse(
            "/reading?account=authorization_login_required",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if response.status_code != 200 and not (
        response.status_code == 499 and request.url.path.startswith("/internal/maintenance/")
    ):
        _access_logger.info(
            '%s - "%s %s HTTP/%s" %d',
            request.client.host if request.client else "-",
            request.method,
            request.url.path,
            request.scope.get("http_version", "1.1"),
            response.status_code,
        )
    return response


# Local perimeter guard sits inside CORSMiddleware so allowed origins still
# receive CORS headers on error responses while cross-origin browsers,
# DNS-rebinding Host headers, CSWSH upgrades, and unauthenticated LAN peers are
# blocked before reaching any router.
app.add_middleware(LocalOriginHostGuardMiddleware)

_cors_settings = _build_cors_settings()
logger.info(
    "CORS configured: mode=%s allow_origins=%s allow_origin_regex=%s",
    _cors_settings["mode"],
    _cors_settings["allow_origins"],
    _cors_settings["allow_origin_regex"],
)
app.add_middleware(
    build_clipper_aware_cors_middleware(),
    allow_origins=_cors_settings["allow_origins"],
    allow_origin_regex=_cors_settings["allow_origin_regex"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Lucern-Vault",
        "X-Lucern-Cleanroom-Receipt",
        "X-Lucern-OMML-Equations",
        "X-Lucern-OMML-Fallback",
        "X-Lucern-References",
        "X-Lucern-Cue-Duration-Ms",
        "X-Lucern-Cue-Id",
        "X-Lucern-Duration-Source",
        "X-Lucern-Provider",
        "X-Lucern-TTS-Tier",
        "X-Lucern-Pace-Mode",
    ],
)

# Runtime settings must be initialized before a router module is imported.
# The desktop profile defers unrelated feature schemas until their first request.
from deeptutor.api.router_loader import RouterLoader  # noqa: E402

# Lifecycle-bearing routers stay eager through the generated index. Reading and dashboard
# schemas can load on navigation while the desktop opens its initial chat page.
_router_loader = RouterLoader(app, lazy=_desktop_routes)

from deeptutor.api.module_routes import mount_module_routes

mount_module_routes(app, _router_loader)


@app.get(
    "/",
    **(
        {}
        if _desktop_routes
        else {"response_model": RootResponse, "response_model_exclude_unset": True}
    ),
)
async def root():
    return {"message": "Welcome to Lucern API"}


def _owns_desktop_instance(request: Request) -> bool:
    expected = os.environ.get("DEEPTUTOR_DESKTOP_INSTANCE", "")
    presented = request.headers.get("x-deeptutor-instance", "")
    return bool(
        expected
        and request.client
        and request.client.host in {"127.0.0.1", "::1"}
        and secrets.compare_digest(presented.encode(), expected.encode())
    )


@app.post("/internal/maintenance/{operation}", include_in_schema=False)
async def desktop_maintenance(request: Request):
    if not _owns_desktop_instance(request):
        return Response(status_code=404)
    try:
        return await _dispatch_desktop_maintenance(request)
    except ClientDisconnect:
        # Electron can abort a timed-out POST mid-body. Never dispatch a default payload.
        return Response(status_code=499)


async def _dispatch_desktop_maintenance(request: Request):
    operation = str(request.path_params.get("operation") or "")
    if operation == "vault-unlock":
        from deeptutor.api.vault_handoff import unlock_from_desktop_request

        return await unlock_from_desktop_request(request)
    from deeptutor.runtime.home import get_runtime_home
    from deeptutor.services.backup.maintenance import create_snapshot, rebuild_reading_indexes

    home = get_runtime_home()
    if operation == "authorize":
        from deeptutor.api.routers.backup import consume_ticket

        fields = await request.json()
        return Response(
            status_code=204 if consume_ticket(fields.get("ticket"), fields.get("action")) else 403
        )
    if operation == "quiesce":
        fields = await request.json()
        return await create_snapshot(
            request.app, home, fields.get("profile", "full"), fields.get("max_hold_ms", 15000)
        )
    if operation == "shutdown":
        shutdown = getattr(request.app.state, "desktop_shutdown", None)
        if shutdown is None:
            # The attached launcher can run uvicorn's own CLI directly. It owns the signal handler.
            import signal

            from uvicorn import Server

            server = getattr(signal.getsignal(signal.SIGINT), "__self__", None)
            if not isinstance(server, Server):
                return Response(status_code=409)

            def shutdown():
                server.should_exit = True

        asyncio.get_running_loop().call_later(0.1, shutdown)
        return Response(status_code=202)
    if operation == "health-summary":
        ready = await health_ready(request)
        if isinstance(ready, Response):
            return ready
        from deeptutor.api.routers.backup import backup_health_summary

        body = await request.json() if await request.body() else {}
        expected = body.get("expected_databases", 0) if isinstance(body, dict) else None
        if type(expected) is not int or expected < 0:
            return Response(status_code=400)
        return await asyncio.to_thread(backup_health_summary, home, expected)
    if operation == "rebuild-fts":
        task = getattr(request.app.state, "backup_fts_rebuild", None)
        if task is None or task.done():

            async def rebuild():
                try:
                    await asyncio.to_thread(rebuild_reading_indexes, home / "data")
                except Exception:
                    logger.exception("Could not rebuild reading indexes after restore")

            request.app.state.backup_fts_rebuild = asyncio.create_task(rebuild())
        return Response(status_code=202)
    if operation == "power-event":
        from deeptutor.runtime.power_lifecycle import handle_power_event

        fields = await request.json()
        try:
            return await handle_power_event(
                request.app,
                home,
                state=str(fields.get("state") or ""),
                sleep_duration_ms=float(fields.get("sleep_duration_ms") or 0.0),
            )
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
    if operation == "host-metrics":
        from deeptutor.runtime.resource_guard import get_resource_guard

        fields = await request.json()
        return get_resource_guard().record_host_metrics(fields if isinstance(fields, dict) else {})
    if operation == "memory-pressure":
        from deeptutor.runtime.resource_guard import get_resource_guard

        fields = await request.json()
        level = str((fields if isinstance(fields, dict) else {}).get("level") or "CRITICAL")
        try:
            next_level = get_resource_guard().trigger_external_pressure(level)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        return {"level": next_level}
    return Response(status_code=404)


_DESKTOP_WARM_ROUTER_REFERENCES = (
    "deeptutor.api.routers.reading:router",
    "deeptutor.api.routers.books:router",
    "deeptutor.api.routers.mastery_path:router",
    "deeptutor.api.routers.knowledge:router",
    "deeptutor.api.routers.practice:router",
    "deeptutor.api.routers.notebook:router",
)


@app.post("/health/desktop-home-ready", include_in_schema=False)
async def desktop_home_ready(request: Request):
    if not _owns_desktop_instance(request):
        return Response(status_code=404)
    _schedule_startup_recovery(request.app)
    if getattr(request.app.state, "desktop_warmup_pending", False):
        from deeptutor.api.warmup import start_background

        request.app.state.desktop_warmup_pending = False
        await asyncio.to_thread(_warm_model_client)
        start_background()
    if not getattr(request.app.state, "desktop_router_warmup_started", False):
        request.app.state.desktop_router_warmup_started = True

        def _warm_deferred_routers() -> None:
            time.sleep(0.8)
            try:
                _router_loader.warm_references(_DESKTOP_WARM_ROUTER_REFERENCES)
            except Exception:
                logger.debug("Desktop background router warmup skipped", exc_info=True)
            try:
                from openai import AsyncOpenAI  # noqa: F401
            except Exception:
                logger.debug("Desktop background openai warmup skipped", exc_info=True)
            try:
                from deeptutor.agents.loop.agent_loop import AgentLoop  # noqa: F401
                from deeptutor.agents.loop.pipeline import AgenticLoopPipeline  # noqa: F401
                from deeptutor.runtime.orchestrator import ChatOrchestrator  # noqa: F401
            except Exception:
                logger.debug("Desktop background agent loop warmup skipped", exc_info=True)
            try:
                from deeptutor.learning.atlas.loader import get_atlas_registry

                get_atlas_registry().get_subject_module_summaries()
            except Exception:
                logger.debug("Desktop background atlas summary warmup skipped", exc_info=True)
            try:
                from deeptutor.services.local_runtime_probe import run_silent_local_discovery

                asyncio.run(run_silent_local_discovery())
            except Exception:
                logger.debug("Desktop background silent local discovery skipped", exc_info=True)

        threading.Thread(
            target=_warm_deferred_routers,
            name="desktop-router-warmup",
            daemon=True,
        ).start()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@app.get("/health/desktop-settlement", include_in_schema=False)
async def desktop_settlement(request: Request):
    if not _owns_desktop_instance(request):
        return Response(status_code=404)
    container = getattr(request.app.state, "application_container", None)
    settling = container is not None and container.runtime_registry.has_settling_usage()
    return Response(status_code=202 if settling else 204, headers={"Cache-Control": "no-store"})


@app.get(
    "/health/live",
    **(
        {}
        if _desktop_routes
        else {"response_model": HealthLiveResponse, "response_model_exclude_unset": True}
    ),
)
async def health_live():
    return {"status": "alive"}


@app.get(
    "/health",
    include_in_schema=False,
    **(
        {}
        if _desktop_routes
        else {"response_model": HealthReadyResponse, "response_model_exclude_unset": True}
    ),
)
@app.get(
    "/health/ready",
    **(
        {}
        if _desktop_routes
        else {"response_model": HealthReadyResponse, "response_model_exclude_unset": True}
    ),
)
async def health_ready(request: Request):
    if not bool(getattr(request.app.state, "ready", False)):
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    container = getattr(request.app.state, "application_container", None)
    if container is None or not await container.coordinator.health():
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "coordination_unavailable"},
        )
    # The supervisor can authenticate a newly bound port without presenting
    # its maintenance token to an unknown listener.
    nonce = request.headers.get("x-lucern-health-challenge", "")
    instance = os.environ.get("DEEPTUTOR_DESKTOP_INSTANCE", "")
    if (
        instance
        and request.client
        and request.client.host in {"127.0.0.1", "::1"}
        and len(nonce) == 36
        and nonce.isascii()
    ):
        import hmac

        proof = hmac.digest(instance.encode(), b"lucern-health-v1:" + nonce.encode(), "sha256")
        return JSONResponse(
            {"status": "ready"},
            headers={
                "X-Lucern-Health-Proof": proof.hex(),
                "Cache-Control": "no-store",
            },
        )
    if _owns_desktop_instance(request):
        from deeptutor.services.auth import AUTH_ENABLED

        return {"status": "ready", "auth_enabled": AUTH_ENABLED}
    return {"status": "ready"}


if __name__ == "__main__":
    from deeptutor.api.run_server import main as run_server_main

    run_server_main()
