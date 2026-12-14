r"""DeepTutor 完整备份 / 恢复 / 校验（T9 / K5）。

三个子命令：

    export   把「学习数据」打成一个 zip（默认写到 <home>/backups/）
    verify   只读校验：解压到临时目录，逐项核对数量与哈希，不改动任何现有数据
    restore  恢复到指定目录（默认先恢复到隔离目录做演练，--apply 才覆盖正式数据）

为什么不是「拷一份 data/」：

* `data/user/runtime/` 有 105 MB，是前端运行副本，可从安装包重建 —— 不备份。
* `data/parse_cache/` 23 MB，解析缓存，可重建 —— 不备份。
* `chat_history.db` 在服务运行时被占用，直接复制可能拿到半写状态 —— 用
  `sqlite3.Connection.backup()` 做一致性快照。
* 备份里的 `kb_config.json` 存的是绝对路径，换机器/换目录后必须改写，否则
  「恢复了但检索不到」——restore 会重写这些路径。

用法示例：

    python tools/dt-backup.py export
    python tools/dt-backup.py export --no-secrets        # 分享给他人用
    python tools/dt-backup.py verify backups/xxx.zip
    python tools/dt-backup.py restore backups/xxx.zip --into %TEMP%\\dt-restore
    python tools/dt-backup.py restore backups/xxx.zip --apply
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import base64
import hmac
import hashlib
import json
import ntpath
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import struct
import sys
import tempfile
import unicodedata
import uuid
import zipfile

from deeptutor.services.backup.document_views import (
    document_views,
    published_documents,
    relink_views,
    structured_blob_names,
)
from deeptutor.services.backup.legacy import open_learning_archive
from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool
from deeptutor.services.storage.store_registry import newer_store_schema, read_database

SCHEMA = 2
DATA_READER = 2
TOOL = "lucern-backup-v2"
PROFILES = ("full", "compact-learning")
READING_INDEX_FILES = {"reading_fts.sqlite3", "doc_fts.sqlite3"}

# 直接整棵拷贝的目录（相对 data/）
INCLUDE_DIRS = [
    "learning_journal",
    "user/sync_blobs",
    "user/marginnote4",
    "user/reading",
    "user/doc_hub",
    "user/memory",
    "user/partners",
    "user/settings",
    "user/workspace",
    "user/workspaces",
    "user/partner_groups",
    "user/archive",
    "user/.runtime/data-migrations",
    "user/.runtime/session_workspaces",
    "user/.runtime/task-board",
    "user/.runtime/workspace_presentations",
    "system/auth",
    "system/grants",
    "users",
    "knowledge_bases",
    "memory",
    "partners",
    "cron",
    "quality-review",
]
# 单独做一致性快照的数据库（相对 data/）
LEARNING_LEDGERS = (
    "user/learning_profile/focus_ledger.sqlite3",
    "user/learning_profile/calc_drill.sqlite3",
)
INCLUDE_DBS = [
    "chat_history.db",
    "user/chat_history.db",
    "user/usage.sqlite3",
    *LEARNING_LEDGERS,
    "user/deterministic_sync.sqlite3",
    "user/.runtime/workspaces.sqlite3",
    "system/web-source-sync.sqlite",
    *[
        "user/" + name
        for name in (
            "question_notebook.db",
            "question_notebook.sqlite3",
            "task_board.sqlite3",
            "chat.db",
            "assessment.db",
            "mastery.sqlite3",
            "library.db",
            "workspaces.sqlite3",
            "vision_ocr_cache.sqlite3",
            "paper_workbench.sqlite3",
            "paper_bilingual_cache.sqlite3",
            "paper_evidence_matrix.sqlite3",
            "beta_funnel_telemetry.sqlite3",
            "_outcomes.sqlite3",
        )
    ],
]
FAMILY_REGISTRY = "system/family_profiles.json"
INCLUDE_FILES = [
    FAMILY_REGISTRY,
    "user/atlas_packs/installed.json",
    "user/auth_users.json",
    "user/auth_secret",
    "user/routing_policy.json",
    "user/.runtime/knowledge-move-aliases.json",
    "user/.runtime/workspace_migration_aliases.json",
    "system/audit/usage.jsonl",
]
PERSISTENT_STATE = {
    "workspaces.sqlite3", "knowledge-move-aliases.json", "workspace_migration_aliases.json", "data-migrations",
    "session_workspaces", "task-board", "workspace_presentations",
}
SESSION_HANDOFF_FILES = {
    "session_handoff.sqlite3" + suffix for suffix in ("", "-wal", "-shm", "-journal")
}
# 明确不备份；其中私有凭据并不可重建，需另行私有备份。
EXCLUDE = [
    {"path": "**/*.lock", "reason": "临时进程锁不参与恢复"},
    {"path": "**/user/settings/webdav_backups/", "reason": "滚动同步副本可含历史凭据"},
    {"path": "**/kek.json, **/*.kek*", "reason": "密钥库信封由本机账户单独管理"},
    {"path": "user/runtime", "reason": "前端运行副本，安装包可重建（105 MB）"},
    {"path": "parse_cache", "reason": "文档解析缓存，可重建（23 MB）"},
    {"path": "user/logs", "reason": "日志"},
    {"path": "electron-profile", "reason": "Edge/Electron 用户数据目录"},
    {"path": "**/user/.runtime/* (except documented persistent state)", "reason": "活跃任务租约等临时协调状态不恢复；工作区注册表、任务板及学习产物另行备份"},
    {"path": "system/audit/* (except usage.jsonl)", "reason": "已知不可重建的usage.jsonl历史已纳入；未来其他审计格式需单独评估"},
    {"path": "system/indexes", "reason": "保留的系统索引目录；本版本未发现写入者，未纳入学习导出"},
    {"path": "system/user-secrets", "reason": "每用户私有凭据库未纳入学习导出，需另行私有备份"},
    {"path": "system/user-mcp", "reason": "每用户MCP连接可能含原始环境变量/认证头，未纳入学习导出，需另行私有备份"},
    {"path": "system/auth/session_handoff.sqlite3 (+ WAL/SHM/journal)", "reason": "短期登录交接票据不能恢复"},
    {"path": "**/user/settings/network-gateway/runtime/", "reason": "网关运行时配置可含凭据，由服务重新生成"},
    {"path": "user/workspaces_archive", "reason": "单工作区合并回滚归档目录"},
    {"path": "user/atlas_packs/packs", "reason": "官方静态课程包体积大且可按需补下，仅备份 installed.json 清单"},
    {"path": "user/atlas_packs/.staging", "reason": "课程包下载临时区，可重建"},
]
# 含密钥或个人凭据的文件：--no-secrets 时替换为脱敏副本
SECRET_FILES = [
    "knowledge_bases/kb_config.json",
    *["user/settings/" + name + ".json" for name in (
        "due_reminders", "webdav_sync", "document_parsing", "llamaindex", "ima",
        "lightrag_server", "integrations", "settings_draft", "model_catalog", "skill_hub_auth",
        "academic_author_profile",
    )],
    "user/settings/auth.json",
    "system/auth/users.json",
    "system/auth/auth_secret",
    "user/auth_users.json",
    "user/auth_secret",
]
# 恢复时需要重写绝对路径的文本文件（相对 data/）
PATH_REWRITE_SUFFIXES = {".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".txt"}
PRESERVE = {
    "user/runtime",
    "parse_cache",
    "user/logs",
    "electron-profile",
    "user/workspaces_archive",
    "user/atlas_packs/packs",
    "user/atlas_packs/.staging",
}
MAX_MEMBERS = 100_000
MAX_TOTAL_BYTES = 64 * 1024**3
MAX_MANIFEST_BYTES = 16 * 1024**2
REDACTED = "***REDACTED***"


class BackupValidationError(ValueError):
    """An archive or destination failed validation before live data was touched."""


def _is_linklike(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & 0x400  # Windows reparse points, including junctions
    )


def _no_links(path: Path) -> Path:
    """Check before resolve(), which would otherwise erase a symlink/junction."""
    absolute = Path(os.path.abspath(path))
    for part in (absolute, *absolute.parents):
        if _is_linklike(part):
            raise BackupValidationError(f"Symbolic link/reparse point is not allowed: {part}")
    return absolute


def _optional_stat(path: Path):
    try:
        return path.stat()
    except FileNotFoundError:
        return None


def _raise_scan_error(error: OSError) -> None:
    raise error


def _tree_files(root: Path):
    """Do not let glob/rglob turn an unreadable directory into an empty one."""
    if _optional_stat(root) is None:
        return
    for directory, dirs, names in os.walk(root, followlinks=False, onerror=_raise_scan_error):
        for name in dirs:
            _no_links(Path(directory) / name)
        for name in names:
            yield _no_links(Path(directory) / name)


def _settings_count(root: Path) -> int:
    settings = root / "user/settings"
    return sum(1 for _ in settings.iterdir()) if _optional_stat(settings) else 0


def _is_sqlite_image(path: Path, relative: str) -> bool:
    with path.open("rb") as handle:
        database = handle.read(16) == b"SQLite format 3\x00"
    if not database and relative in LEARNING_LEDGERS:
        raise BackupValidationError(f"Unreadable learning ledger: {relative}")
    return database


def _family_registry(path: Path) -> dict:
    """Keep identity and display metadata only. Never transfer the active selection."""
    if path.stat().st_size > 2 * 1024 * 1024:
        raise BackupValidationError("Oversized family profile registry.")
    raw = json.loads(path.read_bytes(), object_pairs_hook=_unique_object)
    if (not isinstance(raw, dict) or type(raw.get("schema_version", 1)) is not int
            or raw.get("schema_version", 1) != 1
            or not isinstance(raw.get("profiles"), list)):
        raise BackupValidationError("Invalid family profile registry.")
    seen = set()
    profiles = []
    for entry in raw["profiles"]:
        pid = entry.get("id") if isinstance(entry, dict) else None
        if (not isinstance(pid, str) or not re.fullmatch(r"local-admin|fp_[a-z0-9]{8,24}", pid)
                or pid in seen):
            raise BackupValidationError("Invalid or duplicate family profile ID.")
        seen.add(pid)
        profile = {"id": pid, "is_default": pid == "local-admin"}
        for key in ("name", "grade_band", "avatar_color", "created_at"):
            if key in entry:
                if not isinstance(entry[key], str):
                    raise BackupValidationError("Invalid family profile metadata.")
                profile[key] = entry[key]
        profiles.append(profile)
    return {"schema_version": 1, "active_profile_id": "local-admin", "profiles": profiles}


def _write_family_registry(source: Path, destination: Path) -> None:
    data = json.dumps(_family_registry(source), ensure_ascii=False, indent=2) + "\n"
    destination.write_bytes(data.encode("utf-8"))


def _coverage(image: Path, source_root: Path, *, exporting: bool) -> dict:
    """Inspect only the captured settings. Never follow a custom attachment path."""
    registry = image / FAMILY_REGISTRY
    ids = set()
    result = {}
    if _optional_stat(registry):
        ids = {p["id"] for p in _family_registry(registry)["profiles"]}
        result["family_profiles_sha256"] = sha256(registry)
    users = image / "users"
    accounts = [image]
    if _optional_stat(users):
        accounts.extend(p for p in users.iterdir() if p.is_dir())
    result["unclaimed_family_profiles"] = sorted(
        account.name for account in accounts[1:]
        if account.name.startswith("fp_") and account.name not in ids
    )
    overrides = [os.environ.get("CHAT_ATTACHMENT_DIR")] if exporting else []
    for account in accounts:
        settings = account / "user/settings/system.json"
        if _optional_stat(settings):
            try:
                data = json.loads(settings.read_bytes())
            except (ValueError, UnicodeError):
                continue
            if isinstance(data, dict):
                overrides.append(data.get("chat_attachment_dir"))
    for raw in overrides:
        if not isinstance(raw, str) or not raw.strip():
            continue
        path = Path(raw.strip())
        if not path.is_absolute() or not Path(os.path.abspath(path)).is_relative_to(source_root):
            result["external_attachments"] = {"included": False, "reason": "outside_data_root"}
            break
    return result


def _missing_atlas_packs(
    image: Path, *, live_root: Path | None = None
) -> list[dict[str, str]]:
    """Return installed-manifest curriculum packs missing from disk after restore."""
    index_path = image / "user" / "atlas_packs" / "installed.json"
    if not _optional_stat(index_path):
        return []
    try:
        raw = json.loads(index_path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return []
    if not isinstance(raw, dict):
        return []
    packs_map = raw.get("packs") if isinstance(raw.get("packs"), dict) else raw
    if not isinstance(packs_map, dict):
        return []
    check_root = live_root if live_root is not None else image
    packs_dir = check_root / "user" / "atlas_packs" / "packs"
    missing: list[dict[str, str]] = []
    for sid, rec in sorted(packs_map.items()):
        if not isinstance(rec, dict) or not re.fullmatch(r"[a-z0-9_]{2,32}", str(sid)):
            continue
        ver = str(rec.get("version") or "").strip()
        if ver and not re.fullmatch(r"[0-9A-Za-z._+-]{1,40}", ver):
            ver = ""
        sha = str(rec.get("sha256") or "").strip()
        expected_dir = packs_dir / str(sid) / ver if ver else packs_dir / str(sid)
        if not _optional_stat(expected_dir) or not expected_dir.is_dir():
            missing.append(
                {
                    "subject_id": str(sid),
                    "version": ver,
                    "sha256": sha,
                }
            )
    return missing


def _restore_coverage(
    image: Path, manifest: dict, *, live_root: Path | None = None
) -> dict:
    result = _coverage(image, Path(manifest["app"]["data_root"]), exporting=False)
    if manifest.get("external_attachments"):
        result["external_attachments"] = {"included": False, "reason": "outside_data_root"}
    missing_packs = _missing_atlas_packs(image, live_root=live_root)
    if missing_packs:
        result["missing_atlas_packs"] = missing_packs
    return result


def _report_coverage(summary: dict) -> None:
    if summary.get("external_attachments"):
        print("external_attachments: not included. Back up the external attachment root separately.")
    if summary.get("unclaimed_family_profiles"):
        print("unclaimed_family_profiles: " + ", ".join(summary["unclaimed_family_profiles"]))
    if summary.get("missing_atlas_packs"):
        ids = ", ".join(
            f"{item['subject_id']}@{item['version']}" if item.get("version") else item["subject_id"]
            for item in summary["missing_atlas_packs"]
        )
        print(f"missing_atlas_packs: {ids}")


def _safe_tree(root: Path) -> None:
    _no_links(root)
    if _optional_stat(root) is None:
        return
    if not root.is_dir():
        raise BackupValidationError(f"Expected a directory: {root}")
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=_raise_scan_error):
        for name in dirs + files:
            _no_links(Path(directory) / name)


def _member_name(name: str, *, directory: bool = False) -> str:
    """Portable ZIP names, with Windows aliases rejected on every platform."""
    if not isinstance(name, str) or not name or "\\" in name or ntpath.splitdrive(name)[0]:
        raise BackupValidationError(f"Unsafe archive path: {name!r}")
    value = name[:-1] if directory and name.endswith("/") else name
    parts = value.split("/")
    for part in parts:
        if (
            part in {"", ".", ".."}
            or part.endswith((".", " "))
            or any(ord(c) < 32 or c in '<>:"|?*' for c in part)
            or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", part, re.I)
        ):
            raise BackupValidationError(f"Unsafe archive path: {name!r}")
    return value


def _path_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def home_root(arg: str | None) -> Path:
    if arg:
        return _no_links(Path(arg)).resolve()
    env = os.environ.get("DEEPTUTOR_HOME")
    if env:
        return _no_links(Path(env)).resolve()
    return _no_links(Path.cwd()).resolve()


def data_root(home: Path) -> Path:
    return home / "data"


def app_version(home: Path) -> str:
    try:
        import importlib.metadata as md

        return md.version("deeptutor")
    except Exception:
        return "unknown"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sqlite_counts(path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not path.exists():
        return counts
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
        try:
            names = [
                r[0]
                for r in con.execute(
                    "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
                )
            ]
            for name in names:
                try:
                    counts[name] = con.execute(f'select count(*) from "{name}"').fetchone()[0]
                except sqlite3.Error:
                    continue
        finally:
            con.close()
    except sqlite3.Error:
        counts["__error__"] = -1
    return counts


def snapshot_sqlite(src: Path, dst: Path, *, progress=None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_con = sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    dst_con = sqlite3.connect(dst)
    try:
        src_con.backup(dst_con, pages=256, progress=progress, sleep=0.02)
        # SQLite backup inherits a WAL source's journal mode. Make the private
        # snapshot standalone before any read-only count/check connection can
        # create another WAL/SHM pair alongside it. The live source is untouched.
        if dst_con.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise BackupValidationError("Cannot make SQLite snapshot standalone.")
    finally:
        dst_con.close()
        src_con.close()


_URL_USERINFO_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/@\s]+@)")


def _secret_key(key: str) -> bool:
    key = re.sub(r"[^a-z0-9]", "", key.casefold())
    return key in {
        "password",
        "passwd",
        "token",
        "tokens",
        "secret",
        "secrets",
        "credentials",
        "protected",
        "extraheaders",
        "authorization",
        "proxyauthorization",
        "cookie",
        "cookies",
        "connectionstring",
        "webhook",
        "webhooks",
        "webhookurl",
        "webhookurls",
        "sendkey",
        "barkkey",
        "pushkey",
    } or key.endswith(
        (
            "apikey",
            "apikeys",
            "apitoken",
            "apitokens",
            "apisecret",
            "password",
            "passwordhash",
            "clientsecret",
            "secretkey",
            "privatekey",
            "accesstoken",
            "refreshtoken",
            "idtoken",
            "token",
            "secret",
            "accesskey",
            "webhook",
            "webhookurl",
            "sendkey",
        )
    )


_BOUND_PREFIXES = ("lucern-vault:v", "lucern-dpapi:v", "enc:dpapi:v", "enc:local:v")
_DPAPI_PREFIXES = ("lucern-dpapi:v1:", "enc:dpapi:v1:")
_VAULT_KID = re.compile(r"^lucern-vault:v1:([0-9a-f]{8}):")
_WEBHOOK_VALUE = re.compile(
    r"\bhttps?://(?:api\.day\.app/[^/?#]+|sctapi\.ftqq\.com/[^/?#]+|"
    r"(?:discord(?:app)?\.com/api/webhooks|hooks\.slack\.com/services)/[^\s]+)", re.I
)


def _field_pointer(relative: str, parts: tuple) -> str:
    if not parts:
        return relative
    return relative + "#" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def _redact_tree(node, *, sensitive=False, auth_context=False, fields=None, relative="", loc=()):
    def child(value, key, private):
        return _redact_tree(value, sensitive=private, auth_context=auth_context,
                            fields=fields, relative=relative, loc=(*loc, key))

    if isinstance(node, dict):
        return {key: child(value, key, sensitive or _secret_key(str(key))
                           or (auth_context and str(key).casefold() == "hash"))
                for key, value in node.items()}
    if isinstance(node, list):
        return [child(value, idx, sensitive) for idx, value in enumerate(node)]
    cleaned = node
    if sensitive and isinstance(node, (str, int, float)) and not isinstance(node, bool) and node:
        cleaned = REDACTED
    elif isinstance(node, str):
        if node.startswith(_BOUND_PREFIXES) or _WEBHOOK_VALUE.search(node):
            cleaned = REDACTED
        elif "://" in node and "@" in node:
            cleaned = _URL_USERINFO_RE.sub(rf"\1{REDACTED}@", node)
    if fields is not None and (cleaned != node or node == REDACTED):
        fields.add(_field_pointer(relative, loc))
    return cleaned


def _is_binary_vector_store(path: Path, relative: str) -> bool:
    """Recognize generated FAISS indexes saved with LlamaIndex's .json suffix."""
    parts = [p.casefold() for p in Path(relative).parts]
    if path.name not in {"default__vector_store.json", "image__vector_store.json"}:
        return False
    if "knowledge_bases" not in parts or not any(re.fullmatch(r"version-\d+", p) for p in parts[:-1]):
        return False
    file_size = path.stat().st_size
    with path.open("rb") as handle:
        header = handle.read(16)
    magic = header[:4]
    if magic not in {b"IxFI", b"IxF2", b"IHNf"}:
        return False
    if len(header) < 16 or file_size < 45:
        raise BackupValidationError(f"Cannot validate binary vector index: {relative}")
    try:
        _, dim, ntotal = struct.unpack("<4siq", header)
    except struct.error as exc:
        raise BackupValidationError(f"Cannot validate binary vector index: {relative}") from exc
    if not (0 < dim <= 65536) or ntotal < 0:
        raise BackupValidationError(f"Cannot validate binary vector index: {relative}")
    if magic in {b"IxFI", b"IxF2"} and file_size < 45 + ntotal * dim * 4:
        raise BackupValidationError(f"Cannot validate binary vector index: {relative}")
    return True


def _redact_all_pii_leaves(node, *, fields=None, relative="", loc=()):
    """Replace every non-empty string leaf (including list elements) with REDACTED."""
    if isinstance(node, dict):
        return {
            key: _redact_all_pii_leaves(
                value, fields=fields, relative=relative, loc=(*loc, key)
            )
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [
            _redact_all_pii_leaves(
                value, fields=fields, relative=relative, loc=(*loc, idx)
            )
            for idx, value in enumerate(node)
        ]
    if isinstance(node, str) and node:
        if fields is not None and node != REDACTED:
            fields.add(_field_pointer(relative, loc))
        return REDACTED
    return node


def _redacted_payload(path: Path, relative: str, *, source_name: str | None = None, fields=None) -> bytes | None:
    """Scan structured settings for every account, not three hard-coded files.

    A no-secrets archive is a redacted learning-data export, not a guarantee
    that arbitrary prose/PDFs never quote a credential. Invalid configuration
    fails closed instead of quietly falling back to copying its raw bytes.
    """
    # The IR stores independently seekable Zstandard frames, including their native geometry.
    if re.search(r"(?:^|/)doc_hub/docs/[0-9a-f]{16}/rev-[0-9]+/blocks\.jsonl\.zst$", relative):
        with path.open("rb") as stream:
            if stream.read(4) != b"\x28\xb5\x2f\xfd":
                raise BackupValidationError(f"Invalid compressed document frames: {relative}")
        return None
    # User settings retain .json.bak-* files; those contain real credentials too.
    extension = re.search(
        r"\.(jsonl|ndjson|json|ya?ml)(?:[.~_-].*)?$", source_name or path.name, re.I
    )
    suffix = "." + extension[1].casefold() if extension else path.suffix.casefold()
    configuration = any(p.casefold() in {"settings", "auth", "credentials", "private"}
                        for p in Path(relative).parts[:-1])
    parts = [p.casefold() for p in Path(relative).parts]
    identity_store = ("auth" in parts[:-1] and path.name.casefold().startswith("users.json")) or path.name.casefold().startswith("auth_users.json")
    auth_context = "auth" in parts[:-1] or path.name.casefold().startswith("auth.") or identity_store
    author_profile_store = bool(
        re.fullmatch(r"academic_author_profile\.json(?:[.~_-].*)?", (source_name or path.name), re.I)
    )
    text = None
    if not configuration and _is_binary_vector_store(path, relative):
        return None
    if suffix not in {".json", ".jsonl", ".ndjson", ".yaml", ".yml"}:
        if configuration:
            raise BackupValidationError(f"Cannot safely redact unsupported configuration: {relative}")
        return None
    try:
        text = path.read_text(encoding="utf-8-sig")
        if suffix in {".jsonl", ".ndjson"}:
            lines = []
            changed = False
            for number, line in enumerate(text.splitlines()):
                if not line.strip():
                    lines.append(line)
                    continue
                data = json.loads(line)
                cleaned = _redact_tree(data, auth_context=auth_context, fields=fields, relative=relative, loc=(number,))
                changed = changed or cleaned != data
                lines.append(json.dumps(cleaned, ensure_ascii=False) if cleaned != data else line)
            return ("\n".join(lines) + "\n").encode("utf-8") if changed else None
        if suffix == ".json":
            if text.startswith(_BOUND_PREFIXES):
                if fields is not None:
                    fields.add(relative)
                return b"{}\n"
            data = json.loads(text)
            cleaned = _redact_tree(data, auth_context=auth_context, fields=fields, relative=relative)
            if author_profile_store and isinstance(cleaned, (dict, list)):
                cleaned = _redact_all_pii_leaves(cleaned, fields=fields, relative=relative)
            if identity_store and isinstance(cleaned, dict):
                # Legacy stores map username directly to a password hash.
                if fields is not None:
                    fields.update(_field_pointer(relative, (key,)) for key, value in cleaned.items()
                                  if isinstance(value, str) and value)
                cleaned = {key: REDACTED if isinstance(value, str) and value else value
                           for key, value in cleaned.items()}
            return (json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n").encode("utf-8") if cleaned != data else None
        try:
            import yaml
        except ImportError as exc:
            raise BackupValidationError("YAML redaction requires PyYAML; export was not created.") from exc
        data = yaml.safe_load(text)
        cleaned = _redact_tree(data, auth_context=auth_context, fields=fields, relative=relative)
        return yaml.safe_dump(cleaned, allow_unicode=True, sort_keys=False).encode("utf-8") if cleaned != data else None
    except (ValueError, UnicodeError) as exc:
        raise BackupValidationError(f"Cannot parse structured file for redaction: {relative}") from exc


def redact(path: Path) -> str:
    payload = _redacted_payload(path, f"settings/{path.name}")
    return (payload if payload is not None else path.read_bytes()).decode("utf-8-sig")


def kb_counts(root: Path) -> dict[str, int]:
    # root 是 data/，知识库配置在 data/knowledge_bases/kb_config.json
    cfg = root / "knowledge_bases" / "kb_config.json"
    if not cfg.exists():
        return {}
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, int] = {}
    for name, meta in (data.get("knowledge_bases") or {}).items():
        documents = published_documents(root, name)
        if documents is not None:
            out[name] = len(documents)
            continue
        versions = meta.get("index_versions") or []
        ready = [v for v in versions if v.get("ready", True)]
        out[name] = ready[-1].get("doc_count", 0) if ready else 0
    return out


def _skip_private_artifact(name: str) -> bool:
    name = name.casefold()
    return (name.endswith(".lock") or name == "kek.json" or ".kek" in name
            or name.startswith(("kek.json.", "kek.json-", "kek.json~")))


def iter_files(base: Path, rel: str, check_deadline=None):
    target = base / rel
    _no_links(target)
    info = _optional_stat(target)
    if info is None:
        return
    if stat.S_ISREG(info.st_mode):
        yield target
        return
    if not stat.S_ISDIR(info.st_mode):
        raise BackupValidationError(f"Invalid backup root: {target}")
    for directory, dirs, files in os.walk(target, followlinks=False, onerror=_raise_scan_error):
        if check_deadline:
            check_deadline()
        # Skip generated gateways before traversing their private runtime files.
        parts = Path(directory).relative_to(base).as_posix().casefold().split("/")
        if parts[-3:] == ["user", "settings", "network-gateway"]:
            dirs[:] = [name for name in dirs if name.casefold() != "runtime"]
        if parts[-2:] == ["system", "auth"]:
            files = [name for name in files if name.casefold() not in SESSION_HANDOFF_FILES]
        if parts[-2:] == ["user", "settings"]:
            dirs[:] = [name for name in dirs if name.casefold() != "webdav_backups"]
        files = [name for name in files if not _skip_private_artifact(name)]
        dirs.sort()
        for name in dirs:
            _no_links(Path(directory) / name)
        for name in sorted(files):
            p = _no_links(Path(directory) / name)
            if not stat.S_ISREG(p.stat().st_mode):
                raise BackupValidationError(f"Unexpected backup file: {p}")
            yield p


def _persistent_file(relative: str) -> bool:
    parts = relative.casefold().split("/")
    if _skip_private_artifact(parts[-1]):
        return False
    if any(parts[i:i+3] == ["user", "settings", "webdav_backups"] for i in range(len(parts)-2)):
        return False
    if any(
        part
        in {
            "embedding-cache",
            "parse_cache",
            "electron-profile",
            "model_cache",
            "audio_brief_cache",
            ".episode-jobs",
        }
        for part in parts
    ):
        return False
    if any(
        parts[i : i + 3] in (["user", "atlas_packs", "packs"], ["user", "atlas_packs", ".staging"])
        for i in range(len(parts) - 2)
    ):
        return False
    if parts[-3:] == ["user", "atlas_packs", "catalog_cache.json"]:
        return False
    if any(
        parts[i : i + 2]
        in (
            ["user", "runtime"],
            ["user", "logs"],
            ["system", "user-secrets"],
            ["system", "user-mcp"],
        )
        for i in range(len(parts) - 1)
    ):
        return False
    if parts[-1] in SESSION_HANDOFF_FILES:
        return False
    if parts[-1].split("-")[0] in READING_INDEX_FILES:
        return False
    for index in range(len(parts) - 2):
        if parts[index:index + 2] == ["user", ".runtime"]:
            return parts[index + 2] in PERSISTENT_STATE
    return True


def _workspace_catalog(path: Path) -> bool:
    return [part.casefold() for part in path.parts[-3:]] == ["user", ".runtime", "workspaces.sqlite3"]


def _transform_catalog(path: Path, *, transform=None, no_secrets: bool = False, source_root: Path | None = None,
                       restored_root: Path | None = None, final_root: Path | None = None) -> bool:
    """Transform the known catalog JSON columns only, inside a private copy.

    Workspaces are discovered through this database, not a directory scan.
    Restoring its old absolute paths would reconnect to the original home.
    Unknown external registrations fail export rather than being silently
    advertised as fully backed up. No external workspace is followed/copied.
    """
    con = sqlite3.connect(path)
    changed = False
    directories = set()

    def check_root(value: str, boundary: Path) -> Path:
        candidate = Path(value)
        if not candidate.is_absolute() or not candidate.resolve().is_relative_to(boundary.resolve()):
            raise BackupValidationError("A registered workspace is outside data/; back up external workspaces separately before exporting.")
        relative = candidate.resolve().relative_to(boundary.resolve())
        if not any(relative.is_relative_to(Path(branch)) for branch in INCLUDE_DIRS):
            raise BackupValidationError("A registered workspace is outside the included learning directories.")
        _member_name("data/" + relative.as_posix())
        if source_root is not None:
            _no_links(candidate)
            if not candidate.is_dir():
                raise BackupValidationError("A registered workspace directory is missing; its backup would be incomplete.")
        if restored_root is not None:
            directories.add(restored_root / relative)
        return relative

    def rewrite(node):
        if isinstance(node, dict):
            return {key: rewrite(value) for key, value in node.items()}
        if isinstance(node, list):
            return [rewrite(value) for value in node]
        return transform(node) if transform is not None and isinstance(node, str) else node

    try:
        con.execute("PRAGMA trusted_schema=OFF")
        if no_secrets:
            con.execute("PRAGMA secure_delete=ON")
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if "workspaces" not in tables:
            raise BackupValidationError("Workspace catalog has no workspaces table.")
        for identity, payload in con.execute('SELECT id, payload FROM workspaces').fetchall():
            record = json.loads(payload)
            if not isinstance(record, dict) or not isinstance(record.get("path"), str):
                raise BackupValidationError("Invalid workspace registration in catalog.")
            if source_root is not None:
                check_root(record["path"], source_root)
            updated = rewrite(_redact_tree(record) if no_secrets else record)
            if final_root is not None:
                check_root(updated["path"], final_root)
            if updated != record:
                con.execute('UPDATE workspaces SET payload=? WHERE id=?', (json.dumps(updated, ensure_ascii=False), identity))
                changed = True
        if "metadata" in tables:
            for key, value in con.execute('SELECT key, value FROM metadata').fetchall():
                decoded = json.loads(value)
                if key == "migration" and decoded:
                    raise BackupValidationError("Workspace migration marker is present; finish or recover the migration before backup/restore.")
                if key == "root" and source_root is not None:
                    if not isinstance(decoded, str):
                        raise BackupValidationError("Workspace catalog root must be a path string.")
                    check_root(decoded, source_root)
                updated = rewrite(_redact_tree({key: decoded})[key] if no_secrets else decoded)
                if key == "root" and final_root is not None:
                    if not isinstance(updated, str):
                        raise BackupValidationError("Workspace catalog root must be a path string.")
                    check_root(updated, final_root)
                if updated != decoded:
                    con.execute('UPDATE metadata SET value=? WHERE key=?', (json.dumps(updated, ensure_ascii=False), key))
                    changed = True
        con.commit()
        if no_secrets and changed:
            # Do not leave the original credentials in old SQLite pages.
            con.execute("VACUUM")
        # Empty registered workspaces have no ZIP files. Recreate their roots
        # from the validated catalog inside the private stage, never at final_root.
        for directory in directories:
            _no_links(directory)
            if directory.exists() and not directory.is_dir():
                raise BackupValidationError("Workspace root collides with an archived file.")
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)
        return changed
    except (sqlite3.Error, ValueError) as exc:
        raise BackupValidationError(f"Invalid workspace catalog: {path.name}: {exc}") from exc
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #
def learning_counts(root: Path) -> dict[str, int]:
    """把「学习数据」按用户能理解的种类清点一遍，写进 manifest 并用于恢复核对。

    这几类是本项目里真实存在的：
      对话 / 消息（chat_history.db）、练习与复习状态（practice_review_*）、
      笔记本条目（notebook_entries）、教材与阅读（user/workspace/reading 下的材料）、
      知识库（kb_config + version 目录）、设置（user/settings）。
    """
    counts: dict[str, int] = {}

    db = root / "user/chat_history.db"
    if db.exists():
        try:
            con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                for table, key in (
                    ("sessions", "sessions"),
                    ("messages", "messages"),
                    ("turns", "turns"),
                    ("notebook_entries", "notebook_entries"),
                    ("practice_review_state", "review_items"),
                    ("reading_quiz_pending", "reading_quiz_pending"),
                ):
                    try:
                        counts[key] = con.execute(f'select count(*) from "{table}"').fetchone()[0]
                    except sqlite3.Error:
                        counts[key] = 0
            finally:
                con.close()
        except sqlite3.Error:
            pass

    reading = root / "user/workspace/reading"
    if reading.exists():
        counts["reading_materials"] = sum(
            1 for p in _tree_files(reading) if p.is_file() and p.suffix.lower() in {".pdf", ".epub", ".md", ".txt"}
        )
    notes = root / "user/workspace/notebook"
    counts["notebook_files"] = sum(1 for p in _tree_files(notes) if p.suffix == ".md")

    kbs = kb_counts(root)
    counts["knowledge_bases"] = len(kbs)
    counts["settings_files"] = _settings_count(root)
    return counts


def _requires_index_backup(path: Path) -> bool:
    # Non-reconstructable annotation sources must survive until they gain a canonical rebuilder.
    if path.name.casefold() not in READING_INDEX_FILES:
        return False
    with path.open("rb") as stream:
        if stream.read(16) != b"SQLite format 3\x00":
            return False
    with read_database(path) as db:
        # Pre-migration indexes can hold independent handwriting only in their FTS table.
        if (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fts_collection_documents'"
            ).fetchone()
            and db.execute("SELECT 1 FROM fts_collection_documents LIMIT 1").fetchone()
        ):
            # The Reading-only rebuilder cannot publish the KB's indexed chunk membership.
            return True
        for table, query in (
            (
                "reading_annotations_meta",
                "SELECT 1 FROM reading_annotations_meta WHERE source_kind IS NOT 'annotation' LIMIT 1",
            ),
            (
                "reading_annotations_fts",
                "SELECT 1 FROM reading_annotations_fts WHERE source_kind IS NOT 'annotation' LIMIT 1",
            ),
            (
                "annotations_fts",
                "SELECT 1 FROM annotations_fts WHERE source_kind IS NOT 'annotation' LIMIT 1",
            ),
        ):
            fields = {
                row[0] for row in db.execute("SELECT name FROM pragma_table_info(?)", (table,))
            }
            if fields and ("source_kind" not in fields or db.execute(query).fetchone()):
                return True
        return False


def select_payload(root: Path, profile: str, check_deadline=None) -> dict[str, Path]:
    if profile not in PROFILES:
        raise BackupValidationError("Unknown learning backup profile.")
    selected = {
        p.relative_to(root).as_posix(): p
        for rel in INCLUDE_DIRS
        for p in iter_files(root, rel, check_deadline)
        if _persistent_file(p.relative_to(root).as_posix()) or _requires_index_backup(p)
    }
    for rel in (*INCLUDE_DBS, *INCLUDE_FILES):
        path = _no_links(root / rel)
        if (info := _optional_stat(path)) is not None:
            if not stat.S_ISREG(info.st_mode):
                raise BackupValidationError(f"Expected a file: {rel}")
            selected[rel] = path
    if profile == "compact-learning":
        full_only = {
            "ai_artifact_cache.sqlite3",
            "vision_ocr_cache.sqlite3",
            "paper_evidence_matrix.sqlite3",
            "web-source-sync.sqlite",
        }
        for rel in list(selected):
            name = re.sub(r"-(wal|shm|journal)$", "", Path(rel).name.casefold())
            if name in full_only:
                del selected[rel]
    return selected


def freeze_snapshot(root: Path, target: Path, profile: str, check_deadline) -> None:
    """Capture independent bytes under the cross-account writer barrier."""
    selected = select_payload(root, profile, check_deadline)
    for rel, path in sorted(selected.items()):
        check_deadline()
        if path.name.endswith(("-wal", "-shm", "-journal")) and any(
            rel.removesuffix(suffix) in selected
            for suffix in ("-wal", "-shm", "-journal")
            if rel.endswith(suffix)
        ):
            continue
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel == FAMILY_REGISTRY:
            _write_family_registry(path, dst)
            continue
        if _is_sqlite_image(path, rel):
            snapshot_sqlite(path, dst, progress=lambda *_: check_deadline())
            continue
        # Only hash-addressed immutable blobs can be linked. Other files get private snapshot bytes.
        if (
            path.parent.name == "sync_blobs"
            or (path.parent.parent.name == "sync_blobs" and path.parent.name == path.name[:2])
        ) and re.fullmatch(r"[a-f0-9]{64}(?:\.[A-Za-z0-9]+)?", path.name):
            try:
                os.link(path, dst)
                continue
            except OSError:
                pass
        with path.open("rb") as src, dst.open("xb") as out:
            while chunk := src.read(1024 * 1024):
                check_deadline()
                out.write(chunk)
    check_deadline()


def machine_fingerprint() -> str:
    import platform

    identity = platform.node()
    if os.name == "nt":
        import winreg

        from deeptutor.utils.secret_box import current_user_sid

        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
            ) as key:
                identity = winreg.QueryValueEx(key, "MachineGuid")[0]
        except OSError:
            pass
        identity += ":" + current_user_sid()
    return hashlib.sha256(("lucern-backup-v2:" + identity).encode()).hexdigest()


def _record_bound(path, relative, *, dpapi, vault, kids):
    parts = Path(relative).parts
    is_auth_secret = parts[-1].casefold() == "auth_secret"
    config = "settings" in parts or parts[-2:] == ("knowledge_bases", "kb_config.json")
    if not is_auth_secret and not (config and re.search(r"\.json(?:[.~_-].*)?$", path.name, re.I)):
        return
    try:
        text = path.read_text(encoding="utf-8-sig")
        doc = text if is_auth_secret or text.startswith(_BOUND_PREFIXES) else json.loads(text)
    except (ValueError, UnicodeDecodeError):
        return

    def visit(value, loc):
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, (*loc, key))
        elif isinstance(value, list):
            for n, child in enumerate(value):
                visit(child, (*loc, n))
        elif isinstance(value, str) and value.startswith(_BOUND_PREFIXES):
            position = _field_pointer(relative, loc)
            vault.add(position)
            if value.startswith(_DPAPI_PREFIXES):
                dpapi.add(position)
            if match := _VAULT_KID.match(value):
                kids.add(match[1])

    visit(doc, ())


def bound_fields(path: Path, relative: str) -> list[str]:
    """Legacy DPAPI-only field list, preserved for older schema-2 readers."""
    dpapi = set()
    _record_bound(path, relative, dpapi=dpapi, vault=set(), kids=set())
    return sorted(dpapi)


def _current_vault_kid(home: Path):
    # Read only the public identifier. A backup operation must never provision
    # a slot, unlock the vault, change permissions, or depend on a live backend.
    from deeptutor.utils.secret_files import checked_private_path
    from deeptutor.utils.secrets_vault import resolve_vault_path

    try:
        candidate = checked_private_path(resolve_vault_path(home=home))
        info = candidate.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 65536:
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(candidate, flags), "rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                return None
            data = stream.read(65537)
        if len(data) > 65536:
            return None
        kid = json.loads(data).get("kid")
        return kid if isinstance(kid, str) and re.fullmatch(r"[0-9a-f]{8}", kid) else None
    except (OSError, ValueError, AttributeError, RuntimeError):
        return None


def _refill_fields(manifest, home, current_kid):
    bound = set(manifest.get("vault_bound_fields", [])) | set(manifest.get("dpapi_bound_fields", []))
    if manifest.get("options", {}).get("no_secrets") is True:
        # Older schema-2 archives have only a file-level redaction list.
        return sorted(bound | set(manifest.get("redacted_fields", manifest.get("redacted", []))))
    if not bound:
        return []
    kids = manifest.get("source_vault_kids", [])
    if kids and current_kid is None:
        current_kid = _current_vault_kid(home)
    if any(kid != current_kid for kid in kids) or manifest.get("source_machine_fingerprint") != machine_fingerprint():
        return sorted(bound)
    return []


_PRIVATE_STORES = ("user-secrets", "user-mcp")


def _local_private_stores(root: Path) -> list[str]:
    owners = [root]
    accounts = _no_links(root / "users")
    if accounts.is_dir():
        owners.extend(_no_links(p) for p in accounts.iterdir() if p.is_dir())
    return sorted({
        name for name in _PRIVATE_STORES
        if any(_no_links(owner / "system" / name).is_dir() for owner in owners)
    })


def _binding_digest(root: Path, manifest: dict, kid: str) -> bytes:
    # Bind the entire validated file manifest to this installation, vault and
    # account registry. No credentials, KEK, or reusable signing key are exported.
    digest = hashlib.sha256(b"lucern-local-preserve-v1\0")
    digest.update(machine_fingerprint().encode())
    digest.update(kid.encode("ascii"))
    digest.update(str(root.resolve()).encode())
    for name in ("system/auth/users.json", "user/auth_users.json"):
        registry = _no_links(root / name)
        if registry.is_file():
            digest.update(name.encode())
            digest.update(sha256(registry).encode())
    accounts = _no_links(root / "users")
    if accounts.is_dir():
        digest.update(json.dumps(sorted(p.name for p in accounts.iterdir() if p.is_dir())).encode())
    body = {k: v for k, v in manifest.items() if k != "local_binding"}
    digest.update(json.dumps(body, sort_keys=True, separators=(",", ":")).encode())
    return digest.digest()


def _local_binding(root: Path, manifest: dict, kid: str | None, *, verify=False):
    if os.name != "nt" or not kid or not re.fullmatch(r"[0-9a-f]{8}", kid):
        return None
    if any(other != kid for other in manifest.get("source_vault_kids", [])):
        return None
    from deeptutor.utils.secret_box import SecretUnavailable, dpapi

    try:
        digest = _binding_digest(root, manifest, kid)
        if verify:
            encoded = manifest.get("local_binding")
            if not isinstance(encoded, str) or not encoded or len(encoded) > 4096:
                return False
            protected = base64.b64decode(encoded, validate=True)
            return hmac.compare_digest(dpapi(protected, decrypt=True), digest)
        return base64.b64encode(dpapi(digest, decrypt=False)).decode("ascii")
    except (OSError, ValueError, SecretUnavailable):
        return None


def _private_impact(root: Path, manifest: dict, unlocked_kid: str | None) -> dict:
    stores = _local_private_stores(root)
    return {
        "redacted": manifest.get("redacted_fields", manifest.get("redacted", [])),
        "machine_bound": sorted(set(manifest.get("dpapi_bound_fields", [])) |
                                set(manifest.get("vault_bound_fields", []))),
        "excluded": list(_PRIVATE_STORES),
        "local_stores": stores,
        "can_preserve": bool(stores and _local_binding(root, manifest, unlocked_kid, verify=True)),
    }


def cmd_export(args) -> int:
    home = home_root(getattr(args, "home", None))
    root = data_root(home)
    captured_root = _no_links(Path(args.snapshot)) if getattr(args, "snapshot", None) else root
    profile = getattr(args, "profile", "full")
    _no_links(root)
    if not root.is_dir():
        raise BackupValidationError(f"Data directory not found: {root}")
    out_dir = _no_links(Path(args.out) if args.out else home / "backups")
    if out_dir.resolve().is_relative_to(root.resolve()):
        raise BackupValidationError("Backup output must be outside data/.")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    suffix = "-redacted" if args.no_secrets else ""
    zip_path = out_dir / f"DeepTutor-backup-{stamp}{suffix}.zip"
    part_path = out_dir / (zip_path.name + "." + uuid.uuid4().hex + ".part")
    redacted: list[str] = []
    db_counts: dict[str, dict[str, int]] = {}
    db_versions: dict[str, int] = {}
    bound, vault_fields, source_kids, redacted_fields = set(), set(), set(), set()
    manifest_files: list[dict] = []
    try:
        with tempfile.TemporaryDirectory(prefix="dt-backup-") as tmp:
            staged_root = Path(tmp) / "data"
            staged_root.mkdir()
            selected = select_payload(captured_root, profile)
            if args.no_secrets:
                for rel in list(selected):
                    name = Path(rel).name.casefold()
                    if name in {"auth_secret", ".webdav-master.key"} or name.startswith(
                        ("auth_secret.", "auth_secret-", ".webdav-master-")
                    ):
                        # Never replace a signing key with a public placeholder.
                        # Identity.load_or_create_auth_secret generates a new key
                        # after restore when this file is absent.
                        _record_bound(selected[rel], rel, dpapi=bound, vault=vault_fields, kids=source_kids)
                        redacted_fields.add(rel)
                        redacted.append(rel)
                        del selected[rel]
            databases = set()
            for rel, path in selected.items():
                if _is_sqlite_image(path, rel):
                    databases.add(rel)
            for rel, path in sorted(selected.items()):
                if any(_path_key(rel) == _path_key(db + suffix) for db in databases for suffix in ("-wal", "-shm", "-journal")):
                    continue
                _member_name("data/" + rel)
                _no_links(path)
                destination = staged_root / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                if rel == FAMILY_REGISTRY:
                    _write_family_registry(path, destination)
                elif rel in databases:
                    snapshot_sqlite(path, destination)
                    db_counts[rel] = sqlite_counts(destination)
                    with read_database(destination, offline=True) as image:
                        db_versions[rel] = image.execute("PRAGMA user_version").fetchone()[0]
                else:
                    # Hash/count the captured bytes, never a later read of live state.
                    shutil.copyfile(path, destination)
                _record_bound(destination, rel, dpapi=bound, vault=vault_fields, kids=source_kids)
                if _workspace_catalog(destination):
                    if _transform_catalog(destination, no_secrets=args.no_secrets, source_root=root):
                        redacted_fields.add(rel)
                        redacted.append(rel)
                # The local beta event store contains allowlisted milestone data.
                # Only its SQLite snapshot in the canonical settings location is
                # exempt until those events move to the usage database.
                beta_events = (
                    rel in databases
                    and rel.casefold().split("/")[-3:] == ["user", "settings", "beta_funnel_telemetry.sqlite3"]
                    and "beta_funnel_events" in db_counts[rel]
                    and db_counts[rel].keys() <= {"beta_funnel_events", "lucern_store_versions"}
                )
                if args.no_secrets and not beta_events:
                    payload = _redacted_payload(destination, rel, fields=redacted_fields)
                    if payload is not None:
                        destination.write_bytes(payload)
                        redacted.append(rel)
            if args.no_secrets:
                catalogs = {rel: staged_root / rel for rel in databases}
                for rel, filename in structured_blob_names(catalogs).items():
                    blob = staged_root / rel
                    if (
                        blob.is_file()
                        and _redacted_payload(blob, rel, source_name=filename) is not None
                    ):
                        raise BackupValidationError(
                            "A structured source document contains fields requiring redaction. "
                            "Its immutable original can only be included in a private backup."
                        )
            sensitive_files = {rel for rel in selected if rel in SECRET_FILES
                               or any(rel.endswith("/" + store) for store in SECRET_FILES)}
            sensitive_files.update(field.partition("#")[0] for field in vault_fields)
            sensitive_files.update(redacted)
            with zipfile.ZipFile(part_path, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for path in sorted(_tree_files(staged_root)):
                    if not path.is_file():
                        continue
                    rel = path.relative_to(staged_root).as_posix()
                    if any(_path_key(rel) == _path_key(db + suffix) for db in databases for suffix in ("-wal", "-shm", "-journal")):
                        continue
                    manifest_files.append({
                        "path": "data/" + rel, "size": path.stat().st_size,
                        "sha256": sha256(path), "secret": rel in sensitive_files,
                        "redacted": rel in redacted,
                    })
                    archive.write(path, "data/" + rel)
                manifest = {
                    **_coverage(staged_root, root, exporting=True),
                    "schema": SCHEMA,
                    "tool": TOOL,
                    "profile": profile,
                    "min_reader_version": DATA_READER,
                    "source_machine_fingerprint": machine_fingerprint(),
                    "excluded_private_stores": list(_PRIVATE_STORES),
                    "dpapi_bound_fields": sorted(bound),
                    "vault_bound_fields": sorted(vault_fields),
                    "source_vault_kids": sorted(source_kids),
                    "redacted_fields": sorted(redacted_fields),
                    "db_schema_versions": db_versions,
                    "rebuild_fts_on_restore": True,
                    "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "app": {"deeptutor": app_version(home), "python": sys.version.split()[0],
                            "home": str(home), "data_root": str(root)},
                    "options": {"no_secrets": bool(args.no_secrets)}, "excluded": EXCLUDE,
                    "counts": {"databases": db_counts, "knowledge_bases": kb_counts(staged_root),
                               "settings_files": _settings_count(staged_root)},
                    "learning_counts": learning_counts(staged_root),
                    "secrets_included": [] if args.no_secrets else sorted(sensitive_files),
                    "redacted": redacted, "files": manifest_files, "minimum_data_reader": DATA_READER,
                    "total_bytes": sum(item["size"] for item in manifest_files),
                }
                proof = _local_binding(root, manifest, getattr(args, "vault_kid", None))
                if proof:
                    manifest["local_binding"] = proof
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                archive.writestr("README.txt", "DeepTutor learning-data backup\n"
                    "Includes account grants, managed workspaces and their catalog, partner groups, archives, quality reviews, audit usage history and consistent SQLite snapshots.\n"
                    "External workspace registrations are rejected: their content needs a separate explicit backup.\n"
                    "The workspace catalog, migration recovery snapshots, task board, session workspaces and presentations are persistent data; activity leases are excluded.\n"
                    "System user-secrets and user-mcp stores require a separate private backup. This archive is not a complete installation migration.\n"
                    "See manifest.excluded for runtime caches, reserved system indexes and other explicit exclusions.\n"
                    "--no-secrets redacts structured configuration credentials, including all user settings.\n"
                    "User-authored text and documents may still contain personal information.\n"
                    "Redacted exports omit auth_secret; restoring one requires reconfiguring login credentials.\n"
                    "Verify before restoring; restore validates again before touching existing data.\n")
            # Reject accidental format regressions before publishing a ready archive.
            with zipfile.ZipFile(part_path) as archive:
                _validate_archive(archive)
        os.replace(part_path, zip_path)
    except BaseException:
        part_path.unlink(missing_ok=True)
        raise
    print(f"created {zip_path}")
    _report_coverage(manifest)
    print(f"  files: {len(manifest_files)}  raw: {manifest['total_bytes']/1024/1024:.1f} MB  zip: {zip_path.stat().st_size/1024/1024:.1f} MB")
    print(f"  databases: {json.dumps(db_counts, ensure_ascii=False)}")
    if args.no_secrets:
        print(f"  secrets redacted: {len(redacted)} file(s)")
    return 0


# --------------------------------------------------------------------------- #
# verify / restore 共用
# --------------------------------------------------------------------------- #
def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BackupValidationError(f"Duplicate manifest key: {key}")
        result[key] = value
    return result


def _hash_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, output=None) -> str:
    digest = hashlib.sha256()
    length = 0
    with archive.open(info) as source:
        while chunk := source.read(1024 * 1024):
            length += len(chunk)
            if length > info.file_size or length > MAX_TOTAL_BYTES:
                raise BackupValidationError(f"Member exceeds its size limit: {info.filename}")
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
    if length != info.file_size:
        raise BackupValidationError(f"Member size mismatch: {info.filename}")
    return digest.hexdigest()


def _validate_archive(archive: zipfile.ZipFile) -> tuple[dict, dict[str, zipfile.ZipInfo]]:
    """Validate all names, structure, bytes and hashes without extracting a file."""
    infos = archive.infolist()
    if not infos or len(infos) > MAX_MEMBERS:
        raise BackupValidationError("Archive member count is invalid.")
    members, keys, directories = {}, {}, set()
    total = 0
    for info in infos:
        name = _member_name(info.orig_filename, directory=info.is_dir())
        if info.filename != info.orig_filename:
            raise BackupValidationError("Archive member contains a NUL byte.")
        if name not in {"manifest.json", "README.txt"} and name != "data" and not name.startswith("data/"):
            raise BackupValidationError(f"Member is outside data/: {name}")
        kind = stat.S_IFMT(info.external_attr >> 16)
        if kind not in {0, stat.S_IFREG, stat.S_IFDIR} or info.external_attr & 0x400:
            raise BackupValidationError(f"Link/reparse/special member is not allowed: {name}")
        if bool(kind == stat.S_IFDIR) and not info.is_dir():
            raise BackupValidationError(f"Directory/file metadata conflict: {name}")
        if info.flag_bits & 1:
            raise BackupValidationError("Encrypted archives are not supported.")
        key = _path_key(name)
        if key in keys:
            raise BackupValidationError(f"Duplicate/case-colliding archive member: {name}")
        keys[key] = name
        if info.is_dir():
            if name in {"manifest.json", "README.txt"} or info.file_size:
                raise BackupValidationError(f"Invalid directory member: {name}")
            directories.add(name)
        else:
            if name == "data":
                raise BackupValidationError("data/ must be a directory.")
            members[name] = info
        if info.file_size < 0:
            raise BackupValidationError("Negative member size.")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise BackupValidationError("Archive exceeds the uncompressed size limit.")
    file_keys = {_path_key(name) for name in members}
    for name in (*members, *directories):
        parts = _path_key(name).split("/")
        if any("/".join(parts[:i]) in file_keys for i in range(1, len(parts))):
            raise BackupValidationError(f"File/directory conflict: {name}")
    manifest_info = members.get("manifest.json")
    if manifest_info is None or manifest_info.file_size > MAX_MANIFEST_BYTES:
        raise BackupValidationError("Missing or oversized manifest.json.")
    manifest = json.loads(archive.read(manifest_info), object_pairs_hook=_unique_object)
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("schema")) is not int
        or (manifest["schema"], manifest.get("tool")) not in ((1, "dt-backup"), (SCHEMA, TOOL))
    ):
        raise BackupValidationError("Unsupported backup manifest schema/tool.")
    if manifest["schema"] == SCHEMA:
        if (
            manifest.get("profile") not in PROFILES
            or manifest.get("min_reader_version") != DATA_READER
        ):
            raise BackupValidationError("Unsupported backup profile or reader.")
        if "dpapi_bound_fields" not in manifest:
            raise BackupValidationError("Missing credential field list.")
        if not isinstance(manifest.get("db_schema_versions"), dict):
            raise BackupValidationError("Missing database schema versions.")
    if not isinstance(manifest.get("options", {}), dict):
        raise BackupValidationError("Invalid backup options.")
    if type(manifest.get("options", {}).get("no_secrets", False)) is not bool:
        raise BackupValidationError("Invalid no-secrets option.")
    for key in ("dpapi_bound_fields", "vault_bound_fields", "redacted_fields", "redacted"):
        fields = manifest.get(key, [])
        if not isinstance(fields, list) or not all(
            isinstance(field, str) and field and len(field) <= 4096 for field in fields
        ):
            raise BackupValidationError("Invalid credential field list.")
    kids = manifest.get("source_vault_kids", [])
    if not isinstance(kids, list) or not all(
        isinstance(kid, str) and re.fullmatch(r"[0-9a-f]{8}", kid) for kid in kids
    ):
        raise BackupValidationError("Invalid public vault key identifiers.")
    app = manifest.get("app")
    if not isinstance(app, dict):
        raise BackupValidationError("Invalid app metadata.")
    old_root = app.get("data_root")
    if not isinstance(old_root, str) or not (ntpath.isabs(old_root) or old_root.startswith("/")) or len([p for p in re.split(r"[/\\]", old_root) if p]) < 2:
        raise BackupValidationError("Invalid original data_root.")
    entries = manifest.get("files")
    if not isinstance(entries, list) or len(entries) > MAX_MEMBERS:
        raise BackupValidationError("Invalid manifest files.")
    expected, expected_keys = {}, set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise BackupValidationError("Invalid manifest file entry.")
        name = _member_name(entry.get("path"))
        if not name.startswith("data/"):
            raise BackupValidationError(f"Manifest path is outside data/: {name}")
        relative = _path_key(name[5:])
        if (relative == "system/active_profile_ui.json"
                or relative.split("/")[-1] in SESSION_HANDOFF_FILES
                or (relative == FAMILY_REGISTRY and name[5:] != FAMILY_REGISTRY)):
            raise BackupValidationError("Invalid family registry path or transient session state.")
        if (_skip_private_artifact(relative.split("/")[-1]) or
                re.search(r"(?:^|/)system/user-(?:secrets|mcp)(?:/|$)", relative)):
            raise BackupValidationError("Private local state cannot be restored from an archive.")
        if any(relative == _path_key(p) or relative.startswith(_path_key(p) + "/") or _path_key(p).startswith(relative + "/") for p in PRESERVE):
            raise BackupValidationError(f"Archive targets preserved runtime data: {name}")
        key = _path_key(name)
        if key in expected_keys:
            raise BackupValidationError(f"Duplicate manifest path: {name}")
        expected_keys.add(key)
        if type(entry.get("size")) is not int or not 0 <= entry["size"] <= MAX_TOTAL_BYTES or not isinstance(entry.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise BackupValidationError(f"Invalid size/hash metadata: {name}")
        expected[name] = entry
    payloads = {name: info for name, info in members.items() if name.startswith("data/")}
    if set(payloads) != set(expected):
        raise BackupValidationError("Archive members do not match manifest (missing or extra files).")
    if any(name != "data" and not any(p.startswith(name + "/") for p in payloads) for name in directories):
        raise BackupValidationError("Archive contains an undeclared empty directory.")
    if type(manifest.get("total_bytes")) is not int or manifest["total_bytes"] != sum(e["size"] for e in entries):
        raise BackupValidationError("Manifest total_bytes does not match file sizes.")
    counts = manifest.get("counts", {})
    if not isinstance(counts, dict):
        raise BackupValidationError("Invalid counts metadata.")
    for field in ("databases", "knowledge_bases"):
        if not isinstance(counts.get(field, {}), dict):
            raise BackupValidationError(f"Invalid counts.{field}.")
    for relative, tables in counts.get("databases", {}).items():
        name = _member_name("data/" + relative)
        if name not in expected or not isinstance(tables, dict) or any(type(n) is not int or n < 0 for n in tables.values()):
            raise BackupValidationError("Invalid database counts path/value.")
    for name, count in counts.get("knowledge_bases", {}).items():
        if "/" in _member_name(name) or type(count) is not int or count < 0:
            raise BackupValidationError("Invalid knowledge-base counts.")
    learning = manifest.get("learning_counts", {})
    if not isinstance(learning, dict) or any(type(n) is not int or n < 0 for n in learning.values()):
        raise BackupValidationError("Invalid learning counts.")
    for name, info in payloads.items():
        entry = expected[name]
        if info.file_size != entry["size"] or _hash_member(archive, info) != entry["sha256"]:
            raise BackupValidationError(f"Hash/size mismatch: {name}")
    # Also CRC-check optional metadata, with a bounded size.
    if "README.txt" in members:
        if members["README.txt"].file_size > MAX_MANIFEST_BYTES:
            raise BackupValidationError("Oversized README.txt.")
        _hash_member(archive, members["README.txt"])
    return manifest, payloads


def _extract_validated(archive: zipfile.ZipFile, target: Path, manifest: dict, members: dict) -> None:
    target = _no_links(target)
    _safe_tree(target)
    # Preflight every destination before the first mkdir/write.
    for name in members:
        destination = _no_links(target / name)
        if not destination.resolve().is_relative_to(target.resolve()) or destination.exists():
            raise BackupValidationError(f"Destination collision: {name}")
        for parent in destination.parents:
            if parent == target.parent:
                break
            if parent.exists() and not parent.is_dir():
                raise BackupValidationError(f"Destination parent is a file: {name}")
    expected = {entry["path"]: entry for entry in manifest["files"]}
    target.mkdir(parents=True, exist_ok=True)
    for name, info in members.items():
        destination = _no_links(target / name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        _no_links(destination)
        with destination.open("xb") as output:
            digest = _hash_member(archive, info, output)
        if digest != expected[name]["sha256"]:
            raise BackupValidationError(f"Archive changed while extracting: {name}")
    (target / "data").mkdir(exist_ok=True)


def read_manifest(zip_path: Path) -> dict:
    with open_learning_archive(zip_path) as archive:
        manifest, _ = _validate_archive(archive)
        return manifest


def extract(zip_path: Path, target: Path, manifest: dict | None = None) -> None:
    """Safe compatibility entry point: validate all bytes before extraction."""
    with open_learning_archive(zip_path) as archive:
        checked, members = _validate_archive(archive)
        if manifest is not None and manifest != checked:
            raise BackupValidationError("Caller manifest differs from archive manifest.")
        _extract_validated(archive, target, checked, members)


@contextmanager
def _validated_stage(zip_path: Path):
    # Keep one archive handle from validation through extraction. Rehash while
    # copying, so replacing/modifying the ZIP between passes never reaches live data.
    with open_learning_archive(zip_path) as archive:
        manifest, members = _validate_archive(archive)
        with tempfile.TemporaryDirectory(prefix="dt-verified-") as tmp:
            stage = Path(tmp)
            _extract_validated(archive, stage, manifest, members)
            problems = compare_counts(stage / "data", manifest)
            if problems:
                raise BackupValidationError("; ".join(problems[:20]))
            yield stage / "data", manifest


def rewrite_paths(
    restored_data: Path, old_data_root: str, new_data_root: Path, *, immutable=()
) -> list[str]:
    """把备份里的绝对路径改写成新位置，返回改动过的文件列表。"""
    changed: list[str] = []
    old_root = old_data_root.replace("\\", "/")
    old_home = old_root.rsplit("/", 1)[0]
    new_root = str(new_data_root).replace("\\", "/")
    new_home = str(new_data_root.parent).replace("\\", "/")
    replacements = dict((old, new) for old, new in (
        (old_data_root, str(new_data_root)),
        (old_root, new_root),
        (old_root.replace("/", "\\\\"), new_root.replace("/", "\\\\")),
        (old_home, new_home),
        (old_home.replace("/", "\\\\"), new_home.replace("/", "\\\\")),
    ) if old)
    # A single pass avoids rewriting the replacement again when the new path
    # contains the old home. Match complete path components, never old-homework.
    ignore_case = bool(ntpath.splitdrive(old_root)[0])
    lookup = {old.casefold() if ignore_case else old: new for old, new in replacements.items()}
    pattern = re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(
        re.escape(old) for old in sorted(replacements, key=len, reverse=True)
    ) + r")(?=$|[/\\\"'])", re.IGNORECASE if ignore_case else 0)

    def replace_paths(value: str) -> str:
        return pattern.sub(lambda match: lookup[match.group(0).casefold() if ignore_case else match.group(0)], value)

    for path in _tree_files(restored_data):
        if path.relative_to(restored_data).as_posix() == FAMILY_REGISTRY:
            _write_family_registry(path, path)
            changed.append(FAMILY_REGISTRY)
            continue
        if path.relative_to(restored_data).as_posix() in immutable:
            continue
        if path.is_file() and _workspace_catalog(path):
            if _transform_catalog(path, transform=replace_paths,
                                  restored_root=restored_data, final_root=new_data_root):
                changed.append(path.relative_to(restored_data).as_posix())
            continue
        if not path.is_file() or path.suffix.lower() not in PATH_REWRITE_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        original = text
        text = replace_paths(text)
        if text != original:
            path.write_text(text, encoding="utf-8")
            changed.append(path.relative_to(restored_data).as_posix())
    return changed


def compare_counts(restored_data: Path, manifest: dict) -> list[str]:
    problems: list[str] = []
    for rel, expected in (manifest.get("counts", {}).get("databases") or {}).items():
        actual = sqlite_counts(restored_data / rel)
        for table, n in expected.items():
            if actual.get(table, 0) != n:
                problems.append(f"{rel}: table {table} expected {n}, got {actual.get(table, 0)}")
    for kb, expected_docs in (manifest.get("counts", {}).get("knowledge_bases") or {}).items():
        documents = published_documents(restored_data, kb)
        if documents is not None:
            catalog = restored_data / "user/doc_hub/doc_catalog.sqlite3"
            if not catalog.is_file():
                problems.append(f"knowledge base has no native document catalog: {kb}")
                continue
            with read_database(catalog, offline=True) as db:
                mounted = {
                    r[0]
                    for r in db.execute(
                        "SELECT doc_id FROM collection_documents WHERE collection_kind='kb' AND collection_id=?",
                        (kb,),
                    )
                }
            if not documents <= mounted or (expected_docs and len(documents) != expected_docs):
                problems.append(f"native document count or membership differs: {kb}")
            continue
        meta = restored_data / "knowledge_bases" / kb / "metadata.json"
        if not meta.exists():
            problems.append(f"knowledge base missing: {kb}")
            continue
        if expected_docs and not any((restored_data / "knowledge_bases" / kb).glob("version-*")):
            problems.append(f"knowledge base has no index version: {kb}")

    # 学习数据清点（对话、消息、笔记、复习项、教材、设置）逐项比对
    expected_learn = manifest.get("learning_counts") or {}
    if expected_learn:
        actual_learn = learning_counts(restored_data)
        for key, n in expected_learn.items():
            got = actual_learn.get(key, 0)
            if got != n:
                problems.append(f"learning_counts.{key}: expected {n}, got {got}")
    return problems


def cmd_verify(args) -> int:
    try:
        with _validated_stage(Path(args.zip)) as (restored, manifest):
            _check_restore_compatibility(restored, manifest, home_root(getattr(args, "home", None)))
            _report_coverage(_restore_coverage(restored, manifest))
            changed = rewrite_paths(restored, manifest["app"]["data_root"], restored)
            print(f"files checked: {len(manifest['files'])}")
            print(f"paths rewritten (dry run): {len(changed)} file(s)")
        print("VERIFY OK")
        print(f"  manifest: {manifest['tool']} schema {manifest['schema']}, created {manifest.get('created_at', 'unknown')}")
        print(f"  app: {manifest['app'].get('deeptutor', 'unknown')}")
        print(f"  secrets included: {len(manifest.get('secrets_included') or [])}")
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error, zipfile.BadZipFile) as exc:
        print(f"VERIFY FAILED:\n  - {exc}")
        return 1


def _preserved(relative: str, preserve: set[str]) -> bool:
    relative = _path_key(relative)
    return any(relative == _path_key(p) or relative.startswith(_path_key(p) + "/") for p in preserve) or (
        "/" not in relative and relative.casefold().endswith(".log")
    )


def clear_preserving(root: Path, preserve: set[str]) -> list[str]:
    """Recurse through ancestors of preserved subtrees; keep only root logs."""
    root = _no_links(root)
    _safe_tree(root)
    kept = []

    def walk(directory: Path):
        for child in sorted(directory.iterdir()):
            _no_links(child)
            relative = child.relative_to(root).as_posix()
            if _preserved(relative, preserve):
                kept.append(relative)
                continue
            # Resolve and bound every recursive deletion to this exact data root.
            resolved = child.resolve()
            if resolved == root.resolve() or not resolved.is_relative_to(root.resolve()):
                raise BackupValidationError(f"Cleanup escaped its data root: {child}")
            if child.is_dir():
                if any(_path_key(p).startswith(_path_key(relative) + "/") for p in preserve):
                    walk(child)
                    if not any(child.iterdir()):
                        child.rmdir()
                else:
                    shutil.rmtree(child)
            else:
                child.unlink()

    if root.exists():
        walk(root)
    return kept


def _copy_data(source: Path, destination: Path, *, skip_preserved: bool = False) -> None:
    _safe_tree(source)
    _no_links(destination)
    destination.mkdir(parents=True, exist_ok=True)
    if _optional_stat(source) is None and skip_preserved:
        return
    for directory, dirs, files in os.walk(source, followlinks=False, onerror=_raise_scan_error):
        relative_directory = Path(directory).relative_to(source)
        if skip_preserved:
            dirs[:] = [name for name in dirs if not _preserved((relative_directory / name).as_posix(), PRESERVE)]
        for name in dirs + files:
            src = _no_links(Path(directory) / name)
            relative = src.relative_to(source)
            if skip_preserved and _preserved(relative.as_posix(), PRESERVE):
                continue
            dst = _no_links(destination / relative)
            if src.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                _no_links(dst)
                with src.open("rb") as reader, dst.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)


def _restore_target(home: Path, zip_path: Path, into: str | None, apply: bool) -> Path | None:
    if home == Path(home.anchor) or home == Path.home():
        raise BackupValidationError("Unsafe installation home for restore.")
    _no_links(home)
    if apply:
        target = home / "data"
        if zip_path.resolve().is_relative_to(target.resolve()):
            raise BackupValidationError("Backup ZIP must be outside the data being replaced.")
        _safe_tree(target)
        return target
    if not into:
        return None
    target = _no_links(Path(into)).resolve()
    if target == Path(target.anchor) or target == Path.home() or target == Path.cwd():
        raise BackupValidationError("Unsafe isolated restore destination.")
    if target.is_relative_to(home) or home.is_relative_to(target):
        raise BackupValidationError("Isolated destination must not overlap the installation home.")
    if zip_path.resolve().is_relative_to(target):
        raise BackupValidationError("Backup ZIP must be outside the destination.")
    _safe_tree(target)
    if target.exists() and any(target.iterdir()):
        raise BackupValidationError("Isolated restore requires a new or empty destination.")
    return target


def services_running(root: Path) -> list[int]:
    """Check OS runtime lock, live backend PID/create_time, and active Lucern ports (ADR-A2 §4.5)."""
    from deeptutor.runtime.runtime_lock import (
        is_desktop_runtime_locked,
        is_runtime_pid_alive,
        read_runtime_metadata,
    )

    def _probe_lucern_loopback_port(port: int) -> bool:
        """Confirm a listening loopback port in 18801..18810 actually serves Lucern API."""
        import http.client

        conn: http.client.HTTPConnection | None = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.35)
            conn.request("GET", "/health/ready")
            resp = conn.getresponse()
            body = resp.read(2048).decode("utf-8", errors="ignore").lower()
            if resp.status in {200, 503} and ("status" in body and ("ready" in body or "starting" in body or "lucern" in body or "deeptutor" in body)):
                return True
        except OSError:
            return False
        except Exception:
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.35)
            conn.request("GET", "/")
            resp = conn.getresponse()
            body = resp.read(2048).decode("utf-8", errors="ignore").lower()
            return resp.status == 200 and ("lucern" in body or "deeptutor" in body)
        except Exception:
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    detected: set[int] = set()
    meta = read_runtime_metadata(root)
    if is_desktop_runtime_locked(root):
        port = meta.get("backend_port") if isinstance(meta, dict) else None
        detected.add(int(port) if isinstance(port, int) and port > 0 else 18801)
    if is_runtime_pid_alive(meta):
        port = meta.get("backend_port") if isinstance(meta, dict) else None
        detected.add(int(port) if isinstance(port, int) and port > 0 else 18801)

    explicit_ports = {8001, 3782}
    env_file = root / "data" / "ports.env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, _, value = line.partition("=")
                if key.strip() in {"BACKEND_PORT", "FRONTEND_PORT"} and value.strip().isdigit():
                    explicit_ports.add(int(value.strip()))
    import socket

    for port in sorted(explicit_ports):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.25)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                detected.add(port)

    for port in range(18801, 18811):
        if port in detected or port in explicit_ports:
            continue
        if _probe_lucern_loopback_port(port):
            detected.add(port)
    return sorted(detected)


def _check_restore_compatibility(
    staged: Path, manifest: dict, home: Path, *, isolated: bool = False
) -> None:
    minimum = manifest.get("minimum_data_reader", 1)
    if type(minimum) is not int or not 1 <= minimum <= DATA_READER:
        raise BackupValidationError("This backup requires a newer data reader. Use a compatible DeepTutor version.")
    def release(value):
        match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\+[^ ]+)?", str(value))
        return tuple(map(int,match.groups())) if match else None
    source = release(manifest["app"].get("deeptutor"))
    installed = release(app_version(home))
    if source and installed and source > installed:
        raise BackupValidationError("Backup was created by a newer DeepTutor version. Install that version or a compatible upgrade first.")
    databases=set(manifest.get("counts", {}).get("databases", {}))
    for item in manifest.get("files", []):
        rel=item["path"][5:]
        # Older archives need not enumerate all databases in counts. Match
        # export's SQLite header test even for files without a standard suffix.
        if rel in databases:
            continue
        if _is_sqlite_image(staged / rel, rel):
            databases.add(rel)
    for rel in databases:
        path = staged / rel
        with read_database(path, offline=True) as db:
            if manifest.get("schema", 1) == SCHEMA and db.execute("PRAGMA user_version").fetchone()[
                0
            ] != manifest["db_schema_versions"].get(rel):
                raise BackupValidationError(f"Database schema version mismatch: {rel}")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise BackupValidationError(f"SQLite integrity check failed: {rel}")
            if newer := newer_store_schema(db, path):
                message = (
                    f"Unsupported newer store schema: {rel} / {newer['feature']} "
                    f"(found={newer['found_version']}, supported={newer['supported_version']})"
                )
                if not isolated:
                    raise BackupValidationError(message)
                print(f"Isolated preview only. {message}", file=sys.stderr)
            if rel.replace("\\","/").lower().endswith("/workspace/library/library.db"):
                if db.execute("PRAGMA user_version").fetchone()[0] > 1:
                    raise BackupValidationError(f"Unsupported newer file-library schema: {rel}")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mastery_schema_migrations'").fetchone():
                if db.execute("SELECT 1 FROM mastery_schema_migrations WHERE name != ? LIMIT 1",("learning_evidence_projection_v1",)).fetchone():
                    raise BackupValidationError(f"Unsupported newer learning migration: {rel}")


def _check_restored_copy(source: Path, restored: Path, manifest: dict, changed: list[str]) -> dict:
    rewritten={s.replace("\\","/") for s in changed}
    for item in manifest["files"]:
        rel=item["path"][5:]
        expected=sha256(source/rel) if rel in rewritten else item["sha256"]
        if sha256(_no_links(restored/rel)) != expected:
            raise BackupValidationError(f"Restored file content differs: {rel}")
    return {"verified_files":len(manifest["files"]), "verified_databases":len(manifest.get("counts",{}).get("databases",{})),
            "learning_counts":manifest.get("learning_counts",{}),"source_version":manifest["app"].get("deeptutor"),"data_reader":DATA_READER}


def cmd_restore(args) -> int:
    try:
        zip_path = _no_links(Path(args.zip))
        home = home_root(getattr(args, "home", None))
        target = _restore_target(home, zip_path, args.into, args.apply)
        # Full membership, size/hash and structural validation precedes snapshot,
        # confirmation, destination creation and any cleanup of existing data.
        with _validated_stage(zip_path) as (staged_data, manifest):
            if args.apply and manifest.get("legacy_portable"):
                raise BackupValidationError(
                    "Use an isolated restore directory for legacy per-user archives."
                )
            _check_restore_compatibility(staged_data, manifest, home, isolated=not args.apply)
            coverage = _restore_coverage(
                staged_data,
                manifest,
                live_root=data_root(home) if args.apply else None,
            )
            _report_coverage(coverage)
            links = document_views(staged_data, manifest["files"])
            if args.apply:
                impact = _private_impact(data_root(home), manifest, None)
                print("Credential refill summary: "
                      f"{len(impact['redacted'])} redacted, {len(impact['machine_bound'])} machine-bound. "
                      "Private user credentials and MCP stores are excluded and isolated in the local rollback snapshot.")
                if services_running(home):
                    raise BackupValidationError("Services are running; stop DeepTutor before applying a restore.")
                if not args.force and input(f"Replace {target}? Type RESTORE: ").strip() != "RESTORE":
                    print("aborted")
                    return 1
                changed = rewrite_paths(
                    staged_data, manifest["app"]["data_root"], target, immutable=links
                )
                for p in _tree_files(staged_data):
                    if p.is_file() and _preserved(p.relative_to(staged_data).as_posix(), PRESERVE):
                        raise BackupValidationError("Archive conflicts with preserved runtime/log files.")
                _restore_target(home, zip_path, args.into, True)
                rollback = _no_links(home / "backups" / ("pre-restore-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")))
                rollback.parent.mkdir(parents=True, exist_ok=True)
                print(f"snapshot current data -> {rollback}")
                with tempfile.TemporaryDirectory(dir=rollback.parent, prefix=".rollback-") as tmp:
                    ready = Path(tmp) / "data"
                    _copy_data(target, ready, skip_preserved=True)
                    ready.rename(rollback)
                if services_running(home):
                    raise BackupValidationError("Services started during restore preparation; live data was not changed.")
                # Recheck immediately before cleanup; never follow a junction or
                # symlink introduced while validating the archive/snapshot.
                _safe_tree(target)
                try:
                    checkpoint_and_close_sqlite_pool()
                    clear_preserving(target, PRESERVE)
                    _copy_data(staged_data, target)
                    relink_views(target, links)
                    verification = _check_restored_copy(staged_data, target, manifest, changed)
                except BaseException:
                    try:
                        checkpoint_and_close_sqlite_pool()
                        clear_preserving(target, PRESERVE)
                        _copy_data(rollback, target)
                    except BaseException as rollback_error:
                        print(f"ROLLBACK FAILED; recovery snapshot retained at {rollback}: {rollback_error}", file=sys.stderr)
                    raise
                print(f"applied to {target}")
                print(f"restored {len(manifest['files'])} file(s); rewrote paths in {len(changed)} file(s)")
                print(f"rollback snapshot retained at {rollback}")
            else:
                if target is None:
                    target = Path(tempfile.mkdtemp(prefix="dt-restore-"))
                # Revalidate after the potentially long ZIP verification.
                target = _restore_target(home, zip_path, str(target), False)
                restored = target if target.name.casefold() == "data" else target / "data"
                changed = rewrite_paths(
                    staged_data, manifest["app"]["data_root"], restored, immutable=links
                )
                target.parent.mkdir(parents=True, exist_ok=True)
                # Copy to a private sibling first (handles cross-volume temp dirs).
                with tempfile.TemporaryDirectory(prefix=".dt-publish-", dir=target.parent) as tmp:
                    ready = Path(tmp) / "data"
                    _copy_data(staged_data, ready)
                    relink_views(ready, links)
                    verification = _check_restored_copy(staged_data, ready, manifest, changed)
                    _restore_target(home, zip_path, str(target), False)
                    if restored == target:
                        if target.exists():
                            target.rmdir()  # proved empty; never recursively delete --into
                    else:
                        target.mkdir(exist_ok=True)
                    _no_links(restored)
                    os.rename(ready, restored)
                print(f"restored {len(manifest['files'])} file(s); rewrote paths in {len(changed)} file(s)")
                print(f"silent restore OK at {restored}")
            verification.update(coverage)
            print("RESTORE_EVIDENCE " + json.dumps(verification,ensure_ascii=False))
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error, zipfile.BadZipFile) as exc:
        print(f"RESTORE FAILED: {exc}", file=sys.stderr)
        return 1


# --------------------------------------------------------------------------- #
def cmd_prepare_restore(args) -> int:
    home = home_root(getattr(args, "home", None))
    live = _no_links(data_root(home))
    current_kid = getattr(args, "vault_kid", None)
    if current_kid is not None and not re.fullmatch(r"[0-9a-f]{8}", current_kid):
        raise BackupValidationError("Invalid public vault key identifier.")
    stage = _no_links(Path(args.stage)).resolve()
    if stage.parent != live.parent or not re.fullmatch(
        r"data\.restore-stage-[0-9a-f-]{36}", stage.name
    ):
        raise BackupValidationError("Restore needs a fresh sibling of the live data directory.")
    from deeptutor.services.backup.health import CRITICAL_DATABASES

    with open_learning_archive(Path(args.zip)) as archive:
        manifest, members = _validate_archive(archive)
        if manifest.get("legacy_portable"):
            raise BackupValidationError(
                "Legacy per-user archives can be restored into an isolated folder using restore --into."
            )
        refill = _refill_fields(manifest, home, current_kid)
        impact = _private_impact(live, manifest, current_kid if getattr(args, "vault_unlocked", False) else None)
        if shutil.disk_usage(stage.parent).free < (manifest["total_bytes"] * 3 + 1) // 2:
            raise BackupValidationError("Insufficient free space to stage this restore.")
        stage.mkdir()
        try:
            with tempfile.TemporaryDirectory(dir=stage.parent, prefix="lucern-restore-") as tmp:
                _extract_validated(archive, Path(tmp), manifest, members)
                image = Path(tmp) / "data"
                image.mkdir(exist_ok=True)
                errors = compare_counts(image, manifest)
                if errors:
                    raise BackupValidationError("; ".join(errors[:20]))
                _check_restore_compatibility(image, manifest, home)
                coverage = _restore_coverage(image, manifest, live_root=live)
                links = document_views(image, manifest["files"])
                rewrite_paths(image, manifest["app"]["data_root"], live, immutable=links)
                relink_views(image, links)
                if "family_profiles_sha256" in coverage:
                    coverage["family_profiles_sha256"] = sha256(image / FAMILY_REGISTRY)
                for entry in image.iterdir():
                    entry.rename(stage / entry.name)
        except BaseException:
            shutil.rmtree(stage)
            raise
    print(
        json.dumps(
            {
                **coverage,
                "profile": manifest.get("profile", "full"),
                "total_bytes": manifest["total_bytes"],
                "files": len(manifest["files"]),
                "required_databases": [
                    item["path"].removeprefix("data/")
                    for item in manifest["files"]
                    if item["path"].endswith(tuple("/" + name for name in CRITICAL_DATABASES))
                ],
                "rebuild_fts": bool(manifest.get("rebuild_fts_on_restore")),
                "refill_fields": refill,
                "private_impact": impact,
            }
        )
    )
    return 0


def main(*, default_home: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description="DeepTutor learning-data backup / restore")
    ap.add_argument("--home", default=os.environ.get("DEEPTUTOR_HOME") or default_home,
                    help="runtime home (default: DEEPTUTOR_HOME or current directory in packaged installs)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("export", help="create a backup zip")
    e.add_argument("--profile", choices=PROFILES, default="full")
    e.add_argument("--snapshot", help=argparse.SUPPRESS)
    e.add_argument("--out", help="output directory (default: <home>/backups)")
    e.add_argument("--no-secrets", action="store_true", help="redact API keys / password hashes")
    e.add_argument("--vault-kid", help=argparse.SUPPRESS)
    e.set_defaults(func=cmd_export)

    v = sub.add_parser("verify", help="verify a backup zip (read-only)")
    v.add_argument("zip")
    v.set_defaults(func=cmd_verify)

    r = sub.add_parser("restore", help="restore a backup zip")
    r.add_argument("zip")
    r.add_argument("--into", help="restore into this isolated directory (default: temp dir)")
    r.add_argument("--apply", action="store_true", help="overwrite live data (snapshots first)")
    r.add_argument("--force", action="store_true", help="skip the RESTORE confirmation")
    r.set_defaults(func=cmd_restore)

    prep = sub.add_parser("prepare-restore", help="Validate and stage a desktop restore")
    prep.add_argument("zip")
    prep.add_argument("--stage", required=True)
    prep.add_argument("--vault-kid", help="Current public eight-character vault key identifier")
    prep.add_argument("--vault-unlocked", action="store_true", help=argparse.SUPPRESS)
    prep.set_defaults(func=cmd_prepare_restore)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
