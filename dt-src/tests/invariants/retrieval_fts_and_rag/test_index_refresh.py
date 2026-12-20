from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3

import pytest

from deeptutor.reading.formula_repair import heal_page_formulas
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.symbol_glossary import get_symbol_glossary
from deeptutor.services.session import SQLiteSessionStore
from tests._pdf_fixtures import PdfFixture

DT_SRC = Path(__file__).resolve().parents[3]


def _create_sample_pdf_material(store: ReadingStore, tmp_path: Path, page_texts: list[str]) -> str:
    pdf_path = tmp_path / "calculus_sample.pdf"
    doc = PdfFixture()
    for text in page_texts:
        page = doc.add_page()
        page.text((72, 72), text, fontsize=12)
    doc.save(str(pdf_path))
    doc.close()
    manifest = store.ingest(pdf_path, filename="calculus_sample.pdf")
    return manifest.material_id


def test_syn05_formula_healing_refreshes_fts5_and_symbol_glossary(tmp_path: Path) -> None:
    """SYN-05: Healing a garbled PDF formula page immediately updates FTS5 search & Symbol Glossary."""
    store = ReadingStore(tmp_path / "reading")
    mid = _create_sample_pdf_material(
        store,
        tmp_path,
        [
            "Gradient descent update: w = w - \ufffd\ufffd\ufffd g where \ufffd\ufffd\ufffd is garbled."
        ],
    )

    vlm_calls = 0

    async def fake_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        nonlocal vlm_calls
        vlm_calls += 1
        return (
            "Gradient descent update: $w_{t+1} = w_t - \\lambda \\nabla L(w_t)$, "
            "where $\\lambda$ denotes the adaptive learning rate hyperparameter.",
            "mock-vlm",
        )

    res = asyncio.run(
        heal_page_formulas(
            store,
            mid,
            1,
            force=True,
            apply_to_store=True,
            vision_caller=fake_vlm,
        )
    )
    assert vlm_calls == 1
    assert res["ok"] is True
    assert res["applied"] is True
    assert res["fts_reindexed"] is True
    assert res["glossary_entry_count"] >= 1

    # FTS5 immediately finds the healed prose without re-importing
    fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
    hits = fts.search_units_fts(query="hyperparameter", limit=5)
    assert any(h["material_id"] == mid and int(h["locator"]) == 1 for h in hits)

    # Symbol Glossary immediately includes λ -> adaptive learning rate
    glossary = get_symbol_glossary(store, mid, force_rebuild=False)
    entries = glossary.get("entries") or []
    assert any("learning rate" in str(e.get("definition") or "").lower() for e in entries)


def test_r5_low01_low03_low04_purification_batch_ocr_and_security(
    tmp_path: Path, monkeypatch
) -> None:
    """R5-LOW-01/03/04: Brand purity on boss_trial/feedback/exports, batch OCR FTS5/glossary refresh, nosniff & defusedxml."""
    from deeptutor.reading.vision_ocr import ocr_pdf_batch

    # Brand & security static invariants (v21.4: retired boss_trial.py physically deleted under Iron Law 1)
    assert not (DT_SRC / "deeptutor/services/practice/boss_trial.py").exists()
    fb_src = (DT_SRC / "deeptutor/services/practice/feedback_engine.py").read_text(encoding="utf-8")
    for banned in ("方塘", "Tarn Grandmaster", "每日全清宝箱"):
        assert banned not in fb_src
    eco_src = (DT_SRC / "deeptutor/api/routers/practice/ecosystem_routes.py").read_text(
        encoding="utf-8"
    )
    for banned in ("tarn-review-", "tarn_blank_self_test"):
        assert banned not in eco_src
    reading_src = (DT_SRC / "deeptutor/api/routers/reading.py").read_text(encoding="utf-8")
    assert '"X-Content-Type-Options": "nosniff"' in reading_src
    from unittest.mock import Mock

    from defusedxml import ElementTree

    from deeptutor.utils.latex.omml import latex_to_omml_xml

    parse_mathml = Mock(wraps=ElementTree.fromstring)
    monkeypatch.setattr(ElementTree, "fromstring", parse_mathml)
    assert "oMath" in latex_to_omml_xml("x+1")
    parse_mathml.assert_called_once()

    # R5-LOW-03: Batch Vision OCR refreshes FTS5 + Symbol Glossary immediately
    store = ReadingStore(tmp_path / "reading_batch")
    mid = _create_sample_pdf_material(store, tmp_path, ["Scanned page stub."])

    async def fake_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        return (
            "In optimization, $\\eta$ denotes the momentum decay coefficient for stochastic gradient updates.",
            "mock-vlm",
        )

    batch_res = asyncio.run(
        ocr_pdf_batch(store, mid, locators=[1], force=True, vision_caller=fake_vlm)
    )
    assert batch_res["succeeded"] == 1
    assert batch_res["fts_reindexed"] is True
    assert batch_res["glossary_entry_count"] >= 1
    fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
    hits = fts.search_units_fts(query="momentum", limit=5)
    assert any(h["material_id"] == mid and int(h["locator"]) == 1 for h in hits)


def _reset_path_service_for_tmp(monkeypatch: pytest.MonkeyPatch, tmp_dir: Path) -> None:
    data_root = tmp_dir / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_dir))
    from deeptutor.multi_user import paths as mu_paths
    from deeptutor.services import session as sess_mod
    from deeptutor.services.path_service import PathService

    monkeypatch.setattr(mu_paths, "PROJECT_ROOT", tmp_dir, raising=False)
    monkeypatch.setattr(mu_paths, "ADMIN_WORKSPACE_ROOT", data_root, raising=False)
    monkeypatch.setattr(mu_paths, "USERS_ROOT", data_root / "users", raising=False)
    monkeypatch.setattr(mu_paths, "SYSTEM_ROOT", data_root / "system", raising=False)
    monkeypatch.setattr(mu_paths, "_path_services", {}, raising=False)
    monkeypatch.setattr(
        PathService, "_instance", PathService(workspace_root=data_root), raising=False
    )
    monkeypatch.setattr(sess_mod, "_sqlite_store", None, raising=False)


def test_r11_high05_refresh_syn23_and_whisper_syn28(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify SYN-23 refresh hook uses real ReadingStore.iter_units and SYN-28 preserves local_whisper kind."""
    from deeptutor.reading.refresh import _refresh_document
    from deeptutor.reading.store import ReadingStore

    _reset_path_service_for_tmp(monkeypatch, tmp_path)

    # Create a real 1-page PDF in ReadingStore so raw_path exists and refresh_document runs 100% zero-mock!

    src_pdf = tmp_path / "vat_law.pdf"
    d1 = PdfFixture()
    p1 = d1.add_page()
    p1.text((72, 72), "VAT small-scale taxpayer rate is 3 percent under section 2024.")
    d1.save(str(src_pdf))
    d1.close()

    r_store = ReadingStore(tmp_path / "rstore")
    mat = r_store.ingest(src_pdf)

    db_p = Path(SQLiteSessionStore().db_path)
    with sqlite3.connect(db_p) as conn:
        conn.execute(
            """INSERT INTO notebook_entries(
                id, origin_ref, question_id, question, correct_answer, explanation,
                material_id, material_title, knowledge_point_id, is_correct, created_at, updated_at
            ) VALUES (911, 'ref_911', 'q_911', 'What is the VAT small-scale taxpayer rate?', '3 percent',
                      'VAT small-scale taxpayer rate is 3 percent', ?, 'VAT Law', 'kc_vat', 0, 1.0, 1.0)""",
            (mat.material_id,),
        )

    # Zero-mock real ReadingStore.refresh_document: overwrite stored raw PDF 3% -> 1% and refresh!
    raw_file = r_store.raw_path(mat.material_id)
    assert raw_file is not None and raw_file.exists()
    d2 = PdfFixture()
    p2 = d2.add_page()
    p2.text(
        (72, 72), "VAT small-scale taxpayer rate reduced to 1 percent under section 2025."
    )
    d2.save(str(raw_file))
    d2.close()
    _refresh_document(r_store, mat.material_id)

    with sqlite3.connect(db_p) as conn:
        flagged = conn.execute(
            "SELECT entry_id FROM synergy_stale_cards WHERE material_id = ?",
            (mat.material_id,),
        ).fetchall()
    assert any(int(r[0]) == 911 for r in flagged), "SYN-23 refresh hook failed to flag stale card!"


    # Verify the normal path with and without optional glossary data. The
    # transcript language and provider must survive a failed glossary lookup.
    from types import SimpleNamespace

    from deeptutor.reading import video_subtitles as subtitles

    manifest = SimpleNamespace(extractor="local-whisper", outline=[])
    monkeypatch.setattr(subtitles, "_revision", lambda *_: manifest)
    monkeypatch.setattr(subtitles, "_transcript_source", lambda _: "local_whisper")
    monkeypatch.setattr(subtitles, "_json", lambda *_: {})
    monkeypatch.setattr(
        subtitles,
        "read_transcript_timing",
        lambda *_: {"language": "zh", "segments": [{"start": 0, "end": 1, "text": "条件概率"}]},
    )
    for extractor, provider in (
        ("local-whisper", "local_whisper"),
        ("sensevoice-onnx", "sensevoice_onnx"),
    ):
        manifest.extractor = extractor
        for fail in (False, True):
            requests = []

            def glossary(book_store, material_id, *, unavailable=fail):
                requests.append((book_store, material_id))
                if unavailable:
                    raise OSError("unavailable")
                return {"entries": []}

            monkeypatch.setattr("deeptutor.reading.symbol_glossary.get_symbol_glossary", glossary)
            video = SimpleNamespace(material_id=mat.material_id, source_kind="video")
            track = asyncio.run(subtitles.chinese_subtitles(r_store, video, mat.revision))
            assert track["provider_source"] == track["display_source"] == provider
            assert track["track_language"] == "zh"
            assert requests == [(r_store, mat.material_id)]
            assert track["cues"][0]["text"] == "条件概率"
