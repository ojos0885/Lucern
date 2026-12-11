"""Refresh credential-bearing files already present in each local account after unlock."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.utils.secret_box import read_protected_text
from deeptutor.utils.secret_files import checked_private_path
from deeptutor.utils.secrets_vault import SecretUnavailable, get_vault

from .runtime_settings import RuntimeSettingsService
from .vault_settings import PRIVATE_RUNTIME, read_kb_config

logger = logging.getLogger(__name__)


def refresh_after_unlock(root: Path, vault, kid: str) -> None:
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.services.config.settings_draft import SettingsDraftService
    from deeptutor.services.practice.due_reminders import load_reminder_config_raw
    from deeptutor.services.practice.webdav_sync import load_webdav_config_raw

    def visit(path, reader):
        try:
            checked_private_path(path)
            if not path.is_file():
                return
            current = vault.status()
            if get_vault() is not vault or current["status"] != "unlocked" or current["kid"] != kid:
                return
            reader(path)
        except (OSError, ValueError, SecretUnavailable):
            # Filename/owner/exception text may be sensitive. A later unlock retries any
            # unreadable file. Preserve a short registry reason, as with field-by-field reads.
            vault.registry.record(path.relative_to(root).as_posix(), "$refresh", "vault_locked")
            logger.warning("A private credential file could not be refreshed.")
        else:
            vault.registry.discard(path.relative_to(root).as_posix(), "$refresh")

    def child_directories(parent):
        try:
            checked_private_path(parent)
            children = list(parent.iterdir()) if parent.is_dir() else []
        except OSError:
            return
        for child in children:
            try:
                checked_private_path(child)
                if child.is_dir():
                    yield child
            except OSError:
                continue

    for owner in (root, *child_directories(root / "users")):
        settings = owner / "user/settings"
        try:
            has_settings = checked_private_path(settings).is_dir()
        except OSError:
            has_settings = False
        if has_settings:
            service = RuntimeSettingsService.get_instance(settings)
            for name in sorted(PRIVATE_RUNTIME):
                visit(
                    settings / (name + ".json"),
                    lambda _, name=name: getattr(service, "load_" + name)(),
                )
            visit(settings / "mineru.json", lambda _: service.load_document_parsing())
            visit(
                settings / "model_catalog.json",
                lambda p: ModelCatalogService.get_instance(p).load(),
            )
            visit(
                settings / "settings_draft.json",
                lambda p: SettingsDraftService.get_instance(p).load(),
            )
            visit(
                settings / "due_reminders.json", lambda p: load_reminder_config_raw(config_path=p)
            )
            visit(settings / "webdav_sync.json", lambda p: load_webdav_config_raw(config_path=p))
        visit(owner / "knowledge_bases/kb_config.json", read_kb_config)
        visit(owner / "user/auth_secret", lambda p: read_protected_text(p, aad_scope="auth_secret"))
    visit(
        root / "system/auth/auth_secret", lambda p: read_protected_text(p, aad_scope="auth_secret")
    )
    for owner in child_directories(root / "system/user-secrets"):
        visit(
            owner / "private/video-learning-invidious/account.json",
            lambda p: read_protected_text(p, aad_scope="invidious"),
        )


def enqueue_vault_refresh(request, status) -> None:
    if status["status"] != "unlocked" or not status["kid"]:
        return
    state = request.app.state
    job = (get_runtime_data_root(), get_vault(), status["kid"])
    task = getattr(state, "vault_refresh_task", None)
    if task is not None and not task.done():
        if state.vault_refresh_active != job:
            state.vault_refresh_pending = job
        return
    state.vault_refresh_pending = job

    async def drain():
        while state.vault_refresh_pending is not None:
            state.vault_refresh_active = state.vault_refresh_pending
            state.vault_refresh_pending = None
            try:
                await asyncio.to_thread(refresh_after_unlock, *state.vault_refresh_active)
            except Exception:
                logger.warning("A credential refresh could not finish.")
            finally:
                state.vault_refresh_active = None

    state.vault_refresh_active = None
    state.vault_refresh_task = asyncio.create_task(drain())
