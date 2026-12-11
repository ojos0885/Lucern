from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.services.rag.pipelines.native import document_loader as module
from deeptutor.services.rag.pipelines.native.document_loader import DocumentParseProgress


def test_only_explicit_completed_page_bar_is_a_page_counter(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    seen = []
    progress = DocumentParseProgress(Path("book.pdf"), seen.append)
    progress.advance("parser")
    for line in [
        "Pipeline processing window batch 1/7: 64/424 pages, batch_pages=64",
        "OCR-det Predict: 100%|###| 92/92 [00:01<00:00]",
        "Table-wired Predict: 100%|###| 20/20 [00:01<00:00]",
        "Processing pages: 100%|###| 999/424 [00:01<00:00]",
        "Processing pages: 100%|###| 0/0 [00:01<00:00]",
        "secret api_key=abc 3/4",
    ]:
        progress.on_output(line)
    assert len(seen) == 1
    assert seen[0]["current"] is None
    now[0] = 1.0
    progress.on_output("\x1b[32mProcessing pages:  15%|██       | 64/424 [00:20<01:40]\x1b[0m")
    assert seen[-1]["current"] == 64
    assert seen[-1]["total"] == 424
    assert seen[-1]["unit"] == "pages"
    assert "secret" not in str(seen)


def test_rate_limits_intermediate_updates_and_keeps_completion(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    seen = []
    progress = DocumentParseProgress(Path("book.pdf"), seen.append)
    progress.advance("parser")
    now[0] = 1.0
    progress.on_output("Processing pages: 10%|# | 1/10 [00:01<00:09]")
    now[0] = 1.1
    progress.on_output("Processing pages: 20%|## | 2/10 [00:01<00:09]")
    progress.on_output("Processing pages: 100%|###| 10/10 [00:01<00:00]")
    progress.on_output("Processing pages: 100%|###| 10/10 [00:01<00:00]")
    assert [value["current"] for value in seen] == [None, 1, 10]
    progress.advance("page_evidence")
    assert seen[-1]["current"] is None
    assert seen[-1]["step_seconds"] == {"parser": 1.1}


def test_observer_failure_does_not_break_parser():
    def broken(_event):
        raise RuntimeError("offline browser")

    progress = DocumentParseProgress(Path("book.pdf"), broken)
    progress.advance("parser")
    progress.on_output("Processing pages: 100%|###| 10/10 [00:01<00:00]")
    progress.advance("document_ready")


def test_loader_forwards_and_finishes_structured_parser_progress(tmp_path, monkeypatch):
    from deeptutor.services import parsing
    from deeptutor.services.parsing.types import ParsedDocument
    from deeptutor.services.rag.pipelines.native.document_loader import LlamaIndexDocumentLoader

    source = tmp_path / "book.docx"
    source.write_bytes(b"fixture")
    seen = []

    def parse(path, *, engine, on_output):
        assert path == source
        assert on_output is not None
        on_output("Processing pages: 100%|###| 4/4 [00:01<00:00]")
        return ParsedDocument(markdown="body", engine="mineru")

    monkeypatch.setattr(parsing, "get_parse_service", lambda: SimpleNamespace(parse=parse))
    documents = asyncio.run(
        LlamaIndexDocumentLoader().load([str(source)], parsing_progress_callback=seen.append)
    )
    assert documents[0].text == "body"
    assert [event["step"] for event in seen] == [
        "parser",
        "parser",
        "page_evidence",
        "visual_assets",
        "document_ready",
    ]
    assert seen[1]["current"] == seen[1]["total"] == 4
    assert seen[-1]["current"] is None
    assert set(seen[-1]["step_seconds"]) == {"parser", "page_evidence", "visual_assets"}


def test_phase_reporter_records_boundary_even_without_browser_callback(monkeypatch):
    from deeptutor.knowledge import indexing_run
    from deeptutor.services.rag.pipelines.native.pipeline import _phase_reporter

    calls = []
    monkeypatch.setattr(indexing_run, "current_run", lambda: SimpleNamespace(phase=calls.append))
    report = _phase_reporter({})
    report("chunking")
    report("publishing")
    assert calls == ["chunking", "publishing"]
