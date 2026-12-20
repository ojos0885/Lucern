from __future__ import annotations

import json

import pytest

from deeptutor.knowledge import progress_tracker as module
from deeptutor.knowledge.progress_tracker import ProgressStage, ProgressTracker


@pytest.fixture
def clock(monkeypatch):
    values = {"wall": 1000.0, "mono": 0.0}
    monkeypatch.setattr(module.time, "time", lambda: values["wall"])
    monkeypatch.setattr(module.time, "monotonic", lambda: values["mono"])
    return values


def snapshot(tracker):
    return json.loads(tracker.progress_file.read_text(encoding="utf-8"))


def test_new_task_does_not_restore_previous_import_seconds(tmp_path, clock):
    old = ProgressTracker("kb", tmp_path)
    old.task_id = "old"
    old.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    clock["mono"] = 19.0
    old.update(ProgressStage.COMPLETED, current=1, total=1)
    assert snapshot(old)["phase_seconds"] == {"parsing": 19.0}

    new = ProgressTracker("kb", tmp_path)
    new.task_id = "new"
    new.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    clock["mono"] = 22.0
    new.update(ProgressStage.COMPLETED, current=1, total=1)
    assert snapshot(new)["phase_seconds"] == {"parsing": 3.0}


def test_same_task_restore_uses_observed_time_and_excludes_downtime(tmp_path, clock):
    first = ProgressTracker("kb", tmp_path)
    first.task_id = "same"
    first.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    clock["mono"] = 7.0
    first.update(ProgressStage.PROCESSING_DOCUMENTS, current=3, total=10)
    assert snapshot(first)["phase_elapsed_seconds"] == 7.0

    clock.update(mono=900.0, wall=5000.0)
    resumed = ProgressTracker("kb", tmp_path)
    resumed.task_id = "same"
    clock["mono"] = 902.0
    resumed.update(ProgressStage.PROCESSING_DOCUMENTS, phase="embedding", current=0, total=2)
    assert snapshot(resumed)["phase_seconds"] == {"parsing": 9.0}
    assert snapshot(resumed)["task_id"] == "same"


def test_clock_changes_do_not_change_phase_duration(tmp_path, clock):
    tracker = ProgressTracker("kb", tmp_path)
    tracker.task_id = "one"
    tracker.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    clock.update(mono=5.0, wall=-5000.0)
    tracker.update(ProgressStage.PROCESSING_DOCUMENTS, phase="embedding", current=0, total=5)
    assert snapshot(tracker)["phase_seconds"] == {"parsing": 5.0}


def test_new_phase_cannot_reuse_previous_phase_100_percent(tmp_path):
    tracker = ProgressTracker("kb", tmp_path)
    tracker.task_id = "one"
    tracker.update(ProgressStage.PROCESSING_DOCUMENTS, phase="embedding", current=3, total=3)
    tracker.update(ProgressStage.PROCESSING_DOCUMENTS, phase="publishing")
    value = snapshot(tracker)
    assert value["current"] == value["total"] == value["progress_percent"] == 0
    assert value["progress_known"] is False
    assert value["progress_scope"] == "phase"


def test_parser_pages_are_scoped_and_stop_at_next_step(tmp_path):
    tracker = ProgressTracker("kb", tmp_path)
    tracker.task_id = "one"
    tracker.report_parser_progress(
        {"step": "parser", "file_name": "book.pdf", "unit": "pages", "current": 424, "total": 424}
    )
    value = snapshot(tracker)
    assert value["stage"] == "processing_documents"
    assert value["progress_scope"] == "parser_step"
    assert value["progress_known"] is True
    assert value["progress_percent"] == 100
    tracker.report_parser_progress({"step": "visual_assets", "file_name": "book.pdf"})
    value = snapshot(tracker)
    assert value["progress_known"] is False
    assert value["current"] == value["total"] == 0
    tracker.update(ProgressStage.PROCESSING_DOCUMENTS, phase="chunking")
    assert "parser_activity" not in snapshot(tracker)


def test_late_old_callback_cannot_overwrite_new_task(tmp_path):
    old = ProgressTracker("kb", tmp_path)
    old.task_id = "old"
    old.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    new = ProgressTracker("kb", tmp_path)
    new.task_id = "new"
    new.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    before = new.progress_file.read_bytes()
    notifications = []
    old.set_callback(notifications.append)
    old.report_parser_progress(
        {"step": "parser", "file_name": "old.pdf", "unit": "pages", "current": 9, "total": 10}
    )
    assert new.progress_file.read_bytes() == before
    assert notifications == []


def test_never_started_old_tracker_cannot_claim_later_task(tmp_path):
    old = ProgressTracker("kb", tmp_path)
    old.task_id = "old"
    new = ProgressTracker("kb", tmp_path)
    new.task_id = "new"
    new.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    old.update(ProgressStage.ERROR, error="late failure")
    assert snapshot(new)["task_id"] == "new"


def test_cancelled_task_clocks_do_not_leak_into_resume_task(tmp_path, clock):
    old = ProgressTracker("kb", tmp_path)
    old.task_id = "cancelled"
    old.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    clock["mono"] = 11.0
    old.update(ProgressStage.ERROR, error="cancelled")
    clock["mono"] = 500.0
    new = ProgressTracker("kb", tmp_path)
    new.task_id = "resume-new-task"
    new.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    clock["mono"] = 502.0
    new.update(ProgressStage.COMPLETED, current=1, total=1)
    assert snapshot(new)["phase_seconds"] == {"parsing": 2.0}


def test_restore_rejects_invalid_or_unrelated_phase_values(tmp_path):
    tracker = ProgressTracker("kb", tmp_path)
    tracker.kb_dir.mkdir()
    tracker.progress_file.write_text(
        json.dumps(
            {
                "task_id": "same",
                "phase_seconds": {
                    "parsing": -1,
                    "chunking": True,
                    "embedding": float("nan"),
                    "publishing": 3,
                    "anything": 9,
                },
            }
        )
    )
    tracker.task_id = "same"
    tracker.update(ProgressStage.COMPLETED, current=1, total=1)
    assert snapshot(tracker)["phase_seconds"] == {"publishing": 3.0}


def test_embedding_zero_event_starts_clock_before_first_provider_request(
    tmp_path, monkeypatch, clock
):
    import asyncio
    from types import SimpleNamespace

    from deeptutor.services.rag import index_probe
    from deeptutor.services.rag.service import RAGService

    source = tmp_path / "kb" / "raw" / "book.txt"
    source.parent.mkdir(parents=True)
    source.write_text("synthetic textbook", encoding="utf-8")
    tracker = ProgressTracker("kb", tmp_path)
    tracker.task_id = "embedding-start"

    def phase(name):
        tracker.update(ProgressStage.PROCESSING_DOCUMENTS, phase=name)

    async def initialize(**kwargs):
        kwargs["phase_callback"]("chunking")
        clock["mono"] = 2.0
        kwargs["progress_callback"](0, 1)
        before_request = snapshot(tracker)
        assert before_request["phase"] == "embedding"
        assert before_request["current"] == 0 and before_request["total"] == 1
        assert before_request["phase_seconds"] == {"chunking": 2.0}
        clock["mono"] = 5.0
        kwargs["progress_callback"](1, 1)
        kwargs["indexed_file_callback"]([str(source)])
        return True

    service = RAGService(kb_base_dir=str(tmp_path), provider="llamaindex")
    monkeypatch.setattr(service, "_get_pipeline", lambda _: SimpleNamespace(initialize=initialize))
    monkeypatch.setattr(
        index_probe, "latest_ready_provider_version", lambda *_: {"version": "fixture"}
    )
    assert asyncio.run(
        service._index(
            "kb",
            [str(source)],
            "initialize",
            {
                "task_id": tracker.task_id,
                "phase_callback": phase,
                "progress_callback": lambda current, total: tracker.update(
                    ProgressStage.PROCESSING_DOCUMENTS, current=current, total=total
                ),
            },
        )
    )
    tracker.update(ProgressStage.COMPLETED, current=1, total=1)
    assert snapshot(tracker)["phase_seconds"] == {"chunking": 2.0, "embedding": 3.0}


def test_shared_write_lock_prevents_old_new_snapshots_from_interleaving(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (tmp_path / "kb_config.json").write_text(
        json.dumps({"knowledge_bases": {"kb": {"path": "kb", "rag_provider": "llamaindex"}}}),
        encoding="utf-8",
    )
    old = ProgressTracker("kb", tmp_path)
    old.task_id = "old"
    old.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    new = ProgressTracker("kb", tmp_path)
    new.task_id = "new"
    old_between_writes = threading.Event()
    release_old = threading.Event()
    new_started = threading.Event()
    new_saved = threading.Event()
    write = module.atomic_write_json

    def pause_old_snapshot(path, value, **kwargs):
        if value.get("task_id") == "old" and value.get("message") == "pause between writes":
            old_between_writes.set()
            assert release_old.wait(5)
        write(path, value, **kwargs)

    monkeypatch.setattr(module, "atomic_write_json", pause_old_snapshot)

    def save_new():
        new_started.set()
        new.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
        new_saved.set()

    with ThreadPoolExecutor(max_workers=2) as executor:
        old_future = executor.submit(
            old.update,
            ProgressStage.PROCESSING_DOCUMENTS,
            message="pause between writes",
            phase="embedding",
        )
        assert old_between_writes.wait(5)
        new_future = executor.submit(save_new)
        assert new_started.wait(5)
        try:
            # A guard-only implementation would let the new owner finish,
            # then the released old write would replace its .progress file.
            assert not new_saved.wait(0.15)
        finally:
            release_old.set()
        old_future.result(5)
        new_future.result(5)
    assert snapshot(new)["task_id"] == "new"
    catalog = json.loads((tmp_path / "kb_config.json").read_text(encoding="utf-8"))
    assert catalog["knowledge_bases"]["kb"]["progress"]["task_id"] == "new"
    before = new.progress_file.read_bytes()
    old.update(ProgressStage.ERROR, error="late failure")
    assert new.progress_file.read_bytes() == before


def test_old_callback_rechecks_owner_inside_lock_after_new_owner_wins(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    old = ProgressTracker("kb", tmp_path)
    old.task_id = "old"
    old.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
    new = ProgressTracker("kb", tmp_path)
    new.task_id = "new"
    checked_old_owner = threading.Event()
    release_old = threading.Event()
    save = old._save_progress
    notifications = []
    old.set_callback(notifications.append)

    def wait_before_lock(progress):
        checked_old_owner.set()
        assert release_old.wait(5)
        return save(progress)

    monkeypatch.setattr(old, "_save_progress", wait_before_lock)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(old.update, ProgressStage.PROCESSING_DOCUMENTS, phase="embedding")
        assert checked_old_owner.wait(5)
        try:
            new.update(ProgressStage.PROCESSING_DOCUMENTS, phase="parsing")
            before = new.progress_file.read_bytes()
        finally:
            release_old.set()
        future.result(5)
    assert new.progress_file.read_bytes() == before
    assert snapshot(new)["task_id"] == "new"
    assert notifications == []
