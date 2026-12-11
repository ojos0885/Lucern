"""Red-team acceptance tests for P1 local_packs v2, asset_path_resolver, LocalLlamaSupervisor, LocalHeavyEngineMutex, and B-1 capabilities."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import errno
import hashlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers import local_packs as local_packs_router
from deeptutor.runtime import heavy_engine_mutex, power_lifecycle
from deeptutor.runtime.resource_guard import GB, MB, HostMemorySample, get_resource_guard
from deeptutor.services import asset_path_resolver
from deeptutor.services.assets import pack_manager
from deeptutor.services.llm import capabilities, model_tier
from deeptutor.services.llm import local_llama_supervisor as lls
from deeptutor.services.llm.local_concurrency import local_foreground_scope
from deeptutor.services.voice import local_packs
from deeptutor.utils.pinned_http import DestinationRejected

REPO_ROOT = Path(__file__).resolve().parents[3]
LOCAL_PACKS_JSON = REPO_ROOT / "dt-src" / "deeptutor" / "services" / "voice" / "local_packs.json"


def _make_zip_bytes(entries: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data, ext_attr in entries:
            info = zipfile.ZipInfo(name)
            info.external_attr = ext_attr
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _clean_singletons(monkeypatch: pytest.MonkeyPatch):
    lls.reset_local_llama_supervisor()
    heavy_engine_mutex.reset_heavy_engine_mutex()
    if hasattr(local_packs._load_pack_catalog, "cache_clear"):
        local_packs._load_pack_catalog.cache_clear()
    with local_packs._STATE_LOCK:
        local_packs._RUNTIME_STATES.clear()
        local_packs._ACTIVE_TASKS.clear()
        local_packs._CANCEL_EVENTS.clear()
        local_packs._UNLOAD_HOOKS.clear()
    yield
    lls.reset_local_llama_supervisor()
    heavy_engine_mutex.reset_heavy_engine_mutex()
    if hasattr(local_packs._load_pack_catalog, "cache_clear"):
        local_packs._load_pack_catalog.cache_clear()
    with local_packs._STATE_LOCK:
        local_packs._RUNTIME_STATES.clear()
        local_packs._ACTIVE_TASKS.clear()
        local_packs._CANCEL_EVENTS.clear()
        local_packs._UNLOAD_HOOKS.clear()


# ---------------------------------------------------------------------------
# 1. local_packs v2 manifest + Decision 2A + cleanroom X1 domains
# ---------------------------------------------------------------------------


def test_local_packs_v2_vlm_reverted_to_v1_and_zero_sherpa_onnx() -> None:
    raw_text = LOCAL_PACKS_JSON.read_text(encoding="utf-8")
    assert "sherpa_onnx" not in raw_text.lower()
    assert "sherpa-onnx" not in raw_text.lower()
    assert "lucern-vl-8b-v2" not in raw_text.lower()

    data = json.loads(raw_text)
    assert data["schema_version"] == 2
    by_id = {p["pack_id"]: p for p in data["packs"]}

    vlm = by_id["lucern-vl-8b-v1-q4km"]
    assert vlm["promoted"] is True
    assert vlm["asset_domain"] == "local_vlm"
    assert vlm["total_bytes"] == 6186815008
    assert [f["sha256"] for f in vlm["files"]] == [
        "1493e51aad5521f66ead7c9fa970f4d8516a3123347f906ab76105f25bc2a2d5",
        "023d711100d3a0dc412a7aee81fc76b5fefe5525b914a27b3cd02a31993b35d0",
    ]

    ocr_packs = pack_manager.list_packs_v2(domain="local_ocr")
    asr_packs = pack_manager.list_packs_v2(domain="local_asr")
    assert len(ocr_packs) >= 1
    assert len(asr_packs) >= 1
    assert all(p["asset_domain"] == "ocr_formula" and p["engine"] == "onnxruntime" for p in ocr_packs)
    assert all(p["asset_domain"] == "asr_lecture" and p["engine"] == "onnxruntime" for p in asr_packs)


# ---------------------------------------------------------------------------
# 2. Downloader 6-point hardening (302 CDN whitelist, SSRF reject, SHA-256, 0 re-hash, AV)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_302_cdn_whitelist_allows_modelscope_to_aliyuncs_and_zero_duplicate_rehash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"GGUF-mock-weights-payload"
    sha = hashlib.sha256(payload).hexdigest()
    spec = {
        "schema_version": 2,
        "asset_domain": "local_llm",
        "pack_id": "synthetic-4b",
        "display_name": {"zh": "test", "en": "test"},
        "engine": "llama_cpp",
        "license_spdx": "Apache-2.0",
        "gpl_free_verified": True,
        "revision": "1" * 40,
        "source_repo": "lucern-ai/test-4b",
        "mirrors": [],
        "archive_format": "none",
        "total_bytes": len(payload),
        "min_ram_gb": 8,
        "sample_rate": 24000,
        "languages": ["zh", "en"],
        "voices": [],
        "files": [
            {
                "relative_path": "model.gguf",
                "size_bytes": len(payload),
                "sha256": sha,
                "sources": [
                    {
                        "mirror_id": "modelscope",
                        "region": "cn",
                        "url": "https://modelscope.cn/models/lucern-ai/test/resolve/master/model.gguf",
                    }
                ],
            }
        ],
        "install_dir_rel": "model_cache/llm/synthetic-4b",
    }

    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"synthetic-4b": spec})
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(local_packs, "validate_destination", lambda url: None)

    seen_urls: list[str] = []

    class FakeStreamResponse:
        def __init__(self, status_code: int, headers: dict[str, str], body: bytes = b"") -> None:
            self.status_code = status_code
            self.headers = httpx.Headers(headers)
            self._body = body

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=httpx.Request("GET", "https://x"), response=self)  # type: ignore[arg-type]

        async def aiter_bytes(self, chunk_size: int = 262_144):
            if self._body:
                yield self._body

    class FakeClient:
        def stream(self, method: str, url: str, headers=None, follow_redirects: bool = False):
            seen_urls.append(url)
            assert follow_redirects is False
            if url.startswith("https://modelscope.cn/"):
                return FakeStreamResponse(
                    302,
                    {"location": "https://oss-cn-hangzhou.aliyuncs.com/lucern/model.gguf"},
                )
            return FakeStreamResponse(200, {"etag": '"etag-1"'}, payload)

    @asynccontextmanager
    async def fake_pinned_client(**kwargs):
        yield FakeClient()

    monkeypatch.setattr(local_packs, "pinned_async_client", fake_pinned_client)

    hash_calls = 0
    real_sha256_file = local_packs._sha256_file

    def counting_sha256(path: Path) -> str:
        nonlocal hash_calls
        hash_calls += 1
        return real_sha256_file(path)

    monkeypatch.setattr(local_packs, "_sha256_file", counting_sha256)

    await local_packs._run_install("synthetic-4b", asyncio.Event())

    status = local_packs.get_pack_status_v2("synthetic-4b")["runtime_state"]
    assert status["status"] == "ready"
    assert status["error_code"] is None
    assert seen_urls == [
        "https://modelscope.cn/models/lucern-ai/test/resolve/master/model.gguf",
        "https://oss-cn-hangzhou.aliyuncs.com/lucern/model.gguf",
    ]
    # Single-file install hashes .part once and skips duplicate re-hash in verify_local_voice_pack
    assert hash_calls == 1


@pytest.mark.parametrize(
    "bad_target",
    [
        "https://evil.example.com/payload.gguf",
        "https://127.0.0.1/payload.gguf",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/payload.gguf",
        "https://192.168.1.10/payload.gguf",
        "http://oss-cn-hangzhou.aliyuncs.com/insecure.gguf",
        "https://[::1]/payload.gguf",
    ],
)
@pytest.mark.asyncio
async def test_redirect_to_internal_arbitrary_or_literal_ip_rejected(
    bad_target: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"hello"
    sha = hashlib.sha256(payload).hexdigest()
    spec = {
        "schema_version": 2,
        "asset_domain": "local_llm",
        "pack_id": "redirect-reject",
        "display_name": {"zh": "t", "en": "t"},
        "engine": "llama_cpp",
        "license_spdx": "Apache-2.0",
        "gpl_free_verified": True,
        "revision": "1" * 40,
        "mirrors": [],
        "total_bytes": len(payload),
        "files": [
            {
                "relative_path": "m.gguf",
                "size_bytes": len(payload),
                "sha256": sha,
                "sources": [{"mirror_id": "modelscope", "url": "https://modelscope.cn/m.gguf"}],
            }
        ],
        "install_dir_rel": "model_cache/llm/redirect-reject",
    }

    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"redirect-reject": spec})
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(local_packs, "validate_destination", lambda url: None)

    class RedirectResp:
        status_code = 302
        headers = httpx.Headers({"location": bad_target})

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class FakeClient:
        def stream(self, method: str, url: str, headers=None, follow_redirects: bool = False):
            return RedirectResp()

    @asynccontextmanager
    async def fake_pinned_client(**kwargs):
        yield FakeClient()

    monkeypatch.setattr(local_packs, "pinned_async_client", fake_pinned_client)

    with pytest.raises(DestinationRejected):
        local_packs._validate_redirect_cdn_url(bad_target)

    await local_packs._run_install("redirect-reject", asyncio.Event())
    state = local_packs.get_pack_status_v2("redirect-reject")["runtime_state"]
    assert state["status"] == "not_installed"
    assert state["error_code"] == "destination_rejected"


@pytest.mark.parametrize("bad_sha", ["", "<PENDING_SHA256>", "deadbeef", "g" * 64])
@pytest.mark.asyncio
async def test_fail_closed_rejects_empty_or_placeholder_sha256_before_download(
    bad_sha: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = {
        "schema_version": 2,
        "asset_domain": "local_engine",
        "pack_id": "pending-engine",
        "display_name": {"zh": "t", "en": "t"},
        "engine": "llama_cpp_server",
        "license_spdx": "MIT",
        "gpl_free_verified": True,
        "revision": "0" * 40,
        "mirrors": [],
        "archive_format": "zip",
        "total_bytes": 100,
        "files": [] if bad_sha == "" else [
            {
                "relative_path": "engine.zip",
                "size_bytes": 100,
                "sha256": bad_sha,
                "sources": [{"mirror_id": "github", "url": "https://github.com/ggml-org/llama.cpp/releases/download/b1/engine.zip"}],
            }
        ],
        "install_dir_rel": "model_cache/engines/pending-engine",
    }
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"pending-engine": spec})

    network_called = False

    @asynccontextmanager
    async def fail_if_network_called(**kwargs):
        nonlocal network_called
        network_called = True
        raise AssertionError("Network must never be touched when SHA-256 is missing/invalid")
        yield  # pragma: no cover

    monkeypatch.setattr(local_packs, "pinned_async_client", fail_if_network_called)

    # Also test real llama-server slot in catalog (empty files)
    assert local_packs._validate_pack_file_hashes(spec) == "missing_or_invalid_sha256"
    await local_packs._run_install("pending-engine", asyncio.Event())
    state = local_packs.get_pack_status_v2("pending-engine")["runtime_state"]
    assert state["error_code"] == "missing_or_invalid_sha256"
    assert network_called is False


@pytest.mark.asyncio
async def test_winerror_225_and_eacces_map_to_antivirus_blocked_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"MZ-engine"
    spec = {
        "schema_version": 2,
        "asset_domain": "local_engine",
        "pack_id": "av-blocked-engine",
        "display_name": {"zh": "t", "en": "t"},
        "engine": "llama_cpp_server",
        "license_spdx": "MIT",
        "gpl_free_verified": True,
        "revision": "1" * 40,
        "mirrors": [],
        "total_bytes": len(payload),
        "files": [
            {
                "relative_path": "llama-server.exe",
                "size_bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "sources": [{"mirror_id": "github", "url": "https://github.com/ggml-org/llama.cpp/releases/download/b1/llama-server.exe"}],
            }
        ],
        "install_dir_rel": "model_cache/engines/av-blocked-engine",
    }
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"av-blocked-engine": spec})
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)

    win225 = OSError(errno.EACCES, "Operation did not complete successfully because the file contains a virus")
    win225.winerror = 225  # type: ignore[attr-defined]

    async def raise_av(**kwargs):
        raise win225

    monkeypatch.setattr(local_packs, "_download_single_file", raise_av)
    await local_packs._run_install("av-blocked-engine", asyncio.Event())
    assert local_packs.get_pack_status_v2("av-blocked-engine")["runtime_state"]["error_code"] == "antivirus_blocked_engine"

    async def raise_eacces(**kwargs):
        raise PermissionError(errno.EACCES, "Access denied")

    monkeypatch.setattr(local_packs, "_download_single_file", raise_eacces)
    await local_packs._run_install("av-blocked-engine", asyncio.Event())
    assert local_packs.get_pack_status_v2("av-blocked-engine")["runtime_state"]["error_code"] == "antivirus_blocked_engine"


# ---------------------------------------------------------------------------
# 3. safe_extract_zip hardening (ZipSlip, symlink, >20x ratio, max_extracted_bytes)
# ---------------------------------------------------------------------------


def test_safe_extract_zip_blocks_zipslip_symlink_and_zip_bomb(tmp_path: Path) -> None:
    dest = tmp_path / "extract"
    dest.mkdir()

    # Valid zip works
    good_zip = tmp_path / "good.zip"
    good_zip.write_bytes(_make_zip_bytes([("llama-server.exe", b"MZ-ok", 0o100755 << 16)]))
    out = local_packs.safe_extract_zip(good_zip, dest, max_extracted_bytes=1024)
    assert out == [(dest / "llama-server.exe").resolve()]
    assert (dest / "llama-server.exe").read_bytes() == b"MZ-ok"

    # ZipSlip ../ traversal
    slip_zip = tmp_path / "slip.zip"
    slip_zip.write_bytes(_make_zip_bytes([("../pwned.exe", b"evil", 0)]))
    with pytest.raises(ValueError):
        local_packs.safe_extract_zip(slip_zip, dest)
    assert not (tmp_path / "pwned.exe").exists()

    # Zip symlink
    sym_zip = tmp_path / "sym.zip"
    sym_zip.write_bytes(_make_zip_bytes([("evil_link", b"/etc/passwd", 0o120777 << 16)]))
    with pytest.raises(ValueError, match="symlink"):
        local_packs.safe_extract_zip(sym_zip, dest)

    # Zip bomb (> 20x ratio)
    bomb_zip = tmp_path / "bomb.zip"
    bomb_zip.write_bytes(_make_zip_bytes([("zeros.bin", b"\x00" * 100_000, 0)]))
    with pytest.raises(ValueError, match="ratio"):
        local_packs.safe_extract_zip(bomb_zip, dest, max_ratio=20.0)


# ---------------------------------------------------------------------------
# 4. Locked file uninstall -> rollback + pack_in_use (v1 200 + v2 HTTP 409)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_locked_uninstall_rolls_back_and_returns_pack_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"MZ-engine-binary"
    spec = {
        "schema_version": 2,
        "asset_domain": "local_engine",
        "pack_id": "locked-engine",
        "display_name": {"zh": "t", "en": "t"},
        "engine": "llama_cpp_server",
        "license_spdx": "MIT",
        "gpl_free_verified": True,
        "revision": "1" * 40,
        "mirrors": [],
        "total_bytes": len(payload),
        "files": [
            {
                "relative_path": "llama-server.exe",
                "size_bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        ],
        "install_dir_rel": "model_cache/engines/locked-engine",
    }
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"locked-engine": spec})

    pack_dir = local_packs.pack_install_dir("locked-engine")
    pack_dir.mkdir(parents=True, exist_ok=True)
    exe_file = pack_dir / "llama-server.exe"
    exe_file.write_bytes(payload)

    unloaded: list[str] = []
    local_packs.register_pack_unload_hook("local_engine", lambda pid: unloaded.append(pid))

    def locked_rmtree(path, ignore_errors=False):
        assert ignore_errors is False
        raise PermissionError(errno.EACCES, "Sharing violation: file in use")

    monkeypatch.setattr(local_packs.shutil, "rmtree", locked_rmtree)

    # 1. v1 uninstall returns v1 dict with pack_in_use and rolls back pack_dir intact
    v1_res = await local_packs.uninstall_local_voice_pack("locked-engine")
    assert unloaded == ["locked-engine"]
    assert v1_res["runtime_state"]["error_code"] == "pack_in_use"
    assert v1_res["runtime_state"]["status"] == "ready"
    assert exe_file.is_file()  # rolled back cleanly!

    # 2. v2 HTTP router returns HTTP 409 with {"detail": "pack_in_use", ...}
    app = FastAPI()
    app.include_router(local_packs_router.router, prefix="/api/local-packs")
    with TestClient(app) as client:
        resp = client.delete("/api/local-packs/locked-engine")
        assert resp.status_code == 409
        body = resp.json()
        assert body["detail"] == "pack_in_use"
        assert body["pack"]["runtime_state"]["error_code"] == "pack_in_use"


# ---------------------------------------------------------------------------
# 5. Priority 1.5 non-system-drive model_cache resolution
# ---------------------------------------------------------------------------


def test_priority_1_5_non_system_drive_model_cache_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LUCERN_DEV_FORGE_ROOT", raising=False)
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    non_sys_cache = tmp_path / "D_Drive" / "LucernModels"
    model_file = non_sys_cache / "llm" / "lucern-tutor-4b-v2" / "lucern-tutor-4b-v2-imatrix-Q4_K_M.gguf"
    model_file.parent.mkdir(parents=True)
    model_file.write_bytes(b"GGUF")

    # Case A: system.json["storage"]["model_cache_dir"]
    monkeypatch.delenv("LUCERN_MODEL_CACHE_DIR", raising=False)
    runtime_home = tmp_path / "sys_home"
    sys_json = runtime_home / "user" / "settings" / "system.json"
    sys_json.parent.mkdir(parents=True)
    sys_json.write_text(
        json.dumps({"storage": {"model_cache_dir": str(non_sys_cache)}}),
        encoding="utf-8",
    )

    res_sys = asset_path_resolver.resolve_asset_path(
        "lucern-tutor-4b-v2-q4km",
        install_dir_rel="model_cache/llm/lucern-tutor-4b-v2",
        relpath="lucern-tutor-4b-v2-imatrix-Q4_K_M.gguf",
        runtime_home=runtime_home,
    )
    assert res_sys["resolved"] is True
    assert res_sys["source"] == "model_cache"
    assert res_sys["path"] == model_file.resolve()

    # Case B: LUCERN_MODEL_CACHE_DIR env var + local_packs.pack_install_dir
    env_cache = tmp_path / "E_Drive" / "LucernModels"
    env_cache.mkdir(parents=True)
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(env_cache))
    assert local_packs.pack_install_dir("lucern-tutor-4b-v2-q4km") == (
        env_cache / "llm" / "lucern-tutor-4b-v2"
    ).resolve()


# ---------------------------------------------------------------------------
# 6. LocalLlamaSupervisor, LocalHeavyEngineMutex, power events & B-1 capabilities
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_supervisor_state_machine_api_key_not_in_argv_and_memory_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_root = tmp_path / "models"
    model_dir = cache_root / "llm" / "lucern-tutor-4b-v2"
    engine_dir = cache_root / "engines" / "llama-server-win-x64-vulkan"
    model_dir.mkdir(parents=True)
    engine_dir.mkdir(parents=True)
    (model_dir / "lucern-tutor-4b-v2-imatrix-Q4_K_M.gguf").write_bytes(b"GGUF" * 1024)
    exe_name = "llama-server.exe" if lls.os.name == "nt" else "llama-server"
    (engine_dir / exe_name).write_bytes(b"BIN")
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(cache_root))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    # 1. Memory admission reject (low RAM)
    guard = get_resource_guard()
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=8 * GB,
            avail_phys_bytes=1200 * MB,
            avail_commit_bytes=2048 * MB,
            macos_vm_pressure=None,
            python_rss_bytes=300 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    sup = lls.LocalLlamaSupervisor(health_timeout_s=2.0, poll_interval_s=0.01)
    assert sup.state == "stopped"

    spawn_called = False

    def fail_spawn(*args, **kwargs):
        nonlocal spawn_called
        spawn_called = True
        raise AssertionError("Should not spawn on insufficient free RAM")

    with monkeypatch.context() as mp:
        mp.setattr(sup, "_spawn_process", fail_spawn)
        with pytest.raises(lls.LlamaLaunchError) as exc_info:
            await sup.start("lucern-tutor-4b-v2-q4km")
    assert exc_info.value.error_code == "insufficient_free_ram_close_apps"
    assert sup.state == "error"
    assert spawn_called is False

    # 2. Sufficient RAM -> stopped -> starting -> ready -> stopping -> stopped
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=16 * GB,
            avail_phys_bytes=10 * GB,
            avail_commit_bytes=14 * GB,
            macos_vm_pressure=None,
            python_rss_bytes=300 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    observed_argv: list[str] = []
    observed_env: dict[str, str] = {}

    class FakeProc:
        pid = 424242
        returncode = None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

    fake_proc = FakeProc()
    seen_states_during_launch: list[str] = []

    def fake_popen(argv, **kwargs):
        observed_argv.extend(argv)
        observed_env.update(kwargs.get("env") or {})
        seen_states_during_launch.append(sup.state)
        return fake_proc

    class FakeWinJob:
        def attach_and_resume(self, pid: int) -> None:
            assert pid == fake_proc.pid

        def terminate(self) -> None:
            pass

        def close(self) -> None:
            pass

    if lls.os.name == "nt":
        import deeptutor.services.sandbox.win_job as win_job_mod

        monkeypatch.setattr(win_job_mod.WindowsJob, "desktop_lifetime", classmethod(lambda cls: FakeWinJob()))
    monkeypatch.setattr(lls.subprocess, "Popen", fake_popen)

    async def fake_health(port: int, api_key: str, proc) -> None:
        assert sup.state == "starting"
        assert api_key == observed_env["LLAMA_API_KEY"]

    monkeypatch.setattr(sup, "_wait_for_health", fake_health)

    ready_status = await sup.start("lucern-tutor-4b-v2-q4km")
    assert seen_states_during_launch == ["starting"]
    assert ready_status["status"] == "ready"
    assert sup.state == "ready"
    assert "--host" in observed_argv and "127.0.0.1" in observed_argv
    assert "--no-webui" in observed_argv
    assert "--api-key" not in observed_argv
    assert observed_env["LLAMA_API_KEY"] not in observed_argv
    assert len(observed_env["LLAMA_API_KEY"]) >= 32

    stopped_status = await sup.stop(reason="test_done")
    assert stopped_status["status"] == "stopped"
    assert sup.state == "stopped"


@pytest.mark.asyncio
async def test_tray_2m_battery_90s_and_suspend_0s_unload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_now = [1000.0]
    sup = lls.LocalLlamaSupervisor(clock=lambda: fake_now[0])
    monkeypatch.setattr(lls, "_SUPERVISOR", sup)

    class AliveProc:
        pid = 1111
        returncode = None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return 0

    with sup._lock:
        sup._state = "ready"
        sup._pack_id = "lucern-tutor-4b-v2-q4km"
        sup._proc = AliveProc()  # type: ignore[assignment]
        sup._port = 18888
        sup._last_activity = fake_now[0]

    # Tray background -> 120s
    res_tray = await power_lifecycle.handle_power_event(SimpleNamespace(), tmp_path, state="tray_background")
    assert res_tray["state"] == "tray_background"
    assert res_tray["idle_timeout_s"] == 120.0
    assert await sup.check_idle_now() is False
    fake_now[0] += 119.0
    assert await sup.check_idle_now() is False

    # Battery tray -> 90s (already past 119s > 90s, so triggers unload)
    timeout_batt = await sup.on_power_event("tray_background", on_battery=True)
    assert timeout_batt == 90.0
    assert await sup.check_idle_now() is True
    assert sup.state == "stopped"

    # Re-arm ready, foreground restores 600s, suspend triggers 0s immediate unload
    with sup._lock:
        sup._state = "ready"
        sup._pack_id = "lucern-tutor-4b-v2-q4km"
        sup._proc = AliveProc()  # type: ignore[assignment]
        sup._last_activity = fake_now[0]

    res_fg = await power_lifecycle.handle_power_event(SimpleNamespace(), tmp_path, state="foreground")
    assert res_fg["idle_timeout_s"] == 600.0
    assert sup.state == "ready"

    monkeypatch.setattr(power_lifecycle, "_passive_wal_checkpoints", lambda home: [])
    monkeypatch.setattr(power_lifecycle.get_resource_guard(), "on_power_suspend", lambda: None)
    await power_lifecycle.handle_power_event(SimpleNamespace(), tmp_path, state="suspend")
    # Allow scheduled stop task (if async) to complete
    await asyncio.sleep(0.05)
    assert sup.state == "stopped"


@pytest.mark.asyncio
async def test_heavy_engine_mutex_drains_foreground_turn_and_evicts_4b_for_8b_vl() -> None:
    mutex = heavy_engine_mutex.LocalHeavyEngineMutex()
    events: list[str] = []

    async def evict_4b() -> None:
        events.append("evict_4b")

    async def evict_8b() -> None:
        events.append("evict_8b")

    await mutex.acquire("lucern-tutor-4b-v2-q4km", 3200, evict_4b)
    assert mutex.current_owner() == "lucern-tutor-4b-v2-q4km"

    turn_released = asyncio.Event()

    async def active_4b_turn() -> None:
        async with local_foreground_scope(force_local=True):
            events.append("4b_turn_started")
            await asyncio.sleep(0.05)
            events.append("4b_turn_finished")
            turn_released.set()

    async def acquire_8b() -> None:
        await mutex.acquire("lucern-vl-8b-v1-q4km", 7500, evict_8b)
        events.append("8b_acquired")

    t1 = asyncio.create_task(active_4b_turn())
    await asyncio.sleep(0.01)
    t2 = asyncio.create_task(acquire_8b())
    await asyncio.gather(t1, t2)

    assert turn_released.is_set()
    assert mutex.current_owner() == "lucern-vl-8b-v1-q4km"
    # Foreground 4B turn MUST finish before 4B eviction and 8B acquisition
    assert events.index("4b_turn_finished") < events.index("evict_4b") < events.index("8b_acquired")


def test_b1_capabilities_lucern_tutor_4b_v2_tools_and_vl_8b_v1_vision() -> None:
    assert capabilities.supports_tools("llama_cpp", "Lucern-Tutor-4B-v2") is True
    assert capabilities.supports_tools("llama_cpp", "lucern-tutor-4b-v2-imatrix-Q4_K_M.gguf") is True
    assert capabilities.supports_vision("llama_cpp", "lucern-vl-8b-v1") is True
    assert capabilities.supports_tools("llama_cpp", "lucern-vl-8b-v1") is True

    profile = model_tier.resolve_model_tier(
        "llama_cpp",
        "Lucern-Tutor-4B-v2",
        base_url="http://127.0.0.1:18080/v1",
        use_circuit_breaker=False,
    )
    assert profile.tool_surface != "json_only"
    assert profile.source == "L2_model_hub"
