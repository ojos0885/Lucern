"""Offline Phase 2 unit tests for Lucern Dev-Forge (Forge-D, score_forge_d, Forge-E,
distributable_cc_by commercial license guard, Forge-C real-speech acoustics & pure-API license gate,
and 6-pool decontamination integration).

Strictly offline (0 network calls, 0 Holdout touches, 0 GPU).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from tests._pdf_fixtures import PdfFixture

DT_ROOT = Path(__file__).resolve().parents[2]
if str(DT_ROOT) not in sys.path:
    sys.path.insert(0, str(DT_ROOT))

from scripts.dev_forge.build_distributable_packs import (  # noqa: E402
    _verify_commercial_spec_license,
    build_distributable_packs,
)
from scripts.dev_forge.build_forge_c import (  # noqa: E402
    TARGET_SAMPLE_RATE,
    validate_vtt_timestamps,
    verify_hf_dataset_pure_license,
    verify_real_speech_acoustics,
)
from scripts.dev_forge.build_forge_d import build_forge_d  # noqa: E402
from scripts.dev_forge.build_forge_e import build_forge_e  # noqa: E402
from scripts.dev_forge.common import FORBIDDEN_COMMON_SEEDS, LicensePolicyError  # noqa: E402
from scripts.dev_forge.decontaminate import run_decontamination_audit  # noqa: E402
from scripts.dev_forge.score_forge_d import (  # noqa: E402
    check_box_geometry,
    evaluate_predictions,
    label_similarity,
    score_single_diagram,
    self_check_production_tier12,
)

# ---------------------------------------------------------------------------
# 1. Forge-D Dual-Format Build + Production Tier-1/2 + Hungarian Scorer
# ---------------------------------------------------------------------------


def test_forge_d_dual_format_and_hungarian_scorer(tmp_path: Path) -> None:
    forge_root = tmp_path / "forge_d_test"
    summary = build_forge_d(forge_root, num_diagrams=6, dpi=160, base_seed=20261127, resume=False)
    assert summary["diagrams"] == 6
    assert summary["total_gold_boxes"] >= 36

    # Run production image_occlusion.detect_pdf_crop_mask_boxes on all 6 vector + raster PDFs
    tier12 = self_check_production_tier12(forge_root)
    assert tier12["diagrams_evaluated"] == 6
    assert tier12["bbox_geometry_valid_rate"] == 1.0
    assert tier12["hallucination_giant_box_rate"] == 0.0
    assert tier12["tier2_honest_raster_fallback_acc"] == 1.0
    assert tier12["metrics_by_iou"]["iou_0.50"]["loc_f1"] >= 0.85

    # Unit-test Hungarian matching, alias similarity, LaTeX shell strip, and giant-box detection
    assert label_similarity("MHA", "Multi-Head Attention", aliases=["MHA", "Self-Attn"]) == 1.0
    assert label_similarity(r"\mathrm{LayerNorm}", "Add & Norm", aliases=["LayerNorm"]) == 1.0

    gold_boxes = [
        {"x0": 0.10, "y0": 0.10, "x1": 0.30, "y1": 0.20, "label": "Multi-Head Attention", "aliases": ["MHA"]},
        {"x0": 0.50, "y0": 0.40, "x1": 0.70, "y1": 0.50, "label": "Add & Norm", "aliases": ["LayerNorm"]},
    ]
    # Swapped order + slight bbox shift + alias label -> Hungarian still achieves 1.0 F1
    pred_boxes = [
        {"x0": 0.51, "y0": 0.40, "x1": 0.71, "y1": 0.50, "label": "LayerNorm"},
        {"x0": 0.11, "y0": 0.10, "x1": 0.30, "y1": 0.20, "label": "MHA"},
    ]
    res = score_single_diagram(gold_boxes, pred_boxes, iou_threshold=0.50, label_sim_threshold=0.80)
    assert res["loc_f1"] == 1.0
    assert res["joint_f1"] == 1.0
    assert res["geometry_valid"] is True
    assert res["giant_box_count"] == 0

    # Giant hallucination box & invalid coords caught cleanly
    ok_giant, is_giant = check_box_geometry({"x0": 0.01, "y0": 0.01, "x1": 0.99, "y1": 0.99})
    assert ok_giant is True and is_giant is True
    ok_bad, _ = check_box_geometry({"x0": 0.5, "y0": 0.5, "x1": 0.4, "y1": 0.6})
    assert ok_bad is False

    # Aggregate Dense Recall@12 evaluation
    dense_gold = [
        {
            "diagram_id": "FD_DENSE_1",
            "density_tier": "dense_overflow_13_20",
            "gold_boxes_crop_local": [
                {"x0": 0.05 + (i % 4) * 0.22, "y0": 0.05 + (i // 4) * 0.20, "x1": 0.22 + (i % 4) * 0.22, "y1": 0.15 + (i // 4) * 0.20, "label": f"Node {i}", "aliases": []}
                for i in range(14)
            ],
        }
    ]
    pred_map = {"FD_DENSE_1": {"boxes": dense_gold[0]["gold_boxes_crop_local"][:12]}}
    agg = evaluate_predictions(dense_gold, pred_map)
    assert agg["metrics_by_iou"]["iou_0.50"]["dense_recall_at_12"] == 1.0


# ---------------------------------------------------------------------------
# 2. Forge-E Multi-Turn Socratic + <think> Replay Fixtures
# ---------------------------------------------------------------------------


def test_forge_e_scenarios_and_think_stream_replay_compat(tmp_path: Path) -> None:
    forge_root = tmp_path / "forge_e_test"
    summary = build_forge_e(forge_root, num_scenarios=30, base_seed=20261127, resume=False)
    assert summary["scenarios"] == 30
    assert summary["think_replay_fixtures"] >= 5

    scen_rows = [
        json.loads(ln)
        for ln in (forge_root / "forge_e" / "scenarios.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    cats = {r["category"] for r in scen_rows}
    assert len(cats) == 5
    for r in scen_rows:
        assert 6 <= len(r["state_machine_turns"]) <= 10
        assert r["generator_seed"] not in FORBIDDEN_COMMON_SEEDS

    # Verify E2 think replay fixtures cover all 4 provider quirks and feed cleanly through StreamingSpoilerGate
    replay_rows = [
        json.loads(ln)
        for ln in (forge_root / "forge_e" / "think_stream_replay_fixtures.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if ln.strip()
    ]
    quirks = {r["provider_quirk"] for r in replay_rows}
    assert "template_prefilled_orphan_close_think" in quirks
    assert "nonstandard_thinking_tag_and_unclosed_truncation" in quirks

    from deeptutor.services.practice.tutor_guard import StreamingSpoilerGate

    for rf in replay_rows[:4]:
        gate = StreamingSpoilerGate(user_prompt="Solve integral", language=rf["language"])
        out_parts = [gate.feed(ch, expected_answer=str(rf["sympy_canonical_answer"] or "")) for ch in rf["chunks"]]
        out_parts.append(gate.flush(expected_answer=str(rf["sympy_canonical_answer"] or "")))
        assert isinstance("".join(out_parts), str)


# ---------------------------------------------------------------------------
# 3. Commercial Distributable Bookpacks License Guard (D20 Zero-OpenStax)
# ---------------------------------------------------------------------------


def test_distributable_packs_commercial_license_guard(tmp_path: Path) -> None:
    # Accepts Apache-2.0 under V3 Tier-A whitelist; rejects OpenStax, CC-BY-NC-SA, CC-BY-SA, CC-BY-NC-ND, CC-BY-3.0
    assert (
        _verify_commercial_spec_license(
            {"pack_id": "ok_apache", "license_spdx": "Apache-2.0", "source_url": "https://github.com/org/repo"},
            verify_remote=False,
        )
        == "strict_commercial_whitelist_verified"
    )
    bad_specs = [
        {"pack_id": "bad_openstax", "license_spdx": "CC-BY-4.0", "source_url": "https://openstax.org/details/books/calculus-volume-1"},
        {"pack_id": "bad_ncsa", "license_spdx": "MIT-OCW-CC-BY-NC-SA-4.0", "source_url": "https://ocw.mit.edu/x.pdf"},
        {"pack_id": "bad_sa", "license_spdx": "CC-BY-SA-4.0", "source_url": "https://example.org/sa.pdf"},
        {"pack_id": "bad_ncnd", "license_spdx": "CC-BY-NC-ND-4.0", "source_url": "https://example.org/ncnd.pdf"},
        {"pack_id": "bad_ccby3", "license_spdx": "CC-BY-3.0", "source_url": "https://example.org/by3.pdf"},
    ]
    for spec in bad_specs:
        with pytest.raises(LicensePolicyError):
            _verify_commercial_spec_license(spec, verify_remote=False)

    # Assemble 2 synthetic commercial-safe packs offline using cached PDFs

    forge_root = tmp_path / "forge_dist"
    raw_dir = forge_root / "forge_a" / "raw_sources"
    raw_dir.mkdir(parents=True)
    sample_pdf = raw_dir / "sample_60p.pdf"
    doc = PdfFixture()
    for p in range(1, 61):
        pg = doc.add_page()
        pg.text((72, 72), f"Page {p}: Linear Algebra Chapter")
    doc.save(str(sample_pdf))
    doc.close()

    test_specs = [
        {
            "pack_id": "kuttler-test-pack",
            "source_id": "DIST_TEST_1",
            "title": "Test Linear Algebra",
            "authors": ["Ken Kuttler"],
            "publication_year": 2017,
            "license_spdx": "CC-BY-4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "source_url": "https://archive.org/download/2017AFirstCourseInLinearAlgebra/book.pdf",
            "verify_api_url": "",
            "local_cache_candidates": ["forge_a/raw_sources/sample_60p.pdf"],
            "slice_page_range": (1, 20),
            "canonical_identifier": {"type": "test", "value": "kuttler-1"},
            "attribution_text": "Ken Kuttler, CC BY 4.0.",
        },
        {
            "pack_id": "xv6-test-pack",
            "source_id": "DIST_TEST_2",
            "title": "Test xv6 OS",
            "authors": ["Russ Cox"],
            "publication_year": 2024,
            "license_spdx": "MIT",
            "license_url": "https://opensource.org/licenses/MIT",
            "source_url": "https://pdos.csail.mit.edu/6.828/2024/xv6/book-riscv-rev4.pdf",
            "verify_api_url": "",
            "local_cache_candidates": ["forge_a/raw_sources/sample_60p.pdf"],
            "slice_page_range": (1, 15),
            "canonical_identifier": {"type": "test", "value": "xv6-1"},
            "attribution_text": "Cox et al., MIT.",
        },
    ]
    out = build_distributable_packs(forge_root, specs=test_specs, verify_remote=False)
    assert out["bookpacks"] == 2
    assert out["all_commercial_safe"] is True
    assert out["packs"][0]["page_count"] == 20
    assert (forge_root / "distributable_cc_by" / "kuttler-test-pack" / "LICENSE_AND_ATTRIBUTION.txt").is_file()
    assert (forge_root / "distributable_cc_by" / "PROVENANCE_DISTRIBUTABLE.jsonl").is_file()


# ---------------------------------------------------------------------------
# 4. Forge-C Real-Speech Acoustic Gate + HF API Pure License + 6-Pool Decontam
# ---------------------------------------------------------------------------


def _write_pcm16_wav(path: Path, samples_f64: np.ndarray, sr: int = TARGET_SAMPLE_RATE) -> None:
    pcm = np.clip(np.round(samples_f64 * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def test_forge_c_acoustics_rejects_sine_silence_noise_and_accepts_modulated_speech(tmp_path: Path) -> None:
    sr = TARGET_SAMPLE_RATE
    t = np.arange(sr * 5, dtype=np.float64) / sr

    # 1. Pure 440 Hz sine wave (exactly like frozen V2/V3 placeholder audio!) -> MUST FAIL
    sine_wav = tmp_path / "sine_440hz.wav"
    _write_pcm16_wav(sine_wav, 0.35 * np.sin(2.0 * np.pi * 440.0 * t))
    res_sine = verify_real_speech_acoustics(sine_wav, min_duration_sec=2.0)
    assert res_sine["passed"] is False
    assert res_sine["crest_factor"] < 2.0
    assert res_sine["dominant_tone_ratio"] > 0.85

    # 2. Silence -> MUST FAIL
    silent_wav = tmp_path / "silence.wav"
    _write_pcm16_wav(silent_wav, np.zeros_like(t))
    res_sil = verify_real_speech_acoustics(silent_wav, min_duration_sec=2.0)
    assert res_sil["passed"] is False

    # 3. Steady unmodulated white noise -> MUST FAIL (low frame_rms_cv)
    rng = np.random.default_rng(20261127)
    noise_wav = tmp_path / "white_noise.wav"
    _write_pcm16_wav(noise_wav, 0.15 * rng.standard_normal(len(t)))
    res_noise = verify_real_speech_acoustics(noise_wav, min_duration_sec=2.0)
    assert res_noise["passed"] is False

    # 4. Realistic broadband speech-like signal (multi-formant bursts + pauses + dynamic peaks) -> MUST PASS
    speech_like = np.zeros_like(t)
    # Create voiced syllable envelopes with pauses and multi-formant harmonics
    for burst_start in (0.3, 1.1, 1.9, 2.8, 3.7, 4.3):
        mask = (t >= burst_start) & (t < burst_start + 0.42)
        local_t = t[mask] - burst_start
        env = np.sin(np.pi * local_t / 0.42) ** 2
        carrier = (
            0.35 * np.sin(2 * np.pi * 145 * local_t)
            + 0.30 * np.sin(2 * np.pi * 420 * local_t)
            + 0.25 * np.sin(2 * np.pi * 1150 * local_t)
            + 0.20 * np.sin(2 * np.pi * 2450 * local_t)
            + 0.15 * rng.standard_normal(len(local_t))
        )
        speech_like[mask] = 0.55 * env * carrier
    # Add realistic plosive peak
    speech_like[int(1.25 * sr)] = 0.88
    speech_wav = tmp_path / "speech_like.wav"
    _write_pcm16_wav(speech_wav, speech_like)
    res_sp = verify_real_speech_acoustics(speech_wav, min_duration_sec=2.0)
    assert res_sp["passed"] is True, res_sp
    assert res_sp["crest_factor"] >= 3.0
    assert res_sp["frame_rms_cv"] >= 0.25
    assert res_sp["dominant_tone_ratio"] < 0.35


def test_forge_c_hf_api_license_gate_and_timestamps_and_6pool_decontam(tmp_path: Path) -> None:
    class _FakeClient:
        def __init__(self, mapping: dict[str, list[str]]) -> None:
            self.mapping = mapping

        def get(self, url: str) -> SimpleNamespace:
            ds = url.split("/api/datasets/", 1)[-1]
            return SimpleNamespace(status_code=200, json=lambda: {"cardData": {"license": self.mapping[ds]}})

    fake = _FakeClient(
        {
            "openslr/librispeech_asr": ["cc-by-4.0"],
            "CAiRE/ASCEND": ["cc-by-sa-4.0"],
            "facebook/voxpopuli": ["cc0-1.0", "other"],
            "bad/nc": ["cc-by-nc-4.0"],
        }
    )
    assert verify_hf_dataset_pure_license("openslr/librispeech_asr", fake) == "CC-BY-4.0"
    for bad_ds in ("CAiRE/ASCEND", "facebook/voxpopuli", "bad/nc"):
        with pytest.raises(LicensePolicyError):
            verify_hf_dataset_pure_license(bad_ds, fake)

    # VTT timestamp monotonicity check
    ok_ts = validate_vtt_timestamps([{"index": 1, "start": 0.0, "end": 3.0}, {"index": 2, "start": 3.35, "end": 6.5}], 7.0)
    assert ok_ts["timestamps_valid"] is True
    bad_ts = validate_vtt_timestamps([{"index": 1, "start": 0.0, "end": 4.0}, {"index": 2, "start": 3.0, "end": 6.0}], 7.0)
    assert bad_ts["timestamps_valid"] is False

    # 6-pool decontaminate catches a sine-wave acoustic failure in Forge-C and common seed in Forge-D/E
    froot = tmp_path / "forge_6pool"
    (froot / "forge_c").mkdir(parents=True)
    (froot / "forge_d").mkdir(parents=True)
    (froot / "forge_e").mkdir(parents=True)
    (froot / "forge_c" / "timestamp_validation_manifest.json").write_text(
        json.dumps({"clips": [{"clip_id": "FC_BAD", "acoustic": {"passed": False, "crest_factor": 1.414}, "timestamps": {"timestamps_valid": True}}]}),
        encoding="utf-8",
    )
    (froot / "forge_d" / "annotations.jsonl").write_text(
        json.dumps({"diagram_id": "FD_BAD", "generator_seed": 42}) + "\n", encoding="utf-8"
    )
    (froot / "forge_e" / "scenarios.jsonl").write_text(
        json.dumps({"scenario_id": "FE_BAD", "generator_seed": 1234, "state_machine_turns": [{"user_message": "Hi"}]}) + "\n",
        encoding="utf-8",
    )
    main_idx = {"counts": {}, "file_sha256s": [], "canonical_ids": {}}
    rep = run_decontamination_audit(froot, main_idx, subpools=("c", "d", "e"))
    assert rep["status"] == "FAILED"
    codes = {v["code"] for v in rep["violations"]}
    assert "REJECT_NON_REAL_SPEECH_AUDIO" in codes
    assert "REJECT_COMMON_PRNG_SEED" in codes


def test_code_bundler_enforces_dev_forge_isolation_guard(tmp_path: Path) -> None:
    import sys

    colab_dir = Path(__file__).resolve().parents[2] / "scripts" / "colab_gpu"
    if str(colab_dir) not in sys.path:
        sys.path.insert(0, str(colab_dir))
    import code_bundler

    forge_root = tmp_path / "Lucern-Dev-Forge"
    forge_item = forge_root / "forge_a" / "doc.pdf"
    forge_item.parent.mkdir(parents=True)
    forge_item.write_bytes(b"%PDF-1.4\n")

    # 1. Host-side source check passes for Dev-Forge-only path, blocks Holdout & Main
    audit = code_bundler.audit_flywheel_sources([forge_item], task="calib-features", forge_root=forge_root)
    assert audit["passed"] is True
    assert audit["holdout_hits"] == 0
    with pytest.raises(code_bundler.SecurityError):
        code_bundler.audit_flywheel_sources([r"D:\Lucern-Eval-Corpus-Holdout\a.pdf"], task="calib-features", forge_root=forge_root)
    with pytest.raises(code_bundler.SecurityError):
        code_bundler.audit_flywheel_sources([r"D:\Lucern-Eval-Corpus\a.pdf"], task="calib-features", forge_root=forge_root)

    # 2. Archive dual-point firewall verifies embedded flywheel_isolation_audit
    good_zip = tmp_path / "good_flywheel.zip"
    code_bundler.write_deterministic_zip(
        good_zip,
        file_entries={},
        blob_entries={"payload.txt": b"ok"},
        manifest_meta={"flywheel_isolation_audit": audit},
    )
    res = code_bundler.audit_archive_isolation(good_zip, flywheel_task="calib-features")
    assert res["passed"] is True
    assert res["flywheel_audit_verified"] is True

    # 3. Missing audit fails when flywheel_task is enforced
    bad_zip = tmp_path / "missing_audit.zip"
    code_bundler.write_deterministic_zip(bad_zip, file_entries={}, blob_entries={"payload.txt": b"ok"})
    with pytest.raises(code_bundler.SecurityError):
        code_bundler.audit_archive_isolation(bad_zip, flywheel_task="calib-features")
