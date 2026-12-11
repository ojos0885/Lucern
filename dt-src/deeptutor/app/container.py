"""Process-level dependency container and scoped runtime registry."""

from __future__ import annotations

import asyncio
import contextlib
from functools import cached_property
import logging
import os
import socket
from typing import TYPE_CHECKING, Any, Callable
import uuid

from deeptutor.runtime.coordination import (
    CoordinationSettings,
    MemoryCoordinator,
    RuntimeConfigurationError,
    RuntimeCoordinator,
    TurnRecoveryService,
)
from deeptutor.runtime.registry.capability_registry import get_capability_registry
from deeptutor.services.config import load_integrations_settings, load_system_settings

if TYPE_CHECKING:
    from deeptutor.runtime.turn_engine import TurnEngine
    from deeptutor.services.session.protocol import SessionStoreProtocol
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager

    from .service import TurnApplicationService

logger = logging.getLogger(__name__)


class StoreProvider:
    def get(self) -> SessionStoreProtocol:
        from deeptutor.services.session import get_session_store

        return get_session_store()


class RuntimeRegistry:
    def __init__(
        self,
        coordinator: RuntimeCoordinator,
        worker_id: str,
        turn_engine: TurnEngine | None = None,
        *,
        turn_engine_provider: Callable[[], TurnEngine] | None = None,
    ) -> None:
        self.coordinator = coordinator
        self.worker_id = worker_id
        self.turn_engine = turn_engine
        self._turn_engine_provider = turn_engine_provider
        self._runtimes: dict[str, TurnRuntimeManager] = {}

    def get(self, store: SessionStoreProtocol) -> TurnRuntimeManager:
        from deeptutor.services.session.scope import store_scope

        key = store_scope(store).cache_key
        runtime = self._runtimes.get(key)
        if runtime is None:
            from deeptutor.services.session.turn_runtime import TurnRuntimeManager

            resolved_engine = self.turn_engine
            if resolved_engine is None and self._turn_engine_provider is not None:
                resolved_engine = self._turn_engine_provider()
            runtime = TurnRuntimeManager(
                store,
                coordinator=self.coordinator,
                owner_id=self.worker_id,
                turn_engine=resolved_engine,
            )
            self._runtimes[key] = runtime
        return runtime

    async def close(self, *, drain_timeout_seconds: float = 60.0) -> None:
        runtimes = list(self._runtimes.values())
        self._runtimes.clear()
        if runtimes:
            await asyncio.gather(
                *(
                    runtime.close(drain_timeout_seconds=drain_timeout_seconds)
                    for runtime in runtimes
                ),
                return_exceptions=True,
            )

    def has_settling_usage(self) -> bool:
        return any(
            execution.settling_usage
            for runtime in self._runtimes.values()
            for execution in runtime._executions.values()
        )

    def owner_turn_count(self) -> int:
        return sum(len(runtime._executions) for runtime in self._runtimes.values())


class ApplicationContainer:
    def __init__(
        self,
        *,
        settings: CoordinationSettings,
        coordinator: RuntimeCoordinator,
        worker_id: str,
    ) -> None:
        self.settings = settings
        self.coordinator = coordinator
        self.worker_id = worker_id
        self.capability_registry = get_capability_registry()
        self.capability_catalog = self.capability_registry.catalog
        self.runtime_registry = RuntimeRegistry(
            coordinator,
            worker_id,
            turn_engine_provider=lambda: self.turn_engine,
        )
        self._recovery_services: dict[str, TurnRecoveryService] = {}
        self._started = False
        self._module_lease: contextlib.AbstractContextManager | None = None
        self._startup_recovery_task: asyncio.Task[None] | None = None

    @cached_property
    def turn_engine(self) -> TurnEngine:
        from deeptutor.runtime.turn_engine import TurnEngine

        return TurnEngine(self.capability_registry)

    @cached_property
    def store_provider(self) -> StoreProvider:
        return StoreProvider()

    @cached_property
    def turns(self) -> TurnApplicationService:
        from .service import TurnApplicationService

        return TurnApplicationService(self.store_provider, self.runtime_registry, self.coordinator)

    @classmethod
    def build(cls) -> "ApplicationContainer":
        from deeptutor.services.path_service import get_path_service

        settings_dir = get_path_service().get_settings_dir()
        integrations = (
            load_integrations_settings()
            if (settings_dir / "integrations.json").is_file()
            or os.environ.get("DEEPTUTOR_TURN_COORDINATION_BACKEND")
            else {}
        )
        settings = CoordinationSettings.from_runtime_settings(
            load_system_settings(), integrations
        )
        coordinator: RuntimeCoordinator
        if settings.backend == "redis":
            from deeptutor.runtime.coordination.redis import RedisCoordinator

            coordinator = RedisCoordinator(
                settings.redis_url,
                key_prefix=settings.key_prefix,
                lease_ttl_seconds=settings.lease_ttl_seconds,
                stream_retention_seconds=settings.stream_retention_seconds,
            )
        else:
            coordinator = MemoryCoordinator(lease_ttl_seconds=settings.lease_ttl_seconds)
        worker_id = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        return cls(settings=settings, coordinator=coordinator, worker_id=worker_id)

    async def start(self) -> None:
        if self._started:
            return
        from deeptutor.modules.lifecycle import environment_lease

        lease = environment_lease()
        lease.__enter__()
        self._module_lease = lease
        try:
            if not await self.coordinator.health():
                raise RuntimeConfigurationError(
                    "Turn coordination backend is unavailable; refusing to start"
                )
            self._started = True
        except BaseException:
            lease.__exit__(None, None, None)
            self._module_lease = None
            raise
        try:
            from deeptutor.runtime.resource_guard import get_resource_guard

            get_resource_guard().start()
        except Exception:
            logger.debug("ResourceGuard startup skipped", exc_info=True)

    async def close(self) -> None:
        if not self._started:
            return
        try:
            recovery_task = getattr(self, "_startup_recovery_task", None)
            if recovery_task is not None:
                self._startup_recovery_task = None
                if not recovery_task.done():
                    recovery_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await recovery_task
            # Await cancellation cleanup before releasing the environment lease.
            await self.runtime_registry.close(drain_timeout_seconds=0.0)
            from deeptutor.runtime.memory_reclaim import cancel_idle_reclaim
            from deeptutor.runtime.resource_guard import get_resource_guard

            cancel_idle_reclaim()
            with contextlib.suppress(Exception):
                get_resource_guard().stop()
            with contextlib.suppress(Exception):
                await self.coordinator.close()
        finally:
            self._started = False
            lease = getattr(self, "_module_lease", None)
            if lease is not None:
                lease.__exit__(None, None, None)
                self._module_lease = None

    async def recover_once(self, *, reap_orphaned: bool = False) -> int:
        """Recover expired turns across every registered user repository.

        Missing turns are deliberately not acknowledged by a repository's
        recovery service; the next user scope therefore still gets a chance
        to claim and recover them.

        ``reap_orphaned`` additionally fails live rows that no worker owns.
        Only the startup path sets it: a restart drops the in-memory
        coordinator's leases, so ``TurnRecoveryService`` has nothing to recover
        and the rows it left behind would keep their sessions ``running``
        forever — unselectable for deletion in the sidebar. Returns the number
        of reaped rows.
        """

        from deeptutor.multi_user.paths import user_context
        from deeptutor.services.workspace.activity import acquire_activity
        from deeptutor.services.workspace.models import WorkspaceError

        reaped = 0
        seen: set[str] = set()
        for user in self._local_users():
            with user_context(user):
                try:
                    activity = acquire_activity()
                except WorkspaceError:
                    continue
                try:
                    reaped += await self._recover_user_workspaces(
                        seen, reap_orphaned=reap_orphaned
                    )
                finally:
                    activity.close()
        return reaped

    async def _recover_user_workspaces(
        self, seen: set[str], *, reap_orphaned: bool = False
    ) -> int:
        from deeptutor.services.session.scope import store_scope
        from deeptutor.services.workspace import get_content_workspace_service
        from deeptutor.services.workspace.context import workspace_context
        from deeptutor.services.workspace.models import WorkspaceError

        reaped = 0
        workspace_ids = [""] + [
            row["workspace_id"]
            for row in get_content_workspace_service()._catalog()
            if row.get("kind") == "workspace" and os.path.isdir(row["path"])
        ]
        for workspace_id in workspace_ids:
            try:
                with workspace_context(workspace_id):
                    store = self.store_provider.get()
                    scope_key = store_scope(store).cache_key
                    if scope_key in seen:
                        continue
                    seen.add(scope_key)
                    recovery = self._recovery_services.get(scope_key)
                    if recovery is None:
                        recovery = TurnRecoveryService(self.coordinator, store)
                        self._recovery_services[scope_key] = recovery
                    await recovery.recover_once()
                    if reap_orphaned:
                        for turn in await store.list_nonterminal_turns():
                            turn_id = str(turn.get("id") or "")
                            if turn_id and await self.turns.reap_orphaned_turn(turn_id):
                                reaped += 1
            except WorkspaceError:
                continue
        return reaped

    @staticmethod
    def _local_users() -> list[Any]:
        """Return the admin plus every registered local user scope."""

        from deeptutor.multi_user.identity import list_user_info
        from deeptutor.multi_user.models import CurrentUser
        from deeptutor.multi_user.paths import local_admin_user, scope_for_user

        users = [local_admin_user()]
        for record in list_user_info():
            user_id = str(record.get("id") or "").strip()
            role = str(record.get("role") or "user")
            if not user_id or role == "admin":
                continue
            users.append(
                CurrentUser(
                    id=user_id,
                    username=str(record.get("username") or user_id),
                    role="user",
                    scope=scope_for_user(user_id, is_admin=False),
                )
            )
        return users

    async def migrate_legacy_chat(self, *, dry_run: bool = False) -> dict[str, Any]:
        """Migrate the current scope's removed v1 JSON chat store."""

        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.session.legacy_migration import (
            LegacyChatSessionMigrator,
        )

        paths = get_path_service()
        migrator = LegacyChatSessionMigrator(
            self.store_provider.get(),
            paths.get_session_file("chat"),
            paths.get_user_root() / "archive" / "legacy-chat",
        )
        return (await migrator.migrate(dry_run=dry_run)).to_dict()

    async def migrate_all_legacy_chats(self, *, dry_run: bool = False) -> list[dict[str, Any]]:
        """Migrate admin and every registered local user scope."""

        from deeptutor.services.session.legacy_migration import (
            migrate_all_legacy_chat_scopes,
        )

        return await migrate_all_legacy_chat_scopes(dry_run=dry_run)

    async def migrate_all_workspace_preferences(self) -> list[dict[str, Any]]:
        """Upgrade legacy Reading/Mastery metadata in every account scope."""

        from deeptutor.multi_user.identity import list_user_info
        from deeptutor.multi_user.models import CurrentUser
        from deeptutor.multi_user.paths import local_admin_user, scope_for_user, user_context

        users = [local_admin_user()]
        users.extend(
            CurrentUser(
                id=str(record.get("id") or ""),
                username=str(record.get("username") or record.get("id") or ""),
                role="admin" if str(record.get("role") or "user") == "admin" else "user",
                scope=scope_for_user(
                    str(record.get("id") or ""),
                    is_admin=str(record.get("role") or "user") == "admin",
                ),
            )
            for record in list_user_info()
            if str(record.get("id") or "").strip()
        )

        reports: list[dict[str, Any]] = []
        seen_users: set[str] = set()
        for user in users:
            if user.id in seen_users:
                continue
            seen_users.add(user.id)
            with user_context(user):
                from deeptutor.services.workspace.activity import acquire_activity
                from deeptutor.services.workspace.models import WorkspaceError

                try:
                    activity = acquire_activity()
                except WorkspaceError as exc:
                    reports.append({"user_id": user.id, "skipped": str(exc)})
                    continue
                try:
                    migrated = await self.store_provider.get().migrate_workspace_preferences()
                finally:
                    activity.close()
            reports.append(
                {
                    "user_id": user.id,
                    "scope": user.scope.cache_key,
                    "migrated": migrated,
                }
            )
        return reports

    async def adopt_all_book_chat_sessions(self) -> list[dict[str, Any]]:
        """Legacy no-op after retiring the standalone AI Books module."""
        return []

    async def run_startup_data_migrations(self) -> dict[str, list[dict[str, Any]]]:
        """Run every idempotent migration shared by all server launch modes."""

        result = {
            "legacy_chat": await self.migrate_all_legacy_chats(),
            "workspace_preferences": await self.migrate_all_workspace_preferences(),
            "book_chats": await self.adopt_all_book_chat_sessions(),
        }
        from deeptutor.multi_user.paths import user_context
        from deeptutor.services.workspace.session_move import migrate_legacy_bindings

        reports = []
        for user in self._local_users():
            with user_context(user):
                from deeptutor.services.workspace.models import WorkspaceError

                try:
                    reports.append(
                        {
                            "user_id": user.id,
                            "migrated": await asyncio.to_thread(migrate_legacy_bindings),
                        }
                    )
                except WorkspaceError as exc:
                    reports.append({"user_id": user.id, "skipped": str(exc)})
        result["workspace_data"] = reports
        return result

    async def runtime_report(self) -> dict[str, Any]:
        report = self.settings.runtime_report()
        coordinator_healthy = await self.coordinator.health()
        report.update(
            {
                "worker_id": self.worker_id,
                "redis_status": (
                    "ok"
                    if self.settings.backend == "redis" and coordinator_healthy
                    else ("unavailable" if self.settings.backend == "redis" else "not_configured")
                ),
                "leader_id": await self.coordinator.leader_id(),
                "owner_turn_count": self.runtime_registry.owner_turn_count(),
                "recovery_backlog": sum(
                    recovery.backlog for recovery in self._recovery_services.values()
                ),
            }
        )
        return report


_default_container: ApplicationContainer | None = None


def get_application_container() -> ApplicationContainer:
    global _default_container
    if _default_container is None:
        _default_container = ApplicationContainer.build()
    return _default_container


def set_application_container(container: ApplicationContainer | None) -> None:
    global _default_container
    _default_container = container


async def close_application_container() -> None:
    """Close an existing default runtime without constructing one for cleanup."""
    global _default_container
    container = _default_container
    if container is None:
        return
    try:
        await container.close()
    finally:
        if _default_container is container:
            _default_container = None


__all__ = [
    "ApplicationContainer",
    "RuntimeRegistry",
    "StoreProvider",
    "get_application_container",
    "set_application_container",
    "close_application_container",
]
