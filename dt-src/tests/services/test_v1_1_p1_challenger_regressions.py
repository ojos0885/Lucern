"""Challenger Gate 2 regression & boundary tests for Lucern v1.1 Batch P1."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
import zipfile

import httpx
import pytest

from deeptutor.api import desktop_server
from deeptutor.runtime import heavy_engine_mutex
from deeptutor.runtime.resource_guard import GB, MB, HostMemorySample, get_resource_guard
from deeptutor.runtime.runtime_lock import DesktopRuntimeLock, is_desktop_runtime_locked, mark_startup_dirty
from deeptutor.services import asset_path_resolver
from deeptutor.services.config import provider_runtime
from deeptutor.services.llm import capabilities
from deeptutor.services.llm import local_llama_supervisor as lls
from deeptutor.services.voice import local_packs
from deeptutor.utils.pinned_http import DestinationRejected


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
def _clean_state():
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
# 1. Reproducers for Gate 2 Challenger Bugs (must pass once fixed)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_heavy_engine_mutex_evicts_active_llama_supervisor_without_deadlock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sequential eviction of LocalLlamaSupervisor via LocalHeavyEngineMutex must not self-deadlock."""
    cache_root = tmp_path / "models"
    for sub, fname in (
        ("llm/lucern-tutor-4b-v2", "lucern-tutor-4b-v2-imatrix-Q4_K_M.gguf"),
        (
            "engines/llama-server-win-x64-vulkan",
            "llama-server.exe" if os.name == "nt" else "llama-server",
        ),
    ):
        p = cache_root / sub / fname
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"X" * 1024)

    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(cache_root))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    guard = get_resource_guard()
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=32 * GB,
            avail_phys_bytes=24 * GB,
            avail_commit_bytes=28 * GB,
            macos_vm_pressure=None,
            python_rss_bytes=200 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    sup = lls.LocalLlamaSupervisor(health_timeout_s=2.0, poll_interval_s=0.01)

    class FakeProc:
        pid = 9999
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

    monkeypatch.setattr(sup, "_spawn_process", lambda argv, api_key: (FakeProc(), None))

    async def fake_health(port: int, api_key: str, proc) -> None:
        return None

    monkeypatch.setattr(sup, "_wait_for_health", fake_health)

    await sup.start("lucern-tutor-4b-v2-q4km")
    mutex = heavy_engine_mutex.get_heavy_engine_mutex()
    assert mutex.current_owner() == "lucern-tutor-4b-v2-q4km"

    # Evicting 4B for another heavy engine (e.g. X1 SenseVoice) must complete immediately without deadlocking on loop_lock
    await asyncio.wait_for(
        mutex.acquire("sensevoice-small-int8-onnx", 1500, lambda: None),
        timeout=2.0,
    )
    assert mutex.current_owner() == "sensevoice-small-int8-onnx"
    assert sup.state == "stopped"


def test_b1_qwen_prefixed_lucern_vl_vision_and_tools() -> None:
    """'Qwen/Lucern-VL-8B (Q4_K_M)' must not be shadowed by generic 'qwen' -> supports_vision=False."""
    token = "Qwen/Lucern-VL-8B (Q4_K_M)"
    assert capabilities.supports_tools("llama_cpp", token) is True
    assert capabilities.supports_vision("llama_cpp", token) is True


def test_supervisor_build_launch_argv_strips_equals_flag_overrides() -> None:
    """recommended_args using --flag=value syntax must not bypass --api-key / --host / --port filtering."""
    sup = lls.LocalLlamaSupervisor()
    paths = lls._ResolvedLaunchPaths(
        pack_id="p",
        spec={"recommended_args": ["--api-key=leaked", "--host=0.0.0.0", "--port=9999", "-np", "4"]},
        model_alias="alias",
        model_path=Path("m.gguf"),
        mmproj_path=None,
        server_exe=Path("llama-server.exe"),
        engine_pack_id=None,
        is_vlm=False,
        active_ctx=8192,
        est_ram_bytes=1024,
    )
    argv = sup._build_launch_argv(paths, 12345)
    assert not any(arg.startswith("--api-key") for arg in argv)
    assert not any(arg.startswith("--host=") for arg in argv)
    assert not any(arg.startswith("--port=") for arg in argv)


# ---------------------------------------------------------------------------
# 2. Boundary & Security Regression Guards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("hops,expected_status", [(5, "ready"), (6, "not_installed")])
@pytest.mark.asyncio
async def test_redirect_hop_limit_5_allowed_6_rejected(
    hops: int, expected_status: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"OK-HOP-PAYLOAD"
    sha = hashlib.sha256(payload).hexdigest()
    spec = {
        "schema_version": 2,
        "asset_domain": "local_llm",
        "pack_id": f"hop-{hops}",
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
        "install_dir_rel": f"model_cache/llm/hop-{hops}",
    }
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {spec["pack_id"]: spec})
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(local_packs, "validate_destination", lambda url: None)

    class FakeResp:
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

    hop_idx = 0

    class HopClient:
        def stream(self, method: str, url: str, headers=None, follow_redirects: bool = False):
            nonlocal hop_idx
            if hop_idx < hops:
                hop_idx += 1
                return FakeResp(302, {"location": f"https://cdn{hop_idx}.aliyuncs.com/m.gguf"})
            return FakeResp(200, {}, payload)

    @asynccontextmanager
    async def fake_pinned_client(**kwargs):
        yield HopClient()

    monkeypatch.setattr(local_packs, "pinned_async_client", fake_pinned_client)
    await local_packs._run_install(spec["pack_id"], asyncio.Event())
    st = local_packs.get_pack_status_v2(spec["pack_id"])["runtime_state"]
    assert st["status"] == expected_status


def test_safe_extract_zip_blocks_backslash_zipslip_and_drive_paths(tmp_path: Path) -> None:
    dest = tmp_path / "extract"
    dest.mkdir()
    for bad_name in (r"..\..\evil.exe", "C:evil.exe", r"C:\Windows\evil.exe", r"\\server\share\evil.exe"):
        zpath = tmp_path / f"bad_{abs(hash(bad_name))}.zip"
        zpath.write_bytes(_make_zip_bytes([(bad_name, b"evil", 0)]))
        with pytest.raises(ValueError):
            local_packs.safe_extract_zip(zpath, dest)
    with pytest.raises(ValueError, match="null byte"):
        local_packs._validate_archive_member_path("a\x00b.exe", dest.resolve(), is_dir=False)


@pytest.mark.asyncio
async def test_real_open_file_handle_uninstall_returns_pack_in_use_and_preserves_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name != "nt":
        pytest.skip("Windows file-handle sharing lock behavior")
    payload = b"MZ-real-locked-binary"
    spec = {
        "schema_version": 2,
        "asset_domain": "local_engine",
        "pack_id": "real-lock-eng",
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
        "install_dir_rel": "model_cache/engines/real-lock-eng",
    }
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"real-lock-eng": spec})

    pdir = local_packs.pack_install_dir("real-lock-eng")
    pdir.mkdir(parents=True, exist_ok=True)
    exe = pdir / "llama-server.exe"
    exe.write_bytes(payload)

    with exe.open("rb"):
        res = await local_packs.uninstall_local_voice_pack("real-lock-eng")
    assert res["runtime_state"]["error_code"] == "pack_in_use"
    assert exe.is_file()


def test_attach_and_resume_failure_kills_suspended_child_without_zombie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if os.name != "nt":
        pytest.skip("WindowsJob CREATE_SUSPENDED test")
    import psutil
    from deeptutor.services.sandbox.win_job import WindowsJob

    closed = False

    class FailAttachJob:
        def attach_and_resume(self, pid: int) -> None:
            raise OSError("Simulated job attachment failure")

        def close(self) -> None:
            nonlocal closed
            closed = True

    monkeypatch.setattr(WindowsJob, "desktop_lifetime", classmethod(lambda cls: FailAttachJob()))
    spawned_pids: list[int] = []
    real_popen = lls.subprocess.Popen

    def spy_popen(*args, **kwargs):
        proc = real_popen(*args, **kwargs)
        spawned_pids.append(proc.pid)
        return proc

    monkeypatch.setattr(lls.subprocess, "Popen", spy_popen)

    sup = lls.LocalLlamaSupervisor()
    with pytest.raises(OSError):
        sup._spawn_process([sys.executable, "-c", "import time; time.sleep(30)"], "secret-key")
    assert len(spawned_pids) == 1
    time.sleep(0.1)
    assert psutil.pid_exists(spawned_pids[0]) is False
    assert closed is True


def test_resource_guard_exact_1_byte_admission_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    guard = get_resource_guard()
    sup = lls.LocalLlamaSupervisor()
    total = 16 * GB
    crit_phys = max(int(1.2 * GB), int(0.08 * total))
    min_phys_after = crit_phys + 512 * MB
    est = 3000 * MB

    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=total,
            avail_phys_bytes=est + min_phys_after,
            avail_commit_bytes=est + int(1.5 * GB),
            macos_vm_pressure=None,
            python_rss_bytes=100 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )
    sup._check_memory_admission(est)

    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=total,
            avail_phys_bytes=est + min_phys_after - 1,
            avail_commit_bytes=est + int(1.5 * GB),
            macos_vm_pressure=None,
            python_rss_bytes=100 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )
    with pytest.raises(lls.LlamaLaunchError) as exc_info:
        sup._check_memory_admission(est)
    assert exc_info.value.error_code == "insufficient_free_ram_close_apps"


def test_desktop_server_inline_preflight_respects_held_lock_and_clean_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import deeptutor.api.run_server as rs_mod
    import deeptutor.modules.catalog as cat_mod
    import deeptutor.services.diagnostics.sqlite_preflight as sp_mod

    run_preflight = sp_mod.run_sqlite_preflight

    monkeypatch.setattr(desktop_server, "bootstrap_from_stdin", lambda: None)
    monkeypatch.setattr(cat_mod, "require_module", lambda m: None)

    # 1. Lock held -> fail before touching SQLite preflight
    home_locked = tmp_path / "home_locked"
    (home_locked / "data" / "user" / ".runtime").mkdir(parents=True)
    lock = DesktopRuntimeLock(home_locked, backend_port=19999)
    assert lock.acquire() is True
    try:
        called = False

        def spy_preflight(*a, **kw):
            nonlocal called
            called = True
            return {}

        monkeypatch.setenv("DEEPTUTOR_HOME", str(home_locked))
        monkeypatch.setenv("DEEPTUTOR_INLINE_SQLITE_PREFLIGHT", "1")
        monkeypatch.delenv("DEEPTUTOR_PREFLIGHT_DONE", raising=False)
        monkeypatch.setattr(sp_mod, "run_sqlite_preflight", spy_preflight)
        monkeypatch.setattr(sys, "argv", ["desktop_server.py", "19999"])
        with pytest.raises(RuntimeError, match="already held"):
            desktop_server.main()
        assert called is False
    finally:
        lock.release(clean=True)

    # 2. Clean home -> inline preflight runs BEFORE runtime_lock.acquire()
    home_clean = tmp_path / "home_clean"
    (home_clean / "data" / "user" / ".runtime").mkdir(parents=True)
    clean_file = home_clean / "data" / "user" / ".runtime" / "clean-shutdown.json"
    clean_file.write_text('{"clean": true}\n', encoding="utf-8")

    observed: dict[str, object] = {}

    def spy_clean_preflight(h: Path, user_root=None):
        observed["locked_during_preflight"] = is_desktop_runtime_locked(h)
        observed["clean_during_preflight"] = json.loads(clean_file.read_text(encoding="utf-8"))["clean"]
        return run_preflight(h, user_root=user_root)

    def spy_serve(host: str, port: int, reload: bool):
        observed["locked_during_serve"] = is_desktop_runtime_locked(home_clean)

    monkeypatch.setenv("DEEPTUTOR_HOME", str(home_clean))
    monkeypatch.setattr(sp_mod, "run_sqlite_preflight", spy_clean_preflight)
    monkeypatch.setattr(rs_mod, "main", spy_serve)
    monkeypatch.setattr(sys, "argv", ["desktop_server.py", "19998"])
    desktop_server.main()
    assert observed == {
        "locked_during_preflight": False,
        "clean_during_preflight": True,
        "locked_during_serve": True,
    }


def test_asset_path_resolver_blocks_traversal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "models"))
    for kwargs in (
        {"install_dir_rel": "../escape"},
        {"install_dir_rel": r"..\..\escape"},
        {"relpath": "../secret.txt"},
        {"relpath": r"C:\Windows\win.ini"},
        {"forge_relpath": "../forge_escape"},
    ):
        with pytest.raises(ValueError):
            asset_path_resolver.resolve_asset_path("p", **kwargs)


@pytest.mark.asyncio
async def test_concurrent_supervisor_start_4b_and_8b_vl_serializes_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Concurrent LocalLlamaSupervisor.start() calls must serialize cleanly without deadlocking or corrupting state."""
    cache_root = tmp_path / "models"
    for sub, fname in (
        ("llm/lucern-tutor-4b-v2", "lucern-tutor-4b-v2-imatrix-Q4_K_M.gguf"),
        ("vlm/lucern-vl-8b-v1", "lucern-vl-v1-Q4_K_M.gguf"),
        ("vlm/lucern-vl-8b-v1", "lucern-vl-v1-mmproj-f16.gguf"),
        (
            "engines/llama-server-win-x64-vulkan",
            "llama-server.exe" if os.name == "nt" else "llama-server",
        ),
    ):
        p = cache_root / sub / fname
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"X" * 1024)

    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(cache_root))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    guard = get_resource_guard()
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=32 * GB,
            avail_phys_bytes=24 * GB,
            avail_commit_bytes=28 * GB,
            macos_vm_pressure=None,
            python_rss_bytes=200 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    sup = lls.LocalLlamaSupervisor(health_timeout_s=2.0, poll_interval_s=0.01)

    class FakeProc:
        def __init__(self, pid: int) -> None:
            self.pid = pid
            self.returncode = None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

    pid_counter = 2000

    def fake_spawn(argv, api_key):
        nonlocal pid_counter
        pid_counter += 1
        return FakeProc(pid_counter), None

    async def fake_health(port: int, api_key: str, proc) -> None:
        await asyncio.sleep(0.03)
        if proc.poll() is not None:
            raise lls.LlamaLaunchError("process_exited_early", "exited")

    monkeypatch.setattr(sup, "_spawn_process", fake_spawn)
    monkeypatch.setattr(sup, "_wait_for_health", fake_health)

    results = await asyncio.wait_for(
        asyncio.gather(
            sup.start("lucern-tutor-4b-v2-q4km"),
            sup.start("lucern-vl-8b-v1-q4km"),
        ),
        timeout=5.0,
    )
    assert len(results) == 2
    st = sup.status()
    assert st["status"] == "ready"
    assert st["pack_id"] == "lucern-vl-8b-v1-q4km"
    assert heavy_engine_mutex.get_heavy_engine_mutex().current_owner() == "lucern-vl-8b-v1-q4km"
    await sup.stop(reason="test_done")


def test_provider_runtime_consumes_supervisor_llama_api_key_without_leaking_to_external_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Managed lucern-local-llamacpp profile gets in-memory LLAMA_API_KEY + active port; external loopback port does not."""
    sup = lls.get_local_llama_supervisor()
    with sup._lock:
        sup._state = "ready"
        sup._port = 41234
        sup._api_key = "ephemeral-llama-secret-token"
        sup._pack_id = "lucern-tutor-4b-v2-q4km"
        sup._model_alias = "lucern-tutor-4b-v2"

    monkeypatch.setattr(provider_runtime, "_with_personal_llm_profiles", lambda c: c)
    monkeypatch.setattr(provider_runtime, "_register_catalog_capabilities", lambda c: None)

    managed_catalog = {
        "schema_version": 1,
        "services": {
            "llm": {
                "active": {"profile_id": "lucern-local-llamacpp", "model_id": "local-4b"},
                "profiles": [
                    {
                        "id": "lucern-local-llamacpp",
                        "name": "Lucern Local (llama.cpp)",
                        "binding": "llama_cpp",
                        "provider": "llama_cpp",
                        "base_url": "http://127.0.0.1:19999/v1",
                        "api_key": "",
                        "models": [{"id": "local-4b", "name": "lucern-tutor-4b-v2", "model": "lucern-tutor-4b-v2"}],
                    }
                ],
            }
        },
    }
    resolved_managed = provider_runtime.resolve_llm_runtime_config(managed_catalog)
    assert resolved_managed.api_key == "ephemeral-llama-secret-token"
    assert resolved_managed.base_url == "http://127.0.0.1:41234/v1"

    external_catalog = {
        "schema_version": 1,
        "services": {
            "llm": {
                "active": {"profile_id": "user-llama-custom", "model_id": "m1"},
                "profiles": [
                    {
                        "id": "user-llama-custom",
                        "name": "External llama.cpp",
                        "binding": "llama_cpp",
                        "provider": "llama_cpp",
                        "base_url": "http://127.0.0.1:8080/v1",
                        "api_key": "",
                        "models": [{"id": "m1", "name": "qwen3-8b", "model": "qwen3-8b"}],
                    }
                ],
            }
        },
    }
    resolved_external = provider_runtime.resolve_llm_runtime_config(external_catalog)
    assert resolved_external.api_key == "sk-no-key-required"
    assert resolved_external.base_url == "http://127.0.0.1:8080/v1"


@pytest.mark.parametrize(
    ("validator", "url", "allowed"),
    [
        (local_packs._validate_entry_url, "https://modelscope.cn/m.gguf", True),
        (local_packs._validate_entry_url, "https://modelscope.cn:443/m.gguf", True),
        (local_packs._validate_entry_url, "https://modelscope.cn:8443/m.gguf", False),
        (local_packs._validate_entry_url, "https://modelscope.cn:80/m.gguf", False),
        (local_packs._validate_redirect_cdn_url, "https://oss-cn-hangzhou.aliyuncs.com:443/m.gguf", True),
        (local_packs._validate_redirect_cdn_url, "https://oss-cn-hangzhou.aliyuncs.com:8443/m.gguf", False),
        (local_packs._validate_redirect_cdn_url, "https://oss-cn-hangzhou.aliyuncs.com:8080/m.gguf", False),
    ],
)
def test_validate_pack_url_rejects_non_443_ports(
    validator, url: str, allowed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(local_packs, "validate_destination", lambda u: None)
    if allowed:
        assert validator(url) == url
    else:
        with pytest.raises(DestinationRejected):
            validator(url)


@pytest.mark.parametrize("bad_sha", ["", "<PENDING_SHA256>", "deadbeef", "z" * 64])
def test_verify_local_voice_pack_rejects_placeholder_sha256_even_when_file_present(
    bad_sha: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"dummy-payload"
    spec = {
        "schema_version": 2,
        "asset_domain": "local_llm",
        "pack_id": "bad-sha-verify",
        "display_name": {"zh": "t", "en": "t"},
        "engine": "llama_cpp",
        "license_spdx": "Apache-2.0",
        "gpl_free_verified": True,
        "revision": "1" * 40,
        "mirrors": [],
        "total_bytes": len(payload),
        "files": [
            {
                "relative_path": "model.gguf",
                "size_bytes": len(payload),
                "sha256": bad_sha,
            }
        ],
        "install_dir_rel": "model_cache/llm/bad-sha-verify",
    }
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {"bad-sha-verify": spec})

    pdir = local_packs.pack_install_dir("bad-sha-verify")
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "model.gguf").write_bytes(payload)

    ok, err = local_packs.verify_local_voice_pack("bad-sha-verify")
    assert ok is False
    assert err == "missing_or_invalid_sha256:model.gguf"
    assert local_packs.get_pack_status_v2("bad-sha-verify")["runtime_state"]["status"] == "corrupted"
