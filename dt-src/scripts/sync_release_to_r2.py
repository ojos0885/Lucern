#!/usr/bin/env python3
"""Sync built desktop release artifacts and ``latest.json`` to Cloudflare R2 (``lucern-releases``).

Uploads in strict atomic order so ``latest.json`` never references an incomplete release:
1. Versioned artifacts -> ``releases/<tag>/<filename>``
2. Stable latest aliases -> ``latest/<stable-filename>`` (if ``<out_dir>/latest/`` exists)
3. Release manifest -> ``latest.json`` (validated against ``app_update._release_from_payload``)

Required environment variables (unless ``--dry-run``):
- ``R2_ACCOUNT_ID`` (or ``R2_ENDPOINT_URL``)
- ``R2_ACCESS_KEY_ID``
- ``R2_SECRET_ACCESS_KEY``

Optional environment variables:
- ``R2_RELEASES_BUCKET`` (default: ``lucern-releases``)
- ``R2_RELEASES_PUBLIC_URL`` (default: ``https://releases.lucern.cc``)
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_BUCKET = "lucern-releases"
DEFAULT_PUBLIC_BASE_URL = "https://releases.lucern.cc"
DEFAULT_REPOSITORY = "ojos0885/Lucern"
_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SAFE_TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+(?:\.[0-9]+)?(?:[-+.][A-Za-z0-9._-]+)?$")

_VERSIONED_SUFFIXES: tuple[str, ...] = (
    "-Setup.exe",
    "-Portable.zip",
    ".dmg",
    ".tar.gz",
    ".manifest.json",
    ".delta",
    ".delta.json",
    ".cdx.json",
)
_STABLE_LATEST_SUFFIXES: tuple[str, ...] = (
    "-Setup.exe",
    "-Portable.zip",
    ".dmg",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest().lower()


def _content_type_for(filename: str) -> str:
    low = filename.lower()
    if low.endswith(".json"):
        return "application/json; charset=utf-8"
    if low.endswith(".txt"):
        return "text/plain; charset=utf-8"
    if low.endswith(".tar.gz") or low.endswith(".gz"):
        return "application/gzip"
    if low.endswith(".zip"):
        return "application/zip"
    if low.endswith(".exe"):
        return "application/vnd.microsoft.portable-executable"
    if low.endswith(".dmg"):
        return "application/x-apple-diskimage"
    if low.endswith(".msix"):
        return "application/msix"
    return "application/octet-stream"


def _cache_control_for_versioned(filename: str) -> str:
    if filename == "SHA256SUMS.txt":
        return "public, max-age=300"
    return "public, max-age=31536000, immutable"


def discover_release_files(out_dir: Path) -> tuple[list[Path], list[Path]]:
    """Return ``(versioned_files, latest_alias_files)`` discovered under ``out_dir``."""
    root = Path(out_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"Release output directory not found: {root}")

    versioned: list[Path] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        name = entry.name
        if name == "SHA256SUMS.txt" or any(name.endswith(sfx) for sfx in _VERSIONED_SUFFIXES):
            versioned.append(entry)

    latest_files: list[Path] = []
    latest_dir = root / "latest"
    if latest_dir.is_dir():
        for entry in sorted(latest_dir.iterdir(), key=lambda p: p.name):
            if entry.is_file() and any(entry.name.endswith(sfx) for sfx in _STABLE_LATEST_SUFFIXES):
                latest_files.append(entry)

    if not versioned:
        raise ValueError(f"No release artifacts found in {root}")
    return versioned, latest_files


def discover_store_msix_files(out_dir: Path) -> list[Path]:
    """Return unsigned Microsoft Store submission ``*-Store.msix`` files under ``out_dir``."""
    root = Path(out_dir)
    if not root.is_dir():
        return []
    return sorted(
        (p for p in root.iterdir() if p.is_file() and p.name.endswith("-Store.msix")),
        key=lambda p: p.name,
    )


def build_latest_manifest(
    *,
    tag: str,
    versioned_files: list[Path],
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL,
    repository: str = DEFAULT_REPOSITORY,
    commit_sha: str = "",
    release_name: str = "",
    published_at: str = "",
    body: str = "",
    existing_latest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build ``latest.json`` compatible with ``app_update._release_from_payload``."""
    clean_tag = str(tag or "").strip()
    if not _SAFE_TAG_RE.fullmatch(clean_tag):
        raise ValueError(f"Invalid release tag: {tag!r}")

    clean_base = str(public_base_url or DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
    clean_repo = str(repository or DEFAULT_REPOSITORY).strip().strip("/")
    clean_sha = str(commit_sha or "").strip().lower()
    if clean_sha and not _COMMIT_SHA_RE.fullmatch(clean_sha):
        raise ValueError(f"Invalid 40-char commit SHA: {commit_sha!r}")

    now_iso = _utc_now_iso()
    assets_by_name: dict[str, dict[str, Any]] = {}

    # Preserve already-uploaded assets for the SAME release tag (multi-target matrix friendly).
    if isinstance(existing_latest, dict) and existing_latest.get("tag_name") == clean_tag:
        for item in existing_latest.get("assets") or []:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                assets_by_name[item["name"]] = dict(item)

    for path in versioned_files:
        size = path.stat().st_size
        if size <= 0:
            raise ValueError(f"Refusing to publish empty release artifact: {path.name}")
        digest = _sha256_file(path)
        assets_by_name[path.name] = {
            "name": path.name,
            "browser_download_url": f"{clean_base}/releases/{clean_tag}/{path.name}",
            "size": size,
            "state": "uploaded",
            "digest": f"sha256:{digest}",
            "updated_at": now_iso,
        }

    manifest: dict[str, Any] = {
        "schema_version": "lucern.release_manifest.v1",
        "repository": clean_repo,
        "branch": "main",
        "commit_sha": clean_sha,
        "tag_name": clean_tag,
        "name": str(release_name or "").strip() or f"Lucern {clean_tag}",
        "published_at": str(published_at or "").strip() or now_iso,
        "html_url": f"https://github.com/{clean_repo}/releases/tag/{clean_tag}",
        "body": str(body or ""),
        "draft": False,
        "prerelease": False,
        "r2_base_url": clean_base,
        "assets": [assets_by_name[name] for name in sorted(assets_by_name)],
    }
    return manifest


def validate_latest_manifest(manifest: dict[str, Any]) -> None:
    """Validate ``latest.json`` schema & compatibility with ``app_update._release_from_payload``."""
    tag = str(manifest.get("tag_name") or "")
    if not _SAFE_TAG_RE.fullmatch(tag):
        raise ValueError(f"Invalid tag_name in latest.json: {tag!r}")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValueError("Generated latest.json has no assets")
    names = {str(item.get("name") or "") for item in assets if isinstance(item, dict)}
    if "SHA256SUMS.txt" not in names:
        raise ValueError("Generated latest.json is missing SHA256SUMS.txt")
    base_url = str(manifest.get("r2_base_url") or DEFAULT_PUBLIC_BASE_URL).rstrip("/")
    expected_prefix = f"{base_url}/releases/{tag}/"
    for item in assets:
        if not isinstance(item, dict):
            raise ValueError("Invalid asset entry in latest.json")
        name = str(item.get("name") or "")
        url = str(item.get("browser_download_url") or "")
        if url != f"{expected_prefix}{name}":
            raise ValueError(f"Asset URL mismatch for {name!r}: {url!r}")

    try:
        from deeptutor.services.app_update import _release_from_payload
    except ImportError:
        return

    release = _release_from_payload(manifest)
    if not release.checksums_url:
        raise ValueError("Generated latest.json is missing SHA256SUMS.txt")
    if not (release.runtime_ready or release.installer_ready):
        raise ValueError("Generated latest.json has neither runtime nor installer assets ready")


def _read_existing_latest_from_r2(s3_client: Any, bucket: str) -> dict[str, Any] | None:
    try:
        response = s3_client.get_object(Bucket=bucket, Key="latest.json")
        raw = response["Body"].read()
        payload = json.loads(raw.decode("utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def _create_r2_s3_client(
    *,
    account_id: str,
    endpoint_url: str,
    access_key_id: str,
    secret_access_key: str,
) -> Any:
    try:
        import boto3  # type: ignore[import-not-found]
        from botocore.config import Config  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Uploading release artifacts to Cloudflare R2 requires 'boto3'. "
            "Run via: uv run --with boto3 python scripts/sync_release_to_r2.py ..."
        ) from exc

    resolved_endpoint = endpoint_url.strip() or (
        f"https://{account_id.strip()}.r2.cloudflarestorage.com" if account_id.strip() else ""
    )
    if not resolved_endpoint:
        raise ValueError("Missing R2_ACCOUNT_ID or R2_ENDPOINT_URL")
    if not access_key_id.strip() or not secret_access_key.strip():
        raise ValueError("Missing R2_ACCESS_KEY_ID or R2_SECRET_ACCESS_KEY")

    return boto3.client(
        "s3",
        endpoint_url=resolved_endpoint,
        aws_access_key_id=access_key_id.strip(),
        aws_secret_access_key=secret_access_key.strip(),
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            retries={"max_attempts": 5, "mode": "standard"},
        ),
    )


_PACK_CATALOG = PROJECT_ROOT / "deeptutor/learning/atlas/atlas_catalog.json"


def verified_curriculum_assets(directory: Path) -> list[tuple[Path, str]]:
    """Only the ten immutable subjects pinned in the desktop checkout may be mirrored."""
    catalog = json.loads(_PACK_CATALOG.read_text(encoding="utf-8"))
    version = catalog["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid curriculum version")
    expected = {
        "j_math",
        "j_phys",
        "j_chem",
        "h_math",
        "h_phys",
        "h_chem",
        "h_bio",
        "u_calc",
        "u_linalg",
        "u_prob",
    }
    assets = []
    for item in catalog["packs"]:
        sid = item["subject_id"]
        filename = f"lucern-pack-{sid}-{version}.tar.zst"
        if sid not in expected or item["filename"] != filename or item["version"] != version:
            raise ValueError("Unexpected curriculum entry")
        expected.remove(sid)
        path = directory / filename
        if (
            path.is_symlink()
            or not path.is_file()
            or path.stat().st_size != item["size_bytes"]
            or _sha256_file(path) != item["sha256"]
        ):
            raise ValueError(f"Missing or mismatched curriculum asset: {filename}")
        assets.append((path, f"packs/{version}/{filename}"))
    if expected:
        raise ValueError("Incomplete curriculum catalog")
    return assets


def sync_release_to_r2(
    *,
    tag: str,
    out_dir: Path,
    bucket: str = DEFAULT_BUCKET,
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL,
    repository: str = DEFAULT_REPOSITORY,
    commit_sha: str = "",
    release_name: str = "",
    published_at: str = "",
    body: str = "",
    s3_client: Any | None = None,
    curriculum_dir: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Upload versioned artifacts, latest aliases, and validated ``latest.json`` to R2."""
    versioned_files, latest_files = discover_release_files(out_dir)
    curriculum = verified_curriculum_assets(curriculum_dir) if curriculum_dir is not None else []

    existing_latest = None
    if not dry_run and s3_client is not None:
        existing_latest = _read_existing_latest_from_r2(s3_client, bucket)

    manifest = build_latest_manifest(
        tag=tag,
        versioned_files=versioned_files,
        public_base_url=public_base_url,
        repository=repository,
        commit_sha=commit_sha,
        release_name=release_name,
        published_at=published_at,
        body=body,
        existing_latest=existing_latest,
    )
    validate_latest_manifest(manifest)

    uploaded_keys: list[str] = []
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    if not dry_run:
        if s3_client is None:
            raise ValueError("s3_client is required when dry_run is False")

        # 1. Versioned release assets first
        for path in versioned_files:
            key = f"releases/{tag}/{path.name}"
            s3_client.upload_file(
                str(path),
                bucket,
                key,
                ExtraArgs={
                    "ContentType": _content_type_for(path.name),
                    "CacheControl": _cache_control_for_versioned(path.name),
                },
            )
            uploaded_keys.append(key)

        # Mirror the pinned data separately from executables and updater metadata.
        for path, key in curriculum:
            s3_client.upload_file(
                str(path),
                bucket,
                key,
                ExtraArgs={
                    "ContentType": "application/zstd",
                    "CacheControl": "public, max-age=31536000, immutable",
                },
            )
            uploaded_keys.append(key)

        # 2. Stable latest/ convenience copies second
        for path in latest_files:
            key = f"latest/{path.name}"
            s3_client.upload_file(
                str(path),
                bucket,
                key,
                ExtraArgs={
                    "ContentType": _content_type_for(path.name),
                    "CacheControl": "public, max-age=300",
                },
            )
            uploaded_keys.append(key)

        # 2b. Mirror unsigned Store submission MSIX under store-submissions/<tag>/
        #     (intentionally excluded from end-user latest.json; accelerates developer download).
        for path in discover_store_msix_files(out_dir):
            key = f"store-submissions/{tag}/{path.name}"
            s3_client.upload_file(
                str(path),
                bucket,
                key,
                ExtraArgs={
                    "ContentType": _content_type_for(path.name),
                    "CacheControl": "public, max-age=31536000, immutable",
                },
            )
            uploaded_keys.append(key)

        # 3. Atomic pointer latest.json VERY LAST
        s3_client.put_object(
            Bucket=bucket,
            Key="latest.json",
            Body=manifest_bytes,
            ContentType="application/json; charset=utf-8",
            CacheControl="public, max-age=60",
        )
        uploaded_keys.append("latest.json")

    return {
        "tag": tag,
        "bucket": bucket,
        "public_base_url": public_base_url.rstrip("/"),
        "dry_run": dry_run,
        "uploaded_keys": uploaded_keys,
        "asset_count": len(manifest["assets"]),
        "latest_manifest": manifest,
    }


def _load_release_meta_json(path: Path | None) -> tuple[str, str, str]:
    if path is None or not path.is_file():
        return "", "", ""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "", "", ""
    if not isinstance(raw, dict):
        return "", "", ""
    name = str(raw.get("name") or "").strip()
    published_at = str(raw.get("publishedAt") or raw.get("published_at") or "").strip()
    body = str(raw.get("body") or "")
    return name, published_at, body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="Release tag (e.g. v1.2.5)")
    parser.add_argument("--out-dir", type=Path, required=True, help="Desktop build output directory")
    parser.add_argument("--bucket", default=os.environ.get("R2_RELEASES_BUCKET", DEFAULT_BUCKET))
    parser.add_argument(
        "--public-base-url",
        default=os.environ.get("R2_RELEASES_PUBLIC_URL", DEFAULT_PUBLIC_BASE_URL),
    )
    parser.add_argument("--repo", default=DEFAULT_REPOSITORY)
    parser.add_argument("--commit-sha", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--release-name", default="")
    parser.add_argument("--published-at", default="")
    parser.add_argument("--body", default="")
    parser.add_argument("--release-meta-json", type=Path, default=None)
    parser.add_argument(
        "--curriculum-dir", type=Path, help="Directory of pinned curriculum release assets"
    )
    parser.add_argument("--write-manifest-out", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    meta_name, meta_published, meta_body = _load_release_meta_json(args.release_meta_json)
    s3_client = None
    if not args.dry_run:
        s3_client = _create_r2_s3_client(
            account_id=os.environ.get("R2_ACCOUNT_ID", ""),
            endpoint_url=os.environ.get("R2_ENDPOINT_URL", ""),
            access_key_id=os.environ.get("R2_ACCESS_KEY_ID", ""),
            secret_access_key=os.environ.get("R2_SECRET_ACCESS_KEY", ""),
        )

    result = sync_release_to_r2(
        tag=args.tag,
        out_dir=args.out_dir.resolve(),
        curriculum_dir=args.curriculum_dir,
        bucket=args.bucket,
        public_base_url=args.public_base_url,
        repository=args.repo,
        commit_sha=args.commit_sha,
        release_name=args.release_name or meta_name,
        published_at=args.published_at or meta_published,
        body=args.body or meta_body,
        s3_client=s3_client,
        dry_run=args.dry_run,
    )

    if args.write_manifest_out is not None:
        args.write_manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.write_manifest_out.write_text(
            json.dumps(result["latest_manifest"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    mode = "DRY-RUN" if args.dry_run else "SYNCED"
    print(
        f"[{mode}] tag={result['tag']} bucket={result['bucket']} "
        f"assets={result['asset_count']} uploaded={len(result['uploaded_keys'])} "
        f"manifest={result['public_base_url']}/latest.json"
    )
    for key in result["uploaded_keys"]:
        print(f"  - s3://{result['bucket']}/{key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
