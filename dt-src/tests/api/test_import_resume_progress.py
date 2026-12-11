from __future__ import annotations

import asyncio
from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace


def test_resume_keeps_accepted_task_id_and_forwards_real_parser_observations(monkeypatch, tmp_path):
    from deeptutor.api.routers import knowledge as router
    from deeptutor.services.rag import service as service_module

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    unfinished = kb_dir / "unfinished.pdf"
    unfinished.write_bytes(b"synthetic, parsed by stub")
    (kb_dir / ".progress.json").write_text(
        json.dumps(
            {"task_id": "interrupted-task", "stage": "error", "phase_seconds": {"parsing": 90}}
        ),
        encoding="utf-8",
    )
    task_id = "accepted-resume-task"
    seed = {"published.pdf": {"state": "published"}}
    updates = []
    completed = []
    failed = []
    manager = SimpleNamespace(update_task_status=lambda *args, **kwargs: updates.append(args))
    stream = SimpleNamespace(
        ensure_task=lambda _task: None,
        emit_complete=lambda *args: completed.append(args),
        emit_failed=lambda *args, **kwargs: failed.append(args),
    )
    monkeypatch.setattr(router.TaskIDManager, "get_instance", lambda: manager)
    monkeypatch.setattr(router, "get_task_stream_manager", lambda: stream)
    monkeypatch.setattr(router, "capture_task_logs", lambda _task: nullcontext())
    monkeypatch.setattr(router, "_task_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(router, "_server_task_trace", lambda *args, **kwargs: None)
    observed = []

    class ResumeService:
        def __init__(self, **kwargs):
            assert kwargs == {"kb_base_dir": str(tmp_path), "provider": "llamaindex"}

        async def add_documents(self, kb_name, paths, **kwargs):
            assert kb_name == "kb" and paths == [str(unfinished)]
            assert kwargs["task_id"] == task_id
            assert kwargs["resume_of"] == "interrupted-task"
            assert kwargs["seed_documents"] == seed
            kwargs["phase_callback"]("parsing")
            kwargs["parsing_progress_callback"](
                {
                    "step": "parser",
                    "file_name": Path(paths[0]).name,
                    "unit": "pages",
                    "current": 3,
                    "total": 3,
                }
            )
            observed.append(json.loads((kb_dir / ".progress.json").read_text(encoding="utf-8")))
            kwargs["phase_callback"]("embedding")
            for current in (0, 1, 2):
                kwargs["progress_callback"](current, 2)
                observed.append(json.loads((kb_dir / ".progress.json").read_text(encoding="utf-8")))
            return True

    monkeypatch.setattr(service_module, "RAGService", ResumeService)
    asyncio.run(
        router.run_resume_indexing_task(
            kb_name="kb",
            base_dir=str(tmp_path),
            file_paths=[str(unfinished)],
            seed_documents=seed,
            resume_of="interrupted-task",
            rag_provider="llamaindex",
            task_id=task_id,
        )
    )

    assert not failed
    assert updates == [(task_id, "completed")]
    assert len(completed) == 1 and completed[0][0] == task_id
    assert observed[0]["task_id"] == task_id
    assert observed[0]["stage"] == "processing_documents"
    assert observed[0]["progress_scope"] == "parser_step"
    assert observed[0]["progress_percent"] == 100
    assert [(event["current"], event["total"]) for event in observed[1:]] == [
        (0, 2),
        (1, 2),
        (2, 2),
    ]
    assert all(
        event["phase"] == "embedding" and event["progress_scope"] == "phase"
        for event in observed[1:]
    )
    final = json.loads((kb_dir / ".progress.json").read_text(encoding="utf-8"))
    assert final["task_id"] == task_id and final["stage"] == "completed"
    assert final["phase_seconds"]["parsing"] < 90
