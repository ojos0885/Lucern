"""Stage 2 Step 6 verification:
1. R-01: LearnerCognitionSnapshot wired into TurnExecutor (executor.py).
2. R-02: lacks_hybrid_source_support wired into retrieve_nodes & retrieve_scoped_nodes
   when reranker_model is unset + abstained hint in LlamaIndex pipeline.
3. R-04: Tier-0 Type1 CMap deterministic repair ($0), Tier-1 Local RapidOCR batch ($0, >30 pages),
   and Tier-2 localized bbox crop write-back into ReadingStore + FTS5 + API endpoints.
4. Security: net_guard fails closed on unresolvable non-RFC2606 domains while permitting *.example.
"""

from __future__ import annotations

import inspect
from pathlib import Path

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

from deeptutor.reading.formula_repair import (
    heal_page_formulas,
    repair_type1_math_text,
    sniff_formula_anomalies,
)
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.vision_ocr import local_ocr_pdf_batch
from deeptutor.services.rag.pipelines.native import pipeline as pipeline_module
from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
from deeptutor.services.rag.pipelines.native.config import RetrievalConfig
from deeptutor.utils.net_guard import validate_outbound_url
from tests._pdf_fixtures import PdfFixture


def test_r01_executor_wires_learner_cognition_snapshot() -> None:
    from deeptutor.services.session.turns import executor

    src = inspect.getsource(executor.TurnExecutor)
    assert "dynamic_cognition" in src
    assert "turn_pedagogy_parts.append(cognition_block)" in src


def test_r02_retrieve_nodes_abstains_without_reranker_on_out_of_book_trap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FakeHybridRetriever:
        def retrieve(self, _query: str) -> list[NodeWithScore]:
            # Typical RRF scores (~0.016-0.032) from an irrelevant textbook page
            return [
                NodeWithScore(
                    node=TextNode(id_="n1", text="矩阵特征值分解与正交对角化定理说明对称矩阵必可正交相似对角化。"),
                    score=0.031,
                ),
                NodeWithScore(
                    node=TextNode(id_="n2", text="向量空间的基底与维数定理用于刻画线性变换的秩与零度。"),
                    score=0.019,
                ),
            ]

    monkeypatch.setattr(retriever_module, "build_retriever", lambda *a, **kw: _FakeHybridRetriever())
    monkeypatch.setattr(
        retriever_module,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="hybrid", reranker_model=""),
    )

    # Out-of-book trap query -> must abstain cleanly to []
    out_of_book = retriever_module.retrieve_nodes(object(), tmp_path, "量子纠缠与贝尔不等式实验", top_k=3)
    assert out_of_book == []

    # In-book CJK query -> retains matching textbook passages
    in_book = retriever_module.retrieve_nodes(object(), tmp_path, "对称矩阵特征值正交对角化", top_k=3)
    assert len(in_book) == 2


def test_r02_nodes_to_result_emits_abstained_hint_on_empty_sources() -> None:
    pipe = pipeline_module.LlamaIndexPipeline.__new__(pipeline_module.LlamaIndexPipeline)
    res = pipe._nodes_to_result("quantum entanglement", [])
    assert res["sources"] == []
    assert res["abstained"] is True
    assert "stop searching" in res["abstain_hint"]


def test_r04_tier0_type1_cmap_deterministic_repair_preserves_prose() -> None:
    garbled = (
        "Section D 1 and Appendix C 2: Given f .t/ D 3 - 2t for t ¤ 2 and "
        "g .x/ D x C 1 with t ¥ 0 and t £ 5. Move point D to the right; "
        "Vitamin D 3 and a C program in C language stay intact."
    )
    repaired, count = repair_type1_math_text(garbled)
    assert count >= 4
    assert "f(t) = 3 - 2t" in repaired
    assert "t ≠ 2" in repaired
    assert "g(x) = x + 1" in repaired
    assert "t ≥ 0" in repaired
    assert "t ≤ 5" in repaired
    # WP-B2: ordinary English prose containing D / C on a math-shifted page MUST NEVER be corrupted!
    assert "Section D 1" in repaired
    assert "Appendix C 2" in repaired
    assert "point D to the right" in repaired
    assert "Vitamin D 3" in repaired
    assert "a C program in C language" in repaired
    assert not sniff_formula_anomalies(repaired).corrupted

    prose = "Dr. Smith published e.g. Theorem 1.2 in Vol. 3."
    untouched, prose_count = repair_type1_math_text(prose)
    assert prose_count == 0
    assert untouched == prose


@pytest.mark.asyncio
async def test_r04_tier0_and_tier2_bbox_crop_writeback_update_store_and_fts(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    pdf_path = tmp_path / "strang_sample.pdf"
    doc = PdfFixture()
    p1 = doc.add_page(width=600, height=800)
    p1.text(
        (50, 80),
        "Calculus problem:\nf .t/ D 3 - 2t for t ¤ 2 and g .t/ D t C 1 with t ¥ 0",
        fontsize=12,
    )
    p2 = doc.add_page(width=600, height=800)
    p2.text((50, 80), "Introduction paragraph stays intact.", fontsize=12)
    p2.text((50, 200), "Broken block \ufffd\ufffd\ufffd \\frac{a", fontsize=12)
    doc.save(pdf_path)
    doc.close()

    manifest = store.ingest(pdf_path, filename="strang_sample.pdf")

    # WP-B2: Page 1 is auto-healed at $0 right during PDF ingestion!
    assert "f(t) = 3 - 2t" in store.unit_text(manifest.material_id, 1)
    assert 1 not in manifest.needs_vision_ocr_pages

    # And calling heal_page_formulas on an already-clean page skips VLM at $0!
    async def _fail_if_vlm_called(*_a, **_kw):
        raise AssertionError("VLM should not be called on a Tier-0 auto-healed page")

    tier0_skip = await heal_page_formulas(
        store,
        manifest.material_id,
        1,
        vision_caller=_fail_if_vlm_called,
    )
    assert tier0_skip["ok"] is True
    assert tier0_skip["skipped"] is True

    # Page 2: Localized bbox crop heal must now splice & commit to ReadingStore + FTS5!
    async def _fake_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        return ("$$\\frac{a+b}{c} = \\lambda$$", "test-vlm")

    tier2 = await heal_page_formulas(
        store,
        manifest.material_id,
        2,
        bbox=[0.05, 0.20, 0.90, 0.35],
        apply_to_store=True,
        vision_caller=_fake_vlm,
    )
    assert tier2["ok"] is True
    assert tier2["healed"] is True
    assert tier2["applied"] is True
    assert tier2["tier"] == "tier2_vlm_220dpi"
    updated_p2 = store.unit_text(manifest.material_id, 2)
    assert "Introduction paragraph stays intact." in updated_p2
    assert "\\frac{a+b}{c}" in updated_p2

    fts = ReadingFtsIndex(db_path=tmp_path / "reading" / "reading_fts.sqlite3")
    for query in ("lambda", r"\lambda", "λ"):
        hits = fts.search_units_fts(query=query, allowed_material_ids={manifest.material_id})
        assert any(h["locator"] == 2 for h in hits), query


@pytest.mark.asyncio
async def test_r04_tier1_local_ocr_breaks_30_page_wall_and_indexes_fts(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    pdf_path = tmp_path / "long_scan.pdf"
    doc = PdfFixture()
    for i in range(35):  # Exceeds 30-page VLM batch cap!
        page = doc.add_page(width=400, height=500)
        page.text((30, 50), f"p{i+1}", fontsize=8)
    doc.save(pdf_path)
    doc.close()

    manifest = store.ingest(pdf_path, filename="long_scan.pdf")
    calls = {"n": 0}

    def _fake_rapidocr(_png: bytes) -> str:
        calls["n"] += 1
        return f"概率论与数理统计 第{calls['n']}页 切比雪夫不等式"

    res = await local_ocr_pdf_batch(
        store,
        manifest.material_id,
        locators=list(range(1, 36)),
        local_ocr_caller=_fake_rapidocr,
    )
    assert res["ok"] is True
    assert res["local_ocr_available"] is True
    assert res["total"] == 35
    assert res["succeeded"] == 35
    assert "切比雪夫不等式" in store.unit_text(manifest.material_id, 35)

    # Second run hits SQLite cache ($0, 0 re-inference calls)
    before = calls["n"]
    res2 = await local_ocr_pdf_batch(
        store,
        manifest.material_id,
        locators=[1, 35],
        local_ocr_caller=_fake_rapidocr,
    )
    assert res2["cache_hits"] == 2
    assert calls["n"] == before

    # WP-B2: Non-blocking background Tier-1 job completes cleanly & reports progress
    import asyncio

    from deeptutor.reading.vision_ocr import get_local_ocr_job, start_local_ocr_job

    started = await start_local_ocr_job(
        store,
        manifest.material_id,
        locators=[1, 2, 3],
        local_ocr_caller=_fake_rapidocr,
    )
    assert started["status"] in {"running", "completed"}
    for _ in range(30):
        cur = get_local_ocr_job(manifest.material_id)
        if cur and cur["status"] == "completed":
            break
        await asyncio.sleep(0.05)
    done = get_local_ocr_job(manifest.material_id)
    assert done is not None and done["status"] == "completed"
    assert done["processed"] == 3 and done["succeeded"] == 3


def test_net_guard_fails_closed_on_unresolvable_non_test_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def _raise_gai(*_args, **_kwargs):
        raise socket.gaierror("DNS lookup failed")

    monkeypatch.setattr(socket, "getaddrinfo", _raise_gai)

    # RFC 2606 mock test domain stays permitted for offline tests
    assert validate_outbound_url("https://api.mock.example/v1") == "https://api.mock.example/v1"

    # Real non-test domain failing DNS resolution must fail closed
    with pytest.raises(ValueError, match="Could not resolve hostname"):
        validate_outbound_url("https://nonexistent-prod-host.invalid-tld-xyz/hook")


def test_r03_fsrs_optimizer_ingests_pocket_pwa_reviews_both_new_and_legacy(tmp_path: Path) -> None:
    import json
    import sqlite3
    import time

    from deeptutor.services.practice.fsrs_optimizer_local import extract_clean_card_histories

    db_path = tmp_path / "practice.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE practice_review_events (
            entry_id INTEGER NOT NULL,
            rating TEXT NOT NULL,
            reviewed_at REAL NOT NULL,
            outcome_json TEXT,
            hint_level_used INTEGER DEFAULT 0,
            answer_revealed INTEGER DEFAULT 0,
            undone_at REAL
        )
        """
    )
    now = time.time()
    rows = [
        # Card 1: new Pocket PWA format with explicit boolean `correct`
        (1, "good", now - 86400 * 5, json.dumps({"correct": True, "interval_days": 3.0, "source": "pocket_pwa"})),
        (1, "again", now - 86400 * 2, json.dumps({"correct": False, "interval_days": 0.01, "source": "pocket_pwa"})),
        # Card 2: legacy Pocket PWA format omitting `correct` -> inferred from rating!
        (2, "good", now - 86400 * 4, json.dumps({"interval_days": 2.5, "source": "pocket_pwa"})),
        (2, "hard", now - 86400 * 1, json.dumps({"interval_days": 4.0, "source": "pocket_pwa"})),
    ]
    conn.executemany(
        "INSERT INTO practice_review_events (entry_id, rating, reviewed_at, outcome_json) VALUES (?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    histories, valid_count = extract_clean_card_histories(conn)
    conn.close()

    assert valid_count == 4
    assert len(histories) == 2
    # Card 1 second review was "again" -> grade=1, hit=0
    card1_grades = [g for seq in histories for (_, g, _) in seq]
    assert 1 in card1_grades
    assert 3 in card1_grades

