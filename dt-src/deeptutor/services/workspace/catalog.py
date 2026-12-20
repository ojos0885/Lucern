"""Workspace identities, built-in roots, configuration snapshots and migration.

The filesystem service supplies path confinement and file presentation; this
mixin owns the persistent catalog, keeping content operations independent of
workspace management.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import stat
import threading
import time
from typing import TYPE_CHECKING, Any
import uuid

from deeptutor.multi_user.context import get_current_user_or_none
from deeptutor.multi_user.models import LOCAL_ADMIN_ID
from deeptutor.runtime.process import probe_process_liveness
from deeptutor.services.settings.interface_settings import atomic_update
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.services.workspace.models import (
    MAX_WORKSPACE_INSTRUCTIONS_CHARS,
    WorkspaceBinding,
    WorkspaceError,
)
from deeptutor.utils.secret_files import ensure_private_directory

logger = logging.getLogger(__name__)

_INTERNAL_DIR = ".deeptutor"
_SINGLE_WS_MODE_LOCK = threading.Lock()
_SINGLE_WS_MODE_TTL_S = 5.0
_SINGLE_WS_MODE_CACHE: dict[
    tuple[str, str],
    tuple[float, tuple[int, int, int, int], bool],
] = {}


def _catalog_stat_signature(path: Path) -> tuple[int, int, int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    try:
        wst = os.stat(f"{path}-wal")
        return (
            int(st.st_mtime_ns),
            int(st.st_size),
            int(wst.st_mtime_ns) if wst.st_size > 0 else 0,
            int(wst.st_size),
        )
    except OSError:
        return (int(st.st_mtime_ns), int(st.st_size), 0, 0)


def _invalidate_single_workspace_cache(catalog_path: Path | None = None) -> None:
    with _SINGLE_WS_MODE_LOCK:
        if catalog_path is None:
            _SINGLE_WS_MODE_CACHE.clear()
        else:
            prefix = str(catalog_path)
            for key in [k for k in _SINGLE_WS_MODE_CACHE if k[0] == prefix]:
                _SINGLE_WS_MODE_CACHE.pop(key, None)


def _owner_id() -> str:
    # Administrators share the same runtime settings and scope directory.
    # Token/account IDs must not create different system roots in that scope.
    # Match get_current_user() without resolving the admin's physical
    # workspace root solely to read this constant ID on every lookup.
    actor = get_current_user_or_none()
    return actor.scope.user_id if actor is not None else LOCAL_ADMIN_ID


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkspaceCatalogMixin:
    if TYPE_CHECKING:
        # Supplied by ContentWorkspaceService, which owns filesystem access.
        @staticmethod
        def _paths() -> Any: ...
        def _default_root(self) -> Path: ...
        def _deployment_root(self) -> Path | None: ...
        def _assert_allowed_root(self, root: Path) -> None: ...
        def binding_by_id(self, workspace_id: str) -> WorkspaceBinding: ...
        def current_binding(self, *, ensure_output: bool = False) -> WorkspaceBinding: ...
        def _read_settings(self) -> dict[str, Any]: ...
        def _settings_file(self) -> Path: ...
        def validate(self, path: str | Path | None) -> dict[str, Any]: ...
        def _ensure_ready(self, binding: WorkspaceBinding) -> None: ...

    def _catalog_file(self) -> Path:
        return self._paths().get_runtime_state_dir() / "workspaces.sqlite3"

    def _managed_root(self) -> Path:
        configured = self._catalog_metadata("root")
        if configured:
            return Path(configured).expanduser().resolve()
        if root := self._deployment_content_root():
            return root / "workspaces"
        return self._default_root().parent / "workspaces"

    def _session_root(self) -> Path:
        # Retain access to previously registered session roots and artifacts.
        if root := self._deployment_content_root():
            return root / "sessions"
        return self._paths().get_runtime_state_dir() / "session_workspaces"

    def _deployment_content_root(self) -> Path | None:
        # The sidecar already shares /workspace/outputs read-write. Keep
        # content there without mounting application settings or databases.
        # The internal directory is excluded from the legacy workspace's
        # discovery tools; each chat receives only its own leaf as its root.
        deployment = self._deployment_root()
        if deployment is None:
            return None
        owner = uuid.uuid5(uuid.NAMESPACE_URL, _owner_id()).hex
        return deployment / "outputs" / _INTERNAL_DIR / "chat" / owner

    @contextmanager
    def _catalog_connection(self):
        path = self._catalog_file()
        ensure_private_directory(path.parent)
        conn = connect_sqlite(path, timeout=30.0)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS workspaces (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            with conn:
                yield conn
        finally:
            conn.close()

    def _read_catalog(self, query: str, params: tuple = ()) -> list[tuple]:
        path = self._catalog_file()
        if not path.is_file():
            return []
        # Reads must observe committed writes from other processes, including
        # migration locks. Avoid running DDL and chmod on every lookup.
        try:
            with closing(connect_sqlite(path.as_uri() + "?mode=ro", uri=True, timeout=30.0)) as conn:
                return conn.execute(query, params).fetchall()
        except sqlite3.OperationalError as exc:
            if not str(exc).startswith("no such table:"):
                raise
        # Older/partially initialized registries still get the existing idempotent schema.
        with self._catalog_connection() as conn:
            return conn.execute(query, params).fetchall()

    def _restored_registration(self, row: dict[str, Any]) -> dict[str, Any]:
        """Resolve a managed directory after a profile was restored elsewhere.

        The catalog stores absolute paths. Only rebase a missing standard
        location onto a pre-existing directory with the same identity under
        this owner's home. Never create an empty replacement, follow a
        redirect, rewrite the catalog on a read, or move a chosen workspace.
        """
        wid = str(row.get("workspace_id") or "")
        kind = row.get("kind")
        if (
            row.get("follows_root") is not True
            or kind not in ("general", "system", "workspace")
            or not re.fullmatch(r"ws_[0-9a-f]{32}", wid)
            or (kind != "workspace" and wid != self._builtin_id(kind))
        ):
            return row
        original = Path(str(row.get("path") or ""))
        if original.name != wid or original.parent.name != "workspaces":
            return row
        local = self._default_root().parent / "workspaces"
        restored = local / wid
        if restored == original or os.path.lexists(original) or self._managed_root() != local:
            return row
        try:
            if not restored.is_dir() or restored.resolve(strict=True) != restored:
                return row
            for part in (local, restored):
                if (
                    getattr(part.lstat(), "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    return row
        except (OSError, RuntimeError):
            return row
        return {**row, "path": str(restored)}

    def _catalog(self) -> list[dict[str, Any]]:
        try:
            rows = [json.loads(value) for (value,) in self._read_catalog(
                "SELECT payload FROM workspaces ORDER BY rowid"
            )]
        except (sqlite3.Error, ValueError) as exc:
            raise WorkspaceError("The workspace registry could not be read.") from exc
        owner = _owner_id()
        return [self._restored_registration(row) for row in rows if row.get("owner_id") == owner]

    def _registration(self, workspace_id: str) -> dict[str, Any] | None:
        try:
            rows = self._read_catalog("SELECT payload FROM workspaces WHERE id = ?", (workspace_id,))
            row = json.loads(rows[0][0]) if rows else None
        except (sqlite3.Error, ValueError) as exc:
            raise WorkspaceError("The workspace registry could not be read.") from exc
        if row and row.get("workspace_id") == workspace_id and row.get("owner_id") == _owner_id():
            return self._restored_registration(row)
        return None

    def _save_registration(self, row: dict[str, Any]) -> dict[str, Any]:
        # Serialize first registration across processes, including two requests
        # registering the same physical folder under different display names.
        with self._catalog_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT payload FROM workspaces WHERE id = ? OR "
                "(json_extract(payload, '$.owner_id') = ? AND json_extract(payload, '$.path') = ?)",
                (row["workspace_id"], row["owner_id"], row["path"]),
            ).fetchone()
            if existing:
                saved = json.loads(existing[0])
                if saved.get("owner_id") != row["owner_id"]:
                    raise WorkspaceError("Workspace identity belongs to another user.")
                return saved
            conn.execute(
                "INSERT INTO workspaces VALUES (?, ?)",
                (row["workspace_id"], json.dumps(row, ensure_ascii=False)),
            )
        _invalidate_single_workspace_cache(self._catalog_file())
        return row

    def _registered_binding(self, row: dict[str, Any]) -> WorkspaceBinding:
        root = Path(row["path"]).expanduser().resolve()
        self._assert_allowed_root(root)
        return WorkspaceBinding(row["workspace_id"], root, row["display_name"])

    def registered_bindings(self) -> list[WorkspaceBinding]:
        """All non-default workspaces registered for the current owner.

        Read-only enumeration for account-level aggregation (e.g. Memory L1
        snapshots, #1799). Bindings whose storage moved or grew symlinks are
        skipped rather than raised: one broken registration must not blank an
        account-wide scan.
        """
        out: list[WorkspaceBinding] = []
        for row in self._catalog():
            try:
                binding = self._registered_binding(row)
            except WorkspaceError:
                logger.warning(
                    "workspace %s skipped during enumeration: storage unavailable",
                    row.get("workspace_id"),
                )
                continue
            if not binding.is_default:
                out.append(binding)
        return out

    def _catalog_metadata(self, key: str) -> Any:
        rows = self._read_catalog("SELECT value FROM metadata WHERE key = ?", (key,))
        return json.loads(rows[0][0]) if rows else None

    def _builtin_id(self, kind: str) -> str:
        return f"ws_{uuid.uuid5(uuid.NAMESPACE_URL, f'{_owner_id()}:workspace:{kind}').hex}"

    def _ensure_builtin_workspaces(self) -> None:
        rows = {row["workspace_id"]: row for row in self._catalog()}
        for kind, name in (("system", "System workspace"), ("general", "General workspace")):
            workspace_id = self._builtin_id(kind)
            if workspace_id in rows:
                continue
            root = self._managed_root() / workspace_id
            # Publish a built-in only after its initial files are ready.
            # Concurrent requests must not race the one-time skill import.
            with self._catalog_connection() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute(
                    "SELECT id FROM workspaces WHERE id = ?", (workspace_id,)
                ).fetchone():
                    continue
                ensure_private_directory(root)
                if kind == "system":
                    legacy_skills = self._default_root() / "skills"
                    skills = root / "skills"
                    if legacy_skills.is_dir() and not skills.exists():
                        temporary = root / f".skills-import-{uuid.uuid4().hex}"
                        try:
                            shutil.copytree(legacy_skills, temporary, symlinks=True)
                            temporary.rename(skills)
                        finally:
                            if temporary.exists():
                                shutil.rmtree(temporary)
                    else:
                        skills.mkdir(exist_ok=True)
                    self._write_system_snapshot(root)
                row = {
                    "workspace_id": workspace_id,
                    "owner_id": _owner_id(),
                    "path": str(root),
                    "display_name": name,
                    "kind": kind,
                    "follows_root": True,
                    "archived": False,
                    "created_at": _utc_now(),
                }
                conn.execute(
                    "INSERT INTO workspaces VALUES (?, ?)",
                    (workspace_id, json.dumps(row, ensure_ascii=False)),
                )

    def _write_system_snapshot(self, root: Path) -> dict[str, Any]:
        from deeptutor.multi_user.paths import SYSTEM_ROOT
        from deeptutor.services.workspace.snapshot import write_snapshot

        paths = [self._paths().get_settings_dir() / "mcp.json"]
        owner = _owner_id()
        if re.fullmatch(r"[A-Za-z0-9_-]+", owner):
            paths.append(SYSTEM_ROOT / "user-mcp" / f"{owner}.json")
        return write_snapshot(root, self._paths().get_settings_dir(), mcp_paths=paths)

    def system_binding(self) -> WorkspaceBinding:
        self.assert_available()
        self._ensure_builtin_workspaces()
        return self.binding_by_id(self._builtin_id("system"))

    def general_binding(self) -> WorkspaceBinding:
        self.assert_available()
        self._ensure_builtin_workspaces()
        return self.binding_by_id(self._builtin_id("general"))

    def refresh_system_snapshot(self) -> dict[str, Any]:
        self.assert_available()
        return self._write_system_snapshot(self.system_binding().root)

    def is_single_workspace_mode(self) -> bool:
        """Return True when the current owner has 0 active ``kind == 'workspace'`` rows."""
        path = self._catalog_file()
        owner = _owner_id()
        sig = _catalog_stat_signature(path)
        if sig is None:
            return True
        cache_key = (str(path), owner)
        now = time.monotonic()
        with _SINGLE_WS_MODE_LOCK:
            cached = _SINGLE_WS_MODE_CACHE.get(cache_key)
            if cached is not None and now <= cached[0] and cached[1] == sig:
                return cached[2]
        rows = self._catalog()
        result = not any(
            row.get("kind") == "workspace" and not bool(row.get("archived"))
            for row in rows
        )
        sig_after = _catalog_stat_signature(path) or sig
        with _SINGLE_WS_MODE_LOCK:
            _SINGLE_WS_MODE_CACHE[cache_key] = (
                time.monotonic() + _SINGLE_WS_MODE_TTL_S,
                sig_after,
                result,
            )
        return result

    def describe_catalog(self) -> dict[str, Any]:
        return {
            "root": str(self._managed_root()),
            "workspaces": self.list_workspaces(),
            "migration": self._catalog_metadata("migration"),
        }

    def list_workspaces(self) -> list[dict[str, Any]]:
        self._ensure_builtin_workspaces()
        # Preserve explicitly selected legacy directories, without making the
        # old runtime directory the new default conversation workspace.
        legacy = []
        current = self.current_binding()
        if not current.is_default:
            legacy.append(current)
        for row in self._read_settings().get("bindings") or []:
            try:
                legacy.append(self.binding_by_id(str(row.get("id") or "")))
            except WorkspaceError:
                continue
        registered = {row["workspace_id"] for row in self._catalog()}
        for binding in legacy:
            if binding.workspace_id not in registered:
                self._save_registration(
                    {
                        "workspace_id": binding.workspace_id,
                        "owner_id": _owner_id(),
                        "path": str(binding.root),
                        "display_name": binding.display_name,
                        "kind": "workspace",
                        "follows_root": False,
                        "archived": False,
                        "created_at": _utc_now(),
                    }
                )
        result = []
        for row in self._catalog():
            if row.get("kind") == "session":
                continue
            status = self.validate(row["path"])
            item: dict[str, Any] = {
                "workspace_id": row["workspace_id"],
                "display_name": row["display_name"],
                "path": row["path"],
                "kind": row["kind"],
                "follows_root": bool(row.get("follows_root", False)),
                "archived": bool(row.get("archived")),
                "created_at": row["created_at"],
                "status": status["status"],
                "error": status.get("error", ""),
                "instructions": row.get("instructions") or "",
                "resources": row.get("resources")
                or {"skills": None, "mcp": None, "knowledge_bases": None},
            }
            if row.get("subject_id"):
                item["subject_id"] = str(row["subject_id"])
            result.append(item)
        return sorted(result, key=lambda row: {"system": 0, "general": 1}.get(row["kind"], 2))

    def create_workspace(
        self,
        name: str,
        path: str | None = None,
        *,
        resources: dict | None = None,
        instructions: str | None = None,
    ) -> dict[str, Any]:
        self.assert_available()
        name = name.strip()
        if not name or len(name) > 100:
            raise WorkspaceError("A workspace name must contain 1 to 100 characters.")
        if instructions is not None:
            instructions = self._validate_instructions(instructions)
        if resources is not None:
            from deeptutor.services.workspace.resources import validate_resources

            resources = validate_resources(resources)
        workspace_id = f"ws_{uuid.uuid4().hex}"
        root = Path(path).expanduser().resolve() if path else self._managed_root() / workspace_id
        self._assert_allowed_root(root)
        if path:
            if not root.is_dir():
                raise WorkspaceError("The selected workspace folder does not exist.")
        else:
            ensure_private_directory(root)
        # Reusing a folder must reuse its identity, including legacy artifacts.
        for row in self.list_workspaces():
            if Path(row["path"]).resolve() == root:
                return self.update_workspace(
                    row["workspace_id"],
                    name=name,
                    archived=False,
                    resources=resources,
                    instructions=instructions,
                )
        binding = WorkspaceBinding(workspace_id, root, name)
        self._ensure_ready(binding)
        saved = self._save_registration(
            {
                "workspace_id": workspace_id,
                "owner_id": _owner_id(),
                "path": str(root),
                "display_name": name,
                "kind": "workspace",
                "follows_root": path is None,
                "archived": False,
                "created_at": _utc_now(),
                "resources": resources or {},
                "instructions": instructions or "",
            }
        )
        if saved["kind"] != "workspace":
            raise WorkspaceError("This folder belongs to a private conversation.")
        return next(
            row for row in self.list_workspaces() if row["workspace_id"] == saved["workspace_id"]
        )

    def ensure_subject_workspace(
        self,
        subject_id: str,
        display_name: str,
        *,
        unified_single_workspace: bool = True,
    ) -> dict[str, Any]:
        """Idempotently find or create a dedicated non-archived workspace for a subject."""
        self.assert_available()
        canonical_subject = str(subject_id or "").strip()
        clean_name = str(display_name or canonical_subject or "").strip()[:100]
        if not canonical_subject or not clean_name:
            raise WorkspaceError("subject_id and display_name are required for a subject workspace.")
        self._ensure_builtin_workspaces()
        legacy_mode = (
            os.environ.get("LUCERN_LEGACY_SUBJECT_WORKSPACES", "").strip() == "1"
            or not unified_single_workspace
        )
        if not legacy_mode:
            general = self.binding_by_id(self._builtin_id("general"))
            return {
                "workspace_id": "",
                "display_name": general.display_name,
                "path": str(general.root),
                "kind": "general",
                "subject_id": canonical_subject,
                "archived": False,
                "follows_root": True,
                "resources": {"skills": None, "mcp": None, "knowledge_bases": None},
                "instructions": "",
            }
        owner = _owner_id()
        target_workspace_id = ""
        needs_prepare: WorkspaceBinding | None = None
        with self._catalog_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            records = conn.execute("SELECT payload FROM workspaces").fetchall()
            subject_match: dict[str, Any] | None = None
            name_match: dict[str, Any] | None = None
            for (payload_text,) in records:
                row = json.loads(payload_text)
                if (
                    row.get("owner_id") != owner
                    or bool(row.get("archived"))
                    or row.get("kind") != "workspace"
                ):
                    continue
                if str(row.get("subject_id") or "").strip() == canonical_subject:
                    subject_match = row
                    break
                if (
                    not row.get("subject_id")
                    and str(row.get("display_name") or "").strip().casefold()
                    == clean_name.casefold()
                ):
                    name_match = row
            matched = subject_match or name_match
            if matched is not None:
                target_workspace_id = str(matched["workspace_id"])
                if str(matched.get("subject_id") or "").strip() != canonical_subject:
                    matched["subject_id"] = canonical_subject
                    conn.execute(
                        "UPDATE workspaces SET payload = ? WHERE id = ?",
                        (json.dumps(matched, ensure_ascii=False), target_workspace_id),
                    )
                needs_prepare = WorkspaceBinding(
                    target_workspace_id,
                    Path(matched["path"]),
                    str(matched.get("display_name") or clean_name),
                )
            else:
                target_workspace_id = f"ws_{uuid.uuid4().hex}"
                root = self._managed_root() / target_workspace_id
                self._assert_allowed_root(root)
                ensure_private_directory(root)
                needs_prepare = WorkspaceBinding(target_workspace_id, root, clean_name)
                self._ensure_ready(needs_prepare)
                new_row = {
                    "workspace_id": target_workspace_id,
                    "owner_id": owner,
                    "path": str(root),
                    "display_name": clean_name,
                    "kind": "workspace",
                    "follows_root": True,
                    "archived": False,
                    "created_at": _utc_now(),
                    "resources": {},
                    "instructions": "",
                    "subject_id": canonical_subject,
                }
                conn.execute(
                    "INSERT INTO workspaces VALUES (?, ?)",
                    (target_workspace_id, json.dumps(new_row, ensure_ascii=False)),
                )
            conn.commit()
        if needs_prepare is not None:
            ensure_private_directory(needs_prepare.root)
            self._ensure_ready(needs_prepare)
        _invalidate_single_workspace_cache(self._catalog_file())
        return next(
            row for row in self.list_workspaces() if row["workspace_id"] == target_workspace_id
        )

    def update_workspace(
        self,
        workspace_id: str,
        *,
        name: str | None = None,
        archived: bool | None = None,
        resources: dict | None = None,
        instructions: str | None = None,
    ) -> dict[str, Any]:
        self.assert_available()
        if name is not None and (not name.strip() or len(name.strip()) > 100):
            raise WorkspaceError("A workspace name must contain 1 to 100 characters.")
        if instructions is not None:
            instructions = self._validate_instructions(instructions)
        if resources is not None:
            from deeptutor.services.workspace.resources import validate_resources

            previous = next((r for r in self._catalog() if r["workspace_id"] == workspace_id), {})
            resources = validate_resources(
                resources, previous=previous.get("resources"), workspace_id=workspace_id
            )
        with self._catalog_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            record = conn.execute(
                "SELECT payload FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
            row = json.loads(record[0]) if record else None
            if (
                not row
                or row.get("owner_id") != _owner_id()
                or row.get("kind") not in {"workspace", "general"}
            ):
                raise WorkspaceError("Workspace not found.")
            if row["kind"] == "general" and (name is not None or archived is not None):
                raise WorkspaceError("The default workspace cannot be renamed or archived.")
            if resources is not None:
                row["resources"] = resources
            if instructions is not None:
                row["instructions"] = instructions
            if name is not None:
                row["display_name"] = name.strip()
            if archived is not None:
                row["archived"] = archived
            conn.execute(
                "UPDATE workspaces SET payload = ? WHERE id = ?",
                (json.dumps(row, ensure_ascii=False), workspace_id),
            )
        _invalidate_single_workspace_cache(self._catalog_file())
        return next(row for row in self.list_workspaces() if row["workspace_id"] == workspace_id)

    def delete_workspace(
        self,
        workspace_id: str,
        *,
        delete_files: bool = False,
    ) -> dict[str, Any]:
        """Permanently remove a custom workspace registration from the catalog.

        Built-in workspaces (`system` and `general`) cannot be deleted. When
        `delete_files=True`, only folders managed directly under `_managed_root()`
        (`follows_root=True`) are removed from disk; external user-chosen folders
        are never deleted.
        """
        self.assert_available()
        files_deleted = False
        with self._catalog_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            record = conn.execute(
                "SELECT payload FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
            row = json.loads(record[0]) if record else None
            if not row or row.get("owner_id") != _owner_id():
                raise WorkspaceError("Workspace not found.")
            if row.get("kind") != "workspace":
                raise WorkspaceError("Built-in workspaces cannot be deleted.")
            current = self.current_binding()
            if current.locked and current.workspace_id == workspace_id:
                raise WorkspaceError("This deployment locks the workspace at startup.")
            if delete_files and row.get("follows_root") and row.get("path"):
                try:
                    managed_root = self._managed_root().resolve()
                    # Check the stored path BEFORE resolving: resolving a junction
                    # first can turn this into another workspace's valid sibling.
                    target = Path(str(row["path"])).expanduser().absolute()
                    if (
                        target != managed_root / workspace_id
                        or target.resolve() != target
                        or (os.path.lexists(target) and (
                            target.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                            if os.name == "nt" else target.is_symlink()
                        ))
                    ):
                        raise WorkspaceError("The managed workspace folder was redirected. No files were deleted.")
                    if target.exists():
                        from deeptutor.services.storage.sqlite_conn import (
                            close_thread_local_connections,
                        )

                        close_thread_local_connections(path_prefix=target, checkpoint=True)
                        shutil.rmtree(target)
                        files_deleted = True
                except OSError as exc:
                    # Keep registration on failure so the user can retry. Never
                    # silently convert a partial/denied deletion into success.
                    raise WorkspaceError("The workspace folder could not be deleted. Close files in use and retry.") from exc

            # Legacy bindings are automatically imported by list_workspaces().
            # Remove the matching binding as well, without changing other settings.
            if self._settings_file().exists():
                def forget_binding(settings: dict[str, Any]) -> dict[str, Any]:
                    bindings = settings.get("bindings") or []
                    removed = {
                        str(binding.get("id") or "") for binding in bindings
                        if isinstance(binding, dict) and (
                            binding.get("id") == workspace_id
                            or binding.get("path") == row.get("path")
                        )
                    }
                    if not removed:
                        return settings
                    return {
                        **settings,
                        "bindings": [binding for binding in bindings if not isinstance(binding, dict) or str(binding.get("id") or "") not in removed],
                        "active_workspace_id": (
                            "" if settings.get("active_workspace_id") in removed
                            else settings.get("active_workspace_id", "")
                        ),
                    }

                atomic_update(self._settings_file(), forget_binding)
            conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
        _invalidate_single_workspace_cache(self._catalog_file())

        return {
            "workspace_id": workspace_id,
            "deleted": True,
            "files_deleted": files_deleted,
        }

    @staticmethod
    def _validate_instructions(instructions: str) -> str:
        if (
            not isinstance(instructions, str)
            or len(instructions) > MAX_WORKSPACE_INSTRUCTIONS_CHARS
        ):
            raise WorkspaceError(
                f"Workspace instructions must be text of at most {MAX_WORKSPACE_INSTRUCTIONS_CHARS} characters."
            )
        return instructions.strip()

    def workspace_instructions(self, workspace_id: str | None = None) -> str:
        """Read owner-scoped preferences; legacy and private bindings default to empty."""
        if workspace_id is None:
            workspace_id = self.current_binding().workspace_id
        elif not workspace_id:
            workspace_id = self._builtin_id("general")
        row = next((r for r in self._catalog() if r["workspace_id"] == workspace_id), None)
        if row is None or row.get("kind") not in {"workspace", "general"}:
            return ""
        return str(row.get("instructions") or "")

    def validate_chat_binding(
        self, workspace_id: str, *, existing: bool = False
    ) -> WorkspaceBinding:
        binding, _ = self.validated_chat_registration(workspace_id, existing=existing)
        return binding

    def validated_chat_registration(
        self, workspace_id: str, *, existing: bool = False
    ) -> tuple[WorkspaceBinding, dict[str, Any]]:
        self.assert_available()
        row = self._registration(workspace_id)
        if row is None:
            # Imports legacy folder registrations and creates built-ins on a new home.
            self.list_workspaces()
            row = self._registration(workspace_id)
        if not row or row.get("kind") not in {"general", "workspace"} or (row["archived"] and not existing):
            raise WorkspaceError("Workspace not found or archived.")
        binding = self._registered_binding(row)
        self._ensure_ready(binding)
        return binding, row

    def session_binding(self, session_id: str) -> WorkspaceBinding:
        # Unbound sessions share the general workspace; output directories are
        # still separated by capability, session and turn.
        self.assert_available()
        return self.general_binding()

    def assert_available(self) -> None:
        rows = self._read_catalog("SELECT value FROM metadata WHERE key = 'migration'")
        if not rows:
            return
        raw = rows[0][0]
        # Compare deletes against the original raw bytes; never reserialize
        # the marker, which would unlock rows rewritten by another migration.
        try:
            migration = json.loads(raw)
        except ValueError:
            migration = None
        blocked = "Workspace storage is being migrated. Try again when migration finishes."
        pid = migration.get("pid") if isinstance(migration, dict) else None
        if type(pid) is not int or pid <= 0 or migration.get("host") != socket.gethostname():
            raise WorkspaceError(blocked)
        # Probe outside the DB transaction; probe failures stay unknown.
        try:
            state = probe_process_liveness(pid)
        except Exception:
            state = "unknown"
        if state != "dead":
            raise WorkspaceError(blocked)
        # Copies never replace source data and the catalog commit is atomic,
        # so an interrupted process can be safely unlocked — but only when
        # this exact marker is still the one stored.
        with self._catalog_connection() as conn:
            cursor = conn.execute(
                "DELETE FROM metadata WHERE key = 'migration' AND value = ?",
                (raw,),
            )
        if cursor.rowcount != 1:
            raise WorkspaceError(blocked)

    @contextmanager
    def maintenance(self):
        self.assert_available()
        token = {"id": uuid.uuid4().hex, "pid": os.getpid(), "host": socket.gethostname()}
        with self._catalog_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT value FROM metadata WHERE key = 'migration'").fetchone():
                raise WorkspaceError("Another workspace migration is already running.")
            conn.execute("INSERT INTO metadata VALUES ('migration', ?)", (json.dumps(token),))
        try:
            yield
        finally:
            with self._catalog_connection() as conn:
                conn.execute(
                    "DELETE FROM metadata WHERE key = 'migration' AND value = ?",
                    (json.dumps(token),),
                )

    def migrate_workspace(self, workspace_id: str, destination: str) -> dict[str, Any]:
        from deeptutor.services.workspace.migration import migrate_locations

        row = next((row for row in self._catalog() if row["workspace_id"] == workspace_id), None)
        if row is None or row.get("kind") == "session":
            raise WorkspaceError("Workspace not found.")
        if not destination.strip():
            raise WorkspaceError("A destination folder is required.")
        migrate_locations(self, [(row, Path(destination).expanduser().resolve())])
        return self.describe_catalog()

    def migrate_root(self, destination: str) -> dict[str, Any]:
        from deeptutor.services.workspace.migration import migrate_locations

        if not destination.strip():
            raise WorkspaceError("A root folder is required.")
        target = Path(destination).expanduser().resolve()
        self._assert_allowed_root(target)
        self._ensure_builtin_workspaces()
        moves = [
            (row, target / row["workspace_id"])
            for row in self._catalog()
            if row.get("follows_root") and row.get("kind") != "session"
        ]
        migrate_locations(self, moves, new_root=target)
        return self.describe_catalog()
