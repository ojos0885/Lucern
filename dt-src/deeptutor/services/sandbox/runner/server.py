"""Sandbox runner sidecar HTTP server (standard-library only).

This process runs *inside* the dedicated ``sandbox-runner`` container and is the
only place where untrusted shell commands are actually executed. The main app
never runs them itself; it submits work here over HTTP
(:class:`deeptutor.services.sandbox.backends.RunnerSidecarBackend`).

Design constraints:
  * No third-party deps (no FastAPI/Flask): the runner image must stay tiny and
    free of heavy frameworks. We use :mod:`http.server` directly.
  * Defence in depth: the container already drops privileges (non-root
    ``runner`` user, ``cap_drop: ALL``, ``no-new-privileges``, read-only rootfs
    — see ``Dockerfile.runner`` / ``docker-compose.yml``). On top of that we
    apply per-command resource limits via :func:`resource.setrlimit`.

Wire contract (must match ``RunnerSidecarBackend``):

  ``GET  /health`` -> 200, any body, means alive.
  ``POST /exec``   -> request/response JSON described by the dataclasses in
                      :mod:`deeptutor.services.sandbox.spec`. Request::

      {
        "command": "str",                 # shell string; used when argv is absent
        "argv": ["str", ...],             # optional; when present, run WITHOUT a shell
        "workdir": "str | null",          # path inside the container
        "env": {"K": "V"},
        "mounts": [{"host_path": "...",     # informational only (see below)
                    "sandbox_path": "...",
                    "read_only": true}],
        "limits": {"timeout_s": 30, "memory_mb": 512,
                   "cpu_seconds": 30, "max_output_chars": 10000}
      }

  Response::

      {"stdout": "...", "stderr": "...", "exit_code": 0,
       "timed_out": false, "error": ""}

  ``error`` is non-empty *only* when the runner itself failed (bad JSON,
  spawn error, ...), never merely because the command exited non-zero.

Argv note:
  The app sends ``command`` and ``argv`` together and they describe the same
  execution (``command == shlex.join(argv)``). ``argv`` wins here, so a caller
  that assembles arguments from model output runs with no shell in the path and
  shell metacharacters cannot matter. A runner image predating this field simply
  ignores it and runs the shell string, which is why both are sent — during a
  rolling deploy either image may be the one serving the request.

Mounts note:
  This server does **not** perform any mounting. Compose maps the selected
  content workspace to ``/workspace`` in both services, read-only here except
  for the nested ``/workspace/outputs`` bind. We only validate the request's
  ``mounts`` shape; ``workdir`` must also remain below the configured writable
  root (``DEEPTUTOR_RUNNER_ALLOWED_WORKDIRS``).
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import sys
import tempfile
import traceback
from typing import Any

if __package__:
    from deeptutor.utils.subprocess_env import build_sanitized_env, include_turn_packages

    from .process_io import capture_limited
else:  # The standalone sidecar ships these standard-library helpers beside server.py.
    from process_io import capture_limited
    from subprocess_env import build_sanitized_env, include_turn_packages

try:
    import resource
except ImportError:  # pragma: no cover - non-POSIX platforms (e.g. Windows)
    resource = None  # type: ignore[assignment]

# Port to listen on inside the container; overridable for local testing.
DEFAULT_PORT = 8900

# Hard cap on the request body we are willing to read, to avoid a hostile or
# buggy caller exhausting memory before we even parse the command.
_MAX_REQUEST_BYTES = 4 * 1024 * 1024

# Fallback ceilings used when the caller omits a limit (mirrors
# ResourceLimits defaults in spec.py).
_DEFAULT_TIMEOUT_S = 30
_DEFAULT_MEMORY_MB = 512
_DEFAULT_CPU_SECONDS = 30
_DEFAULT_MAX_OUTPUT_CHARS = 10_000

# Generous file-descriptor ceiling: high enough for normal tooling (git, build
# steps), low enough to bound a runaway fd leak.
_RLIMIT_NOFILE = 4096

# POSIX-only: setrlimit / preexec_fn are not available on Windows. The runner
# always ships in a Linux container, but guard so the module stays importable
# (e.g. for syntax checks / unit tests) on any platform.
_POSIX = os.name == "posix"


def _truncate_head_tail(text: str, max_chars: int) -> str:
    """Cap *text* to *max_chars*, keeping the head and tail (eliding the middle).

    Matches the head+tail style used by ``ExecResult.render`` so the most
    useful context (start of output and final error lines) survives.
    """
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    half = max_chars // 2
    dropped = len(text) - max_chars
    return text[:half] + f"\n\n... ({dropped:,} chars truncated) ...\n\n" + text[-half:]


def _build_preexec_fn(memory_mb: int, cpu_seconds: int):
    """Return a ``preexec_fn`` that applies rlimits in the forked child (POSIX).

    The closure runs after ``fork`` and before ``exec`` in the child process,
    so the limits apply to the command and everything it spawns. Returns
    ``None`` on non-POSIX platforms (no rlimit support there).

    Notes on portability:
      * ``RLIMIT_AS`` (address space) is the most portable memory cap but it
        bounds *virtual* memory, not RSS. Some runtimes (notably the JVM, and
        occasionally glibc/threaded allocators) reserve large virtual ranges
        and may fail under a tight ``RLIMIT_AS`` even with low real usage. The
        compose ``mem_limit`` (cgroup-enforced RSS) is the authoritative
        backstop; this rlimit is a cheap secondary guard.
      * ``RLIMIT_CPU`` counts CPU seconds, not wall-clock; wall-clock is
        enforced separately via ``subprocess`` ``timeout``.
    """
    if not _POSIX:
        return None

    def _apply():
        for kind, ceiling in (
            (resource.RLIMIT_AS, memory_mb * 1024 * 1024),
            (resource.RLIMIT_CPU, cpu_seconds),
            (resource.RLIMIT_NOFILE, _RLIMIT_NOFILE),
        ):
            _, hard = resource.getrlimit(kind)
            limit = min(ceiling, hard) if hard != resource.RLIM_INFINITY else ceiling
            resource.setrlimit(kind, (limit, limit))

    return _apply


# Workdirs must stay inside the workspace's writable outputs tree (defence in
# depth: the app only sends turn-output paths; anything else means a bug or a
# forged request). Colon-separated, overridable per deployment.
_ALLOWED_WORKDIR_ROOTS = [
    root
    for root in os.environ.get(
        "DEEPTUTOR_RUNNER_ALLOWED_WORKDIRS",
        "/workspace/outputs",
    ).split(os.pathsep)
    if root
]


def _workdir_violation(workdir: str) -> str:
    """Return a rejection reason, or '' when *workdir* is acceptable."""
    resolved = os.path.realpath(workdir)
    for root in _ALLOWED_WORKDIR_ROOTS:
        root_real = os.path.realpath(root)
        if resolved == root_real or resolved.startswith(root_real + os.sep):
            return ""
    return (
        f"workdir {workdir!r} is outside the shared workspace roots "
        f"({':'.join(_ALLOWED_WORKDIR_ROOTS)}); refusing to execute"
    )


def execute(payload: dict[str, Any]) -> dict[str, Any]:
    """Run one command described by *payload* and return the response dict.

    Never raises for command-level failures (those land in ``exit_code`` /
    ``stderr``); only the runner's own failures populate ``error``.
    """
    command = payload.get("command")
    if not isinstance(command, str) or not command:
        return _error_result("missing or empty 'command'")

    raw_argv = payload.get("argv") or []
    if not isinstance(raw_argv, list):
        return _error_result("'argv' must be a list of strings")
    if any(not isinstance(item, str) for item in raw_argv):
        return _error_result("'argv' must be a list of strings")
    argv: list[str] = list(raw_argv)

    workdir = payload.get("workdir") or None
    if workdir is not None and not isinstance(workdir, str):
        return _error_result("'workdir' must be a string or null")
    if workdir is not None:
        reason = _workdir_violation(workdir)
        if reason:
            return _error_result(reason)

    # Build the child environment. The caller's env fully replaces ours except
    # for PATH, which we always provide so basic tooling resolves even if the
    # caller sends an empty env.
    raw_env = payload.get("env") or {}
    if not isinstance(raw_env, dict):
        return _error_result("'env' must be an object")
    env = build_sanitized_env(
        {"PATH": os.environ.get("PATH", os.defpath)},
        sandbox=True,
        overrides={str(k): str(v) for k, v in raw_env.items()},
    )
    include_turn_packages(env, workdir)
    stdin = payload.get("stdin", "")
    if not isinstance(stdin, str) or len(stdin.encode("utf-8")) > 1024 * 1024:
        return _error_result("stdin must be UTF-8 text of at most 1 MiB")

    # Mounts are informational here — the compose volume layout does the real
    # work (see module docstring). We only validate the shape so a malformed
    # request fails loudly rather than silently.
    mounts = payload.get("mounts") or []
    if not isinstance(mounts, list):
        return _error_result("'mounts' must be a list")

    limits = payload.get("limits") or {}
    if not isinstance(limits, dict):
        return _error_result("'limits' must be an object")
    timeout_s = min(300, _int(limits.get("timeout_s"), _DEFAULT_TIMEOUT_S))
    memory_mb = min(1024, _int(limits.get("memory_mb"), _DEFAULT_MEMORY_MB))
    cpu_seconds = min(120, _int(limits.get("cpu_seconds"), _DEFAULT_CPU_SECONDS))
    max_output = min(128_000, _int(limits.get("max_output_chars"), _DEFAULT_MAX_OUTPUT_CHARS))
    try:
        if not _POSIX:
            return _error_result(
                "The runner service requires POSIX process groups and resource limits"
            )
        if workdir is None:
            if not _ALLOWED_WORKDIR_ROOTS:
                return _error_result("No writable runner directory configured")
            os.makedirs(_ALLOWED_WORKDIR_ROOTS[0], mode=0o700, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=_ALLOWED_WORKDIR_ROOTS[0], prefix="run-") as cwd:
                return asyncio.run(
                    _execute_process(
                        argv,
                        command,
                        cwd,
                        env,
                        stdin,
                        timeout_s,
                        memory_mb,
                        cpu_seconds,
                        max_output,
                    )
                )
        return asyncio.run(
            _execute_process(
                argv, command, workdir, env, stdin, timeout_s, memory_mb, cpu_seconds, max_output
            )
        )
    except (OSError, ValueError, RuntimeError) as exc:
        return _error_result(f"{type(exc).__name__}: {exc}")


async def _execute_process(
    argv, command, workdir, env, stdin, timeout_s, memory_mb, cpu_seconds, max_output
):
    process = await asyncio.create_subprocess_exec(
        *(argv or ["/bin/sh", "-c", command]),
        cwd=workdir,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
        preexec_fn=_build_preexec_fn(memory_mb, cpu_seconds),
    )

    async def feed():
        try:
            process.stdin.write(stdin.encode("utf-8"))
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()

    stdout = asyncio.create_task(capture_limited(process.stdout, max_output))
    stderr = asyncio.create_task(capture_limited(process.stderr, max_output))
    waiter = asyncio.create_task(process.wait())
    writer = asyncio.create_task(feed())
    tasks = (stdout, stderr, waiter, writer)
    timed_out = False
    try:
        _, pending = await asyncio.wait(tasks, timeout=timeout_s)
        timed_out = bool(pending)
    finally:
        # Descendants can retain the output pipes after their parent exits.
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await asyncio.gather(*tasks)
    return {
        "stdout": stdout.result().decode("utf-8", errors="replace"),
        "stderr": stderr.result().decode("utf-8", errors="replace"),
        "exit_code": 124 if timed_out else process.returncode,
        "timed_out": timed_out,
        "error": "",
    }


def _int(value: Any, default: int) -> int:
    """Best-effort int coercion with a fallback (never raises)."""
    try:
        result = int(value)
    except (TypeError, ValueError):
        return default
    return result if result > 0 else default


def _error_result(message: str) -> dict[str, Any]:
    """Build a response where only the runner-level ``error`` field is set."""
    return {
        "stdout": "",
        "stderr": "",
        "exit_code": 0,
        "timed_out": False,
        "error": message,
    }


class _Handler(BaseHTTPRequestHandler):
    """Minimal request router for ``GET /health`` and ``POST /exec``."""

    # Quiet the default per-request stderr logging; keep it terse and on stdout
    # so container logs stay readable.
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        sys.stdout.write("runner: " + (format % args) + "\n")

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        if self.path.rstrip("/") == "/health" or self.path == "/":
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self._send_json(404, _error_result("not found"))

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        if self.path.rstrip("/") != "/exec":
            self._send_json(404, _error_result("not found"))
            return
        token = os.environ.get("DEEPTUTOR_SANDBOX_RUNNER_TOKEN", "").strip()
        authorization = self.headers.get("Authorization", "")
        if not token or not hmac.compare_digest(
            authorization.encode(), ("Bearer " + token).encode()
        ):
            self._send_json(401, _error_result("Runner authentication required"))
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, _error_result("invalid Content-Length"))
            return
        if length < 0 or length > _MAX_REQUEST_BYTES:
            self._send_json(413, _error_result("request body too large"))
            return
        try:
            raw = self.rfile.read(length) if length > 0 else b""
            payload = json.loads(raw.decode("utf-8")) if raw else {}
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
        except (ValueError, UnicodeDecodeError) as exc:
            self._send_json(400, _error_result(f"invalid JSON: {exc}"))
            return

        try:
            result = execute(payload)
        except Exception as exc:  # noqa: BLE001 - last-resort guard
            # Any unexpected runner crash becomes a clean error response rather
            # than a dropped connection, so the client degrades gracefully.
            traceback.print_exc()
            result = _error_result(f"runner crashed: {type(exc).__name__}: {exc}")
        self._send_json(200, result)


def main() -> None:
    """Start the authenticated sidecar on loopback unless the deployment explicitly opts in."""
    if not os.environ.get("DEEPTUTOR_SANDBOX_RUNNER_TOKEN", "").strip():
        raise SystemExit("DEEPTUTOR_SANDBOX_RUNNER_TOKEN is required")
    if not _POSIX:
        raise SystemExit("The runner service requires POSIX process groups and resource limits")
    host = os.environ.get("DEEPTUTOR_SANDBOX_RUNNER_HOST", "127.0.0.1")
    try:
        port = int(os.environ.get("RUNNER_PORT", "") or DEFAULT_PORT)
    except ValueError:
        port = DEFAULT_PORT
    server = ThreadingHTTPServer((host, port), _Handler)
    sys.stdout.write(f"runner: listening on {host}:{port}\n")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
