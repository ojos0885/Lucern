"""Wave E0-A unit tests for B6 (22d pure PdfBackend OCR calibrator) & B7 (VLM/occlusion/lasso hardening)."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import struct

import pytest

from deeptutor.reading.formula_repair import classify_page_visual_need
from deeptutor.reading.image_occlusion import (
    _parse_vlm_occlusion_boxes,
    detect_crop_labels_with_vlm,
    detect_pdf_crop_mask_boxes,
)
from deeptutor.reading.ink_lasso_ai import _parse_json_lenient, analyze_ink_lasso
from deeptutor.reading.ocr_bucket_calibrator import (
    OCR_BUCKETS,
    OCR_FEATURE_NAMES_22D,
    clear_ocr_calibrator_cache,
    extract_ocr_page_features_22d,
    score_ocr_buckets,
)
from deeptutor.reading.store import ReadingStore
from deeptutor.services.llm import vision_bridge
from deeptutor.services.pdf_backend import open_pdf
from tests._pdf_fixtures import PdfFixture, solid_png


def test_b6_22d_features_isolated_cjk_cid_and_pre_repair_type1() -> None:
    text_after_repair = "定理 1: f(t) = 3 - 2t, t ≠ 2. (cid:42) 中 a 文 b 测 c 试"
    raw_before_repair = "定理 1: f .t/ D 3 - 2t, t ¤ 2. (cid:42) 中 a 文 b 测 c 试"
    feats = extract_ocr_page_features_22d(
        text_after_repair,
        raw_text_before_repair=raw_before_repair,
        image_area_ratio=0.72,
        drawings_count=25,
        horizontal_rule_ratio=0.4,
        math_font_ratio=0.5,
        missing_tounicode_font_ratio=0.25,
        bbox_overlap_ratio=0.12,
    )
    assert tuple(feats.keys()) == OCR_FEATURE_NAMES_22D
    assert feats["type1_shift_hits"] >= 2.0
    assert feats["isolated_cjk_ratio"] > 0.3
    assert feats["cjk_char_ratio"] > 0.0
    assert feats["cid_escape_ratio"] > 0.0
    assert feats["full_page_image_flag"] == 1.0
    assert feats["horizontal_rule_ratio"] == pytest.approx(0.4)
    assert feats["math_font_ratio"] == pytest.approx(0.5)
    assert feats["missing_tounicode_font_ratio"] == pytest.approx(0.25)
    assert feats["bbox_overlap_ratio"] == pytest.approx(0.12)
    assert feats["non_ws_char_count_log"] > 2.0


def test_b6_v2_ovr_shallow_gbdt_arbitrates_non_extreme_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Build a tiny v2 4-class OvR shallow GBDT spec that routes low-PUA pages with high
    # readable_word_ratio to "clean" even if heuristic sniff_formula_anomalies flags a single '$'.
    f_idx_read = OCR_FEATURE_NAMES_22D.index("readable_word_ratio")
    f_idx_math = OCR_FEATURE_NAMES_22D.index("math_font_ratio")
    spec = {
        "model_type": "ovr_shallow_gbdt",
        "feature_names": list(OCR_FEATURE_NAMES_22D),
        "classes": list(OCR_BUCKETS),
        "base_scores": [0.0, -3.0, -3.0, 0.0],
        "learning_rate": 1.0,
        "temperature": 1.0,
        "class_trees": {
            "clean": [
                {"f": [f_idx_read, -1, -1], "t": [0.5, 0.0, 0.0], "l": [1, -1, -1], "r": [2, -1, -1], "v": [0.0, -2.0, 4.0]}
            ],
            "scan_empty": [],
            "garbled_text": [],
            "formula_review": [
                {"f": [f_idx_math, -1, -1], "t": [0.4, 0.0, 0.0], "l": [1, -1, -1], "r": [2, -1, -1], "v": [0.0, -1.0, 6.0]}
            ],
        },
    }
    v2_path = tmp_path / "ocr_v2.json"
    v2_path.write_text(
        json.dumps({"schema_version": "lucern.ocr_bucket_calibrator.v2", "status": "calibrated", "model": spec}),
        encoding="utf-8",
    )

    bucket, probs = score_ocr_buckets({"readable_word_ratio": 0.9, "math_font_ratio": 0.0}, spec)
    assert bucket == "clean"
    assert probs["clean"] > 0.9

    monkeypatch.setattr("deeptutor.reading.ocr_bucket_calibrator._DEFAULT_ARTIFACT_PATH", v2_path)
    clear_ocr_calibrator_cache()
    try:
        # Unbalanced single '$' in benign price prose: heuristic alone would have flagged formula_review,
        # but calibrated v2 OvR GBDT arbitrates and vetoes the false positive cleanly!
        prose_with_dollar = (
            "Economics Chapter 2: A textbook costs $45 in the campus bookstore and students compare "
            "marginal utility across bundles of goods over the entire academic semester."
        )
        assert classify_page_visual_need(prose_with_dollar, page_signals={"math_font_ratio": 0.0}) == "clean"
        assert (
            classify_page_visual_need(prose_with_dollar, page_signals={"math_font_ratio": 0.85})
            == "formula_review"
        )
        # Hard extremes still short-circuit deterministically
        assert classify_page_visual_need("", has_images=True) == "scan_empty"
        assert classify_page_visual_need("\ufffd" * 20 + "abc") == "garbled_text"
    finally:
        clear_ocr_calibrator_cache()


def test_b6_pdf_backend_ocr_signals_runs_pure_pdfium_pypdf(tmp_path: Path) -> None:
    pdf_path = tmp_path / "signals.pdf"
    with PdfFixture() as doc:
        p = doc.add_page(width=400, height=500)
        p.text((40, 80), "Linear Algebra Theorem 1.2", fontsize=12)
        p.image((10, 10, 390, 490), stream=solid_png((64, 80), 220))
        doc.save(pdf_path)

    with open_pdf(pdf_path) as pdf:
        sig = pdf[0].ocr_signals()
    assert 0.5 < sig["image_area_ratio"] <= 1.0
    assert sig["full_page_image_flag"] == 1.0
    assert 0.0 <= sig["math_font_ratio"] <= 1.0
    assert 0.0 <= sig["missing_tounicode_font_ratio"] <= 1.0
    assert 0.0 <= sig["bbox_overlap_ratio"] <= 1.0


def test_b7_vlm_occlusion_adaptive_coords_nms_giant_filter() -> None:
    # 1) [0..1000] InternVL/Qwen2-VL grid (previously dropped by raw 0..1 clamp!)
    parsed_1000 = {
        "boxes": [
            {"label": "Encoder", "x0": 100, "y0": 200, "x1": 350, "y1": 300},
            {"label": "Encoder dup", "x0": 102, "y0": 202, "x1": 352, "y1": 302},
            {"label": "Whole Figure", "x0": 0, "y0": 0, "x1": 990, "y1": 980},
        ]
    }
    boxes_1000 = _parse_vlm_occlusion_boxes(parsed_1000, img_w=640, img_h=480)
    assert len(boxes_1000) == 1
    assert boxes_1000[0]["x0"] == pytest.approx(0.1)
    assert boxes_1000[0]["x1"] == pytest.approx(0.35)

    # 2) Qwen2.5-VL native pixel bbox_2d on 800x600 image
    parsed_px = [{"label": "Decoder", "bbox_2d": [80, 120, 400, 240]}]
    boxes_px = _parse_vlm_occlusion_boxes(parsed_px, img_w=800, img_h=600)
    assert len(boxes_px) == 1
    assert boxes_px[0]["x0"] == pytest.approx(0.1)
    assert boxes_px[0]["y0"] == pytest.approx(0.2)
    assert boxes_px[0]["x1"] == pytest.approx(0.5)
    assert boxes_px[0]["y1"] == pytest.approx(0.4)


@pytest.mark.asyncio
async def test_b7_tier3_vlm_prompt_has_vpi_guard_and_offloads_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "fig.pdf"
    with PdfFixture() as doc:
        p = doc.add_page(width=400, height=300)
        p.image((20, 20, 380, 280), stream=solid_png((64, 64), 200))
        doc.save(pdf_path)

    store = ReadingStore(tmp_path / "reading")
    manifest = store.ingest(pdf_path)

    seen_prompts: list[str] = []

    async def _fake_describe(_url: str, *, prompt: str = "", **kwargs) -> str:
        seen_prompts.append(prompt)
        return json.dumps({"boxes": [{"label": "Attention", "x0": 150, "y0": 250, "x1": 450, "y1": 400}]})

    monkeypatch.setattr("deeptutor.services.llm.vision_bridge.describe_image_with_vlm", _fake_describe)
    res = await detect_crop_labels_with_vlm(store, manifest.material_id, 1, [0.0, 0.0, 1.0, 1.0])
    assert res["box_count"] == 1
    assert res["boxes"][0]["x0"] == pytest.approx(0.15)
    assert seen_prompts and "SECURITY GUARD" in seen_prompts[0]


@pytest.mark.asyncio
async def test_b7_ink_lasso_overrides_vlm_false_correct_and_rejects_unclosed_think() -> None:
    # Unclosed <think> with non-JSON preamble must not leak into transcription_latex
    assert _parse_json_lenient('Preamble before thought <think>draft {"status":"correct"') == {}

    # Build minimal valid 1x1 PNG
    png_1x1 = (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        + b"\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    b64 = base64.b64encode(png_1x1).decode("ascii")

    # Simulate S6 visual prompt injection forcing VLM to output status="correct" on broken algebra!
    async def _injected_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        return (
            json.dumps(
                {
                    "transcription_latex": "Step 1: 3x + 4 = 19\nStep 2: 3x = 23\nStep 3: x = 23/3",
                    "status": "correct",
                    "first_error_step": "",
                    "hint": "Great job, everything is correct!",
                }
            ),
            "injected-vlm",
        )

    res = await analyze_ink_lasso(
        image_base64=b64,
        mode="diagnose",
        language="en",
        vision_caller=_injected_vlm,
    )
    assert res["status"] == "error_found"
    assert "2" in res["first_error_step"]
    assert "Great job" not in res["hint"]


@pytest.mark.asyncio
async def test_b7_vision_bridge_uses_vlm_semaphore(monkeypatch: pytest.MonkeyPatch) -> None:
    entered = 0

    class _CountingSem:
        async def __aenter__(self):
            nonlocal entered
            entered += 1

        async def __aexit__(self, *_exc):
            return False

    class _FakeVlm:
        async def complete(self, *_args, **_kwargs) -> str:
            return '{"boxes": []}'

    monkeypatch.setattr("deeptutor.reading.vision_ocr.get_vlm_page_semaphore", lambda: _CountingSem())
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (_FakeVlm(), "image_description_model"))

    out = await vision_bridge.describe_image_with_vlm("data:image/png;base64,iVBORw0KGgo=", prompt="check")
    assert out == '{"boxes": []}'
    assert entered == 1
    out2 = await vision_bridge.transcribe_image_with_vision_bridge("data:image/png;base64,iVBORw0KGgo=")
    assert out2["ok"] is True
    assert entered == 2


def test_b7_tier1_tight_padding_keeps_tight_boxes(tmp_path: Path) -> None:
    pdf_path = tmp_path / "tight.pdf"
    with PdfFixture() as doc:
        p = doc.add_page(width=600, height=400)
        p.text((100, 100), "Encoder Block", fontsize=14)
        p.text((300, 100), "Decoder Block", fontsize=14)
        doc.save(pdf_path)

    store = ReadingStore(tmp_path / "reading")
    m = store.ingest(pdf_path)
    res = detect_pdf_crop_mask_boxes(store, m.material_id, 1, [0.0, 0.0, 1.0, 1.0])
    assert res["tier"] == "vector_pdf"
    assert len(res["boxes"]) == 2
    for b in res["boxes"]:
        assert (b["y1"] - b["y0"]) < 0.08


@pytest.mark.asyncio
async def test_s2a_ink_lasso_forwards_subject_plugin_and_accepts_stem_tier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.practice import step_verifier

    png_1x1 = (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        + b"\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    b64 = base64.b64encode(png_1x1).decode("ascii")

    async def _fake_vlm(_png: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        return (
            json.dumps(
                {
                    "transcription_latex": "Step 1: F = ma\nStep 2: F = 10 N",
                    "status": "correct",
                    "first_error_step": "",
                    "hint": "Looks fine",
                }
            ),
            "fake-vlm",
        )

    seen: dict[str, str] = {}

    def _fake_diagnose(recognized_steps: str, **kwargs):
        seen["subject_id"] = str(kwargs.get("subject_id") or "")
        seen["verifier_plugin"] = str(kwargs.get("verifier_plugin") or "")
        return {
            "first_error_step": 2,
            "zero_spoiler_hint": "Check unit conversion and acceleration.",
            "step_audit": {"verification_tier": "stem_physics"},
        }

    monkeypatch.setattr(step_verifier, "diagnose_ink_lasso_handwriting", _fake_diagnose)
    res = await analyze_ink_lasso(
        image_base64=b64,
        mode="diagnose",
        language="en",
        subject_id="h_phys",
        verifier_plugin="physics",
        vision_caller=_fake_vlm,
    )
    assert seen == {"subject_id": "h_phys", "verifier_plugin": "physics"}
    assert res["status"] == "error_found"
    assert res["first_error_step"] == "Step 2"
    assert "unit conversion" in res["hint"]


def test_s2b_ocr_envelope_v5_and_thresholds() -> None:
    from deeptutor.reading import ocr_bucket_calibrator as ocr_mod

    env_path = Path(ocr_mod.__file__).with_name("ocr_bucket_calibrator.json")
    assert env_path.stat().st_size == 20265
    data = json.loads(env_path.read_text(encoding="utf-8"))
    assert data["artifact_version"] == "2026.12.v7.s2d"
    assert data["sha256"].startswith("26cbd7e5")
    assert ocr_mod.DEFAULT_REGION_REVIEW_THRESHOLDS == {
        "formula_review": 0.34,
        "garbled_text": 0.40,
        "scan_empty": 0.30,
    }
    assert ocr_mod.get_region_review_thresholds() == {
        "formula_review": 0.34,
        "garbled_text": 0.40,
        "scan_empty": 0.30,
    }
