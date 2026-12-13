"""Supervised single-file ``llama-server`` lifecycle manager for local Lucern models.

Guarantees zero-zombie process containment (Windows Job Object with
``CREATE_SUSPENDED`` + ``KILL_ON_CLOSE``; POSIX session + ``PR_SET_PDEATHSIG``),
loopback-only binding with ephemeral ``LLAMA_API_KEY`` env injection (never in
``argv``), pre-launch ``ResourceGuard`` RAM/commit admission control,
``LocalHeavyEngineMutex`` arbitration (``4B <-> 8B-VL <-> SenseVoice``),
``local_packs`` unload-hook integration, and adaptive idle/power timers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Literal
from weakref import WeakKeyDictionary

import httpx

from deeptutor.runtime.heavy_engine_mutex import EngineLease, get_heavy_engine_mutex
from deeptutor.runtime.power_lifecycle import (
    register_power_suspend_hook,
    unregister_power_suspend_hook,
)
from deeptutor.runtime.resource_guard import (
    GB,
    MB,
    HostMemorySample,
    get_resource_guard,
)
from deeptutor.utils.secrets_vault import LIVE_SECRETS
from deeptutor.utils.subprocess_env import build_sanitized_env

logger = logging.getLogger(__name__)

SupervisorState = Literal["stopped", "starting", "ready", "swapping", "stopping", "error"]

FOREGROUND_IDLE_TIMEOUT_S = 600.0
TRAY_IDLE_TIMEOUT_S = 120.0
TRAY_BATTERY_IDLE_TIMEOUT_S = 90.0
PRESSURE_IDLE_TIMEOUT_S = 60.0
DEFAULT_ACTIVE_CTX = 8192
CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_PACKS_JSON_PATH = Path(__file__).resolve().parents[1] / "voice" / "local_packs.json"


class LlamaLaunchError(RuntimeError):
    """Structured error raised when ``llama-server`` cannot be admitted or started."""

    def __init__(self, error_code: str, message: str = "") -> None:
        self.error_code = str(error_code or "launch_failed")
        super().__init__(message or self.error_code)


@dataclass(frozen=True)
class _ResolvedLaunchPaths:
    pack_id: str
    spec: dict[str, Any]
    model_alias: str
    model_path: Path
    mmproj_path: Path | None
    server_exe: Path
    engine_pack_id: str | None
    is_vlm: bool
    active_ctx: int
    est_ram_bytes: int


def _find_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _load_pack_catalog_map() -> dict[str, dict[str, Any]]:
    try:
        from deeptutor.services.assets import pack_manager

        getter = getattr(pack_manager, "list_packs_v2", None)
        if callable(getter):
            packs = getter()
            if packs:
                return {
                    str(p["pack_id"]): p
                    for p in packs
                    if isinstance(p, dict) and p.get("pack_id")
                }
    except Exception:
        pass
    try:
        from deeptutor.services.voice import local_packs

        raw_catalog = getattr(local_packs, "_load_pack_catalog", None)
        if callable(raw_catalog):
            cat = raw_catalog()
            if isinstance(cat, dict) and cat:
                return dict(cat)
    except Exception:
        pass
    try:
        raw = json.loads(_PACKS_JSON_PATH.read_text(encoding="utf-8"))
        return {
            str(item["pack_id"]): item
            for item in (raw.get("packs") or [])
            if isinstance(item, dict) and item.get("pack_id")
        }
    except Exception:
        return {}


def _resolve_pack_file(spec: dict[str, Any], relpath: str) -> Path | None:
    from deeptutor.services.asset_path_resolver import resolve_asset_path

    pack_id = str(spec.get("pack_id") or "")
    try:
        from deeptutor.services.voice.local_packs import pack_install_dir

        candidate = (pack_install_dir(pack_id) / relpath).resolve()
        if candidate.is_file():
            return candidate
    except Exception:
        pass

    forge_rel = str(spec.get("forge_relpath") or "").strip() or None
    forge_base_rel = None if (forge_rel and forge_rel.lower().endswith(".json")) else forge_rel
    res = resolve_asset_path(
        pack_id,
        forge_relpath=forge_base_rel,
        install_dir_rel=spec.get("install_dir_rel"),
        relpath=relpath,
    )
    if res.get("resolved") and res.get("path"):
        candidate = Path(res["path"])
        if candidate.is_file():
            return candidate
    return None


def _resolve_server_executable(
    spec: dict[str, Any],
    catalog: dict[str, dict[str, Any]],
) -> tuple[Path | None, str | None]:
    env_bin = os.environ.get("LUCERN_LLAMA_SERVER_BIN", "").strip()
    if env_bin:
        candidate = Path(env_bin).expanduser()
        if candidate.is_file():
            return candidate, "env_override"

    req_ids: list[str] = []
    for pid in spec.get("requires_packs") or []:
        clean = str(pid or "").strip()
        if clean and clean not in req_ids:
            req_ids.append(clean)
    # Include fallback engine packs declared on required engine entries
    for pid in list(req_ids):
        eng_spec = catalog.get(pid)
        if eng_spec:
            fb = str(eng_spec.get("fallback_pack_id") or "").strip()
            if fb and fb not in req_ids:
                req_ids.append(fb)
    if not req_ids:
        default_ids = (
            ("llama-server-win-x64-vulkan-b54xx", "llama-server-win-x64-cpu-avx2-b54xx")
            if os.name == "nt"
            else ("llama-server",)
        )
        req_ids.extend(default_ids)

    default_entry = "llama-server.exe" if os.name == "nt" else "llama-server"
    for engine_id in req_ids:
        eng_spec = catalog.get(engine_id)
        if not eng_spec:
            continue
        entry_rel = str(eng_spec.get("entrypoint_rel") or default_entry)
        found = _resolve_pack_file(eng_spec, entry_rel)
        if found is not None:
            return found, engine_id

    on_path = shutil.which("llama-server.exe" if os.name == "nt" else "llama-server")
    if on_path:
        return Path(on_path), None
    return None, None


def _estimate_working_set_bytes(spec: dict[str, Any], model_path: Path, mmproj_path: Path | None, active_ctx: int) -> int:
    model_bytes = int(spec.get("total_bytes") or 0)
    if model_bytes <= 0:
        try:
            model_bytes = model_path.stat().st_size + (mmproj_path.stat().st_size if mmproj_path else 0)
        except OSError:
            model_bytes = 2500 * MB
    # Base model weights + KV cache / compute buffer headroom (~25% + 512 MiB, scaled slightly with ctx)
    ctx_scale = max(1.0, float(active_ctx) / 8192.0)
    overhead = int(max(512 * MB, model_bytes * 0.20) * ctx_scale)
    return model_bytes + overhead


def _linux_set_pdeathsig() -> None:
    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6")
        # PR_SET_PDEATHSIG = 1
        libc.prctl(1, signal.SIGTERM)
    except Exception:
        pass


def _process_rss_mb(pid: int | None) -> float | None:
    if not pid:
        return None
    try:
        import psutil

        return round(psutil.Process(pid).memory_info().rss / (1024 * 1024), 1)
    except Exception:
        return None


def _register_pack_unload_hooks(callback: Callable[[str], Any]) -> None:
    hook_fn = None
    try:
        from deeptutor.services.assets import pack_manager

        hook_fn = getattr(pack_manager, "register_pack_unload_hook", None)
    except Exception:
        hook_fn = None
    if not callable(hook_fn):
        try:
            from deeptutor.services.voice import local_packs

            hook_fn = getattr(local_packs, "register_pack_unload_hook", None)
        except Exception:
            hook_fn = None
    if callable(hook_fn):
        for domain in ("local_engine", "local_llm", "local_vlm"):
            try:
                hook_fn(domain, callback)
            except Exception:
                logger.debug("Failed registering pack unload hook for %s", domain, exc_info=True)


def _unregister_pack_unload_hooks(callback: Callable[[str], Any]) -> None:
    hook_fn = None
    try:
        from deeptutor.services.assets import pack_manager

        hook_fn = getattr(pack_manager, "unregister_pack_unload_hook", None)
    except Exception:
        hook_fn = None
    if not callable(hook_fn):
        try:
            from deeptutor.services.voice import local_packs

            hook_fn = getattr(local_packs, "unregister_pack_unload_hook", None)
        except Exception:
            hook_fn = None
    if callable(hook_fn):
        for domain in ("local_engine", "local_llm", "local_vlm"):
            with suppress(Exception):
                hook_fn(domain, callback)


class LocalLlamaSupervisor:
    """Supervises one bounded loopback ``llama-server`` process at a time."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] | None = None,
        health_timeout_s: float = 30.0,
        poll_interval_s: float = 0.15,
    ) -> None:
        self._clock = clock or time.monotonic
        self._health_timeout_s = float(health_timeout_s)
        self._poll_interval_s = float(poll_interval_s)
        self._lock = threading.RLock()

        self._state: SupervisorState = "stopped"
        self._pack_id: str | None = None
        self._engine_pack_id: str | None = None
        self._model_alias: str | None = None
        self._is_vlm: bool = False
        self._port: int | None = None
        self._active_ctx: int = DEFAULT_ACTIVE_CTX
        self._error_code: str | None = None
        self._error_detail: str | None = None

        self._proc: subprocess.Popen[bytes] | None = None
        self._win_job: Any = None
        self._api_key: str | None = None

        self._last_activity: float = self._clock()
        self._power_state: Literal["foreground", "tray_background", "suspend"] = "foreground"
        self._on_battery: bool = False
        self._guard_level: str = "NORMAL"
        self._in_flight_turns: int = 0
        self._unload_after_turn: bool = False
        self._watchdog_task: asyncio.Task[None] | None = None
        self._lifecycle_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            WeakKeyDictionary()
        )
        self._start_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()
        self._generation = 0
        self._engine_lease: EngineLease | None = None
        self._hooks_registered = False
        self._ensure_hooks_registered()

    def _get_lifecycle_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        with self._lock:
            lock = self._lifecycle_locks.get(loop)
            if lock is None:
                lock = asyncio.Lock()
                self._lifecycle_locks[loop] = lock
            return lock

    def _ensure_hooks_registered(self) -> None:
        with self._lock:
            if self._hooks_registered:
                return
            self._hooks_registered = True
        _register_pack_unload_hooks(self._on_pack_uninstall)
        with suppress(Exception):
            get_resource_guard().add_transition_callback(self._on_guard_transition_sync)
        with suppress(Exception):
            register_power_suspend_hook(self._on_power_suspend_sync)

    def close_hooks(self) -> None:
        _unregister_pack_unload_hooks(self._on_pack_uninstall)
        with suppress(Exception):
            unregister_power_suspend_hook(self._on_power_suspend_sync)

    @property
    def state(self) -> SupervisorState:
        with self._lock:
            return self._state

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._state in {"starting", "ready", "swapping", "stopping"} or (
                self._proc is not None and self._proc.poll() is None
            )

    def get_active_api_key(self) -> str | None:
        with self._lock:
            return self._api_key if self._state == "ready" else None

    def get_active_base_url(self) -> str | None:
        with self._lock:
            if self._state == "ready" and self._port:
                return f"http://127.0.0.1:{self._port}/v1"
            return None

    def effective_idle_timeout_s(self) -> float:
        with self._lock:
            if self._power_state == "suspend" or self._guard_level == "CRITICAL":
                return 0.0
            if self._power_state == "tray_background":
                base = TRAY_BATTERY_IDLE_TIMEOUT_S if self._on_battery else TRAY_IDLE_TIMEOUT_S
            else:
                base = FOREGROUND_IDLE_TIMEOUT_S
            if self._guard_level == "PRESSURE":
                return min(base, PRESSURE_IDLE_TIMEOUT_S)
            return base

    def touch_activity(self) -> None:
        with self._lock:
            self._last_activity = self._clock()

    def begin_turn(self) -> None:
        with self._lock:
            self._in_flight_turns += 1
            self._last_activity = self._clock()

    def end_turn(self) -> bool:
        """Mark one inference turn complete; returns True if a deferred CRITICAL unload was triggered."""
        should_unload = False
        with self._lock:
            self._in_flight_turns = max(0, self._in_flight_turns - 1)
            self._last_activity = self._clock()
            if self._in_flight_turns == 0 and (
                self._unload_after_turn or self._guard_level == "CRITICAL"
            ):
                self._unload_after_turn = False
                should_unload = self._state in {"ready", "starting"}
        if should_unload:
            self._schedule_async_stop("resource_guard_critical")
        return should_unload

    @asynccontextmanager
    async def turn_scope(self):
        self.begin_turn()
        try:
            yield
        finally:
            self.end_turn()

    def status(self) -> dict[str, Any]:
        with self._lock:
            pid = self._proc.pid if self._proc is not None and self._proc.poll() is None else None
            # Detect unexpected child exit
            if self._state == "ready" and self._proc is not None and self._proc.poll() is not None:
                code = self._proc.returncode
                self._state = "error"
                self._error_code = "process_exited_unexpectedly"
                self._error_detail = f"llama-server exited with code {code}"
                self._cleanup_process_sync()
            timeout_s = self.effective_idle_timeout_s()
            remaining_s: float | None = None
            if self._state == "ready":
                elapsed = max(0.0, self._clock() - self._last_activity)
                remaining_s = round(max(0.0, timeout_s - elapsed), 1)
            return {
                "status": self._state,
                "pack_id": self._pack_id,
                "model_alias": self._model_alias,
                "is_vlm": self._is_vlm,
                "port": self._port,
                "base_url": f"http://127.0.0.1:{self._port}/v1"
                if self._port and self._state in {"starting", "ready"}
                else None,
                "active_ctx": self._active_ctx if self._pack_id else None,
                "pid": pid,
                "rss_mb": _process_rss_mb(pid),
                "error_code": self._error_code,
                "error_detail": self._error_detail,
                "power_state": self._power_state,
                "on_battery": self._on_battery,
                "guard_level": self._guard_level,
                "idle_timeout_s": timeout_s,
                "seconds_until_idle_unload": remaining_s,
                "in_flight_turns": self._in_flight_turns,
            }

    def _resolve_launch_paths(self, pack_id: str, ctx_override: int | None = None) -> _ResolvedLaunchPaths:
        catalog = _load_pack_catalog_map()
        spec = catalog.get(pack_id)
        if not spec:
            raise LlamaLaunchError("unknown_pack", f"Unknown local model pack: {pack_id!r}")
        domain = str(spec.get("asset_domain") or "")
        if domain not in {"local_llm", "local_vlm"}:
            raise LlamaLaunchError(
                "unsupported_pack_domain",
                f"Pack {pack_id!r} has domain {domain!r}, expected local_llm or local_vlm.",
            )

        files = spec.get("files") or []
        model_path: Path | None = None
        mmproj_path: Path | None = None
        for entry in files:
            rel = str(entry.get("relative_path") or "")
            if not rel:
                continue
            found = _resolve_pack_file(spec, rel)
            if found is None:
                raise LlamaLaunchError(
                    "pack_not_installed",
                    f"Required pack file {rel!r} for {pack_id!r} is missing.",
                )
            if "mmproj" in rel.lower():
                mmproj_path = found
            elif found.suffix.lower() == ".gguf" and model_path is None:
                model_path = found

        if model_path is None:
            raise LlamaLaunchError("pack_not_installed", f"No GGUF model found for {pack_id!r}.")

        server_exe, engine_pack_id = _resolve_server_executable(spec, catalog)
        if server_exe is None:
            raise LlamaLaunchError(
                "engine_not_installed",
                "Built-in llama-server executable is not installed.",
            )

        is_vlm = domain == "local_vlm" or spec.get("engine") == "llama_cpp_vl"
        if is_vlm and mmproj_path is None:
            raise LlamaLaunchError(
                "pack_incomplete",
                f"VLM pack {pack_id!r} requires mmproj GGUF file.",
            )

        active_ctx = int(ctx_override or spec.get("default_ctx") or DEFAULT_ACTIVE_CTX)
        model_alias = str(spec.get("model_alias") or pack_id)
        est_ram = _estimate_working_set_bytes(spec, model_path, mmproj_path, active_ctx)
        return _ResolvedLaunchPaths(
            pack_id=pack_id,
            spec=spec,
            model_alias=model_alias,
            model_path=model_path,
            mmproj_path=mmproj_path,
            server_exe=server_exe,
            engine_pack_id=engine_pack_id,
            is_vlm=is_vlm,
            active_ctx=active_ctx,
            est_ram_bytes=est_ram,
        )

    def _check_memory_admission(self, est_working_set_bytes: int) -> None:
        guard = get_resource_guard()
        sample: HostMemorySample | None = guard.last_sample
        if sample is None:
            guard.evaluate()
            sample = guard.last_sample
        if sample is None:
            return

        total = sample.total_phys_bytes or (16 * GB)
        low_ram_machine = total < 12 * GB
        crit_phys = (900 * MB) if low_ram_machine else max(int(1.2 * GB), int(0.08 * total))
        min_phys_after = crit_phys + (512 * MB)

        if (
            sample.avail_phys_bytes is not None
            and (sample.avail_phys_bytes - est_working_set_bytes) < min_phys_after
        ):
            raise LlamaLaunchError(
                "insufficient_free_ram_close_apps",
                "Not enough free physical memory to launch local model; close other applications and retry.",
            )

        if (
            sample.avail_commit_bytes is not None
            and (sample.avail_commit_bytes - est_working_set_bytes) < int(1.5 * GB)
        ):
            raise LlamaLaunchError(
                "insufficient_free_ram_close_apps",
                "Not enough free virtual/commit memory to launch local model; close other applications and retry.",
            )

    def _build_launch_argv(self, paths: _ResolvedLaunchPaths, port: int) -> list[str]:
        argv = [
            str(paths.server_exe),
            "-m",
            str(paths.model_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-webui",
            "--alias",
            paths.model_alias,
            "-c",
            str(paths.active_ctx),
            "-np",
            "1",
        ]
        if paths.mmproj_path is not None:
            argv.extend(["--mmproj", str(paths.mmproj_path)])

        skip_flags = {"--host", "--port", "--no-webui", "--alias", "-c", "--ctx-size", "-np", "--api-key"}
        rec_args = paths.spec.get("recommended_args") or []
        idx = 0
        while idx < len(rec_args):
            tok = str(rec_args[idx])
            flag_name = tok.split("=", 1)[0]
            if tok in skip_flags or flag_name in skip_flags:
                if "=" not in tok and tok != "--no-webui" and idx + 1 < len(rec_args):
                    next_tok = str(rec_args[idx + 1])
                    if not next_tok.startswith("-"):
                        idx += 2
                        continue
                idx += 1
                continue
            argv.append(tok)
            idx += 1
        return argv

    def _spawn_process(self, argv: list[str], api_key: str) -> tuple[subprocess.Popen[bytes], Any]:
        proc_env = build_sanitized_env()
        proc_env["LLAMA_API_KEY"] = api_key

        if os.name == "nt":
            from deeptutor.services.sandbox.win_job import WindowsJob

            job = WindowsJob.desktop_lifetime()
            proc: subprocess.Popen[bytes] | None = None
            try:
                proc = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=proc_env,
                    creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW,
                )
                job.attach_and_resume(proc.pid)
                return proc, job
            except Exception:
                if proc is not None:
                    with suppress(Exception):
                        proc.kill()
                    with suppress(Exception):
                        proc.wait(timeout=1)
                with suppress(Exception):
                    job.close()
                raise

        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=proc_env,
            start_new_session=True,
            preexec_fn=_linux_set_pdeathsig if sys.platform.startswith("linux") else None,
        )
        return proc, None

    async def _wait_for_health(self, port: int, api_key: str, proc: subprocess.Popen[bytes]) -> None:
        deadline = self._clock() + self._health_timeout_s
        headers = {"Authorization": f"Bearer {api_key}"}
        async with httpx.AsyncClient(trust_env=False, timeout=1.5) as client:
            while self._clock() < deadline:
                exit_code = proc.poll()
                if exit_code is not None:
                    raise LlamaLaunchError(
                        "process_exited_early",
                        f"llama-server exited prematurely with code {exit_code}.",
                    )
                for path in ("/health", "/v1/models"):
                    try:
                        resp = await client.get(f"http://127.0.0.1:{port}{path}", headers=headers)
                        if resp.status_code == 200:
                            return
                    except httpx.HTTPError:
                        pass
                await asyncio.sleep(self._poll_interval_s)
        raise LlamaLaunchError("health_timeout", "llama-server did not become ready before timeout.")

    def _cleanup_process_sync(self, *, timeout_s: float = 1.5) -> None:
        with self._lock:
            proc = self._proc
            job = self._win_job
            self._proc = None
            self._win_job = None
            self._api_key = None
            self._port = None

        if proc is not None and proc.poll() is None:
            with suppress(Exception):
                proc.terminate()
            deadline = time.monotonic() + max(0.2, min(timeout_s, 1.2))
            while proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            if proc.poll() is None:
                if job is not None:
                    with suppress(Exception):
                        job.terminate()
                with suppress(Exception):
                    proc.kill()
                with suppress(Exception):
                    proc.wait(timeout=0.3)

        if job is not None:
            with suppress(Exception):
                job.close()

    def _ensure_watchdog_running(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        with self._lock:
            if self._watchdog_task is not None and not self._watchdog_task.done():
                return
            self._watchdog_task = loop.create_task(
                self._watchdog_loop(), name="lucern-local-llama-watchdog"
            )

    async def _watchdog_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(5.0)
                with self._lock:
                    if self._state != "ready":
                        break
                await self.check_idle_now()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("LocalLlamaSupervisor watchdog error", exc_info=True)

    def _schedule_async_stop(self, reason: str) -> None:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.stop(reason=reason))
        except RuntimeError:
            self._cleanup_process_sync()
            with self._lock:
                self._state = "stopped"
                self._pack_id = None
                self._engine_pack_id = None
                self._model_alias = None

    def _on_guard_transition_sync(self, level: str) -> None:
        normalized = str(level or "NORMAL").upper()
        trigger_stop = False
        with self._lock:
            self._guard_level = normalized
            if normalized == "CRITICAL" and self._state in {"ready", "starting"}:
                if self._in_flight_turns == 0:
                    trigger_stop = True
                else:
                    self._unload_after_turn = True
        if trigger_stop:
            self._schedule_async_stop("resource_guard_critical")

    def _on_power_suspend_sync(self) -> None:
        with self._lock:
            self._power_state = "suspend"
        if self.is_active:
            self._schedule_async_stop("power_suspend")

    async def _on_pack_uninstall(self, pack_id: str) -> None:
        clean_id = str(pack_id or "").strip()
        with self._lock:
            relevant = self._state in {"starting", "ready", "swapping"} and (
                self._pack_id == clean_id
                or self._engine_pack_id == clean_id
                or clean_id.startswith("llama-server")
            )
        if relevant:
            await self.stop(reason=f"pack_uninstall:{clean_id}")

    async def _evict_from_mutex(self, generation: int) -> None:
        async with self._get_lifecycle_lock():
            if generation != self._generation:
                return
            await self._stop_locked(reason="heavy_engine_mutex_evict", _from_mutex_evict=True)

    async def start(
        self,
        pack_id: str = "lucern-tutor-4b-v2-q4km",
        *,
        ctx_override: int | None = None,
    ) -> dict[str, Any]:
        """Admit, acquire mutex, launch ``llama-server``, and wait until healthy."""
        self._ensure_hooks_registered()
        with self._lock:
            start_lock = self._start_locks.setdefault(asyncio.get_running_loop(), asyncio.Lock())
        async with start_lock:
            return await self._start_serialized(pack_id, ctx_override)

    async def _start_serialized(self, pack_id: str, ctx_override: int | None) -> dict[str, Any]:
        async with self._get_lifecycle_lock():
            paths = self._resolve_launch_paths(pack_id, ctx_override=ctx_override)

            # Fast-path if already ready on the same pack
            with self._lock:
                if (
                    self._state == "ready"
                    and self._pack_id == pack_id
                    and self._proc is not None
                    and self._proc.poll() is None
                ):
                    self._last_activity = self._clock()
                    return self.status()

            # Pre-launch memory admission check before evicting anything or spawning
            try:
                self._check_memory_admission(paths.est_ram_bytes)
            except LlamaLaunchError as exc:
                with self._lock:
                    if self._state == "ready" and self._proc is not None and self._proc.poll() is None:
                        raise
                    self._state = "error"
                    self._error_code = exc.error_code
                    self._error_detail = str(exc)
                raise

            with self._lock:
                was_running = self._proc is not None
                self._state = "swapping" if was_running else "starting"
                self._error_code = None
                self._error_detail = None

            if was_running:
                await self._stop_locked(reason=f"swap_to:{pack_id}", _keep_swapping_state=True)

            self._generation += 1
            generation = self._generation
            with self._lock:
                self._pack_id = pack_id
                self._engine_pack_id = paths.engine_pack_id

        mutex = get_heavy_engine_mutex()
        est_ram_mb = max(1, int(paths.est_ram_bytes // (1024 * 1024)))
        lease = None
        ready = False
        failure = None

        async def evict() -> None:
            await self._evict_from_mutex(generation)

        try:
            # The previous owner can be this supervisor. Never wait for its
            # eviction callback while holding the lifecycle lock it needs.
            async with asyncio.timeout(30):
                lease = await mutex.acquire(pack_id, est_ram_mb, evict, active=True)
            async with self._get_lifecycle_lock():
                if generation != self._generation:
                    raise asyncio.CancelledError
                token = secrets.token_urlsafe(32)
                LIVE_SECRETS.register(token)
                port = _find_free_loopback_port()
                argv = self._build_launch_argv(paths, port)
                with self._lock:
                    self._state = "starting"
                    self._model_alias = paths.model_alias
                    self._is_vlm = paths.is_vlm
                    self._port = port
                    self._active_ctx = paths.active_ctx
                    self._api_key = token

                spawn = asyncio.create_task(asyncio.to_thread(self._spawn_process, argv, token))
                try:
                    proc, job = await asyncio.shield(spawn)
                except asyncio.CancelledError:
                    # Popen may still be running in a worker. Take ownership of
                    # its late result before allowing stop or eviction to proceed.
                    while not spawn.done():
                        try:
                            await asyncio.shield(spawn)
                        except asyncio.CancelledError:
                            continue
                        except Exception:
                            break
                    if not spawn.cancelled() and spawn.exception() is None:
                        with self._lock:
                            self._proc, self._win_job = spawn.result()
                    raise
                with self._lock:
                    self._proc, self._win_job = proc, job
                await self._wait_for_health(port, token, proc)
                with self._lock:
                    self._state = "ready"
                    self._last_activity = self._clock()
                    self._unload_after_turn = False
                self._ensure_watchdog_running()
                result = self.status()
                self._engine_lease = lease
                mutex.mark_resident(lease)
                ready = True
                return result
        except Exception as exc:
            failure = exc if isinstance(exc, LlamaLaunchError) else LlamaLaunchError("launch_failed", str(exc))
            if failure is exc:
                raise
            raise failure from exc
        finally:
            if not ready:
                async def cleanup() -> None:
                    try:
                        async with self._get_lifecycle_lock():
                            if generation == self._generation:
                                await self._stop_locked(reason="launch_aborted", _from_mutex_evict=True)
                                if failure is not None:
                                    with self._lock:
                                        self._state = "error"
                                        self._error_code = failure.error_code
                                        self._error_detail = str(failure)
                    finally:
                        if lease is not None:
                            await mutex.release(lease)

                cleanup_task = asyncio.create_task(cleanup())
                try:
                    await asyncio.shield(cleanup_task)
                except asyncio.CancelledError:
                    await asyncio.shield(cleanup_task)
                    raise

    async def stop(
        self,
        *,
        reason: str = "stop",
        timeout_s: float = 1.5,
        _keep_swapping_state: bool = False,
        _from_mutex_evict: bool = False,
    ) -> dict[str, Any]:
        """Stop ``llama-server`` cleanly and release mutex + Job Object within *timeout_s*."""
        async with self._get_lifecycle_lock():
            return await self._stop_locked(
                reason=reason,
                timeout_s=timeout_s,
                _keep_swapping_state=_keep_swapping_state,
                _from_mutex_evict=_from_mutex_evict,
            )

    async def _stop_locked(
        self,
        *,
        reason: str = "stop",
        timeout_s: float = 1.5,
        _keep_swapping_state: bool = False,
        _from_mutex_evict: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            self._generation += 1
            lease, self._engine_lease = self._engine_lease, None
            watchdog = self._watchdog_task
            self._watchdog_task = None
            if not _keep_swapping_state and self._state != "stopped":
                self._state = "stopping"

        if watchdog is not None and not watchdog.done():
            watchdog.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await watchdog

        await asyncio.to_thread(self._cleanup_process_sync, timeout_s=timeout_s)

        if lease is not None and not _from_mutex_evict:
            await get_heavy_engine_mutex().release(lease)

        with self._lock:
            if not _keep_swapping_state:
                self._state = "stopped"
                self._error_code = None
                self._error_detail = None
            self._pack_id = None
            self._engine_pack_id = None
            self._model_alias = None
            self._is_vlm = False
            self._unload_after_turn = False
        logger.debug("LocalLlamaSupervisor stopped (reason=%s)", reason)
        return self.status()

    async def on_power_event(self, state: str, *, on_battery: bool | None = None) -> float:
        normalized = str(state or "").strip().lower()
        with self._lock:
            if on_battery is not None:
                self._on_battery = bool(on_battery)
            if normalized == "tray_background":
                self._power_state = "tray_background"
            elif normalized == "foreground":
                self._power_state = "foreground"
            elif normalized == "suspend":
                self._power_state = "suspend"
            elif normalized == "resume":
                if self._power_state == "suspend":
                    self._power_state = "foreground"
        if normalized == "suspend" and self.is_active:
            await self.stop(reason="power_suspend")
        return self.effective_idle_timeout_s()

    async def check_idle_now(self, *, now: float | None = None) -> bool:
        with self._lock:
            if self._state != "ready" or self._in_flight_turns > 0:
                return False
            timeout_s = self.effective_idle_timeout_s()
            ts = self._clock() if now is None else float(now)
            elapsed = ts - self._last_activity
        if elapsed >= timeout_s:
            await self.stop(reason="idle_timeout")
            return True
        return False


_SUPERVISOR: LocalLlamaSupervisor | None = None
_SUPERVISOR_LOCK = threading.Lock()


def get_local_llama_supervisor() -> LocalLlamaSupervisor:
    """Return the process-wide :class:`LocalLlamaSupervisor` singleton."""
    global _SUPERVISOR
    with _SUPERVISOR_LOCK:
        if _SUPERVISOR is None:
            _SUPERVISOR = LocalLlamaSupervisor()
        return _SUPERVISOR


def is_supervisor_active() -> bool:
    """Return True only if the singleton was created and is currently active."""
    with _SUPERVISOR_LOCK:
        if _SUPERVISOR is None:
            return False
        return _SUPERVISOR.is_active


async def notify_supervisor_power_event(state: str, *, on_battery: bool | None = None) -> float | None:
    """Notify an instantiated supervisor of power transitions without eagerly creating one."""
    with _SUPERVISOR_LOCK:
        sup = _SUPERVISOR
    if sup is None:
        return None
    return await sup.on_power_event(state, on_battery=on_battery)


async def stop_local_llama_supervisor(timeout_s: float = 1.5) -> None:
    """Bounded (< 2s) stop helper for FastAPI lifespan shutdown."""
    with _SUPERVISOR_LOCK:
        sup = _SUPERVISOR
    if sup is None:
        return
    await sup.stop(reason="app_shutdown", timeout_s=timeout_s)


def reset_local_llama_supervisor() -> None:
    """Reset the singleton synchronously (for isolated unit tests)."""
    global _SUPERVISOR
    with _SUPERVISOR_LOCK:
        sup = _SUPERVISOR
        _SUPERVISOR = None
    if sup is not None:
        sup._cleanup_process_sync(timeout_s=0.5)
        sup.close_hooks()


__all__ = [
    "FOREGROUND_IDLE_TIMEOUT_S",
    "LlamaLaunchError",
    "LocalLlamaSupervisor",
    "PRESSURE_IDLE_TIMEOUT_S",
    "TRAY_BATTERY_IDLE_TIMEOUT_S",
    "TRAY_IDLE_TIMEOUT_S",
    "get_local_llama_supervisor",
    "is_supervisor_active",
    "notify_supervisor_power_event",
    "reset_local_llama_supervisor",
    "stop_local_llama_supervisor",
]
