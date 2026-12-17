"""Regression tests for Track A (zero-conflict K12 exam breakdown & tutoring P0 fixes).

Covers:
1. btw_service: reasoning truncation detection + 8192-token rescue + K12 method/grade firewall.
2. vision_ocr: paper-specific OCR prompt (forbid correcting student errors, no figure fabrication,
   two-column order) + 200 DPI rendering for material_kind='paper'.
3. document_images: DOCX OOXML w:vertAlign superscript/subscript preservation + inline MathType
   WMF/OLE placeholder & skipped_vector accounting.
4. reading router: direct single/multi-photo (.jpg/.png/.webp) upload auto-bundled into multi-page PDF.
"""

from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
import zipfile

from fastapi import BackgroundTasks, HTTPException, UploadFile
from PIL import Image
import pytest

from deeptutor.api.routers import reading as reading_router
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.vision_ocr import (
    DEFAULT_RENDER_DPI,
    PAPER_RENDER_DPI,
    _vision_prompts,
    ocr_pdf_page,
)
from deeptutor.services.session import btw_service
from deeptutor.utils.document_images import extract_docx_rich


def _make_image_bytes(fmt: str = "JPEG", size: tuple[int, int] = (240, 320), color=(240, 240, 240)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", size, color + ((255,) if fmt == "PNG" else ()))
    img.save(buf, format=fmt)
    img.close()
    return buf.getvalue()


def _make_blank_scan_pdf(path: Path, pages: int = 1) -> Path:
    imgs = [Image.new("RGB", (300, 400), (255, 255, 255)) for _ in range(pages)]
    try:
        imgs[0].save(path, "PDF", resolution=150.0, save_all=True, append_images=imgs[1:])
    finally:
        for im in imgs:
            im.close()
    return path


def _make_docx_bytes(document_xml: str, rels_xml: str = "", extra_files: dict[str, bytes] | None = None) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))
        if rels_xml:
            zf.writestr("word/_rels/document.xml.rels", rels_xml.encode("utf-8"))
        for name, raw in (extra_files or {}).items():
            zf.writestr(name, raw)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# A1: /btw truncation rescue + K12 pedagogy firewall
# ---------------------------------------------------------------------------


def test_a1_truncation_detector_catches_mid_latex_cutoff_and_allows_clean_replies() -> None:
    # Exact Beijing Q26 live cutoff observed on DeepSeek-V4.1-Flash
    assert btw_service._looks_truncated_btw_reply(
        "分类：\n- $a>0$ 只在 $[3,5]$ 碰一次，需 $12a\\ge4$，即  \n  $$a\\ge \\"
    ) is True
    assert btw_service._looks_truncated_btw_reply(r"公式为 \[x^2 + 1 = 0") is True
    assert btw_service._looks_truncated_btw_reply(r"其中 \(x = \frac{1}{2") is True
    assert btw_service._looks_truncated_btw_reply(r"化简得 \frac{a") is True
    assert btw_service._looks_truncated_btw_reply("") is True

    # Healthy replies with balanced KaTeX or escaped currency dollars must NOT trigger retry
    assert btw_service._looks_truncated_btw_reply(
        "最终答案：$a\\ge \\frac{1}{3}$ 或 $a=-1$ 或 $a<-\\frac{4}{3}$。"
    ) is False
    assert btw_service._looks_truncated_btw_reply(
        r"规范算：\[Q = cm\Delta t = 2.1\times10^4\text{J}\]，每克吸收 \(210\text{J/g}\)。"
    ) is False
    assert btw_service._looks_truncated_btw_reply("单价是 \\$12，共需 \\$24。") is False


def test_a1_call_btw_llm_retries_with_expanded_budget_on_reasoning_truncation(monkeypatch) -> None:
    calls: list[dict] = []

    async def fake_complete(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return "分类：$a>0$ 得\n$$a\\ge \\"
        return "分类：$a>0$ 得 $a\\ge \\frac{1}{3}$；$a<0$ 得 $a=-1$ 或 $a<-\\frac{4}{3}$。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)
    monkeypatch.setattr(
        btw_service,
        "_resolve_btw_generation_budget",
        lambda **_: (4096, 45.0, "medium", True),
    )

    out = asyncio.run(btw_service._call_btw_llm("sys", "usr"))
    assert len(calls) == 2
    assert calls[0]["max_tokens"] == 4096
    assert calls[1]["max_tokens"] >= 8192
    assert "a=-1" in out and not btw_service._looks_truncated_btw_reply(out)


def test_a1_call_btw_llm_does_not_retry_when_first_reply_is_complete(monkeypatch) -> None:
    calls: list[dict] = []

    async def fake_complete(**kwargs):
        calls.append(kwargs)
        return "解得 $x=18$，检验 $36-18=18$ 成立。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)
    monkeypatch.setattr(
        btw_service,
        "_resolve_btw_generation_budget",
        lambda **_: (4096, 45.0, "medium", True),
    )

    out = asyncio.run(btw_service._call_btw_llm("sys", "usr"))
    assert len(calls) == 1
    assert "x=18" in out


def test_a1_btw_system_prompt_enforces_method_constraints_and_grade_firewall() -> None:
    zh_prompt = btw_service._build_system_prompt(language="zh", page_num=None, guard_active=False)
    assert "语义波" in zh_prompt
    assert "列方程" in zh_prompt
    assert "不超纲" in zh_prompt
    assert "加 $x$" in zh_prompt

    en_prompt = btw_service._build_system_prompt(language="en", page_num=None, guard_active=False)
    assert "Semantic Wave" in en_prompt
    assert "method constraints" in en_prompt
    assert "grade-level" in en_prompt


# ---------------------------------------------------------------------------
# A2: Exam-paper-aware Vision OCR prompt & 200 DPI
# ---------------------------------------------------------------------------


def test_a2_paper_vision_prompts_forbid_correcting_student_errors_and_figure_hallucination() -> None:
    sys_paper, usr_paper = _vision_prompts(is_crop=False, language="zh", is_paper=True)
    assert "严禁替学生改错" in sys_paper
    assert "【学生手写】" in sys_paper
    assert "纯图禁止脑补" in sys_paper
    assert "双栏" in sys_paper
    assert "切勿替学生改错" in usr_paper

    sys_gen, _ = _vision_prompts(is_crop=False, language="zh", is_paper=False)
    assert "学术教材与论文" in sys_gen


def test_a2_ocr_pdf_page_uses_paper_prompt_and_200_dpi_for_paper_materials(tmp_path: Path, monkeypatch) -> None:
    store = ReadingStore(tmp_path / "reading")
    pdf_path = _make_blank_scan_pdf(tmp_path / "grade7_exam.pdf", pages=1)
    paper_manifest = store.ingest(pdf_path, material_kind="paper", classification_source="user")

    seen_dpi: list[int] = []
    seen_prompts: list[tuple[str, str]] = []

    from deeptutor.reading import vision_ocr as v_mod

    real_render = v_mod.render_pdf_page_png

    def spy_render(path, locator, *, bbox=None, dpi=DEFAULT_RENDER_DPI):
        seen_dpi.append(dpi)
        return real_render(path, locator, bbox=bbox, dpi=dpi)

    async def fake_vlm(png_bytes: bytes, sys_p: str, usr_p: str):
        seen_prompts.append((sys_p, usr_p))
        return "1. 解方程：$36 - x = 18$\n【学生手写】解：36 - x + 36 = 18 + 36, x = 54", "mock-vlm"

    monkeypatch.setattr(v_mod, "render_pdf_page_png", spy_render)

    res = asyncio.run(
        ocr_pdf_page(
            store,
            paper_manifest.material_id,
            1,
            force=True,
            language="zh",
            mode="vlm",
            vision_caller=fake_vlm,
        )
    )
    assert res["ok"] is True
    assert seen_dpi == [PAPER_RENDER_DPI]
    assert "严禁替学生改错" in seen_prompts[0][0]


# ---------------------------------------------------------------------------
# A3: DOCX vertAlign superscript/subscript & MathType WMF/OLE guard
# ---------------------------------------------------------------------------


def test_a3_docx_preserves_vertalign_superscript_and_subscript() -> None:
    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body>
        <w:p>
          <w:r><w:t>钢的密度是7.9×10</w:t></w:r>
          <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>3</w:t></w:r>
          <w:r><w:t> kg/m</w:t></w:r>
          <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>3</w:t></w:r>
          <w:r><w:t>，化学式 H</w:t></w:r>
          <w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>2</w:t></w:r>
          <w:r><w:t>O，代数式 x</w:t></w:r>
          <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>a-3</w:t></w:r>
          <w:r><w:t> 与 m</w:t></w:r>
          <w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>水</w:t></w:r>
        </w:p>
      </w:body>
    </w:document>"""
    rich = extract_docx_rich(_make_docx_bytes(doc_xml))
    assert len(rich.paragraphs) == 1
    line = rich.paragraphs[0]
    assert "7.9×10³ kg/m³" in line
    assert "H₂O" in line
    assert "x^{a-3}" in line
    assert "m_{水}" in line


def test_a3_docx_marks_mathtype_wmf_ole_inline_and_reports_skipped_vector() -> None:
    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document
      xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
      xmlns:v="urn:schemas-microsoft-com:vml"
      xmlns:o="urn:schemas-microsoft-com:office:office"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        <w:p>
          <w:r><w:t>1. 节约水5吨记作</w:t></w:r>
          <w:r>
            <w:object>
              <v:shape id="_x0000_i1025"><v:imagedata r:id="rId10" o:title=""/></v:shape>
              <o:OLEObject Type="Embed" ProgID="Equation.DSMT4" r:id="rId11"/>
            </w:object>
          </w:r>
          <w:r><w:t>吨。</w:t></w:r>
        </w:p>
      </w:body>
    </w:document>"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId10" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.wmf"/>
      <Relationship Id="rId11" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject" Target="embeddings/oleObject1.bin"/>
    </Relationships>"""
    raw = _make_docx_bytes(
        doc_xml,
        rels_xml=rels_xml,
        extra_files={"word/media/image1.wmf": b"\xd7\xcd\xc6\x9a" + b"\x00" * 32},
    )
    rich = extract_docx_rich(raw)
    assert rich.paragraphs == ("1. 节约水5吨记作[公式/矢量图未解析]吨。",)
    assert rich.collection.skipped_vector == 1
    note = rich.collection.summary_note()
    assert "1 张矢量图(EMF/WMF)未提取" in note
    assert "MathType" in note


# ---------------------------------------------------------------------------
# A4: Direct phone-photo upload auto-bundled to multi-page PDF
# ---------------------------------------------------------------------------


def test_a4_upload_material_accepts_single_and_multi_exam_photos_and_rejects_corrupt(
    tmp_path: Path, monkeypatch
) -> None:
    store = ReadingStore(tmp_path / "reading")
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    catalog = ReadingCatalogStore(tmp_path / "reading" / "catalog.sqlite3")
    monkeypatch.setattr(reading_router, "_store", lambda: store)
    monkeypatch.setattr(reading_router, "_catalog", lambda: catalog)

    # 1. Single JPG photo upload via `file=`
    single_jpg = UploadFile(BytesIO(_make_image_bytes("JPEG")), filename="grade7_p1.jpg")
    detail1 = asyncio.run(
        reading_router.upload_material(
            BackgroundTasks(),
            single_jpg,
            reuse=False,
            material_kind="paper",
            material_kind_form=None,
        )
    )
    assert detail1.render_mode == "pdf"
    assert detail1.unit_count == 1
    assert detail1.filename == "grade7_p1.pdf"
    assert detail1.scan_empty_pages == [1]
    assert detail1.material_kind == "paper"

    # 2. Multi-page phone exam photo upload (3 pages via `files=`)
    photos = [
        UploadFile(BytesIO(_make_image_bytes("JPEG", color=(250, 250, 245))), filename="exam_p1.jpg"),
        UploadFile(BytesIO(_make_image_bytes("PNG", color=(245, 250, 250))), filename="exam_p2.png"),
        UploadFile(BytesIO(_make_image_bytes("JPEG", color=(245, 245, 250))), filename="exam_p3.jpeg"),
    ]
    detail3 = asyncio.run(
        reading_router.upload_material(
            BackgroundTasks(),
            None,
            reuse=False,
            material_kind="paper",
            material_kind_form=None,
            files=photos,
        )
    )
    assert detail3.render_mode == "pdf"
    assert detail3.unit_count == 3
    assert detail3.filename == "exam_p1.pdf"
    assert detail3.scan_empty_pages == [1, 2, 3]
    assert detail3.material_kind == "paper"

    # 3. Corrupted fake .jpg bytes must fail cleanly with 400
    bad_jpg = UploadFile(BytesIO(b"NOT_A_REAL_JPEG"), filename="fake.jpg")
    with pytest.raises(HTTPException) as exc_bad:
        asyncio.run(
            reading_router.upload_material(
                BackgroundTasks(),
                bad_jpg,
                reuse=False,
                material_kind="paper",
                material_kind_form=None,
            )
        )
    assert exc_bad.value.status_code == 400

    # 4. Mixed non-image multi-file upload must fail cleanly with 400
    mixed = [
        UploadFile(BytesIO(_make_image_bytes("JPEG")), filename="p1.jpg"),
        UploadFile(BytesIO(b"plain text"), filename="notes.txt"),
    ]
    with pytest.raises(HTTPException) as exc_mix:
        asyncio.run(
            reading_router.upload_material(
                BackgroundTasks(),
                None,
                reuse=False,
                material_kind="paper",
                material_kind_form=None,
                files=mixed,
            )
        )
    assert exc_mix.value.status_code == 400
