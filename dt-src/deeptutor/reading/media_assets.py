"""Pinned, lazy video dependencies and a verified multilingual Whisper model."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sysconfig

MODEL_REPO = "Systran/faster-whisper-small"
MODEL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
# Git blob ids for small files; SHA-256 for the LFS weight file.
MODEL_FILES = (
    ("config.json", 2370, "git", "e5047537059bd8f182d9ca64c470201585015187"),
    ("model.bin", 483546902, "sha256", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    ("tokenizer.json", 2203239, "git", "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
    ("vocabulary.txt", 459861, "git", "c9074644d9d1205686f16d411564729461324b75"),
)
MODEL_BYTES = sum(row[1] for row in MODEL_FILES)
DEFAULT_MODEL_MIRRORS = (
    "https://huggingface.co",
    "https://hf-mirror.com",
)


def resolve_model_mirrors() -> tuple[str, ...]:
    """Return ordered HuggingFace download origins with domestic hf-mirror failover."""
    mirrors: list[str] = []
    override = (os.environ.get("HF_ENDPOINT") or "").strip().rstrip("/")
    if override.startswith(("https://", "http://")):
        mirrors.append(override)
    for base in DEFAULT_MODEL_MIRRORS:
        normalized = base.rstrip("/")
        if normalized not in mirrors:
            mirrors.append(normalized)
    return tuple(mirrors)


class MediaJobError(RuntimeError):
    """Stable public code, without URLs, provider credentials or local paths."""


def dependencies_path() -> Path:
    override = os.environ.get("DEEPTUTOR_VIDEO_DEPS")
    return Path(override) if override else Path(sysconfig.get_path("purelib")) / "deeptutor_video_vendor"


def dependencies_ready() -> bool:
    root = dependencies_path()
    return all((root / name).is_dir() for name in ("faster_whisper", "yt_dlp", "av", "ctranslate2"))


def live_whisper_ready() -> bool:
    """V2-P1: Live PCM WAV Whisper sidecar requires ONLY MIT-licensed faster_whisper + ctranslate2 (zero av/yt_dlp)."""
    import importlib.util

    root = dependencies_path()
    if all((root / name).is_dir() for name in ("faster_whisper", "ctranslate2")):
        return True
    return (
        importlib.util.find_spec("faster_whisper") is not None
        and importlib.util.find_spec("ctranslate2") is not None
    )


def model_path(cache: Path) -> Path:
    return cache / ("whisper-small-" + MODEL_REVISION[:12])


def model_ready(cache: Path) -> bool:
    root = model_path(cache)
    try:
        receipt = json.loads((root / "verified.json").read_text("utf8"))
        return receipt["revision"] == MODEL_REVISION and all(
            (root / name).stat().st_size == size for name, size, _, _ in MODEL_FILES
        )
    except (OSError, ValueError, KeyError):
        return False


def verify_file(path: Path, size: int, algorithm: str, expected: str) -> bool:
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = hashlib.sha256() if algorithm == "sha256" else hashlib.sha1(usedforsecurity=False)
    if algorithm == "git":
        digest.update(f"blob {size}\0".encode())
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected


def ensure_model(cache: Path, progress, check_cancel, *, proxy: str | None = None, trust_env=False) -> Path:
    import httpx

    from deeptutor.services.file_io import atomic_write_json

    root = model_path(cache)
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < MODEL_BYTES + 128 * 1024 * 1024 and not model_ready(cache):
        raise MediaJobError("video_disk_space")
    finished = 0
    mirrors = resolve_model_mirrors()
    with httpx.Client(proxy=proxy, trust_env=trust_env, follow_redirects=True, timeout=30) as client:
        for name, size, algorithm, digest in MODEL_FILES:
            check_cancel()
            path = root / name
            if verify_file(path, size, algorithm, digest):
                finished += size
                continue
            partial = path.with_suffix(path.suffix + ".part")
            last_error: Exception | None = None
            integrity_failed = False
            downloaded_ok = False
            for base_url in mirrors:
                check_cancel()
                start = partial.stat().st_size if partial.exists() else 0
                if start > size:
                    partial.unlink(missing_ok=True)
                    start = 0
                url = f"{base_url}/{MODEL_REPO}/resolve/{MODEL_REVISION}/{name}"
                headers = {"Range": f"bytes={start}-"} if start and start < size else {}
                try:
                    if start < size:
                        with client.stream("GET", url, headers=headers) as response:
                            response.raise_for_status()
                            resumed = start > 0 and response.status_code == 206
                            if resumed and not response.headers.get("content-range", "").startswith(f"bytes {start}-"):
                                raise MediaJobError("video_model_download_failed")
                            received = start if resumed else 0
                            with partial.open("ab" if resumed else "wb") as output:
                                for chunk in response.iter_bytes(256 * 1024):
                                    check_cancel()
                                    received += len(chunk)
                                    if received > size:
                                        raise MediaJobError("video_model_integrity")
                                    output.write(chunk)
                                    progress("downloading_model", finished + received, MODEL_BYTES, "bytes")
                    if not verify_file(partial, size, algorithm, digest):
                        partial.unlink(missing_ok=True)
                        integrity_failed = True
                        last_error = MediaJobError("video_model_integrity")
                        continue
                    downloaded_ok = True
                    break
                except MediaJobError as exc:
                    if str(exc) == "video_model_integrity":
                        partial.unlink(missing_ok=True)
                        integrity_failed = True
                    last_error = exc
                    continue
                except httpx.HTTPError as exc:
                    last_error = exc
                    continue
            if not downloaded_ok:
                if integrity_failed:
                    raise MediaJobError("video_model_integrity") from last_error
                if isinstance(last_error, MediaJobError):
                    raise last_error
                raise MediaJobError("video_model_download_failed") from last_error
            os.replace(partial, path)
            finished += size
    atomic_write_json(root / "verified.json", {"revision": MODEL_REVISION, "repo": MODEL_REPO})
    return root
