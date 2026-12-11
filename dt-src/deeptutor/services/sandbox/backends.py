"""
Sandbox backends: one class per isolation mechanism.

* :class:`RunnerSidecarBackend` — submits the command to a separate runner
  container over HTTP (SYSTEM isolation). The deployment answer for Docker:
  the main app stays least-privileged and never executes untrusted shell.
* :class:`BwrapBackend` — wraps the command in ``bwrap`` mount namespaces on
  Linux bare-metal (SYSTEM isolation).
* :class:`RestrictedSubprocessBackend` — a plain subprocess with cleaned env
  and path-confined cwd (APPLICATION isolation). Degraded fallback for local
  dev (e.g. macOS); admin-opt-in only because it does not OS-isolate.

Every backend is constructed from :class:`SandboxSettings` and reports the
isolation level it actually provides via :attr:`level`.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
import locale
import os
from pathlib import Path
import shutil
import signal
import sys

import httpx

from deeptutor.services.sandbox.runner.process_io import capture_limited as _capture_limited
from deeptutor.services.sandbox.spec import (
    ExecRequest,
    ExecResult,
    IsolationLevel,
)
from deeptutor.utils.subprocess_env import build_sanitized_env, include_turn_packages


class SandboxBackend:
    """Abstract execution backend."""

    level: IsolationLevel = IsolationLevel.OFF

    async def exec(self, request: ExecRequest) -> ExecResult:
        raise NotImplementedError

    async def health(self) -> tuple[bool, str]:
        """Return ``(available, detail)`` — whether the backend can run now."""
        return True, ""


def _active_python_prefix(*, inherit: bool) -> tuple[Path | None, bool]:
    """Return DeepTutor's Python prefix, including a base Conda environment.

    ``sys.prefix != sys.base_prefix`` detects venv/uv environments but is false
    for Conda.  In that case the interpreter still lives below ``sys.prefix``
    and its ``bin``/``Scripts`` directory must lead PATH; otherwise a model can
    run system ``python3`` with a different ``pip`` and install incompatible
    binary wheels.  The boolean reports whether a separate base-Python runtime
    may also need mounting (the uv/venv case).
    """
    if not inherit:
        return None, False
    prefix = Path(sys.prefix).resolve()
    uses_external_runtime = sys.prefix != sys.base_prefix
    if not uses_external_runtime:
        executable = Path(sys.executable).resolve()
        try:
            executable.relative_to(prefix)
        except ValueError:
            return None, False
    bin_dir = prefix / ("Scripts" if sys.platform == "win32" else "bin")
    return (prefix, uses_external_runtime) if bin_dir.is_dir() else (None, False)


class RunnerSidecarBackend(SandboxBackend):
    """Delegate execution to the runner sidecar over HTTP."""

    level = IsolationLevel.SYSTEM

    def __init__(self, base_url: str, *, connect_timeout_s: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._connect_timeout_s = connect_timeout_s

    async def exec(self, request: ExecRequest) -> ExecResult:
        token = os.environ.get("DEEPTUTOR_SANDBOX_RUNNER_TOKEN", "").strip()
        if not token:
            return ExecResult(error="Sandbox runner token is not configured")
        payload = {
            # Both spellings travel. A runner that understands ``argv`` prefers
            # it and runs without a shell; an older image ignores the unknown
            # field and executes the equivalent shell string. That keeps a
            # rolling deploy correct in either order, with no version handshake.
            "command": request.command,
            "argv": list(request.argv),
            "stdin": request.stdin,
            "workdir": request.workdir,
            "env": request.env,
            "mounts": [
                {
                    "host_path": m.host_path,
                    "sandbox_path": m.sandbox_path,
                    "read_only": m.read_only,
                }
                for m in request.mounts
            ],
            "limits": {
                "timeout_s": request.limits.timeout_s,
                "memory_mb": request.limits.memory_mb,
                "cpu_seconds": request.limits.cpu_seconds,
                "max_output_chars": request.limits.max_output_chars,
            },
        }
        # Allow the HTTP call to outlast the command's own timeout a little so
        # the runner can report a clean timeout result instead of us aborting.
        http_timeout = httpx.Timeout(
            request.limits.timeout_s + 15,
            connect=self._connect_timeout_s,
        )
        try:
            async with httpx.AsyncClient(timeout=http_timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/exec",
                    json=payload,
                    headers={"Authorization": f"Bearer {token}"},
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            return ExecResult(error=f"runner unavailable: {type(exc).__name__}: {exc}")
        return ExecResult(
            stdout=str(data.get("stdout", "")),
            stderr=str(data.get("stderr", "")),
            exit_code=int(data.get("exit_code", 0)),
            timed_out=bool(data.get("timed_out", False)),
            error=str(data.get("error", "")),
        )

    async def health(self) -> tuple[bool, str]:
        if not os.environ.get("DEEPTUTOR_SANDBOX_RUNNER_TOKEN", "").strip():
            return False, "Sandbox runner token is not configured"
        try:
            async with httpx.AsyncClient(timeout=self._connect_timeout_s) as client:
                resp = await client.get(f"{self._base_url}/health")
                resp.raise_for_status()
            return True, "runner reachable"
        except httpx.HTTPError as exc:
            return False, f"runner unreachable: {type(exc).__name__}"


class BwrapBackend(SandboxBackend):
    """Bubblewrap mount-namespace isolation (Linux only)."""

    level = IsolationLevel.SYSTEM

    _RO_SYSTEM_DIRS = ("/usr", "/usr/local", "/bin", "/lib", "/lib64", "/sbin")
    _DEFAULT_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

    def __init__(
        self,
        bwrap_path: str = "bwrap",
        *,
        venv_path: str | Path | None = None,
        inherit_virtualenv: bool = True,
    ) -> None:
        self._bwrap = bwrap_path
        detected_prefix, uses_external_runtime = _active_python_prefix(inherit=inherit_virtualenv)
        if venv_path is not None:
            candidate = Path(venv_path).resolve()
            uses_external_runtime = False
        elif detected_prefix is not None:
            candidate = detected_prefix
        else:
            candidate = None
        self._venv_path = candidate if candidate is not None and candidate.is_dir() else None
        self._python_runtime_mounts = (
            self._detect_python_runtime_mounts()
            if self._venv_path and uses_external_runtime
            else ()
        )

    @classmethod
    def _detect_python_runtime_mounts(cls) -> tuple[tuple[Path, Path], ...]:
        """Return narrowly scoped base-Python mounts needed by managed venvs."""
        candidates: list[tuple[Path, Path]] = []
        for prefix in {sys.base_prefix, sys.base_exec_prefix}:
            path = Path(prefix)
            candidates.append((path.resolve(), path.absolute()))

        base_executable = Path(getattr(sys, "_base_executable", sys.executable))
        runtime_root = base_executable.parent.parent
        candidates.append((runtime_root.resolve(), runtime_root.absolute()))

        system_roots = tuple(Path(path).resolve() for path in cls._RO_SYSTEM_DIRS)
        home = Path.home().resolve()
        mounts: list[tuple[Path, Path]] = []
        for source, destination in candidates:
            if not source.is_dir() or source == Path("/") or source == home:
                continue
            if len(source.parts) < 3:
                continue
            if any(destination == root or root in destination.parents for root in system_roots):
                continue
            binding = (source, destination)
            if binding not in mounts:
                mounts.append(binding)
        return tuple(mounts)

    def _build_argv(self, request: ExecRequest) -> list[str]:
        argv = [
            self._bwrap,
            "--die-with-parent",
            "--unshare-all",
            "--clearenv",
            "--new-session",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",  # nosec B108 — path inside the bwrap mount namespace, not the host
        ]
        for system_dir in self._RO_SYSTEM_DIRS:
            if Path(system_dir).exists():
                argv += ["--ro-bind", system_dir, system_dir]
        for config_file in ("/etc/ld.so.cache", "/etc/localtime"):
            if Path(config_file).is_file():
                argv += ["--ro-bind", config_file, config_file]
        for mount in request.mounts:
            flag = "--ro-bind" if mount.read_only else "--bind"
            argv += [flag, mount.host_path, mount.sandbox_path]
        # uv-managed venvs can link their interpreter to a versioned runtime
        # outside /usr. Mount only those concrete runtime roots, never their
        # shared manager/home parent. Both the resolved and alias destinations
        # may be needed because venv shebangs preserve the alias path.
        for source, destination in self._python_runtime_mounts:
            argv += ["--ro-bind", str(source), str(destination)]
        # Mount only the environment itself, never its workspace or home-dir
        # parent. Keeping the original absolute path preserves venv shebangs
        # and direct sys.executable argv while the later mount order ensures a
        # writable request mount cannot make the environment writable.
        if self._venv_path is not None and self._venv_path.is_dir():
            venv = str(self._venv_path)
            argv += ["--ro-bind", venv, venv]
        if request.workdir:
            argv += ["--chdir", request.workdir]
        # These paths are inside the Linux mount namespace, even when planning the command elsewhere.
        env = build_sanitized_env({}, sandbox=True, overrides=request.env)
        include_turn_packages(env, request.workdir)
        env["PATH"] = ":".join(
            part
            for part in request.env.get("PATH", self._DEFAULT_PATH).split(":")
            if part.startswith("/")
        )
        if self._venv_path is not None and self._venv_path.is_dir():
            venv = str(self._venv_path)
            venv_bin = str(self._venv_path / "bin")
            base_path = env.get("PATH") or os.environ.get("PATH") or self._DEFAULT_PATH
            path_entries = [part for part in base_path.split(os.pathsep) if part != venv_bin]
            env["PATH"] = os.pathsep.join([venv_bin, *path_entries])
            # The mounted environment is authoritative. A model-supplied env
            # must not redirect Python tooling to an unmounted host path.
            env["VIRTUAL_ENV"] = venv
        for key, value in env.items():
            argv += ["--setenv", key, value]
        if request.argv:
            # No shell in between: bwrap execs the vector directly.
            argv += ["--", *request.argv]
        else:
            argv += ["/bin/sh", "-c", request.command]
        return argv

    async def exec(self, request: ExecRequest) -> ExecResult:
        from .runner.server import _build_preexec_fn

        argv = self._build_argv(request)
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE if request.stdin else asyncio.subprocess.DEVNULL,
                env=build_sanitized_env(),
                preexec_fn=_build_preexec_fn(request.limits.memory_mb, request.limits.cpu_seconds),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=sys.platform != "win32",
            )
        except FileNotFoundError:
            return ExecResult(error="bwrap not found on host")
        return await _communicate(
            process,
            request.limits.timeout_s,
            request.limits.max_output_chars,
            stdin=request.stdin,
        )

    async def health(self) -> tuple[bool, str]:
        if shutil.which(self._bwrap) is None:
            return False, "bwrap not installed"
        # bwrap needs unprivileged user namespaces; a default-seccomp Docker
        # container blocks them, so confirm a trivial sandbox actually runs.
        # A non-zero exit with empty ``error`` still means the sandbox cannot
        # run (Ubuntu 24.04 loopback RTM_NEWADDR denial is the usual case).
        probe = ExecRequest(command="true")
        result = await self.exec(probe)
        if result.error or result.exit_code != 0 or result.timed_out:
            detail = (
                result.error
                or (result.stderr.strip() if result.stderr else "")
                or f"bwrap probe exited with code {result.exit_code}"
            )
            return False, detail
        return True, "bwrap functional"


class RestrictedSubprocessBackend(SandboxBackend):
    """Plain subprocess with a scrubbed env and confined cwd (no OS isolation)."""

    level = IsolationLevel.APPLICATION

    def __init__(self, *, venv_path: str | Path | None = None, inherit_virtualenv: bool = False):
        # These old constructor options remain accepted for embedded callers. The
        # application's environment never becomes part of a learner command.
        self._excluded_venv = Path(venv_path).resolve() if venv_path else None

    def _build_env(self, request_env: dict[str, str]) -> dict[str, str]:
        env = build_sanitized_env(sandbox=True, overrides=request_env)
        if self._excluded_venv and env.get("PATH"):
            env["PATH"] = os.pathsep.join(
                entry
                for entry in env["PATH"].split(os.pathsep)
                if not Path(entry).resolve().is_relative_to(self._excluded_venv)
            )
        return env

    @staticmethod
    def _powershell_executable() -> str:
        """Return the PowerShell executable available on PATH.

        Prefer ``pwsh`` (PowerShell 7+) when present: it defaults to UTF-8 and
        is the version still receiving updates. The commands we generate are
        written for Windows PowerShell 5.1 syntax, which 7 also accepts, so
        either host works.
        """
        return (
            shutil.which("pwsh")
            or shutil.which("powershell.exe")
            or shutil.which("powershell")
            or "powershell.exe"
        )

    @staticmethod
    def _powershell_command(command: str) -> str:
        # PowerShell 5 defaults to the active console code page.  Force UTF-8
        # before running model-authored commands so Chinese output survives the
        # byte-oriented asyncio pipe consistently.
        return (
            "$OutputEncoding = [Console]::OutputEncoding = "
            "[System.Text.UTF8Encoding]::new($false); " + command
        )

    async def exec(self, request: ExecRequest) -> ExecResult:
        env = self._build_env(request.env)
        include_turn_packages(env, request.workdir)
        windows = sys.platform == "win32"
        job = None
        process = None
        try:
            if request.argv:
                argv = list(request.argv)
                if os.path.dirname(argv[0]) and not Path(argv[0]).is_absolute():
                    argv[0] = str((Path(request.workdir or os.getcwd()) / argv[0]).resolve())
                if not Path(argv[0]).is_absolute():
                    executable = shutil.which(argv[0], path=env.get("PATH", os.defpath))
                    if not executable:
                        return ExecResult(
                            error=f"Executable not available on the sandbox PATH: {argv[0]}"
                        )
                    argv[0] = executable
                if sys.prefix != sys.base_prefix and Path(argv[0]).resolve().is_relative_to(
                    Path(sys.prefix).resolve()
                ):
                    return ExecResult(
                        error="The host application interpreter is unavailable to sandbox commands"
                    )
            elif windows:
                argv = [
                    self._powershell_executable(),
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    self._powershell_command(request.command),
                ]
            else:
                argv = ["/bin/sh", "-c", request.command]
            flags = 0
            if windows:
                from .win_job import CREATE_SUSPENDED, WindowsJob

                job = WindowsJob(
                    memory_mb=request.limits.memory_mb, cpu_seconds=request.limits.cpu_seconds
                )
                flags = CREATE_SUSPENDED
            # Recover a suspended process even if cancellation occurs during its creation.
            spawn = asyncio.create_task(
                asyncio.create_subprocess_exec(
                    *argv,
                    stdin=asyncio.subprocess.PIPE if request.stdin else asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=request.workdir or None,
                    env=env,
                    start_new_session=not windows,
                    creationflags=flags,
                )
            )
            try:
                process = await asyncio.shield(spawn)
            except asyncio.CancelledError:
                process = await spawn
                raise
            if job:
                job.attach_and_resume(process.pid)
            return await _communicate(
                process,
                request.limits.timeout_s,
                request.limits.max_output_chars,
                stdin=request.stdin,
                job=job,
            )
        except (ValueError, OSError) as exc:
            return ExecResult(error=f"{type(exc).__name__}: {exc}")
        finally:
            if job:
                job.close()
            if process and process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()


async def _terminate_process_tree(process: asyncio.subprocess.Process) -> None:
    # A leader can exit while its descendants keep stdout/stderr open.
    # Its POSIX group must still be terminated on timeout or cancellation.
    if sys.platform != "win32":
        killed_group = False
        try:
            os.killpg(process.pid, signal.SIGKILL)
            killed_group = True
        except (ProcessLookupError, PermissionError):
            pass
        if not killed_group and process.returncode is None:
            process.kill()
        return

    if process.returncode is not None:
        return

    # ``Process.kill`` only terminates powershell.exe; taskkill's /T flag also
    # tears down python/compiler children started by it.
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/PID",
            str(process.pid),
            "/T",
            "/F",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(killer.wait(), timeout=5.0)
    except OSError:
        # Extremely unusual (PATH corruption / stripped-down host), but still
        # return a timeout result instead of masking it.
        process.kill()


async def _communicate(
    process: asyncio.subprocess.Process,
    timeout_s: int,
    max_output_chars: int,
    *,
    stdin: str = "",
    job=None,
) -> ExecResult:
    async def write_stdin():
        if process.stdin is None:
            return
        try:
            process.stdin.write(stdin.encode("utf-8"))
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()

    input_task = asyncio.create_task(write_stdin())
    stdout_task = asyncio.create_task(_capture_limited(process.stdout, max_output_chars))
    stderr_task = asyncio.create_task(_capture_limited(process.stderr, max_output_chars))
    wait_task = asyncio.create_task(process.wait())
    try:
        _, stdout, stderr, _ = await asyncio.wait_for(
            asyncio.gather(wait_task, stdout_task, stderr_task, input_task),
            timeout=timeout_s,
        )
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
        for task in (wait_task, stdout_task, stderr_task, input_task):
            task.cancel()
        await asyncio.gather(
            wait_task, stdout_task, stderr_task, input_task, return_exceptions=True
        )
        if job is not None:
            job.terminate()
        else:
            await _terminate_process_tree(process)
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(process.wait(), timeout=5.0)
        if isinstance(exc, asyncio.CancelledError):
            raise
        return ExecResult(timed_out=True, exit_code=124)
    return ExecResult(
        stdout=_decode_process_output(stdout),
        stderr=_decode_process_output(stderr),
        exit_code=process.returncode if process.returncode is not None else 0,
    )


def _decode_process_output(data: bytes | None) -> str:
    """Decode native-process output without turning Windows errors into mojibake."""
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if sys.platform == "win32":
        for encoding in (locale.getpreferredencoding(False), "mbcs"):
            try:
                return data.decode(encoding)
            except (LookupError, UnicodeDecodeError):
                continue
    return data.decode("utf-8", errors="replace")


__all__ = [
    "BwrapBackend",
    "RestrictedSubprocessBackend",
    "RunnerSidecarBackend",
    "SandboxBackend",
]
