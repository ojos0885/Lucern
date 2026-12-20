"""Range requests retain stable asset identity; fallbacks own the output exclusively."""

import asyncio
import hashlib
import json

import httpx
import pytest

from deeptutor.services import app_update as updater


@pytest.fixture
def block_payload(monkeypatch):
    monkeypatch.setattr(updater, "_RANGE_MIN_FILE_BYTES", 4096)
    monkeypatch.setattr(updater, "_RANGE_CHUNK_BYTES", 4096)
    monkeypatch.setattr(updater, "_RANGE_MAX_CHUNK_RETRIES", 0)
    return bytes(range(256)) * 64


ASSET = "https://github.com/ojos0885/Lucern/releases/download/v1.4.2/Lucern-Windows-Setup.exe"


def partial(req, payload):
    lo, hi = map(int, req.headers["Range"][6:].split("-"))
    return httpx.Response(
        206,
        headers={"Content-Range": f"bytes {lo}-{hi}/{len(payload)}"},
        content=payload[lo : hi + 1],
    )


@pytest.mark.asyncio
async def test_redirect_for_head_is_not_a_get_url(tmp_path, block_payload):
    seen = []

    async def handle(req):
        seen.append((req.method, req.url.path))
        if req.url.host == "github.com":
            return httpx.Response(
                302,
                headers={"Location": f"https://release-assets.githubusercontent.com/{req.method}"},
            )
        if req.url.path != "/" + req.method:
            return httpx.Response(403)
        if req.method == "HEAD":
            return httpx.Response(
                200, headers={"Accept-Ranges": "bytes", "Content-Length": str(len(block_payload))}
            )
        return partial(req, block_payload)

    path = tmp_path / "test.part"
    job = updater.DesktopInstallerUpdater(download_dir=tmp_path)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        digest = await job._stream_to_file_checked(client, ASSET, path, len(block_payload))
    assert digest == hashlib.sha256(block_payload).hexdigest()
    assert seen.count(("GET", "/GET")) == 4
    assert path.read_bytes() == block_payload


@pytest.mark.asyncio
async def test_range_tasks_exit_before_single_stream(tmp_path, block_payload):
    running = set()
    remaining_at_fallback = []
    ready = asyncio.Event()

    async def handle(req):
        if req.method == "HEAD":
            return httpx.Response(
                200, headers={"Accept-Ranges": "bytes", "Content-Length": str(len(block_payload))}
            )
        if "range" not in req.headers:
            remaining_at_fallback.append(len(running))
            return httpx.Response(200, content=block_payload)
        span = req.headers["range"]
        running.add(span)
        if len(running) == 4:
            ready.set()
        try:
            await asyncio.wait_for(ready.wait(), timeout=3)
            if span.startswith("bytes=0-"):
                return httpx.Response(200, content=block_payload)
            await asyncio.sleep(0.15)
            return partial(req, block_payload)
        finally:
            running.remove(span)

    path = tmp_path / "test.part"
    job = updater.DesktopInstallerUpdater(download_dir=tmp_path)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        await job._stream_to_file_checked(client, ASSET, path, len(block_payload))
        await asyncio.sleep(0.2)
    assert remaining_at_fallback == [0]
    assert not path.with_name("test.part.chunks").exists()
    assert path.read_bytes() == block_payload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["delta", "failure", "legacy", "bad_base", "wrong_target", "no_savings", "missing_hash"]
)
async def test_runtime_delta_requires_an_exact_base_and_retries_full_once(
    tmp_path, monkeypatch, mode
):
    from deeptutor.api.contracts.responses.settings import GetDesktopUpdateStatusResponse

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    monkeypatch.setattr(updater, "__version__", "1.4.2")
    monkeypatch.setattr(updater, "_current_desktop_target", lambda: ("windows-x64", "win32", "x64"))
    origin = "https://github.com/ojos0885/Lucern/releases/download/v1.4.3/"
    base = tmp_path / "open-deeptutor-core-1.4.2-deadbeef0-x64.tar.gz"
    base.write_bytes(b"old archived runtime")
    old_sha = sha(base.read_bytes())
    if mode == "bad_base":
        base.write_bytes(b"bad archived runtime")
    name = "open-deeptutor-core-1.4.3-123456789-x64.tar.gz"
    manifest = "Lucern-Runtime-v1.4.3-windows-x64.manifest.json"
    patch = "Lucern-Delta-v1.4.2-to-v1.4.3-windows-x64.delta"
    payload = b"new archived runtime" * 10
    delta_bytes = b"delta" if mode != "no_savings" else payload
    files = {
        name: payload,
        manifest: json.dumps(
            {
                "formatVersion": 1,
                "protocolVersion": 1,
                "platform": "win32",
                "arch": "x64",
                "archive": name,
                "sha256": sha(payload),
                "coreVersion": "1.4.3",
                "runtimeId": "next",
            }
        ).encode(),
        patch: delta_bytes,
        patch + ".json": json.dumps(
            {
                "formatVersion": 1,
                "algorithm": "lucern-delta-v1",
                "signature": "checked-by-shell",
                "baseVersion": "1.4.2",
                "targetVersion": "1.4.3",
                "baseSha256": old_sha,
                "targetSha256": sha(payload) if mode != "wrong_target" else old_sha,
                "baseSize": base.stat().st_size,
                "targetSize": len(payload),
                "patches": [
                    {"index": 0, "sha256": sha(delta_bytes), "compressedSize": len(delta_bytes)}
                ],
                "fullPackage": {"filename": name, "sha256": sha(payload), "size": len(payload)},
            }
        ).encode(),
    }
    files["SHA256SUMS.txt"] = "\n".join(
        f"{sha(data)}  {key}"
        for key, data in files.items()
        if mode != "missing_hash" or key != patch
    ).encode()
    fetched = []

    def serve(req):
        key = req.url.path.split("/")[-1]
        if req.method == "GET":
            fetched.append(key)
        return httpx.Response(200, content=files[key])

    api = updater.DesktopInstallerUpdater(
        download_dir=tmp_path,
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(serve)),
    )
    release = updater.ReleaseInfo(
        "1.4.3",
        "Lucern",
        "",
        "",
        "",
        False,
        checksums_url=origin + "SHA256SUMS.txt",
        runtime_manifest_url=origin + manifest,
        runtime_manifest_name=manifest,
        runtime_archive_url=origin + name,
        runtime_archive_name=name,
        runtime_archive_size=len(payload),
    )
    state = await api.run(release, shell_version="1.4.1" if mode == "legacy" else "1.4.2")
    assert state.status == "staging", state
    if mode not in ("delta", "failure"):
        assert patch not in fetched and (tmp_path / name).read_bytes() == payload
        return
    assert name not in fetched and patch in fetched
    wire = GetDesktopUpdateStatusResponse.model_validate(state.to_dict()).model_dump()
    assert wire["delta_manifest_path"] == str(tmp_path / (patch + ".json"))
    assert wire["delta_base_path"] == str(base) and base.read_bytes() == b"old archived runtime"
    assert wire["archive_sha256"] == sha(payload)
    assert (tmp_path / patch).read_bytes() == delta_bytes
    report = dict(operation_id=state.operation_id, manifest_sha256=state.manifest_sha256)
    if mode == "failure":
        retry = await api.complete_runtime_staging(ok=False, error="delta_unavailable", **report)
        assert retry.status == "downloading" and not retry.delta_manifest_path
        await api._task
        assert api.state().status == "staging" and not api.state().delta_manifest_path
        assert (tmp_path / name).read_bytes() == payload and fetched.count(patch) == 1
    else:
        (tmp_path / name).write_bytes(payload)  # Result of the separate, signature-verifying shell.
    ready = await api.complete_runtime_staging(ok=True, runtime_id="next", **report)
    assert ready.status == "ready_to_restart"
    assert (tmp_path / name).read_bytes() == payload
    assert not base.exists() and not (tmp_path / patch).exists()
