"""The single sandboxed execution tool exposed to DeepTutor agents."""

from __future__ import annotations

from dataclasses import replace
import math
from pathlib import Path
import re
import time
from typing import Any
import uuid

from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolResult
from deeptutor.services.i18n import t
from deeptutor.tools.prompting import load_prompt_hints

# Imported lazily inside methods to avoid the tools -> services -> runtime ->
# registry -> tools cycle during built-in tool discovery.

_DENY_PATTERNS: tuple[str, ...] = (
    r"\brm\s+-[rf]{1,2}\b",
    r"\bdel\s+/[fq]\b",
    r"\brmdir\s+/s\b",
    r"(?:^|[;&|]\s*)format\b",
    r"\b(mkfs|diskpart)\b",
    r"\bdd\s+if=",
    r">\s*/dev/sd",
    r"\b(shutdown|reboot|poweroff)\b",
    r":\(\)\s*\{.*\};\s*:",
    r"(?:^|[;&|]\s*)(useradd|usermod|passwd|chpasswd|crontab)\b",
)

_DEFAULT_TIMEOUT = 30
_MAX_TIMEOUT = 300


class ExecTool(BaseTool):
    """Run source code or a shell script through one sandbox contract."""

    requires_untrusted_confirmation = True

    _LANGUAGES: dict[str, str] = {
        "python": "main.py",
        "c": "main.c",
        "cpp": "main.cpp",
    }
    _LANGUAGE_ALIASES: dict[str, str] = {
        "py": "python",
        "python3": "python",
        "c++": "cpp",
        "cxx": "cpp",
        "cc": "c",
        "sh": "shell",
    }

    def get_prompt_hints(self, language: str = "en"):
        return load_prompt_hints(self.name, language=language)

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="exec",
            description=(
                "Run complete source code or an explicit shell script inside "
                "the turn's isolated workspace. Put source or shell text in "
                "`code`; `language` defaults to python and also accepts c, cpp, "
                "or shell. Python/C/C++ source is written to a file before it is "
                "run, so never embed it in python -c or a heredoc. Generated "
                "files saved with relative paths are returned automatically."
            ),
            raw_parameters={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": (
                            "Complete source code, or a shell script when language=shell."
                        ),
                    },
                    "language": {
                        "type": "string",
                        "enum": ["python", "c", "cpp", "shell"],
                        "default": "python",
                        "description": "Execution language. Omit for Python.",
                    },
                    "stdin": {
                        "type": "string",
                        "description": "Optional stdin for Python/C/C++ source.",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": (
                            f"Timeout in seconds (default {_DEFAULT_TIMEOUT}, max {_MAX_TIMEOUT})."
                        ),
                    },
                },
                "required": ["code"],
                "additionalProperties": False,
            },
        )

    @classmethod
    def _resolve_language(cls, raw: Any) -> str:
        language = str(raw or "python").strip().lower()
        language = cls._LANGUAGE_ALIASES.get(language, language)
        if language not in {*cls._LANGUAGES, "shell"}:
            raise ValueError(
                f"Unsupported exec language {language!r}; supported: python, c, cpp, shell."
            )
        return language

    @staticmethod
    def _limits(raw_timeout: Any):
        from deeptutor.services.sandbox import ResourceLimits

        try:
            timeout = int(raw_timeout or _DEFAULT_TIMEOUT)
        except (TypeError, ValueError):
            timeout = _DEFAULT_TIMEOUT
        return ResourceLimits(timeout_s=max(1, min(timeout, _MAX_TIMEOUT)))

    async def execute(self, **kwargs: Any) -> ToolResult:
        code = str(kwargs.get("code") or "").strip()
        if not code:
            raise ValueError("exec requires non-empty 'code'.")

        language = self._resolve_language(kwargs.get("language"))
        if language == "shell":
            return await self._execute_shell(code=code, kwargs=kwargs)
        return await self._execute_source(code=code, language=language, kwargs=kwargs)

    async def _execute_shell(self, *, code: str, kwargs: dict[str, Any]) -> ToolResult:
        if await self._is_pure_math_only_mode(kwargs):
            return ToolResult(
                content=(
                    "Error: Shell execution is disabled because no external sandbox is active. "
                    "Only read-only pure-math Python verification (SymPy/math) is allowed."
                ),
                success=False,
            )

        for pattern in _DENY_PATTERNS:
            if re.search(pattern, code.lower()):
                return ToolResult(content=t("sandbox.command_blocked"), success=False)

        from deeptutor.services.sandbox import ExecRequest, get_sandbox_service
        from deeptutor.services.sandbox.artifacts import snapshot_public_artifact_files

        limits = self._limits(kwargs.get("timeout"))
        workdir = str(kwargs.get("_sandbox_workdir") or "")
        artifact_snapshot = snapshot_public_artifact_files(workdir) if workdir else {}
        request = ExecRequest(
            command=code,
            workdir=workdir,
            mounts=tuple(kwargs.get("_sandbox_mounts") or ()),
            env=dict(kwargs.get("_sandbox_env") or {}),
            limits=limits,
        )
        result = await get_sandbox_service().run(
            request,
            user_id=str(kwargs.get("_sandbox_user_id") or "anonymous"),
        )
        return self._render_result(
            result=result,
            limits=limits,
            artifact_dir=workdir,
            artifact_snapshot=artifact_snapshot,
            kwargs=kwargs,
            metadata={"language": "shell"},
        )

    async def _execute_source(
        self,
        *,
        code: str,
        language: str,
        kwargs: dict[str, Any],
    ) -> ToolResult:
        from deeptutor.core.pure_math_sandbox import (
            MAX_PURE_MATH_AUTO_TIMEOUT_S,
            inspect_pure_math_python,
            run_pure_math_python_async,
        )
        from deeptutor.services.sandbox import ExecRequest, ExecResult, Mount, get_sandbox_service
        from deeptutor.services.sandbox.artifacts import snapshot_public_artifact_files

        limits = self._limits(kwargs.get("timeout"))
        student_input = str(kwargs.get("stdin") or "")
        pure_math_only = await self._is_pure_math_only_mode(kwargs)

        if pure_math_only and language != "python":
            return ToolResult(
                content=(
                    f"Error: Language {language!r} is disabled because no external sandbox is "
                    "active. Only read-only pure-math Python verification (SymPy/math) is allowed."
                ),
                success=False,
            )

        # Verified pure-math fast-path (auto-approved on tainted turns OR when
        # external sandbox is IsolationLevel.OFF): runs strictly inside the
        # built-in zero-secret pure-math sandbox with zero dependency on host
        # PATH, shell, or external Docker/bwrap backends.
        if language == "python" and (
            kwargs.get("_pure_math_verified") is True or pure_math_only
        ):
            if not self._account_allows_exec():
                return ToolResult(content=f"Error: {t('sandbox.disabled_for_account')}", success=False)
            check = inspect_pure_math_python(code)
            if not check.is_pure_math:
                prefix = (
                    "Only read-only pure-math Python verification is allowed when external "
                    "sandbox is off"
                    if pure_math_only
                    else "Pure-math verification rejected code"
                )
                return ToolResult(
                    content=f"Error: {prefix}: {check.reason}",
                    success=False,
                )
            outcome = await run_pure_math_python_async(
                code,
                timeout_s=min(float(limits.timeout_s), MAX_PURE_MATH_AUTO_TIMEOUT_S),
                max_output_chars=limits.max_output_chars,
                stdin=student_input,
            )
            result = ExecResult(
                stdout=outcome.stdout,
                stderr=outcome.stderr,
                exit_code=outcome.exit_code,
                timed_out=outcome.timed_out,
                error=outcome.error,
            )
            return self._render_result(
                result=result,
                limits=limits,
                artifact_dir="",
                artifact_snapshot={},
                kwargs=kwargs,
                metadata={
                    "language": "python",
                    "code": code,
                    "command": outcome.mode,
                    "execution_mode": outcome.mode,
                    "auto_approved_pure_math": True,
                },
            )

        workdir = str(
            kwargs.get("_sandbox_code_workdir") or kwargs.get("_sandbox_workdir") or ""
        ).strip()
        mounts = tuple(kwargs.get("_sandbox_mounts") or ())
        if not workdir:
            from deeptutor.services.path_service import get_path_service

            workdir = str(get_path_service().get_exec_workspace_dir())
            mounts = (Mount(host_path=workdir, sandbox_path=workdir, read_only=False),)

        stable_dir = Path(workdir)
        stable_dir.mkdir(parents=True, exist_ok=True)
        artifact_snapshot = snapshot_public_artifact_files(stable_dir)
        source_name = self._LANGUAGES[language]
        source_root_raw = str(kwargs.get("_sandbox_source_dir") or "").strip()
        if source_root_raw:
            source_root = Path(source_root_raw).expanduser().resolve()
            call_dir = source_root / f"{language}_{uuid.uuid4().hex[:12]}"
            command_dir = str(call_dir)
        else:
            call_relative = (
                Path(".deeptutor") / "exec_calls" / (f"{language}_{uuid.uuid4().hex[:12]}")
            )
            call_dir = stable_dir / call_relative
            command_dir = call_relative.as_posix()
        call_dir.mkdir(parents=True, exist_ok=True)
        (call_dir / source_name).write_text(code, encoding="utf-8")

        service = get_sandbox_service()
        windows = service.uses_windows_commands()
        source = f"{command_dir}/{source_name}"
        options = dict(
            workdir=str(stable_dir),
            mounts=mounts,
            env=dict(kwargs.get("_sandbox_env") or {}),
            limits=limits,
        )
        user_id = str(kwargs.get("_sandbox_user_id") or "anonymous")
        execution_mode = "sandbox"
        if language == "python":
            request = ExecRequest.of_argv(
                ["python" if windows else "python3", source], stdin=student_input, **options
            )
            result = await service.run(request, user_id=user_id)
            # Cross-environment fallback: if host python / external sandbox is
            # unavailable OR lacks bundled math libraries (sympy/numpy/scipy/mpmath),
            # run verified read-only pure-math code directly in the built-in sandbox.
            if (
                self._should_fallback_to_builtin_pure_math(result)
                and self._account_allows_exec()
                and inspect_pure_math_python(code).is_pure_math
            ):
                outcome = await run_pure_math_python_async(
                    code,
                    timeout_s=min(float(limits.timeout_s), MAX_PURE_MATH_AUTO_TIMEOUT_S),
                    max_output_chars=limits.max_output_chars,
                    stdin=student_input,
                )
                result = ExecResult(
                    stdout=outcome.stdout,
                    stderr=outcome.stderr,
                    exit_code=outcome.exit_code,
                    timed_out=outcome.timed_out,
                    error=outcome.error,
                )
                execution_mode = outcome.mode
        else:
            program = f"{command_dir}/prog" + (".exe" if windows else "")
            compiler = (
                ["gcc" if windows else "cc"]
                if language == "c"
                else ["g++" if windows else "c++", "-std=c++17"]
            )
            deadline = time.monotonic() + limits.timeout_s
            request = ExecRequest.of_argv([*compiler, source, "-O2", "-o", program], **options)
            result = await service.run(request, user_id=user_id)
            if result.ok and result.exit_code == 0:
                remaining = math.floor(deadline - time.monotonic())
                if remaining <= 0:
                    result = ExecResult(exit_code=124, timed_out=True)
                else:
                    options["limits"] = replace(limits, timeout_s=remaining)
                    request = ExecRequest.of_argv([program], stdin=student_input, **options)
                    result = await service.run(request, user_id=user_id)
        command = request.command

        from deeptutor.services.workspace.execution import logical_workspace_path

        return self._render_result(
            result=result,
            limits=limits,
            artifact_dir=str(stable_dir),
            artifact_snapshot=artifact_snapshot,
            kwargs=kwargs,
            metadata={
                "language": language,
                "code": code,
                "command": command,
                "execution_mode": execution_mode,
                "run_dir": logical_workspace_path(
                    stable_dir, str(kwargs.get("_workspace_root") or "")
                ),
            },
        )

    @staticmethod
    async def _is_pure_math_only_mode(kwargs: dict[str, Any]) -> bool:
        if kwargs.get("_pure_math_only") is True:
            return True
        try:
            from deeptutor.services.sandbox import IsolationLevel, get_sandbox_service

            service = get_sandbox_service()
            level_fn = getattr(service, "isolation_level", None)
            if not callable(level_fn):
                return False
            return (await level_fn()) is IsolationLevel.OFF
        except Exception:
            return False

    @staticmethod
    def _account_allows_exec() -> bool:
        try:
            from deeptutor.core.request_context import get_lan_companion_device
            from deeptutor.multi_user.tool_access import exec_override

            return get_lan_companion_device() is None and exec_override() is not False
        except Exception:
            return False

    @staticmethod
    def _should_fallback_to_builtin_pure_math(result: Any) -> bool:
        err = str(getattr(result, "error", "") or "")
        stderr = str(getattr(result, "stderr", "") or "")
        if err:
            err_l = err.lower()
            env_markers = (
                "executable not available on the sandbox path",
                "host application interpreter is unavailable",
                "bwrap not found",
                "runner unavailable",
                "no sandbox",
                "filenotfounderror",
            )
            if any(marker in err_l for marker in env_markers) or err == t("sandbox.no_backend"):
                return True
        if getattr(result, "exit_code", 0) != 0 and "ModuleNotFoundError" in stderr:
            if re.search(r"No module named ['\"](sympy|mpmath|numpy|scipy)(?:\.[^'\"]*)?['\"]", stderr):
                return True
        return False

    @staticmethod
    def _render_result(
        *,
        result: Any,
        limits: Any,
        artifact_dir: str,
        kwargs: dict[str, Any],
        artifact_snapshot: dict[str, tuple[int, int, int]] | None = None,
        ignored_files: set[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ToolResult:
        from deeptutor.services.sandbox.artifacts import (
            collect_public_artifact_batch,
            render_artifacts_for_tool,
        )
        from deeptutor.services.workspace.execution import logicalize_workspace_text

        workspace_id = str(kwargs.get("_workspace_id") or "")
        batch = (
            collect_public_artifact_batch(
                artifact_dir,
                workspace_id=workspace_id,
                changed_since=artifact_snapshot,
            )
            if artifact_dir
            else None
        )
        artifacts = list(batch.artifacts) if batch is not None else []
        ignored = ignored_files or set()
        artifacts = [artifact for artifact in artifacts if artifact.filename not in ignored]
        artifact_rows = [artifact.to_dict() for artifact in artifacts]

        workspace_root = str(kwargs.get("_workspace_root") or "")
        internal_root = str(kwargs.get("_sandbox_internal_root") or "")

        def _logicalize(value: str) -> str:
            rendered = logicalize_workspace_text(value, workspace_root)
            return logicalize_workspace_text(rendered, internal_root)

        content_parts = [_logicalize(result.render(limits.max_output_chars))]
        artifact_text = render_artifacts_for_tool(
            artifacts,
            already_presented=not bool(workspace_id),
            total_count=batch.total_count if batch is not None else 0,
            empty_message="No new or changed artifacts were produced by this call.",
        )
        if artifact_text:
            content_parts.append(artifact_text)

        result_metadata = {
            key: _logicalize(value) if isinstance(value, str) else value
            for key, value in dict(metadata or {}).items()
        }
        result_metadata.update(
            {
                "exit_code": result.exit_code,
                "timed_out": result.timed_out,
                "sandbox_error": _logicalize(result.error),
                "artifacts": artifact_rows,
                "workspace_items": [],
                "artifact_total_count": batch.total_count if batch is not None else 0,
                "artifacts_truncated": batch.truncated if batch is not None else False,
            }
        )
        return ToolResult(
            content="\n\n".join(content_parts),
            success=result.ok and result.exit_code == 0,
            sources=(
                []
                if workspace_id
                else [
                    {
                        "type": "artifact",
                        "filename": row["filename"],
                        "url": row["url"],
                        "path": row["path"],
                        "mime_type": row["mime_type"],
                        "size_bytes": row["size_bytes"],
                    }
                    for row in artifact_rows
                ]
            ),
            metadata=result_metadata,
        )


__all__ = ["ExecTool"]
