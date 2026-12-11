"""Publish through the public service and rediscover the persisted version."""

import asyncio
import json

import pytest

from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.multi_user import knowledge_access
from deeptutor.services.rag.index_probe import (
    has_ready_provider_index,
    inspect_kb_versions,
    latest_ready_provider_version,
)
from deeptutor.services.rag.service import RAGService


@pytest.mark.parametrize("provider", ["llamaindex", "pageindex-oss"])
def test_native_receipt_visible_to_service_and_version_list(tmp_path, monkeypatch, provider):
    kb = tmp_path / "knowledge_bases" / "kb"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    manager = KnowledgeBaseManager(base_dir=kb.parent)
    manager.register_knowledge_base(kb.name)
    monkeypatch.setattr(knowledge_access, "current_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_access, "current_kb_base_dir", lambda: kb.parent)
    lesson = raw / "lesson.md"
    lesson.write_text(
        "# Geometry\n\nThe shortest distance in Euclidean space is a straight line.",
        encoding="utf8",
    )

    service = RAGService(provider=provider, kb_base_dir=str(kb.parent))
    assert asyncio.run(service.initialize(kb.name, [str(lesson)]))
    entry = latest_ready_provider_version(kb, provider)
    assert entry is not None
    assert entry["version"] == "doc-ir-index.json"
    assert entry["ready"] and entry["doc_count"] == 1
    assert inspect_kb_versions(kb, provider)[0] == entry
    assert has_ready_provider_index(kb, provider)

    extra = raw / "triangles.md"
    extra.write_text(
        "# Triangles\n\nA triangle in a Euclidean plane has interior angles summing to 180 degrees.",
        encoding="utf8",
    )
    assert asyncio.run(
        RAGService(provider=provider, kb_base_dir=str(kb.parent)).add_documents(
            kb.name, [str(extra)]
        )
    )
    assert latest_ready_provider_version(kb, provider)["doc_count"] == 2
    receipt = kb / "doc-ir-index.json"
    record = json.loads(receipt.read_text(encoding="utf8"))
    record["ready"] = False
    receipt.write_text(json.dumps(record), encoding="utf8")
    assert not has_ready_provider_index(kb, provider)
    assert latest_ready_provider_version(kb, provider) is None
