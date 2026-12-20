from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from deeptutor.services import app_update
from deeptutor.services.app_update import UpdateJobStore, VersionCheckError, VersionCheckService


def _client_factory(payload: dict, *, status_code: int = 200):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _release(**overrides: object) -> dict:
    payload = {
        "tag_name": "v1.7.0",
        "name": "DeepTutor 1.7",
        "published_at": "2026-08-30T00:00:00Z",
        "html_url": "https://github.com/ojos0885/Lucern/releases/tag/v1.7.0",
        "body": "A stable release.",
        "draft": False,
        "prerelease": False,
    }
    payload.update(overrides)
    return payload


@pytest.mark.asyncio
async def test_version_check_caches_success_for_the_ttl(monkeypatch) -> None:
    monkeypatch.setattr(app_update, "__version__", "1.6.15")
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_release())

    service = VersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        clock=lambda: 100,
    )

    first = await service.check()
    second = await service.check()

    assert calls == 1
    assert first.cached is False
    assert second.cached is True
    assert second.release.version == "1.7.0"
    assert second.update_available is True


@pytest.mark.asyncio
async def test_version_check_falls_back_to_latest_redirect_when_api_is_rate_limited(monkeypatch) -> None:
    monkeypatch.setattr(app_update, "__version__", "1.6.15")
    requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, str(request.url)))
        if request.url.host == app_update.R2_RELEASES_HOST:
            return httpx.Response(404, text="not found")
        if request.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        return httpx.Response(
            302,
            headers={"location": "https://github.com/ojos0885/Lucern/releases/tag/v1.6.1"},
        )

    service = VersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    result = await service.check()

    assert requests == [
        ("GET", app_update.R2_LATEST_RELEASE_URL),
        ("GET", app_update.GITHUB_LATEST_RELEASE_URL),
        ("HEAD", app_update.GITHUB_LATEST_RELEASE_WEB_URL),
    ]
    assert result.release.version == "1.6.1"
    assert result.release.url == "https://github.com/ojos0885/Lucern/releases/tag/v1.6.1"
    assert result.update_available is False


@pytest.mark.asyncio
async def test_version_check_rejects_untrusted_latest_redirect() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == app_update.R2_RELEASES_HOST:
            return httpx.Response(404, text="not found")
        if request.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        return httpx.Response(302, headers={"location": "https://example.com/tag/v9.9.9"})

    service = VersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(VersionCheckError, match="invalid URL"):
        await service.check()


@pytest.mark.asyncio
async def test_version_check_rejects_prereleases_and_untrusted_urls() -> None:
    prerelease = VersionCheckService(
        client_factory=_client_factory(_release(prerelease=True)),
    )
    bad_url = VersionCheckService(
        client_factory=_client_factory(_release(html_url="https://example.com/v1.7.0")),
    )

    with pytest.raises(VersionCheckError):
        await prerelease.check()
    with pytest.raises(VersionCheckError):
        await bad_url.check()


@pytest.mark.asyncio
async def test_release_marks_migration_notes() -> None:
    service = VersionCheckService(
        client_factory=_client_factory(_release(body="Breaking changes: run migration first.")),
    )

    result = await service.check()

    assert result.release.migration_warning is True


@pytest.mark.asyncio
async def test_release_excerpt_is_clean_plain_text() -> None:
    service = VersionCheckService(
        client_factory=_client_factory(
            _release(
                body=(
                    "# DeepTutor release notes\n\n"
                    "**Release Date:** 2026.08.30\n\n"
                    "Use the [new updater](https://example.com) with **one confirmation**."
                )
            )
        ),
    )

    result = await service.check()

    assert result.release.excerpt == "Use the new updater with one confirmation."


def test_detect_installation_keeps_source_and_docker_host_managed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(app_update, "_running_in_container", lambda: True)
    assert app_update._detect_installation_layout().mode == "docker"

    monkeypatch.setattr(app_update, "_running_in_container", lambda: False)
    monkeypatch.setattr(app_update, "_running_from_source_checkout", lambda: False)
    monkeypatch.setattr(
        app_update,
        "_distribution_direct_url",
        lambda: {"dir_info": {"editable": True}},
    )
    assert app_update._detect_installation_layout().mode == "source"

    monkeypatch.setattr(app_update, "_distribution_direct_url", lambda: {})
    monkeypatch.setattr(app_update, "running_under_systemd_service", lambda: False)
    monkeypatch.setattr(app_update.sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(app_update.sys, "base_prefix", str(tmp_path / "base"))
    installation = app_update._detect_installation_layout()
    assert installation.mode == "pypi"
    assert installation.automatic_update is True


def test_detect_installation_manual_command_includes_installed_modules(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from deeptutor.modules import catalog

    monkeypatch.setattr(app_update, "_running_in_container", lambda: False)
    monkeypatch.setattr(app_update, "_running_from_source_checkout", lambda: False)
    monkeypatch.setattr(app_update, "_distribution_direct_url", lambda: {})
    monkeypatch.setattr(app_update, "running_under_systemd_service", lambda: False)
    monkeypatch.setattr(app_update.sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(app_update.sys, "base_prefix", str(tmp_path / "base"))
    monkeypatch.setattr(
        catalog,
        "installed_distributions",
        lambda: ["deeptutor-server", "deeptutor-reading"],
    )

    installation = app_update._detect_installation_layout()

    assert installation.automatic_update is True
    assert installation.command == ("pip install -U deeptutor deeptutor-server deeptutor-reading")


def test_systemd_service_cgroup_disables_in_app_update(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert (
        app_update._systemd_service_unit("0::/system.slice/deeptutor.service\n")
        == "deeptutor.service"
    )
    assert (
        app_update._systemd_service_unit(
            "1:name=systemd:/user.slice/user@1000.service/app.slice/deeptutor.service\n"
        )
        == "deeptutor.service"
    )
    assert app_update._systemd_service_unit("0::/user.slice/session-2.scope\n") is None
    assert (
        app_update._systemd_service_unit(
            "0::/user.slice/user@1000.service/app.slice/app-gnome-terminal-123.scope\n"
        )
        is None
    )
    assert app_update._systemd_service_unit("0::/user.slice/user@1000.service/app.slice\n") is None
    assert (
        app_update._systemd_service_unit("0::/system.slice/deeptutor.service/worker\n")
        == "deeptutor.service"
    )

    monkeypatch.setattr(app_update, "_running_in_container", lambda: False)
    monkeypatch.setattr(app_update, "_running_from_source_checkout", lambda: False)
    monkeypatch.setattr(app_update, "_distribution_direct_url", lambda: {})
    monkeypatch.setattr(app_update, "running_under_systemd_service", lambda: True)
    monkeypatch.setattr(app_update.sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(app_update.sys, "base_prefix", str(tmp_path / "base"))

    installation = app_update._detect_installation_layout()
    assert installation.mode == "pypi"
    assert installation.automatic_update is False
    assert "systemctl" in installation.reason


def test_desktop_scope_is_not_mistaken_for_systemd_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app_update.sys, "platform", "linux")
    monkeypatch.setenv("INVOCATION_ID", "desktop-app-unit")
    monkeypatch.setattr(
        app_update.Path,
        "read_text",
        lambda self, **kwargs: (
            "0::/user.slice/user@1000.service/app.slice/app-gnome-terminal-123.scope\n"
        ),
    )
    assert app_update.running_under_systemd_service() is False

    monkeypatch.setattr(app_update.Path, "read_text", lambda self, **kwargs: "0::/\n")
    assert app_update.running_under_systemd_service() is True


def test_detect_installation_prefers_source_checkout_when_metadata_is_shadowed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    checkout_root = tmp_path / "DeepTutor"
    module_path = checkout_root / "deeptutor" / "services" / "app_update.py"
    module_path.parent.mkdir(parents=True)
    module_path.touch()
    (checkout_root / ".git").mkdir()
    (checkout_root / "pyproject.toml").write_text(
        '[project]\nname = "deeptutor"\n',
        encoding="utf-8",
    )

    monkeypatch.setattr(app_update, "__file__", str(module_path))
    monkeypatch.setattr(app_update, "_running_in_container", lambda: False)
    monkeypatch.setattr(app_update, "_distribution_direct_url", lambda: {})
    monkeypatch.setattr(app_update.sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(app_update.sys, "base_prefix", str(tmp_path / "base"))

    installation = app_update._detect_installation_layout()

    assert installation.mode == "source"
    assert installation.automatic_update is False
    assert installation.command == "git pull && pip install -e ."


def test_update_job_store_persists_trusted_lifecycle(tmp_path: Path) -> None:
    store = UpdateJobStore(tmp_path / "update")
    job = store.create(current_version="1.6.1", target_version="1.7.0")
    home = tmp_path / "home"

    handoff = store.prepare_handoff(
        job.id,
        home=home,
        restart_argv=["start", "--home", str(home.resolve())],
    )
    running = store.mark_running(job.id)
    restarting = store.mark_restarting(job.id)
    succeeded = store.mark_succeeded(job.id)

    assert handoff.status == "handoff"
    assert running.started_at
    assert restarting.restart_count == 1
    assert succeeded.status == "succeeded"
    assert not store.active_path.exists()


def test_update_job_rejects_tampered_restart_arguments(tmp_path: Path) -> None:
    store = UpdateJobStore(tmp_path / "update")
    job = store.create(current_version="1.6.1", target_version="1.7.0")
    home = tmp_path / "home"

    with pytest.raises(ValueError, match="Invalid restart arguments"):
        store.prepare_handoff(
            job.id,
            home=home,
            restart_argv=["start", "--home", str(home.resolve()), "--port", "9999"],
        )


def test_launcher_available_uses_the_read_only_process_probe(monkeypatch) -> None:
    probed: list[int] = []
    monkeypatch.setenv(app_update.LAUNCHER_PID_ENV, "4242")
    monkeypatch.setattr(
        app_update,
        "is_process_alive",
        lambda pid: probed.append(pid) or True,
    )

    assert app_update.launcher_available() is True
    assert probed == [4242]


@pytest.mark.asyncio
@pytest.mark.parametrize("error", ["signature_invalid", "integrity_failed", "disk_or_permission", "report_failed", "unknown"])
async def test_runtime_staging_refuses_untrusted_installer_fallback(error, monkeypatch):
    updater = app_update.DesktopInstallerUpdater()
    updater._active_release = object()
    monkeypatch.setattr(updater, "_has_installer_assets", lambda release: True)
    updater._set_state(status="staging", strategy="runtime")
    failed = await updater.complete_runtime_staging(ok=False, error=error, fallback_to_installer=True)
    assert failed.status == "failed" and failed.error == error
    assert await updater.complete_runtime_staging(ok=False, error="shell_incompatible", fallback_to_installer=True) == failed


@pytest.mark.asyncio
async def test_runtime_staging_checks_identity_and_replays_completion_idempotently():
    updater = app_update.DesktopInstallerUpdater()
    updater._runtime_id = "expected"
    updater._set_state(status="staging", strategy="runtime", manifest_sha256="a" * 64)
    for kwargs in ({"runtime_id": "old"}, {"manifest_sha256": "b" * 64}):
        with pytest.raises(app_update.UpdateRequestError):
            await updater.complete_runtime_staging(ok=True, **kwargs)
    ready = await updater.complete_runtime_staging(ok=True, runtime_id="expected")
    assert ready.status == "ready_to_restart"
    assert await updater.complete_runtime_staging(ok=True, runtime_id="expected") == ready


@pytest.mark.asyncio
async def test_version_check_prefers_r2_latest_json_and_falls_back_to_github(monkeypatch) -> None:
    monkeypatch.setattr(app_update, "__version__", "1.2.2")
    seen_hosts: list[str] = []

    def r2_ok_handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        if request.url.host == app_update.R2_RELEASES_HOST:
            return httpx.Response(
                200,
                json=_release(
                    tag_name="v1.2.5",
                    name="Lucern v1.2.5",
                    html_url="https://github.com/ojos0885/Lucern/releases/tag/v1.2.5",
                    assets=[
                        {
                            "name": "SHA256SUMS.txt",
                            "browser_download_url": "https://releases.lucern.cc/releases/v1.2.5/SHA256SUMS.txt",
                            "size": 128,
                        },
                        {
                            "name": "Lucern-Windows-v1.2.5-Setup.exe",
                            "browser_download_url": "https://releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe",
                            "size": 1024,
                        },
                    ],
                ),
            )
        raise AssertionError(f"Unexpected fallback call to {request.url}")

    svc = VersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(r2_ok_handler)),
    )
    res = await svc.check()
    assert seen_hosts == ["releases.lucern.cc"]
    assert res.release is not None
    assert res.release.version == "1.2.5"
    assert res.release.installer_url == "https://releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe"
    assert res.release.checksums_url == "https://releases.lucern.cc/releases/v1.2.5/SHA256SUMS.txt"

    # When R2 errors out, fall back seamlessly to GitHub API.
    fallback_hosts: list[str] = []

    def r2_down_handler(request: httpx.Request) -> httpx.Response:
        fallback_hosts.append(request.url.host)
        if request.url.host == app_update.R2_RELEASES_HOST:
            raise httpx.ConnectError("r2 unreachable", request=request)
        return httpx.Response(200, json=_release(tag_name="v1.2.5"))

    fb_svc = VersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(r2_down_handler)),
    )
    fb_res = await fb_svc.check()
    assert fallback_hosts == ["releases.lucern.cc", "api.github.com"]
    assert fb_res.release is not None and fb_res.release.version == "1.2.5"


def test_trusted_release_asset_urls_and_r2_mirror_ordering() -> None:
    r2_url = "https://releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe"
    gh_url = "https://github.com/ojos0885/Lucern/releases/download/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe"

    assert app_update._trusted_release_asset_url(r2_url) == r2_url
    assert app_update._trusted_release_asset_url(gh_url) == gh_url
    assert app_update._release_asset_mirror_candidates(r2_url) == (r2_url, gh_url)
    assert app_update._release_asset_mirror_candidates(gh_url) == (r2_url, gh_url)

    for bad_url in (
        "http://releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe",
        "https://releases.lucern.cc:8443/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe",
        "https://user@releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe",
        "https://releases.lucern.cc/other/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe",
        "https://releases.lucern.cc/releases/v1.2.5/../secret.exe",
        "https://releases.lucern.cc/releases/v1.2.5/sub/Lucern-Windows-v1.2.5-Setup.exe",
        "https://releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe?x=1",
        "https://evil.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe",
    ):
        assert app_update._trusted_release_asset_url(bad_url) == ""
        assert app_update._release_asset_mirror_candidates(bad_url) == ()


@pytest.mark.asyncio
async def test_desktop_updater_parallel_range_download_and_resume(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify 6-worker HTTP Range chunked download, exact SHA-256 assembly,
    and cross-interruption chunk resume without re-fetching completed chunks."""
    import hashlib
    import re

    monkeypatch.setattr(app_update, "__version__", "1.4.1")
    monkeypatch.setattr(
        app_update, "_current_desktop_target", lambda: ("windows-x64", "win32", "x64")
    )
    monkeypatch.setattr(app_update, "_RANGE_MIN_FILE_BYTES", 4096)
    monkeypatch.setattr(app_update, "_RANGE_CHUNK_BYTES", 4096)
    monkeypatch.setattr(app_update, "_RANGE_MAX_CHUNK_RETRIES", 0)

    payload = bytes((i * 37 + 11) % 251 for i in range(22_000))  # 6 chunks (5x4096 + 1520)
    expected_sha = hashlib.sha256(payload).hexdigest()
    setup_name = "Lucern-Windows-v1.4.2-Setup.exe"
    r2_setup = f"https://releases.lucern.cc/releases/v1.4.2/{setup_name}"
    r2_sums = "https://releases.lucern.cc/releases/v1.4.2/SHA256SUMS.txt"

    release = app_update.ReleaseInfo(
        version="1.4.2",
        name="Lucern v1.4.2",
        published_at="2026-12-19T00:00:00Z",
        url="https://github.com/ojos0885/Lucern/releases/tag/v1.4.2",
        excerpt="",
        migration_warning=False,
        installer_url=r2_setup,
        installer_name=setup_name,
        installer_size=len(payload),
        checksums_url=r2_sums,
    )

    fail_chunk_2_once = True
    seen_ranges_phase1: list[str] = []
    seen_ranges_phase2: list[str] = []
    phase = 1

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fail_chunk_2_once
        if request.url.path.endswith("SHA256SUMS.txt"):
            return httpx.Response(200, text=f"{expected_sha}  {setup_name}\n")
        # Only serve from R2 during this test; GitHub fails in phase 1 so resume runs on phase 2.
        if request.url.host != app_update.R2_RELEASES_HOST:
            raise httpx.ConnectError("mirror offline", request=request)
        if request.method == "HEAD":
            return httpx.Response(
                200,
                headers={"Accept-Ranges": "bytes", "Content-Length": str(len(payload))},
            )
        rng = request.headers.get("range", "")
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", rng)
        assert match is not None, f"expected Range header, got {rng!r}"
        start, end = int(match.group(1)), int(match.group(2))
        (seen_ranges_phase1 if phase == 1 else seen_ranges_phase2).append(rng)
        if phase == 1 and start == 8192 and fail_chunk_2_once:
            fail_chunk_2_once = False
            raise httpx.ReadError("synthetic disconnect on chunk 2", request=request)
        body = payload[start : end + 1]
        return httpx.Response(
            206,
            content=body,
            headers={
                "Content-Range": f"bytes {start}-{end}/{len(payload)}",
                "Content-Length": str(len(body)),
            },
        )

    updater = app_update.DesktopInstallerUpdater(
        download_dir=tmp_path,
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    # Phase 1: chunk 2 drops, other chunks finish and stay persisted in .chunks/.
    first = await updater.run(release, prefer_runtime=False)
    assert first.status == "failed"
    chunks_dir = tmp_path / f"{setup_name}.part.chunks"
    assert chunks_dir.is_dir()
    assert len(seen_ranges_phase1) == 6

    # Phase 2: retry resumes and ONLY fetches the missing chunk(s), then assembles & cleans .chunks/.
    phase = 2
    second = await updater.run(release, prefer_runtime=False)
    assert second.status == "ready_to_restart"
    assert second.installer_sha256 == expected_sha
    assert seen_ranges_phase2 == ["bytes=8192-12287"]
    assert (tmp_path / setup_name).read_bytes() == payload
    assert not chunks_dir.exists()


@pytest.mark.asyncio
async def test_desktop_updater_range_falls_back_to_single_stream_on_200_and_blocks_untrusted_head(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import hashlib

    monkeypatch.setattr(app_update, "__version__", "1.4.1")
    monkeypatch.setattr(
        app_update, "_current_desktop_target", lambda: ("windows-x64", "win32", "x64")
    )
    monkeypatch.setattr(app_update, "_RANGE_MIN_FILE_BYTES", 1024)
    monkeypatch.setattr(app_update, "_RANGE_CHUNK_BYTES", 1024)

    payload = b"fallback-payload-" * 200
    expected_sha = hashlib.sha256(payload).hexdigest()
    setup_name = "Lucern-Windows-v1.4.2-Setup.exe"
    r2_setup = f"https://releases.lucern.cc/releases/v1.4.2/{setup_name}"
    r2_sums = "https://releases.lucern.cc/releases/v1.4.2/SHA256SUMS.txt"
    release = app_update.ReleaseInfo(
        version="1.4.2",
        name="Lucern v1.4.2",
        published_at="2026-12-19T00:00:00Z",
        url="https://github.com/ojos0885/Lucern/releases/tag/v1.4.2",
        excerpt="",
        migration_warning=False,
        installer_url=r2_setup,
        installer_name=setup_name,
        installer_size=len(payload),
        checksums_url=r2_sums,
    )

    # Case 1: Origin advertises Accept-Ranges on HEAD, then ignores Range and returns 200.
    def ignore_range_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("SHA256SUMS.txt"):
            return httpx.Response(200, text=f"{expected_sha}  {setup_name}\n")
        if request.method == "HEAD":
            return httpx.Response(
                200,
                headers={"Accept-Ranges": "bytes", "Content-Length": str(len(payload))},
            )
        return httpx.Response(200, content=payload, headers={"Content-Length": str(len(payload))})

    u1 = app_update.DesktopInstallerUpdater(
        download_dir=tmp_path / "case1",
        client_factory=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(ignore_range_handler)
        ),
    )
    res1 = await u1.run(release, prefer_runtime=False)
    assert res1.status == "ready_to_restart"
    assert (tmp_path / "case1" / setup_name).read_bytes() == payload
    assert not (tmp_path / "case1" / f"{setup_name}.part.chunks").exists()

    # Case 2: Untrusted redirect during HEAD probe MUST fail immediately with untrustedDownload.
    def evil_redirect_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("SHA256SUMS.txt"):
            return httpx.Response(200, text=f"{expected_sha}  {setup_name}\n")
        if request.method == "HEAD":
            return httpx.Response(302, headers={"location": "https://evil.example/payload.exe"})
        raise AssertionError("Should never issue GET after untrusted HEAD redirect")

    u2 = app_update.DesktopInstallerUpdater(
        download_dir=tmp_path / "case2",
        client_factory=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(evil_redirect_handler)
        ),
    )
    res2 = await u2.run(release, prefer_runtime=False)
    assert res2.status == "failed"
    assert res2.error == "privateUpdates.untrustedDownload"
