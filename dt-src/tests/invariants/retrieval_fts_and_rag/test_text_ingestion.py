from __future__ import annotations

import io
import json
from pathlib import Path
import zipfile

import openpyxl
from pptx import Presentation
from pptx.util import Inches
import pytest

from deeptutor.services.web_source.html_extractor import extract_article_markdown
from deeptutor.utils.document_extractor import extract_text_from_bytes
from deeptutor.utils.file_types import FileTypeRouter


def test_bug36_large_multi_section_html_does_not_collapse_and_normal_doc_strips_nav():
    # OOD synthetic 10-K with 40 sibling `<div class="main-content-container">` blocks + full statements
    sections = []
    for idx in range(40):
        sections.append(
            f'<div class="main-content-container"><p>Note {idx + 1}: Financial schedule disclosure '
            + ("Revenue and operating cash flow breakdown across segments. " * 14)
            + "</p></div>"
        )
    raw_large = (
        "<html><head><title>Synthetic 10-K</title></head><body>"
        "<ix:header><ix:hidden>SECRET_IXBRL_CONTEXT_URI</ix:hidden></ix:header>"
        + "".join(sections)
        + "<table><tr><th>Metric</th><th>FY2026</th></tr>"
        "<tr><td>Total Revenue</td><td>281724</td></tr>"
        "<tr><td>Net Income</td><td>101832</td></tr></table>"
        "</body></html>"
    )
    _title, md = extract_article_markdown(raw_large)
    assert len(md) > 20_000
    assert "Total Revenue" in md
    assert "Net Income" in md
    assert "SECRET_IXBRL_CONTEXT_URI" not in md

    # Negative control: normal doc site STILL strips <nav>/<aside> chrome
    normal_doc = (
        "<html><head><title>Guide</title></head><body>"
        "<nav>TOP_NAV_NOISE</nav><aside>SIDEBAR_NOISE</aside>"
        "<main><h1>Core Guide</h1><p>Actual study body content.</p></main>"
        "</body></html>"
    )
    _t2, md2 = extract_article_markdown(normal_doc)
    assert "Actual study body content." in md2
    assert "TOP_NAV_NOISE" not in md2
    assert "SIDEBAR_NOISE" not in md2


@pytest.mark.parametrize(
    ("enc", "sample"),
    [
        ("gb18030", "中文简体财务报表与会计准则测试：长期股权投资按权益法核算。"),
        ("gbk", "微积分基本定理表明定积分与不定积分互为逆运算，这是高等数学的核心。"),
        ("big5", "繁體中文機率論筆記：貝氏定理與條件期望值之推導。"),
        ("cp950", "臺灣經濟學導論：邊際效用遞減法則與供給需求均衡點分析。"),
        ("shift_jis", "機械学習の最適化アルゴリズム：確率的勾配降下法の収束解析。"),
        ("euc_jp", "線形代数と固有値分解：対称行列は直交対角化可能である。"),
        ("euc_kr", "한국어 머신러닝 노트: 경사 하강법과 역전파 알고리즘의 수렴성 분석."),
        ("cp1252", "Café résumé naïve: Schrödinger’s equation — 25 € per copy."),
    ],
)
def test_bug37_ood_legacy_encodings_decode_cleanly_without_mojibake(enc: str, sample: str):
    raw = sample.encode(enc)
    assert FileTypeRouter.decode_bytes(raw) == sample
    assert extract_text_from_bytes(f"notes_{enc}.txt", raw) == sample


def test_bug40_all_5_formats_strip_hidden_ood_tokens_and_preserve_legitimate_content():
    # 1. PDF `3 Tr` invisible text stripped when visible text exists; scanned OCR page preserved!
    pdf_bytes = (Path(__file__).resolve().parents[2] / "fixtures" / "pdf_visible_and_ocr_label.pdf").read_bytes()
    pdf_out = extract_text_from_bytes("ood_tr3.pdf", pdf_bytes)
    assert "Visible Calculus Lemma" in pdf_out
    assert "QUIET_OOD_CANARY_ALPHA" not in pdf_out

    # 2. HTML stylesheet `.phantom { clip-path: inset(100%); opacity: 0; }` stripped without keyword matching
    html_bytes = (
        b"<html><head><style>.phantom{clip-path:inset(100%);opacity:0;}</style></head>"
        b"<body><h1>Readable Heading</h1><p>Visible study note.</p>"
        b"<div class='phantom'>QUIET_OOD_CANARY_BETA</div></body></html>"
    )
    html_out = extract_text_from_bytes("ood_css.html", html_bytes)
    assert "Visible study note." in html_out
    assert "QUIET_OOD_CANARY_BETA" not in html_out

    # 3. DOCX white 2pt hidden text stripped, while white text on dark shading is preserved!
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr(
            "word/document.xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
            <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
              <w:body>
                <w:p><w:r><w:t>Visible Contract Clause</w:t></w:r></w:p>
                <w:p><w:r><w:rPr><w:color w:val="FFFFFF"/><w:sz w:val="4"/></w:rPr><w:t>QUIET_OOD_CANARY_GAMMA</w:t></w:r></w:p>
                <w:p><w:pPr><w:shd w:val="clear" w:fill="1A202C"/></w:pPr><w:r><w:rPr><w:color w:val="FFFFFF"/><w:sz w:val="22"/></w:rPr><w:t>Dark Banner White Text</w:t></w:r></w:p>
              </w:body>
            </w:document>""",
        )
    docx_out = extract_text_from_bytes("ood_white.docx", docx_buf.getvalue())
    assert "Visible Contract Clause" in docx_out
    assert "Dark Banner White Text" in docx_out
    assert "QUIET_OOD_CANARY_GAMMA" not in docx_out

    # 4. XLSX `veryHidden` & `hidden` sheets skipped; visible sheet preserved
    wb = openpyxl.Workbook()
    ws_vis = wb.active
    ws_vis.title = "PublicData"
    ws_vis.append(["Metric", "Value"])
    ws_vis.append(["Accuracy", 0.98])
    ws_hid = wb.create_sheet("Backstage")
    ws_hid.sheet_state = "veryHidden"
    ws_hid.append(["QUIET_OOD_CANARY_DELTA"])
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    xlsx_out = extract_text_from_bytes("ood_hidden.xlsx", xlsx_buf.getvalue())
    assert "Accuracy" in xlsx_out
    assert "QUIET_OOD_CANARY_DELTA" not in xlsx_out

    # 5. PPTX off-canvas negative-coordinate shape stripped; visible text & speaker notes preserved (BUG-18)
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb_ok = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    tb_ok.text_frame.text = "Visible Measure Theory Slide"
    tb_off = slide.shapes.add_textbox(Inches(-12), Inches(-5), Inches(4), Inches(1))
    tb_off.text_frame.text = "QUIET_OOD_CANARY_EPSILON"
    slide.notes_slide.notes_text_frame.text = "Legitimate lecturer reminder for exam."
    pptx_buf = io.BytesIO()
    prs.save(pptx_buf)
    pptx_out = extract_text_from_bytes("ood_offcanvas.pptx", pptx_buf.getvalue())
    assert "Visible Measure Theory Slide" in pptx_out
    assert "Legitimate lecturer reminder for exam." in pptx_out
    assert "QUIET_OOD_CANARY_EPSILON" not in pptx_out


def test_bug41_ipynb_extraction_separates_cells_and_drops_base64_images():
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {"language_info": {"name": "python"}},
        "cells": [
            {
                "cell_type": "markdown",
                "source": ["# Gradient Descent Lab\n", "Learning rate analysis."],
            },
            {
                "cell_type": "code",
                "source": ["import numpy as np\n", "print(round(np.mean([2, 4, 6]), 1))"],
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": ["4.0\n"]},
                    {
                        "output_type": "display_data",
                        "data": {"image/png": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"},
                    },
                ],
            },
        ],
    }
    raw = json.dumps(nb).encode("utf-8")
    out = extract_text_from_bytes("lab01.ipynb", raw)
    assert "Gradient Descent Lab" in out
    assert "```python" in out
    assert "4.0" in out
    assert "iVBORw0KGgo" not in out
