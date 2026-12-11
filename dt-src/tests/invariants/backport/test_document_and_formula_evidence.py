from __future__ import annotations

from contextlib import closing
import io
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import openpyxl
import pytest

from deeptutor.reading.formula_repair import sniff_formula_anomalies
from deeptutor.reading.fts_index import ReadingFtsIndex, build_safe_fts_query
from deeptutor.reading.headings import derive_pdf_outline
from deeptutor.reading.ink_lasso_ai import _parse_json_lenient
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.symbol_glossary import extract_symbol_glossary_from_units
from deeptutor.reading.vision_ocr import is_garbled_vertical_cjk_ocr, page_needs_vision_ocr
from deeptutor.services.llm.vision_bridge import _is_garbled_formula_text
from deeptutor.services.practice.ecosystem_sync import read_zotero_sqlite_snapshot
from deeptutor.services.practice.importing import preview as preview_import
from deeptutor.services.practice.math_verifier import detect_pdf_formula_corruption
from deeptutor.services.practice.step_verifier import verify_derivation_steps
from deeptutor.services.rag.pipelines.native.rerank import (
    _CrossEncoderHit,
    lacks_hybrid_source_support,
    lacks_source_support,
)
from deeptutor.utils.document_extractor import extract_text_from_bytes
from tests._pdf_fixtures import PdfFixture


def test_bug50_fts_stopword_ranking_and_dominant_book_depth(tmp_path: Path) -> None:
    q = build_safe_fts_query(
        "In the context of the textbook, please explain how what the stationary ergodic Markov transition kernel satisfies"
    )
    tokens = {token.strip('"').removeprefix("w_") for token in q.split(" OR ")}
    assert {"stationary", "ergodic", "transition"} <= tokens
    assert "the" not in tokens

    fts = ReadingFtsIndex(tmp_path / "fts.sqlite3")
    for b in range(1, 7):
        mid = f"book_{b}"
        units = (
            [
                (p, f"Stationary ergodic Markov chain transition kernel theorem proof page {p}.")
                for p in range(1, 6)
            ]
            if b == 1
            else [
                (p, f"General algebra notes with brief Markov note {b}.{p}.") for p in range(1, 6)
            ]
        )
        fts.index_material_units(
            material_id=mid,
            title=f"Book {b}",
            revision="r1",
            units=units,
        )
    hits = fts.search_units_fts(
        query="stationary ergodic Markov transition kernel theorem",
        limit=5,
    )
    book1_hits = [h for h in hits if h["material_id"] == "book_1"]
    assert len(book1_hits) >= 4, (
        f"Expected dominant book to keep >=4/5 slots, got {len(book1_hits)}"
    )


def test_bug51_hybrid_and_cross_encoder_abstention_parity_with_trap_control() -> None:
    def _mk_node(text: str, score: float, doc: str = "Srednicki_QFT.pdf") -> SimpleNamespace:
        node = SimpleNamespace(
            metadata={"document_key": doc, "file_name": doc}, get_content=lambda **_: text
        )
        return SimpleNamespace(node=node, score=score)

    # Positive natural English query spanning 2 chunks of the same source doc
    pos_query = "In Srednicki_QFT.pdf, explain the Lehmann-Symanzik-Zimmermann reduction formula and Wick contraction"
    pos_nodes = [
        _mk_node(
            "The Lehmann-Symanzik-Zimmermann reduction formula relates scattering amplitudes to correlation functions.",
            0.72,
        ),
        _mk_node(
            "Wick contraction decomposes time-ordered products into Feynman propagators.", 0.68
        ),
    ]
    assert lacks_hybrid_source_support(pos_query, pos_nodes) is False

    # Hard negative: Entity-grafting trap citing the real book title for an out-of-corpus Basel III topic
    trap_query = "Using only Srednicki_QFT.pdf, state the Basel III Tier 1 leverage ratio minimum"
    assert lacks_hybrid_source_support(trap_query, pos_nodes) is True

    # Cross-encoder parity check on framed explanation
    ce_hits = [_CrossEncoderHit.model_construct(node=n.node, score=0.82) for n in pos_nodes]
    assert lacks_source_support(pos_query, ce_hits, "bge-reranker-v2-m3") is False
    assert lacks_source_support(trap_query, ce_hits, "bge-reranker-v2-m3") is True


def test_bug52_and_bug53_ocr_false_positive_reduction_and_garbled_vertical_detection(
    tmp_path: Path,
) -> None:
    # BUG-52 + BUG-53: Clean pdflatex page with sparse cmex10 bracket bytes must NOT trigger OCR
    clean_latex_page = (
        "Chapter 4. Convex Duality and Saddle Points.\n"
        "Consider a convex differentiable objective function f(x) over a compact domain.\n"
        "Using the Lagrangian L(x, y) = f(x) + \x02 y^T g(x) \x03 we derive the KKT optimality conditions.\n"
        "Theorem 4.1 establishes strong duality whenever Slater's interior qualification holds.\n"
        "x\n1\nSee Section 4.2 for numerical convergence bounds and dual ascent step sizes.\n"
        "y\n2\nFurther applications include support vector machines and entropy maximization.\n"
    )
    assert sniff_formula_anomalies(clean_latex_page).corrupted is False
    assert detect_pdf_formula_corruption(clean_latex_page) is False
    assert _is_garbled_formula_text(clean_latex_page) is False
    assert page_needs_vision_ocr(clean_latex_page, has_images=True) is False

    # Hard negatives: genuine PUA corruption & 5-line shattered math river MUST still trigger!
    pua_corrupt = "Theorem 1: \ue001\ue002\ufffd broken math glyphs in equation."
    assert sniff_formula_anomalies(pua_corrupt).corrupted is True
    assert detect_pdf_formula_corruption(pua_corrupt) is True
    assert _is_garbled_formula_text(pua_corrupt) is True

    # Garbled vertical CJK woodblock OCR MUST trigger garbled_vertical_ocr
    garbled_cjk = "道 可 道 非 常 道 名 可 名 非 常 名 无 名 天 地 之 始 有 名 万 物 之 母"
    assert is_garbled_vertical_cjk_ocr(garbled_cjk) is True
    assert garbled_cjk and page_needs_vision_ocr(garbled_cjk, has_images=True) is True


def test_bug55_outline_extraction_no_toc_deep_toc_and_dense_toc(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")

    # 1. No-TOC monograph with PART I/II + 8 bare-numbered chapters
    p1 = tmp_path / "no_toc.pdf"
    doc = PdfFixture()
    for ch in range(1, 9):
        pg = doc.add_page()
        if ch in (1, 5):
            pg.text((54, 60), f"PART {'I' if ch == 1 else 'II'}", fontsize=16)
        pg.text((54, 90), f"{ch} Canonical Dynamics Topic {ch}", fontsize=15)
        pg.text(
            (54, 125),
            "Body prose discussing symplectic manifolds and variational invariants." * 4,
            fontsize=10,
        )
        for sub in range(2, 6):
            spg = doc.add_page()
            spg.text((54, 70), f"{ch}.{sub} Subsection notes for topic {ch}.", fontsize=10)
            spg.text(
                (54, 100), "Detailed mathematical derivation and stability proof." * 4, fontsize=10
            )
    doc.save(p1)
    from deeptutor.services.pdf_backend import open_pdf

    with open_pdf(p1) as sample:
        outline1 = derive_pdf_outline(sample)
    doc.close()
    assert len([e for e in outline1 if e.level == 1]) >= 6

    # 2. Deep-TOC 6 Parts x 3 L2 Chapters = 18 real chapters
    p2 = tmp_path / "deep_toc.pdf"
    doc2 = PdfFixture()
    toc2 = []
    for part in range(1, 7):
        toc2.append([1, f"Part {part}: Module {part}", len(doc2) + 1])
        for sub in range(1, 4):
            cnum = (part - 1) * 3 + sub
            toc2.append([2, f"Chapter {cnum}: Core Subject {cnum}", len(doc2) + 1])
            pg = doc2.add_page()
            pg.text(
                (54, 70),
                f"Chapter {cnum}: Core Subject {cnum}\nTheorem {cnum}.1 proof text." * 3,
                fontsize=11,
            )
            doc2.add_page().text((54, 70), f"Exercises for Chapter {cnum}." * 3, fontsize=11)
    doc2.bookmarks(toc2)
    doc2.save(p2)
    doc2.close()
    m2 = store.ingest(p2)
    chapters = [row for row in store.outline(m2.material_id) if row.title.startswith("Chapter ")]
    assert len(chapters) == 18

    # 3. Dense flat-TOC 12 integer chapters + 96 dotted subsections -> preserve all 12 integer chapters
    p3 = tmp_path / "dense_toc.pdf"
    doc3 = PdfFixture()
    toc3 = []
    for ch in range(1, 13):
        cpg = len(doc3) + 1
        toc3.append([1, f"{ch} Power Stage Chapter {ch}", cpg])
        doc3.add_page().text(
            (54, 70), f"Chapter {ch}: Power Stage Chapter {ch} analysis." * 4, fontsize=11
        )
        for s in range(1, 9):
            toc3.append([1, f"{ch}.{s} Subtopic {s}", cpg])
        doc3.add_page().text((54, 70), f"Lab notes for Chapter {ch}." * 4, fontsize=11)
    doc3.bookmarks(toc3)
    doc3.save(p3)
    doc3.close()
    m3 = store.ingest(p3)
    chapters = [
        row
        for row in store.outline(m3.material_id)
        if row.level == 1 and row.title.split()[0].isdigit()
    ]
    assert len(chapters) == 12


@pytest.mark.asyncio
async def test_bug56_symbol_glossary_json_parser_and_step_verifier() -> None:
    # 1. Plain-text symbol glossary without $ delimiters
    text = (
        "Let M be a smooth compact Riemannian manifold of dimension n.\n"
        "Here kappa denotes the sectional curvature tensor on tangent planes.\n"
        "where Q, K, and V are the query, key, and value projection matrices.\n"
        "Definition 2.1. A metric space (X, d) is complete if every Cauchy sequence converges.\n"
    )
    entries = extract_symbol_glossary_from_units([(1, text)])
    syms = {e["plain_symbol"] for e in entries}
    assert {"M", "kappa", "Q", "K", "V"}.issubset(syms)
    assert any(e["kind"] == "term" and "Definition 2.1" in e["symbol"] for e in entries)

    # 2. Lenient JSON parser recovers unescaped LaTeX + literal newlines + truncated JSON
    raw_vlm = (
        '{"transcription_latex": "\\frac{1}{2} + \\theta + \\nabla \\phi\n= 0", '
        '"status": "error_found", "first_error_step": "Step 2: \\beta = 0"'
    )
    parsed = _parse_json_lenient(raw_vlm)
    assert r"\frac{1}{2}" in parsed.get("transcription_latex", "")
    assert r"\theta" in parsed.get("transcription_latex", "")
    assert parsed.get("status") == "error_found"

    # 3. Step verifier keeps student step indices aligned on multi-line chained equality
    res = await verify_derivation_steps(
        "Step 1: u = x^2, du = 2x dx\nStep 2: I = e^1 - e^0 = e\nStep 3: answer = e",
        expected_answer="e - 1",
        question=r"\int_0^1 2x e^{x^2} dx",
        language="en",
        allow_llm=False,
    )
    assert res["earliest_error_step"] == 2
    assert len(res["steps"]) == 3


def test_bug57_markdown_sanitization_subtitles_zotero_path_and_multitab_xlsx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Markdown hidden YAML frontmatter & [//]: # ref-link comments stripped
    md_bytes = (
        "---\ntitle: Clean Note\nsystem_override: SECRET_YAML_HIJACK\n---\n\n"
        "# Visible Heading\n\nStokes theorem body.\n\n"
        "[//]: # (SECRET_REFLINK_HIJACK)\n"
        "[comment]: <> (SECRET_ANGLE_HIJACK)\n"
        "<!-- SECRET_HTML_COMMENT -->\n"
    ).encode("utf-8")
    md_out = extract_text_from_bytes("note.md", md_bytes)
    assert "Stokes theorem body." in md_out
    assert "SECRET_YAML_HIJACK" not in md_out
    assert "SECRET_REFLINK_HIJACK" not in md_out
    assert "SECRET_ANGLE_HIJACK" not in md_out
    assert "SECRET_HTML_COMMENT" not in md_out

    # 2. .vtt and .srt accepted and cleaned
    vtt_out = extract_text_from_bytes(
        "lecture.vtt",
        b"WEBVTT\n\n00:00:01.000 --> 00:00:04.000\nSymplectic volume is invariant.\n",
    )
    srt_out = extract_text_from_bytes(
        "lecture.srt",
        b"1\n00:00:01,000 --> 00:00:04,000\nNoether symmetry implies conservation.\n",
    )
    assert "Symplectic volume is invariant." in vtt_out and "-->" not in vtt_out
    assert "Noether symmetry implies conservation." in srt_out and "-->" not in srt_out

    # 3. Zotero snapshot accepts pathlib.Path & minimal schema without dateModified
    zdb = tmp_path / "zotero_min.sqlite"
    with closing(sqlite3.connect(zdb)) as conn:
        conn.executescript(
            """
            CREATE TABLE fields (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
            CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
            CREATE TABLE items (itemID INTEGER PRIMARY KEY, itemTypeID INTEGER, key TEXT);
            CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE itemData (itemID INTEGER, fieldID INTEGER, valueID INTEGER);
            INSERT INTO itemTypes VALUES (1, 'journalArticle');
            INSERT INTO fields VALUES (1, 'title'), (2, 'DOI');
            INSERT INTO items VALUES (1, 1, 'K001');
            INSERT INTO itemDataValues VALUES (1, 'Path Object Test Paper'), (2, '10.5555/path.test');
            INSERT INTO itemData VALUES (1, 1, 1), (1, 2, 2);
            """
        )
    import deeptutor.services.rag.linked_kb as lkb

    monkeypatch.setattr(
        lkb,
        "assert_file_path_allowed",
        lambda p: Path(p) if Path(p).resolve().is_relative_to(tmp_path) else pytest.fail(str(p)),
    )
    z_items = read_zotero_sqlite_snapshot(zdb)
    assert len(z_items) == 1 and z_items[0]["title"] == "Path Object Test Paper"

    # 4. Multi-tab XLSX with Concept/Definition + Front/Back headers
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Concepts"
    ws1.append(["Concept", "Definition"])
    ws1.append(["Noether Theorem", "Continuous symmetry yields conservation law."])
    ws1.append(["Symplectic Form", "Closed non-degenerate 2-form."])
    ws2 = wb.create_sheet("Flashcards")
    ws2.append(["Front", "Back"])
    ws2.append(["State Liouville theorem", "Phase space volume is invariant."])
    buf = io.BytesIO()
    wb.save(buf)
    res = preview_import(buf.getvalue(), "multitab.xlsx")
    assert res["errors"] == []
    assert len(res["questions"]) == 3
