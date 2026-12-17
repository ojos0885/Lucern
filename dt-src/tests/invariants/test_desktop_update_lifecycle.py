"""Desktop release invariants. No live releases, credentials or child processes."""
import asyncio
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
import httpx
import pytest

from deeptutor.api.routers import system
from deeptutor.services import app_update as updates
from deeptutor.services import repository_updates as repo


def payload(version="1.0.3"):
    url = f"{repo.REPOSITORY_URL}/releases"
    return {"tag_name": f"v{version}", "html_url": f"{url}/tag/v{version}", "assets": []}


def asset(name, version="1.0.3", **extra):
    return dict(name=name, browser_download_url=f"{repo.REPOSITORY_URL}/releases/download/v{version}/{name}", **extra)


SETUP = "Lucern-Windows-v1.0.3-Setup.exe"
MANIFEST = "Lucern-Runtime-v1.0.3-windows-x64.manifest.json"
ARCHIVE = "open-deeptutor-core-1.0.3-abcdef123-x64.tar.gz"
SUMS = "SHA256SUMS.txt"


def release():
    return updates._release_from_payload({**payload(), "assets": [asset(i) for i in (SETUP, MANIFEST, ARCHIVE, SUMS)]})


@pytest.fixture(autouse=True)
def platform(monkeypatch):
    monkeypatch.setattr(updates, "__version__", "1.0.2")
    monkeypatch.setattr(updates, "_current_desktop_target", lambda: ("windows-x64", "win32", "x64"))


@pytest.mark.parametrize("target,shell,expected", [
    ("1.0.1", "1.0.0", False), ("v1.0.2", "", False), ("1.0.3", "1.0.3", False),
    ("1.0.3", "1.1", False), ("1.0.10", "1.0.9", True), ("1.1", "1.0.8", True),
    ("1.0.3-rc1", "1.0.1", False), ("1.0.3+build", "", False), ("1.0.3", "1.0.1-r1", False),
    ("1.0.3.4", "", False), ("01.2.3", "", False),
])
@pytest.mark.parametrize("comparison", ["behind", "identical", "unknown", "modified"])
def test_candidate_matrix(target, shell, expected, comparison):
    info = replace(release(), version=target)
    result = updates.VersionCheckResult("1.0.2", info, "", False, {"comparison": comparison})
    assert result.update_available == (comparison == "behind")
    assert (result.desktop_status(shell=shell) == "installable") == (
        expected and comparison in {"behind", "identical"}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("runtime", [False, True])
async def test_no_download_for_equal_older_or_ambiguous(runtime):
    u = updates.DesktopInstallerUpdater(client_factory=lambda: pytest.fail("download"))
    for target in ("1.0.2", "1.0.1", "1.0.5-r1"):
        with pytest.raises(updates.UpdateRequestError, match="alreadyUpToDate"):
            await u.start(replace(release(), version=target), prefer_runtime=runtime)
    assert u.state().status == "idle"


@pytest.mark.asyncio
async def test_apply_rechecks_user_confirmation_and_actual_core(monkeypatch):
    old = release()
    result = updates.VersionCheckResult("1.0.2", old, "", False, {"comparison": "behind"})
    calls = []

    async def refresh(*, force):
        calls.append(force)
        return replace(result, release=current)

    service = SimpleNamespace(cached=lambda: result, check=refresh)
    monkeypatch.setattr(system, "get_version_check_service", lambda: service)
    monkeypatch.setattr(system, "sys", SimpleNamespace(platform="win32"))
    request = system.DesktopUpdateApplyRequest(
        target_version=old.version, release_key=old.candidate_key, shell_version="1.0.2"
    )
    for current in (replace(old, version="1.0.4"), replace(old, asset_revision="replaced"), old):
        if current is old:
            request.core_version = "1.0.3"
        with pytest.raises(HTTPException) as rejected:
            await system.apply_desktop_update(request)
        assert rejected.value.status_code == 409
    assert calls == [True] * 3


@pytest.mark.asyncio
async def test_partial_publication_backoff_coalesces_forced_checks_and_resets(monkeypatch):
    clock, calls = [0], []
    data = payload()

    async def fetch(**_):
        calls.append(clock[0])
        await asyncio.sleep(0)
        return {"comparison": "behind"}, data

    monkeypatch.setattr(updates, "check_repository", fetch)
    service = updates.RepositoryVersionCheckService(clock=lambda: clock[0], r2_latest_url="")
    results = await asyncio.gather(*(service.check(force=True) for _ in range(10)))
    assert len(calls) == 1 and all(r.desktop_status() == "preparing" for r in results)
    clock[0] = 29
    assert (await service.check()).cached
    clock[0] = 30
    await service.check()
    clock[0] = 89
    assert (await service.check()).cached
    data["assets"] = [asset(i) for i in (MANIFEST, ARCHIVE, SETUP)] + [asset(SUMS, state="new")]
    clock[0] = 90
    assert (await service.check()).desktop_status() == "preparing"
    data["assets"][-1]["state"] = "uploaded"
    clock[0] = 120
    assert (await service.check()).desktop_status() == "installable"
    clock[0] += 80000
    assert (await service.check()).cached
    assert calls == [0, 30, 90, 120]


@pytest.mark.parametrize("reverse", [True, False])
def test_official_assets_win_without_last_match_overwrite(reverse):
    legacy = [asset("Open-DeepTutor-Windows-v1.0.3-Setup.exe"), asset("Lucern-Runtime-v1.0.3-x64.tar.gz")]
    official = [asset(n, state="uploaded", size=10) for n in (SETUP, MANIFEST, ARCHIVE, SUMS)]
    data = (legacy + official if reverse else official + legacy) + [
        asset(SETUP, size=123), asset("Lucern-Windows-v1.0.2-Setup.exe"),
        asset("Lucern-Runtime-v1.0.3-macos-x64.manifest.json"),
        asset("open-deeptutor-core-1.0.3-abcdef123-arm64.tar.gz"),
    ]
    row = updates._release_from_payload({**payload(), "assets": data})
    assert (row.installer_name, row.runtime_manifest_name, row.runtime_archive_name) == (SETUP, MANIFEST, ARCHIVE)
    assert row.installer_size == 10
    assert updates._release_from_payload({**payload(), "assets": legacy}).installer_name == legacy[0]["name"]
    for bad in (asset(SETUP, state="starter"), asset("open-deeptutor-core-1.0.3-macos-x64.tar.gz")):
        invalid = updates._release_from_payload({**payload(), "assets": [bad, asset(SUMS)]})
        assert not invalid.runtime_archive_name and not invalid.installer_name


def setup_updater(tmp_path, *, data=b"exe", stream=None, launch=None):
    def handle(request):
        if request.url.path.endswith(SUMS):
            return httpx.Response(200, text=f"{hashlib.sha256(data).hexdigest()}  {SETUP}\n")
        if stream is not None:
            return httpx.Response(200, stream=stream)
        return httpx.Response(200, content=data)

    return updates.DesktopInstallerUpdater(
        download_dir=tmp_path, launcher_fn=launch or (lambda _: pytest.fail("unexpected launch")),
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle)),
    )


@pytest.mark.asyncio
async def test_candidate_owned_through_ready_restart_and_abandon(tmp_path):
    u = setup_updater(tmp_path)
    info = release()
    other = replace(info, asset_revision="other")
    first = await u.start(info, prefer_runtime=False)
    task = u._task
    assert await u.start(info) == first and u._task is task
    with pytest.raises(updates.UpdateInProgressError):
        await u.start(other)
    ready = await task
    assert ready.status == "ready_to_restart" and (await u.start(info)) == ready
    assert json.loads((tmp_path / "installer-handoff.json").read_text())["sha256"] == ready.installer_sha256
    with pytest.raises(updates.UpdateInProgressError):
        await u.start(other)
    with pytest.raises(updates.UpdateRequestError):
        await u.launch_staged_update(operation_id="wrong", handled_by_shell=True)
    identity = dict(operation_id=ready.operation_id, target_version=ready.version, sha256=ready.installer_sha256)
    for changed in ({"target_version": "1.0.4"}, {"sha256": "b" * 64}, {"runtime_id": "foreign"}):
        with pytest.raises(updates.UpdateRequestError):
            await u.launch_staged_update(handled_by_shell=True, **{**identity, **changed})
    assert (await u.launch_staged_update(**identity, action="abandon")).status == "idle"
    new = await u.run(other, prefer_runtime=False)
    assert new.operation_id != ready.operation_id
    await u.launch_staged_update(handled_by_shell=True)
    assert (await u.start(other)).status == "restarting"
    with pytest.raises(updates.UpdateInProgressError):
        await u.start(info)


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["signature_invalid", "staging_unsupported", "integrity_failed", "shell_incompatible"])
async def test_fallback_requires_matching_digest_and_signed_incompatibility(code):
    u = updates.DesktopInstallerUpdater()
    u._active_release = release()
    u._runtime_id, u._min_shell, u._shell_version = "C", "1.0.1", "1.0.2"
    u._set_state(status="staging", strategy="runtime", manifest_sha256="a"*64, operation_id="owner")
    with pytest.raises(updates.UpdateInProgressError):
        await u.start(replace(release(), version="1.0.4"))
    for wrong in ({"manifest_sha256": "c"*64}, {"runtime_id": "B"}, {"operation_id": "old"}):
        with pytest.raises(updates.UpdateRequestError):
            await u.complete_runtime_staging(ok=True, **wrong)
    state = await u.complete_runtime_staging(ok=False, error=code, fallback_to_installer=True, manifest_sha256="a"*64)
    assert state.status == "failed" and state.error == code


@pytest.mark.asyncio
async def test_interruption_and_secondary_unlink_error_keep_original_failure(tmp_path, monkeypatch):
    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * 131072
            raise httpx.ReadError("synthetic disconnect")

    unlink = Path.unlink

    def busy(path, *args, **kwargs):
        if path.name == SETUP + ".part" and path.exists():
            raise PermissionError("locked")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", busy)
    u = setup_updater(tmp_path, stream=Broken())
    state = await u.run(release(), prefer_runtime=False)
    assert (state.status, state.failure_cause) == ("failed", "ReadError")
    assert state.residual_files == (SETUP + ".part",)


@pytest.mark.asyncio
@pytest.mark.parametrize("tamper", [True, False])
async def test_failed_launch_is_terminal_and_retryable(tmp_path, tamper):
    calls = []

    def fail(path):
        calls.append(path)
        raise OSError("spawn")

    u = setup_updater(tmp_path, launch=fail)
    ready = await u.run(release(), prefer_runtime=False)
    if tamper:
        Path(ready.installer_path).write_bytes(b"changed")
    result = await u.launch_staged_update()
    assert result.status == "failed"
    assert len(calls) == (0 if tamper else 1)
    assert (await u.run(release(), prefer_runtime=False)).status == "ready_to_restart"


@pytest.mark.asyncio
@pytest.mark.parametrize("code,expected", [
    ("shell_incompatible", "ready_to_restart"),
    ("signature_invalid", "failed"),
    ("staging_unsupported", "failed"),
])
async def test_only_verified_old_shell_can_fall_back_on_the_same_operation(tmp_path, monkeypatch, code, expected):
    # Simulate the Electron acknowledgement. The desktop suite produces it
    # from real Ed25519 keys and rejects edits to the signed floor.
    installer, archive = b"setup fixture", b"runtime fixture"
    manifest = json.dumps({
        "formatVersion": 1, "protocolVersion": 1, "platform": "win32", "arch": "x64",
        "archive": ARCHIVE, "sha256": hashlib.sha256(archive).hexdigest(), "coreVersion": "1.0.3",
        "minShellVersion": "1.0.3", "runtimeId": "C",
    }).encode()
    files = {SETUP: installer, ARCHIVE: archive, MANIFEST: manifest}
    files[SUMS] = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()
    requests = []

    def handle(request):
        key = request.url.path.split("/")[-1]
        requests.append(key)
        return httpx.Response(200, content=files[key])

    monkeypatch.setattr(updates, "os", SimpleNamespace(name="nt", replace=updates.os.replace))
    updater = updates.DesktopInstallerUpdater(
        download_dir=tmp_path,
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle)),
    )
    staged = await updater.run(release(), shell_version="1.0.2")
    assert staged.status == "staging"
    with pytest.raises(updates.UpdateRequestError):
        await updater.complete_runtime_staging(ok=True, operation_id=staged.operation_id)
    await updater.complete_runtime_staging(
        ok=False, error=code, fallback_to_installer=True,
        manifest_sha256=staged.manifest_sha256, operation_id=staged.operation_id,
    )
    await updater._task
    result = updater.state()
    assert result.status == expected and result.operation_id == staged.operation_id
    assert (SETUP in requests) == (code == "shell_incompatible")
    if code == "shell_incompatible":
        assert result.installer_sha256 == hashlib.sha256(installer).hexdigest()
        failure = await updater.launch_staged_update(
            operation_id=result.operation_id, handled_by_shell=True, action="failed"
        )
        assert failure.status == "failed"
        assert not (tmp_path / "installer-handoff.json").exists()
    else:
        assert result.error == code


@pytest.mark.asyncio
async def test_existing_router_accepts_old_bodies_and_checks_new_handoff_fields(tmp_path, monkeypatch):
    info = release()
    checked = updates.VersionCheckResult("1.0.2", info, "", False, {"comparison": "behind"})

    async def refresh(*, force):
        assert force
        return checked

    updater = setup_updater(tmp_path)
    service = SimpleNamespace(cached=lambda: checked, check=refresh)
    monkeypatch.setattr(system, "get_version_check_service", lambda: service)
    monkeypatch.setattr(system, "get_desktop_installer_updater", lambda: updater)
    monkeypatch.setattr(system, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(system, "os", SimpleNamespace(name="nt"))
    started = await system.apply_desktop_update(system.DesktopUpdateApplyRequest(prefer_runtime=False))
    ready = await updater._task
    response = system.settings_responses.GetDesktopUpdateStatusResponse.model_validate(ready.to_dict())
    assert response.model_dump()["operation_id"] == started["operation_id"]
    request = system.DesktopUpdateRestartRequest(
        operation_id=ready.operation_id, target_version=ready.version,
        sha256="0" * 64, handled_by_shell=True, action="abandon",
    )
    with pytest.raises(HTTPException) as conflict:
        await system.restart_desktop_for_update(request)
    assert conflict.value.status_code == 409
    request.sha256 = ready.installer_sha256
    assert (await system.restart_desktop_for_update(request))["status"] == "idle"


@pytest.mark.asyncio
async def test_store_managed_env_blocks_out_of_band_desktop_updates(monkeypatch):
    monkeypatch.setenv("LUCERN_STORE_MANAGED", "1")
    with pytest.raises(HTTPException) as apply_err:
        await system.apply_desktop_update(system.DesktopUpdateApplyRequest(prefer_runtime=True))
    assert apply_err.value.status_code == 403
    with pytest.raises(HTTPException) as restart_err:
        await system.restart_desktop_for_update(
            system.DesktopUpdateRestartRequest(operation_id="op", target_version="1.3.2")
        )
    assert restart_err.value.status_code == 403
