"""Scoped text retrieval keeps plain-text documents inside their source (#2374)."""

from __future__ import annotations

from pathlib import Path

from deeptutor.services.rag.chunk_types import MockEmbedding, TextNode

from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
from deeptutor.services.rag.pipelines.native.retrievers import NativeVectorIndex as VectorStoreIndex


def _plain_index(raw: Path) -> VectorStoreIndex:
    nodes = [
        TextNode(
            text="Inspect the pump seal before restart.",
            id_="notes-hit",
            metadata={"file_name": "notes.txt", "file_path": str(raw / "notes.txt")},
        ),
        TextNode(
            text="Torque the cover bolts in sequence.",
            id_="manual-hit",
            metadata={"file_name": "manual.txt", "file_path": str(raw / "manual.txt")},
        ),
        TextNode(
            text="Nested appendix with the same basename.",
            id_="nested-hit",
            metadata={
                "file_name": "notes.txt",
                "file_path": str(raw / "sub" / "notes.txt"),
            },
        ),
    ]
    return VectorStoreIndex(nodes, embed_model=MockEmbedding(embed_dim=8))


def test_scoped_retrieval_keeps_plain_text_documents_in_scope(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    (raw / "sub").mkdir(parents=True)
    index = _plain_index(raw)

    hits = retriever_module.retrieve_scoped_nodes(
        index, "pump seal restart", ["notes.txt"], top_k=4, raw_root=raw
    )
    assert [hit.node.node_id for hit in hits] == ["notes-hit"]


def test_scoped_retrieval_matches_nested_keys_without_basename_leak(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    (raw / "sub").mkdir(parents=True)
    index = _plain_index(raw)

    nested = retriever_module.retrieve_scoped_nodes(
        index, "appendix basename", ["sub/notes.txt"], top_k=4, raw_root=raw
    )
    flat = retriever_module.retrieve_scoped_nodes(
        index, "appendix basename", ["notes.txt"], top_k=4, raw_root=raw
    )
    assert [hit.node.node_id for hit in nested] == ["nested-hit"]
    assert [hit.node.node_id for hit in flat] == ["notes-hit"]


def test_scoped_retrieval_without_raw_root_does_not_match_by_basename(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    (raw / "sub").mkdir(parents=True)
    index = _plain_index(raw)

    assert (
        retriever_module.retrieve_scoped_nodes(index, "pump seal restart", ["manual.txt"], top_k=4)
        == []
    )


def test_scoped_retrieval_is_case_exact(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir(parents=True)
    nodes = [
        TextNode(
            text="Lowercase notes content.",
            id_="lower-hit",
            metadata={"file_name": "notes.txt", "file_path": str(raw / "notes.txt")},
        ),
        TextNode(
            text="Uppercase notes content.",
            id_="upper-hit",
            metadata={"file_name": "NOTES.txt", "file_path": str(raw / "NOTES.txt")},
        ),
    ]
    index = VectorStoreIndex(nodes, embed_model=MockEmbedding(embed_dim=8))

    hits = retriever_module.retrieve_scoped_nodes(
        index, "notes content", ["notes.txt"], top_k=4, raw_root=raw
    )
    assert [hit.node.node_id for hit in hits] == ["lower-hit"]


def test_scoped_retrieval_returns_nothing_outside_the_requested_document(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    (raw / "sub").mkdir(parents=True)
    index = _plain_index(raw)

    assert (
        retriever_module.retrieve_scoped_nodes(
            index, "anything", ["reports.csv"], top_k=4, raw_root=raw
        )
        == []
    )
