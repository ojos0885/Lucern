import json
from types import SimpleNamespace

import httpx
import pytest

from deeptutor.services import app_update as updates
from deeptutor.services import repository_updates as repo

OLD, NEW = "a" * 40, "b" * 40


def release():
    return dict(tag_name="v1.7.2-r68.2", html_url=repo.REPOSITORY_URL + "/releases/tag/v1.7.2-r68.2",
                draft=False, prerelease=False, body="Private fixes")


def service(*, revision=OLD, dirty=False, compare="ahead", release_status=200, branch_status=200):
    requests = []
    def handler(request):
        requests.append(request)
        assert str(request.url).startswith(repo.API_ROOT + "/")
        if request.url.path.endswith("/branches/main"):
            return httpx.Response(branch_status, json={"commit": {"sha": NEW}})
        if "/compare/" in request.url.path:
            return httpx.Response(200, json={"status": compare})
        return httpx.Response(release_status, json=release())
    instance = updates.RepositoryVersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        revision_reader=lambda: (revision, dirty),
    )
    return instance, requests


@pytest.mark.asyncio
async def test_private_main_comparison_detects_fixes_with_same_base_version():
    instance, requests = service()
    result = await instance.check()
    assert result.release.version == "1.7.2-r68.2"
    assert result.repository["comparison"] == "behind"
    assert result.update_available
    assert len(requests) == 3
    assert (await instance.check()).cached
    assert len(requests) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("revision,dirty,comparison,expected", [
    (NEW, False, "identical", "identical"), (OLD, True, "ahead", "modified"),
    (OLD, False, "behind", "ahead"), (OLD, False, "diverged", "diverged"),
    ("", False, "ahead", "unknown"), (OLD, False, "bogus", "unknown"),
])
async def test_unverified_builds_are_never_claimed_current_or_upgradable(revision, dirty, comparison, expected):
    instance, _ = service(revision=revision, dirty=dirty, compare=comparison)
    result = await instance.check()
    assert result.repository["comparison"] == expected
    assert not result.update_available


@pytest.mark.asyncio
async def test_readable_private_repo_without_release_is_valid():
    instance, _ = service(release_status=404)
    result = await instance.check()
    assert result.release is None and result.update_available


@pytest.mark.asyncio
@pytest.mark.parametrize("status,key", [(401, "accessRequired"), (403, "accessRequired"), (404, "accessRequired"), (429, "rateLimited"), (500, "checkFailed")])
async def test_private_access_errors_are_sanitized_without_public_fallback(status, key):
    instance, requests = service(branch_status=status)
    with pytest.raises(updates.VersionCheckError, match=f"privateUpdates.{key}"):
        await instance.check()
    assert len(requests) == 1
    with pytest.raises(updates.VersionCheckError):
        await instance.check()
    assert len(requests) == 1  # failures do not cause a request storm
    with pytest.raises(updates.VersionCheckError):
        await instance.check(force=True)
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_failed_forced_check_invalidates_previous_success():
    instance, _ = service(revision=NEW)
    await instance.check()
    def offline(request):
        raise httpx.ConnectError("secret must not escape", request=request)
    instance._client_factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(offline))
    with pytest.raises(updates.VersionCheckError, match="^privateUpdates.checkFailed$"):
        await instance.check(force=True)
    assert instance.cached() is None


@pytest.mark.asyncio
async def test_token_stays_on_fixed_api_host_and_redirects_are_not_followed(monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_UPDATE_GITHUB_TOKEN", "sentinel-secret")
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://other.example/collect"})
    with pytest.raises(repo.RepositoryCheckError, match="checkFailed"):
        await repo.request_metadata("branches/main", client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert len(seen) == 1 and seen[0].url.host == "api.github.com"
    assert seen[0].headers["Authorization"] == "Bearer sentinel-secret"
    with pytest.raises(repo.RepositoryCheckError):
        await repo.request_metadata("https://other.example/")


def test_gh_uses_existing_login_without_extracting_credential(monkeypatch):
    monkeypatch.setattr(repo.shutil, "which", lambda _: "gh")
    def run(command, **kwargs):
        assert command[:6] == ["gh", "api", "--hostname", "github.com", "--method", "GET"]
        assert command[-1] == "repos/ojos0885/Lucern/branches/main"
        assert not kwargs.get("shell")
        return SimpleNamespace(stdout='HTTP/2.0 200 OK\ncontent-type: application/json\n\n{"commit":{"sha":"' + NEW + '"}}')
    monkeypatch.setattr(repo.subprocess, "run", run)
    assert repo._gh_request("branches/main", 8)["commit"]["sha"] == NEW


def test_install_stamp_is_validated_and_unknown_is_not_current(tmp_path):
    package = tmp_path / "deeptutor"
    package.mkdir()
    assert repo.installed_revision(package) == ("", False)
    path = package / "_build_source.json"
    path.write_text(json.dumps(dict(schema_version=1, repository=repo.REPOSITORY, revision=OLD, dirty=False)))
    assert repo.installed_revision(package) == (OLD, False)
    path.write_text(json.dumps(dict(schema_version=1, repository="HKUDS/DeepTutor", revision=OLD)))
    assert repo.installed_revision(package) == ("", False)


def test_private_installation_never_offers_public_package_commands(monkeypatch):
    for mode in ["source", "pypi", "docker", "unknown"]:
        monkeypatch.setattr(updates, "_detect_installation_layout", lambda: updates.Installation(
            mode=mode, current_version="1.7.2", automatic_update=True, command="public-upgrade", reason=""))
        result = updates.detect_installation()
        assert not result.automatic_update and result.command == ""
        assert result.reason == "privateUpdates.manualUpgrade"


@pytest.mark.asyncio
async def test_manual_check_does_not_enable_automatic_checks(monkeypatch):
    from deeptutor.api.routers import system
    instance, calls = service(revision=NEW)
    monkeypatch.setattr(system, "get_runtime_settings_service", lambda: SimpleNamespace(load_system=lambda: {"version_check_enabled": False}))
    monkeypatch.setattr(system, "get_version_check_service", lambda: instance)
    monkeypatch.setattr(system, "_update_payload", lambda **kwargs: kwargs)
    result = await system._checked_update_payload()
    assert not calls and not result["check_enabled"]
    result = await system._checked_update_payload(force=True)
    assert calls and not result["check_enabled"]
    assert result["result"].repository["comparison"] == "identical"


@pytest.mark.asyncio
async def test_public_two_part_release_tag_and_asset_extraction():
    installer_url = f"{repo.REPOSITORY_URL}/releases/download/v1.0/Lucern-Windows-v1.0-Setup.exe"
    sums_url = f"{repo.REPOSITORY_URL}/releases/download/v1.0/SHA256SUMS.txt"

    def handler(request):
        if request.url.path.endswith("/branches/main"):
            return httpx.Response(200, json={"commit": {"sha": NEW}})
        if "/compare/" in request.url.path:
            return httpx.Response(200, json={"status": "ahead"})
        return httpx.Response(
            200,
            json={
                "tag_name": "v1.0",
                "name": "Lucern v1.0",
                "html_url": f"{repo.REPOSITORY_URL}/releases/tag/v1.0",
                "draft": False,
                "prerelease": False,
                "body": "Initial public release",
                "assets": [
                    {
                        "name": "Lucern-Windows-v1.0-Setup.exe",
                        "browser_download_url": installer_url,
                        "size": 123456,
                    },
                    {
                        "name": "SHA256SUMS.txt",
                        "browser_download_url": sums_url,
                        "size": 256,
                    },
                ],
            },
        )

    instance = updates.RepositoryVersionCheckService(
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        revision_reader=lambda: (OLD, False),
    )
    result = await instance.check(force=True)
    assert result.release is not None
    assert result.release.version == "1.0"
    assert result.release.installer_url == installer_url
    assert result.release.installer_name == "Lucern-Windows-v1.0-Setup.exe"
    assert result.release.installer_size == 123456
    assert result.release.checksums_url == sums_url


def test_installed_revision_reads_packaged_build_commit_fallback(tmp_path):
    runtime_root = tmp_path / "runtime"
    package = runtime_root / "core" / "deeptutor"
    package.mkdir(parents=True)
    (runtime_root / "BUILD_INFO.json").write_text("{}", encoding="utf-8")
    (runtime_root / "BUILD_COMMIT").write_text(f"{NEW}\n", encoding="utf-8")
    assert repo.installed_revision(package) == (NEW, False)


@pytest.mark.asyncio
async def test_desktop_installer_updater_verifies_sha256_and_fails_closed_on_mismatch(tmp_path):
    import hashlib

    payload_bytes = b"MZ-fake-nsis-installer-payload"
    good_sha = hashlib.sha256(payload_bytes).hexdigest()
    installer_url = f"{repo.REPOSITORY_URL}/releases/download/v9.9.0/Lucern-Windows-v9.9.0-Setup.exe"
    sums_url = f"{repo.REPOSITORY_URL}/releases/download/v9.9.0/SHA256SUMS.txt"
    release_info = updates.ReleaseInfo(
        version="9.9.0",
        name="Lucern v9.9.0",
        published_at="",
        url=f"{repo.REPOSITORY_URL}/releases/tag/v9.9.0",
        excerpt="",
        migration_warning=False,
        installer_url=installer_url,
        installer_name="Lucern-Windows-v9.9.0-Setup.exe",
        installer_size=len(payload_bytes),
        checksums_url=sums_url,
    )

    # 1. Checksum mismatch must fail closed and delete .part without launching
    launched = []

    def bad_handler(request):
        if str(request.url) == sums_url:
            return httpx.Response(200, text=f"{'0' * 64}  Lucern-Windows-v9.9.0-Setup.exe\n")
        return httpx.Response(200, content=payload_bytes, headers={"content-length": str(len(payload_bytes))})

    bad_updater = updates.DesktopInstallerUpdater(
        download_dir=tmp_path / "dl-bad",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(bad_handler)),
        launcher_fn=lambda p: launched.append(p),
    )
    bad_state = await bad_updater.run(release_info)
    assert bad_state.status == "failed"
    assert bad_state.error == "privateUpdates.checksumMismatch"
    assert not launched
    assert not list((tmp_path / "dl-bad").glob("*"))

    # 2. Valid SHA-256 through trusted GitHub redirect downloads, verifies, stages (ready_to_restart),
    #    and only launches on explicit restart request (Plan 1 silent fallback)
    redirect_url = "https://objects.githubusercontent.com/github-production-release-asset/12345"

    def good_handler(request):
        if str(request.url) == sums_url:
            return httpx.Response(200, text=f"{good_sha}  Lucern-Windows-v9.9.0-Setup.exe\n")
        if str(request.url) == installer_url:
            return httpx.Response(302, headers={"Location": redirect_url})
        if str(request.url) == redirect_url:
            return httpx.Response(200, content=payload_bytes, headers={"content-length": str(len(payload_bytes))})
        return httpx.Response(404)

    good_updater = updates.DesktopInstallerUpdater(
        download_dir=tmp_path / "dl-good",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(good_handler)),
        launcher_fn=lambda p: launched.append(p),
    )
    good_state = await good_updater.run(release_info)
    assert good_state.status == "ready_to_restart"
    assert good_state.strategy == "installer"
    assert not launched

    restarting = await good_updater.launch_staged_update(handled_by_shell=False)
    assert restarting.status == "restarting"
    assert len(launched) == 1
    assert launched[0].name == "Lucern-Windows-v9.9.0-Setup.exe"
    assert launched[0].read_bytes() == payload_bytes


@pytest.mark.asyncio
async def test_desktop_updater_plan2_runtime_hot_switch_and_min_shell_fallback(tmp_path):
    import hashlib
    import json

    target_id, node_platform, node_arch = updates._current_desktop_target()
    archive_name = f"open-deeptutor-core-1.2.0-abcdef123-{node_arch}.tar.gz"
    manifest_name = f"Lucern-Runtime-v1.2.0-{target_id}.manifest.json"
    installer_name = "Lucern-Windows-v1.2.0-Setup.exe"

    archive_bytes = b"fake-signed-runtime-tar-gz-bytes"
    installer_bytes = b"MZ-fake-fallback-installer-bytes"
    archive_sha = hashlib.sha256(archive_bytes).hexdigest()
    installer_sha = hashlib.sha256(installer_bytes).hexdigest()

    manifest_obj = {
        "formatVersion": 1,
        "protocolVersion": 1,
        "platform": node_platform,
        "arch": node_arch,
        "runtimeId": f"1.2.0-abcdef123-{node_arch}",
        "coreVersion": "1.2.0",
        "archive": archive_name,
        "sha256": archive_sha,
        "minShellVersion": "1.0.0",
        "signature": "c2ln",
    }
    manifest_bytes = json.dumps(manifest_obj).encode("utf-8")
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    base = f"{repo.REPOSITORY_URL}/releases/download/v1.2.0"
    release_payload = {
        "tag_name": "v1.2.0",
        "name": "Lucern v1.2.0",
        "published_at": "2026-12-12T00:00:00Z",
        "html_url": f"{repo.REPOSITORY_URL}/releases/tag/v1.2.0",
        "body": "Runtime hot-switch release.",
        "draft": False,
        "prerelease": False,
        "assets": [
            {"name": "SHA256SUMS.txt", "browser_download_url": f"{base}/SHA256SUMS.txt", "size": 256},
            {"name": manifest_name, "browser_download_url": f"{base}/{manifest_name}", "size": len(manifest_bytes)},
            {"name": archive_name, "browser_download_url": f"{base}/{archive_name}", "size": len(archive_bytes)},
            {"name": installer_name, "browser_download_url": f"{base}/{installer_name}", "size": len(installer_bytes)},
        ],
    }
    rel = updates._release_from_payload(release_payload)
    assert rel.runtime_manifest_name == manifest_name
    assert rel.runtime_archive_name == archive_name
    assert rel.installer_name == installer_name

    sums_text = (
        f"{archive_sha}  {archive_name}\n"
        f"{manifest_sha}  {manifest_name}\n"
        f"{installer_sha}  {installer_name}\n"
    )

    def make_handler(cur_manifest_bytes: bytes, cur_sums: str):
        def handler(request):
            url = str(request.url)
            if url.endswith("/SHA256SUMS.txt"):
                return httpx.Response(200, text=cur_sums)
            if url.endswith(f"/{manifest_name}"):
                return httpx.Response(200, content=cur_manifest_bytes)
            if url.endswith(f"/{archive_name}"):
                return httpx.Response(200, content=archive_bytes, headers={"content-length": str(len(archive_bytes))})
            if url.endswith(f"/{installer_name}"):
                return httpx.Response(200, content=installer_bytes, headers={"content-length": str(len(installer_bytes))})
            return httpx.Response(404)
        return handler

    # 1. Compatible shell -> Plan 2 downloads signed runtime + manifest -> enters "staging" -> complete -> "ready_to_restart"
    updater = updates.DesktopInstallerUpdater(
        download_dir=tmp_path / "dl-runtime",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(make_handler(manifest_bytes, sums_text))),
    )
    staged = await updater.run(rel, prefer_runtime=True, shell_version="1.0.1", stage_only=True)
    assert staged.status == "staging"
    assert staged.strategy == "runtime"
    assert staged.manifest_path.endswith(manifest_name)
    assert (tmp_path / "dl-runtime" / archive_name).read_bytes() == archive_bytes

    ready = await updater.complete_runtime_staging(ok=True)
    assert ready.status == "ready_to_restart"
    assert ready.strategy == "runtime"

    # Transport checks cannot trust a shell requirement before Electron verifies Ed25519.
    newer_shell_manifest = json.dumps({**manifest_obj, "minShellVersion": "2.0.0"}).encode("utf-8")
    newer_shell_sha = hashlib.sha256(newer_shell_manifest).hexdigest()
    newer_sums = (
        f"{archive_sha}  {archive_name}\n"
        f"{newer_shell_sha}  {manifest_name}\n"
        f"{installer_sha}  {installer_name}\n"
    )
    fb_updater = updates.DesktopInstallerUpdater(
        download_dir=tmp_path / "dl-fallback",
        client_factory=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(make_handler(newer_shell_manifest, newer_sums))
        ),
    )
    fb_state = await fb_updater.run(rel, prefer_runtime=True, shell_version="1.0.1", stage_only=True)
    assert fb_state.status == "staging"
    assert fb_state.manifest_sha256 == newer_shell_sha
    assert fb_state.strategy == "runtime"
    if updates.os.name == "nt":
        reported = await fb_updater.complete_runtime_staging(
            ok=False, error="shell_incompatible", fallback_to_installer=True, manifest_sha256=newer_shell_sha,
        )
        assert reported.strategy == "installer"
        download = fb_updater._task
        replay = await fb_updater.complete_runtime_staging(
            ok=False, error="shell_incompatible", fallback_to_installer=True, manifest_sha256=newer_shell_sha,
        )
        assert replay.strategy == "installer" and fb_updater._task is download
        assert download is not None
        finished = await download
        assert finished.status == "ready_to_restart" and finished.installer_path.endswith(installer_name)
