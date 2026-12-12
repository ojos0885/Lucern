"""On-demand offline asset/voice pack manifest, SHA-256 verification, and hardened downloader.

Packs live under the active ``model_cache`` root (``$LUCERN_MODEL_CACHE_DIR``,
``system.json["storage"]["model_cache_dir"]``, or ``{admin_workspace_root}/model_cache``),
or ``LUCERN_VOICE_PACK_CACHE_DIR`` when overridden for isolated verification, keeping the
lean desktop installer at +0 MB while exposing both v1 (``voice.py``) and v2
(``pack_manager.py`` / ``routers/local_packs.py``) contracts.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import errno
from functools import lru_cache
import hashlib
import inspect
import ipaddress
import json
import logging
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import tarfile
import threading
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit
import uuid
import zipfile

import httpx

from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.media_http import media_route, require_media_online
from deeptutor.services.model_network import ModelNetworkError, normalize_model_network
from deeptutor.utils.pinned_http import (
    DestinationRejected,
    environment_proxy,
    pinned_async_client,
    pinned_loopback_proxy_async_client,
    validate_destination,
)

logger = logging.getLogger(__name__)

DEFAULT_VOICE_PACK_ID = "kokoro-v1.1-zh-q8"
_MANIFEST_PATH = Path(__file__).resolve().with_name("local_packs.json")
_DISK_HEADROOM_BYTES = 128 * 1024 * 1024  # 128 MiB safety margin
_GGUF_HEADROOM_BYTES = 512 * 1024 * 1024  # 512 MiB safety margin for raw model packs

_ENTRY_DOMAIN_SUFFIXES: tuple[str, ...] = (
    "modelscope.cn",
    "huggingface.co",
    "hf.co",
    "hf-mirror.com",
    "github.com",
)
_CDN_EXACT_OR_SUBDOMAIN_SUFFIXES: tuple[str, ...] = (
    *_ENTRY_DOMAIN_SUFFIXES,
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)
_CDN_SUBDOMAIN_ONLY_SUFFIXES: tuple[str, ...] = (
    ".aliyuncs.com",
    ".modelscope.cn",
    ".hf.co",
    ".huggingface.co",
)
_ALLOWED_VOICE_PACK_SUFFIXES: tuple[str, ...] = _ENTRY_DOMAIN_SUFFIXES

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECT_HOPS = 5
_TAR_EXTRACTED_DOMAINS = frozenset({"audio_briefings", "whiteboard_audio"})
_ARCHIVE_FORMATS = frozenset({"none", "tar", "zip"})
_DEFAULT_MAX_ZIP_RATIO = 20.0
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

DOMAIN_ALIASES: dict[str, str] = {
    "local_ocr": "ocr_formula",
    "ocr_formula": "ocr_formula",
    "local_asr": "asr_lecture",
    "asr_lecture": "asr_lecture",
    "voice_tts": "voice_tts",
    "voice": "voice_tts",
}

PACK_ID_ALIASES: dict[str, str] = {
    "rapid-latex-ocr-onnx-v1": "ocr-umi-rapid-v1",
}

_STATE_LOCK = threading.RLock()
_RUNTIME_STATES: dict[str, dict[str, Any]] = {}
_ACTIVE_TASKS: dict[str, asyncio.Task[None]] = {}
_CANCEL_EVENTS: dict[str, asyncio.Event] = {}
_UNLOAD_HOOKS: dict[str, list[Callable[[str], Any]]] = {}


def normalize_asset_domain(asset_domain: str) -> str:
    clean = str(asset_domain or "").strip().lower()
    return DOMAIN_ALIASES.get(clean, clean)


def register_pack_unload_hook(asset_domain: str, fn: Callable[[str], Any]) -> None:
    """Register a sync or async unload callback invoked before uninstalling a pack in *asset_domain*."""
    norm = normalize_asset_domain(asset_domain)
    if not norm:
        raise ValueError("asset_domain must not be empty")
    with _STATE_LOCK:
        hooks = _UNLOAD_HOOKS.setdefault(norm, [])
        if fn not in hooks:
            hooks.append(fn)


def unregister_pack_unload_hook(asset_domain: str, fn: Callable[[str], Any]) -> None:
    """Remove a previously registered unload callback for *asset_domain*."""
    norm = normalize_asset_domain(asset_domain)
    with _STATE_LOCK:
        hooks = _UNLOAD_HOOKS.get(norm)
        if not hooks:
            return
        try:
            hooks.remove(fn)
        except ValueError:
            pass


@lru_cache(maxsize=1)
def _load_pack_catalog() -> dict[str, dict[str, Any]]:
    raw = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
    packs = raw.get("packs") or []
    return {str(p["pack_id"]): p for p in packs if isinstance(p, dict) and p.get("pack_id")}


def resolve_pack_id(pack_id: str) -> str:
    """Resolve canonical pack_id from PACK_ID_ALIASES or manifest ``aliases``."""
    clean = str(pack_id or "").strip()
    if not clean:
        return clean
    if clean in PACK_ID_ALIASES:
        return PACK_ID_ALIASES[clean]
    catalog = _load_pack_catalog()
    if clean in catalog:
        return clean
    for pid, spec in catalog.items():
        aliases = spec.get("aliases") or []
        if clean in aliases:
            return pid
    return clean


def voice_pack_cache_root() -> Path:
    override = os.environ.get("LUCERN_VOICE_PACK_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    from deeptutor.services.asset_path_resolver import get_active_model_cache_root

    return get_active_model_cache_root() / "voice"


def _strip_model_cache_prefix(rel_path: Path) -> Path | None:
    if rel_path.parts and rel_path.parts[0].lower() == "model_cache":
        if len(rel_path.parts) > 1:
            return Path(*rel_path.parts[1:])
        return None
    return rel_path


def pack_install_dir(pack_id: str) -> Path:
    pack_id = resolve_pack_id(pack_id)
    catalog = _load_pack_catalog()
    if pack_id not in catalog:
        raise ValueError(f"Unknown local voice pack: {pack_id!r}")
    spec = catalog[pack_id]
    # Also allow pointing LUCERN_VOICE_PACK_CACHE_DIR directly at a pre-populated single pack folder
    override = os.environ.get("LUCERN_VOICE_PACK_CACHE_DIR", "").strip()
    if override:
        direct = Path(override).expanduser()
        if (
            pack_id == DEFAULT_VOICE_PACK_ID
            and (direct / "onnx" / "model_quantized.onnx").is_file()
            and (direct / "tokenizer.json").is_file()
        ):
            return direct
        return voice_pack_cache_root() / pack_id

    from deeptutor.services.asset_path_resolver import (
        _candidate_model_cache_roots,
        validate_safe_relpath,
    )

    install_dir_rel = str(spec.get("install_dir_rel") or "").strip()
    rel_path = (
        validate_safe_relpath(install_dir_rel, field_name="install_dir_rel")
        if install_dir_rel
        else validate_safe_relpath(f"model_cache/{pack_id}", field_name="install_dir_rel")
    )
    sub_rel = _strip_model_cache_prefix(rel_path)

    model_cache_roots = _candidate_model_cache_roots()
    if model_cache_roots:
        for root in model_cache_roots:
            for variant in ([sub_rel, rel_path] if sub_rel is not None else [rel_path]):
                if variant is None:
                    continue
                cand = (root / variant).resolve()
                if not cand.is_relative_to(root):
                    raise ValueError(f"install_dir_rel escapes model_cache root: {install_dir_rel!r}")
                if cand.exists():
                    return cand

        primary_root = model_cache_roots[0]
        target_rel = sub_rel if sub_rel is not None else rel_path
        candidate = (primary_root / target_rel).resolve()
        if not candidate.is_relative_to(primary_root):
            raise ValueError(f"install_dir_rel escapes model_cache root: {install_dir_rel!r}")
        return candidate

    if install_dir_rel:
        from deeptutor.multi_user.paths import get_admin_path_service

        base = get_admin_path_service().workspace_root.resolve()
        candidate = (base / rel_path).resolve()
        if not candidate.is_relative_to(base):
            raise ValueError(f"install_dir_rel escapes workspace_root: {install_dir_rel!r}")
        return candidate

    return voice_pack_cache_root() / pack_id


def get_pack_spec(pack_id: str = DEFAULT_VOICE_PACK_ID) -> dict[str, Any]:
    pack_id = resolve_pack_id(pack_id)
    catalog = _load_pack_catalog()
    if pack_id not in catalog:
        raise ValueError(f"Unknown local voice pack: {pack_id!r}")
    return deepcopy(catalog[pack_id])


def _effective_archive_format(spec: dict[str, Any]) -> str:
    raw = str(spec.get("archive_format") or "").strip().lower()
    if raw in _ARCHIVE_FORMATS:
        return raw
    if str(spec.get("asset_domain") or "").strip().lower() in _TAR_EXTRACTED_DOMAINS:
        return "tar"
    return "none"


def _project_v1_file_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "relative_path": str(entry.get("relative_path") or ""),
        "size_bytes": int(entry.get("size_bytes") or 0),
        "sha256": str(entry.get("sha256") or ""),
    }


def _project_v1_pack_dict(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": int(raw.get("schema_version", 1)),
        "asset_domain": str(raw.get("asset_domain", "voice_tts")),
        "pack_id": str(raw["pack_id"]),
        "display_name": deepcopy(raw.get("display_name") or {"zh": "", "en": ""}),
        "engine": str(raw.get("engine") or ""),
        "license_spdx": str(raw.get("license_spdx") or ""),
        "gpl_free_verified": bool(raw.get("gpl_free_verified", True)),
        "revision": str(raw.get("revision") or ""),
        "source_repo": str(raw.get("source_repo") or ""),
        "mirrors": [str(m) for m in (raw.get("mirrors") or [])],
        "total_bytes": int(raw.get("total_bytes") or 0),
        "min_ram_gb": int(raw.get("min_ram_gb") or 8),
        "sample_rate": int(raw.get("sample_rate") or 24000),
        "languages": [str(lang) for lang in (raw.get("languages") or [])],
        "voices": deepcopy(raw.get("voices") or []),
        "files": [_project_v1_file_entry(f) for f in (raw.get("files") or [])],
        "install_dir_rel": str(raw.get("install_dir_rel") or ""),
        "runtime_state": deepcopy(raw["runtime_state"]),
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _verified_marker(pack_dir: Path) -> Path:
    return pack_dir / ".verified.json"


def _clear_verified_marker(pack_dir: Path) -> None:
    try:
        _verified_marker(pack_dir).unlink(missing_ok=True)
    except OSError:
        pass


def _validate_archive_member_path(raw_name: str, dest_root: Path, *, is_dir: bool) -> Path | None:
    text = str(raw_name or "")
    if "\x00" in text:
        raise ValueError(f"Unsafe archive member null byte: {raw_name!r}")
    cleaned = text.strip()
    if (
        not cleaned
        or cleaned.startswith(("/", "\\"))
        or _WINDOWS_DRIVE_RE.match(cleaned)
        or PurePosixPath(cleaned).is_absolute()
        or PureWindowsPath(cleaned).is_absolute()
    ):
        raise ValueError(f"Unsafe archive member absolute/drive path: {raw_name!r}")

    parts = [p for p in re.split(r"[\\/]+", cleaned) if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError(f"Unsafe archive member traversal '..': {raw_name!r}")
    if not parts:
        if is_dir:
            return None
        raise ValueError(f"Empty archive member path: {raw_name!r}")

    target = dest_root.joinpath(*parts).resolve()
    if not target.is_relative_to(dest_root):
        raise ValueError(f"Archive member escapes destination root: {raw_name!r}")
    return target


def safe_extract_tar(tar_path: Path, dest_dir: Path) -> list[Path]:
    """TarSlip-safe extraction of regular files from *tar_path* into *dest_dir*."""
    src_tar = Path(tar_path)
    if not src_tar.is_file():
        raise FileNotFoundError(f"Tar archive not found: {src_tar}")
    dest_root = Path(dest_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)

    validated: list[tuple[tarfile.TarInfo, Path]] = []
    with tarfile.open(src_tar, "r:*") as tf:
        for member in tf.getmembers():
            if (
                member.issym()
                or member.islnk()
                or member.ischr()
                or member.isblk()
                or member.isfifo()
                or member.isdev()
            ):
                raise ValueError(f"Unsafe tar member link/device rejected: {member.name!r}")
            if not (member.isdir() or member.isreg()):
                raise ValueError(f"Unsupported tar member type rejected: {member.name!r}")

            target = _validate_archive_member_path(
                member.name, dest_root, is_dir=member.isdir()
            )
            if target is None:
                continue
            validated.append((member, target))

        extracted_files: list[Path] = []
        for member, target in validated:
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            reader = tf.extractfile(member)
            if reader is None:
                raise ValueError(f"Failed to read regular tar member: {member.name!r}")
            tmp_target = target.with_name(f".{target.name}.tmp")
            try:
                with reader, tmp_target.open("wb") as out_fh:
                    shutil.copyfileobj(reader, out_fh, length=1024 * 1024)
                os.replace(tmp_target, target)
            except Exception:
                tmp_target.unlink(missing_ok=True)
                raise
            extracted_files.append(target)

    return extracted_files


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    max_extracted_bytes: int | None = None,
    max_ratio: float = _DEFAULT_MAX_ZIP_RATIO,
) -> list[Path]:
    """ZipSlip-, symlink-, and zip-bomb-safe extraction into *dest_dir*."""
    src_zip = Path(zip_path)
    if not src_zip.is_file():
        raise FileNotFoundError(f"Zip archive not found: {src_zip}")
    dest_root = Path(dest_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)

    validated: list[tuple[zipfile.ZipInfo, Path]] = []
    declared_total = 0
    compressed_total = 0

    with zipfile.ZipFile(src_zip, "r") as zf:
        for info in zf.infolist():
            unix_mode = (int(info.external_attr) >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise ValueError(f"Unsafe zip symlink rejected: {info.filename!r}")
            if unix_mode not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError(f"Unsupported zip member type rejected: {info.filename!r}")

            is_dir = info.is_dir()
            target = _validate_archive_member_path(info.filename, dest_root, is_dir=is_dir)
            if target is None:
                continue

            if not is_dir:
                uncomp = int(info.file_size)
                comp = int(info.compress_size)
                if uncomp < 0 or comp < 0:
                    raise ValueError(f"Negative zip entry size rejected: {info.filename!r}")
                if uncomp > 4096 and (uncomp / max(1, comp)) > max_ratio:
                    raise ValueError(
                        f"Zip bomb ratio rejected ({uncomp}/{comp} > {max_ratio}x): {info.filename!r}"
                    )
                declared_total += uncomp
                compressed_total += comp
                if max_extracted_bytes is not None and declared_total > max_extracted_bytes:
                    raise ValueError(
                        f"Zip extracted size exceeds max_extracted_bytes "
                        f"({declared_total} > {max_extracted_bytes})"
                    )
            validated.append((info, target))

        if declared_total > 4096 and (declared_total / max(1, compressed_total)) > max_ratio:
            raise ValueError(
                f"Zip total compression ratio rejected ({declared_total}/{compressed_total} > {max_ratio}x)"
            )

        extracted_files: list[Path] = []
        actual_total_written = 0
        for info, target in validated:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp_target = target.with_name(f".{target.name}.tmp")
            entry_limit = max(int(info.file_size), 1) * 2
            entry_written = 0
            try:
                with zf.open(info, "r") as reader, tmp_target.open("wb") as out_fh:
                    while True:
                        chunk = reader.read(262_144)
                        if not chunk:
                            break
                        entry_written += len(chunk)
                        actual_total_written += len(chunk)
                        if entry_written > entry_limit:
                            raise ValueError(f"Zip entry exceeded declared size: {info.filename!r}")
                        if (
                            max_extracted_bytes is not None
                            and actual_total_written > max_extracted_bytes
                        ):
                            raise ValueError(
                                f"Zip actual extracted bytes exceeded limit ({max_extracted_bytes})"
                            )
                        out_fh.write(chunk)
                os.replace(tmp_target, target)
                if os.name != "nt" and ((int(info.external_attr) >> 16) & 0o111):
                    current_mode = target.stat().st_mode & 0o777
                    os.chmod(target, current_mode | 0o755)
            except Exception:
                tmp_target.unlink(missing_ok=True)
                raise
            extracted_files.append(target)

    return extracted_files


def normalize_audio_relpath(relpath: str) -> str:
    """Normalize a relative ``.opus`` path to clean POSIX slashes without traversal."""
    text = str(relpath or "")
    if "\x00" in text:
        raise ValueError("Unsafe audio relpath: null byte not allowed.")
    cleaned = text.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    if not cleaned:
        raise ValueError("Empty audio relpath is not allowed.")
    if _WINDOWS_DRIVE_RE.match(cleaned):
        raise ValueError(f"Unsafe audio relpath drive prefix: {relpath!r}")
    parts = [p for p in cleaned.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Unsafe audio relpath traversal: {relpath!r}")
    return "/".join(parts)


def resolve_audio_clip_candidates(
    *,
    subject_id: str = "",
    topic_id: str = "",
    course_id: str = "",
    kc_id: str = "",
    unit_id: str = "",
    frame_index: int | None = None,
    lang: str = "zh",
) -> list[str]:
    """Return ordered candidate relative ``.opus`` paths across all 4 naming conventions."""
    sid = str(subject_id or "").strip()
    tid = str(topic_id or "").strip()
    cid = str(course_id or "").strip()
    kid = str(kc_id or "").strip()
    uid = str(unit_id or "").strip()
    clean_lang = str(lang or "zh").strip() or "zh"

    candidates: list[str] = []

    def _push(raw: str) -> None:
        norm = normalize_audio_relpath(raw)
        if norm not in candidates:
            candidates.append(norm)

    # Rule 2: whiteboard frames {subject_id}/{topic_id}_f{idx}_{lang}.opus and {topic_id}_f{idx}_{lang}.opus
    if tid and frame_index is not None:
        if sid:
            _push(f"{sid}/{tid}_f{frame_index}_{clean_lang}.opus")
        _push(f"{tid}_f{frame_index}_{clean_lang}.opus")

    # Rule 3: international {course_id}/{kc_id}_f{idx}_{lang}.opus (and intl/ / intl_en/ prefixes)
    if cid and kid and frame_index is not None:
        _push(f"{cid}/{kid}_f{frame_index}_{clean_lang}.opus")
        _push(f"intl/{cid}/{kid}_f{frame_index}_{clean_lang}.opus")
        _push(f"intl_en/{kid}_f{frame_index}_{clean_lang}.opus")
    elif kid and frame_index is not None:
        if sid:
            _push(f"{sid}/{kid}_f{frame_index}_{clean_lang}.opus")
        _push(f"{kid}_f{frame_index}_{clean_lang}.opus")
        _push(f"intl_en/{kid}_f{frame_index}_{clean_lang}.opus")

    # Rule 1: pre-baked briefing {subject_id}_{topic_id}_{lang}.opus
    if sid and tid:
        _push(f"{sid}_{tid}_{clean_lang}.opus")
        _push(f"{sid}/{sid}_{tid}_{clean_lang}.opus")
    elif tid:
        _push(f"{tid}_{clean_lang}.opus")

    # Rule 4: unit-level briefing {unit_id}_{lang}.opus
    if uid:
        _push(f"{uid}_{clean_lang}.opus")
        if sid:
            _push(f"{sid}/{uid}_{clean_lang}.opus")

    return candidates


def resolve_audio_clip_path(base_dir: Path, **kwargs: Any) -> Path | None:
    """Resolve the first existing ``.opus`` file under *base_dir* using all 4 naming rules."""
    base = Path(base_dir).resolve()
    if not base.is_dir():
        return None
    for rel in resolve_audio_clip_candidates(**kwargs):
        candidate = (base / rel).resolve()
        if not candidate.is_relative_to(base):
            raise ValueError(f"Audio clip path escapes base_dir: {rel!r}")
        if candidate.is_file():
            return candidate
    return None


def extract_tar_pack(pack_id: str, *, remove_tars: bool = False) -> list[Path]:
    """Verify a ``.tar``-packed asset pack and TarSlip-safely extract its contents."""
    spec = get_pack_spec(pack_id)
    pack_dir = pack_install_dir(pack_id)
    ok, err = verify_local_voice_pack(pack_id)
    if not ok:
        raise ValueError(f"Cannot extract unverified pack {pack_id!r}: {err}")

    extracted: list[Path] = []
    tar_targets: list[Path] = []
    for entry in spec.get("files") or []:
        rel = str(entry["relative_path"])
        target = (pack_dir / rel).resolve()
        if not target.is_relative_to(pack_dir.resolve()):
            raise ValueError(f"Pack file escapes pack_dir: {rel!r}")
        if target.is_file() and target.suffix.lower() in {".tar", ".tgz"}:
            tar_targets.append(target)
            extracted.extend(safe_extract_tar(target, pack_dir))

    if remove_tars:
        for tar_file in tar_targets:
            tar_file.unlink(missing_ok=True)

    now_iso = datetime.now(timezone.utc).isoformat()
    atomic_write_json(
        _verified_marker(pack_dir),
        {
            "pack_id": pack_id,
            "revision": spec.get("revision"),
            "verified_at": now_iso,
            "extracted": True,
            "extracted_source_bytes": int(spec.get("total_bytes") or 0),
            "extracted_files_count": len(extracted),
        },
    )
    _set_runtime_state(
        pack_id,
        status="ready",
        downloaded_bytes=int(spec.get("total_bytes") or 0),
        verified_at=now_iso,
        error_code=None,
    )
    return extracted


def _verify_entrypoint(spec: dict[str, Any], pack_dir: Path) -> bool:
    entrypoint_rel = str(spec.get("entrypoint_rel") or "").strip()
    if not entrypoint_rel:
        return True
    from deeptutor.services.asset_path_resolver import validate_safe_relpath

    safe_entry = validate_safe_relpath(entrypoint_rel, field_name="entrypoint_rel")
    entry_path = (pack_dir / safe_entry).resolve()
    if not entry_path.is_relative_to(pack_dir.resolve()) or not entry_path.is_file():
        return False
    expected_entry_sha = str(spec.get("entrypoint_sha256") or "").strip().lower()
    if expected_entry_sha and _SHA256_HEX_RE.fullmatch(expected_entry_sha):
        if _sha256_file(entry_path).lower() != expected_entry_sha:
            return False
    return True


def extract_zip_pack(
    pack_id: str,
    *,
    remove_archives: bool = True,
    skip_verify: bool = False,
) -> list[Path]:
    """Verify a ``.zip``-packed asset/engine pack and extract safely into *pack_dir*."""
    spec = get_pack_spec(pack_id)
    pack_dir = pack_install_dir(pack_id)
    if not skip_verify:
        ok, err = verify_local_voice_pack(pack_id)
        if not ok:
            raise ValueError(f"Cannot extract unverified zip pack {pack_id!r}: {err}")

    max_extracted = spec.get("max_extracted_bytes")
    max_extracted_int = int(max_extracted) if max_extracted is not None else None
    extracted: list[Path] = []
    zip_targets: list[Path] = []
    for entry in spec.get("files") or []:
        rel = str(entry["relative_path"])
        target = (pack_dir / rel).resolve()
        if not target.is_relative_to(pack_dir.resolve()):
            raise ValueError(f"Pack file escapes pack_dir: {rel!r}")
        if target.is_file() and target.suffix.lower() == ".zip":
            zip_targets.append(target)
            extracted.extend(
                safe_extract_zip(target, pack_dir, max_extracted_bytes=max_extracted_int)
            )

    if not _verify_entrypoint(spec, pack_dir):
        entrypoint_rel = str(spec.get("entrypoint_rel") or "")
        raise ValueError(f"missing_or_invalid_entrypoint:{entrypoint_rel}")

    if remove_archives:
        for zf_path in zip_targets:
            zf_path.unlink(missing_ok=True)

    now_iso = datetime.now(timezone.utc).isoformat()
    atomic_write_json(
        _verified_marker(pack_dir),
        {
            "pack_id": pack_id,
            "revision": spec.get("revision"),
            "verified_at": now_iso,
            "extracted": True,
            "entrypoint_rel": str(spec.get("entrypoint_rel") or ""),
            "extracted_source_bytes": int(spec.get("total_bytes") or 0),
            "extracted_files_count": len(extracted),
        },
    )
    _set_runtime_state(
        pack_id,
        status="ready",
        downloaded_bytes=int(spec.get("total_bytes") or 0),
        verified_at=now_iso,
        error_code=None,
    )
    return extracted


def _has_extracted_opus_payload(pack_dir: Path) -> bool:
    if not pack_dir.is_dir():
        return False
    try:
        return next(pack_dir.rglob("*.opus"), None) is not None
    except OSError:
        return False


def _is_extracted_pack_ready(spec: dict[str, Any], pack_dir: Path, meta: dict[str, Any]) -> bool:
    if meta.get("pack_id") != spec.get("pack_id") or meta.get("revision") != spec.get("revision"):
        return False
    if meta.get("extracted") is not True:
        return False
    archive_fmt = _effective_archive_format(spec)
    if archive_fmt not in {"tar", "zip"} and spec.get("asset_domain") not in _TAR_EXTRACTED_DOMAINS:
        return False
    if spec.get("entrypoint_rel"):
        return _verify_entrypoint(spec, pack_dir)
    if spec.get("asset_domain") in _TAR_EXTRACTED_DOMAINS:
        return _has_extracted_opus_payload(pack_dir)
    try:
        return any(p.is_file() and p.name != ".verified.json" for p in pack_dir.rglob("*"))
    except OSError:
        return False


def _candidate_pack_artifact_dirs(
    pack_id: str,
    spec: dict[str, Any],
    *,
    search_dirs: list[Path] | None = None,
) -> list[Path]:
    """Collect safe candidate directories where local pack weights may reside."""
    candidates: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path | None) -> None:
        if p is None:
            return
        try:
            resolved = Path(p).expanduser().resolve()
        except OSError:
            return
        if resolved not in seen:
            seen.add(resolved)
            candidates.append(resolved)

    for extra in search_dirs or []:
        _add(extra)

    _add(pack_install_dir(pack_id))

    override = os.environ.get("LUCERN_VOICE_PACK_CACHE_DIR", "").strip()
    if override:
        base_override = Path(override).expanduser()
        _add(base_override / pack_id)
        for alias in spec.get("aliases") or []:
            _add(base_override / str(alias))
        _add(base_override)

    from deeptutor.services.asset_path_resolver import (
        _candidate_model_cache_roots,
        _candidate_runtime_homes,
        validate_safe_relpath,
    )

    install_dir_rel = str(spec.get("install_dir_rel") or "").strip()
    if install_dir_rel:
        rel_path = validate_safe_relpath(install_dir_rel, field_name="install_dir_rel")
        sub_rel = _strip_model_cache_prefix(rel_path)
        for root in _candidate_model_cache_roots():
            for variant in ([sub_rel, rel_path] if sub_rel is not None else [rel_path]):
                if variant is not None:
                    _add(root / variant)
            for alias in spec.get("aliases") or []:
                safe_alias = validate_safe_relpath(str(alias), field_name="alias")
                if sub_rel is not None and len(sub_rel.parts) >= 2:
                    _add(root / sub_rel.parts[0] / safe_alias)
                _add(root / safe_alias)
        for home in _candidate_runtime_homes(None):
            _add(home / rel_path)

    return candidates


def _find_first_matching_file(roots: list[Path], patterns: tuple[str, ...]) -> Path | None:
    for root in roots:
        if not root.is_dir():
            continue
        for pat in patterns:
            if "*" in pat or "?" in pat:
                matches = sorted(p for p in root.glob(pat) if p.is_file() and p.stat().st_size > 0)
                if matches:
                    return matches[0]
            else:
                cand = root / pat
                if cand.is_file() and cand.stat().st_size > 0:
                    return cand
    return None


def _detect_artifacts_in_dir(pack_id: str, spec: dict[str, Any], pack_dir: Path) -> dict[str, Any]:
    """Inspect *pack_dir* for real unmanifested pack artifacts without weakening SHA-256 packs."""
    search_roots = [pack_dir]
    onnx_sub = pack_dir / "onnx"
    if onnx_sub.is_dir():
        search_roots.append(onnx_sub)

    domain = normalize_asset_domain(str(spec.get("asset_domain") or ""))
    artifacts: dict[str, str] = {}
    missing: list[str] = []
    installed = False

    if pack_id == "ocr-umi-rapid-v1" or domain == "ocr_formula":
        encoder = _find_first_matching_file(search_roots, ("encoder.onnx", "*encoder*.onnx"))
        decoder = _find_first_matching_file(search_roots, ("decoder.onnx", "*decoder*.onnx"))
        single_model = _find_first_matching_file(
            search_roots, ("rapid_latex_ocr.onnx", "model.onnx", "model_quantized.onnx")
        )
        tokenizer = _find_first_matching_file(search_roots, ("tokenizer.json", "vocab.json", "tokens.txt"))
        resizer = _find_first_matching_file(search_roots, ("image_resizer.onnx",))
        if encoder:
            artifacts["encoder"] = str(encoder)
        if decoder:
            artifacts["decoder"] = str(decoder)
        if single_model:
            artifacts["model"] = str(single_model)
        if tokenizer:
            artifacts["tokenizer"] = str(tokenizer)
        if resizer:
            artifacts["image_resizer"] = str(resizer)
        has_split = bool(encoder and decoder and tokenizer)
        has_single = bool(single_model and tokenizer)
        installed = has_split or has_single
        if not installed:
            if not (encoder or single_model):
                missing.append("encoder.onnx")
            if encoder and not decoder:
                missing.append("decoder.onnx")
            if not tokenizer:
                missing.append("tokenizer.json")
    elif pack_id == "sensevoice-small-int8-onnx" or domain == "asr_lecture":
        asr_model = _find_first_matching_file(
            search_roots,
            (
                "sensevoice-small-int8.onnx",
                "model.int8.onnx",
                "model_quant.onnx",
                "model_quantized.onnx",
                "sensevoice*.onnx",
                "model.onnx",
            ),
        )
        if asr_model and "silero" in asr_model.name.lower():
            asr_model = None
        vad_model = _find_first_matching_file(
            search_roots,
            ("silero_vad_v5.onnx", "silero_vad.onnx", "silero*.onnx"),
        )
        tokens = _find_first_matching_file(
            search_roots,
            ("tokens.txt", "tokens.json", "tokenizer.json", "vocab.json"),
        )
        cmvn = _find_first_matching_file(search_roots, ("am.mvn", "cmvn.json"))
        if asr_model:
            artifacts["asr_model"] = str(asr_model)
        else:
            missing.append("sensevoice-small-int8.onnx")
        if vad_model:
            artifacts["vad_model"] = str(vad_model)
        else:
            missing.append("silero_vad_v5.onnx")
        if tokens:
            artifacts["tokens"] = str(tokens)
        if cmvn:
            artifacts["cmvn"] = str(cmvn)
        installed = bool(asr_model and vad_model)
    elif pack_id == "qwen3-tts-12hz-0.6b" or (domain == "voice_tts" and not spec.get("files")):
        weight_files: list[Path] = []
        for root in search_roots:
            if not root.is_dir():
                continue
            for pat in ("*.onnx", "*.safetensors"):
                weight_files.extend(
                    sorted(p for p in root.glob(pat) if p.is_file() and p.stat().st_size > 0)
                )
        config_file = _find_first_matching_file(search_roots, ("config.json",))
        tokenizer_file = _find_first_matching_file(search_roots, ("tokenizer.json", "vocab.json"))
        if weight_files:
            artifacts["model"] = str(weight_files[0])
            for wf in weight_files:
                artifacts.setdefault(wf.stem, str(wf))
        else:
            missing.append("qwen3-tts-12hz-0.6b/*.onnx|*.safetensors")
        if config_file:
            artifacts["config"] = str(config_file)
        if tokenizer_file:
            artifacts["tokenizer"] = str(tokenizer_file)
        installed = bool(weight_files)
    else:
        for root in search_roots:
            if not root.is_dir():
                continue
            for p in sorted(root.iterdir()):
                if p.is_file() and p.name != ".verified.json" and p.stat().st_size > 0:
                    artifacts[p.name] = str(p)
        installed = bool(artifacts)

    total_bytes = 0
    seen_paths: set[str] = set()
    for p_str in artifacts.values():
        if p_str in seen_paths:
            continue
        seen_paths.add(p_str)
        try:
            total_bytes += Path(p_str).stat().st_size
        except OSError:
            pass

    return {
        "installed": installed,
        "pack_dir": str(pack_dir),
        "artifacts": artifacts,
        "missing": missing,
        "total_bytes": total_bytes,
    }


def detect_local_pack_artifacts(
    pack_id: str,
    *,
    search_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Detect real on-disk artifacts for *pack_id* (supports aliases and ``files: []`` packs).

    For manifest-populated packs (``files`` non-empty), SHA-256 verification via
    :func:`verify_local_voice_pack` / :func:`_compute_disk_state` remains mandatory.
    """
    canon_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(canon_id)
    files = spec.get("files") or []
    candidate_dirs = _candidate_pack_artifact_dirs(canon_id, spec, search_dirs=search_dirs)

    if files:
        pack_dir = candidate_dirs[0] if candidate_dirs else pack_install_dir(canon_id)
        artifacts: dict[str, str] = {}
        missing: list[str] = []
        total_bytes = 0
        for entry in files:
            rel = str(entry.get("relative_path") or "").strip()
            if not rel:
                continue
            target = pack_dir / rel
            if target.is_file():
                artifacts[rel] = str(target)
                total_bytes += target.stat().st_size
            else:
                missing.append(rel)
        return {
            "pack_id": canon_id,
            "requested_pack_id": pack_id,
            "asset_domain": normalize_asset_domain(str(spec.get("asset_domain") or "")),
            "installed": bool(files) and not missing,
            "requires_sha256_verification": True,
            "pack_dir": str(pack_dir),
            "artifacts": artifacts,
            "missing": missing,
            "total_bytes": total_bytes,
        }

    best_miss: dict[str, Any] | None = None
    for cand_dir in candidate_dirs:
        probe = _detect_artifacts_in_dir(canon_id, spec, cand_dir)
        if probe["installed"]:
            return {
                "pack_id": canon_id,
                "requested_pack_id": pack_id,
                "asset_domain": normalize_asset_domain(str(spec.get("asset_domain") or "")),
                "installed": True,
                "requires_sha256_verification": False,
                "pack_dir": probe["pack_dir"],
                "artifacts": probe["artifacts"],
                "missing": [],
                "total_bytes": probe["total_bytes"],
            }
        if best_miss is None or len(probe["artifacts"]) > len(best_miss["artifacts"]):
            best_miss = probe

    miss = best_miss or {
        "pack_dir": str(candidate_dirs[0]) if candidate_dirs else "",
        "artifacts": {},
        "missing": [],
        "total_bytes": 0,
    }
    return {
        "pack_id": canon_id,
        "requested_pack_id": pack_id,
        "asset_domain": normalize_asset_domain(str(spec.get("asset_domain") or "")),
        "installed": False,
        "requires_sha256_verification": False,
        "pack_dir": miss["pack_dir"],
        "artifacts": miss["artifacts"],
        "missing": miss["missing"],
        "total_bytes": miss["total_bytes"],
    }


def _compute_disk_state(pack_id: str) -> dict[str, Any]:
    pack_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(pack_id)
    pack_dir = pack_install_dir(pack_id)
    files = spec.get("files") or []
    downloaded = 0
    all_present = bool(files)
    size_mismatch = False

    for entry in files:
        rel = str(entry["relative_path"])
        target = pack_dir / rel
        part = pack_dir / f"{rel}.part"
        expected_size = int(entry.get("size_bytes") or 0)
        if target.is_file():
            sz = target.stat().st_size
            downloaded += sz
            if expected_size > 0 and sz != expected_size:
                size_mismatch = True
        else:
            all_present = False
            if part.is_file():
                downloaded += part.stat().st_size

    marker = _verified_marker(pack_dir)
    verified_at: str | None = None
    marker_meta: dict[str, Any] = {}
    marker_extracted_bytes = 0
    if marker.is_file():
        try:
            meta = json.loads(marker.read_text(encoding="utf-8"))
            if isinstance(meta, dict) and meta.get("revision") == spec.get("revision") and meta.get("pack_id") == pack_id:
                marker_meta = meta
                verified_at = meta.get("verified_at")
                marker_extracted_bytes = int(meta.get("extracted_source_bytes") or 0)
        except (OSError, ValueError):
            marker_meta = {}

    if size_mismatch:
        return {
            "status": "corrupted",
            "downloaded_bytes": downloaded,
            "verified_at": None,
            "error_code": "size_mismatch",
        }
    if all_present and _verify_entrypoint(spec, pack_dir):
        return {
            "status": "ready",
            "downloaded_bytes": downloaded,
            "verified_at": verified_at,
            "error_code": None,
        }
    if marker_meta and _is_extracted_pack_ready(spec, pack_dir, marker_meta):
        return {
            "status": "ready",
            "downloaded_bytes": marker_extracted_bytes or int(spec.get("total_bytes") or 0),
            "verified_at": verified_at,
            "error_code": None,
        }
    if not files and normalize_asset_domain(str(spec.get("asset_domain") or "")) in {
        "ocr_formula",
        "asr_lecture",
        "voice_tts",
    }:
        detected = detect_local_pack_artifacts(pack_id)
        if detected.get("installed"):
            return {
                "status": "ready",
                "downloaded_bytes": int(detected.get("total_bytes") or 0),
                "verified_at": None,
                "error_code": None,
            }
    return {
        "status": "not_installed",
        "downloaded_bytes": downloaded,
        "verified_at": None,
        "error_code": None,
    }


def is_local_voice_pack_ready(pack_id: str = DEFAULT_VOICE_PACK_ID) -> bool:
    try:
        pack_id = resolve_pack_id(pack_id)
        with _STATE_LOCK:
            live = deepcopy(_RUNTIME_STATES.get(pack_id))
        if live and live.get("status") in {"downloading", "verifying", "removing", "corrupted"}:
            return False
        state = _compute_disk_state(pack_id)
        if live and live.get("error_code") and not state.get("verified_at"):
            return False
        return state["status"] == "ready"
    except Exception:
        return False


def verify_local_voice_pack(
    pack_id: str = DEFAULT_VOICE_PACK_ID,
    *,
    skip_sha256_for: set[str] | None = None,
) -> tuple[bool, str | None]:
    """Perform SHA-256 and structural verification on every file in the pack."""
    pack_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(pack_id)
    pack_dir = pack_install_dir(pack_id)
    files = spec.get("files") or []
    if not files:
        return False, "missing_or_invalid_sha256"

    # Support post-extraction readiness when archives were cleaned up after verified extraction.
    archive_fmt = _effective_archive_format(spec)
    if archive_fmt in {"tar", "zip"} or spec.get("asset_domain") in _TAR_EXTRACTED_DOMAINS:
        marker = _verified_marker(pack_dir)
        all_archives_present = all((pack_dir / str(e["relative_path"])).is_file() for e in files)
        if not all_archives_present and marker.is_file():
            try:
                meta = json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            if isinstance(meta, dict) and _is_extracted_pack_ready(spec, pack_dir, meta):
                verified_at = str(meta.get("verified_at") or datetime.now(timezone.utc).isoformat())
                extracted_bytes = int(meta.get("extracted_source_bytes") or spec.get("total_bytes") or 0)
                _set_runtime_state(
                    pack_id,
                    status="ready",
                    downloaded_bytes=extracted_bytes,
                    verified_at=verified_at,
                    error_code=None,
                )
                return True, None

    skip_set = skip_sha256_for or set()
    for entry in files:
        rel = str(entry["relative_path"])
        target = pack_dir / rel
        if not target.is_file():
            _clear_verified_marker(pack_dir)
            disk = _compute_disk_state(pack_id)
            _set_runtime_state(
                pack_id,
                status=disk["status"],
                downloaded_bytes=disk["downloaded_bytes"],
                verified_at=None,
                error_code=f"missing:{rel}",
            )
            return False, f"missing:{rel}"
        expected_size = int(entry.get("size_bytes") or 0)
        if expected_size > 0 and target.stat().st_size != expected_size:
            _clear_verified_marker(pack_dir)
            disk = _compute_disk_state(pack_id)
            _set_runtime_state(
                pack_id,
                status="corrupted",
                downloaded_bytes=disk["downloaded_bytes"],
                verified_at=None,
                error_code=f"size_mismatch:{rel}",
            )
            return False, f"size_mismatch:{rel}"
        expected_sha = str(entry.get("sha256") or "").strip().lower()
        if not _SHA256_HEX_RE.fullmatch(expected_sha):
            _clear_verified_marker(pack_dir)
            disk = _compute_disk_state(pack_id)
            _set_runtime_state(
                pack_id,
                status="corrupted",
                downloaded_bytes=disk["downloaded_bytes"],
                verified_at=None,
                error_code=f"missing_or_invalid_sha256:{rel}",
            )
            return False, f"missing_or_invalid_sha256:{rel}"
        if rel not in skip_set:
            actual_sha = _sha256_file(target).lower()
            if actual_sha != expected_sha:
                _clear_verified_marker(pack_dir)
                disk = _compute_disk_state(pack_id)
                _set_runtime_state(
                    pack_id,
                    status="corrupted",
                    downloaded_bytes=disk["downloaded_bytes"],
                    verified_at=None,
                    error_code=f"sha256_mismatch:{rel}",
                )
                return False, f"sha256_mismatch:{rel}"

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        atomic_write_json(
            _verified_marker(pack_dir),
            {
                "pack_id": pack_id,
                "revision": spec.get("revision"),
                "verified_at": now_iso,
            },
        )
    except OSError:
        pass
    disk = _compute_disk_state(pack_id)
    _set_runtime_state(
        pack_id,
        status="ready",
        downloaded_bytes=disk["downloaded_bytes"],
        verified_at=now_iso,
        error_code=None,
    )
    return True, None


def _retire_install(pack_id: str, task: asyncio.Task[None] | None, code: str) -> None:
    """Also runs for a Task cancelled before its coroutine first executes."""
    with _STATE_LOCK:
        if _ACTIVE_TASKS.get(pack_id) is not task:
            return
        _ACTIVE_TASKS.pop(pack_id, None)
        _CANCEL_EVENTS.pop(pack_id, None)
        if _RUNTIME_STATES.get(pack_id, {}).get("status") in {"downloading", "verifying"}:
            _set_runtime_state(pack_id, status="not_installed", verified_at=None, error_code=code)


def _install_done(pack_id: str, task: asyncio.Task[None]) -> None:
    if not task.cancelled() and task.exception() is not None:
        logger.warning("Local pack %s installer exited unexpectedly", pack_id)
    _retire_install(pack_id, task, "cancelled" if task.cancelled() else "install_failed")


def _resolve_runtime_state(pack_id: str) -> dict[str, Any]:
    pack_id = resolve_pack_id(pack_id)
    with _STATE_LOCK:
        task = _ACTIVE_TASKS.get(pack_id)
        if task is None or task.done() or task.get_loop().is_closed():
            _retire_install(pack_id, task, "cancelled" if task and task.cancelled() else "install_failed")
        live = deepcopy(_RUNTIME_STATES.get(pack_id))
        if live and live.get("status") in {"downloading", "verifying", "removing"}:
            return live
    disk = _compute_disk_state(pack_id)
    if live and live.get("status") == "corrupted":
        return live
    if live and live.get("error_code") == "pack_in_use":
        return live
    if live and live.get("error_code") and not disk.get("verified_at"):
        return {**disk, "error_code": live["error_code"]}
    return disk


def get_pack_status(pack_id: str = DEFAULT_VOICE_PACK_ID) -> dict[str, Any]:
    """Return v1-projected pack spec + ``runtime_state`` (compatible with ``voice.py``)."""
    pack_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(pack_id)
    spec["runtime_state"] = _resolve_runtime_state(pack_id)
    return _project_v1_pack_dict(spec)


def get_pack_status_v2(pack_id: str) -> dict[str, Any]:
    """Return full v2 pack spec + ``runtime_state``."""
    pack_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(pack_id)
    spec["runtime_state"] = _resolve_runtime_state(pack_id)
    return spec


def list_local_voice_packs() -> list[dict[str, Any]]:
    return [get_pack_status(pid) for pid in _load_pack_catalog()]


def list_local_packs_v2(*, asset_domain: str | None = None) -> list[dict[str, Any]]:
    norm_filter = normalize_asset_domain(asset_domain) if asset_domain else ""
    results: list[dict[str, Any]] = []
    for pid, spec in _load_pack_catalog().items():
        if norm_filter and normalize_asset_domain(str(spec.get("asset_domain") or "")) != norm_filter:
            continue
        results.append(get_pack_status_v2(pid))
    return results


def _host_matches_suffixes(host: str, suffixes: tuple[str, ...]) -> bool:
    for suffix in suffixes:
        if suffix.startswith("."):
            if host.endswith(suffix):
                return True
        elif host == suffix or host.endswith("." + suffix):
            return True
    return False


def _validate_pack_url(raw_url: str, *, allow_cdn_redirect: bool) -> str:
    clean = str(raw_url or "").strip()
    try:
        parsed = urlsplit(clean)
        port = parsed.port
    except ValueError as exc:
        raise DestinationRejected("Invalid pack download URL.") from exc
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise DestinationRejected("Pack downloads require an HTTPS URL.")
    if port not in (None, 443):
        raise DestinationRejected(f"Pack downloads require HTTPS port 443, got {port!r}.")
    if parsed.username is not None or parsed.password is not None:
        raise DestinationRejected("Embedded credentials in pack URL are not allowed.")
    host = parsed.hostname.strip().rstrip(".").lower()
    # Strictly block literal IP URLs
    try:
        ipaddress.ip_address(host.strip("[]"))
        raise DestinationRejected(f"Literal IP address {host!r} is not allowed for pack downloads.")
    except ValueError:
        pass

    allowed = (
        (*_CDN_EXACT_OR_SUBDOMAIN_SUFFIXES, *_CDN_SUBDOMAIN_ONLY_SUFFIXES)
        if allow_cdn_redirect
        else _ENTRY_DOMAIN_SUFFIXES
    )
    if not _host_matches_suffixes(host, allowed):
        raise DestinationRejected(f"Pack host {host!r} is outside the official allowlist.")
    validate_destination(clean)
    return clean


def _validate_entry_url(raw_url: str) -> str:
    return _validate_pack_url(raw_url, allow_cdn_redirect=False)


def _validate_redirect_cdn_url(raw_url: str) -> str:
    return _validate_pack_url(raw_url, allow_cdn_redirect=True)


def _validate_voice_pack_url(raw_url: str) -> str:
    return _validate_pack_url(raw_url, allow_cdn_redirect=True)


def _mirror_bases(spec: dict[str, Any]) -> list[str]:
    raw_mirrors = spec.get("mirrors")
    if isinstance(raw_mirrors, list) and len(raw_mirrors) == 0:
        return []
    bases: list[str] = []
    candidates: list[str] = []
    env_ep = os.environ.get("HF_ENDPOINT", "").strip().rstrip("/")
    if env_ep:
        candidates.append(env_ep)
    for mirror in raw_mirrors or ["https://huggingface.co", "https://hf-mirror.com"]:
        clean = str(mirror).strip().rstrip("/")
        if clean:
            candidates.append(clean)
    for fallback in ("https://hf-mirror.com", "https://modelscope.cn"):
        candidates.append(fallback)
    for candidate in candidates:
        try:
            validated = _validate_entry_url(candidate)
        except DestinationRejected as exc:
            logger.warning("Ignoring unallowlisted voice pack mirror %r: %s", candidate, exc)
            continue
        if validated not in bases:
            bases.append(validated)
    return bases


def _build_voice_pack_file_url(base: str, repo: str, revision: str, rel: str) -> str:
    host = (urlsplit(base).hostname or "").strip().rstrip(".").lower()
    if host == "modelscope.cn" or host.endswith(".modelscope.cn"):
        return f"{base}/models/{repo}/resolve/{revision}/{rel}"
    return f"{base}/{repo}/resolve/{revision}/{rel}"


def _distribution_url_priority(key: str, url: str) -> tuple[int, str]:
    text = f"{key} {url}".lower()
    if "modelscope" in text:
        return (0, key)
    if "hf-mirror" in text or "hf_mirror" in text:
        return (1, key)
    if "huggingface" in text or "hf.co" in text:
        return (2, key)
    if "github" in text:
        return (3, key)
    return (4, key)


def _candidate_file_urls(spec: dict[str, Any], entry: dict[str, Any]) -> list[str]:
    """Build ordered mirror URLs for a single file entry.

    Order:
    1. Per-file ``entry["sources"]`` (``modelscope`` -> ``hf_mirror`` -> ``huggingface``/``github``).
    2. ``spec["distribution_urls"]`` ONLY when single-file pack OR URL basename matches filename.
    3. Legacy ``_mirror_bases(spec)`` + ``source_repo``/``revision``/``relative_path``.
    """
    urls: list[str] = []
    seen: set[str] = set()

    def _push(raw: Any) -> None:
        if not isinstance(raw, str):
            return
        clean = raw.strip()
        if clean and clean not in seen:
            seen.add(clean)
            urls.append(clean)

    raw_sources = entry.get("sources")
    if isinstance(raw_sources, list):
        for src in raw_sources:
            if isinstance(src, dict):
                _push(src.get("url"))
            elif isinstance(src, str):
                _push(src)

    files = spec.get("files") or []
    rel = str(entry.get("relative_path") or "")
    target_basename = Path(rel).name
    raw_dist = spec.get("distribution_urls")
    dist_items: list[tuple[str, str]] = []
    if isinstance(raw_dist, dict):
        dist_items = [
            (str(k), str(v).strip())
            for k, v in raw_dist.items()
            if isinstance(v, str) and str(v).strip()
        ]
        dist_items.sort(key=lambda kv: _distribution_url_priority(kv[0], kv[1]))
    elif isinstance(raw_dist, list):
        dist_items = [
            (str(i), str(v).strip())
            for i, v in enumerate(raw_dist)
            if isinstance(v, str) and str(v).strip()
        ]

    for _k, dist_url in dist_items:
        url_basename = urlsplit(dist_url).path.rstrip("/").split("/")[-1]
        if len(files) == 1 or (target_basename and url_basename == target_basename):
            _push(dist_url)

    repo = str(spec.get("source_repo") or "").strip()
    revision = str(spec.get("revision") or "").strip()
    if repo and revision and rel:
        for base in _mirror_bases(spec):
            _push(_build_voice_pack_file_url(base, repo, revision, rel))

    return urls


def _has_download_sources(spec: dict[str, Any]) -> bool:
    files = spec.get("files") or []
    if not files:
        return bool(_mirror_bases(spec))
    return any(bool(_candidate_file_urls(spec, entry)) for entry in files)


def _validate_pack_file_hashes(spec: dict[str, Any]) -> str | None:
    """Fail-closed validation of SHA-256 digests before any network download."""
    files = spec.get("files") or []
    if not files:
        return "missing_or_invalid_sha256"
    for entry in files:
        sha = str(entry.get("sha256") or "").strip().lower()
        if not _SHA256_HEX_RE.fullmatch(sha):
            return "missing_or_invalid_sha256"
    return None


def _validated_loopback_proxy(url: str) -> str | None:
    try:
        route_opts = media_route(url)
    except Exception:
        return None
    raw_proxy = route_opts.get("proxy")
    if raw_proxy is None and route_opts.get("trust_env", True):
        raw_proxy = environment_proxy(url)
    if not raw_proxy or not isinstance(raw_proxy, str):
        return None
    candidate = raw_proxy.strip()
    if "://" not in candidate:
        candidate = f"http://{candidate}"
    try:
        return normalize_model_network({"mode": "proxy", "proxy_url": candidate})["proxy_url"]
    except ModelNetworkError:
        return None


def _classify_install_error(exc: Exception) -> str:
    seen: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and cur not in seen:
        seen.append(cur)
        cur = cur.__cause__ or cur.__context__
    combined = " ".join(str(item).lower() for item in seen)
    for item in seen:
        if getattr(item, "winerror", None) == 225:
            return "antivirus_blocked_engine"
        if isinstance(item, PermissionError) or getattr(item, "errno", None) == errno.EACCES:
            return "antivirus_blocked_engine"
    if (
        "antivirus_blocked_engine" in combined
        or "contains a virus" in combined
        or "potentially unwanted software" in combined
    ):
        return "antivirus_blocked_engine"
    if "missing_or_invalid_sha256" in combined:
        return "missing_or_invalid_sha256"
    if "insufficient_disk_space" in combined:
        return "insufficient_disk_space"
    if "forge_or_drive_pack_manual" in combined:
        return "forge_or_drive_pack_manual"
    if "offline" in combined:
        return "offline_mode"
    if (
        any(isinstance(item, DestinationRejected) for item in seen)
        or "destination_rejected" in combined
        or "outside the allowed network" in combined
        or "outside the official allowlist" in combined
        or "not allowed" in combined
        or "no verifiable address" in combined
    ):
        return "destination_rejected"
    if "sha256_mismatch" in combined or "sha-256 mismatch" in combined:
        return "sha256_mismatch"
    if (
        any(isinstance(item, httpx.TimeoutException) for item in seen)
        or "timeout" in combined
        or "timed out" in combined
    ):
        return "network_timeout"
    return "download_failed"


def _set_runtime_state(pack_id: str, **updates: Any) -> None:
    with _STATE_LOCK:
        cur = _RUNTIME_STATES.setdefault(
            pack_id,
            {
                "status": "not_installed",
                "downloaded_bytes": 0,
                "verified_at": None,
                "error_code": None,
            },
        )
        cur.update(updates)


def _part_meta_path(part: Path) -> Path:
    return part.with_name(f"{part.name}.meta.json")


def _read_part_meta(part: Path) -> dict[str, Any]:
    meta_path = _part_meta_path(part)
    if not meta_path.is_file():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_part_meta(part: Path, headers: httpx.Headers) -> None:
    etag = str(headers.get("etag") or "").strip()
    last_mod = str(headers.get("last-modified") or "").strip()
    if not etag and not last_mod:
        return
    try:
        atomic_write_json(
            _part_meta_path(part),
            {
                "etag": etag,
                "last_modified": last_mod,
            },
        )
    except OSError:
        pass


def _clear_part_and_meta(part: Path) -> None:
    try:
        part.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        _part_meta_path(part).unlink(missing_ok=True)
    except OSError:
        pass


async def _install_io(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Do not release the install slot while a cancelled filesystem write can still finish."""
    work = asyncio.create_task(asyncio.to_thread(func, *args, **kwargs))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        # The executor cannot interrupt a write, extraction or verification.
        # A retry must not share its target with the previous owner.
        while not work.done():
            try:
                await asyncio.shield(work)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not work.cancelled():
            work.exception()
        raise


async def _consume_voice_pack_response(
    *,
    resp: httpx.Response,
    pack_id: str,
    part: Path,
    existing_bytes: int,
    base_downloaded: int,
    cancel_event: asyncio.Event,
) -> tuple[str, str | int]:
    if resp.status_code in _REDIRECT_STATUSES:
        location = resp.headers.get("location")
        if not location:
            raise httpx.RequestError("Redirect response missing Location header.")
        return "redirect", location
    if resp.status_code in (412, 416):
        await _install_io(_clear_part_and_meta, part)
        return "range_reset", 0
    resp.raise_for_status()
    mode = "ab" if resp.status_code == 206 and existing_bytes > 0 else "wb"
    written = existing_bytes if mode == "ab" else 0
    await _install_io(_write_part_meta, part, resp.headers)
    with part.open(mode) as fh:
        async for chunk in resp.aiter_bytes(chunk_size=262_144):
            if cancel_event.is_set():
                raise asyncio.CancelledError()
            if not chunk:
                continue
            await _install_io(fh.write, chunk)
            written += len(chunk)
            _set_runtime_state(
                pack_id,
                status="downloading",
                downloaded_bytes=base_downloaded + written,
                error_code=None,
            )
    return "done", written


async def _download_single_file(
    *,
    pack_id: str,
    spec: dict[str, Any],
    entry: dict[str, Any],
    pack_dir: Path,
    base_downloaded: int,
    cancel_event: asyncio.Event,
    verified_relpaths: set[str] | None = None,
) -> int:
    rel = str(entry["relative_path"])
    expected_size = int(entry.get("size_bytes") or 0)
    expected_sha = str(entry.get("sha256") or "").strip().lower()
    if not _SHA256_HEX_RE.fullmatch(expected_sha):
        raise ValueError(f"missing_or_invalid_sha256:{rel}")

    target = pack_dir / rel
    await _install_io(target.parent.mkdir, parents=True, exist_ok=True)

    # Skip already verified file
    if target.is_file() and (expected_size <= 0 or target.stat().st_size == expected_size):
        actual = await _install_io(_sha256_file, target)
        if actual.lower() == expected_sha:
            if verified_relpaths is not None:
                verified_relpaths.add(rel)
            return target.stat().st_size

    part = pack_dir / f"{rel}.part"
    candidate_urls = _candidate_file_urls(spec, entry)
    if not candidate_urls:
        raise RuntimeError("forge_or_drive_pack_manual")
    last_error: Exception | None = None

    for url in candidate_urls:
        if cancel_event.is_set():
            raise asyncio.CancelledError()
        require_media_online()
        existing_bytes = part.stat().st_size if part.is_file() else 0
        if expected_size > 0 and existing_bytes > expected_size:
            await _install_io(_clear_part_and_meta, part)
            existing_bytes = 0
        headers: dict[str, str] = {}
        if existing_bytes > 0:
            headers["Range"] = f"bytes={existing_bytes}-"
            meta = await asyncio.to_thread(_read_part_meta, part)
            if_range = str(meta.get("etag") or meta.get("last_modified") or "").strip()
            if if_range:
                headers["If-Range"] = if_range
        try:
            async with pinned_async_client(
                route=media_route, allow_fake_ip_dns=True, timeout=180
            ) as client:
                current_url = _validate_entry_url(url)
                redirect_count = 0
                use_proxy: str | None = None
                retried_range = False
                while True:
                    require_media_online()
                    if redirect_count == 0:
                        current_url = _validate_entry_url(current_url)
                    else:
                        current_url = _validate_redirect_cdn_url(current_url)

                    if use_proxy is not None:
                        async with pinned_loopback_proxy_async_client(
                            proxy_url=use_proxy,
                            timeout=180,
                        ) as proxy_client:
                            async with proxy_client.stream(
                                "GET", current_url, headers=headers, follow_redirects=False
                            ) as resp:
                                outcome, payload = await _consume_voice_pack_response(
                                    resp=resp,
                                    pack_id=pack_id,
                                    part=part,
                                    existing_bytes=existing_bytes,
                                    base_downloaded=base_downloaded,
                                    cancel_event=cancel_event,
                                )
                    else:
                        try:
                            async with client.stream(
                                "GET", current_url, headers=headers, follow_redirects=False
                            ) as resp:
                                outcome, payload = await _consume_voice_pack_response(
                                    resp=resp,
                                    pack_id=pack_id,
                                    part=part,
                                    existing_bytes=existing_bytes,
                                    base_downloaded=base_downloaded,
                                    cancel_event=cancel_event,
                                )
                        except DestinationRejected as exc:
                            if "no verifiable address" in str(exc).lower():
                                proxy_url = _validated_loopback_proxy(current_url)
                                if proxy_url:
                                    use_proxy = proxy_url
                                    continue
                            raise
                    if outcome == "redirect":
                        if redirect_count >= _MAX_REDIRECT_HOPS:
                            raise httpx.TooManyRedirects(
                                f"Exceeded {_MAX_REDIRECT_HOPS} redirects for {rel}"
                            )
                        current_url = _validate_redirect_cdn_url(urljoin(current_url, str(payload)))
                        redirect_count += 1
                        continue
                    if outcome == "range_reset":
                        existing_bytes = 0
                        headers.pop("Range", None)
                        headers.pop("If-Range", None)
                        if not retried_range:
                            retried_range = True
                            continue
                        raise httpx.RequestError(f"Range reset loop for {rel}")
                    break

            # Verify downloaded file SHA-256 before atomic promote
            _set_runtime_state(pack_id, status="verifying")
            actual_sha = await _install_io(_sha256_file, part)
            if actual_sha.lower() != expected_sha:
                await _install_io(_clear_part_and_meta, part)
                last_error = ValueError(f"sha256_mismatch:{rel}")
                continue
            await _install_io(os.replace, part, target)
            await _install_io(_part_meta_path(part).unlink, missing_ok=True)
            if verified_relpaths is not None:
                verified_relpaths.add(rel)
            return target.stat().st_size
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            last_error = exc
            logger.warning("Pack %s source %s failed for %s: %s", pack_id, url, rel, exc)
            continue

    if isinstance(last_error, (DestinationRejected, PermissionError)):
        raise last_error
    if getattr(last_error, "winerror", None) == 225:
        raise last_error  # type: ignore[misc]
    raise RuntimeError(f"download_failed:{rel}:{last_error}") from last_error


def _required_disk_bytes(spec: dict[str, Any]) -> int:
    files = spec.get("files") or []
    total_bytes = int(spec.get("total_bytes") or sum(int(f.get("size_bytes") or 0) for f in files))
    archive_fmt = _effective_archive_format(spec)
    if archive_fmt in {"zip", "tar"}:
        max_extracted = int(spec.get("max_extracted_bytes") or 0)
        return max(int(total_bytes * 2.1), total_bytes + max_extracted) + _DISK_HEADROOM_BYTES
    return total_bytes + _GGUF_HEADROOM_BYTES


async def _run_install(pack_id: str, cancel_event: asyncio.Event) -> None:
    try:
        pack_id = resolve_pack_id(pack_id)
        spec = await _install_io(get_pack_spec, pack_id)
        pack_dir = await _install_io(pack_install_dir, pack_id)
        await _install_io(pack_dir.mkdir, parents=True, exist_ok=True)
        if cancel_event.is_set():
            raise asyncio.CancelledError()
        hash_err = _validate_pack_file_hashes(spec)
        if hash_err is not None:
            _set_runtime_state(
                pack_id,
                status="not_installed",
                downloaded_bytes=0,
                verified_at=None,
                error_code=hash_err,
            )
            return

        if not _has_download_sources(spec):
            disk = await _install_io(_compute_disk_state, pack_id)
            if disk["status"] == "ready":
                ok, err = await _install_io(verify_local_voice_pack, pack_id)
                if ok:
                    return
                _set_runtime_state(
                    pack_id,
                    status="corrupted",
                    downloaded_bytes=disk["downloaded_bytes"],
                    verified_at=None,
                    error_code=err or "verify_failed",
                )
                return
            _set_runtime_state(
                pack_id,
                status=disk["status"],
                downloaded_bytes=disk["downloaded_bytes"],
                verified_at=None,
                error_code="forge_or_drive_pack_manual",
            )
            return

        require_media_online()
        needed = _required_disk_bytes(spec)
        free_bytes = (await _install_io(shutil.disk_usage, pack_dir)).free
        if free_bytes < needed:
            _set_runtime_state(pack_id, status="not_installed", error_code="insufficient_disk_space")
            return

        await _install_io(_clear_verified_marker, pack_dir)
        _set_runtime_state(pack_id, status="downloading", verified_at=None, error_code=None)
        downloaded_so_far = 0
        verified_relpaths: set[str] = set()
        for entry in spec.get("files") or []:
            if cancel_event.is_set():
                raise asyncio.CancelledError()
            file_bytes = await _download_single_file(
                pack_id=pack_id,
                spec=spec,
                entry=entry,
                pack_dir=pack_dir,
                base_downloaded=downloaded_so_far,
                cancel_event=cancel_event,
                verified_relpaths=verified_relpaths,
            )
            downloaded_so_far += file_bytes

        _set_runtime_state(pack_id, status="verifying", downloaded_bytes=downloaded_so_far)
        ok, err = await _install_io(
            verify_local_voice_pack, pack_id, skip_sha256_for=verified_relpaths
        )
        if not ok:
            _set_runtime_state(
                pack_id,
                status="corrupted",
                verified_at=None,
                error_code=err or "verify_failed",
            )
            return

        archive_fmt = _effective_archive_format(spec)
        if archive_fmt == "zip":
            await _install_io(extract_zip_pack, pack_id, remove_archives=True, skip_verify=True)
            return
        if archive_fmt == "tar" and spec.get("asset_domain") not in _TAR_EXTRACTED_DOMAINS:
            await _install_io(extract_tar_pack, pack_id, remove_tars=False)
            return

        _set_runtime_state(
            pack_id,
            status="ready",
            downloaded_bytes=downloaded_so_far,
            verified_at=datetime.now(timezone.utc).isoformat(),
            error_code=None,
        )
    except asyncio.CancelledError:
        _set_runtime_state(pack_id, status="not_installed", verified_at=None, error_code="cancelled")
    except Exception as exc:
        code = _classify_install_error(exc)
        logger.warning("Local pack %s install failed: %s", pack_id, code)
        if code == "sha256_mismatch":
            await _install_io(_clear_verified_marker, pack_install_dir(pack_id))
        _set_runtime_state(
            pack_id, status="corrupted" if code == "sha256_mismatch" else "not_installed",
            verified_at=None, error_code=code,
        )
    finally:
        _retire_install(pack_id, asyncio.current_task(), "install_failed")


async def start_local_voice_pack_install(pack_id: str = DEFAULT_VOICE_PACK_ID) -> dict[str, Any]:
    """Perform disk checks off-loop, then register exactly one task on the serving loop."""
    pack_id = await asyncio.to_thread(resolve_pack_id, pack_id)
    spec = await asyncio.to_thread(get_pack_spec, pack_id)
    ready = await asyncio.to_thread(is_local_voice_pack_ready, pack_id)
    loop = asyncio.get_running_loop()
    with _STATE_LOCK:
        existing = _ACTIVE_TASKS.get(pack_id)
        if existing is None or existing.done() or existing.get_loop().is_closed():
            _retire_install(pack_id, existing, "install_failed")
            hash_err = _validate_pack_file_hashes(spec)
            if not ready and hash_err:
                _set_runtime_state(
                    pack_id, status="not_installed", downloaded_bytes=0,
                    verified_at=None, error_code=hash_err,
                )
            elif not ready:
                event = asyncio.Event()
                work = _run_install(pack_id, event)
                try:
                    task = loop.create_task(work)
                except BaseException:
                    work.close()
                    _set_runtime_state(pack_id, status="not_installed", error_code="install_failed")
                    raise
                _ACTIVE_TASKS[pack_id] = task
                _CANCEL_EVENTS[pack_id] = event
                task.add_done_callback(lambda done: _install_done(pack_id, done))
                _set_runtime_state(pack_id, status="downloading", verified_at=None, error_code=None)
    return await asyncio.to_thread(get_pack_status, pack_id)


async def start_local_pack_install_v2(pack_id: str) -> dict[str, Any]:
    await start_local_voice_pack_install(pack_id)
    return await asyncio.to_thread(get_pack_status_v2, pack_id)


async def cancel_local_voice_pack_install(pack_id: str = DEFAULT_VOICE_PACK_ID) -> dict[str, Any]:
    pack_id = await asyncio.to_thread(resolve_pack_id, pack_id)
    await asyncio.to_thread(get_pack_spec, pack_id)
    task: asyncio.Task[None] | None = None
    with _STATE_LOCK:
        ev = _CANCEL_EVENTS.get(pack_id)
        if ev is not None:
            ev.set()
        task = _ACTIVE_TASKS.get(pack_id)
    if task is not None and not task.done():
        task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=5.0)
        except (asyncio.CancelledError, TimeoutError):
            pass
    return await asyncio.to_thread(get_pack_status, pack_id)


async def cancel_local_pack_install_v2(pack_id: str) -> dict[str, Any]:
    await cancel_local_voice_pack_install(pack_id)
    return await asyncio.to_thread(get_pack_status_v2, pack_id)


async def _invoke_unload_hooks(spec: dict[str, Any], pack_id: str) -> None:
    norm_domain = normalize_asset_domain(str(spec.get("asset_domain") or ""))
    if norm_domain == "voice_tts":
        try:
            from deeptutor.services.voice.adapters.local_onnx import unload_local_onnx_runtime

            unload_local_onnx_runtime()
        except Exception:
            pass
        try:
            from deeptutor.services.voice.adapters.local_qwen3_tts import unload_qwen3_tts_engine

            unload_qwen3_tts_engine(pack_id)
        except Exception:
            pass
    with _STATE_LOCK:
        hooks = list(_UNLOAD_HOOKS.get(norm_domain, []))
    for hook in hooks:
        res = hook(pack_id)
        if inspect.isawaitable(res):
            await res


async def uninstall_local_voice_pack(pack_id: str = DEFAULT_VOICE_PACK_ID) -> dict[str, Any]:
    pack_id = resolve_pack_id(pack_id)
    spec = get_pack_spec(pack_id)
    await cancel_local_voice_pack_install(pack_id)
    _set_runtime_state(pack_id, status="removing", error_code=None)

    try:
        await _invoke_unload_hooks(spec, pack_id)
    except Exception as exc:
        logger.warning("Unload hook rejected uninstall for %s: %s", pack_id, exc)
        disk = _compute_disk_state(pack_id)
        preserved = disk["status"] if disk["status"] in {"ready", "corrupted"} else "ready"
        _set_runtime_state(
            pack_id,
            status=preserved,
            downloaded_bytes=disk["downloaded_bytes"],
            verified_at=disk["verified_at"],
            error_code="pack_in_use",
        )
        return get_pack_status(pack_id)

    pack_dir = pack_install_dir(pack_id)
    if pack_dir.exists():
        staging_dir = pack_dir.with_name(f".{pack_dir.name}.removing-{uuid.uuid4().hex[:8]}")
        moved_to_staging = False
        try:
            await asyncio.to_thread(os.replace, pack_dir, staging_dir)
            moved_to_staging = True
            await asyncio.to_thread(shutil.rmtree, staging_dir, False)
        except (PermissionError, OSError) as exc:
            logger.warning("Cannot remove pack %s (%s); pack in use: %s", pack_id, pack_dir, exc)
            if moved_to_staging and staging_dir.exists() and not pack_dir.exists():
                try:
                    await asyncio.to_thread(os.replace, staging_dir, pack_dir)
                except OSError as rollback_exc:
                    logger.error(
                        "Failed to rollback staging dir %s -> %s: %s",
                        staging_dir,
                        pack_dir,
                        rollback_exc,
                    )
            disk = _compute_disk_state(pack_id)
            preserved = disk["status"] if disk["status"] in {"ready", "corrupted"} else "ready"
            _set_runtime_state(
                pack_id,
                status=preserved,
                downloaded_bytes=disk["downloaded_bytes"],
                verified_at=disk["verified_at"],
                error_code="pack_in_use",
            )
            return get_pack_status(pack_id)

    _set_runtime_state(
        pack_id,
        status="not_installed",
        downloaded_bytes=0,
        verified_at=None,
        error_code=None,
    )
    return get_pack_status(pack_id)


async def uninstall_local_pack_v2(pack_id: str) -> dict[str, Any]:
    await uninstall_local_voice_pack(pack_id)
    return get_pack_status_v2(pack_id)
