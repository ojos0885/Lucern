"""Version checks and durable, launcher-managed PyPI updates."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import errno
import hashlib
import hmac
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess  # nosec B404 - every launched argv is generated internally
import sys
import time
from typing import Any, Callable, Literal, Sequence
from urllib.parse import unquote, urljoin, urlsplit
import uuid

import httpx

from deeptutor.__version__ import __version__
from deeptutor.runtime.home import get_runtime_home
from deeptutor.runtime.process import is_process_alive
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.repository_updates import (
    API_ROOT,
    MANUAL_UPDATE_REASON,
    REPOSITORY_URL,
    RepositoryCheckError,
    check_repository,
    desktop_upgrade,
    desktop_version,
    installed_revision,
    source_status,
)
from deeptutor.utils.subprocess_env import sanitized_process_options

R2_RELEASES_HOST = "releases.lucern.cc"
R2_RELEASES_BASE_URL = f"https://{R2_RELEASES_HOST}"
R2_LATEST_RELEASE_URL = f"{R2_RELEASES_BASE_URL}/latest.json"
GITHUB_LATEST_RELEASE_URL = f"{API_ROOT}/releases/latest"
GITHUB_LATEST_RELEASE_WEB_URL = f"{REPOSITORY_URL}/releases/latest"
VERSION_CHECK_TTL_SECONDS = 24 * 60 * 60
LAUNCHER_PID_ENV = "DEEPTUTOR_LAUNCHER_PID"
SYSTEMD_UPDATE_REASON = (
    "In-app updates are unavailable under a systemd service because systemd may stop "
    "the update worker with the service. Stop the service, upgrade DeepTutor with "
    "the same Python environment, then start the service with systemctl."
)

InstallMode = Literal["pypi", "source", "docker", "unknown"]
JobStatus = Literal["pending", "handoff", "running", "restarting", "succeeded", "failed"]

_STABLE_VERSION = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$")
_CURRENT_VERSION = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?")


class VersionCheckError(RuntimeError):
    """Raised when official release metadata cannot be validated."""


class UpdateRequestError(RuntimeError):
    """Raised when a managed update cannot be scheduled safely."""


class UpdateInProgressError(UpdateRequestError):
    """Raised when another update already owns the durable active slot."""


@dataclass(frozen=True, slots=True)
class Installation:
    mode: InstallMode
    current_version: str
    automatic_update: bool
    command: str
    reason: str


@dataclass(frozen=True, slots=True)
class ReleaseInfo:
    version: str
    name: str
    published_at: str
    url: str
    excerpt: str
    migration_warning: bool
    installer_url: str = ""
    installer_name: str = ""
    installer_size: int = 0
    checksums_url: str = ""
    runtime_manifest_url: str = ""
    runtime_manifest_name: str = ""
    runtime_archive_url: str = ""
    runtime_archive_name: str = ""
    runtime_archive_size: int = 0
    asset_revision: str = ""

    @property
    def candidate_key(self) -> str:
        # Publication metadata may change independently of the selected binary.
        values = (self.version, self.checksums_url, self.installer_url, self.runtime_manifest_url,
                  self.runtime_archive_url, self.asset_revision)
        return hashlib.sha256(json.dumps(values).encode()).hexdigest()

    @property
    def runtime_ready(self) -> bool:
        return bool(self.runtime_manifest_url and self.runtime_archive_url and self.checksums_url)

    @property
    def installer_ready(self) -> bool:
        return bool(self.installer_url and self.checksums_url)


@dataclass(frozen=True, slots=True)
class VersionCheckResult:
    current_version: str
    release: ReleaseInfo | None
    checked_at: str
    cached: bool
    repository: dict[str, Any] | None = None

    def desktop_status(self, *, shell: str = "", core: str = "") -> str:
        if self.repository is not None and (
            self.repository.get("dirty") or self.repository.get("comparison") not in {"behind", "identical"}
        ):
            return "unverified"
        release = self.release
        if not release or not desktop_upgrade(release.version, self.current_version, shell, core):
            return "source" if self.update_available else "current"
        if release.runtime_ready or (sys.platform == "win32" and release.installer_ready):
            return "installable"
        return "preparing"

    @property
    def update_available(self) -> bool:
        if self.repository is not None:
            return self.repository.get("comparison") == "behind"
        return bool(self.release and _version_tuple(self.release.version) > _version_tuple(self.current_version))


@dataclass(frozen=True, slots=True)
class UpdateJob:
    id: str
    status: JobStatus
    current_version: str
    target_version: str
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    restart_home: str | None = None
    restart_argv: tuple[str, ...] = ()
    restart_count: int = 0
    schema_version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> UpdateJob:
        if payload.get("schema_version") != 1:
            raise ValueError("Unsupported update job")
        status = str(payload.get("status") or "")
        if status not in {"pending", "handoff", "running", "restarting", "succeeded", "failed"}:
            raise ValueError("Invalid update status")
        restart_home = _optional_string(payload.get("restart_home"))
        restart_argv = _validate_restart_argv(payload.get("restart_argv"), home=restart_home)
        return cls(
            id=str(payload["id"]),
            status=status,  # type: ignore[arg-type]
            current_version=_normalise_stable_version(str(payload["current_version"])),
            target_version=_normalise_stable_version(str(payload["target_version"])),
            created_at=str(payload["created_at"]),
            started_at=_optional_string(payload.get("started_at")),
            finished_at=_optional_string(payload.get("finished_at")),
            error=_optional_string(payload.get("error")),
            restart_home=restart_home,
            restart_argv=restart_argv,
            restart_count=int(payload.get("restart_count") or 0),
        )


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _version_tuple(value: str) -> tuple[int, int, int]:
    match = _CURRENT_VERSION.match(value.strip())
    if match is None:
        raise ValueError(f"Invalid DeepTutor version: {value}")
    major, minor, patch = match.groups()
    return (int(major), int(minor), int(patch) if patch is not None else 0)


def _normalise_stable_version(value: str) -> str:
    match = _STABLE_VERSION.fullmatch(value.strip())
    if match is None:
        raise ValueError("Update target must be a stable semantic version")
    major, minor, patch = match.groups()
    return f"{major}.{minor}.{patch}" if patch is not None else f"{major}.{minor}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _running_in_container() -> bool:
    configured = os.getenv("DEEPTUTOR_CONTAINER", "").strip().lower()
    return configured in {"1", "true", "yes", "on"} or any(
        marker.exists() for marker in (Path("/.dockerenv"), Path("/run/.containerenv"))
    )


def _distribution_direct_url() -> dict[str, Any] | None:
    try:
        distribution = importlib.metadata.distribution("deeptutor")
    except importlib.metadata.PackageNotFoundError:
        return None
    try:
        raw = distribution.read_text("direct_url.json")
        payload = json.loads(raw) if raw else {}
    except (OSError, ValueError):
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _running_from_source_checkout() -> bool:
    """Return whether the imported package lives in a Git source checkout."""
    try:
        checkout_root = Path(__file__).resolve().parents[2]
    except IndexError:
        return False
    return (checkout_root / ".git").exists() and (checkout_root / "pyproject.toml").is_file()


def _systemd_service_unit(cgroup_text: str) -> str | None:
    """Find the owning service unit, ignoring user managers and app scopes."""
    for line in cgroup_text.splitlines():
        fields = line.split(":", 2)
        if len(fields) != 3:
            continue
        # The nearest unit owns the process. A desktop app scope commonly sits
        # below user@1000.service, but is not itself that service's process.
        for component in reversed(fields[2].split("/")):
            if component.endswith(".scope"):
                break
            if component.endswith(".service"):
                if component.startswith("user@"):
                    break
                return component
    return None


def running_under_systemd_service() -> bool:
    """A detached process group does not escape a systemd service cgroup."""
    if sys.platform != "linux":
        return False
    try:
        membership = Path("/proc/self/cgroup").read_text(encoding="utf-8")
    except OSError:
        return bool(os.getenv("INVOCATION_ID"))
    if _systemd_service_unit(membership) is not None:
        return True
    # INVOCATION_ID can also be inherited by a desktop app scope. It is only
    # useful when a private cgroup namespace hides the actual unit path.
    visible_paths = [
        line.split(":", 2)[2] for line in membership.splitlines() if line.count(":") >= 2
    ]
    return bool(os.getenv("INVOCATION_ID")) and all(path in {"", "/"} for path in visible_paths)


def _detect_installation_layout() -> Installation:
    """Classify only layouts whose update ownership is unambiguous."""

    if _running_in_container():
        return Installation(
            mode="docker",
            current_version=__version__,
            automatic_update=False,
            command="docker pull ghcr.io/hkuds/deeptutor:latest",
            reason="Container images are updated and recreated by the Docker host.",
        )

    if _running_from_source_checkout():
        return Installation(
            mode="source",
            current_version=__version__,
            automatic_update=False,
            command="git pull && pip install -e .",
            reason="Source checkouts stay under the developer's Git workflow.",
        )

    direct_url = _distribution_direct_url()
    if direct_url is None:
        return Installation(
            mode="unknown",
            current_version=__version__,
            automatic_update=False,
            command="pip install -U deeptutor",
            reason="The running DeepTutor distribution could not be identified.",
        )
    if bool((direct_url.get("dir_info") or {}).get("editable")):
        return Installation(
            mode="source",
            current_version=__version__,
            automatic_update=False,
            command="git pull && pip install -e .",
            reason="Source checkouts stay under the developer's Git workflow.",
        )

    in_virtualenv = Path(sys.prefix).resolve() != Path(sys.base_prefix).resolve()
    if not direct_url and in_virtualenv:
        if running_under_systemd_service():
            return Installation(
                mode="pypi",
                current_version=__version__,
                automatic_update=False,
                command=f"{sys.executable} -m pip install -U deeptutor",
                reason=SYSTEMD_UPDATE_REASON,
            )
        from deeptutor.modules.catalog import installed_distributions

        modules = installed_distributions()
        command = "pip install -U deeptutor"
        if modules:
            command = f"{command} {' '.join(modules)}"
        return Installation(
            mode="pypi",
            current_version=__version__,
            automatic_update=True,
            command=command,
            reason="",
        )
    return Installation(
        mode="unknown",
        current_version=__version__,
        automatic_update=False,
        command="pip install -U deeptutor",
        reason=(
            "Automatic updates require a regular PyPI installation in an active virtual environment."
            if not direct_url
            else "This installation came from a local or direct package artifact."
        ),
    )


def detect_installation() -> Installation:
    # Public PyPI packages do not contain this private distribution's fixes.
    return replace(_detect_installation_layout(), automatic_update=False,
                   command="", reason=MANUAL_UPDATE_REASON)


class VersionCheckService:
    """Read the latest stable release with a process-local 24-hour cache."""

    def __init__(
        self,
        *,
        r2_latest_url: str = R2_LATEST_RELEASE_URL,
        api_url: str = GITHUB_LATEST_RELEASE_URL,
        latest_url: str = GITHUB_LATEST_RELEASE_WEB_URL,
        timeout: float = 8.0,
        ttl_seconds: float = VERSION_CHECK_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self._r2_latest_url = r2_latest_url
        self._api_url = api_url
        self._latest_url = latest_url
        self._timeout = timeout
        self._ttl_seconds = ttl_seconds
        self._cache_ttl = ttl_seconds
        self._asset_delay = 0
        self._inflight: asyncio.Task[VersionCheckResult] | None = None
        self._clock = clock
        self._client_factory = client_factory
        self._cache: VersionCheckResult | None = None
        self._cached_at: float | None = None
        self._lock = asyncio.Lock()

    def cached(self) -> VersionCheckResult | None:
        if self._cache is None or self._cached_at is None:
            return None
        if self._clock() - self._cached_at >= self._cache_ttl:
            return None
        return replace(self._cache, cached=True)

    def _remember(self, result: VersionCheckResult) -> VersionCheckResult:
        release = result.release
        target = _current_desktop_target()[0]
        incomplete = not release or not release.checksums_url or (
            bool(target) and (not release.runtime_ready or (target == "windows-x64" and not release.installer_ready))
        )
        if incomplete:
            if not self._cache or self._cache.release != release:
                self._asset_delay = 0
            self._asset_delay = min(300, max(30, self._asset_delay * 2))
        else:
            self._asset_delay = 0
        self._cache_ttl = min(self._ttl_seconds, self._asset_delay or self._ttl_seconds)
        self._cache, self._cached_at = result, self._clock()
        return result

    async def check(self, *, force: bool = False) -> VersionCheckResult:
        # A forced refresh joins any live network check. Cancelling one HTTP
        # request cannot cancel the shared fetch for another caller.
        async with self._lock:
            task = self._inflight
            if task is None or task.done():
                if not force and (cached := self.cached()) is not None:
                    return cached
                task = self._inflight = asyncio.create_task(self._refresh(force))
        return await asyncio.shield(task)

    async def _refresh(self, force: bool) -> VersionCheckResult:
        release = await self._fetch()
        return self._remember(VersionCheckResult(__version__, release, _now(), False))

    async def _fetch(self) -> ReleaseInfo:
        if self._r2_latest_url:
            r2_payload = await fetch_r2_latest_release(
                url=self._r2_latest_url,
                timeout=self._timeout,
                client_factory=self._client_factory,
            )
            if r2_payload is not None:
                try:
                    return _release_from_payload(r2_payload)
                except VersionCheckError:
                    pass
        factory = self._client_factory or (
            lambda: httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout, connect=5.0),
                follow_redirects=True,
            )
        )
        async with factory() as client:
            try:
                response = await client.get(
                    self._api_url,
                    headers={
                        "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                        "User-Agent": "DeepTutor-Version-Check",
                    },
                )
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError):
                return await self._fetch_latest_redirect(client)
        return _release_from_payload(payload)

    async def _fetch_latest_redirect(self, client: httpx.AsyncClient) -> ReleaseInfo:
        """Resolve GitHub's rate-limit-free latest-release redirect."""

        try:
            response = await client.head(
                self._latest_url,
                headers={"User-Agent": "DeepTutor-Version-Check"},
                follow_redirects=False,
            )
            if response.is_redirect:
                location = response.headers.get("location", "").strip()
                if not location:
                    raise VersionCheckError("The latest stable release is unavailable")
                release_url = urljoin(str(response.url), location)
            else:
                response.raise_for_status()
                release_url = str(response.url)
        except httpx.HTTPError as exc:
            # The release URL is public and carries no credentials, so the
            # transport reason is safe to show — and it is the difference
            # between "try again" and "you are offline" / "your proxy blocked
            # github.com".
            raise VersionCheckError(f"Unable to check for updates: {exc}") from None
        return _release_from_latest_url(release_url)


_TRUSTED_RELEASE_DOWNLOAD_HOSTS = frozenset(
    {
        R2_RELEASES_HOST,
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }
)
_SAFE_INSTALLER_NAME = re.compile(r"^[A-Za-z0-9._-]+\.exe$")
_SAFE_RUNTIME_MANIFEST_NAME = re.compile(r"^[A-Za-z0-9._-]+\.manifest\.json$")
_SAFE_RUNTIME_ARCHIVE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_-]*\.tar\.gz$")
_SHA256_HEX = re.compile(r"^[0-9a-fA-F]{64}$")
_COMMIT_SHA_HEX = re.compile(r"^[0-9a-f]{40}$")
_MAX_INSTALLER_BYTES = 1_500_000_000
_RANGE_CONCURRENCY = 6
_RANGE_MIN_FILE_BYTES = 4 * 1024 * 1024
_RANGE_CHUNK_BYTES = 4 * 1024 * 1024
_RANGE_MAX_CHUNKS = 128
_RANGE_MAX_CHUNK_RETRIES = 2
_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+)$", re.IGNORECASE)


class _RangeNotSupported(Exception):
    """Signal that the origin does not honor HTTP byte-range requests cleanly."""


def _current_desktop_target() -> tuple[str, str, str]:
    """Return (target_id, node_platform, node_arch) for the active host."""
    if sys.platform == "win32":
        return "windows-x64", "win32", "x64"
    if sys.platform == "darwin":
        machine = platform.machine().lower()
        arch = "arm64" if machine in {"arm64", "aarch64"} else "x64"
        return f"macos-{arch}", "darwin", arch
    return "", sys.platform, ""


def _parse_release_asset_parts(value: str) -> tuple[str, str, str] | None:
    """Validate a trusted release asset URL and return ``(host, tag, filename)``."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or parsed.query
        or parsed.fragment
    ):
        return None
    host = (parsed.hostname or "").lower()
    if host == "github.com":
        prefix = f"/{REPOSITORY_URL.removeprefix('https://github.com/')}/releases/download/"
    elif host == R2_RELEASES_HOST:
        prefix = "/releases/"
    else:
        return None
    if not parsed.path.startswith(prefix):
        return None
    rest = unquote(parsed.path.removeprefix(prefix))
    parts = rest.split("/")
    if len(parts) != 2:
        return None
    tag, name = parts
    if not tag or not name or tag in {".", ".."} or name in {".", ".."} or "\\" in rest:
        return None
    return host, tag, name


def _trusted_release_asset_url(value: str) -> str:
    return str(value or "").strip() if _parse_release_asset_parts(value) is not None else ""


def _release_asset_mirror_candidates(value: str) -> tuple[str, ...]:
    """Return trusted download URLs ordered R2 primary -> GitHub Releases fallback."""
    parsed = _parse_release_asset_parts(value)
    if parsed is None:
        return ()
    _, tag, name = parsed
    r2_url = f"{R2_RELEASES_BASE_URL}/releases/{tag}/{name}"
    github_url = f"{REPOSITORY_URL}/releases/download/{tag}/{name}"
    return (r2_url, github_url)


def _trusted_redirect_target(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and (parsed.hostname or "").lower() in _TRUSTED_RELEASE_DOWNLOAD_HOSTS
        and parsed.username is None
        and parsed.password is None
        and port in {None, 443}
    )


async def fetch_r2_latest_release(
    *,
    url: str = R2_LATEST_RELEASE_URL,
    timeout: float = 8.0,
    client_factory: Callable[[], httpx.AsyncClient] | None = None,
) -> dict[str, Any] | None:
    """Fetch ``latest.json`` from the trusted Cloudflare R2 mirror; return None when unavailable."""
    clean = str(url or "").strip()
    if not clean or not _trusted_redirect_target(clean):
        return None
    factory = client_factory or (
        lambda: httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=5.0),
            follow_redirects=False,
        )
    )
    try:
        async with factory() as client:
            current = clean
            for _ in range(4):
                if not _trusted_redirect_target(current):
                    return None
                response = await client.get(
                    current,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "Lucern-Update-Check",
                    },
                    follow_redirects=False,
                )
                if response.is_redirect:
                    loc = response.headers.get("location", "").strip()
                    if not loc:
                        return None
                    current = urljoin(current, loc)
                    continue
                if response.status_code != 200 or len(response.content) > 2_000_000:
                    return None
                payload = response.json()
                return payload if isinstance(payload, dict) else None
    except (httpx.HTTPError, ValueError):
        return None
    return None


def _extract_release_assets(
    payload: dict[str, Any],
) -> tuple[str, str, int, str, str, str, str, str, int]:
    assets = payload.get("assets")
    if not isinstance(assets, list):
        return "", "", 0, "", "", "", "", "", 0
    target, _, arch = _current_desktop_target()
    tag = str(payload.get("tag_name") or "")
    literal_version = tag.removeprefix("v").lower()
    version = re.escape(literal_version)
    chosen: dict[str, tuple[int, str, str, int]] = {}
    for item in assets:
        if not isinstance(item, dict) or item.get("state", "uploaded") != "uploaded":
            continue
        name = str(item.get("name") or "").strip()
        url = _trusted_release_asset_url(str(item.get("browser_download_url") or ""))
        if not name or not url:
            continue
        parsed_parts = _parse_release_asset_parts(url)
        if parsed_parts is None or parsed_parts[1] != tag or parsed_parts[2] != name:
            continue
        low = name.lower()
        if name == "SHA256SUMS.txt":
            kind, rank = "sums", 0
        elif _SAFE_INSTALLER_NAME.fullmatch(name) and re.fullmatch(
            rf"(?:lucern|open[-_]?deeptutor)(?:-windows(?:-x64)?)?(?:-v?{version})?-setup\.exe", low
        ):
            kind = "installer"
            rank = 0 if re.fullmatch(rf"lucern-windows-v{version}-setup\.exe", low) else 1 if literal_version in low else 2
        elif target and _SAFE_RUNTIME_MANIFEST_NAME.fullmatch(name) and re.fullmatch(
            rf"(?:lucern-runtime|open-deeptutor-(?:runtime|core))-v?{version}-{re.escape(target)}\.manifest\.json", low
        ):
            kind, rank = "manifest", 0 if low.startswith("lucern-runtime-v") else 1
        elif arch and _SAFE_RUNTIME_ARCHIVE_NAME.fullmatch(name) and re.fullmatch(
            rf"(?:open-deeptutor-core|lucern-runtime)-v?{version}(?:-[a-f0-9]{{7,40}})?-(?:{re.escape(target)}|{arch})\.tar\.gz", low
        ):
            kind = "archive"
            rank = 0 if re.fullmatch(rf"open-deeptutor-core-{version}-[a-f0-9]{{9}}-{arch}\.tar\.gz", low) else 1
        else:
            continue
        if kind not in chosen or rank < chosen[kind][0]:
            size = item.get("size")
            chosen[kind] = (rank, url, name, size if isinstance(size, int) and size > 0 else 0)
    empty = (0, "", "", 0)
    _, setup, setup_name, setup_size = chosen.get("installer", empty)
    _, manifest, manifest_name, _ = chosen.get("manifest", empty)
    _, archive, archive_name, archive_size = chosen.get("archive", empty)
    return (setup, setup_name, setup_size, chosen.get("sums", empty)[1],
            manifest, manifest_name, archive, archive_name, archive_size)


def _release_from_payload(payload: Any) -> ReleaseInfo:
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        raise VersionCheckError("The latest stable release is unavailable")
    try:
        version = _normalise_stable_version(str(payload.get("tag_name") or ""))
    except ValueError:
        raise VersionCheckError("The latest release has an invalid version") from None
    url = str(payload.get("html_url") or "").strip()
    if not url.startswith(f"{REPOSITORY_URL}/releases/tag/"):
        raise VersionCheckError("The latest release has an invalid URL")
    body = str(payload.get("body") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    excerpt = _plain_release_excerpt(body)
    lowered = body.lower()
    migration_warning = bool(
        re.search(
            r"breaking chang|migration(?: needed| required)|database migration|run migration|migrate your",
            lowered,
        )
    )
    (
        installer_url,
        installer_name,
        installer_size,
        checksums_url,
        runtime_manifest_url,
        runtime_manifest_name,
        runtime_archive_url,
        runtime_archive_name,
        runtime_archive_size,
    ) = _extract_release_assets(payload)
    selected = {installer_url, checksums_url, runtime_manifest_url, runtime_archive_url} - {""}
    assets = payload.get("assets")
    revisions = sorted(
        (str(item["browser_download_url"]), str(item.get("id", "")), str(item.get("digest", "")),
         str(item.get("updated_at", "")), str(item.get("size", "")))
        for item in (assets if isinstance(assets, list) else []) if isinstance(item, dict)
        and isinstance(item.get("browser_download_url"), str) and item["browser_download_url"] in selected
    )
    return ReleaseInfo(
        asset_revision=hashlib.sha256(json.dumps(revisions).encode()).hexdigest(),
        version=version,
        name=str(payload.get("name") or "").strip(),
        published_at=str(payload.get("published_at") or "").strip(),
        url=url,
        excerpt=excerpt,
        migration_warning=migration_warning,
        installer_url=installer_url,
        installer_name=installer_name,
        installer_size=installer_size,
        checksums_url=checksums_url,
        runtime_manifest_url=runtime_manifest_url,
        runtime_manifest_name=runtime_manifest_name,
        runtime_archive_url=runtime_archive_url,
        runtime_archive_name=runtime_archive_name,
        runtime_archive_size=runtime_archive_size,
    )


def _release_from_latest_url(value: str) -> ReleaseInfo:
    """Build minimal release metadata from GitHub's trusted latest redirect."""

    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise VersionCheckError("The latest release has an invalid URL") from None
    prefix = "/ojos0885/Lucern/releases/tag/"
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or not parsed.path.startswith(prefix)
    ):
        raise VersionCheckError("The latest release has an invalid URL")
    tag = unquote(parsed.path.removeprefix(prefix))
    if not tag or "/" in tag:
        raise VersionCheckError("The latest release has an invalid version")
    try:
        version = _normalise_stable_version(tag)
    except ValueError:
        raise VersionCheckError("The latest release has an invalid version") from None
    return ReleaseInfo(
        version=version,
        name=f"Lucern {version}",
        published_at="",
        url=f"https://github.com{parsed.path}",
        excerpt="",
        migration_warning=False,
    )


def _plain_release_excerpt(body: str) -> str:
    """Turn GitHub-flavoured release notes into a compact settings-page summary."""

    text = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"^\s{0,3}#{1,6}\s+.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"!\[([^]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"<https?://[^>]+>", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"(?m)^\s*(?:>|[-+*]|\d+[.)])\s+", "", text)
    text = re.sub(r"[*_~`]", "", text)

    lines: list[str] = []
    for line in text.splitlines():
        clean = re.sub(r"\s+", " ", line).strip()
        if re.match(r"^(?:release date|published)\s*:", clean, flags=re.IGNORECASE):
            continue
        if clean:
            lines.append(clean)
    summary = "\n\n".join(lines)
    return summary if len(summary) <= 640 else f"{summary[:637].rstrip()}..."


def _parse_repository_release_payload(payload: dict[str, Any]) -> ReleaseInfo:
    # Release tags support two-part (v1.0) and three-part / suffixed tags (v1.0.1, v1.7.2-r68.2).
    tag = str(payload.get("tag_name") or "")
    match = re.fullmatch(r"v?(\d+\.\d+(?:\.\d+)?)([-+.][A-Za-z0-9._-]+)?", tag)
    if match is None:
        raise RepositoryCheckError("privateUpdates.invalidRelease")
    base = _release_from_payload({**payload, "tag_name": tag[:match.end(1)]})
    return replace(base, version=tag.removeprefix("v"))


class RepositoryVersionCheckService(VersionCheckService):
    """Compare this installed build with R2 latest mirror first, falling back to GitHub main."""

    def __init__(self, *, revision_reader=None, **kwargs):
        super().__init__(**kwargs)
        self._revision_reader = revision_reader
        self._last_failure: tuple[float, str] | None = None

    async def _try_refresh_from_r2(self) -> VersionCheckResult | None:
        if not self._r2_latest_url:
            return None
        payload = await fetch_r2_latest_release(
            url=self._r2_latest_url,
            timeout=self._timeout,
            client_factory=self._client_factory,
        )
        if payload is None:
            return None
        try:
            release = _parse_repository_release_payload(payload)
        except (RepositoryCheckError, VersionCheckError):
            return None
        commit_sha = str(payload.get("commit_sha") or "").strip().lower()
        if not _COMMIT_SHA_HEX.fullmatch(commit_sha):
            return None
        reader = self._revision_reader or installed_revision
        revision, dirty = await asyncio.to_thread(reader)
        info = source_status(revision, dirty)
        info.update(latest_revision=commit_sha, checked=True)
        if dirty:
            info["comparison"] = "modified"
        elif revision == commit_sha:
            info["comparison"] = "identical"
        elif revision and desktop_upgrade(release.version, __version__):
            info["comparison"] = "behind"
            info["compare_url"] = f"{REPOSITORY_URL}/compare/{revision}...{commit_sha}"
        elif revision:
            # Local commit differs without being an older release (untagged main or ahead/diverged):
            # fall back to GitHub commit comparison so exact branch relationship is preserved.
            return None
        return VersionCheckResult(__version__, release, _now(), False, info)

    async def _refresh(self, force: bool) -> VersionCheckResult:
        if not force and self._last_failure and self._clock() - self._last_failure[0] < 60:
            raise VersionCheckError(self._last_failure[1])
        try:
            r2_result = await self._try_refresh_from_r2()
            if r2_result is not None:
                self._last_failure = None
                return self._remember(r2_result)
            options = {"client_factory": self._client_factory, "timeout": self._timeout}
            if self._revision_reader is not None:
                options["revision_reader"] = self._revision_reader
            repository, payload = await check_repository(**options)
            release = _parse_repository_release_payload(payload) if payload is not None else None
            result = VersionCheckResult(__version__, release, _now(), False, repository)
        except (RepositoryCheckError, VersionCheckError) as exc:
            self._cache = None
            self._cached_at = None
            message = str(exc) if isinstance(exc, RepositoryCheckError) else "privateUpdates.invalidRelease"
            self._last_failure = (self._clock(), message)
            raise VersionCheckError(message) from None
        self._last_failure = None
        return self._remember(result)


def update_store_root(home: str | Path | None = None) -> Path:
    return get_runtime_home(home) / "data" / "user" / "update"


class UpdateJobStore:
    """Persist one update job across the launcher restart boundary."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.state_path = self.root / "state.json"
        self.active_path = self.root / "active"
        self.log_path = self.root / "worker.log"

    def create(self, *, current_version: str, target_version: str) -> UpdateJob:
        current = _normalise_stable_version(current_version)
        target = _normalise_stable_version(target_version)
        if _version_tuple(target) <= _version_tuple(current):
            raise UpdateRequestError("No newer DeepTutor release is available")
        self.root.mkdir(parents=True, exist_ok=True)
        job = UpdateJob(
            id=uuid.uuid4().hex,
            status="pending",
            current_version=current,
            target_version=target,
            created_at=_now(),
        )
        try:
            descriptor = os.open(self.active_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise UpdateInProgressError("Another update is already in progress") from exc
        try:
            os.write(descriptor, job.id.encode("ascii"))
        finally:
            os.close(descriptor)
        try:
            self._write(job)
        except Exception:
            self.release(job.id)
            raise
        return job

    def load(self) -> UpdateJob:
        payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Invalid update job")
        return UpdateJob.from_dict(payload)

    def prepare_handoff(
        self,
        job_id: str,
        *,
        home: Path,
        restart_argv: Sequence[str],
    ) -> UpdateJob:
        current = self.load()
        resolved_home = str(home.resolve())
        if current.id != job_id or current.status != "pending":
            raise RuntimeError("Update job is not awaiting launcher handoff")
        updated = replace(
            current,
            status="handoff",
            restart_home=resolved_home,
            restart_argv=_validate_restart_argv(tuple(restart_argv), home=resolved_home),
        )
        self._write(updated)
        return updated

    def mark_running(self, job_id: str) -> UpdateJob:
        return self._transition(job_id, expected={"handoff"}, status="running")

    def mark_restarting(self, job_id: str) -> UpdateJob:
        current = self.load()
        if current.id != job_id or current.status != "running":
            raise RuntimeError("Update job is not ready to restart")
        updated = replace(
            current,
            status="restarting",
            restart_count=current.restart_count + 1,
        )
        self._write(updated)
        return updated

    def mark_succeeded(self, job_id: str) -> UpdateJob:
        return self._transition(job_id, expected={"restarting"}, status="succeeded")

    def mark_failed(self, job_id: str, error: str) -> UpdateJob:
        return self._transition(
            job_id,
            expected={"pending", "handoff", "running", "restarting"},
            status="failed",
            error=(error or "Update failed")[:1000],
        )

    def _transition(
        self,
        job_id: str,
        *,
        expected: set[JobStatus],
        status: JobStatus,
        error: str | None = None,
    ) -> UpdateJob:
        current = self.load()
        if current.id != job_id or current.status not in expected:
            raise RuntimeError("Update job changed while it was running")
        timestamp = _now()
        updated = replace(
            current,
            status=status,
            started_at=timestamp if status == "running" else current.started_at,
            finished_at=timestamp if status in {"succeeded", "failed"} else current.finished_at,
            error=error,
        )
        self._write(updated)
        if status in {"succeeded", "failed"}:
            self.release(job_id)
        return updated

    def release(self, job_id: str) -> None:
        try:
            owner = self.active_path.read_text(encoding="ascii")
        except OSError:
            return
        if owner == job_id:
            self.active_path.unlink(missing_ok=True)

    def _write(self, job: UpdateJob) -> None:
        atomic_write_json(self.state_path, job.to_dict())


def _validate_restart_argv(value: object, *, home: str | None) -> tuple[str, ...]:
    if value in (None, (), []):
        return ()
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(argument, str) or not argument for argument in value
    ):
        raise ValueError("Invalid restart arguments")
    argv = tuple(value)
    valid = home is not None and argv[:3] == ("start", "--home", home)
    if not valid or argv[3:] not in {(), ("--dev",)}:
        raise ValueError("Invalid restart arguments")
    return argv


def launcher_available() -> bool:
    raw = os.getenv(LAUNCHER_PID_ENV, "").strip()
    try:
        pid = int(raw)
    except ValueError:
        return False
    return is_process_alive(pid)


def launch_update_worker(store_root: Path, *, parent_pid: int) -> None:
    """Launch the trusted worker outside the process tree being replaced."""

    command = [
        sys.executable,
        "-m",
        "deeptutor.runtime.update_worker",
        "--store-root",
        str(store_root.resolve()),
        "--parent-pid",
        str(parent_pid),
    ]
    store_root.mkdir(parents=True, exist_ok=True)
    log_path = store_root / "worker.log"
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stderr": subprocess.STDOUT,
        "close_fds": True,
        "shell": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
            | subprocess.DETACHED_PROCESS  # type: ignore[attr-defined]
        )
    else:
        kwargs["start_new_session"] = True
    with log_path.open("a", encoding="utf-8") as log:
        subprocess.Popen(command, stdout=log, **sanitized_process_options(kwargs))  # nosec B603


DesktopUpdateStatus = Literal[
    "idle",
    "downloading",
    "verifying",
    "staging",
    "ready_to_restart",
    "restarting",
    "launching",
    "launched",
    "failed",
]

DesktopUpdateStrategy = Literal["", "runtime", "installer"]


@dataclass(frozen=True, slots=True)
class DesktopUpdateState:
    status: DesktopUpdateStatus = "idle"
    strategy: DesktopUpdateStrategy = ""
    version: str = ""
    installer_name: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    percent: int = 0
    installer_path: str = ""
    manifest_path: str = ""
    manifest_sha256: str = ""
    delta_manifest_path: str = ""
    delta_base_path: str = ""
    archive_sha256: str = ""
    installer_sha256: str = ""
    runtime_id: str = ""
    operation_id: str = ""
    residual_files: tuple[str, ...] = ()
    failure_cause: str = ""
    error: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_sha256_for_asset(checksums_text: str, asset_name: str) -> str:
    """Extract the 64-char hex SHA-256 matching ``asset_name`` from SHA256SUMS.txt."""
    target = Path(asset_name).name
    if not target:
        return ""
    for raw_line in str(checksums_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, fname = parts[0].strip(), parts[1].strip().lstrip("*").strip()
        if Path(fname).name == target and _SHA256_HEX.fullmatch(digest):
            return digest.lower()
    return ""


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(256 * 1024):
            h.update(chunk)
    return h.hexdigest().lower()


def _is_managed_update_artifact(name: str) -> bool:
    return bool(
        _SAFE_INSTALLER_NAME.fullmatch(name)
        or _SAFE_RUNTIME_MANIFEST_NAME.fullmatch(name)
        or _SAFE_RUNTIME_ARCHIVE_NAME.fullmatch(name)
        or re.fullmatch(
            r"Lucern-Delta-v[0-9.]+-to-v[0-9.]+-(windows-x64|macos-(arm64|x64))\.delta(?:\.json)?",
            name,
        )
    )


def _prune_expired_update_downloads(
    target_dir: Path,
    *,
    keep_names: set[str] | frozenset[str] = frozenset(),
) -> list[str]:
    """Best-effort cleanup of older version installers/archives/manifests in ``downloads/``.

    Reclaims disk space before downloading or staging a newer release so expired
    artifacts never accumulate across upgrades and trigger ENOSPC on staging.
    Never removes active ``.part`` files, ``installer-handoff.json``, symlinks,
    directories, non-update files, or filenames listed in ``keep_names``.
    """
    if not target_dir.is_dir():
        return []
    keep = {Path(name).name for name in keep_names if name}
    removed: list[str] = []
    try:
        entries = list(target_dir.iterdir())
    except OSError:
        return []
    for entry in entries:
        name = entry.name
        if (
            name in keep
            or name == "installer-handoff.json"
            or name.endswith(".part")
            or not _is_managed_update_artifact(name)
        ):
            continue
        try:
            if entry.is_symlink() or not entry.is_file():
                continue
            entry.unlink(missing_ok=True)
            removed.append(name)
        except OSError:
            continue
    return removed


def _launch_windows_installer(installer_path: Path, *, silent_autostart: bool = True) -> None:
    resolved = installer_path.resolve()
    args = [str(resolved), "/S", "/AUTOSTART"] if silent_autostart else [str(resolved)]
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "shell": False,
    }
    if os.name == "nt":
        create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
            | subprocess.DETACHED_PROCESS  # type: ignore[attr-defined]
            | (create_no_window if silent_autostart else 0)
        )
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(args, **sanitized_process_options(kwargs))  # nosec B603


class DesktopInstallerUpdater:
    """Two-tier desktop updater: Plan 2 parallel runtime hot-switch + Plan 1 silent NSIS fallback."""

    def __init__(
        self,
        *,
        download_dir: Path | None = None,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
        launcher_fn: Callable[[Path], None] | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._download_dir = download_dir
        self._client_factory = client_factory
        self._launcher_fn = launcher_fn or _launch_windows_installer
        self._timeout = timeout
        self._state = DesktopUpdateState()
        self._runtime_id = ""
        self._active_release: ReleaseInfo | None = None
        self._task: asyncio.Task[DesktopUpdateState] | None = None
        self._shell_version = ""
        self._delta_attempted = False
        self._min_shell = ""
        self._parts: list[Path] = []
        self._installer_digest = ""
        self._lock = asyncio.Lock()

    def state(self) -> DesktopUpdateState:
        return self._state

    def _set_state(self, **changes: Any) -> DesktopUpdateState:
        self._state = replace(self._state, updated_at=_now(), **changes)
        return self._state

    def _target_dir(self) -> Path:
        return Path(self._download_dir) if self._download_dir is not None else (update_store_root() / "downloads")

    def _new_client(self) -> httpx.AsyncClient:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.AsyncClient(
            timeout=httpx.Timeout(connect=15.0, read=self._timeout, write=15.0, pool=15.0),
            limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
            follow_redirects=False,
        )

    async def _fetch_bytes_checked(self, client: httpx.AsyncClient, url: str, *, max_bytes: int = 65_536) -> bytes:
        current = url
        headers = {"User-Agent": "Lucern-Desktop-Updater"}
        for _ in range(6):
            if not _trusted_redirect_target(current):
                raise UpdateRequestError("privateUpdates.untrustedDownload")
            response = await client.get(current, headers=headers, follow_redirects=False)
            if response.is_redirect:
                loc = response.headers.get("location", "").strip()
                if not loc:
                    raise UpdateRequestError("privateUpdates.downloadFailed")
                current = urljoin(current, loc)
                continue
            response.raise_for_status()
            if len(response.content) > max_bytes:
                raise UpdateRequestError("privateUpdates.downloadFailed")
            return response.content
        raise UpdateRequestError("privateUpdates.downloadFailed")

    async def _fetch_text_checked(self, client: httpx.AsyncClient, url: str, *, max_bytes: int = 65_536) -> str:
        raw = await self._fetch_bytes_checked(client, url, max_bytes=max_bytes)
        return raw.decode("utf-8", errors="strict")

    async def _probe_range_support(
        self,
        client: httpx.AsyncClient,
        url: str,
    ) -> tuple[str, int] | None:
        """Probe whether ``url`` supports byte-range requests and meets the parallel threshold."""
        current = url
        headers = {
            "User-Agent": "Lucern-Desktop-Updater",
            "Accept-Encoding": "identity",
        }
        try:
            for _ in range(6):
                if not _trusted_redirect_target(current):
                    raise UpdateRequestError("privateUpdates.untrustedDownload")
                response = await client.head(current, headers=headers, follow_redirects=False)
                if response.is_redirect:
                    loc = response.headers.get("location", "").strip()
                    if not loc:
                        return None
                    current = urljoin(current, loc)
                    continue
                if response.status_code != 200:
                    return None
                accept_ranges = (response.headers.get("accept-ranges") or "").lower()
                if "bytes" not in accept_ranges:
                    return None
                raw_len = (response.headers.get("content-length") or "").strip()
                if not raw_len.isdigit():
                    return None
                total = int(raw_len)
                if total < _RANGE_MIN_FILE_BYTES or total > _MAX_INSTALLER_BYTES:
                    return None
                # A signed HEAD redirect can be method-specific and transient.
                # Each GET must acquire its own redirect from the trusted origin.
                return url, total
        except UpdateRequestError:
            raise
        except httpx.HTTPError:
            return None
        return None

    async def _download_range_chunks_checked(
        self,
        client: httpx.AsyncClient,
        resolved_url: str,
        part_path: Path,
        total: int,
        *,
        expected_sha: str = "",
    ) -> str:
        """Download ``resolved_url`` via 4-6 concurrent HTTP Range workers with disk chunk resume."""
        chunk_size = max(_RANGE_CHUNK_BYTES, math.ceil(total / _RANGE_MAX_CHUNKS))
        spans: list[tuple[int, int, int]] = []
        offset = 0
        idx = 0
        while offset < total:
            end = min(total - 1, offset + chunk_size - 1)
            spans.append((idx, offset, end))
            offset = end + 1
            idx += 1

        chunks_dir = part_path.parent / f"{part_path.name}.chunks"
        meta_path = chunks_dir / "meta.json"
        expected_meta = {
            "asset": hashlib.sha256(resolved_url.encode()).hexdigest(),
            "sha256": expected_sha,
            "total": total,
            "chunk_size": chunk_size,
            "count": len(spans),
        }
        reusable = False
        if meta_path.is_file():
            try:
                existing_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                reusable = existing_meta == expected_meta
            except (OSError, ValueError):
                reusable = False
        if not reusable:
            shutil.rmtree(chunks_dir, ignore_errors=True)
            chunks_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(meta_path, expected_meta)

        completed_chunks: set[int] = set()
        downloaded = 0
        for chunk_idx, start, end in spans:
            chunk_path = chunks_dir / f"chunk-{chunk_idx:04d}.bin"
            expected_len = end - start + 1
            try:
                if chunk_path.is_file() and chunk_path.stat().st_size == expected_len:
                    completed_chunks.add(chunk_idx)
                    downloaded += expected_len
            except OSError:
                continue

        last_pct = -1

        def _report_progress() -> None:
            nonlocal last_pct
            pct = int(min(99, round((downloaded / total) * 100))) if total > 0 else 0
            if pct != last_pct or downloaded >= total:
                last_pct = pct
                self._set_state(
                    status="downloading",
                    downloaded_bytes=min(downloaded, total),
                    total_bytes=total,
                    percent=pct,
                )

        if downloaded > 0:
            _report_progress()

        sem = asyncio.Semaphore(max(1, min(_RANGE_CONCURRENCY, len(spans))))

        async def _fetch_chunk(chunk_idx: int, start: int, end: int) -> None:
            nonlocal downloaded
            if chunk_idx in completed_chunks:
                return
            expected_len = end - start + 1
            chunk_path = chunks_dir / f"chunk-{chunk_idx:04d}.bin"
            tmp_path = chunks_dir / f"chunk-{chunk_idx:04d}.bin.tmp"
            range_headers = {
                "User-Agent": "Lucern-Desktop-Updater",
                "Accept-Encoding": "identity",
                "Range": f"bytes={start}-{end}",
            }
            last_exc: Exception | None = None
            for attempt in range(_RANGE_MAX_CHUNK_RETRIES + 1):
                chunk_written = 0
                try:
                    current = resolved_url
                    for _ in range(6):
                        if not _trusted_redirect_target(current):
                            raise UpdateRequestError("privateUpdates.untrustedDownload")
                        async with client.stream(
                            "GET",
                            current,
                            headers=range_headers,
                            follow_redirects=False,
                        ) as response:
                            if response.is_redirect:
                                loc = response.headers.get("location", "").strip()
                                if not loc:
                                    raise UpdateRequestError("privateUpdates.downloadFailed")
                                current = urljoin(current, loc)
                                continue
                            if response.status_code == 200:
                                raise _RangeNotSupported("origin ignored Range header")
                            response.raise_for_status()
                            if response.status_code != 206:
                                raise _RangeNotSupported(
                                    f"unexpected status {response.status_code}"
                                )
                            cr_raw = (response.headers.get("content-range") or "").strip()
                            match = _CONTENT_RANGE_RE.fullmatch(cr_raw)
                            if match is None:
                                raise _RangeNotSupported("missing Content-Range header")
                            cr_start, cr_end, cr_total = (
                                int(match.group(1)),
                                int(match.group(2)),
                                int(match.group(3)),
                            )
                            if (cr_start, cr_end, cr_total) != (start, end, total):
                                raise _RangeNotSupported("Content-Range bounds mismatch")
                            with tmp_path.open("wb") as fh:
                                async for piece in response.aiter_bytes(chunk_size=128 * 1024):
                                    if not piece:
                                        continue
                                    chunk_written += len(piece)
                                    if chunk_written > expected_len:
                                        raise _RangeNotSupported(
                                            "chunk exceeded expected byte range"
                                        )
                                    fh.write(piece)
                                    downloaded += len(piece)
                                    _report_progress()
                            break
                    else:
                        raise UpdateRequestError("privateUpdates.downloadFailed")
                    if chunk_written != expected_len:
                        raise httpx.ReadError(
                            f"truncated range chunk {chunk_idx}: {chunk_written}/{expected_len}"
                        )
                    os.replace(tmp_path, chunk_path)
                    return
                except (UpdateRequestError, _RangeNotSupported):
                    if chunk_written:
                        downloaded = max(0, downloaded - chunk_written)
                    tmp_path.unlink(missing_ok=True)
                    raise
                except httpx.HTTPError as exc:
                    if chunk_written:
                        downloaded = max(0, downloaded - chunk_written)
                    tmp_path.unlink(missing_ok=True)
                    last_exc = exc
                    if attempt < _RANGE_MAX_CHUNK_RETRIES:
                        await asyncio.sleep(0.25 * (attempt + 1))
                        continue
                    raise
            if last_exc is not None:
                raise last_exc

        async def _guarded(chunk_idx: int, start: int, end: int) -> None:
            async with sem:
                await _fetch_chunk(chunk_idx, start, end)

        workers = [asyncio.create_task(_guarded(*span)) for span in spans]
        try:
            await asyncio.gather(*workers)
        finally:
            # gather propagates the first failure without stopping its siblings.
            # Drain writers before cleanup, cancellation or a single-stream retry.
            for worker in workers:
                if not worker.done():
                    worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

        # Assemble chunks in order while computing streaming SHA-256.
        def _assemble_and_hash() -> str:
            hasher = hashlib.sha256()
            written_total = 0
            part_path.parent.mkdir(parents=True, exist_ok=True)
            with part_path.open("wb") as out_fh:
                for chunk_idx, start, end in spans:
                    expected_len = end - start + 1
                    chunk_path = chunks_dir / f"chunk-{chunk_idx:04d}.bin"
                    chunk_bytes = 0
                    with chunk_path.open("rb") as in_fh:
                        while buf := in_fh.read(256 * 1024):
                            out_fh.write(buf)
                            hasher.update(buf)
                            chunk_bytes += len(buf)
                    if chunk_bytes != expected_len:
                        raise UpdateRequestError("privateUpdates.downloadFailed")
                    written_total += chunk_bytes
            if written_total != total:
                raise UpdateRequestError("privateUpdates.downloadFailed")
            shutil.rmtree(chunks_dir, ignore_errors=True)
            return hasher.hexdigest().lower()

        return await asyncio.to_thread(_assemble_and_hash)

    async def _stream_to_file_checked(
        self,
        client: httpx.AsyncClient,
        url: str,
        part_path: Path,
        expected_total: int,
        *,
        expected_sha: str = "",
    ) -> str:
        probe = await self._probe_range_support(client, url)
        if probe is not None:
            resolved_url, total = probe
            try:
                return await self._download_range_chunks_checked(
                    client,
                    resolved_url,
                    part_path,
                    total,
                    expected_sha=expected_sha,
                )
            except _RangeNotSupported:
                shutil.rmtree(part_path.parent / f"{part_path.name}.chunks", ignore_errors=True)
                self._set_state(status="downloading", downloaded_bytes=0, percent=0)

        current = url
        headers = {"User-Agent": "Lucern-Desktop-Updater"}
        for _ in range(6):
            if not _trusted_redirect_target(current):
                raise UpdateRequestError("privateUpdates.untrustedDownload")
            async with client.stream("GET", current, headers=headers, follow_redirects=False) as response:
                if response.is_redirect:
                    loc = response.headers.get("location", "").strip()
                    if not loc:
                        raise UpdateRequestError("privateUpdates.downloadFailed")
                    current = urljoin(current, loc)
                    continue
                response.raise_for_status()
                header_len = int(response.headers.get("content-length") or 0)
                total = header_len if header_len > 0 else max(0, expected_total)
                if total > _MAX_INSTALLER_BYTES:
                    raise UpdateRequestError("privateUpdates.downloadFailed")
                hasher = hashlib.sha256()
                downloaded = 0
                last_pct = -1
                part_path.parent.mkdir(parents=True, exist_ok=True)
                with part_path.open("wb") as fh:
                    async for chunk in response.aiter_bytes(chunk_size=128 * 1024):
                        if not chunk:
                            continue
                        downloaded += len(chunk)
                        if downloaded > _MAX_INSTALLER_BYTES:
                            raise UpdateRequestError("privateUpdates.downloadFailed")
                        fh.write(chunk)
                        hasher.update(chunk)
                        pct = int(min(99, round((downloaded / total) * 100))) if total > 0 else 0
                        if pct != last_pct or downloaded == total:
                            last_pct = pct
                            self._set_state(
                                status="downloading",
                                downloaded_bytes=downloaded,
                                total_bytes=total,
                                percent=pct,
                            )
                return hasher.hexdigest().lower()
        raise UpdateRequestError("privateUpdates.downloadFailed")

    async def _fetch_checksums_with_fallback(
        self,
        client: httpx.AsyncClient,
        checksums_url: str,
        required_assets: Sequence[str],
    ) -> str:
        candidates = _release_asset_mirror_candidates(checksums_url)
        if not candidates:
            raise UpdateRequestError("privateUpdates.untrustedDownload")
        last_error: Exception | None = None
        last_text: str | None = None
        for candidate in candidates:
            try:
                text = await self._fetch_text_checked(client, candidate)
            except UpdateRequestError as exc:
                if str(exc) == "privateUpdates.untrustedDownload":
                    raise
                last_error = exc
                continue
            except (httpx.HTTPError, UnicodeDecodeError) as exc:
                last_error = exc
                continue
            last_text = text
            if all(parse_sha256_for_asset(text, name) for name in required_assets):
                return text
        if last_text is not None:
            return last_text
        assert last_error is not None
        raise last_error

    async def _fetch_verified_bytes_with_fallback(
        self,
        client: httpx.AsyncClient,
        asset_url: str,
        *,
        expected_sha: str,
        max_bytes: int = 65_536,
    ) -> tuple[bytes, str]:
        candidates = _release_asset_mirror_candidates(asset_url)
        if not candidates:
            raise UpdateRequestError("privateUpdates.untrustedDownload")
        last_error: Exception | None = None
        checksum_failed = False
        for candidate in candidates:
            try:
                raw = await self._fetch_bytes_checked(client, candidate, max_bytes=max_bytes)
            except UpdateRequestError as exc:
                if str(exc) == "privateUpdates.untrustedDownload":
                    raise
                last_error = exc
                continue
            except httpx.HTTPError as exc:
                last_error = exc
                continue
            actual_sha = hashlib.sha256(raw).hexdigest().lower()
            if hmac.compare_digest(actual_sha, expected_sha):
                return raw, actual_sha
            checksum_failed = True
        if checksum_failed:
            raise UpdateRequestError("privateUpdates.checksumMismatch")
        assert last_error is not None
        raise last_error

    async def _stream_verified_file_with_fallback(
        self,
        client: httpx.AsyncClient,
        asset_url: str,
        part_path: Path,
        expected_total: int,
        *,
        expected_sha: str,
    ) -> str:
        candidates = _release_asset_mirror_candidates(asset_url)
        if not candidates:
            raise UpdateRequestError("privateUpdates.untrustedDownload")
        last_error: Exception | None = None
        checksum_failed = False
        for idx, candidate in enumerate(candidates):
            if idx > 0:
                self._set_state(status="downloading", downloaded_bytes=0, percent=0)
            try:
                actual_sha = await self._stream_to_file_checked(
                    client,
                    candidate,
                    part_path,
                    expected_total,
                    expected_sha=expected_sha,
                )
            except UpdateRequestError as exc:
                if str(exc) == "privateUpdates.untrustedDownload":
                    raise
                last_error = exc
                continue
            except httpx.HTTPError as exc:
                last_error = exc
                continue
            self._set_state(status="verifying", percent=100)
            if hmac.compare_digest(actual_sha, expected_sha):
                return actual_sha
            shutil.rmtree(part_path.parent / f"{part_path.name}.chunks", ignore_errors=True)
            checksum_failed = True
        if checksum_failed:
            raise UpdateRequestError("privateUpdates.checksumMismatch")
        assert last_error is not None
        raise last_error

    @staticmethod
    def _has_runtime_assets(release: ReleaseInfo) -> bool:
        manifest_url = _trusted_release_asset_url(release.runtime_manifest_url)
        archive_url = _trusted_release_asset_url(release.runtime_archive_url)
        checksums_url = _trusted_release_asset_url(release.checksums_url)
        manifest_name = Path(release.runtime_manifest_name or "").name
        archive_name = Path(release.runtime_archive_name or "").name
        return bool(
            manifest_url
            and archive_url
            and checksums_url
            and _SAFE_RUNTIME_MANIFEST_NAME.fullmatch(manifest_name)
            and _SAFE_RUNTIME_ARCHIVE_NAME.fullmatch(archive_name)
        )

    @staticmethod
    def _has_installer_assets(release: ReleaseInfo) -> bool:
        installer_url = _trusted_release_asset_url(release.installer_url)
        checksums_url = _trusted_release_asset_url(release.checksums_url)
        safe_name = Path(release.installer_name or "").name
        return bool(installer_url and checksums_url and _SAFE_INSTALLER_NAME.fullmatch(safe_name))

    async def _download_delta(
        self,
        client: httpx.AsyncClient,
        release: ReleaseInfo,
        checksums: str,
        archive_sha: str,
        shell_version: str,
    ) -> tuple[Path, Path, Path] | None:
        """Select only a smaller, same-target delta. Electron verifies both signatures."""
        if self._delta_attempted or (desktop_version(shell_version) or (0,)) < (1, 4, 2):
            return None
        self._delta_attempted = True
        base_version = __version__.lstrip("v")
        version = release.version.lstrip("v")
        target, _, arch = _current_desktop_target()
        if not target or not desktop_version(base_version) or not desktop_version(version):
            return None
        name = f"Lucern-Delta-v{base_version}-to-v{version}-{target}.delta"
        meta_name = name + ".json"
        meta_sha = parse_sha256_for_asset(checksums, meta_name)
        patch_sha = parse_sha256_for_asset(checksums, name)
        folder = self._target_dir()
        if not (meta_sha and patch_sha and folder.is_dir()):
            return None
        base_pattern = re.compile(
            rf"(?:open-deeptutor-core|lucern-runtime)-v?{re.escape(base_version)}"
            rf"(?:-[a-f0-9]{{7,40}})?-(?:{re.escape(target)}|{arch})\.tar\.gz",
            re.I,
        )
        candidates = [
            item
            for item in folder.iterdir()
            if base_pattern.fullmatch(item.name) and not item.is_symlink() and item.is_file()
        ]
        if not candidates:
            return None
        origin = release.runtime_archive_url.rsplit("/", 1)[0] + "/"
        raw, _ = await self._fetch_verified_bytes_with_fallback(
            client,
            origin + meta_name,
            expected_sha=meta_sha,
            max_bytes=65_536,
        )
        meta = json.loads(raw)
        if not isinstance(meta, dict):
            return None
        patches = meta.get("patches")
        full = meta.get("fullPackage")
        if (
            meta.get("formatVersion") != 1
            or meta.get("algorithm") != "lucern-delta-v1"
            or not meta.get("signature")
            or meta.get("baseVersion") != base_version
            or meta.get("targetVersion") != version
            or meta.get("targetSha256") != archive_sha
            or meta.get("targetSize") != release.runtime_archive_size
            or not isinstance(full, dict)
            or full.get("sha256") != archive_sha
            or full.get("filename") != release.runtime_archive_name
            or full.get("size") != release.runtime_archive_size
            or not isinstance(patches, list)
            or len(patches) != 1
            or not isinstance(patches[0], dict)
            or patches[0].get("index") != 0
            or patches[0].get("sha256") != patch_sha
        ):
            return None
        size = patches[0].get("compressedSize")
        if (
            type(size) is not int
            or not 0 < size < release.runtime_archive_size <= 512 * 1024**2
            or size > 256 * 1024**2
        ):
            return None
        for base in candidates:
            if base.stat().st_size != meta.get("baseSize") or await asyncio.to_thread(
                _file_sha256, base
            ) != meta.get("baseSha256"):
                continue
            patch = folder / name
            descriptor = folder / meta_name
            part = folder / (name + ".part")
            self._parts.append(part)
            if part.is_symlink():
                return None
            self._set_state(total_bytes=size, status="downloading", downloaded_bytes=0, percent=0)
            await self._stream_verified_file_with_fallback(
                client, origin + name, part, size, expected_sha=patch_sha
            )
            os.replace(part, patch)
            atomic_write_json(descriptor, meta)
            return base, descriptor, patch
        return None

    async def _run_runtime_bundle(
        self,
        release: ReleaseInfo,
        *,
        shell_version: str = "",
    ) -> DesktopUpdateState:
        """Check transport hashes. Only the shell may interpret signed version constraints."""
        manifest_url = _trusted_release_asset_url(release.runtime_manifest_url)
        archive_url = _trusted_release_asset_url(release.runtime_archive_url)
        checksums_url = _trusted_release_asset_url(release.checksums_url)
        manifest_name = Path(release.runtime_manifest_name or "").name
        archive_name = Path(release.runtime_archive_name or "").name
        target_dir = self._target_dir()
        archive_path = target_dir / archive_name
        archive_part = target_dir / f"{archive_name}.part"
        manifest_path = target_dir / manifest_name
        manifest_part = target_dir / f"{manifest_name}.part"
        self._parts = [archive_part, manifest_part]
        # Keep the last successful archive until the new transport is selected.
        keep = {archive_name, manifest_name}

        self._set_state(
            status="downloading",
            strategy="runtime",
            version=release.version,
            installer_name=archive_name,
            downloaded_bytes=0,
            total_bytes=max(0, int(release.runtime_archive_size or 0)),
            percent=0,
            installer_path="",
            manifest_path="",
            error="",
        )
        async with self._new_client() as client:
            checksums_text = await self._fetch_checksums_with_fallback(
                client,
                checksums_url,
                (archive_name, manifest_name),
            )
            expected_archive_sha = parse_sha256_for_asset(checksums_text, archive_name)
            expected_manifest_sha = parse_sha256_for_asset(checksums_text, manifest_name)
            if not expected_archive_sha or not expected_manifest_sha:
                raise UpdateRequestError("privateUpdates.checksumMismatch")

            manifest_bytes, actual_manifest_sha = await self._fetch_verified_bytes_with_fallback(
                client,
                manifest_url,
                expected_sha=expected_manifest_sha,
                max_bytes=65_536,
            )

            manifest = json.loads(manifest_bytes.decode("utf-8"))
            if not isinstance(manifest, dict):
                raise UpdateRequestError("privateUpdates.checksumMismatch")
            _, expected_platform, expected_arch = _current_desktop_target()
            manifest_archive = str(manifest.get("archive") or "").strip()
            manifest_sha = str(manifest.get("sha256") or "").strip().lower()
            if (
                manifest.get("formatVersion") != 1
                or manifest.get("protocolVersion") != 1
                or (expected_platform and manifest.get("platform") != expected_platform)
                or (expected_arch and manifest.get("arch") != expected_arch)
                or manifest_archive != archive_name
                or not _SHA256_HEX.fullmatch(manifest_sha)
                or not hmac.compare_digest(manifest_sha, expected_archive_sha)
            ):
                raise UpdateRequestError("privateUpdates.checksumMismatch")

            # Do not select an installer from an unsigned minShellVersion.
            self._min_shell = str(manifest.get("minShellVersion") or "")
            self._runtime_id = str(manifest.get("runtimeId") or "")
            self._installer_digest = parse_sha256_for_asset(checksums_text, release.installer_name) or ""
            if not self._runtime_id or manifest.get("coreVersion") != release.version.lstrip("v"):
                raise UpdateRequestError("privateUpdates.checksumMismatch")

            reused = False
            if archive_path.is_file():
                self._set_state(status="verifying", percent=99)
                existing_sha = await asyncio.to_thread(_file_sha256, archive_path)
                if hmac.compare_digest(existing_sha, expected_archive_sha):
                    reused = True
                else:
                    archive_path.unlink(missing_ok=True)

            delta = None
            if not reused:
                try:
                    delta = await self._download_delta(
                        client,
                        release,
                        checksums_text,
                        expected_archive_sha,
                        shell_version,
                    )
                except (OSError, ValueError, httpx.HTTPError, UpdateRequestError):
                    # Deltas are optional. A failed probe must not block the verified full package.
                    delta = None
            if delta:
                keep.update(path.name for path in delta)
            _prune_expired_update_downloads(target_dir, keep_names=keep)
            if not reused and not delta:
                self._set_state(
                    status="downloading",
                    total_bytes=release.runtime_archive_size,
                    downloaded_bytes=0,
                    percent=0,
                )
                await self._stream_verified_file_with_fallback(
                    client,
                    archive_url,
                    archive_part,
                    int(release.runtime_archive_size or 0),
                    expected_sha=expected_archive_sha,
                )
                os.replace(archive_part, archive_path)

            target_dir.mkdir(parents=True, exist_ok=True)
            manifest_part.write_bytes(manifest_bytes)
            os.replace(manifest_part, manifest_path)

        size = (delta[2] if delta else archive_path).stat().st_size
        return self._set_state(
            status="staging",
            strategy="runtime",
            downloaded_bytes=size,
            total_bytes=size,
            percent=100,
            installer_path=str(archive_path),
            delta_base_path=str(delta[0]) if delta else "",
            delta_manifest_path=str(delta[1]) if delta else "",
            archive_sha256=expected_archive_sha,
            manifest_path=str(manifest_path),
            manifest_sha256=actual_manifest_sha,
            runtime_id=self._runtime_id,
            error="",
        )

    async def _run_installer_fallback(
        self,
        release: ReleaseInfo,
        *,
        stage_only: bool = True,
    ) -> DesktopUpdateState:
        installer_url = _trusted_release_asset_url(release.installer_url)
        checksums_url = _trusted_release_asset_url(release.checksums_url)
        safe_name = Path(release.installer_name or "").name
        if not installer_url or not checksums_url or not _SAFE_INSTALLER_NAME.fullmatch(safe_name):
            return self._set_state(
                status="failed",
                strategy="installer",
                version=release.version,
                installer_name=safe_name,
                error="privateUpdates.installerUnavailable",
            )

        target_dir = self._target_dir()
        final_path = target_dir / safe_name
        part_path = target_dir / f"{safe_name}.part"
        self._parts = [part_path]
        _prune_expired_update_downloads(target_dir, keep_names={safe_name})
        self._set_state(
            status="downloading",
            strategy="installer",
            version=release.version,
            installer_name=safe_name,
            downloaded_bytes=0,
            total_bytes=max(0, int(release.installer_size or 0)),
            percent=0,
            installer_path="",
            manifest_path="",
            error="",
        )
        async with self._new_client() as client:
            checksums_text = await self._fetch_checksums_with_fallback(
                client,
                checksums_url,
                (safe_name,),
            )
            expected_sha = parse_sha256_for_asset(checksums_text, safe_name)
            if not expected_sha or (self._installer_digest and not hmac.compare_digest(self._installer_digest, expected_sha)):
                raise UpdateRequestError("privateUpdates.checksumMismatch")

            # Reuse an already-downloaded verified installer if present.
            reused = False
            if final_path.is_file():
                self._set_state(status="verifying", percent=99)
                existing_sha = await asyncio.to_thread(_file_sha256, final_path)
                if hmac.compare_digest(existing_sha, expected_sha):
                    reused = True
                else:
                    final_path.unlink(missing_ok=True)

            if not reused:
                await self._stream_verified_file_with_fallback(
                    client,
                    installer_url,
                    part_path,
                    int(release.installer_size or 0),
                    expected_sha=expected_sha,
                )
                os.replace(part_path, final_path)
            _prune_expired_update_downloads(target_dir, keep_names={safe_name})

        size = final_path.stat().st_size
        atomic_write_json(target_dir / "installer-handoff.json", {
            "name": safe_name, "version": release.version, "sha256": expected_sha,
            "operationId": self._state.operation_id,
        })
        self._set_state(installer_sha256=expected_sha)
        if stage_only:
            return self._set_state(
                status="ready_to_restart",
                strategy="installer",
                downloaded_bytes=size,
                total_bytes=size,
                percent=100,
                installer_path=str(final_path),
                manifest_path="",
                error="",
            )
        self._set_state(
            status="launching",
            strategy="installer",
            downloaded_bytes=size,
            total_bytes=size,
            percent=100,
            installer_path=str(final_path),
        )
        await self._launch_verified(final_path)
        return self._set_state(
            status="launched",
            strategy="installer",
            downloaded_bytes=size,
            total_bytes=size,
            percent=100,
            installer_path=str(final_path),
            error="",
        )

    async def _launch_verified(self, target: Path) -> None:
        digest = await asyncio.to_thread(_file_sha256, target)
        if not hmac.compare_digest(digest, self._state.installer_sha256):
            raise UpdateRequestError("privateUpdates.checksumMismatch")
        await asyncio.to_thread(self._launcher_fn, target)

    def _fail(self, exc: BaseException) -> DesktopUpdateState:
        # Never surface a URL, local path or raw provider message in a wire error.
        if isinstance(exc, UpdateRequestError):
            error = str(exc)
        elif isinstance(exc, OSError) and (
            exc.errno in {errno.ENOSPC, errno.EACCES, errno.EPERM}
            or getattr(exc, "winerror", None) in {5, 112}
        ):
            error = "privateUpdates.diskOrPermission"
        else:
            error = "privateUpdates.downloadFailed"
        cause = type(exc).__name__
        if isinstance(exc, OSError) and exc.errno is not None:
            cause += f":{exc.errno}"
        return self._set_state(status="failed", error=error, failure_cause=cause)

    def _cleanup_parts(self) -> None:
        retained = []
        for part in self._parts:
            try:
                part.unlink(missing_ok=True)
            except Exception:
                retained.append(part.name)
        self._parts = []
        if retained:
            if self._state.status != "failed":
                self._fail(UpdateRequestError("privateUpdates.downloadFailed"))
            self._set_state(residual_files=tuple(retained))

    async def _execute(self, release: ReleaseInfo, runtime: bool, stage_only: bool) -> DesktopUpdateState:
        try:
            # A stale installer receipt cannot authorize an old renderer after a new selection.
            receipt = self._target_dir() / "installer-handoff.json"
            if receipt.exists():
                receipt.unlink()
            if runtime:
                await self._run_runtime_bundle(release, shell_version=self._shell_version)
            else:
                await self._run_installer_fallback(release, stage_only=stage_only)
        except asyncio.CancelledError as exc:
            self._fail(exc)
            raise
        except Exception as exc:
            self._fail(exc)
        finally:
            self._cleanup_parts()
            if self._state.status in {"downloading", "verifying", "launching"}:
                self._fail(UpdateRequestError("privateUpdates.downloadFailed"))
        return self._state

    def _schedule(self, release: ReleaseInfo, runtime: bool, stage_only: bool) -> DesktopUpdateState:
        self._set_state(
            status="downloading", strategy="runtime" if runtime else "installer",
            version=release.version,
            installer_name=release.runtime_archive_name if runtime else release.installer_name,
            downloaded_bytes=0,
            percent=0,
            error="",
            installer_path="",
            manifest_path="",
            delta_manifest_path="",
            delta_base_path="",
            archive_sha256="",
            total_bytes=release.runtime_archive_size if runtime else release.installer_size,
        )
        self._task = asyncio.create_task(self._execute(release, runtime, stage_only))
        self._task.add_done_callback(self._settled)
        return self._state

    def _settled(self, task: asyncio.Task) -> None:
        # Cancellation before the coroutine's first instruction bypasses its finally.
        if task is self._task and task.cancelled() and self._state.status == "downloading":
            self._fail(asyncio.CancelledError())

    async def run(
        self, release: ReleaseInfo, *, prefer_runtime: bool = True,
        shell_version: str = "", stage_only: bool = True,
    ) -> DesktopUpdateState:
        state = await self.start(
            release, prefer_runtime=prefer_runtime, shell_version=shell_version, stage_only=stage_only
        )
        if self._task and not self._task.done():
            await asyncio.shield(self._task)
        return self._state if self._state.operation_id == state.operation_id else state

    async def start(
        self, release: ReleaseInfo, *, prefer_runtime: bool = True,
        shell_version: str = "", stage_only: bool = True,
    ) -> DesktopUpdateState:
        async with self._lock:
            if not desktop_upgrade(release.version, __version__, shell_version):
                raise UpdateRequestError("privateUpdates.alreadyUpToDate")
            if self._state.status not in {"idle", "failed", "launched"}:
                if self._active_release and self._active_release.candidate_key == release.candidate_key:
                    return self._state
                raise UpdateInProgressError("privateUpdates.downloadInProgress")
            runtime = prefer_runtime and self._has_runtime_assets(release)
            if not runtime and not self._has_installer_assets(release):
                raise UpdateRequestError("privateUpdates.installerUnavailable")
            self._active_release = release
            self._runtime_id = self._min_shell = self._installer_digest = ""
            self._shell_version = shell_version
            self._delta_attempted = False
            self._state = DesktopUpdateState(operation_id=uuid.uuid4().hex)
            return self._schedule(release, runtime, stage_only)

    def _check_operation(self, operation_id: str) -> None:
        if operation_id and operation_id != self._state.operation_id:
            raise UpdateRequestError("privateUpdates.notReadyToRestart")

    async def complete_runtime_staging(
        self,
        *,
        ok: bool,
        error: str = "",
        fallback_to_installer: bool = False,
        runtime_id: str = "",
        manifest_sha256: str = "",
        operation_id: str = "",
    ) -> DesktopUpdateState:
        self._check_operation(operation_id)
        state = self._state
        if operation_id and (not manifest_sha256 or (ok and not runtime_id)):
            raise UpdateRequestError("privateUpdates.notReadyToRestart")
        if runtime_id and runtime_id != self._runtime_id:
            raise UpdateRequestError("privateUpdates.notReadyToRestart")
        if manifest_sha256 and (
            not _SHA256_HEX.fullmatch(manifest_sha256)
            or not hmac.compare_digest(manifest_sha256, state.manifest_sha256)
        ):
            raise UpdateRequestError("privateUpdates.notReadyToRestart")
        if state.strategy != "runtime" or state.status != "staging":
            if state.status in {"ready_to_restart", "failed"} or state.strategy == "installer":
                return state  # A previous report already advanced the same operation.
            raise UpdateRequestError("privateUpdates.notReadyToRestart")
        release = self._active_release
        if state.delta_manifest_path and release is not None:
            if not operation_id or not manifest_sha256:
                raise UpdateRequestError("privateUpdates.notReadyToRestart")
            if not ok and error == "delta_unavailable":
                # Retry once under the same identity. Never downgrade to an installer.
                return self._schedule(release, True, True)
            if ok:
                _prune_expired_update_downloads(
                    self._target_dir(),
                    keep_names={release.runtime_archive_name, release.runtime_manifest_name},
                )
        if ok:
            return self._set_state(
                status="ready_to_restart",
                percent=100,
                error="",
                delta_manifest_path="",
                delta_base_path="",
            )
        if (
            fallback_to_installer
            and error == "shell_incompatible"
            and manifest_sha256
            and desktop_version(self._shell_version) is not None
            and desktop_upgrade(self._min_shell, self._shell_version)
            and os.name == "nt"
            and release is not None
            and self._has_installer_assets(release)
        ):
            # Only a matching report from the signature-verifying bridge may downgrade.
            return self._schedule(release, False, True)
        return self._set_state(
            status="failed",
            error=error.strip() or "privateUpdates.stageFailed",
        )

    async def launch_staged_update(
        self, *, handled_by_shell: bool = False, operation_id: str = "", action: str = "",
        target_version: str = "", runtime_id: str = "", sha256: str = "",
    ) -> DesktopUpdateState:
        async with self._lock:
            self._check_operation(operation_id)
            state = self._state
            if target_version or runtime_id or sha256:
                runtime = state.strategy == "runtime"
                digest = state.manifest_sha256 if runtime else state.installer_sha256
                if (
                    not operation_id or target_version != state.version
                    or runtime_id != (state.runtime_id if runtime else "")
                    or not _SHA256_HEX.fullmatch(sha256)
                    or not hmac.compare_digest(sha256, digest)
                ):
                    raise UpdateRequestError("privateUpdates.notReadyToRestart")
            if self._state.status == "restarting" and action != "failed":
                return self._state
            if self._state.status != "ready_to_restart":
                raise UpdateRequestError("privateUpdates.notReadyToRestart")
            if action == "failed" and self._state.strategy != "installer":
                raise UpdateRequestError("privateUpdates.notReadyToRestart")
            if action in {"abandon", "failed"} and operation_id:
                if self._state.strategy == "installer":
                    try:
                        (self._target_dir() / "installer-handoff.json").unlink(missing_ok=True)
                    except OSError as exc:
                        return self._fail(exc)
                if action == "failed":
                    return self._fail(UpdateRequestError("privateUpdates.stageFailed"))
                self._state = DesktopUpdateState()
                self._active_release = None
                return self._state
            if action:
                raise UpdateRequestError("privateUpdates.notReadyToRestart")
            if handled_by_shell:
                return self._set_state(status="restarting", error="")
            if self._state.strategy != "installer" or not self._state.installer_path:
                raise UpdateRequestError("privateUpdates.shellRestartRequired")
            self._set_state(status="restarting", error="")
            try:
                await self._launch_verified(Path(self._state.installer_path))
            except asyncio.CancelledError as exc:
                self._fail(exc)
                raise
            except Exception as exc:
                self._fail(exc)
            return self._state


_version_service = RepositoryVersionCheckService()
_desktop_updater = DesktopInstallerUpdater()


def get_version_check_service() -> VersionCheckService:
    return _version_service


def get_desktop_installer_updater() -> DesktopInstallerUpdater:
    return _desktop_updater


def reset_version_check_service_for_tests(service: VersionCheckService | None = None) -> None:
    global _version_service
    _version_service = service or RepositoryVersionCheckService()


def reset_desktop_installer_updater_for_tests(updater: DesktopInstallerUpdater | None = None) -> None:
    global _desktop_updater
    _desktop_updater = updater or DesktopInstallerUpdater()


__all__ = [
    "DesktopInstallerUpdater",
    "DesktopUpdateState",
    "DesktopUpdateStatus",
    "Installation",
    "LAUNCHER_PID_ENV",
    "R2_LATEST_RELEASE_URL",
    "R2_RELEASES_BASE_URL",
    "R2_RELEASES_HOST",
    "ReleaseInfo",
    "SYSTEMD_UPDATE_REASON",
    "UpdateInProgressError",
    "UpdateJob",
    "UpdateJobStore",
    "UpdateRequestError",
    "VersionCheckError",
    "VersionCheckResult",
    "VersionCheckService",
    "detect_installation",
    "fetch_r2_latest_release",
    "get_desktop_installer_updater",
    "get_version_check_service",
    "launch_update_worker",
    "launcher_available",
    "parse_sha256_for_asset",
    "running_under_systemd_service",
    "reset_desktop_installer_updater_for_tests",
    "reset_version_check_service_for_tests",
    "update_store_root",
]
