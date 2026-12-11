from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

import pytest

from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.multi_user import knowledge_access
from deeptutor.multi_user.knowledge_access import current_kb_base_dir
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.kb_import import (
    MIN_DIGEST_PREFIX,
    REASON_SOURCE_CHANGED,
    REASON_SOURCE_MISSING,
    MaterialUnavailable,
    ensure_reading_material,
)
from deeptutor.reading.store import ReadingStore

_PDF_FIXTURE = Path(__file__).parents[1] / "fixtures" / "lightrag_bridge" / "original.pdf"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_registered_kb(
    kb_name: str,
    files: dict[str, Path | bytes],
    *,
    file_hashes: dict[str, str] | None = None,
) -> tuple[Path, dict[str, Path]]:
    kb_root = current_kb_base_dir()
    manager = KnowledgeBaseManager(base_dir=str(kb_root))
    kb_dir = kb_root / kb_name
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    written: dict[str, Path] = {}
    for rel_key, payload in files.items():
        dest = raw_dir / rel_key
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, Path):
            shutil.copyfile(payload, dest)
        else:
            dest.write_bytes(payload)
        written[rel_key] = dest

    metadata: dict[str, object] = {
        "name": kb_name,
        "rag_provider": "native",
    }
    if file_hashes is not None:
        metadata["file_hashes"] = file_hashes
    (kb_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    manager.update_kb_status(name=kb_name, status="ready")
    # Clear lru_cache so resolve_kb_metadata sees freshly written metadata.
    knowledge_access._manager_for.cache_clear()
    return kb_dir, written


@pytest.fixture
def isolated_kb_env(mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    knowledge_access._manager_for.cache_clear()
    yield mu_isolated_root
    knowledge_access._manager_for.cache_clear()


def test_empty_digest_with_kb_and_key_ingests_and_reuses_pdf(
    isolated_kb_env: Path,
) -> None:
    assert _PDF_FIXTURE.is_file(), f"Missing PDF fixture: {_PDF_FIXTURE}"
    _, files = _create_registered_kb("bio-book", {"original.pdf": _PDF_FIXTURE})
    expected_id = _sha256(files["original.pdf"])[:16]

    first = ensure_reading_material(
        kb_name="bio-book",
        document_key="original.pdf",
        source_digest="",
        title="original.pdf",
    )
    assert first == {
        "available": True,
        "material_id": expected_id,
        "reason": "",
        "reused": False,
    }

    catalog = ReadingCatalogStore()
    store = ReadingStore(catalog.root)
    assert catalog.get_material(expected_id) is not None
    assert store.manifest(expected_id).unit_count > 0

    second = ensure_reading_material(
        kb_name="bio-book",
        document_key="original.pdf",
        source_digest="",
        title="original.pdf",
    )
    assert second == {
        "available": True,
        "material_id": expected_id,
        "reason": "",
        "reused": True,
    }


def test_empty_digest_with_matching_file_hashes_in_subfolder_succeeds(
    isolated_kb_env: Path,
) -> None:
    content = b"# Chapter 1\n\nConservation of momentum holds in isolated systems.\n"
    actual_sha = hashlib.sha256(content).hexdigest()
    _create_registered_kb(
        "physics-notes",
        {"unit1/chapter.md": content},
        file_hashes={"unit1/chapter.md": actual_sha},
    )

    result = ensure_reading_material(
        kb_name="physics-notes",
        document_key="unit1/chapter.md",
        source_digest="",
        title="chapter.md",
    )
    assert result["available"] is True
    assert result["material_id"] == actual_sha[:16]
    assert result["reused"] is False


@pytest.mark.parametrize(
    "bad_digest",
    [
        "a" * (MIN_DIGEST_PREFIX - 1),
        "0" * 64,
    ],
)
def test_non_empty_source_digest_mismatch_or_too_short_fails_closed(
    isolated_kb_env: Path,
    bad_digest: str,
) -> None:
    _create_registered_kb("chem-kb", {"notes.md": b"# Acid Base\n\nProton transfer.\n"})

    with pytest.raises(MaterialUnavailable) as exc_info:
        ensure_reading_material(
            kb_name="chem-kb",
            document_key="notes.md",
            source_digest=bad_digest,
            title="notes.md",
        )

    assert exc_info.value.reason == REASON_SOURCE_CHANGED


def test_metadata_file_hashes_mismatch_fails_closed_even_when_source_digest_empty(
    isolated_kb_env: Path,
) -> None:
    _create_registered_kb(
        "stale-kb",
        {"handout.md": b"# Updated Bytes\n\nFile changed on disk.\n"},
        file_hashes={"handout.md": "f" * 64},
    )

    with pytest.raises(MaterialUnavailable) as exc_info:
        ensure_reading_material(
            kb_name="stale-kb",
            document_key="handout.md",
            source_digest="",
            title="handout.md",
        )

    assert exc_info.value.reason == REASON_SOURCE_CHANGED


def test_missing_file_fails_with_source_missing(isolated_kb_env: Path) -> None:
    _create_registered_kb("empty-kb", {"present.md": b"# Present\n\nReadable.\n"})

    with pytest.raises(MaterialUnavailable) as exc_info:
        ensure_reading_material(
            kb_name="empty-kb",
            document_key="missing.pdf",
            source_digest="",
            title="missing.pdf",
        )

    assert exc_info.value.reason == REASON_SOURCE_MISSING
