"""Lightweight WebDAV Sync (Jianguoyun / Alist / Nextcloud) with Rolling Backups (R76 · Batch 3.2).

Syncs compact gzipped study snapshots (``tarn-sync-v1.json.gz`` containing
practice cards, FSRS review state, and idempotent review logs — strictly zero
API keys, auth tokens, or heavy raw PDFs) so students stay well inside free-tier
WebDAV quotas (e.g. Jianguoyun 1 GB/month) with automatic 5-snapshot pre-sync
local rollback protection.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import gzip
import hashlib
import ipaddress
import json
import logging
import math
import os
import re
from pathlib import Path
import secrets
import socket
import time
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from deeptutor.core.assessment import (
    ASSESSMENT_RESULTS,
    normalize_assessment_source,
)
from deeptutor.services.path_service import get_path_service
from deeptutor.utils.pinned_http import pinned_async_client, routed_public_client
from deeptutor.utils.secret_files import checked_private_path, write_private_text
from deeptutor.utils.secrets_vault import PREFIX, REDACTED, SecretUnavailable, get_vault
from deeptutor.utils.vault_fields import CredentialWrite, credential_file_lock, opaque

logger = logging.getLogger(__name__)

WEBDAV_SCHEMA_VERSION = "lucern.sync.v3"
_LEGACY_SCHEMA = "tarn.webdav_sync.v1"
_SUPPORTED_WEBDAV_SCHEMAS = frozenset({WEBDAV_SCHEMA_VERSION, "lucern.sync.v2", _LEGACY_SCHEMA})
_RFC1918_OR_ULA_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)
SNAPSHOT_FILENAME = "tarn-sync-v1.json.gz"
MAX_ROLLING_BACKUPS = 5
MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024
MAX_EXPORTED_EVENTS = 2000
PBKDF2_ITERATIONS = 120_000
PASSWORD_MASK = "***"

WebDavPreset = Literal["jianguoyun", "alist", "nextcloud", "custom"]

WEBDAV_PRESETS: dict[str, dict[str, str]] = {
    "jianguoyun": {
        "label_zh": "坚果云 (Jianguoyun)",
        "label_en": "Jianguoyun WebDAV",
        "base_url": "https://dav.jianguoyun.com/dav/",
        "remote_folder": "Lucern",
    },
    "alist": {
        "label_zh": "Alist / OpenList",
        "label_en": "Alist / OpenList WebDAV",
        "base_url": "https://your-alist.example.com/dav/",
        "remote_folder": "Lucern",
    },
    "nextcloud": {
        "label_zh": "Nextcloud / OwnCloud",
        "label_en": "Nextcloud WebDAV",
        "base_url": "https://your-nextcloud.example.com/remote.php/dav/files/USER/",
        "remote_folder": "Lucern",
    },
    "custom": {
        "label_zh": "自定义 WebDAV",
        "label_en": "Custom WebDAV",
        "base_url": "",
        "remote_folder": "Lucern",
    },
}


def _owner_scope() -> dict[str, str]:
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.deterministic_sync import current_sync_scope
    from deeptutor.services.workspace.context import current_workspace_id

    return current_sync_scope(current_account_id(), current_workspace_id())


def _partition() -> str:
    scope = _owner_scope()
    if scope == {"owner_id": "local", "auth_mode": "local", "workspace_id": ""}:
        return ""
    return hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()[:32]


def default_webdav_config_path() -> Path:
    root = get_path_service().get_settings_dir()
    partition = _partition()
    if partition:
        root = root / "webdav" / partition
    root.mkdir(parents=True, exist_ok=True)
    return root / "webdav_sync.json"


def default_webdav_backup_dir() -> Path:
    root = default_webdav_config_path().parent / "webdav_backups"
    root.mkdir(parents=True, exist_ok=True)
    return root


class WebDavConflict(RuntimeError):
    """The client must refresh or explicitly resolve the conflict before retrying."""


class RemoteSnapshotMissing(FileNotFoundError):
    """Only a GET of the bound snapshot URL can grant conditional creation."""

    def __init__(self, generation: str, round_id: str):
        super().__init__("No remote Lucern snapshot exists yet.")
        self.detail = {"code": "webdav_snapshot_missing", "generation": generation, "round_id": round_id}


class BackupUnavailable(RuntimeError):
    pass


def _empty_history():
    return {
        "last_etag": "", "last_pull_at": None, "last_push_at": None, "last_sync_at": None,
        "last_status": "", "last_round_status": "", "last_sha256": "",
        "round_id": "", "remote_collections": [], "round_db": "", "round_object": "",
    }


def _is_allowed_webdav_ip(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_lan_webdav: bool,
) -> bool:
    ip = getattr(ip_obj, "ipv4_mapped", None) or ip_obj
    if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
        return False
    if ip.is_global:
        return True
    if allow_lan_webdav:
        return any(ip in net for net in _RFC1918_OR_ULA_NETS)
    return False


def _validate_webdav_url(raw_url: str, *, allow_lan_webdav: bool = False) -> str:
    from deeptutor.utils.net_guard import (
        _extract_embedded_wildcard_ip,
        _parse_obfuscated_ipv4,
        _RFC2606_TEST_SUFFIXES,
        validate_outbound_url,
    )

    if not allow_lan_webdav:
        clean = validate_outbound_url(
            raw_url,
            allowed_schemes=("https", "http"),
            allow_private=False,
            resolve_dns=True,
            context="WebDAV sync",
        )
        return clean.rstrip("/") + "/"

    clean = validate_outbound_url(
        raw_url,
        allowed_schemes=("https", "http"),
        allow_private=True,
        resolve_dns=True,
        context="WebDAV sync",
    )
    parsed = urlparse(clean)
    host = (parsed.hostname or "").strip().rstrip(".").lower()
    is_wildcard_ip_dns, embedded_ip = _extract_embedded_wildcard_ip(host)
    if is_wildcard_ip_dns and embedded_ip is not None:
        if not _is_allowed_webdav_ip(embedded_ip, allow_lan_webdav=True):
            raise ValueError(
                "Loopback, link-local, or non-RFC1918 wildcard IP addresses are not allowed for WebDAV sync."
            )
    literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = _parse_obfuscated_ipv4(host)

    if literal_ip is not None:
        if not _is_allowed_webdav_ip(literal_ip, allow_lan_webdav=True):
            raise ValueError(
                "Loopback, link-local, or non-RFC1918 IP addresses are not allowed for WebDAV sync."
            )
        return clean.rstrip("/") + "/"

    is_rfc2606_test = host in {"example.com", "example.org", "example.net"} or any(
        host.endswith(sfx) for sfx in _RFC2606_TEST_SUFFIXES
    )
    if not is_rfc2606_test:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            addrinfos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError("Could not resolve hostname for WebDAV sync.") from exc
        if not addrinfos:
            raise ValueError("Could not resolve hostname for WebDAV sync.")
        for info in addrinfos:
            ip_str = str(info[4][0]).split("%", 1)[0]
            ip_obj = ipaddress.ip_address(ip_str)
            if not _is_allowed_webdav_ip(ip_obj, allow_lan_webdav=True):
                raise ValueError(
                    "Hostname resolves to a loopback, link-local, or forbidden IP address for WebDAV sync."
                )
    return clean.rstrip("/") + "/"


def _webdav_http_client(
    target_url: str,
    *,
    allow_lan_webdav: bool = False,
    timeout: float = 20.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    if transport is not None:
        return httpx.AsyncClient(
            transport=transport, timeout=timeout, follow_redirects=False, trust_env=False
        )
    if allow_lan_webdav:
        parsed = urlparse(target_url)
        host = (parsed.hostname or "").strip().rstrip(".").lower()
        is_lan_private = False
        try:
            ip_obj = ipaddress.ip_address(host)
            ip_unwrapped = getattr(ip_obj, "ipv4_mapped", None) or ip_obj
            if _is_allowed_webdav_ip(ip_unwrapped, allow_lan_webdav=True) and any(
                ip_unwrapped in net for net in _RFC1918_OR_ULA_NETS
            ):
                is_lan_private = True
        except ValueError:
            port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
            try:
                for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
                    ip_obj = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
                    ip_unwrapped = getattr(ip_obj, "ipv4_mapped", None) or ip_obj
                    if _is_allowed_webdav_ip(ip_unwrapped, allow_lan_webdav=True) and any(
                        ip_unwrapped in net for net in _RFC1918_OR_ULA_NETS
                    ):
                        is_lan_private = True
                        break
            except OSError:
                pass
        if is_lan_private and parsed.scheme in {"http", "https"} and parsed.netloc:
            from deeptutor.services.network_gateway import application_http_options

            private_origin = f"{parsed.scheme}://{parsed.netloc}"
            return pinned_async_client(
                timeout=timeout,
                follow_redirects=False,
                private_origin=private_origin,
                route=application_http_options,
            )
    return routed_public_client(timeout=timeout, transport=None)


def _clean_remote_folder(folder: str) -> str:
    parts = [seg.strip() for seg in (folder or "Lucern").replace("\\", "/").split("/") if seg.strip()]
    safe = [seg for seg in parts if seg not in {".", ".."}]
    return "/".join(safe) or "Lucern"


def _default_raw_config() -> dict[str, Any]:
    remote_folder = "Lucern"
    try:
        from deeptutor.multi_user.context import get_current_user_or_none
        from deeptutor.services.auth import AUTH_ENABLED

        if not AUTH_ENABLED:
            cur_user = get_current_user_or_none()
            if (
                cur_user is not None
                and getattr(cur_user, "is_local_family_profile", False)
                and cur_user.id
            ):
                remote_folder = f"Lucern/{cur_user.id}"
    except Exception:  # noqa: BLE001
        pass
    return {
        "enabled": False,
        "auto_sync": True,
        "allow_lan_webdav": False,
        "preset": "jianguoyun",
        "base_url": WEBDAV_PRESETS["jianguoyun"]["base_url"],
        "remote_folder": remote_folder,
        "username": "",
        "password": "",
        "scope": _owner_scope(),
        "generation": "",
        **_empty_history(),
    }


_SECRET_PREFIX_LOCAL = "enc:local:v1:"
_SECRET_PREFIX_AEAD = "enc:local:v2:"


def _local_machine_key() -> bytes:
    """Derive a stable per-user local encryption key for at-rest WebDAV password wrapping."""
    seed = f"lucern-webdav-v1|{os.name}|{Path.home()}|{os.getenv('USERNAME') or os.getenv('USER') or 'local'}".encode(
        "utf-8"
    )
    return hashlib.pbkdf2_hmac("sha256", seed, b"lucern.webdav.secret.salt.v1", 60_000, dklen=32)


def _decode_legacy_local(data: bytes, key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    pos = 0
    while pos < len(data):
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        chunk = data[pos : pos + len(block)]
        for i, b in enumerate(chunk):
            out[pos + i] = b ^ block[i]
        pos += len(chunk)
        counter += 1
    return bytes(out)


def _legacy_key(config_path: Path) -> bytes:
    from deeptutor.utils.secrets_vault import _regular_bytes

    key = _regular_bytes(config_path.with_name(".webdav-master.key"), private=True, limit=32)
    if len(key) != 32:
        raise SecretUnavailable("Invalid legacy WebDAV key")
    return key


def _unprotect_webdav_password(stored: str, *, config_path: Path | None = None) -> str:
    """Unwrap an encrypted WebDAV password; transparently reads legacy plaintext values."""
    val = str(stored or "")
    if not val:
        return ""
    if val.startswith(_SECRET_PREFIX_AEAD):
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        try:
            data = base64.b64decode(val[len(_SECRET_PREFIX_AEAD) :], validate=True)
            return (
                AESGCM(_legacy_key(config_path or default_webdav_config_path()))
                .decrypt(data[:12], data[12:], b"lucern.webdav.local.v2")
                .decode("utf-8")
            )
        except (OSError, ValueError, InvalidTag) as exc:
            raise SecretUnavailable("Cannot read the WebDAV credential on this device") from exc
    if val.startswith(_SECRET_PREFIX_LOCAL):
        import hmac

        try:
            blob = base64.b64decode(val[len(_SECRET_PREFIX_LOCAL) :])
            if len(blob) < 48:
                return ""
            nonce, tag, ct = blob[:16], blob[16:48], blob[48:]
            key = _local_machine_key()
            expected = hmac.new(key, nonce + ct, hashlib.sha256).digest()
            if not hmac.compare_digest(tag, expected):
                return ""
            return _decode_legacy_local(ct, key, nonce).decode("utf-8")
        except Exception:  # noqa: BLE001
            logger.warning("Failed to decrypt local-envelope WebDAV password")
            return ""
    return val


def _stored_webdav(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(checked_private_path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Invalid WebDAV settings")
    return value


def _url_with_credentials(value: str) -> bool:
    return "://" in value and "@" in value.partition("://")[2].partition("/")[0]


def _public_webdav_url(value: str) -> str:
    if not _url_with_credentials(value):
        return value
    parsed = urlparse(value)
    return parsed._replace(netloc="***@" + parsed.netloc.rsplit("@", 1)[-1]).geturl()


def load_webdav_config_raw(*, config_path: Path | None = None) -> dict[str, Any]:
    target = checked_private_path(config_path or default_webdav_config_path())
    cfg = _default_raw_config()
    if not target.exists():
        return cfg
    with credential_file_lock(target):
        try:
            disk = _stored_webdav(target)
        except (ValueError, UnicodeError):
            return cfg
        if disk.get("scope", cfg["scope"]) != cfg["scope"]:
            raise WebDavConflict("WebDAV configuration belongs to another account or workspace.")
        cfg.update(disk)
        if "scope" not in disk or not disk.get("generation"):
            # A pre-binding ETag never authorizes an overwrite.
            cfg.update(_empty_history())
            if cfg["enabled"] and disk:
                cfg["generation"] = secrets.token_hex(16)
                _save_raw_config({**_empty_history(), "generation": cfg["generation"]}, config_path=target)
        vault = get_vault()
        migrate = {}
        for name in ("password", "base_url"):
            stored = str(cfg.get(name) or "")
            if name == "base_url" and not (opaque(stored) or _url_with_credentials(stored)):
                vault.registry.discard("webdav_sync", name)
                continue
            value = stored
            if stored.startswith((_SECRET_PREFIX_AEAD, _SECRET_PREFIX_LOCAL)):
                try:
                    value = _unprotect_webdav_password(stored, config_path=target)
                except (OSError, ValueError, SecretUnavailable):
                    value = ""
                if not value:
                    vault.registry.record("webdav_sync", name, "wrong_device")
                    cfg[name] = ""
                    continue
            text = vault.read_field(value, aad_scope="webdav_sync", file="webdav_sync", field=name)
            cfg[name] = text
            if text and not stored.startswith(PREFIX):
                migrate[name] = text
        if migrate:
            _save_raw_config(migrate, config_path=target)
        # A crash after replacement may leave the old key alongside the new envelope.
        # Re-read and authenticate the published password before removing that key.
        key_path = target.with_name(".webdav-master.key")
        if cfg.get("password") and checked_private_path(key_path).is_file():
            saved = str(_stored_webdav(target).get("password") or "")
            if saved.startswith(PREFIX) and vault.unseal(saved, aad_scope="webdav_sync") == cfg["password"]:
                key_path.unlink(missing_ok=True)
    return cfg


def _save_raw_config(
    changes: dict[str, Any], *, config_path: Path | None = None, clear_password: bool = False,
    expected: dict[str, Any] | None = None,
) -> None:
    target = config_path or default_webdav_config_path()
    with credential_file_lock(target):
        disk = _stored_webdav(target)
        scope = _owner_scope()
        if disk.get("scope", scope) != scope:
            raise WebDavConflict("WebDAV scope changed.")
        if expected is not None:
            _check_binding(disk, expected)
        updated = {**disk, **changes, "scope": scope}
        tx = CredentialWrite()
        for name in ("password", "base_url"):
            if name not in changes:
                continue
            value = str(changes[name] or "")
            if name == "password" or _url_with_credentials(value) or opaque(value):
                updated[name] = tx.seal_field(value, previous=disk.get(name, ""), supplied=True,
                    aad_scope="webdav_sync", file="webdav_sync", field=name, clear=clear_password and name == "password")
            elif opaque(disk.get(name)) and not value:
                updated[name] = tx.seal_field("", previous=disk[name], supplied=True,
                    aad_scope="webdav_sync", file="webdav_sync", field=name)
        with tx.publish_guard():
            write_private_text(target, json.dumps(updated, ensure_ascii=False, indent=2) + "\n")


def list_rolling_backups(*, backup_dir: Path | None = None) -> list[dict[str, Any]]:
    bdir = backup_dir or default_webdav_backup_dir()
    if not bdir.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(bdir.glob("pre-sync-*.json.gz"), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = path.stat()
        rows.append(
            {
                "filename": path.name,
                "size_bytes": int(stat.st_size),
                "created_at": float(stat.st_mtime),
            }
        )
    return rows


def load_webdav_config_public(
    *,
    config_path: Path | None = None,
    backup_dir: Path | None = None,
) -> dict[str, Any]:
    raw = load_webdav_config_raw(config_path=config_path)
    has_pw = bool(str(raw.get("password") or "").strip())
    last_push = raw.get("last_push_at")
    last_pull = raw.get("last_pull_at")
    return {
        "enabled": bool(raw.get("enabled", False)),
        "auto_sync": bool(raw.get("auto_sync", True)),
        "allow_lan_webdav": bool(raw.get("allow_lan_webdav", False)),
        "schema_version": WEBDAV_SCHEMA_VERSION,
        "preset": str(raw.get("preset") or "jianguoyun"),
        "base_url": _public_webdav_url(str(raw.get("base_url") or "")),
        "remote_folder": _clean_remote_folder(str(raw.get("remote_folder") or "Lucern")),
        "username": str(raw.get("username") or ""),
        "password": PASSWORD_MASK if has_pw else "",
        "has_password": has_pw,
        "last_push_at": last_push,
        "last_pull_at": last_pull,
        "last_sync_at": raw["last_sync_at"],
        "last_round_status": raw["last_round_status"],
        "generation": raw["generation"],
        "scope": raw["scope"],
        "last_sha256": str(raw.get("last_sha256") or ""),
        "last_status": str(raw.get("last_status") or ""),
        "presets": WEBDAV_PRESETS,
        "rolling_backups": list_rolling_backups(backup_dir=backup_dir),
    }


def save_webdav_config(
    patch: dict[str, Any],
    *,
    config_path: Path | None = None,
    backup_dir: Path | None = None,
) -> dict[str, Any]:
    current_cfg = load_webdav_config_raw(config_path=config_path)
    raw: dict[str, Any] = {}
    if "enabled" in patch:
        raw["enabled"] = bool(patch["enabled"])
    if "auto_sync" in patch:
        raw["auto_sync"] = bool(patch["auto_sync"])
    if "allow_lan_webdav" in patch:
        allow_lan = bool(patch["allow_lan_webdav"])
        raw["allow_lan_webdav"] = allow_lan
    else:
        allow_lan = bool(current_cfg.get("allow_lan_webdav", False))
    if "preset" in patch and str(patch["preset"]) in WEBDAV_PRESETS:
        raw["preset"] = str(patch["preset"])
    if "base_url" in patch:
        val = str(patch["base_url"] or "").strip()
        if val != REDACTED and not val.partition("://")[2].startswith("***@"):
            raw["base_url"] = (
                _validate_webdav_url(val, allow_lan_webdav=allow_lan) if val else ""
            )
    elif "allow_lan_webdav" in patch and not allow_lan:
        existing_base = str(current_cfg.get("base_url") or "").strip()
        if existing_base:
            _validate_webdav_url(existing_base, allow_lan_webdav=False)
    if "remote_folder" in patch:
        raw["remote_folder"] = _clean_remote_folder(str(patch["remote_folder"] or "Lucern"))
    if "username" in patch:
        raw["username"] = str(patch["username"] or "").strip()[:160]
    if patch.get("clear_password") is True:
        raw["password"] = ""
    elif "password" in patch:
        pw = str(patch["password"] or "")
        if pw and pw not in {PASSWORD_MASK, REDACTED}:
            raw["password"] = pw
    if not current_cfg["generation"] or any(
        v != current_cfg.get(k) for k, v in raw.items() if k != "auto_sync"
    ):
        raw.update(_empty_history(), generation=secrets.token_hex(16))
    _save_raw_config(raw, config_path=config_path, clear_password=patch.get("clear_password") is True,
                     expected=current_cfg)
    return load_webdav_config_public(config_path=config_path, backup_dir=backup_dir)


from .sync_identity import (
    AmbiguousCard, card_maps, ensure_card_identity, ensure_tombstones, legacy_sync_key,
    mark_tombstone, record_conflict, resolve_card,
)
from .sync_identity import entry_sync_key as _entry_sync_key


def _sync_scope(allowed_ids):
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.workspace.context import current_workspace_id

    current = assigned_reading_material_ids()
    effective = (
        current
        if allowed_ids is None
        else allowed_ids
        if current is None
        else current & allowed_ids
    )
    return current_account_id(), current_workspace_id(), effective


def _card_material(row):
    material = str(row.get("material_id") or "").strip()
    if not material and str(row.get("origin_type") or "").strip().lower() in {
        "reading",
        "material",
        "immersive_reading",
    }:
        return str(row.get("origin_ref") or "").strip()
    return material


def export_sync_snapshot(
    db_path: Path,
    *,
    now: float | None = None,
    allowed_ids: set[str] | None = None,
    include_cognition: bool = True,
) -> dict[str, Any]:
    """Export compact, zero-secret FSRS practice cards + states + review logs."""
    from .storage import PracticeStore, initialize_practice

    ts = float(now) if now is not None else time.time()
    from deeptutor.services.practice.material_scope import material_scope_bindings

    user, workspace, allowed_ids = _sync_scope(allowed_ids)
    bindings = material_scope_bindings(allowed_ids)
    cognitive = []
    entries: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    deleted_keys = []

    if db_path.exists():
        pstore = PracticeStore(db_path)
        with pstore.connect() as conn:
            has_ne = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_ne:
                initialize_practice(conn)
                ensure_card_identity(conn)
                ensure_tombstones(conn)
            if include_cognition:
                from deeptutor.services.cognition.schema import ensure_cognition_schema

                ensure_cognition_schema(conn)
            conn.commit()
            conn.execute("BEGIN")
            if include_cognition:
                from deeptutor.services.sync_bundle import cognition_pages

                cognitive = cognition_pages(
                    conn, user_id=user, workspace_id=workspace, allowed_ids=allowed_ids
                )
            if has_ne:
                deleted_keys = [
                    dict(row)
                    for row in conn.execute(
                        "SELECT sync_key, deleted_at, material_id FROM sync_card_tombstones WHERE restored=0 AND (:unrestricted OR COALESCE(material_id, '')='' OR material_id IN (SELECT value FROM json_each(:permitted))) ORDER BY sync_seq",
                        bindings,
                    )
                ]
                state_by_id = {
                    int(r["entry_id"]): dict(r)
                    for r in conn.execute("SELECT * FROM practice_review_state").fetchall()
                }
                from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
                from deeptutor.services.deterministic_sync import parse_valid_undone_at

                acl, acl_params = notebook_entry_acl_sql(allowed_ids, alias="n")
                sync_key_by_id: dict[int, str] = {}
                entry_by_id: dict[int, dict[str, Any]] = {}
                for row in conn.execute(
                    # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
                    f"SELECT n.* FROM notebook_entries n WHERE 1{acl} ORDER BY n.id",  # nosec B608
                    acl_params,
                ):
                    rd = dict(row)
                    eid = int(rd["id"])
                    skey = _entry_sync_key(rd)
                    sync_key_by_id[eid] = skey
                    # Strip bulky user_answer_images_json to keep snapshot light for Jianguoyun quotas
                    card_payload: dict[str, Any] = {
                        "sync_key": skey,
                        "entity_id": skey,
                        "turn_id": rd.get("turn_id") or "",
                        "restore_of": rd.get("sync_restore_of"),
                        "origin_type": rd.get("origin_type") or "external_import",
                        "origin_ref": rd.get("origin_ref") or "",
                        "question_id": rd.get("question_id") or skey,
                        "question": rd.get("question") or "",
                        "question_type": rd.get("question_type") or "short_answer",
                        "options_json": rd.get("options_json") or "{}",
                        "correct_answer": rd.get("correct_answer") or "",
                        "explanation": rd.get("explanation") or "",
                        "difficulty": rd.get("difficulty") or "",
                        "source": rd.get("source") or "",
                        "material_id": rd.get("material_id") or "",
                        "material_title": rd.get("material_title") or "",
                        "section_id": rd.get("section_id") or "",
                        "section_title": rd.get("section_title") or "",
                        "mastery_path_id": rd.get("mastery_path_id") or "",
                        "knowledge_point_id": rd.get("knowledge_point_id") or "",
                        "suppress_fsrs": int(rd.get("suppress_fsrs") or 0),
                        "grade_band": rd.get("grade_band") or "",
                        "subject_id": rd.get("subject_id") or "",
                        "module_id": rd.get("module_id") or "",
                        "taxonomy_source": rd.get("taxonomy_source") or "",
                        "taxonomy_updated_at": float(rd.get("taxonomy_updated_at") or 0.0),
                        "is_correct": rd.get("is_correct"),
                        "result": rd.get("result") or "wrong",
                        "created_at": rd.get("created_at") or ts,
                        "updated_at": rd.get("updated_at") or ts,
                    }
                    st = state_by_id.get(eid)
                    if st:
                        card_payload["review_state"] = {
                            "is_mistake": int(
                                st.get("is_mistake") if st.get("is_mistake") is not None else 1
                            ),
                            "first_wrong_at": float(st.get("first_wrong_at") or ts),
                            "due_at": float(st.get("due_at") or ts),
                            "interval_days": float(st.get("interval_days") or 1.0),
                            "ease": float(st.get("ease") or 2.5),
                            "stability": st.get("stability"),
                            "difficulty": st.get("difficulty"),
                            "card_state": str(st.get("card_state") or "review"),
                            "streak": int(st.get("streak") or 0),
                            "lapses": int(st.get("lapses") or 0),
                            "review_count": int(st.get("review_count") or 0),
                            "last_review_at": st.get("last_review_at"),
                            "version": int(st.get("version") or 0),
                            "suspended": int(st.get("suspended") or 0),
                            "effective_anchor_at": st.get("effective_anchor_at"),
                            "last_explicit_stability": st.get("last_explicit_stability"),
                            "consecutive_implicit_count": int(
                                st.get("consecutive_implicit_count") or 0
                            ),
                        }
                        raw_stored_ckpt = st.get("fsrs_checkpoint_json")
                        if raw_stored_ckpt:
                            try:
                                parsed_stored_ckpt = json.loads(str(raw_stored_ckpt))
                                if isinstance(parsed_stored_ckpt, dict) and "as_of_ts" in parsed_stored_ckpt:
                                    card_payload["fsrs_checkpoint"] = parsed_stored_ckpt
                                    card_payload["review_state"]["fsrs_checkpoint"] = parsed_stored_ckpt
                            except ValueError:
                                pass
                    entry_by_id[eid] = card_payload
                    entries.append(card_payload)

                # Cap exported review logs to the most recent MAX_EXPORTED_EVENTS so multi-year
                # accounts never hit the 25 MB safety cap or exhaust free Jianguoyun monthly quota.
                recent_events = conn.execute(
                    f"""SELECT ev.* FROM practice_review_events ev JOIN notebook_entries n ON n.id=ev.entry_id
                    WHERE 1{acl} ORDER BY reviewed_at DESC, request_id DESC LIMIT ?""",  # nosec B608
                    (*acl_params, MAX_EXPORTED_EVENTS),
                ).fetchall()

                # Fold events strictly older than the exported window into per-card fsrs_checkpoint
                if len(recent_events) >= MAX_EXPORTED_EVENTS:
                    cutoff_ts = float(recent_events[-1]["reviewed_at"])
                    cutoff_req_id = str(recent_events[-1]["request_id"])
                    older_rows = conn.execute(
                        f"""SELECT ev.entry_id, ev.request_id, ev.rating, ev.reviewed_at,
                                   ev.outcome_json, ev.undone_at, ev.is_cram
                            FROM practice_review_events ev
                            JOIN notebook_entries n ON n.id=ev.entry_id
                            WHERE 1{acl}
                              AND (ev.reviewed_at < ? OR (ev.reviewed_at = ? AND ev.request_id < ?))
                            ORDER BY ev.reviewed_at ASC, ev.request_id ASC""",  # nosec B608
                        (*acl_params, cutoff_ts, cutoff_ts, cutoff_req_id),
                    ).fetchall()
                    if older_rows:
                        from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS
                        from .fsrs_optimizer_local import get_active_fsrs_weights
                        from .scheduler import schedule as fsrs_schedule
                        from .storage import is_high_trust_outcome, is_self_report_outcome

                        try:
                            fold_weights = tuple(float(w) for w in get_active_fsrs_weights(db_path))
                            if len(fold_weights) not in (19, 21):
                                fold_weights = DEFAULT_FSRS_WEIGHTS
                        except Exception:
                            fold_weights = DEFAULT_FSRS_WEIGHTS

                        older_by_eid: dict[int, list] = {}
                        for orow in older_rows:
                            older_by_eid.setdefault(int(orow["entry_id"]), []).append(orow)

                        for eid, card_older in older_by_eid.items():
                            card_payload = entry_by_id.get(eid)
                            if card_payload is None:
                                continue
                            base_ckpt = card_payload.get("fsrs_checkpoint")
                            if isinstance(base_ckpt, dict) and isinstance(base_ckpt.get("as_of_ts"), (int, float)):
                                ckpt_ts = float(base_ckpt["as_of_ts"])
                                ckpt_req_id = str(base_ckpt.get("as_of_request_id") or "")
                                cur_st: dict[str, Any] = {
                                    "interval_days": float(base_ckpt.get("interval_days") or 1.0),
                                    "ease": float(base_ckpt.get("ease") or 2.5),
                                    "stability": base_ckpt.get("stability"),
                                    "difficulty": base_ckpt.get("difficulty"),
                                    "card_state": str(base_ckpt.get("card_state") or "review"),
                                    "streak": int(base_ckpt.get("streak") or 0),
                                    "lapses": int(base_ckpt.get("lapses") or 0),
                                    "review_count": int(base_ckpt.get("review_count") or 0),
                                    "last_review_at": base_ckpt.get("last_review_at"),
                                    "due_at": float(base_ckpt.get("due_at") or ckpt_ts),
                                    "is_mistake": bool(base_ckpt.get("is_mistake")),
                                    "version": int(base_ckpt.get("version") or 0),
                                }
                                first_wrong_at = base_ckpt.get("first_wrong_at")
                                last_folded_ts: float | None = ckpt_ts
                                last_folded_req_id: str = ckpt_req_id
                            else:
                                ckpt_ts = float("-inf")
                                ckpt_req_id = ""
                                cur_st = {
                                    "interval_days": 1.0,
                                    "ease": 2.5,
                                    "stability": None,
                                    "difficulty": None,
                                    "card_state": "new",
                                    "streak": 0,
                                    "lapses": 0,
                                    "review_count": 0,
                                    "last_review_at": None,
                                    "is_mistake": False,
                                    "version": 0,
                                }
                                first_wrong_at = None
                                last_folded_ts = None
                                last_folded_req_id = ""

                            active_older: list[tuple[Any, dict[str, Any]]] = []
                            max_ht_ts: float | None = None
                            for oev in card_older:
                                if parse_valid_undone_at(oev["undone_at"]) is not None:
                                    continue
                                if int(oev["is_cram"] or 0):
                                    continue
                                try:
                                    ometa = json.loads(str(oev["outcome_json"] or "{}"))
                                    if not isinstance(ometa, dict):
                                        ometa = {}
                                except ValueError:
                                    ometa = {}
                                if ometa.get("cram_only") is True or ometa.get("is_cram") is True:
                                    continue
                                o_ts = float(oev["reviewed_at"])
                                if is_high_trust_outcome(ometa):
                                    if max_ht_ts is None or o_ts > max_ht_ts:
                                        max_ht_ts = o_ts
                                active_older.append((oev, ometa))

                            folded_any = False
                            ckpt_is_mistake = bool(cur_st.get("is_mistake"))
                            first_mistake_ts: float | None = (
                                float(first_wrong_at)
                                if (first_wrong_at is not None and ckpt_is_mistake)
                                else None
                            )
                            first_ev_ts: float | None = (
                                float(first_wrong_at) if first_wrong_at is not None else None
                            )
                            for oev, ometa in active_older:
                                o_ts = float(oev["reviewed_at"])
                                o_req = str(oev["request_id"])
                                if not (o_ts > ckpt_ts or (o_ts == ckpt_ts and o_req > ckpt_req_id)):
                                    continue
                                o_sr = is_self_report_outcome(ometa)
                                if o_sr and max_ht_ts is not None and o_ts <= max_ht_ts:
                                    last_folded_ts = o_ts
                                    last_folded_req_id = o_req
                                    continue
                                rating = str(oev["rating"] or "good").lower()
                                if rating not in {"again", "hard", "good", "easy"}:
                                    rating = "good"
                                o_conf = ometa.get("confidence")
                                if o_conf == "sure":
                                    o_conf = "certain"
                                elif o_conf not in {"guess", "unsure", "certain"}:
                                    o_conf = None
                                eff_ret = ometa.get("effective_retention")
                                skw: dict[str, Any] = {
                                    "confidence": o_conf,
                                    "self_report": o_sr,
                                    "weights": fold_weights,
                                }
                                if isinstance(eff_ret, (int, float)) and 0.70 <= float(eff_ret) <= 0.99:
                                    skw["desired_retention"] = float(eff_ret)
                                if first_ev_ts is None:
                                    first_ev_ts = o_ts
                                if rating == "again" or ometa.get("is_mistake") is True:
                                    ckpt_is_mistake = True
                                    if first_mistake_ts is None:
                                        first_mistake_ts = o_ts
                                cur_st["is_mistake"] = ckpt_is_mistake
                                cur_st = fsrs_schedule(cur_st, rating, o_ts, **skw)  # type: ignore[arg-type]
                                cur_st["is_mistake"] = ckpt_is_mistake
                                last_folded_ts = o_ts
                                last_folded_req_id = o_req
                                folded_any = True

                            if folded_any and last_folded_ts is not None:
                                resolved_first_wrong = (
                                    first_mistake_ts
                                    if first_mistake_ts is not None
                                    else first_ev_ts
                                )
                                fsrs_ckpt = {
                                    "as_of_ts": float(last_folded_ts),
                                    "as_of_request_id": last_folded_req_id,
                                    "due_at": float(cur_st.get("due_at") or last_folded_ts),
                                    "stability": cur_st.get("stability"),
                                    "difficulty": cur_st.get("difficulty"),
                                    "card_state": str(cur_st.get("card_state") or "review"),
                                    "interval_days": float(cur_st.get("interval_days") or 1.0),
                                    "ease": float(cur_st.get("ease") or 2.5),
                                    "streak": int(cur_st.get("streak") or 0),
                                    "lapses": int(cur_st.get("lapses") or 0),
                                    "review_count": int(cur_st.get("review_count") or 0),
                                    "is_mistake": ckpt_is_mistake,
                                    "last_review_at": cur_st.get("last_review_at"),
                                    "first_wrong_at": resolved_first_wrong,
                                }
                                card_payload["fsrs_checkpoint"] = fsrs_ckpt
                                if isinstance(card_payload.get("review_state"), dict):
                                    card_payload["review_state"]["fsrs_checkpoint"] = fsrs_ckpt

                for ev in reversed(recent_events):
                    skey = sync_key_by_id.get(int(ev["entry_id"]))
                    if not skey:
                        continue
                    ev_keys = ev.keys()
                    events.append(
                        {
                            "request_id": str(ev["request_id"]),
                            "sync_key": skey,
                            "rating": str(ev["rating"]),
                            "answer": str(ev["answer"] or "")[:400],
                            "reviewed_at": float(ev["reviewed_at"]),
                            "outcome_json": str(ev["outcome_json"] or "{}"),
                            "undone_at": parse_valid_undone_at(ev["undone_at"])
                            if "undone_at" in ev_keys
                            else None,
                            "hint_level_used": int(ev["hint_level_used"] or 0),
                            "answer_revealed": int(ev["answer_revealed"] or 0),
                            "is_cram": int(ev["is_cram"] or 0) if "is_cram" in ev_keys else 0,
                            "session_run_id": str(ev["session_run_id"] or "")
                            if "session_run_id" in ev_keys
                            else "",
                            "misconception_code": str(ev["misconception_code"] or "")
                            if "misconception_code" in ev_keys
                            else "",
                        }
                    )

    from .fsrs_optimizer_local import get_active_fsrs_weights

    fsrs_weights = [float(x) for x in get_active_fsrs_weights(db_path)]

    return {
        "schema_version": WEBDAV_SCHEMA_VERSION,
        "scope": _owner_scope(),
        "schema": WEBDAV_SCHEMA_VERSION,
        "cognition": cognitive,
        "exported_at": ts,
        "card_count": len(entries),
        "event_count": len(events),
        "deleted_sync_keys": deleted_keys,
        "fsrs_weights": fsrs_weights,
        "entries": entries,
        "events": events,
    }


def pack_snapshot_gzip(snapshot: dict[str, Any]) -> tuple[bytes, str]:
    raw = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    gz = gzip.compress(raw, compresslevel=6)
    digest = hashlib.sha256(raw).hexdigest()
    return gz, digest


def unpack_snapshot_gzip(gz_bytes: bytes) -> dict[str, Any]:
    from deeptutor.utils.net_guard import decompress_gzip_bounded

    try:
        raw = decompress_gzip_bounded(gz_bytes, max_bytes=MAX_UNCOMPRESSED_BYTES)
    except ValueError as exc:
        msg = str(exc)
        if "safety cap" in msg:
            raise ValueError("Remote WebDAV snapshot exceeds the 25 MB safety cap.") from exc
        raise ValueError("Remote WebDAV snapshot is not valid gzip data.") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Remote WebDAV snapshot contains invalid JSON.") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") not in _SUPPORTED_WEBDAV_SCHEMAS:
        raise ValueError("Unsupported WebDAV snapshot schema version.")
    return payload


def create_rolling_backup(
    db_path: Path,
    *,
    backup_dir: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Save a pre-sync local gzip backup and prune oldest files beyond MAX_ROLLING_BACKUPS."""
    bdir = backup_dir or default_webdav_backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    ts = float(now) if now is not None else time.time()
    stamp = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = f"-{int((ts % 1) * 1000):03d}-{secrets.token_hex(6)}"
    target = bdir / f"pre-sync-{stamp}{suffix}.json.gz"

    snapshot = export_sync_snapshot(db_path, now=ts)
    gz_bytes, digest = pack_snapshot_gzip(snapshot)
    pending = target.with_suffix(".part")
    try:
        with pending.open("xb") as stream:
            stream.write(gz_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        content = pending.read_bytes()
        if content != gz_bytes:
            raise OSError("Rolling backup verification failed")
        _verify_snapshot(unpack_snapshot_gzip(content))
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)

    existing = sorted((p for p in bdir.glob("pre-sync-*.json.gz") if p != target),
                      key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in existing[MAX_ROLLING_BACKUPS - 1:]:
        stale.unlink(missing_ok=True)

    return {
        "filename": target.name,
        "size_bytes": len(gz_bytes),
        "sha256": digest,
        "card_count": snapshot["card_count"],
    }


def _state_rank(st: dict[str, Any] | None) -> tuple[int, int, float]:
    if not st:
        return (-1, -1, -1.0)
    return (
        int(st.get("review_count") or 0),
        int(st.get("version") or 0),
        float(st.get("last_review_at") or 0.0),
    )


def merge_sync_snapshot(
    db_path: Path,
    snapshot: dict[str, Any],
    *,
    force_overwrite: bool = False,
    connection=None,
    allowed_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Idempotently merge a remote (or backup) snapshot into local Practice SQLite."""
    from contextlib import nullcontext

    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.sync_bundle import _require_source

    from .storage import PracticeStore, ensure_review_sequence, initialize_practice

    if "scope" in snapshot and snapshot["scope"] != _owner_scope():
        raise WebDavConflict("WebDAV snapshot belongs to another account or workspace.")
    if connection is None:
        SQLiteSessionStore(db_path)
    elif not connection.in_transaction:
        raise ValueError("Card merge needs an active caller transaction")
    pstore = PracticeStore(db_path)

    inserted_cards = 0
    updated_cards = 0
    deleted_cards = 0
    updated_states = 0
    merged_events = 0

    user, workspace, allowed_ids = _sync_scope(allowed_ids)
    submitted_keys = set()
    raw = snapshot.get("deleted_sync_keys") or []
    records = (
        ({"sync_key": key, "deleted_at": value} for key, value in raw.items())
        if isinstance(raw, dict)
        else raw
    )
    with pstore.connect() if connection is None else nullcontext(connection) as conn:
        if connection is None:
            initialize_practice(conn)
            conn.execute("BEGIN IMMEDIATE")
        ensure_review_sequence(conn)
        ensure_card_identity(conn)
        ensure_tombstones(conn)
        conflicts = []
        existing_rows = [dict(row) for row in conn.execute("SELECT * FROM notebook_entries")]
        ids, keys = card_maps(existing_rows)
        key_to_row = {ids[row["id"]]: row for row in existing_rows}

        def canonical(key):
            eid = resolve_card(keys, key)
            return ids.get(eid, key)

        # Resolve every supplied legacy reference before applying any delete.
        entries = []
        incoming_ids = {}
        for entry in snapshot.get("entries") or []:
            if not isinstance(entry, dict):
                raise ValueError("Invalid WebDAV entry")
            key = entry.get("entity_id") or entry.get("sync_key") or _entry_sync_key(entry)
            if not isinstance(key, str) or not key or len(key) > 256:
                raise ValueError("Invalid card identity")
            if entry.get("entity_id") and key != _entry_sync_key(entry):
                raise ValueError("Card source does not match its entity ID")
            key = canonical(key)
            stable = _entry_sync_key(entry)
            if incoming_ids.setdefault(key, stable) != stable:
                raise AmbiguousCard(key)
            entries.append(dict(entry, sync_key=key))
        events = [dict(ev, sync_key=canonical(str(ev.get("sync_key") or "")))
                  for ev in snapshot.get("events") or []]
        snapshot = {**snapshot, "entries": entries, "events": events}
        for record in records:
            item = record if isinstance(record, dict) else {"sync_key": record}
            key = item.get("sync_key")
            if not isinstance(key, str) or not key.strip() or len(key) > 256:
                raise ValueError("Invalid card tombstone")
            key = canonical(key)
            stamp = float(item.get("deleted_at", snapshot.get("exported_at", time.time())))
            if not math.isfinite(stamp) or stamp < 0:
                raise ValueError("Invalid card deletion time")
            _require_source(allowed_ids, item.get("material_id"))
            existing = conn.execute(
                "SELECT material_id FROM sync_card_tombstones WHERE sync_key=?", (key,)
            ).fetchone()
            if existing:
                _require_source(allowed_ids, existing[0])
            if key in key_to_row:
                _require_source(allowed_ids, _card_material(key_to_row[key]))
            submitted_keys.add(key)
            mark_tombstone(
                conn, key, stamp, str(_card_material(key_to_row.get(key, {})) or item.get("material_id")
                                     or (existing[0] if existing else ""))
            )
        tombstones = {}
        for key, stamp in conn.execute(
            "SELECT sync_key, deleted_at FROM sync_card_tombstones WHERE restored=0"
        ):
            resolved = canonical(key)
            tombstones[resolved] = max(stamp, tombstones.get(resolved, 0))
            tombstones[key] = max(stamp, tombstones.get(key, 0))

        key_to_id = {key: eid for eid, key in ids.items()}
        for del_key, del_ts in tombstones.items():
            local_id = key_to_id.get(del_key)
            if local_id is None:
                continue
            local = key_to_row[del_key]
            material = _card_material(local)
            if (del_key not in submitted_keys and material and allowed_ids is not None
                    and material not in allowed_ids):
                continue
            _require_source(allowed_ids, material)
            if local.get("sync_restore_of") == del_ts:
                conn.execute("UPDATE sync_card_tombstones SET restored=1 WHERE sync_key=? AND deleted_at=?",
                             (del_key, del_ts))
                continue
            if float(local.get("updated_at") or 0) > del_ts:
                conflicts.append(record_conflict(conn, "card", del_key, "deleted", local))
            conn.execute("DELETE FROM practice_review_events WHERE entry_id=?", (local_id,))
            conn.execute("DELETE FROM practice_review_state WHERE entry_id=?", (local_id,))
            conn.execute("DELETE FROM notebook_entries WHERE id=?", (local_id,))
            key_to_id.pop(del_key)
            key_to_row.pop(del_key)
            deleted_cards += 1

        accepted = []
        for entry in entries:
            _require_source(allowed_ids, _card_material(entry))
            skey = entry["sync_key"]
            stable = _entry_sync_key(entry)
            matches = {k: tombstones[k] for k in {skey, stable, legacy_sync_key(entry)} if k in tombstones}
            if matches:
                stamp = max(matches.values())
                if entry.get("restore_of") != stamp or isinstance(entry.get("restore_of"), bool):
                    conflicts.append(record_conflict(conn, "card", skey, "deleted", entry))
                    continue
                for key in matches:
                    conn.execute("UPDATE sync_card_tombstones SET restored=1 WHERE sync_key=?", (key,))
            accepted.append(entry)
        snapshot["entries"] = accepted

        existing_states = {
            int(r["entry_id"]): dict(r)
            for r in conn.execute("SELECT * FROM practice_review_state").fetchall()
        }

        nb_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        has_tax_cols = {
            "grade_band",
            "subject_id",
            "module_id",
            "taxonomy_source",
            "taxonomy_updated_at",
        } <= nb_cols
        newly_inserted_unclassified: list[dict[str, Any]] = []

        for entry in snapshot.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            skey = str(entry.get("sync_key") or _entry_sync_key(entry))
            entry_updated = float(entry.get("updated_at") or 0.0)
            _require_source(allowed_ids, _card_material(entry))
            if skey in key_to_row:
                _require_source(allowed_ids, _card_material(key_to_row[skey]))
            local_id = key_to_id.get(skey)
            remote_mp = str(entry.get("mastery_path_id") or "")
            remote_kp = str(entry.get("knowledge_point_id") or "")
            remote_suppress = int(entry.get("suppress_fsrs") or 0)
            remote_gb = str(entry.get("grade_band") or "")
            remote_subj = str(entry.get("subject_id") or "")
            remote_mod = str(entry.get("module_id") or "")
            remote_tax_src = str(entry.get("taxonomy_source") or "")
            remote_tax_ts = float(entry.get("taxonomy_updated_at") or 0.0)
            if local_id is None:
                mat_id = str(entry.get("material_id") or "")
                norm_origin = str(entry.get("origin_type") or "external_import")
                norm_source = normalize_assessment_source(
                    entry.get("source"),
                    origin_type=norm_origin,
                    material_id=mat_id,
                )
                raw_result = str(entry.get("result") or "").strip().lower()
                if raw_result in ASSESSMENT_RESULTS:
                    norm_result = raw_result
                elif raw_result == "wrong":
                    norm_result = "incorrect"
                elif entry.get("is_correct") is None:
                    norm_result = "ungraded"
                else:
                    norm_result = "correct" if entry.get("is_correct") else "incorrect"
                if has_tax_cols:
                    cur = conn.execute(
                        """
                        INSERT INTO notebook_entries (
                            session_id, origin_type, origin_ref, turn_id, sync_restore_of, question_id, question,
                            question_type, options_json, correct_answer, explanation,
                            difficulty, source, material_id, material_title, section_id,
                            section_title, mastery_path_id, knowledge_point_id, is_correct, result,
                            suppress_fsrs, grade_band, subject_id, module_id,
                            taxonomy_source, taxonomy_updated_at,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            None,
                            norm_origin,
                            str(entry.get("origin_ref") or ""),
                            str(entry.get("turn_id") or ""),
                            entry.get("restore_of"),
                            str(entry.get("question_id") or skey),
                            str(entry.get("question") or ""),
                            str(entry.get("question_type") or "short_answer"),
                            str(entry.get("options_json") or "{}"),
                            str(entry.get("correct_answer") or ""),
                            str(entry.get("explanation") or ""),
                            str(entry.get("difficulty") or ""),
                            norm_source,
                            mat_id,
                            str(entry.get("material_title") or ""),
                            str(entry.get("section_id") or ""),
                            str(entry.get("section_title") or ""),
                            remote_mp,
                            remote_kp,
                            entry.get("is_correct"),
                            norm_result,
                            remote_suppress,
                            remote_gb,
                            remote_subj,
                            remote_mod,
                            remote_tax_src,
                            remote_tax_ts,
                            float(entry.get("created_at") or time.time()),
                            float(entry.get("updated_at") or time.time()),
                        ),
                    )
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO notebook_entries (
                            session_id, origin_type, origin_ref, turn_id, sync_restore_of, question_id, question,
                            question_type, options_json, correct_answer, explanation,
                            difficulty, source, material_id, material_title, section_id,
                            section_title, knowledge_point_id, is_correct, result,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            None,
                            norm_origin,
                            str(entry.get("origin_ref") or ""),
                            str(entry.get("turn_id") or ""),
                            entry.get("restore_of"),
                            str(entry.get("question_id") or skey),
                            str(entry.get("question") or ""),
                            str(entry.get("question_type") or "short_answer"),
                            str(entry.get("options_json") or "{}"),
                            str(entry.get("correct_answer") or ""),
                            str(entry.get("explanation") or ""),
                            str(entry.get("difficulty") or ""),
                            norm_source,
                            mat_id,
                            str(entry.get("material_title") or ""),
                            str(entry.get("section_id") or ""),
                            str(entry.get("section_title") or ""),
                            remote_kp,
                            entry.get("is_correct"),
                            norm_result,
                            float(entry.get("created_at") or time.time()),
                            float(entry.get("updated_at") or time.time()),
                        ),
                    )
                local_id = int(cur.lastrowid or 0)
                key_to_id[skey] = local_id
                key_to_row[skey] = dict(entry, id=local_id)
                inserted_cards += 1
                if has_tax_cols and not remote_tax_src and remote_suppress == 0:
                    newly_inserted_unclassified.append(key_to_row[skey])
            else:
                # SYNC-H3: Propagate newer card metadata/explanations (LWW on updated_at),
                # while protecting `taxonomy_source='manual'` via LWW on `taxonomy_updated_at`.
                local_row = key_to_row.get(skey) or {}
                local_updated = float(local_row.get("updated_at") or 0.0)
                local_tax_src = str(local_row.get("taxonomy_source") or "")
                local_tax_ts = float(local_row.get("taxonomy_updated_at") or 0.0)
                accept_tax = force_overwrite or (
                    remote_tax_src == "manual"
                    and (local_tax_src != "manual" or remote_tax_ts > local_tax_ts)
                ) or (
                    local_tax_src != "manual"
                    and entry_updated > local_updated
                    and bool(remote_tax_src or remote_subj or remote_kp)
                )
                if force_overwrite or entry_updated > local_updated or accept_tax:
                    if force_overwrite or entry_updated > local_updated:
                        conn.execute(
                            """
                            UPDATE notebook_entries
                            SET options_json = ?,
                                correct_answer = ?,
                                explanation = ?,
                                difficulty = ?,
                                source = ?,
                                material_title = ?,
                                section_title = ?,
                                mastery_path_id = ?,
                                suppress_fsrs = ?,
                                updated_at = ?
                            WHERE id = ?
                            """,
                            (
                                str(entry.get("options_json") or local_row.get("options_json") or "{}"),
                                str(entry.get("correct_answer") or local_row.get("correct_answer") or ""),
                                str(entry.get("explanation") or local_row.get("explanation") or ""),
                                str(entry.get("difficulty") or local_row.get("difficulty") or ""),
                                str(entry.get("source") or local_row.get("source") or ""),
                                str(entry.get("material_title") or local_row.get("material_title") or ""),
                                str(entry.get("section_title") or local_row.get("section_title") or ""),
                                remote_mp or str(local_row.get("mastery_path_id") or ""),
                                max(remote_suppress, int(local_row.get("suppress_fsrs") or 0)),
                                entry_updated if entry_updated > 0 else time.time(),
                                local_id,
                            ),
                        )
                    if accept_tax and has_tax_cols:
                        conn.execute(
                            """
                            UPDATE notebook_entries
                            SET knowledge_point_id = ?,
                                grade_band = ?,
                                subject_id = ?,
                                module_id = ?,
                                taxonomy_source = ?,
                                taxonomy_updated_at = ?
                            WHERE id = ?
                            """,
                            (
                                remote_kp or str(local_row.get("knowledge_point_id") or ""),
                                remote_gb,
                                remote_subj,
                                remote_mod,
                                remote_tax_src or str(local_row.get("taxonomy_source") or ""),
                                remote_tax_ts or local_tax_ts,
                                local_id,
                            ),
                        )
                    updated_cards += 1

            remote_state = entry.get("review_state")
            if force_overwrite and isinstance(remote_state, dict) and local_id > 0:
                ckpt_obj = entry.get("fsrs_checkpoint")
                if not isinstance(ckpt_obj, dict) and isinstance(remote_state.get("fsrs_checkpoint"), dict):
                    ckpt_obj = remote_state.get("fsrs_checkpoint")
                ckpt_json = (
                    json.dumps(ckpt_obj, ensure_ascii=False, separators=(",", ":"))
                    if isinstance(ckpt_obj, dict) and "as_of_ts" in ckpt_obj
                    else None
                )
                conn.execute(
                    """
                    INSERT INTO practice_review_state (
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, stability, difficulty, card_state, streak, lapses,
                        review_count, last_review_at, version, suspended,
                        effective_anchor_at, last_explicit_stability, consecutive_implicit_count,
                        fsrs_checkpoint_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake = excluded.is_mistake,
                        first_wrong_at = excluded.first_wrong_at,
                        due_at = excluded.due_at,
                        interval_days = excluded.interval_days,
                        ease = excluded.ease,
                        stability = excluded.stability,
                        difficulty = excluded.difficulty,
                        card_state = excluded.card_state,
                        streak = excluded.streak,
                        lapses = excluded.lapses,
                        review_count = excluded.review_count,
                        last_review_at = excluded.last_review_at,
                        version = excluded.version,
                        suspended = excluded.suspended,
                        effective_anchor_at = excluded.effective_anchor_at,
                        last_explicit_stability = excluded.last_explicit_stability,
                        consecutive_implicit_count = excluded.consecutive_implicit_count,
                        fsrs_checkpoint_json = excluded.fsrs_checkpoint_json
                    """,
                    (
                        local_id,
                        int(
                            remote_state.get("is_mistake")
                            if remote_state.get("is_mistake") is not None
                            else 1
                        ),
                        float(remote_state.get("first_wrong_at") or time.time()),
                        float(remote_state.get("due_at") or time.time()),
                        float(remote_state.get("interval_days") or 1.0),
                        float(remote_state.get("ease") or 2.5),
                        remote_state.get("stability"),
                        remote_state.get("difficulty"),
                        str(remote_state.get("card_state") or "review"),
                        int(remote_state.get("streak") or 0),
                        int(remote_state.get("lapses") or 0),
                        int(remote_state.get("review_count") or 0),
                        remote_state.get("last_review_at"),
                        int(remote_state.get("version") or 0),
                        int(remote_state.get("suspended") or 0),
                        remote_state.get("effective_anchor_at"),
                        remote_state.get("last_explicit_stability"),
                        int(remote_state.get("consecutive_implicit_count") or 0),
                        ckpt_json,
                    ),
                )
                existing_states[local_id] = remote_state
                updated_states += 1

        if newly_inserted_unclassified:
            try:
                from deeptutor.services.practice.taxonomy import resolve_entry_taxonomy_in_conn

                for new_row in newly_inserted_unclassified:
                    gb, subj, mod, tsrc, tts = resolve_entry_taxonomy_in_conn(conn, new_row)
                    if tsrc:
                        conn.execute(
                            """
                            UPDATE notebook_entries
                            SET grade_band=?, subject_id=?, module_id=?,
                                taxonomy_source=?, taxonomy_updated_at=?
                            WHERE id = ? AND COALESCE(taxonomy_source, '') = ''
                            """,
                            (gb, subj, mod, tsrc, tts, int(new_row["id"])),
                        )
            except Exception:  # noqa: BLE001
                logger.debug("Optional taxonomy backfill on webdav merge skipped", exc_info=True)

        ev_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
        }
        has_undone_col = "undone_at" in ev_cols
        state_touched_entry_ids: set[int] = set()
        affected_entry_ids: set[int] = set()
        for entry in snapshot.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            skey = str(entry.get("sync_key") or _entry_sync_key(entry))
            lid = key_to_id.get(skey, 0)
            if lid > 0 and isinstance(entry.get("review_state"), dict):
                state_touched_entry_ids.add(lid)
        from deeptutor.services.deterministic_sync import (
            DeterministicSyncStore,
            parse_valid_undone_at,
        )

        # Step 2: Revlog Set Union by request_id + Monotonic Undo Lattice min(non-null undone_at)
        DeterministicSyncStore.preflight_review_events(
            snapshot.get("events") or [], connection=conn, allowed_material_ids=allowed_ids
        )
        has_cram_cols = {"is_cram", "session_run_id", "misconception_code"} <= ev_cols
        for ev in snapshot.get("events") or []:
            if not isinstance(ev, dict):
                continue
            skey = str(ev.get("sync_key") or "")
            req_id = str(ev.get("request_id") or "").strip()
            local_id = key_to_id.get(skey)
            if not req_id or not local_id:
                continue
            outcome_raw = str(ev.get("outcome_json") or "{}")
            try:
                parsed_ev_meta = json.loads(outcome_raw)
                if not isinstance(parsed_ev_meta, dict):
                    parsed_ev_meta = {}
            except ValueError:
                parsed_ev_meta = {}
            ev_is_cram = 1 if (ev.get("is_cram") or parsed_ev_meta.get("cram_only") is True) else 0
            ev_run_id = str(ev.get("session_run_id") or parsed_ev_meta.get("session_run_id") or "")[:80]
            ev_mc_code = str(ev.get("misconception_code") or parsed_ev_meta.get("misconception_code") or "")[:64]

            existing = conn.execute(
                "SELECT entry_id, undone_at, outcome_json FROM practice_review_events WHERE request_id=?",
                (req_id,),
            ).fetchone()
            undone = parse_valid_undone_at(ev.get("undone_at"))
            if existing is not None and existing["entry_id"] != local_id:
                raise ValueError("Review receipt belongs to a different card")
            if existing is None:
                if has_cram_cols:
                    cur = conn.execute(
                        """
                        INSERT INTO practice_review_events
                        (request_id, entry_id, rating, answer, reviewed_at, outcome_json, undone_at, hint_level_used, answer_revealed,
                         is_cram, session_run_id, misconception_code)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                        (
                            req_id,
                            local_id,
                            str(ev.get("rating") or "good"),
                            str(ev.get("answer") or ""),
                            float(ev.get("reviewed_at") or time.time()),
                            outcome_raw,
                            undone,
                            int(ev.get("hint_level_used") or 0),
                            int(bool(ev.get("answer_revealed"))),
                            ev_is_cram,
                            ev_run_id,
                            ev_mc_code,
                        ),
                    )
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO practice_review_events
                        (request_id, entry_id, rating, answer, reviewed_at, outcome_json, undone_at, hint_level_used, answer_revealed)
                        VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                        (
                            req_id,
                            local_id,
                            str(ev.get("rating") or "good"),
                            str(ev.get("answer") or ""),
                            float(ev.get("reviewed_at") or time.time()),
                            outcome_raw,
                            undone,
                            int(ev.get("hint_level_used") or 0),
                            int(bool(ev.get("answer_revealed"))),
                        ),
                    )
            else:
                existing_undone = (
                    parse_valid_undone_at(existing["undone_at"]) if has_undone_col else None
                )
                if undone is not None and (existing_undone is None or undone < existing_undone):
                    cur = conn.execute(
                        """UPDATE practice_review_events SET undone_at=?
                        WHERE request_id=? AND entry_id=?""",
                        (undone, req_id, local_id),
                    )
                else:
                    continue
            if cur.rowcount:
                merged_events += 1
                if not ev_is_cram:
                    affected_entry_ids.add(local_id)

        if state_touched_entry_ids and has_undone_col and not force_overwrite:
            conn.create_function("valid_undo", 1, parse_valid_undone_at, deterministic=True)
            affected_entry_ids.update(
                row[0]
                for row in conn.execute(
                    """SELECT DISTINCT entry_id FROM practice_review_events
                WHERE valid_undo(undone_at) IS NOT NULL AND entry_id IN (SELECT value FROM json_each(?))""",
                    (json.dumps(sorted(state_touched_entry_ids)),),
                )
            )

        # Step 3: Dominant fsrs_checkpoint selection & total-order replay
        def _parse_valid_ckpt(raw_c: Any) -> dict[str, Any] | None:
            if not raw_c:
                return None
            if isinstance(raw_c, str):
                try:
                    raw_c = json.loads(raw_c)
                except ValueError:
                    return None
            if not isinstance(raw_c, dict):
                return None
            ts_v = raw_c.get("as_of_ts")
            if not isinstance(ts_v, (int, float)) or not math.isfinite(float(ts_v)):
                return None
            return raw_c

        def _ckpt_order_key(ckpt_d: dict[str, Any]) -> tuple[float, str]:
            return (float(ckpt_d.get("as_of_ts") or 0.0), str(ckpt_d.get("as_of_request_id") or ""))

        cards_with_checkpoints: set[int] = set()
        before_step3: dict[int, dict[str, Any]] = {}
        if not force_overwrite:
            for lid, st_row in existing_states.items():
                if _parse_valid_ckpt(st_row.get("fsrs_checkpoint_json")) is not None:
                    cards_with_checkpoints.add(lid)

            for entry in snapshot.get("entries") or []:
                if not isinstance(entry, dict):
                    continue
                skey = str(entry.get("sync_key") or _entry_sync_key(entry))
                lid = key_to_id.get(skey, 0)
                if lid <= 0:
                    continue
                cands: list[dict[str, Any]] = []
                local_st = existing_states.get(lid) or {}
                local_ckpt = _parse_valid_ckpt(local_st.get("fsrs_checkpoint_json"))
                if local_ckpt is not None:
                    cands.append(local_ckpt)
                for rem_cand in (
                    entry.get("fsrs_checkpoint"),
                    (entry.get("review_state") or {}).get("fsrs_checkpoint")
                    if isinstance(entry.get("review_state"), dict)
                    else None,
                ):
                    parsed_rem = _parse_valid_ckpt(rem_cand)
                    if parsed_rem is not None:
                        cands.append(parsed_rem)
                if not cands:
                    continue
                cards_with_checkpoints.add(lid)
                dom_ckpt = max(cands, key=_ckpt_order_key)
                if local_ckpt is None or _ckpt_order_key(dom_ckpt) > _ckpt_order_key(local_ckpt):
                    if lid in existing_states and lid not in before_step3:
                        before_step3[lid] = dict(existing_states[lid])
                    dom_json = json.dumps(dom_ckpt, ensure_ascii=False, separators=(",", ":"))
                    if lid in existing_states:
                        conn.execute(
                            "UPDATE practice_review_state SET fsrs_checkpoint_json = ? WHERE entry_id = ?",
                            (dom_json, lid),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO practice_review_state (
                                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                                ease, stability, difficulty, card_state, streak, lapses,
                                review_count, last_review_at, version, suspended, fsrs_checkpoint_json
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(entry_id) DO UPDATE SET
                                fsrs_checkpoint_json = excluded.fsrs_checkpoint_json
                            """,
                            (
                                lid,
                                int(bool(dom_ckpt.get("is_mistake"))),
                                float(dom_ckpt.get("first_wrong_at") or dom_ckpt["as_of_ts"]),
                                float(dom_ckpt.get("due_at") or dom_ckpt["as_of_ts"]),
                                float(dom_ckpt.get("interval_days") or 1.0),
                                float(dom_ckpt.get("ease") or 2.5),
                                dom_ckpt.get("stability"),
                                dom_ckpt.get("difficulty"),
                                str(dom_ckpt.get("card_state") or "review"),
                                int(dom_ckpt.get("streak") or 0),
                                int(dom_ckpt.get("lapses") or 0),
                                int(dom_ckpt.get("review_count") or 0),
                                dom_ckpt.get("last_review_at"),
                                max(1, int(dom_ckpt.get("review_count") or 0)),
                                int(local_st.get("suspended") or 0),
                                dom_json,
                            ),
                        )
                    affected_entry_ids.add(lid)

        # Determine all cards that have ANY event or checkpoint on either side
        cards_with_events_or_ckpts: set[int] = set(cards_with_checkpoints) | set(affected_entry_ids)
        if not force_overwrite:
            for erow in conn.execute("SELECT DISTINCT entry_id FROM practice_review_events").fetchall():
                cards_with_events_or_ckpts.add(int(erow[0]))
            for ev in snapshot.get("events") or []:
                if isinstance(ev, dict):
                    lid_ev = key_to_id.get(str(ev.get("sync_key") or ""), 0)
                    if lid_ev > 0:
                        cards_with_events_or_ckpts.add(lid_ev)

        # Ensure any card with events/checkpoints that also has an incoming remote review_state
        # runs through Step 3 deterministic replay so Step 3 is strictly authoritative over Step 4.
        if not force_overwrite:
            for lid in state_touched_entry_ids & cards_with_events_or_ckpts:
                if lid not in existing_states:
                    affected_entry_ids.add(lid)

        # SYNC-H2: Chronologically replay FSRS-6 revlog for any card with changed events/undos/checkpoints
        if affected_entry_ids and not force_overwrite:
            for lid in affected_entry_ids:
                if lid not in before_step3 and lid in existing_states:
                    before_step3[lid] = dict(existing_states[lid])
            DeterministicSyncStore._recompute_fsrs_states_unlocked(
                conn,
                affected_entry_ids,
                db_path=db_path,
            )
            after_step3 = {
                int(r["entry_id"]): dict(r)
                for r in conn.execute(
                    "SELECT * FROM practice_review_state WHERE entry_id IN (SELECT value FROM json_each(?))",
                    (json.dumps(sorted(affected_entry_ids)),),
                ).fetchall()
            }
            for lid in affected_entry_ids:
                b_row = before_step3.get(lid)
                a_row = after_step3.get(lid)
                if a_row != b_row:
                    updated_states += 1
                    if a_row is not None:
                        existing_states[lid] = a_row

        # Step 4: _state_rank restricted fallback ONLY when BOTH local and remote have 0 events and 0 checkpoints
        if not force_overwrite:
            for entry in snapshot.get("entries") or []:
                if not isinstance(entry, dict):
                    continue
                skey = str(entry.get("sync_key") or _entry_sync_key(entry))
                entry_updated = float(entry.get("updated_at") or 0.0)
                local_id = key_to_id.get(skey, 0)
                if local_id <= 0 or local_id in cards_with_events_or_ckpts:
                    continue
                remote_state = entry.get("review_state")
                if isinstance(remote_state, dict):
                    cur_state = existing_states.get(local_id)
                    if cur_state is None or _state_rank(remote_state) > _state_rank(cur_state):
                        conn.execute(
                            """
                            INSERT INTO practice_review_state (
                                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                                ease, stability, difficulty, card_state, streak, lapses,
                                review_count, last_review_at, version, suspended,
                                effective_anchor_at, last_explicit_stability, consecutive_implicit_count
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(entry_id) DO UPDATE SET
                                is_mistake = excluded.is_mistake,
                                first_wrong_at = excluded.first_wrong_at,
                                due_at = excluded.due_at,
                                interval_days = excluded.interval_days,
                                ease = excluded.ease,
                                stability = excluded.stability,
                                difficulty = excluded.difficulty,
                                card_state = excluded.card_state,
                                streak = excluded.streak,
                                lapses = excluded.lapses,
                                review_count = excluded.review_count,
                                last_review_at = excluded.last_review_at,
                                version = excluded.version,
                                suspended = excluded.suspended,
                                effective_anchor_at = COALESCE(
                                    excluded.effective_anchor_at,
                                    practice_review_state.effective_anchor_at
                                ),
                                last_explicit_stability = COALESCE(
                                    excluded.last_explicit_stability,
                                    practice_review_state.last_explicit_stability
                                ),
                                consecutive_implicit_count = CASE
                                    WHEN excluded.effective_anchor_at IS NOT NULL
                                    THEN excluded.consecutive_implicit_count
                                    ELSE practice_review_state.consecutive_implicit_count
                                END
                            """,
                            (
                                local_id,
                                int(
                                    remote_state.get("is_mistake")
                                    if remote_state.get("is_mistake") is not None
                                    else 1
                                ),
                                float(remote_state.get("first_wrong_at") or time.time()),
                                float(remote_state.get("due_at") or time.time()),
                                float(remote_state.get("interval_days") or 1.0),
                                float(remote_state.get("ease") or 2.5),
                                remote_state.get("stability"),
                                remote_state.get("difficulty"),
                                str(remote_state.get("card_state") or "review"),
                                int(remote_state.get("streak") or 0),
                                int(remote_state.get("lapses") or 0),
                                int(remote_state.get("review_count") or 0),
                                remote_state.get("last_review_at"),
                                int(remote_state.get("version") or 0),
                                int(remote_state.get("suspended") or 0),
                                remote_state.get("effective_anchor_at"),
                                remote_state.get("last_explicit_stability"),
                                int(remote_state.get("consecutive_implicit_count") or 0),
                            ),
                        )
                        existing_states[local_id] = remote_state
                        updated_states += 1

        cognitive = snapshot.get("cognition", [])
        if not isinstance(cognitive, list):
            raise ValueError("Invalid cognitive stream")
        if cognitive:
            from deeptutor.services.cognition.sync import import_cognition_delta

            for page in cognitive:
                import_cognition_delta(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    allowed_material_ids=allowed_ids,
                    payload=page,
                )
        if connection is None:
            conn.commit()

    return {
        "ok": True,
        "inserted_cards": inserted_cards,
        "updated_cards": updated_cards,
        "deleted_cards": deleted_cards,
        "updated_states": updated_states,
        "merged_events": merged_events,
        "conflicts": conflicts,
    }


def rollback_from_backup(
    db_path: Path,
    filename: str,
    *,
    backup_dir: Path | None = None,
) -> dict[str, Any]:
    """Restore FSRS states and cards from one of the local rolling pre-sync backups."""
    clean_name = Path(filename or "").name
    if not clean_name or clean_name != filename or not clean_name.startswith("pre-sync-") or not clean_name.endswith(".json.gz"):
        raise ValueError("Invalid rolling backup filename.")
    bdir = (backup_dir or default_webdav_backup_dir()).resolve()
    target = (bdir / clean_name).resolve()
    if bdir not in target.parents or not target.is_file():
        raise FileNotFoundError(f"Backup not found: {clean_name}")
    snapshot = unpack_snapshot_gzip(target.read_bytes())
    _verify_snapshot(snapshot)
    merged = merge_sync_snapshot(db_path, snapshot, force_overwrite=True)
    return {"filename": clean_name, **merged}


def _snapshot_name() -> str:
    partition = _partition()
    return f"{partition}-{SNAPSHOT_FILENAME}" if partition else SNAPSHOT_FILENAME


def _resolve_target_urls(cfg: dict[str, Any]) -> tuple[str, str]:
    allow_lan = bool(cfg.get("allow_lan_webdav", False))
    base = _validate_webdav_url(str(cfg.get("base_url") or ""), allow_lan_webdav=allow_lan)
    folder = _clean_remote_folder(str(cfg.get("remote_folder") or "Lucern"))
    folder_url = f"{base}{folder}/"
    file_url = f"{folder_url}{_snapshot_name()}"
    return folder_url, file_url


def _build_auth(cfg: dict[str, Any]) -> tuple[str, str] | None:
    user = str(cfg.get("username") or "").strip()
    pw = str(cfg.get("password") or "")
    return (user, pw) if (user or pw) else None


def _auth_error_message(base_url: str) -> str:
    if "jianguoyun.com" in (base_url or "").lower():
        return (
            "WebDAV authentication failed (401/403). For Jianguoyun, generate an App Password "
            "under Account Info -> Security Options instead of using your account login password."
        )
    return "WebDAV authentication failed (check username and app password)."


async def _request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_retries: int = 2,
    retry_base_delay: float = 0.35,
    before_send=None,
    **kwargs: Any,
) -> httpx.Response:
    """Execute a WebDAV HTTP request with bounded exponential retry on 429/503 throttling."""
    last_resp: httpx.Response | None = None
    for attempt in range(max_retries + 1):
        if before_send:
            before_send()
        resp = await client.request(method, url, **kwargs)
        last_resp = resp
        if resp.status_code in {429, 503} and attempt < max_retries:
            retry_after_raw = resp.headers.get("Retry-After") or ""
            try:
                delay = min(3.0, max(0.05, float(retry_after_raw)))
            except ValueError:
                delay = retry_base_delay * (2**attempt)
            if delay > 0:
                await asyncio.sleep(delay)
            continue
        return resp
    assert last_resp is not None
    return last_resp


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def build_webdav_pairing_bundle(
    pocket_url: str,
    *,
    override: dict[str, Any] | None = None,
    config_path: Path | None = None,
    pin: str | None = None,
    include_qr: bool = True,
) -> dict[str, Any]:
    """Build a PIN-encrypted `#tarn-pair=` URL + QR SVG for zero-typing Pocket PWA setup.

    Security invariants:
    - Uses URL hash fragment (`#tarn-pair=...`), which browsers NEVER transmit in HTTP
      requests or CDN/Cloudflare logs.
    - Encrypts WebDAV credentials with AES-256-GCM using a key derived via PBKDF2-SHA256
      (120,000 iterations) from a random 6-digit PIN displayed ONLY on the desktop screen.
    - Never embeds plaintext passwords or the PIN inside `pair_url` or `qr_svg`.
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    clean_pocket = (pocket_url or "").strip()
    parsed_pocket = urlparse(clean_pocket)
    if parsed_pocket.scheme not in {"https", "http"} or not parsed_pocket.hostname:
        raise ValueError("Pocket PWA URL must start with https:// (or http://localhost for local dev).")
    if parsed_pocket.scheme == "http" and parsed_pocket.hostname.lower() not in {"localhost", "127.0.0.1"}:
        raise ValueError("Pocket PWA URL must use https:// for security.")
    # Strip any pre-existing fragment from the base URL
    base_pocket = clean_pocket.split("#", 1)[0]

    cfg = load_webdav_config_raw(config_path=config_path)
    if override:
        for key in ("base_url", "remote_folder", "username", "preset"):
            if key in override and override[key] is not None:
                cfg[key] = override[key]
        if "allow_lan_webdav" in override and override["allow_lan_webdav"] is not None:
            cfg["allow_lan_webdav"] = bool(override["allow_lan_webdav"])
        if override.get("password") and override["password"] != PASSWORD_MASK:
            cfg["password"] = override["password"]

    allow_lan = bool(cfg.get("allow_lan_webdav", False))
    base_url = _validate_webdav_url(str(cfg.get("base_url") or ""), allow_lan_webdav=allow_lan)
    folder = _clean_remote_folder(str(cfg.get("remote_folder") or "Lucern"))
    username = str(cfg.get("username") or "").strip()
    password = str(cfg.get("password") or "")
    if not username or not password:
        raise ValueError("Save your WebDAV username and app password before generating a pairing link.")

    use_proxy = (
        str(cfg.get("preset") or "").lower() == "jianguoyun"
        or "jianguoyun.com" in base_url.lower()
    )
    pair_pin = (pin or "").strip() or f"{secrets.randbelow(1_000_000):06d}"
    if not pair_pin.isdigit() or not (6 <= len(pair_pin) <= 8):
        raise ValueError("Pairing PIN must be 6-8 digits.")

    payload = {
        "baseUrl": base_url,
        "folder": folder,
        "username": username,
        "password": password,
        "useProxy": use_proxy,
    }
    salt = os.urandom(16)
    iv = os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha256", pair_pin.encode("utf-8"), salt, PBKDF2_ITERATIONS, dklen=32)
    ciphertext = AESGCM(key).encrypt(
        iv,
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        None,
    )
    envelope = {
        "v": 1,
        "s": _b64url_encode(salt),
        "iv": _b64url_encode(iv),
        "ct": _b64url_encode(ciphertext),
    }
    token = _b64url_encode(
        json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    pair_url = f"{base_pocket}#tarn-pair={token}"

    qr_svg: str | None = None
    if include_qr:
        try:
            from .pocket_server import generate_qr_svg

            qr_svg = generate_qr_svg(pair_url) or None
        except Exception:  # noqa: BLE001
            qr_svg = None

    return {
        "ok": True,
        "pair_url": pair_url,
        "pin": pair_pin,
        "qr_svg": qr_svg,
        "use_proxy": use_proxy,
    }


async def test_webdav_connection(
    *,
    override: dict[str, Any] | None = None,
    config_path: Path | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    cfg = load_webdav_config_raw(config_path=config_path)
    if override:
        for key in ("base_url", "remote_folder", "username"):
            if key in override and override[key] is not None:
                cfg[key] = override[key]
        if "allow_lan_webdav" in override and override["allow_lan_webdav"] is not None:
            cfg["allow_lan_webdav"] = bool(override["allow_lan_webdav"])
        if override.get("password") and override["password"] != PASSWORD_MASK:
            cfg["password"] = override["password"]

    allow_lan = bool(cfg.get("allow_lan_webdav", False))
    base = _validate_webdav_url(str(cfg.get("base_url") or ""), allow_lan_webdav=allow_lan)
    auth = _build_auth(cfg)
    async with _webdav_http_client(
        base, allow_lan_webdav=allow_lan, timeout=12.0, transport=transport
    ) as client:
        resp = await _request_with_retry(
            client,
            "PROPFIND",
            base,
            headers={"Depth": "0"},
            auth=auth,
            retry_base_delay=0.0 if transport is not None else 0.35,
        )
    if resp.status_code in {200, 204, 207}:
        return {"ok": True, "status": "connected", "http_status": resp.status_code}
    if resp.status_code in {401, 403}:
        return {
            "ok": False,
            "status": "auth_error",
            "http_status": resp.status_code,
            "detail": _auth_error_message(base),
        }
    return {"ok": False, "status": "error", "http_status": resp.status_code}


def _check_binding(disk, expected):
    if (expected["scope"] != _owner_scope()
            or disk.get("scope", expected["scope"]) != expected["scope"]
            or any(disk.get(k, "") != expected[k] for k in ("generation", "round_id", "round_object"))):
        raise WebDavConflict("WebDAV target or round changed. Pull again.")


def _strong_etag(value: str) -> str:
    # A weak validator, wildcard or list of alternatives cannot protect a replacement.
    tag = value.strip()
    if not re.fullmatch(r'"[!#-~\x80-\xff]+"', tag):
        raise WebDavConflict("The remote snapshot has no strong ETag. Upload stopped.")
    return tag


def _verify_snapshot(snapshot, confirm_legacy=""):
    scope = snapshot.get("scope")
    if scope is None:
        digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
        if confirm_legacy != digest:
            raise WebDavConflict(
                f"Unscoped legacy snapshot. Verify its owner and workspace before confirming SHA256 {digest}."
            )
    elif scope != _owner_scope():
        raise WebDavConflict("WebDAV snapshot belongs to another account or workspace.")
    for name in ("entries", "events", "cognition", "deleted_sync_keys"):
        rows = snapshot.get(name, [])
        if name == "deleted_sync_keys" and isinstance(rows, dict):
            continue
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"Invalid WebDAV {name} collection")
    for count, name in (("card_count", "entries"), ("event_count", "events")):
        if count in snapshot and snapshot[count] != len(snapshot.get(name, [])):
            raise ValueError(f"Inconsistent WebDAV {count}")


def _collections(snapshot):
    return [name for name in ("entries", "events", "cognition", "deleted_sync_keys")
            if snapshot.get(name)]


def _check_empty(snapshot, remote_collections, confirm_empty):
    missing = set(remote_collections) - set(_collections(snapshot))
    if missing and not confirm_empty:
        raise WebDavConflict(
            "Empty replacement requires explicit confirmation: " + ", ".join(sorted(missing))
        )


def _object_binding(cfg):
    parts = [cfg["scope"], cfg["base_url"], cfg["remote_folder"], cfg["username"], _snapshot_name()]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _begin_webdav(db_path, config_path, generation, round_id, phase):
    target = config_path or default_webdav_config_path()
    db_key = hashlib.sha256(str(db_path.resolve()).encode()).hexdigest()
    with credential_file_lock(target):
        cfg = load_webdav_config_raw(config_path=target)
        if generation is not None and generation != cfg["generation"]:
            raise WebDavConflict("WebDAV configuration changed. Refresh and pull again.")
        if cfg["round_object"] and cfg["round_object"] != _object_binding(cfg):
            raise WebDavConflict("WebDAV object changed. Re-save settings before syncing.")
        if round_id is not None and (
            not round_id or round_id != cfg["round_id"] or db_key != cfg["round_db"]
            or cfg["last_status"] not in {"pull_ok", "remote_missing"}
        ):
            raise WebDavConflict("WebDAV pull receipt expired. Pull again.")
        change = {
            "generation": cfg["generation"] or secrets.token_hex(16),
            "round_id": secrets.token_hex(16), "round_db": db_key, "round_object": _object_binding(cfg),
            "last_status": phase, "last_round_status": "incomplete", "last_etag": "",
        }
        _save_raw_config(change, config_path=target, expected=cfg)
        return target, cfg, {**cfg, **change}


def _check_current(target, bound):
    with credential_file_lock(target):
        _check_binding(_stored_webdav(target), bound)


def _finish(target, bound, **changes):
    _save_raw_config(changes, config_path=target, expected=bound)


def _protected_merge(db_path, backup_dir, target, bound, snapshot):
    # Hold the same process/file lock used by settings publication through the local merge.
    with credential_file_lock(target):
        _check_current(target, bound)
        try:
            backup = create_rolling_backup(db_path, backup_dir=backup_dir)
        except Exception as exc:
            raise BackupUnavailable("Cannot verify a local pre-sync backup. Retry after fixing storage.") from exc
        _check_current(target, bound)
        try:
            merged = merge_sync_snapshot(db_path, snapshot)
        except AmbiguousCard as exc:
            raise WebDavConflict(str(exc)) from exc
        return backup, merged


def _check_response(response, cfg, operation, accepted):
    if response.status_code in {401, 403}:
        raise PermissionError(_auth_error_message(cfg["base_url"]))
    if response.status_code not in accepted:
        raise RuntimeError(f"WebDAV {operation} failed (HTTP {response.status_code}).")


async def _read_remote(client, url, cfg, delay, confirm_legacy):
    response = await _request_with_retry(
        client, "GET", url, auth=_build_auth(cfg), retry_base_delay=delay
    )
    if response.status_code == 404:
        return None, ""
    _check_response(response, cfg, "download", {200})
    snapshot = await asyncio.to_thread(unpack_snapshot_gzip, response.content)
    _verify_snapshot(snapshot, confirm_legacy)
    return snapshot, response.headers.get("ETag", "").strip()


async def pull_webdav_snapshot(
    db_path: Path, *, config_path: Path | None = None, backup_dir: Path | None = None,
    transport: httpx.AsyncBaseTransport | None = None, generation: str | None = None,
    confirm_legacy: str = "",
) -> dict[str, Any]:
    target, _, bound = _begin_webdav(db_path, config_path, generation, None, "pulling")
    receipt = {key: bound[key] for key in ("generation", "round_id")}
    try:
        _, url = _resolve_target_urls(bound)
        async with _webdav_http_client(
            url, allow_lan_webdav=bound["allow_lan_webdav"], timeout=20.0, transport=transport
        ) as client:
            remote, tag = await _read_remote(client, url, bound, 0 if transport else 0.35, confirm_legacy)
        if remote is None:
            _finish(target, bound, last_status="remote_missing", remote_collections=[])
            raise RemoteSnapshotMissing(**receipt)
        backup, merged = await asyncio.to_thread(
            _protected_merge, db_path, backup_dir, target, bound, remote
        )
        now = time.time()
        _finish(target, bound, last_pull_at=now, last_status="pull_ok",
                last_etag=tag, remote_collections=_collections(remote))
        return {"ok": True, "backup": backup, "pulled_at": now, **receipt, **merged}
    except RemoteSnapshotMissing:
        raise
    except Exception:
        _finish(target, bound, last_status="pull_failed", last_round_status="failed")
        raise


async def push_webdav_snapshot(
    db_path: Path, *, config_path: Path | None = None, backup_dir: Path | None = None,
    transport: httpx.AsyncBaseTransport | None = None, generation: str | None = None,
    round_id: str | None = None, confirm_empty: bool = False, confirm_legacy: str = "",
) -> dict[str, Any]:
    target, prior, bound = _begin_webdav(db_path, config_path, generation, round_id, "pushing")
    try:
        folder, url = _resolve_target_urls(bound)
        auth = _build_auth(bound)
        delay = 0.0 if transport is not None else 0.35
        snapshot = await asyncio.to_thread(export_sync_snapshot, db_path)
        async with _webdav_http_client(
            url, allow_lan_webdav=bound["allow_lan_webdav"], timeout=20.0, transport=transport
        ) as client:
            # A receipt is single-use and pinned to this DB, target generation and GET.
            # Standalone uploads with no baseline probe the exact object themselves.
            create = False
            tag = prior["last_etag"]
            remote_collections = prior["remote_collections"]
            baseline = prior["round_db"] in {"", bound["round_db"]}
            if baseline and prior["last_status"] == "remote_missing":
                create = True
            elif baseline and prior["last_status"] == "pull_ok":
                tag = _strong_etag(tag)
            elif tag and not prior["last_status"]:
                # A generation-bound, explicitly supplied CAS precondition has
                # no collection manifest. Verify the object before attempting it.
                tag = _strong_etag(tag)
                remote, observed = await _read_remote(client, url, bound, delay, confirm_legacy)
                if remote is None:
                    raise WebDavConflict("The conditional target disappeared. Pull again.")
                _strong_etag(observed)
                remote_collections = _collections(remote)
            else:
                remote, tag = await _read_remote(client, url, bound, delay, confirm_legacy)
                create = remote is None
                if remote is not None:
                    tag = _strong_etag(tag)
                    remote_collections = _collections(remote)
                    _check_empty(snapshot, remote_collections, confirm_empty)
                    if not confirm_empty:
                        await asyncio.to_thread(_protected_merge, db_path, backup_dir, target, bound, remote)
                        snapshot = await asyncio.to_thread(export_sync_snapshot, db_path)
            if create:
                _check_current(target, bound)
                made = await _request_with_retry(
                    client, "MKCOL", folder, auth=auth, max_retries=1, retry_base_delay=delay
                )
                _check_response(made, bound, "create folder", {200, 201, 204, 405})
                remote_collections = []
            for attempt in range(2):
                _check_empty(snapshot, remote_collections, confirm_empty)
                data, digest = await asyncio.to_thread(pack_snapshot_gzip, snapshot)
                condition = {"If-None-Match": "*"} if create else {"If-Match": _strong_etag(tag)}
                response = await _request_with_retry(
                    client, "PUT", url, content=data, auth=auth, retry_base_delay=delay,
                    headers={"Content-Type": "application/gzip", "X-TARN-SHA256": digest, **condition},
                    before_send=lambda: _check_current(target, bound),
                )
                if response.status_code != 412:
                    _check_response(response, bound, "upload", {200, 201, 204})
                    break
                if attempt:
                    raise WebDavConflict("Remote snapshot changed twice. Pull again.")
                remote, tag = await _read_remote(client, url, bound, delay, confirm_legacy)
                if remote is None:
                    raise WebDavConflict("Remote snapshot disappeared during upload. Pull again.")
                tag = _strong_etag(tag)
                create = False
                remote_collections = _collections(remote)
                await asyncio.to_thread(_protected_merge, db_path, backup_dir, target, bound, remote)
                snapshot = await asyncio.to_thread(export_sync_snapshot, db_path)
        now = time.time()
        completed = round_id is not None
        _finish(target, bound, last_push_at=now, last_etag=response.headers.get("ETag", ""),
                last_status="push_ok", last_sha256=digest, remote_collections=_collections(snapshot),
                last_round_status="complete" if completed else "incomplete",
                last_sync_at=now if completed else prior["last_sync_at"])
        return {
            "ok": True, "remote_file": _snapshot_name(), "bytes_uploaded": len(data),
            "card_count": snapshot["card_count"], "event_count": snapshot["event_count"],
            "sha256": digest, "pushed_at": now, "round_complete": completed,
            "generation": bound["generation"],
        }
    except Exception:
        _finish(target, bound, last_status="push_failed", last_round_status="failed")
        raise
