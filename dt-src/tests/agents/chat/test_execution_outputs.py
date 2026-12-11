"""Chat execution binds a per-turn writable directory covered by output policy."""

from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.services.path_service import PathService


def _augment(tool_name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict:
    service = PathService(workspace_root=tmp_path)
    monkeypatch.setattr("deeptutor.services.path_service.get_path_service", lambda: service)
    pipeline = AgenticChatPipeline.__new__(AgenticChatPipeline)
    monkeypatch.setattr(
        AgenticChatPipeline, "_current_user_id", lambda self: "u_ada", raising=False
    )
    context = UnifiedContext(session_id="s1", user_message="render it", metadata={"turn_id": "t-1"})
    return pipeline._augment_tool_kwargs(tool_name, {}, context)


def test_exec_binds_the_current_user_and_turn_directory(monkeypatch, tmp_path):
    first = _augment("exec", monkeypatch, tmp_path)
    second = _augment("exec", monkeypatch, tmp_path)
    workdir = Path(first["_sandbox_workdir"])
    assert workdir.name == "exec" and workdir.is_dir()
    assert second["_sandbox_workdir"] == str(workdir)
    assert first["_sandbox_user_id"] == "u_ada"
    mount = next(m for m in first["_sandbox_mounts"] if m.host_path == str(workdir))
    assert not mount.read_only and mount.sandbox_path == str(workdir)


def test_generated_attachment_is_public_and_internal_database_is_private(monkeypatch, tmp_path):
    workdir = Path(_augment("exec", monkeypatch, tmp_path)["_sandbox_workdir"])
    generated, database = workdir / "out.png", workdir / "notes.db"
    generated.write_bytes(b"image output")
    database.write_bytes(b"internal data")
    paths = PathService(workspace_root=tmp_path)
    assert paths.is_public_output_path(generated)
    assert not paths.is_public_output_path(database)


def test_unrelated_tools_have_no_execution_mount(monkeypatch, tmp_path):
    assert "_sandbox_workdir" not in _augment("rag", monkeypatch, tmp_path)
