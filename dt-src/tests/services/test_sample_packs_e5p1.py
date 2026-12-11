from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.practice.sample_packs import (
    E5P1_BOOKPACK_CATALOG,
    E5P1_FEATURED_PACK_IDS,
    compute_bookpack_content_sha256,
    get_sample_packs_status,
    install_sample_pack,
    parse_e5p1_manifest,
    remove_sample_packs,
    verify_bookpack_payload,
)

STEM_BOOKPACKS_DIR = (
    Path(__file__).resolve().parents[2]
    / "deeptutor"
    / "services"
    / "practice"
    / "assets"
    / "stem_bookpacks_v1"
)


def _make_synthetic_bookpack(pack_id: str, pages: list[dict]) -> dict:
    payload = {
        "pack_id": pack_id,
        "pages": pages,
        "outline": [{"page": 1, "level": 1, "title": "1.1 Systems of Equations"}],
        "chunks": [{"page": 1, "chunk_index": 0, "text": pages[0]["markdown"]}],
        "embeddings_i8s": {
            "model": "BAAI/bge-m3",
            "model_revision": "test-rev",
            "dim": 4,
            "count": 1,
            "scales": [0.1],
            "int8_base64": "AQIDBA==",
        },
    }
    sha = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        **payload,
        "title": "Synthetic Bookpack",
        "authors": ["Test Author"],
        "license_spdx": "CC-BY-4.0",
        "source_url": "https://example.org/book.pdf",
        "bundle_content_sha256": sha,
    }


def test_sample_packs_has_zero_numpy_dependency_and_10_stem_bookpack_catalog() -> None:
    src = Path(__file__).resolve().parents[2] / "deeptutor" / "services" / "practice" / "sample_packs.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])
    assert "numpy" not in imported_roots
    assert len(E5P1_BOOKPACK_CATALOG) == 10
    assert E5P1_FEATURED_PACK_IDS == ("kuttler-linalg-ch1-3", "orcca-algebra-quadratics-ch7-9")
    assert not any("arxiv" in pid or "openstax" in pid for pid in E5P1_BOOKPACK_CATALOG)


def test_verify_bookpack_payload_accepts_valid_and_rejects_tampered() -> None:
    bp = _make_synthetic_bookpack(
        "kuttler-linalg-ch1-3",
        [
            {"page": 1, "markdown": "# Chapter 1\n\n$Ax = b$", "block_count": 2},
            {"page": 2, "markdown": "", "block_count": 0},
        ],
    )
    verified = verify_bookpack_payload(bp, expected_sha256=bp["bundle_content_sha256"])
    assert verified["bundle_content_sha256"] == compute_bookpack_content_sha256(bp)

    tampered = {**bp, "pages": [{"page": 1, "markdown": "TAMPERED", "block_count": 1}]}
    with pytest.raises(ValueError, match="mismatch|verification failed"):
        verify_bookpack_payload(tampered, expected_sha256=bp["bundle_content_sha256"])


@pytest.mark.asyncio
async def test_e5p1_remote_https_fetch_verifies_sha256_ingests_units_and_cleans_up(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "e5p1.db"
    reading_root = tmp_path / "reading"
    catalog = ReadingCatalogStore(reading_root)
    reading_store = ReadingStore(reading_root)

    status = get_sample_packs_status(db_path, reading_store=reading_store, catalog=catalog, language="zh")
    featured = [p for p in status["packs"] if p.get("featured")]
    assert [p["pack_id"] for p in featured] == ["kuttler-linalg-ch1-3", "orcca-algebra-quadratics-ch7-9"]

    # Build a valid synthetic bundle for kuttler and serve over MockTransport
    bp = _make_synthetic_bookpack(
        "kuttler-linalg-ch1-3",
        [
            {"page": 1, "markdown": "# Linear Systems\n\n$2x + 3y = 6$", "block_count": 2},
            {"page": 2, "markdown": "", "block_count": 0},
            {"page": 3, "markdown": "Unique, infinite, or no solution.", "block_count": 1},
        ],
    )
    sha = bp["bundle_content_sha256"]
    manifest_json = {
        "packs": [
            {
                "pack_id": "kuttler-linalg-ch1-3",
                "file": "kuttler-linalg-ch1-3.bookpack.json",
                "bytes": 1024,
                "pages": 3,
                "chunks": 1,
                "outline": 1,
                "bundle_content_sha256": sha,
            }
        ]
    }

    # Skip DNS resolution for RFC2606 example.com in offline test
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/index.json"):
            return httpx.Response(200, json=manifest_json)
        if request.url.path.endswith("/kuttler-linalg-ch1-3.bookpack.json"):
            return httpx.Response(200, json=bp)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)

    # SSRF guard blocks http:// and localhost
    with pytest.raises(ValueError, match="https://"):
        await install_sample_pack(
            "kuttler-linalg-ch1-3",
            db_path=db_path,
            reading_store=reading_store,
            catalog=catalog,
            remote_base_url="http://example.com/packs",
            transport=transport,
        )
    with pytest.raises(ValueError, match="Private, loopback"):
        await install_sample_pack(
            "kuttler-linalg-ch1-3",
            db_path=db_path,
            reading_store=reading_store,
            catalog=catalog,
            remote_base_url="https://127.0.0.1/packs",
            transport=transport,
        )

    res = await install_sample_pack(
        "kuttler-linalg-ch1-3",
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        language="zh",
        remote_base_url="https://example.com/packs",
        transport=transport,
    )
    assert res["pack_id"] == "kuttler-linalg-ch1-3"
    mat_id = res["material_id"]
    assert mat_id == sha[:16]
    mat_manifest = reading_store.manifest(mat_id)
    assert mat_manifest.unit_count == 3
    assert "$2x + 3y = 6$" in reading_store.unit_text(mat_id, 1)
    assert "Page 2" in reading_store.unit_text(mat_id, 2)
    assert "Unique, infinite, or no solution." in reading_store.unit_text(mat_id, 3)

    cleaned = remove_sample_packs(db_path=db_path, reading_store=reading_store, catalog=catalog)
    assert cleaned["removed_packs"] == ["kuttler-linalg-ch1-3"]
    assert cleaned["removed_materials"] == 1


@pytest.mark.asyncio
async def test_bundled_s2a_stem_bookpacks_index_and_offline_ingestion(tmp_path: Path) -> None:
    assert (STEM_BOOKPACKS_DIR / "index.json").is_file()
    idx_data = json.loads((STEM_BOOKPACKS_DIR / "index.json").read_text(encoding="utf-8"))
    assert idx_data["zero_arxiv_verified"] is True
    assert idx_data["zero_openstax_verified"] is True
    parsed = parse_e5p1_manifest(idx_data)
    assert len(parsed) == 10
    for pid, meta in parsed.items():
        assert pid in E5P1_BOOKPACK_CATALOG
        assert meta["bundle_content_sha256"] == E5P1_BOOKPACK_CATALOG[pid]["bundle_content_sha256"]

    db_path = tmp_path / "real_s2a.db"
    reading_root = tmp_path / "reading"
    catalog = ReadingCatalogStore(reading_root)
    reading_store = ReadingStore(reading_root)

    kuttler = await install_sample_pack(
        "kuttler-linalg-ch1-3",
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        language="en",
    )
    malik = await install_sample_pack(
        "malik-general-chemistry-ch4-6",
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        language="en",
    )

    k_manifest = reading_store.manifest(kuttler["material_id"])
    m_manifest = reading_store.manifest(malik["material_id"])
    assert k_manifest.unit_count == 48
    assert k_manifest.material_kind == "general"
    assert m_manifest.unit_count == 40
    assert m_manifest.material_kind == "general"
    assert len(reading_store.outline(kuttler["material_id"])) > 0
    assert len(reading_store.outline(malik["material_id"])) > 0

    cleaned = remove_sample_packs(db_path=db_path, reading_store=reading_store, catalog=catalog)
    assert set(cleaned["removed_packs"]) == {"kuttler-linalg-ch1-3", "malik-general-chemistry-ch4-6"}
    assert cleaned["removed_materials"] == 2
