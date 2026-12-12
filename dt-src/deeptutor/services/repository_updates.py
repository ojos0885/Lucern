"""Read-only checks for this distribution's private repository.

No public-upstream fallback and no token in argv, logs, responses or build metadata.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Callable

import httpx

from deeptutor.utils.subprocess_env import build_sanitized_env, sanitized_process_options

REPOSITORY = "ojos0885/Lucern"
BRANCH = "main"
REPOSITORY_URL = f"https://github.com/{REPOSITORY}"
API_ROOT = f"https://api.github.com/repos/{REPOSITORY}"
MANUAL_UPDATE_REASON = "privateUpdates.manualUpgrade"
_SHA = re.compile(r"^[0-9a-f]{40}$")
_ENDPOINT = re.compile(r"^(branches/main|releases/latest|compare/[0-9a-f]{40}\.\.\.[0-9a-f]{40})$")


def desktop_version(value: str) -> tuple[int, int, int] | None:
    """Stable vX.Y[.Z] only. Keep in sync with desktop/src/bundles.mjs."""
    match = re.fullmatch(r"v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(?:\.(0|[1-9][0-9]{0,8}))?", value.strip())
    if not match:
        return None
    return int(match[1]), int(match[2]), int(match[3] or 0)


def desktop_upgrade(target: str, core: str, *other_versions: str) -> bool:
    version = desktop_version(target)
    return version is not None and all(
        (installed := desktop_version(value)) is not None and version > installed
        for value in (core, *filter(None, other_versions))
    )


class RepositoryCheckError(RuntimeError):
    """Application-owned i18n key; never forward upstream stderr or response bodies."""


def installed_revision(package: Path | None = None) -> tuple[str, bool]:
    package = package or Path(__file__).resolve().parents[1]
    # Source checkouts must reflect their actual working tree, not a stale build stamp.
    for root in [package.parent, *package.parent.parents][:4]:
        if not (root / ".git").exists():
            continue
        try:
            options = dict(
                cwd=root,
                capture_output=True,
                text=True,
                timeout=3,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            revision = subprocess.run(
                ["git", "rev-parse", "HEAD"], **sanitized_process_options(options)
            ).stdout.strip()
            scopes = [
                str(package.relative_to(root)),
                str((package.parent / "web").relative_to(root)),
            ]
            dirty = subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=normal", "--", *scopes],
                **sanitized_process_options(options),
            ).stdout.strip()
            return (revision if _SHA.fullmatch(revision) else "", bool(dirty))
        except (OSError, ValueError, subprocess.SubprocessError):
            return "", False
    try:
        path = package / "_build_source.json"
        if path.stat().st_size > 4096:
            return "", False
        payload = json.loads(path.read_text(encoding="utf-8"))
        revision = payload.get("revision", "")
        if payload.get("repository") == REPOSITORY and payload.get("schema_version") == 1 and isinstance(revision, str) and _SHA.fullmatch(revision):
            return revision, bool(payload.get("dirty", False))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    # Packaged desktop builds also ship runtime/BUILD_COMMIT + runtime/BUILD_INFO.json.
    try:
        runtime_root = package.parents[1]
        if (runtime_root / "BUILD_INFO.json").is_file():
            commit_path = runtime_root / "BUILD_COMMIT"
            if commit_path.is_file() and commit_path.stat().st_size <= 128:
                revision = commit_path.read_text(encoding="utf-8").strip()
                if _SHA.fullmatch(revision):
                    return revision, False
    except (OSError, IndexError, ValueError):
        pass
    return "", False


def source_status(revision: str = "", dirty: bool = False) -> dict:
    return dict(repository=REPOSITORY, url=REPOSITORY_URL, branch=BRANCH,
                current_revision=revision, latest_revision="", comparison="unknown",
                dirty=dirty, compare_url="", checked=False)


def _check_response(status: int, payload: object, endpoint: str) -> object:
    if status == 404 and endpoint == "releases/latest":
        return None
    if status == 404 and endpoint.startswith("compare/"):
        # Main was readable; the installed commit may not have been pushed.
        return {"status": "unknown"}
    if status == 429 or (status == 403 and isinstance(payload, dict)
                         and "rate limit" in str(payload.get("message", "")).lower()):
        raise RepositoryCheckError("privateUpdates.rateLimited")
    if status in {401, 403, 404}:
        raise RepositoryCheckError("privateUpdates.accessRequired")
    if status != 200 or not isinstance(payload, dict):
        raise RepositoryCheckError("privateUpdates.checkFailed")
    return payload


def _gh_request(endpoint: str, timeout: float) -> object:
    executable = shutil.which("gh")
    if not executable:
        raise RepositoryCheckError("privateUpdates.accessRequired")
    try:
        # Explicit host defeats GH_HOST overrides. gh handles its existing login;
        # this program does not extract or save that credential.
        process = subprocess.run(
            [executable, "api", "--hostname", "github.com", "--method", "GET", "--include",
             f"repos/{REPOSITORY}/{endpoint}"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            env=build_sanitized_env(),
        )
        raw = process.stdout.replace("\r\n", "\n")
        if len(raw) > 2_000_000:
            raise RepositoryCheckError("privateUpdates.checkFailed")
        header, _, body = raw.partition("\n\n")
        match = re.match(r"HTTP/\S+ (\d{3})", header)
        if not match:
            raise RepositoryCheckError("privateUpdates.checkFailed")
        try:
            payload = json.loads(body)
        except ValueError:
            payload = None
        return _check_response(int(match[1]), payload, endpoint)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise RepositoryCheckError("privateUpdates.checkFailed") from None


async def request_metadata(endpoint: str, *, timeout: float = 8,
                           client_factory: Callable | None = None) -> object:
    if not _ENDPOINT.fullmatch(endpoint):
        raise RepositoryCheckError("privateUpdates.checkFailed")
    token = os.environ.get("DEEPTUTOR_UPDATE_GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Lucern-Update-Check"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    factory = client_factory or (lambda: httpx.AsyncClient(timeout=timeout, follow_redirects=False))
    try:
        async with factory() as client:
            response = await client.get(f"{API_ROOT}/{endpoint}", headers=headers, follow_redirects=False)
            if len(response.content) > 2_000_000:
                raise RepositoryCheckError("privateUpdates.checkFailed")
            try:
                payload = response.json()
            except ValueError:
                payload = None
            # For public repositories, anonymous HTTP succeeds directly with zero token or gh CLI.
            # Fall back to authenticated `gh` CLI only when anonymous HTTP cannot access the repo.
            if (
                client_factory is None
                and not token
                and response.status_code in {401, 403, 404}
                and not (response.status_code == 404 and (endpoint == "releases/latest" or endpoint.startswith("compare/")))
                and shutil.which("gh")
            ):
                return await asyncio.to_thread(_gh_request, endpoint, timeout)
            return _check_response(response.status_code, payload, endpoint)
    except RepositoryCheckError:
        raise
    except (httpx.HTTPError, ValueError):
        raise RepositoryCheckError("privateUpdates.checkFailed") from None


async def check_repository(*, client_factory=None, timeout=8, revision_reader=installed_revision):
    revision, dirty = await asyncio.to_thread(revision_reader)
    info = source_status(revision, dirty)
    branch = await request_metadata("branches/main", timeout=timeout, client_factory=client_factory)
    try:
        latest = branch["commit"]["sha"]
        if not isinstance(latest, str) or not _SHA.fullmatch(latest):
            raise ValueError()
    except (TypeError, KeyError, ValueError):
        raise RepositoryCheckError("privateUpdates.checkFailed") from None
    info.update(latest_revision=latest, checked=True)
    if dirty:
        info["comparison"] = "modified"
    elif revision == latest:
        info["comparison"] = "identical"
    elif revision:
        compare = await request_metadata(f"compare/{revision}...{latest}", timeout=timeout, client_factory=client_factory)
        info["comparison"] = {"ahead":"behind", "behind":"ahead", "diverged":"diverged", "identical":"identical"}.get(compare.get("status"), "unknown")
        info["compare_url"] = f"{REPOSITORY_URL}/compare/{revision}...{latest}"
    # A missing published installer is distinct from an inaccessible repository.
    release = await request_metadata("releases/latest", timeout=timeout, client_factory=client_factory)
    return info, release
