"""Track T1 regression tests: offline formula OCR, zero-SSRF Umi-OCR, region_patches B1, & j_math/u01 A1."""

from __future__ import annotations

import ast
import asyncio
import base64
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from typing import Any

import httpx
from PIL import Image
import pytest

from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.reading.formula_repair import heal_page_formulas
from deeptutor.reading.ink_lasso_ai import analyze_ink_lasso
from deeptutor.reading.region_patches import (
    _detect_multicolumn_tables,
    detect_and_list_page_patches,
    detect_page_low_confidence_regions,
    refine_region_patch,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.vision_ocr import ocr_pdf_page
from deeptutor.runtime.heavy_engine_mutex import (
    get_heavy_engine_mutex,
    reset_heavy_engine_mutex,
)
from deeptutor.runtime.resource_guard import CRITICAL, NORMAL, ResourceGuard
from deeptutor.services.ocr import formula_onnx, umi_ocr
from deeptutor.services.ocr.formula_onnx import (
    balance_math_delimiters,
    is_local_formula_ocr_available,
    recognize_formula_png,
    unload_formula_onnx_engine,
)
from deeptutor.services.ocr.umi_ocr import (
    clear_umi_ocr_probe_cache,
    extract_ocr_markdown,
    get_ocr_capabilities,
    probe_umi_ocr,
    recognize_image_via_umi_ocr,
    validate_umi_ocr_url,
)
from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
    grade_subjective_submission,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.wiki.ingest import ExternalWikiClipInput
from tests._pdf_fixtures import PdfFixture


def _make_png_bytes(width: int = 160, height: int = 60, color: tuple[int, int, int] = (255, 255, 255)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_clean_2col_accounting_tables_pdf(path: Path) -> Path:
    """Simulate clean native 2-column tables (ASCII-safe for PdfFixture) with zero corruption."""
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((60, 70), "(2) Main Accounting Subjects", fontsize=11)
        p.text((60, 92), "Table 7-3: Asset vs Liability Accounts", fontsize=11)
        p.draw_line((60, 108), (535, 108))
        p.draw_line((60, 132), (535, 132))
        p.draw_line((60, 190), (535, 190))
        p.text((70, 122), "Category", fontsize=10)
        p.text((310, 122), "Balance Side", fontsize=10)
        p.text((70, 152), "Accounts Receivable", fontsize=10)
        p.text((310, 152), "Debit", fontsize=10)
        p.text((70, 174), "Accounts Payable", fontsize=10)
        p.text((310, 174), "Credit", fontsize=10)

        p.text((60, 260), "(3) Period Expense Breakdown", fontsize=11)
        p.text((60, 282), "Table 7-4: Operating Expenses", fontsize=11)
        p.draw_line((60, 298), (535, 298))
        p.draw_line((60, 322), (535, 322))
        p.draw_line((60, 380), (535, 380))
        p.text((70, 312), "Expense Item", fontsize=10)
        p.text((310, 312), "Scope", fontsize=10)
        p.text((70, 342), "Admin Expense", fontsize=10)
        p.text((310, 342), "Management Dept", fontsize=10)
        p.text((70, 364), "Finance Expense", fontsize=10)
        p.text((310, 364), "Interest Cost", fontsize=10)
        doc.save(path)
    return path


def _make_two_corrupted_tables_pdf(path: Path) -> Path:
    """Two separate corrupted tables with ASCII caption break (<0.10 gap) and >=0.10 gap."""
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((60, 70), "Table 7-3: Corrupted Table Sample", fontsize=11)
        p.draw_line((60, 90), (535, 90))
        p.draw_line((60, 115), (535, 115))
        p.draw_line((60, 165), (535, 165))
        p.text((70, 105), "Metric", fontsize=10)
        p.text((310, 105), "Value", fontsize=10)
        p.text((70, 140), "Variance (cid:42) (cid:43)", fontsize=10)
        p.text((310, 140), "12.5", fontsize=10)

        # Intervening Table 7-4 caption within 0.08 page height -> MUST force cluster break!
        p.text((60, 195), "(3) Second Independent Table", fontsize=11)
        p.text((60, 215), "Table 7-4: Second Corrupted Table", fontsize=11)
        p.draw_line((60, 232), (535, 232))
        p.draw_line((60, 256), (535, 256))
        p.draw_line((60, 305), (535, 305))
        p.text((70, 246), "Item", fontsize=10)
        p.text((310, 246), "Error", fontsize=10)
        p.text((70, 280), "Mean (cid:99) (cid:100)", fontsize=10)
        p.text((310, 280), "0.03", fontsize=10)
        doc.save(path)
    return path


# ---------------------------------------------------------------------------
# 1. Headless & Lazy-Import Guardrails
# ---------------------------------------------------------------------------


def test_ocr_modules_headless_and_zero_heavy_top_level_imports() -> None:
    banned_top = {
        "onnxruntime",
        "PIL",
        "numpy",
        "torch",
        "sympy",
        "mpmath",
        "pypdfium2",
        "jsonschema",
        "fastapi",
        "starlette",
        "electron",
    }
    for mod_path in (
        Path(formula_onnx.__file__),
        Path(umi_ocr.__file__),
    ):
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        top_imports: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_imports.add(alias.name.split(".")[0])
                    assert not alias.name.startswith("deeptutor.api"), f"{mod_path.name} imported deeptutor.api"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_imports.add(node.module.split(".")[0])
                assert not node.module.startswith("deeptutor.api"), f"{mod_path.name} imported deeptutor.api"
        overlap = top_imports & banned_top
        assert not overlap, f"{mod_path.name} has banned top-level imports: {overlap}"


# ---------------------------------------------------------------------------
# 2. Umi-OCR Zero-SSRF Matrix, Probe Caching & Extract Routing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "https://127.0.0.1:1224",
        "file:///etc/passwd",
        "ftp://127.0.0.1:1224",
        "http://user:pass@127.0.0.1:1224",
        "http://user@localhost:1224",
        "http://0.0.0.0:1224",
        "http://192.168.1.10:1224",
        "http://10.0.0.5:1224",
        "http://172.16.0.1:1224",
        "http://169.254.169.254:1224",
        "http://8.8.8.8:1224",
        "http://127.0.0.1.evil.com:1224",
        "http://evil.localhost:1224",
        "http://127.0.0.1:1224/api",
        "http://127.0.0.1:1224?next=http://evil.com",
        "http://127.0.0.1:1224#frag",
    ],
)
def test_umi_ocr_ssrf_guard_rejects_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_umi_ocr_url(bad_url)


def test_umi_ocr_ssrf_guard_accepts_loopback_and_rejects_poisoned_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert validate_umi_ocr_url("http://127.0.0.1:1224") == "http://127.0.0.1:1224"
    assert validate_umi_ocr_url("http://localhost:1224") == "http://localhost:1224"
    assert validate_umi_ocr_url("http://[::1]:1224") == "http://[::1]:1224"

    # DNS poisoning / rebinding where localhost resolves to a non-loopback IP MUST fail closed
    def poisoned_getaddrinfo(_host: str, _port: int, **_kwargs: Any) -> list[Any]:
        return [(2, 1, 6, "", ("192.168.1.88", 1224))]

    monkeypatch.setattr(umi_ocr.socket, "getaddrinfo", poisoned_getaddrinfo)
    with pytest.raises(ValueError, match="non-loopback"):
        validate_umi_ocr_url("http://localhost:1224")


def test_umi_ocr_probe_cache_redirect_rejection_and_extract_wiki_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_umi_ocr_probe_cache()
    monkeypatch.setenv("HTTP_PROXY", "http://192.168.99.99:8888")
    monkeypatch.setenv("HTTPS_PROXY", "http://192.168.99.99:8888")
    monkeypatch.delenv("LUCERN_UMI_OCR_URL", raising=False)

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.url.path == "/api/ocr/get_options":
            return httpx.Response(200, json={"code": 100, "data": {}})
        if request.url.path == "/api/ocr":
            return httpx.Response(
                200,
                json={
                    "code": 100,
                    "data": [
                        {"text": "第二行内容", "box": [[10, 40], [120, 40], [120, 58], [10, 58]]},
                        {"text": "第一行标题", "box": [[10, 10], [140, 10], [140, 28], [10, 28]]},
                    ],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    probe_ok = asyncio.run(probe_umi_ocr(force=True, transport=transport))
    assert probe_ok["available"] is True
    assert probe_ok["url"] == "http://127.0.0.1:1224"

    # Reject 302 redirects (follow_redirects=False)
    redirect_transport = httpx.MockTransport(
        lambda _req: httpx.Response(302, headers={"Location": "http://169.254.169.254/latest"})
    )
    probe_redir = asyncio.run(probe_umi_ocr(force=True, transport=redirect_transport))
    assert probe_redir["available"] is False
    assert probe_redir["reason"] == "redirect_rejected"

    ocr_redir = asyncio.run(recognize_image_via_umi_ocr(_make_png_bytes(), transport=redirect_transport))
    assert ocr_redir["ok"] is False
    assert ocr_redir["reason"] == "redirect_rejected"

    # Normal OCR sorts blocks top-to-bottom
    ocr_ok = asyncio.run(recognize_image_via_umi_ocr(_make_png_bytes(), transport=transport))
    assert ocr_ok["ok"] is True
    assert ocr_ok["markdown"].splitlines()[0] == "第一行标题"
    assert "第二行内容" in ocr_ok["markdown"]

    # 30s TTL cache test
    probe_count = 0

    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            assert kwargs.get("trust_env") is False
            assert kwargs.get("follow_redirects") is False

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            nonlocal probe_count
            probe_count += 1
            return httpx.Response(200, json={"code": 100})

    monkeypatch.setattr(umi_ocr.httpx, "AsyncClient", _FakeAsyncClient)
    clear_umi_ocr_probe_cache()
    p1 = asyncio.run(probe_umi_ocr())
    p2 = asyncio.run(probe_umi_ocr())
    assert p1["available"] is True and p2["available"] is True
    assert probe_count == 1
    _p3 = asyncio.run(probe_umi_ocr(force=True))
    assert probe_count == 2

    # extract_ocr_markdown + wiki_ingest_payload alignment
    monkeypatch.setattr(umi_ocr, "is_local_formula_ocr_available", lambda: False)

    async def fake_umi_recog(_png: bytes, **_kw: Any) -> dict[str, Any]:
        return {"ok": True, "markdown": "牛顿第二定律 $F=ma$", "text": "牛顿第二定律 $F=ma$", "latex": "", "engine": "umi_ocr", "elapsed_ms": 12.0}

    monkeypatch.setattr(umi_ocr, "recognize_image_via_umi_ocr", fake_umi_recog)
    extracted = asyncio.run(
        extract_ocr_markdown(
            _make_png_bytes(),
            mode="text",
            material_id="mat_phys_01",
            page_1based=7,
            bbox_norm=[0.1, 0.2, 0.8, 0.4],
            title="牛顿定律",
        )
    )
    assert extracted["ok"] is True
    assert extracted["engine"] == "umi_ocr"
    wiki_payload = extracted["wiki_ingest_payload"]
    assert wiki_payload["source_kind"] == "umi_ocr"
    assert wiki_payload["mutates_verified_mastered"] is False
    assert wiki_payload["mutates_fsrs"] is False
    clip_obj = ExternalWikiClipInput(
        source_kind=wiki_payload["source_kind"],
        idempotency_key=wiki_payload["idempotency_key"],
        title=wiki_payload["title"],
        excerpt_markdown=wiki_payload["excerpt_markdown"],
        material_id=wiki_payload["material_id"],
        page_1based=wiki_payload["page_1based"],
        bbox_norm=wiki_payload["bbox_norm"],
        fallback_quote=wiki_payload["fallback_quote"],
        metadata=wiki_payload["metadata"],
    )
    assert clip_obj.metadata["mutates_verified_mastered"] is False
    assert clip_obj.metadata["mutates_fsrs"] is False


# ---------------------------------------------------------------------------
# 3. Formula ONNX Lifecycle, Delimiters, Alias, Mutex & ResourceGuard
# ---------------------------------------------------------------------------


def test_formula_onnx_missing_pack_delimiters_and_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unload_formula_onnx_engine()
    reset_heavy_engine_mutex()

    # Point at empty dir -> must return False / pack_not_installed without FileNotFoundError
    # The simulated engine below needs the runtime-present branch even on lean CI hosts.
    monkeypatch.setattr(formula_onnx, "is_onnxruntime_available", lambda: True)
    empty_dir = tmp_path / "no_pack"
    monkeypatch.setenv("LUCERN_OCR_FORMULA_DIR", str(empty_dir))
    monkeypatch.setattr(formula_onnx, "_candidate_pack_dirs", lambda: [empty_dir])
    assert is_local_formula_ocr_available() is False
    miss = asyncio.run(recognize_formula_png(_make_png_bytes()))
    assert miss["ok"] is False
    assert miss["reason"] == "pack_not_installed"

    # Delimiter & brace balancing
    assert balance_math_delimiters(r"\frac{1}{2") == r"\frac{1}{2}"
    assert balance_math_delimiters(r"$x^2$ + $y") == r"$x^2$ +"
    assert balance_math_delimiters("x^2\x00\ufffd") == "x^2"

    # Create dummy artifacts under alias folder rapid-latex-ocr-onnx-v1
    alias_dir = tmp_path / "model_cache" / "ocr" / "rapid-latex-ocr-onnx-v1"
    alias_dir.mkdir(parents=True)
    for fname in ("encoder.onnx", "decoder.onnx", "tokenizer.json"):
        (alias_dir / fname).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(formula_onnx, "_candidate_pack_dirs", lambda: [alias_dir])
    assert is_local_formula_ocr_available() is True

    # Invalid image rejected gracefully
    bad_img = asyncio.run(recognize_formula_png(b"not-a-png"))
    assert bad_img["ok"] is False
    assert bad_img["reason"] == "invalid_image"

    # Mock runtime load + mutex eviction + ResourceGuard CRITICAL + pack unload hook
    rt = formula_onnx._RUNTIME
    unloaded_calls = 0
    orig_unload = rt.unload

    def tracked_unload() -> None:
        nonlocal unloaded_calls
        unloaded_calls += 1
        orig_unload()

    monkeypatch.setattr(rt, "unload", tracked_unload)

    def fake_ensure_loaded(_artifacts: dict[str, Path]) -> None:
        rt._encoder_sess = object()
        rt._decoder_sess = object()

    monkeypatch.setattr(rt, "_ensure_loaded_sync", fake_ensure_loaded)
    monkeypatch.setattr(rt, "_infer_sync", lambda _t, _d: r"\frac { 1 } { 2 } x ^ { 2 }")

    ok_res = asyncio.run(recognize_formula_png(_make_png_bytes()))
    assert ok_res["ok"] is True
    assert ok_res["latex"] == r"\frac{1}{2} x^{2}"
    assert ok_res["markdown"] == r"$$\frac{1}{2} x^{2}$$"
    assert ok_res["engine"] == "rapid_latex_onnx"
    assert rt.is_loaded is True
    assert get_heavy_engine_mutex().current_owner() == "local_formula_ocr"

    # Heavy engine mutex eviction callback unloads formula_onnx
    async def _evict_via_mutex() -> None:
        await get_heavy_engine_mutex().acquire("local_asr_sensevoice", 450, lambda: None)

    asyncio.run(_evict_via_mutex())
    assert rt.is_loaded is False
    assert unloaded_calls >= 1

    # ResourceGuard transition to CRITICAL unloads formula_onnx
    rt._encoder_sess = object()
    rt._decoder_sess = object()
    guard = ResourceGuard(enter_hold_s=0.0, exit_hold_s=0.0)
    guard.add_transition_callback(rt._on_resource_level_change)
    guard.trigger_external_pressure(CRITICAL)
    assert rt.is_loaded is False
    guard.trigger_external_pressure(NORMAL)

    # 1-arg pack unload hook compatibility (called by local_packs._invoke_unload_hooks)
    rt._encoder_sess = object()
    rt._decoder_sess = object()
    unload_formula_onnx_engine("ocr-umi-rapid-v1")
    assert rt.is_loaded is False


# ---------------------------------------------------------------------------
# 4. Hotfix B1: region_patches 0-FP, No-Merge, Real Corruption, Timeout Return
# ---------------------------------------------------------------------------


def test_region_patches_clean_2col_zero_fp_no_merge_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReadingStore(tmp_path / "reading")

    # (a) Clean native 2-col tables (表7-3 + 表7-4) MUST emit 0 patches!
    clean_pdf = _make_clean_2col_accounting_tables_pdf(tmp_path / "clean_tables.pdf")
    m_clean = store.ingest(clean_pdf, filename="clean_tables.pdf")
    clean_regions = detect_page_low_confidence_regions(store, m_clean.material_id, 1)
    assert clean_regions == []
    listed_clean = detect_and_list_page_patches(store, m_clean.material_id, 1)
    assert listed_clean["patches"] == []

    # (b) Two corrupted tables separated by （三）/ 表7-4 MUST remain 2 separate boxes (never merged)
    corrupt_pdf = _make_two_corrupted_tables_pdf(tmp_path / "corrupt_tables.pdf")
    m_corrupt = store.ingest(corrupt_pdf, filename="corrupt_tables.pdf")
    corrupt_regions = detect_page_low_confidence_regions(store, m_corrupt.material_id, 1)
    table_regions = [r for r in corrupt_regions if r["region_kind"] == "table_multicolumn"]
    assert len(table_regions) == 2
    assert table_regions[0]["bbox"][3] < table_regions[1]["bbox"][1]
    assert (table_regions[0]["bbox"][3] - table_regions[0]["bbox"][1]) < 0.25
    assert (table_regions[1]["bbox"][3] - table_regions[1]["bbox"][1]) < 0.25

    # (c) refine_region_patch catches TimeoutError & provider Exception cleanly as structured response
    listed_corrupt = detect_and_list_page_patches(store, m_corrupt.material_id, 1)
    patch = listed_corrupt["patches"][0]
    monkeypatch.setattr(formula_onnx, "is_local_formula_ocr_available", lambda: False)

    async def timeout_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        raise asyncio.TimeoutError("upstream timed out")

    res_timeout = asyncio.run(
        refine_region_patch(
            store,
            m_corrupt.material_id,
            1,
            patch_id=patch["patch_id"],
            language="zh",
            vision_caller=timeout_vlm,
        )
    )
    assert res_timeout["ok"] is False
    assert res_timeout["vision_required"] is False
    assert res_timeout["reason"] == "timeout"
    assert res_timeout["patch"] is None
    assert "超时" in res_timeout["message"]

    async def error_vlm(_png: bytes, _s: str, _u: str) -> tuple[str, str]:
        raise RuntimeError("502 bad gateway")

    res_err = asyncio.run(
        refine_region_patch(
            store,
            m_corrupt.material_id,
            1,
            patch_id=patch["patch_id"],
            language="en",
            vision_caller=error_vlm,
        )
    )
    assert res_err["ok"] is False
    assert res_err["vision_required"] is False
    assert res_err["reason"] == "provider_error"
    assert "502 bad gateway" in res_err["detail"]
    assert res_err["patch"] is None

    # (d) Direct CJK Unicode block test for _detect_multicolumn_tables (（三）/ 表7-4 forced break & 0-FP)
    from types import SimpleNamespace

    def _blk(x0: float, y0: float, x1: float, y1: float, text: str) -> Any:
        return SimpleNamespace(bbox=SimpleNamespace(x0=x0, y0=y0, x1=x1, y1=y1), text=text)

    def _rule(x0: float, y0: float, x1: float, y1: float) -> dict[str, Any]:
        return {
            "stroked": True,
            "filled": False,
            "bbox": SimpleNamespace(x0=x0, y0=y0, x1=x1, y1=y1, width=x1 - x0, height=y1 - y0),
        }

    # Clean Chinese 2-column tables 表7-3 & 表7-4 -> 0 patches
    clean_cjk_blocks = [
        _blk(60, 80, 320, 95, "表7-3 资产类与负债类科目对照"),
        _blk(70, 115, 160, 128, "科目类别"),
        _blk(310, 115, 420, 128, "期末余额方向"),
        _blk(70, 145, 160, 158, "应收账款"),
        _blk(310, 145, 420, 158, "借方余额"),
        _blk(60, 195, 320, 210, "（三）成本费用明细表"),
        _blk(60, 215, 320, 228, "表7-4 期间费用分类表"),
        _blk(70, 240, 160, 252, "费用项目"),
        _blk(310, 240, 420, 252, "核算范围"),
    ]
    cjk_rules = [
        _rule(60, 105, 535, 106),
        _rule(60, 132, 535, 133),
        _rule(60, 170, 535, 171),
        _rule(60, 232, 535, 233),
        _rule(60, 256, 535, 257),
        _rule(60, 295, 535, 296),
    ]
    assert (
        _detect_multicolumn_tables(
            clean_cjk_blocks,
            {"paths": cjk_rules},
            {"bbox_overlap_ratio": 0.0, "horizontal_rule_ratio": 1.0},
            595.0,
            842.0,
        )
        == []
    )

    # Corrupted Chinese tables with small gap (<0.10) separated by （三）/ 表7-4 -> 2 separate patches
    corrupt_cjk_blocks = [
        _blk(60, 80, 320, 95, "表7-3 损坏表格"),
        _blk(70, 145, 200, 158, "方差 \ufffd\ufffd\ufffd"),
        _blk(60, 195, 320, 210, "（三）第二张独立表格"),
        _blk(60, 215, 320, 228, "表7-4 另一损坏表格"),
        _blk(70, 270, 200, 282, "均值 \ufffd\ufffd\ufffd"),
    ]
    cjk_patches = _detect_multicolumn_tables(
        corrupt_cjk_blocks,
        {"paths": cjk_rules},
        {"bbox_overlap_ratio": 0.0, "horizontal_rule_ratio": 1.0},
        595.0,
        842.0,
    )
    assert len(cjk_patches) == 2
    assert cjk_patches[0]["bbox"][3] < cjk_patches[1]["bbox"][1]

    # Gap >= 0.10 without caption break also stays separate
    gap_rules = [
        _rule(60, 100, 535, 101),
        _rule(60, 140, 535, 141),
        _rule(60, 280, 535, 281),
        _rule(60, 320, 535, 321),
    ]
    gap_blocks = [
        _blk(70, 115, 200, 128, "Row1 (cid:12) \ufffd\ufffd"),
        _blk(70, 295, 200, 308, "Row2 (cid:34) \ufffd\ufffd"),
    ]
    gap_patches = _detect_multicolumn_tables(
        gap_blocks,
        {"paths": gap_rules},
        {"bbox_overlap_ratio": 0.0, "horizontal_rule_ratio": 1.0},
        595.0,
        842.0,
    )
    assert len(gap_patches) == 2


# ---------------------------------------------------------------------------
# 5. Four Reading & Grading Offline Integrations
# ---------------------------------------------------------------------------


def test_four_offline_formula_integrations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReadingStore(tmp_path / "reading")
    with PdfFixture() as doc:
        p = doc.add_page(width=595, height=842)
        p.text((60, 100), "Formula: (cid:42) (cid:43) $$x^2 + \\frac{1}{", fontsize=12)
        pdf_path = tmp_path / "formula_page.pdf"
        doc.save(pdf_path)
    manifest = store.ingest(pdf_path, filename="formula_page.pdf")

    monkeypatch.setattr(formula_onnx, "is_local_formula_ocr_available", lambda: True)

    async def fake_recog(_png: bytes, **_kw: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "latex": r"\int_0^1 x^2 \, dx = \frac{1}{3}",
            "markdown": r"$$\int_0^1 x^2 \, dx = \frac{1}{3}$$",
            "engine": "rapid_latex_onnx",
            "elapsed_ms": 8.5,
        }

    async def _no_vlm_default(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(formula_onnx, "recognize_formula_png", fake_recog)
    monkeypatch.setattr("deeptutor.reading.vision_ocr._default_vision_call", _no_vlm_default)

    # 1) vision_ocr.py: mode="formula" succeeds with namespaced cache key, 0 VLM needed
    v_res = asyncio.run(
        ocr_pdf_page(
            store,
            manifest.material_id,
            1,
            bbox=[0.05, 0.05, 0.9, 0.25],
            mode="formula",
            apply_to_store=False,
        )
    )
    assert v_res["ok"] is True
    assert v_res["vision_required"] is False
    assert v_res["bbox_key"].startswith("formula_onnx:")
    assert v_res["model_used"] == "rapid_latex_onnx"

    # 2) formula_repair.py: Tier-1.5 runs before Tier-2 VLM and uses heal_onnx: prefix
    h_res = asyncio.run(
        heal_page_formulas(
            store,
            manifest.material_id,
            1,
            bbox=[0.05, 0.05, 0.9, 0.25],
            apply_to_store=False,
        )
    )
    assert h_res["ok"] is True
    assert h_res["tier"] == "tier1_5_formula_onnx"
    assert h_res["bbox_key"].startswith("heal_onnx:")

    # 3) ink_lasso_ai.py: transcribe + diagnose without VLM
    async def none_vlm(_png: bytes, _s: str, _u: str) -> None:
        return None

    async def fake_diag_recog(_png: bytes, **_kw: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "latex": "2x = 6\nx = 2",
            "markdown": "$$2x = 6\nx = 2$$",
            "engine": "rapid_latex_onnx",
            "elapsed_ms": 5.0,
        }

    monkeypatch.setattr(formula_onnx, "recognize_formula_png", fake_diag_recog)
    b64_png = base64.b64encode(_make_png_bytes()).decode("ascii")
    lasso_res = asyncio.run(
        analyze_ink_lasso(
            image_base64=b64_png,
            mode="diagnose",
            language="zh",
            subject_id="j_math",
            vision_caller=none_vlm,
        )
    )
    assert lasso_res["model_used"] == "local_formula_onnx"
    assert lasso_res["transcription_latex"] == "2x = 6\nx = 2"
    assert lasso_res["sympy_step_audit"] is not None

    # 4) rubric_and_staging.py: img_url without VLM hits l0_local_formula_onnx deterministic grade
    async def fake_grade_recog(_png: bytes, **_kw: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "latex": "42",
            "markdown": "$$42$$",
            "engine": "rapid_latex_onnx",
            "elapsed_ms": 4.0,
        }

    monkeypatch.setattr(formula_onnx, "recognize_formula_png", fake_grade_recog)
    sess_store = SQLiteSessionStore(tmp_path / "sessions.db")
    db_path = sess_store.db_path
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO notebook_entries
            (origin_ref, question_id, question, correct_answer, explanation, subject_id, knowledge_point_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1.0, 1.0)
            """,
            ("test_x1_ref", "test_x1_q1", "计算 $6 \\times 7$ 的值", "42", "直接相乘得 42", "j_math", "j_math.u01.t01.s1"),
        )
        entry_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    entry = {
        "id": entry_id,
        "question": "计算 $6 \\times 7$ 的值",
        "correct_answer": "42",
        "explanation": "直接相乘得 42",
        "subject_id": "j_math",
        "knowledge_point_id": "j_math.u01.t01.s1",
    }

    async def fail_llm(*_a: Any, **_kw: Any) -> None:
        from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
            RubricUnavailableError,
        )

        raise RubricUnavailableError("no vlm configured")

    monkeypatch.setattr(
        "deeptutor.services.practice.closed_loop_engine.rubric_and_staging._call_llm_json",
        fail_llm,
    )
    grade_res = asyncio.run(
        grade_subjective_submission(
            db_path,
            entry=entry,
            user_answer="",
            image_base64=b64_png,
            language="zh",
        )
    )
    assert grade_res["passed"] is True
    assert grade_res["vision_tier_used"] == "l0_local_formula_onnx"
    assert grade_res["grading_mode"] == "symbolic_verified"


# ---------------------------------------------------------------------------
# 6. Hotfix A1: j_math/u01.json .specs[14] & Full 121-Bank Hygiene Scan
# ---------------------------------------------------------------------------


def test_jmath_u01_spec14_and_all_121_banks_hygiene() -> None:
    import re

    get_atlas_registry.cache_clear()
    reg = get_atlas_registry()

    # Check all 50 seeds of j_math.u01.t05.s3
    seen_stems: set[str] = set()
    for seed in range(50):
        spec = reg.get_sub_kc_bank_spec("j_math.u01.t05.s3", seed=seed)
        assert spec is not None
        dumped = spec.model_dump_json()
        assert "round(" not in dumped
        assert "*10^" not in dumped
        assert "按 -" not in dumped
        assert "按 $-" not in dumped
        # The prompt now asks for 10a+n. Check both the rendered notation
        # and the computed answer against the actual number in each stem.
        assert r"a\times10^n" in spec.stem_zh and "10a+n" in spec.stem_zh
        match = re.search(r"\$(\d+)\$", spec.stem_zh)
        assert match is not None
        count = int(match.group(1))
        exponent = len(str(count)) - 1
        coefficient, remainder = divmod(10 * count, 10**exponent)
        assert not remainder and 10 <= coefficient < 100
        assert int(spec.final_answer) == coefficient + exponent
        seen_stems.add(spec.stem_zh)
    assert len(seen_stems) >= 20

    # Full-corpus regression across all 121 banks/**/*.json (~3,992-item pool)
    banks_root = Path(reg._banks_root)
    bank_files = sorted(banks_root.rglob("*.json"))
    assert len(bank_files) >= 120

    offenders: list[tuple[str, str, list[str]]] = []
    checked_specs = 0
    for bank_file in bank_files:
        payload = json.loads(bank_file.read_text(encoding="utf-8"))
        entries = payload.get("specs", payload) if isinstance(payload, dict) else payload
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            kid = str(entry.get("sub_kc_id") or entry.get("atlas_kc_id") or "").strip()
            if not kid:
                continue
            checked_specs += 1
            for seed in (0, 1):
                inst = reg.get_sub_kc_bank_spec(kid, seed=seed)
                assert inst is not None, (kid, seed)
                # Physics reference solvers use round() as executable math.
                # Scan all other fields, including the worked transfer exercise.
                dumped = inst.model_dump_json(
                    exclude={
                        "reference_solver": True,
                        "step_reference_solvers": True,
                        "unseen_transfer": {
                            "reference_solver": True,
                            "step_reference_solvers": True,
                        },
                    }
                )
                hits = [tok for tok in ("round(", "*10^", "按 -", "按 $-") if tok in dumped]
                if hits:
                    offenders.append((bank_file.name, kid, hits))
    assert checked_specs >= 3500
    assert offenders == [], f"Found hygiene offenders in instantiated bank pool: {offenders}"
